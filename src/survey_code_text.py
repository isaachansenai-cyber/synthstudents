"""Theme coding of the survey's open-text answers: a separate, blind pass (no persona; question and answer text only).

One call per respondent covers that respondent's non-empty open-text fields. Each field is coded into a fixed codebook
(CODEBOOK below, also rendered into prompts/survey_coding_v1.txt), 1-3 codes per answer, most important first. Codes
outside the codebook, missing fields or extra fields are rejected and re-asked with the validator's feedback.

Reads outputs/survey/<stage>/responses_raw.jsonl; writes outputs/survey/<stage>/coding/: codes_raw.jsonl
(append-only, the resume source), text_codes.csv (one row per respondent x field), prompt_log.jsonl (gitignored),
gpt4_errors.csv, run_manifest.json.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from string import Template

import pandas as pd

from canonical_schema import OUT, PROMPTS, atomic_write_csv, atomic_write_json, load_config, read_jsonl
import generate
import survey

TEMPLATE = "survey_coding_v1.txt"

# field -> (codebook name, {code: definition})
CODEBOOK = {
    "P_Q7": ("minor_field", {
        "business": "business, accounting, finance, marketing, management, entrepreneurship, economics in business",
        "arts_humanities": "art, music, theatre, dance, languages, literature, history, philosophy, religious studies",
        "social_sciences": "psychology, sociology, political science, anthropology, communication, economics (social)",
        "stem": "math, statistics, computer science, physics, chemistry, biology, engineering, data science",
        "health_education": "health, nutrition, kinesiology, nursing, education, human development, public health",
        "agriculture_natural_resources": "agriculture, animal or plant science, natural resources, wildlife, environment",
        "other": "a field none of the codes above covers"}),
    "P_Q10b": ("fee_avoided_course", {
        "arts_studio": "art, ceramics, studio, photography or design course",
        "lab_science": "chemistry, biology, physics or other science lab course",
        "engineering_tech": "engineering, technology, machine or materials lab course",
        "music_performance": "music lessons, ensemble, instrument or performance course",
        "media_journalism": "journalism, newscast, broadcast or media production course",
        "physical_activity_recreation": "physical activity, skiing, outdoor recreation, PE course",
        "online_course": "an online course or online course fee",
        "other": "a course none of the codes above covers",
        "cannot_recall": "does not remember the course or the fee"}),
    "S_Q4b": ("credit_change_reason", {
        "drop_electives": "would drop or skip electives or courses outside the degree",
        "drop_minor_or_certificate": "would drop or not pursue a minor or certificate",
        "drop_double_major": "would drop or not pursue a second major",
        "fewer_repeats": "would avoid repeating a class to raise a grade",
        "slower_pace_longer_to_graduate": "fewer credits per term, so graduation takes longer",
        "take_more_to_finish_faster": "would take more credits or finish sooner",
        "cost_per_credit_general": "cost per credit in general, without a specific course change",
        "work_more": "would work more hours",
        "other": "a reason none of the codes above covers"}),
    "S_Q14": ("personal_impact", {
        "no_or_small_impact": "little or no effect on staying at USU or on living costs",
        "higher_cost_burden": "the bill would be harder to pay; tighter budget in general",
        "take_fewer_credits": "would take fewer credits",
        "graduate_later": "would graduate later",
        "more_work_hours": "would need to work more, or cannot work more",
        "more_loans": "would borrow more, or would avoid borrowing",
        "consider_transfer_or_leave": "might transfer, stop out or leave USU",
        "housing_living_costs_strain": "less money for rent, food or other living costs",
        "stress_mental_health": "more stress or worry",
        "benefits_from_change": "would pay less or be better off under the proposal",
        "fairness_concern": "the change is unfair to some students or majors",
        "other": "an effect none of the codes above covers"}),
    "S_END": ("anything_else", {
        "none": "nothing to add",
        "opposition_general": "opposes the proposal in general",
        "support_general": "supports the proposal in general",
        "fairness_differential": "concern about fairness, differential tuition or which majors pay more",
        "transparency": "wants clear or predictable costs, shown before registration",
        "course_fee_concern": "concern about averaging course-specific fees",
        "per_credit_charge": "concern about paying for every credit, or its effect on full-time or faster progress",
        "request_for_more_information": "wants more information or student input before a decision",
        "other": "a comment none of the codes above covers"}),
}
FIELDS = list(CODEBOOK)


def codebook_text() -> str:
    out = []
    for f, (name, codes) in CODEBOOK.items():
        out.append(f"[{f}] {name}")
        out += [f"  {c}: {d}" for c, d in codes.items()]
    return "\n".join(out)


def to_code(answer: dict) -> dict:
    """The non-empty open-text fields of one survey answer."""
    return {f: answer[f].strip() for f in FIELDS if isinstance(answer.get(f), str) and answer[f].strip()}


def build_messages(texts: dict) -> tuple[list[dict], str]:
    raw = (PROMPTS / TEMPLATE).read_text()
    sys_part, user_part = raw.split("USER:", 1)
    sys_part = sys_part.replace("SYSTEM:", "", 1).strip()
    answers = "\n\n".join(f"[{f}] Question: {survey.item(f)['stem'].strip()}\nAnswer: {t}" for f, t in texts.items())
    spec = "{\n" + ",\n".join(f'  "{f}": ["<code>", ...]' for f in texts) + "\n}"
    user = Template(user_part.strip()).substitute(codebook=codebook_text(), answers=answers, output_spec=spec)
    return [{"role": "system", "content": sys_part}, {"role": "user", "content": user}], sys_part + "\n\n" + user


def validate(text: str, texts: dict):
    try:
        s = (text or "").strip()
        s = s[s.index("{"): s.rindex("}") + 1]
        obj = json.loads(s)
    except Exception:
        return None, [("json_parse", "the reply is not one JSON object")]
    errs = []
    if set(obj) != set(texts):
        errs.append(("keys", f"expected exactly the keys {sorted(texts)}, got {sorted(obj)}"))
    for f in texts:
        v = obj.get(f)
        allowed = CODEBOOK[f][1]
        if not isinstance(v, list) or not 1 <= len(v) <= 3:
            errs.append(("count", f"{f} must be a list of 1 to 3 codes"))
        elif bad := [c for c in v if c not in allowed]:
            errs.append(("code", f"{f}: {bad} not in the {CODEBOOK[f][0]} codebook ({', '.join(allowed)})"))
        elif len(set(v)) != len(v):
            errs.append(("dup", f"{f}: repeated code"))
    return (obj if not errs else None), errs


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--stage", choices=("drift_start", "main", "replicates", "drift_end"), required=True)
    ap.add_argument("--workers", type=int, default=0)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--allow-mixed-resume", action="store_true")
    args = ap.parse_args()

    cfg = load_config()
    src = OUT / "survey" / args.stage / "responses_raw.jsonl"
    resp = read_jsonl(src)
    out = OUT / "survey" / args.stage / "coding"
    if args.dry_run:
        out = out / "dry_run"
        (out / "prompt_log.jsonl").unlink(missing_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    seed = cfg["llm"]["seed"]
    run = generate.Runner(cfg, out, args.dry_run, noise=False, seed=seed, run_kind=f"survey_coding_{args.stage}")
    run.raw = out / "codes_raw.jsonl"
    fp = hashlib.sha256(json.dumps({"template": generate._file_sha(PROMPTS / TEMPLATE),
                                    "code": generate._file_sha(Path(__file__)), "input": generate._file_sha(src),
                                    "llm": cfg["llm"], "seed": seed}, sort_keys=True, default=str).encode()).hexdigest()[:16]
    if not args.dry_run:
        generate.check_resume(out, fp, args.allow_mixed_resume)
        atomic_write_json({"run_kind": run.run_kind, "started_utc": generate.now(), "design_fingerprint": fp,
                           "status": "running"}, out / "run_manifest.json")
    done = {x["synthetic_id"] for x in read_jsonl(run.raw)} if run.raw.exists() else set()
    todo = [x for x in resp if x["synthetic_id"] not in done and to_code(x["answer"])]
    print(f"[coding {args.stage}] {len(resp)} respondents, {len(done)} done, {len(todo)} to code -> {out}")
    t0 = time.time()

    def one(x):
        if run.fatal:
            return
        sid, texts = x["synthetic_id"], to_code(x["answer"])
        key = f"{sid}|survey_coding_v1|{args.stage}"
        messages, full = build_messages(texts)
        run._append(run.plog, {"scenario_id": key, "est_prompt_tokens": generate.est_tokens(full), "prompt": full})
        if args.dry_run:
            return
        convo = list(messages)
        for attempt in range(1, run.llm["retry_attempts"] + 1):
            text, usage, err = run.call_model_with_retry(convo, run.llm["temp_stratified_panels"])
            if err:
                run.log_error(sid, key, attempt, "api_error", err)
                if run.fatal:
                    return
                continue
            with run.lock:
                run.usage["calls"] += 1
                for k in ("prompt_tokens", "completion_tokens", "reasoning_tokens"):
                    run.usage[k] += usage.get(k, 0)
            obj, errs = validate(text, texts)
            if obj is not None:
                run._append(run.raw, {"synthetic_id": sid, "stage": args.stage, "conditioning_arm": x["conditioning_arm"],
                                      "codes": obj, "attempts": attempt, "served_model": usage.get("served_model"),
                                      "timestamp": generate.now()})
                with run.lock:
                    run.counts["ok"] += 1
                    run.counts["first_try_ok"] += attempt == 1
                return
            for etype, detail in errs:
                run.log_error(sid, key, attempt, etype, detail)
            convo = list(messages) + [{"role": "assistant", "content": text or ""}, {"role": "user", "content":
                      "Your JSON failed validation:\n- " + "\n- ".join(d for _, d in errs) +
                      "\nReturn the complete corrected JSON object only."}]
        run.log_error(sid, key, run.llm["retry_attempts"], "final_failure", "exhausted retries")
        with run.lock:
            run.counts["failed"] += 1

    with ThreadPoolExecutor(max_workers=1 if args.dry_run else (args.workers or cfg["llm"]["max_workers"])) as ex:
        futs = [ex.submit(one, x) for x in todo]
        for i, f in enumerate(as_completed(futs), 1):
            f.result()
            if i % 100 == 0 or i == len(futs):
                print(f"  {i}/{len(futs)} ok={run.counts['ok']} failed={run.counts['failed']} {time.time() - t0:.0f}s", flush=True)
    if args.dry_run:
        toks = [x["est_prompt_tokens"] for x in read_jsonl(run.plog)] if run.plog.exists() else [0]
        print(json.dumps({"prompts": len(toks), "est_tokens_mean": round(sum(toks) / len(toks)), "est_tokens_max": max(toks)}))
        return
    coded = read_jsonl(run.raw) if run.raw.exists() else []
    by = {c["synthetic_id"]: c for c in coded}
    rows = []
    for x in resp:
        for f, t in to_code(x["answer"]).items():
            codes = by.get(x["synthetic_id"], {}).get("codes", {}).get(f)
            rows.append({"synthetic_id": x["synthetic_id"], "conditioning_arm": x["conditioning_arm"], "field": f,
                         "codebook": CODEBOOK[f][0], "text": t, "codes": "|".join(codes) if codes else ""})
    if rows:
        atomic_write_csv(pd.DataFrame(rows), out / "text_codes.csv")
    pin, pout = generate.price(cfg)
    need = {x["synthetic_id"] for x in resp if to_code(x["answer"])}
    manifest = {"run_kind": run.run_kind, "created_utc": generate.now(), "git_commit": generate.git_commit(),
                "design_fingerprint": fp, "template": TEMPLATE, "model_id": cfg["llm"]["model_id"],
                "respondents_to_code": len(need), "respondents_coded": len(need & set(by)),
                "this_session": {**run.counts, **run.usage},
                "est_cost_usd_this_session": round(run.usage["prompt_tokens"] * pin + run.usage["completion_tokens"] * pout, 4),
                "status": "failed" if run.fatal else "complete" if need <= set(by) else "incomplete", "fatal_error": run.fatal}
    atomic_write_json(manifest, out / "run_manifest.json")
    print(json.dumps({k: manifest[k] for k in ("respondents_coded", "respondents_to_code", "this_session",
                                               "est_cost_usd_this_session", "status")}, indent=1))
    if run.fatal:
        sys.exit(f"stopped: {run.fatal}")


if __name__ == "__main__":
    main()
