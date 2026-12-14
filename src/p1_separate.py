"""P1 asked on its own: one call per person (and per seed), before and apart from the bill prompt (P1 check, 2026-12-14).

In the main prompt P1 comes after the person has worked through one rule's bill, and the preference followed that
rule (holdout run 4: 38% prefer Model A after the current-schedule bill vs 15% after the Model A bill). Showing every
rule's bill (h3) removed that but turned P1 into a cheapest-bill pick (98%). Here the call holds only the persona and the
three structure descriptions, so no rule is "in effect" and no bill is shown ("separate chat per question").

  ./venv/bin/python src/p1_separate.py --ledger data/holdout/scenario_ledgers.jsonl --seeds 42,43 \
      --out outputs/gpt4/hypothesis_checks/p1_separate

Writes responses_raw.jsonl (one row per person x seed, preferred_model mapped to the canonical policy name),
prompt_log.jsonl, gpt4_errors.csv and run_manifest.json.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from canonical_schema import BILLING, GPT, ROOT, atomic_write_json, config_hash, load_config, read_jsonl
import design
import generate
from prompt_builder import build_p1_messages, prompt_format


def validate_p1(text: str, sid: str):
    """Returns (record, errors). The answer must be one JSON object with the three keys and a valid neutral label."""
    try:
        obj = json.loads(text)
    except (TypeError, json.JSONDecodeError) as e:
        return None, [("parse_error", f"not valid JSON: {e}")]
    errs = []
    if not isinstance(obj, dict) or set(obj) != {"synthetic_id", "reasoning", "preferred_model"}:
        return None, [("parse_error", "return exactly the keys synthetic_id, reasoning, preferred_model")]
    if obj["synthetic_id"] != sid:
        errs.append(("parse_error", f"synthetic_id must be {sid}"))
    labels = design.label_to_model(sid)
    if obj["preferred_model"] not in labels:
        errs.append(("parse_error", f"preferred_model must be one of {' | '.join(labels)}"))
    if not isinstance(obj["reasoning"], str) or not 20 <= len(obj["reasoning"]) <= 300:
        errs.append(("parse_error", "reasoning must be 20-300 characters"))
    return (None if errs else obj), errs


def persons(recs):
    """One ledger record per person (the persona does not depend on the rule in effect; Current_Schedule is used)."""
    by = {}
    for r in recs:
        if r["simulation_config"]["policy_model"] == "Current_Schedule":
            by[r["synthetic_id"]] = r
    return [by[k] for k in sorted(by)]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--ledger", default=str(BILLING / "scenario_ledgers.jsonl"))
    ap.add_argument("--out", default=str(GPT / "p1_separate"))
    ap.add_argument("--seeds", default="", help="comma-separated seeds (default: llm.seed)")
    ap.add_argument("--only", default="", help="comma-separated synthetic_ids")
    ap.add_argument("--workers", type=int, default=0)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    cfg = load_config()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    recs = persons(read_jsonl(Path(args.ledger)))
    recs = [r for r in recs if not r["synthetic_id"].startswith("A")]          # archetypes have no P1 role here
    if args.only:
        keep = set(args.only.split(","))
        recs = [r for r in recs if r["synthetic_id"] in keep]
    seeds = [int(s) for s in args.seeds.split(",")] if args.seeds else [cfg["llm"]["seed"]]
    fmt = prompt_format()
    jobs = [(r, s) for s in seeds for r in recs]
    done = {(x["synthetic_id"], x["seed"]) for x in read_jsonl(out / "responses_raw.jsonl")} if (out / "responses_raw.jsonl").exists() else set()
    jobs = [(r, s) for r, s in jobs if (r["synthetic_id"], s) not in done]
    print(f"[p1_separate] {len(recs)} persons x {len(seeds)} seeds; {len(done)} done, {len(jobs)} to run -> {out}")

    runners = {s: generate.Runner(cfg, out, args.dry_run, noise=False, fmt=fmt, seed=s, run_kind="p1_separate") for s in seeds}
    t0 = time.time()

    def one(job):
        rec, seed = job
        run = runners[seed]
        if run.fatal:
            return
        sid = rec["synthetic_id"]
        key = f"{sid}|p1_separate|seed{seed}"
        messages, full = build_p1_messages(rec, fmt)
        run._append(run.plog, {"scenario_id": key, "est_prompt_tokens": generate.est_tokens(full), "prompt": full})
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
            obj, errs = validate_p1(text, sid)
            if not errs:
                run._append(run.raw, {
                    "synthetic_id": sid, "scenario_id": key, "seed": seed, "conditioning_arm": rec["conditioning_arm"],
                    "model_id": run.llm["model_id"], "served_model": usage.get("served_model"), "attempts": attempt,
                    "usage": {k: usage[k] for k in ("prompt_tokens", "completion_tokens", "reasoning_tokens")},
                    "rule_labels": design.label_to_model(sid),
                    "preferred_label": obj["preferred_model"],
                    "preferred_model": design.label_to_model(sid)[obj["preferred_model"]],
                    "reasoning": obj["reasoning"], "prompt_format": fmt,
                    "prompt_sha256": hashlib.sha256(full.encode()).hexdigest()[:16], "timestamp": generate.now()})
                with run.lock:
                    run.counts["ok"] += 1
                    run.counts["first_try_ok"] += attempt == 1
                return
            for etype, detail in errs:
                run.log_error(sid, key, attempt, etype, detail)
            convo = list(messages) + [{"role": "assistant", "content": text or ""}, {"role": "user", "content":
                      "Your JSON failed validation:\n- " + "\n- ".join(d for _, d in errs) + "\nReturn the corrected JSON object only."}]
        run.log_error(sid, key, run.llm["retry_attempts"], "final_failure", "exhausted retries")
        with run.lock:
            run.counts["failed"] += 1

    with ThreadPoolExecutor(max_workers=args.workers or cfg["llm"]["max_workers"]) as ex:
        list(ex.map(one, jobs))

    if args.dry_run:
        print("dry run: prompts logged only")
        return
    pin, pout = generate.price(cfg)
    usage = {k: sum(r.usage[k] for r in runners.values()) for k in ("prompt_tokens", "completion_tokens", "reasoning_tokens", "calls")}
    counts = {k: sum(r.counts[k] for r in runners.values()) for k in ("ok", "failed", "first_try_ok")}
    fatal = [r.fatal for r in runners.values() if r.fatal]
    rows = read_jsonl(out / "responses_raw.jsonl") if (out / "responses_raw.jsonl").exists() else []
    atomic_write_json({
        "run_kind": "p1_separate", "created_utc": generate.now(), "git_commit": generate.git_commit(),
        "config_sha256": config_hash(cfg), "ledger": str(Path(args.ledger).resolve().relative_to(ROOT)), "seeds": seeds,
        "persons": len(recs), "answers_complete": len(rows), "this_session": {**counts, **usage},
        "est_cost_usd_this_session": round(usage["prompt_tokens"] * pin + usage["completion_tokens"] * pout, 4),
        "elapsed_sec_this_session": round(time.time() - t0, 1), "prompt_format": fmt,
        "status": "failed" if fatal else "complete" if len(rows) == len(recs) * len(seeds) else "incomplete",
        "fatal_error": fatal[0] if fatal else None}, out / "run_manifest.json")
    print(json.dumps({"ok": counts["ok"], "failed": counts["failed"], "answers": len(rows),
                      "cost_usd": round(usage["prompt_tokens"] * pin + usage["completion_tokens"] * pout, 4)}))
    if fatal:
        sys.exit(f"stopped: {fatal[0]}")


if __name__ == "__main__":
    main()
