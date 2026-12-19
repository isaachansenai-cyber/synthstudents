"""Survey pre-test runner: the marketing survey fielded verbatim to the synthetic students, same cadence as Run 3.

Stages (run in this order; each writes outputs/survey/<stage>/):
  drift_start  12 respondents (per college, one per conditioning arm), seed 42; also the micro gate: exits non-zero
               unless every survey gate passes
  main         the 1,000 Sample 1 respondents in a seeded random order, seed 42
  replicates   200 respondents (100 per conditioning arm, college-proportional; the Run 3 replicate rule), seed 43
  drift_end    the same 12 respondents as drift_start, seed 42

Reused from the main pipeline: personas (prompt_builder), the API client, retries, error log and token accounting
(generate.Runner), the design fingerprint and resume guard, the replicate selection and processing order. Each
answer is validated (survey.validate) and re-asked with the validator's feedback up to llm.retry_attempts.

Writes per stage: responses_raw.jsonl (append-only, the resume source), survey_responses.csv (one row per respondent,
pre-filled profile answers + model answers, survey codes), prompt_log.jsonl (gitignored), gpt4_errors.csv,
run_manifest.json, and for drift stages survey_gate.json.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import pandas as pd

from canonical_schema import BILLING, OUT, PROMPTS, ROOT, atomic_write_csv, atomic_write_json, config_hash, load_config, read_jsonl
import gates
import generate
import survey

SURVEY_OUT = OUT / "survey"
STAGES = ("drift_start", "main", "replicates", "drift_end")


def select(stage: str, recs: list[dict], cfg: dict) -> list[dict]:
    if stage in ("drift_start", "drift_end"):
        return survey.drift_selection(recs, cfg["survey"]["drift_per_college"])
    if stage == "replicates":
        return generate.processing_order(generate.replicate_selection(recs, cfg), cfg)
    return generate.processing_order(recs, cfg)


def fingerprint(cfg: dict, noise: bool, seed: int, ledger: Path, fmt: str) -> str:
    parts = {"template": generate._file_sha(PROMPTS / survey.TEMPLATE), "bank": generate._file_sha(survey.BANK_PATH),
             "survey_py": generate._file_sha(Path(survey.__file__)), "ledger": generate._file_sha(ledger),
             "config": {k: cfg.get(k) for k in ("seeds", "llm", "fidelity", "attitude_noise", "survey")},
             "format": fmt, "noise": bool(noise), "seed": seed}
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()[:16]


def flat_row(x: dict) -> dict:
    row = {k: x[k] for k in ("synthetic_id", "stage", "seed", "conditioning_arm", "college", "residency",
                             "baseline_credits", "program_structure", "class_standing", "attempts")}
    row["style"] = x["style_plan"]["style"]
    row.update({f"{k}": v for k, v in x["prefill"].items()})
    row.update(survey.answer_rows({k: v for k, v in x["answer"].items() if k != "synthetic_id"}))
    return row


def survey_gate(out_dir: Path, n_expected: int) -> dict:
    """Micro gate for the survey (the Run 3 gates that apply to it, plus survey-specific checks)."""
    raw = read_jsonl(out_dir / "responses_raw.jsonl")
    log = read_jsonl(out_dir / "prompt_log.jsonl")
    arm = {x["scenario_id"]: x["conditioning_arm"] for x in raw}
    leaks, missing = [], []
    for p in log:
        text = p["prompt"]
        for w in survey.LEAK_EXEMPT:
            text = text.replace(w, "")
        a = arm.get(p["scenario_id"], p.get("conditioning_arm", "full_conditioned"))
        if a == "full_conditioned" and gates._LEAK.search(text):
            leaks.append(p["scenario_id"])
        if a == "demographic_conditioned" and not gates._LEAK.search(text):
            missing.append(p["scenario_id"])
    answers = [x["answer"] for x in raw]
    flat = [survey.answer_rows(a) for a in answers]
    varied = [k for k in survey.RATING_KEYS if len({f[k] for f in flat}) > 1]
    texts = [a["S_Q14"].strip().lower() for a in answers]
    g = {
        "1_completion": {"valid": len(raw), "expected": n_expected,
                         "first_try": sum(x["attempts"] == 1 for x in raw), "PASS": len(raw) == n_expected},
        "2_zero_demographic_leakage": {"headline_prompts_with_tokens": len(leaks), "demographic_prompts_missing": len(missing),
                                       "examples": leaks[:3], "PASS": not leaks and not missing},
        "3_no_straightlining": {"respondents_all_22_ratings_identical": sum(map(survey.straightlined, answers)),
                                "PASS": sum(map(survey.straightlined, answers)) <= 1},
        "4_rating_spread": {"rating_rows_with_more_than_one_value": len(varied), "of": len(survey.RATING_KEYS),
                            "PASS": len(varied) >= 0.8 * len(survey.RATING_KEYS)},
        "5_open_text_substantive": {"distinct_S_Q14": len(set(texts)), "of": len(texts),
                                    "PASS": len(set(texts)) == len(texts) and all(len(t) >= 20 for t in texts)},
    }
    g["ALL_PASS"] = all(v["PASS"] for v in g.values() if isinstance(v, dict))
    return g


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--stage", choices=STAGES, required=True)
    ap.add_argument("--ledger", default=str(BILLING / "scenario_ledgers.jsonl"))
    ap.add_argument("--out", default="")
    ap.add_argument("--only", default="", help="comma-separated synthetic_ids")
    ap.add_argument("--workers", type=int, default=0)
    ap.add_argument("--dry-run", action="store_true", help="render prompts and token estimates only")
    ap.add_argument("--allow-mixed-resume", action="store_true")
    args = ap.parse_args()

    cfg = load_config()
    sc = cfg["survey"]
    ledger = Path(args.ledger).resolve()
    recs = select(args.stage, survey.persons(read_jsonl(ledger)), cfg)
    if args.only:
        keep = set(args.only.split(","))
        recs = [r for r in recs if r["synthetic_id"] in keep]
    seed = cfg["fidelity"]["replicate_seed"] if args.stage == "replicates" else cfg["llm"]["seed"]
    out = Path(args.out) if args.out else SURVEY_OUT / args.stage
    if args.dry_run:
        out = out / "dry_run"
        for f in ("prompt_log.jsonl", "gpt4_errors.csv"):
            (out / f).unlink(missing_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    noise = bool(sc["answering_style"]) and cfg["attitude_noise"]["enabled"]
    run = generate.Runner(cfg, out, args.dry_run, noise=False, seed=seed, run_kind=f"survey_{args.stage}")
    fp = fingerprint(cfg, noise, seed, ledger, run.fmt)
    if not args.dry_run:
        generate.check_resume(out, fp, args.allow_mixed_resume)
        atomic_write_json({"run_kind": f"survey_{args.stage}", "started_utc": generate.now(), "git_commit": generate.git_commit(),
                           "design_fingerprint": fp, "status": "running", "n_respondents": len(recs)}, out / "run_manifest.json")
    done = {x["synthetic_id"] for x in read_jsonl(out / "responses_raw.jsonl")} if (out / "responses_raw.jsonl").exists() else set()
    todo = [r for r in recs if r["synthetic_id"] not in done]
    print(f"[survey {args.stage}] {len(recs)} respondents, {len(recs) - len(todo)} done, {len(todo)} to run, seed {seed} -> {out}")
    t0 = time.time()

    def one(rec):
        if run.fatal:
            return
        sid = rec["synthetic_id"]
        key = f"{sid}|survey_v1|{args.stage}"
        messages, full = survey.build_messages(rec, noise=noise, fmt=run.fmt)
        ntok = generate.est_tokens(full)
        run._append(run.plog, {"scenario_id": key, "conditioning_arm": rec["conditioning_arm"], "est_prompt_tokens": ntok,
                               "prompt": full})
        if ntok > sc["prompt_token_hard_skip"]:
            run.log_error(sid, key, 0, "token_guard_skip", f"est {ntok} tokens")
            return
        if args.dry_run:
            return
        convo = list(messages)
        for attempt in range(1, run.llm["retry_attempts"] + 1):
            text, usage, err = run.call_model_with_retry(convo, run.llm["temp_stratified_panels"])
            time.sleep(run.llm["inter_call_sleep_sec"])
            if err:
                run.log_error(sid, key, attempt, "api_error", err)
                if run.fatal:
                    return
                continue
            with run.lock:
                run.usage["calls"] += 1
                for k in ("prompt_tokens", "completion_tokens", "reasoning_tokens"):
                    run.usage[k] += usage.get(k, 0)
            obj, errs = survey.validate(text, rec)
            if not errs:
                ac, fin = rec["academic_and_school_context"], rec["financial_aid_and_billing"]
                run._append(run.raw, {
                    "synthetic_id": sid, "scenario_id": key, "stage": args.stage, "seed": seed,
                    "conditioning_arm": rec["conditioning_arm"], "college": ac["primary_college"],
                    "residency": fin["billed_residency"], "baseline_credits": ac["baseline_credits"],
                    "program_structure": ac.get("program_structure"), "class_standing": ac["class_standing"],
                    "current_net_bill_sem_usd": fin["billing_deterministic"]["current_net_bill_baseline"],
                    "model_id": run.llm["model_id"], "served_model": usage.get("served_model"),
                    "system_fingerprint": usage.get("system_fingerprint"), "attempts": attempt,
                    "usage": {k: usage[k] for k in ("prompt_tokens", "completion_tokens", "reasoning_tokens")},
                    "style_plan": survey.style_plan(sid) if noise else {"style": "off", "item_shifts": {}},
                    "prefill": survey.prefill(rec), "answer": obj, "prompt_format": run.fmt,
                    "prompt_sha256": hashlib.sha256(full.encode()).hexdigest()[:16], "timestamp": generate.now()})
                with run.lock:
                    run.counts["ok"] += 1
                    run.counts["first_try_ok"] += attempt == 1
                return
            for etype, detail in errs:
                run.log_error(sid, key, attempt, etype, detail)
            convo = list(messages) + [{"role": "assistant", "content": text or ""}, {"role": "user", "content":
                      "Your JSON failed validation:\n- " + "\n- ".join(d for _, d in errs) +
                      "\nReturn the complete corrected JSON object only, with the response codes exactly as listed."}]
        run.log_error(sid, key, run.llm["retry_attempts"], "final_failure", "exhausted retries")
        with run.lock:
            run.counts["failed"] += 1

    with ThreadPoolExecutor(max_workers=1 if args.dry_run else (args.workers or cfg["llm"]["max_workers"])) as ex:
        futs = [ex.submit(one, r) for r in todo]
        for i, f in enumerate(as_completed(futs), 1):
            f.result()
            if i % 50 == 0 or i == len(futs):
                print(f"  {i}/{len(futs)} ok={run.counts['ok']} failed={run.counts['failed']} {time.time() - t0:.0f}s", flush=True)

    if args.dry_run:
        toks = [x["est_prompt_tokens"] for x in read_jsonl(run.plog)]
        pin, pout = generate.price(cfg)
        print(json.dumps({"prompts": len(toks), "est_tokens_min": min(toks), "est_tokens_mean": round(sum(toks) / len(toks)),
                          "est_tokens_max": max(toks), "over_hard_skip": sum(t > sc["prompt_token_hard_skip"] for t in toks),
                          "est_cost_usd_at_2500_output": round(sum(toks) * pin + len(toks) * 2500 * pout, 2)}, indent=1))
        return
    raw = read_jsonl(run.raw) if run.raw.exists() else []
    if raw:
        atomic_write_csv(pd.DataFrame([flat_row(x) for x in raw]).sort_values("synthetic_id"), out / "survey_responses.csv")
    pin, pout = generate.price(cfg)
    complete = {x["synthetic_id"] for x in raw} & {r["synthetic_id"] for r in recs}
    manifest = {
        "run_kind": f"survey_{args.stage}", "created_utc": generate.now(), "git_commit": generate.git_commit(),
        "config_sha256": config_hash(cfg), "design_fingerprint": fp, "survey_bank": str(survey.BANK_PATH.relative_to(ROOT)),
        "template": survey.TEMPLATE, "ledger": str(ledger.relative_to(ROOT)) if ledger.is_relative_to(ROOT) else str(ledger),
        "model_id": cfg["llm"]["model_id"], "effective_call_params": generate.effective_params(run.llm),
        "llm_seed": seed, "answering_style_applied": noise, "prompt_format": run.fmt,
        "respondents_selected": len(recs), "respondents_complete": len(complete),
        "missing_ids": sorted({r["synthetic_id"] for r in recs} - complete)[:200],
        "this_session": {**run.counts, **run.usage},
        "est_cost_usd_this_session": round(run.usage["prompt_tokens"] * pin + run.usage["completion_tokens"] * pout, 4),
        "served_models": sorted({str(x.get("served_model")) for x in raw}),
        "system_fingerprints": sorted({str(x.get("system_fingerprint")) for x in raw}),
        "elapsed_sec_this_session": round(time.time() - t0, 1),
        "status": "failed" if run.fatal else "complete" if len(complete) == len(recs) else "incomplete",
        "fatal_error": run.fatal}
    atomic_write_json(manifest, out / "run_manifest.json")
    print(json.dumps({k: manifest[k] for k in ("respondents_complete", "respondents_selected", "this_session",
                                               "est_cost_usd_this_session", "status")}, indent=1))
    if run.fatal:
        sys.exit(f"stopped: {run.fatal}")
    if args.stage.startswith("drift") and complete:
        g = survey_gate(out, len(recs))
        atomic_write_json(g, out / "survey_gate.json")
        print("SURVEY GATE:", json.dumps({k: (v["PASS"] if isinstance(v, dict) else v) for k, v in g.items()}))
        sys.exit(0 if g["ALL_PASS"] else 1)


if __name__ == "__main__":
    main()
