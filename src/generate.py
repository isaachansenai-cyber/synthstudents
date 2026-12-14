"""Step 7 — LLM generation: paired counterfactual runs against the deterministic scenario ledger.

Reliability infrastructure
  * crash-safe append-only JSONL (flush + fsync per record) with resume by completed scenario_id
  * 3-tier error taxonomy logged to gpt4_errors.csv (api_error | parse_error | billing_or_toggle_violation)
  * re-ask with validator feedback up to llm.retry_attempts; never raises out of a worker
  * token guard (warn / hard skip), prompt log for the zero-leakage gate, run_manifest.json

Usage (Linux sandbox; the network proxy injects the real key, OPENAI_API_KEY=proxy-injected is a placeholder):
    ./venv/bin/python src/generate.py --dry-run            # render all prompts, token stats, no API calls
    ./venv/bin/python src/generate.py --micro              # 6-profile paired micro-test (12 calls) -> outputs/gpt4/micro/
    ./venv/bin/python src/generate.py                      # full primary paired run (2,012 calls)
    ./venv/bin/python src/generate.py --secondary-sweeps   # Model B + gao_standardized sweeps (separate ledger)
v5.4 fidelity runs:
    ./venv/bin/python src/generate.py --micro --format backstory --out outputs/gpt4/format_bakeoff/micro_backstory
    ./venv/bin/python src/generate.py --ledger data/holdout/scenario_ledgers.jsonl --format interview \
        --no-attitude-noise --out outputs/gpt4/format_bakeoff/holdout_interview      # 60 holdout profiles x 2 rules
    ./venv/bin/python src/generate.py --drift-sentinel start                         # 12 micro calls before the full run
    ./venv/bin/python src/generate.py --replicates                                   # 200 profiles x 2 rules, seed 43
    ./venv/bin/python src/generate.py --drift-sentinel end                           # 12 micro calls after it
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import os
import random
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np

from canonical_schema import (ALL_Q_IDS, BILLING, GPT, PROMPTS, ROOT, TRAITS, atomic_write_json, config_hash, frozen,
                              load_config, read_jsonl)
from models import validate_response, write_tables
import design
import response_noise
from prompt_builder import FORMATS, build_messages, prompt_format

MICRO_S1_COLLEGES = ["CAS", "QCANR", "HSB", "ENGR", "EEJ", "EXPL"]   # one undergraduate per college


def price(cfg):
    return cfg["llm"]["price_input_per_mtok"] / 1e6, cfg["llm"]["price_output_per_mtok"] / 1e6


def api_kwargs(llm: dict, messages, temperature) -> dict:
    """Chat Completions arguments for the configured model. Reasoning models (gpt-6-luna) take max_completion_tokens,
    reasoning_effort and only the default temperature; gpt-4o-style models take max_tokens and a temperature."""
    kw = {"model": llm["model_id"], "messages": messages, "response_format": {"type": llm["response_format"]}}
    if llm.get("token_param", "max_tokens") == "max_completion_tokens":
        kw["max_completion_tokens"] = llm["max_completion_tokens"]
    else:
        kw["max_tokens"] = llm["max_tokens_base"]
    if llm.get("supports_temperature", True):
        kw["temperature"] = temperature
    if llm.get("reasoning_effort") and llm.get("token_param") == "max_completion_tokens":
        kw["reasoning_effort"] = llm["reasoning_effort"]
    if llm.get("seed") is not None:
        kw["seed"] = llm["seed"]
    return kw


def effective_params(llm: dict) -> dict:
    kw = api_kwargs(llm, [], llm["temp_stratified_panels"])
    kw.pop("messages")
    if not llm.get("supports_temperature", True):
        kw["temperature"] = "api_default_1 (configured 0.2/0.4 not sent: unsupported by model)"
    else:
        kw["temperature"] = {"archetypes": llm["temp_deterministic_archetypes"], "panels": llm["temp_stratified_panels"]}
    return kw


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def load_dotenv():
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8-sig").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


def est_tokens(text: str) -> int:
    return int(len(text) / 3.9) + 1     # tiktoken's encoding download is blocked in the sandbox; calibrated vs API usage


# ------------------------------------------------------------------------------ selection
def select(recs, args, cfg):
    if args.micro:
        # 6 paired undergraduate profiles: one per college (6 strata). Within each stratum, take the profile
        # whose trait-level mix is closest to the population's (a trait-skewed 6-profile sample would make the
        # positive-item-mean gate measure sample composition instead of acquiescence bias).
        by_sid = {}
        for r in recs:
            by_sid.setdefault(r["synthetic_id"], []).append(r)
        lv = lambda rs: [rs[0]["latent_traits"][t] for t in TRAITS]
        pop = {k: sum(lv(rs).count(k) for rs in by_sid.values()) / len(by_sid) for k in ("HIGH", "LOW")}
        dist = lambda s: sum(abs(lv(by_sid[s]).count(k) - pop[k]) for k in pop)
        moves = lambda s: any(abs(x["financial_aid_and_billing"]["billing_deterministic"]["effective_delta_baseline_usd"]) > 0
                              for x in by_sid[s])
        chosen = [min((s for s in by_sid if s.startswith(f"S1_{col}_") and moves(s)), key=lambda s: (dist(s), s))
                  for col in MICRO_S1_COLLEGES]
        recs = [r for s in chosen for r in by_sid[s]]
    if args.replicates:
        recs = replicate_selection(recs, cfg)
    if args.only:
        keep = set(args.only.split(","))
        recs = [r for r in recs if r["synthetic_id"] in keep]
    if args.limit:
        sids = list(dict.fromkeys(r["synthetic_id"] for r in recs))[: args.limit]
        recs = [r for r in recs if r["synthetic_id"] in set(sids)]
    return recs


def replicate_selection(recs, cfg):
    """v5.4: fidelity.replicate_n_profiles Sample 1 profiles, half per conditioning arm, college-proportional within each
    arm (largest remainder), seeded. Archetypes excluded. Both policy arms of each profile are re-run."""
    f = cfg["fidelity"]
    rng = np.random.default_rng(cfg["seeds"]["profile_seed"] + f["replicate_select_seed_offset"])
    first = {}
    for r in recs:
        if r["synthetic_id"].startswith("S1_"):
            first.setdefault(r["synthetic_id"], r)
    arms = ["full_conditioned", "demographic_conditioned"]
    chosen = set()
    for arm in arms:
        pool = sorted(s for s, r in first.items() if r["conditioning_arm"] == arm)
        want = f["replicate_n_profiles"] // len(arms)
        by_col = {}
        for s in pool:
            by_col.setdefault(first[s]["academic_and_school_context"]["primary_college"], []).append(s)
        quota = {c: want * len(v) / len(pool) for c, v in by_col.items()}
        k = {c: int(np.floor(q)) for c, q in quota.items()}
        for c in sorted(quota, key=lambda c: (-(quota[c] - k[c]), c))[: want - sum(k.values())]:
            k[c] += 1
        for c in sorted(by_col):
            chosen.update(by_col[c][i] for i in rng.permutation(len(by_col[c]))[: k[c]])
    return [r for r in recs if r["synthetic_id"] in chosen]


def processing_order(recs, cfg):
    """v5.4 drift control: profiles in a seeded random order (both policy arms of a person kept adjacent), so run time
    is not aligned with college, conditioning arm or id."""
    by_sid = {}
    for r in recs:
        by_sid.setdefault(r["synthetic_id"], []).append(r)
    sids = sorted(by_sid)
    perm = np.random.default_rng(cfg["seeds"]["profile_seed"] + 61).permutation(len(sids))
    return [r for i in perm for r in by_sid[sids[i]]]


# ------------------------------------------------------------------------------ runner
class Runner:
    def __init__(self, cfg, out_dir: Path, dry: bool, noise: bool = True, fmt: str | None = None, seed: int | None = None,
                 run_kind: str = "main"):
        self.cfg, self.llm, self.out, self.dry = cfg, dict(cfg["llm"]), out_dir, dry
        if seed is not None:
            self.llm["seed"] = seed
        self.fmt = fmt or prompt_format()
        self.run_kind = run_kind
        self.tuning = set(cfg["fidelity"].get("tuning_set_ids", []))
        self.noise = noise and response_noise.enabled()
        self.raw = out_dir / "responses_raw.jsonl"
        self.err = out_dir / "gpt4_errors.csv"
        self.plog = out_dir / "prompt_log.jsonl"
        self.lock = threading.Lock()
        self.usage = {"prompt_tokens": 0, "completion_tokens": 0, "reasoning_tokens": 0, "calls": 0}
        self.counts = {"ok": 0, "failed": 0, "skipped_tokens": 0, "first_try_ok": 0}
        self.client = None
        self.fatal = None
        if not dry:
            from openai import OpenAI
            load_dotenv()
            os.environ.setdefault("OPENAI_API_KEY", "proxy-injected")
            self.client = OpenAI(timeout=120, max_retries=0)

    # -- thread-safe writers
    def _append(self, path: Path, obj: dict):
        with self.lock, open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(obj, ensure_ascii=False) + "\n")
            f.flush()
            os.fsync(f.fileno())

    def log_error(self, sid, scen, attempt, etype, detail):
        with self.lock:
            new = not self.err.exists()
            with open(self.err, "a", encoding="utf-8", newline="") as f:
                w = csv.writer(f)
                if new:
                    w.writerow(["timestamp", "synthetic_id", "scenario_id", "attempt", "error_type", "detail"])
                w.writerow([now(), sid, scen, attempt, etype, str(detail)[:1000]])

    # -- API
    def call_model_with_retry(self, messages, temperature):
        """Returns (text, usage, error). Never raises: transient API errors get exponential backoff."""
        last = None
        for k in range(5):
            try:
                resp = self.client.chat.completions.create(**api_kwargs(self.llm, messages, temperature))
                u = resp.usage
                det = getattr(u, "completion_tokens_details", None)
                if resp.choices[0].finish_reason == "length":
                    last = f"finish_reason=length (completion budget exhausted, {u.completion_tokens} tokens)"
                    return None, None, last
                return resp.choices[0].message.content, {"prompt_tokens": u.prompt_tokens, "completion_tokens": u.completion_tokens,
                                                         "reasoning_tokens": getattr(det, "reasoning_tokens", 0) or 0,
                                                         "served_model": getattr(resp, "model", None),
                                                         "system_fingerprint": getattr(resp, "system_fingerprint", None)}, None
            except Exception as e:  # noqa: BLE001  (logged, retried, surfaced as api_error)
                last = f"{type(e).__name__}: {e}"
                if type(e).__name__ in ("AuthenticationError", "PermissionDeniedError", "NotFoundError", "BadRequestError"):
                    self.fatal = last          # not transient: stop the run instead of backing off on every scenario
                    return None, None, last
                time.sleep(min(60, 2 ** k * 2) + random.random())
        return None, None, last

    def run_one(self, rec):
        if self.fatal:
            return
        sid, sc = rec["synthetic_id"], rec["simulation_config"]
        scen = sc["scenario_id"]
        messages, full = build_messages(rec, attitude_noise=self.noise, fmt=self.fmt)
        ntok = est_tokens(full)
        self._append(self.plog, {"scenario_id": scen, "est_prompt_tokens": ntok, "prompt": full})
        if ntok > self.llm["prompt_token_hard_skip"]:
            self.log_error(sid, scen, 0, "token_guard_skip", f"est {ntok} tokens")
            self.counts["skipped_tokens"] += 1
            return
        if ntok > self.llm["prompt_token_warn"]:
            self.log_error(sid, scen, 0, "token_guard_warn", f"est {ntok} tokens")
        if self.dry:
            return
        temp = self.llm["temp_deterministic_archetypes"] if rec["conditioning_arm"] == "archetype_oracle" or \
            sid.startswith("A") else self.llm["temp_stratified_panels"]
        convo = list(messages)
        for attempt in range(1, self.llm["retry_attempts"] + 1):
            text, usage, api_err = self.call_model_with_retry(convo, temp)
            time.sleep(self.llm["inter_call_sleep_sec"])
            if api_err:
                self.log_error(sid, scen, attempt, "api_error", api_err)
                if self.fatal:
                    return
                continue
            with self.lock:
                self.usage["calls"] += 1
                for k in ("prompt_tokens", "completion_tokens", "reasoning_tokens"):
                    self.usage[k] += usage.get(k, 0)
            obj, errs = validate_response(text, rec)
            if not errs:
                self._append(self.raw, {
                    "synthetic_id": sid, "sample_id": rec["sample_id"], "scenario_id": scen,
                    "policy_model": sc["policy_model"], "offer_format": sc["offer_format"], "toggles": sc["toggles"],
                    "model_id": self.llm["model_id"], "served_model": usage.get("served_model"),
                    "system_fingerprint": usage.get("system_fingerprint"), "seed": self.llm.get("seed"),
                    "temperature": temp if self.llm.get("supports_temperature", True) else "api_default_1",
                    "reasoning_effort": self.llm.get("reasoning_effort"), "attempts": attempt, "retried": attempt > 1,
                    "usage": {k: usage[k] for k in ("prompt_tokens", "completion_tokens", "reasoning_tokens")},
                    "conditioning_arm": rec["conditioning_arm"], "prompt_format": self.fmt, "run_kind": self.run_kind,
                    "tuning_set": sid in self.tuning, "holdout": "_H" in sid, "variant": getattr(self, "variant", None),
                    "design": design.log_record(sid, rec["decision_options"]),
                    "attitude_noise_plan": response_noise.plan(sid) if self.noise else None,
                    "prompt_sha256": hashlib.sha256(full.encode()).hexdigest()[:16], "timestamp": now(), "output": obj})
                with self.lock:
                    self.counts["ok"] += 1
                    self.counts["first_try_ok"] += attempt == 1
                return
            for etype, detail in errs:
                self.log_error(sid, scen, attempt, etype, detail)
            feedback = "Your JSON failed validation:\n- " + "\n- ".join(d for _, d in errs) + \
                       "\nReturn the complete corrected JSON object only, using the figures and option_ids exactly as given."
            convo = list(messages) + [{"role": "assistant", "content": text or ""}, {"role": "user", "content": feedback}]
        self.log_error(sid, scen, self.llm["retry_attempts"], "final_failure", "exhausted retries")
        with self.lock:
            self.counts["failed"] += 1


def git_commit():
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    except OSError:
        return None


def _file_sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def design_fingerprint(cfg: dict, fmt: str, noise: bool, seed, variant: dict, ledger: Path) -> str:
    """Hash of everything that shapes a prompt or a call: templates, frozen items and anchors, the ledger, the llm /
    fidelity / noise / seed config, persona format, noise switch, seed and variant flags. Resuming into a folder whose
    answers came from a different fingerprint would silently mix prompt versions, so main() refuses it."""
    parts = {
        "templates": {f.name: _file_sha(f) for f in sorted(PROMPTS.glob("*.txt"))},
        "question_bank": _file_sha(frozen("question_bank")),
        "anchors": _file_sha(variant.get("anchors_file") or frozen("trait_anchors")),
        "ledger": _file_sha(ledger),
        "config": {k: cfg.get(k) for k in ("project", "seeds", "llm", "fidelity", "attitude_noise", "sampling")},
        "format": fmt, "noise": bool(noise), "seed": seed, "variant": variant,
    }
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:16]


def check_resume(out_dir: Path, fingerprint: str, allow_mixed: bool = False) -> None:
    """Exit if out_dir already holds answers made under a different (or unrecorded) design fingerprint."""
    raw = out_dir / "responses_raw.jsonl"
    if allow_mixed or not raw.exists() or not raw.read_text(encoding="utf-8").strip():
        return
    man = out_dir / "run_manifest.json"
    old = json.loads(man.read_text(encoding="utf-8")).get("design_fingerprint") if man.exists() else None
    if old != fingerprint:
        sys.exit(f"REFUSED: {raw} holds answers from another prompt/config version (fingerprint {old} vs {fingerprint}). "
                 "Move that folder aside, use --out, or pass --allow-mixed-resume.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--micro", action="store_true", help="6-profile paired micro-test (12 calls)")
    ap.add_argument("--secondary-sweeps", action="store_true", help="run the secondary ledger (Model B, gao_standardized)")
    ap.add_argument("--dry-run", action="store_true", help="render prompts and token stats only")
    ap.add_argument("--limit", type=int, default=0, help="first N profiles (both arms each)")
    ap.add_argument("--only", default="", help="comma-separated synthetic_ids")
    ap.add_argument("--workers", type=int, default=0)
    ap.add_argument("--out", default="")
    ap.add_argument("--no-attitude-noise", action="store_true", help="omit the G24 answering-style block (calibration baseline)")
    ap.add_argument("--format", choices=FORMATS, default=None, help="persona format (default: config fidelity.prompt_format)")
    ap.add_argument("--ledger", default="", help="alternative ledger, e.g. data/holdout/scenario_ledgers.jsonl (format bake-off)")
    ap.add_argument("--seed", type=int, default=None, help="override llm.seed")
    ap.add_argument("--replicates", action="store_true", help="v5.4 replicate draws: 200 profiles x 2 rules with fidelity.replicate_seed")
    ap.add_argument("--drift-sentinel", choices=["start", "end"], default=None, help="re-run the 12 micro calls as a drift check")
    ap.add_argument("--keep-order", action="store_true", help="do not randomize processing order")
    ap.add_argument("--anchors-file", default="", help="variant run: alternative trait-anchor CSV (frozen file untouched)")
    ap.add_argument("--rule-tag", action="store_true", help="variant run: restore the [rule in effect] tag in P1 (off since v5.4)")
    ap.add_argument("--hypothesis", default=None, choices=["h1_budget", "h2_friction", "h3_p1_bills"],
                    help="hypothesis-test variant (2026-12-14); default = production prompt")
    ap.add_argument("--allow-mixed-resume", action="store_true",
                    help="resume into a folder whose answers came from a different prompt/config fingerprint")
    args = ap.parse_args()
    if args.drift_sentinel:
        args.micro = True
    import prompt_builder
    if args.anchors_file:
        prompt_builder.use_anchor_file(Path(args.anchors_file).resolve())
    if args.rule_tag:
        prompt_builder.set_rule_tag(True)
    if args.hypothesis:
        if (args.format or "card") != "card":
            sys.exit("--hypothesis variants are written for the card format only")
        prompt_builder.set_hypothesis(args.hypothesis)
    variant = {"anchors_file": args.anchors_file or None, "rule_tag": prompt_builder.RULE_TAG}
    if args.hypothesis:   # added only when set, so production fingerprints are unchanged
        variant["hypothesis"] = args.hypothesis

    cfg = load_config()
    ledger = Path(args.ledger).resolve() if args.ledger else \
        BILLING / ("scenario_ledgers_secondary.jsonl" if args.secondary_sweeps else "scenario_ledgers.jsonl")
    if not ledger.exists():
        sys.exit(f"missing {ledger}; run billing_engine.py{' --secondary-sweeps' if args.secondary_sweeps else ''} first")
    recs = select(read_jsonl(ledger), args, cfg)
    if not args.keep_order:
        recs = processing_order(recs, cfg)
    seed = args.seed if args.seed is not None else (cfg["fidelity"]["replicate_seed"] if args.replicates else None)
    run_kind = ("drift_" + args.drift_sentinel if args.drift_sentinel else "replicate" if args.replicates else
                "holdout" if args.ledger else "micro" if args.micro else "secondary" if args.secondary_sweeps else "main")
    tag = "micro" if args.micro else "secondary" if args.secondary_sweeps else "replicates" if args.replicates else "full"
    default_dir = {"drift_start": GPT / "drift_sentinel_start", "drift_end": GPT / "drift_sentinel_end",
                   "replicate": GPT / "replicates"}.get(run_kind)
    out_dir = Path(args.out) if args.out else default_dir or (GPT / "micro" if args.micro else GPT if tag == "full" else GPT / tag)
    if args.dry_run:
        out_dir = out_dir / "dry_run"
        for f in ("prompt_log.jsonl", "gpt4_errors.csv"):
            (out_dir / f).unlink(missing_ok=True)
    (out_dir / "decisions").mkdir(parents=True, exist_ok=True)

    runner = Runner(cfg, out_dir, args.dry_run, noise=not args.no_attitude_noise, fmt=args.format, seed=seed, run_kind=run_kind)
    runner.variant = variant
    fp = design_fingerprint(cfg, runner.fmt, runner.noise, runner.llm.get("seed"), variant, ledger)
    if not args.dry_run:
        check_resume(out_dir, fp, args.allow_mixed_resume)
    if not args.dry_run:      # spec: manifest written on startup (refreshed with results at the end)
        atomic_write_json({"schema_version": cfg["project"]["schema_version"], "run_tag": tag, "started_utc": now(),
                           "git_commit": git_commit(), "config_sha256": config_hash(cfg), "config_snapshot": cfg,
                           "model_id": cfg["llm"]["model_id"],
                           "effective_call_params": effective_params(cfg["llm"]),
                           "attitude_noise_applied": runner.noise, "prompt_format": runner.fmt, "run_kind": run_kind,
                           "variant": variant, "design_fingerprint": fp,
                           "llm_seed": runner.llm.get("seed"), "ledger": str(ledger),
                           "seeds": cfg["seeds"], "n_scenarios": len(recs), "ALL_Q_IDS": ALL_Q_IDS,
                           "status": "running"}, out_dir / "run_manifest.json")
    done = {r["scenario_id"] for r in read_jsonl(runner.raw)} if runner.raw.exists() else set()
    todo = [r for r in recs if r["simulation_config"]["scenario_id"] not in done]
    print(f"[{tag}] {len(recs)} scenarios selected, {len(done & {r['simulation_config']['scenario_id'] for r in recs})} "
          f"already complete, {len(todo)} to run -> {out_dir}")
    t0 = time.time()
    workers = args.workers or cfg["llm"]["max_workers"]
    with ThreadPoolExecutor(max_workers=1 if args.dry_run else workers) as ex:
        futs = [ex.submit(runner.run_one, r) for r in todo]
        for i, f in enumerate(as_completed(futs), 1):
            f.result()
            if i % 50 == 0 or i == len(futs):
                print(f"  {i}/{len(futs)} ok={runner.counts['ok']} failed={runner.counts['failed']} "
                      f"tokens={runner.usage['prompt_tokens']}+{runner.usage['completion_tokens']} {time.time() - t0:.0f}s", flush=True)

    if runner.fatal:
        print(f"ABORTED: non-transient API error: {runner.fatal}")
    if args.dry_run:
        toks = [r["est_prompt_tokens"] for r in read_jsonl(runner.plog)]
        print(json.dumps({"prompts": len(toks), "est_tokens_min": min(toks), "est_tokens_mean": round(sum(toks) / len(toks)),
                          "est_tokens_max": max(toks), "over_warn": sum(t > cfg["llm"]["prompt_token_warn"] for t in toks),
                          "over_hard_skip": sum(t > cfg["llm"]["prompt_token_hard_skip"] for t in toks),
                          "est_cost_usd_gpt4o_style_600_out": round(sum(toks) * price(cfg)[0] + len(toks) * 600 * price(cfg)[1], 2),
                          "note": "reasoning models also bill hidden reasoning tokens as output; see the micro run's usage"}, indent=1))
        return

    raw = read_jsonl(runner.raw) if runner.raw.exists() else []
    if raw:
        write_tables(raw, tag, out_dir)
    selected = {r["simulation_config"]["scenario_id"] for r in recs}
    complete = {r["scenario_id"] for r in raw} & selected
    manifest = {
        "schema_version": cfg["project"]["schema_version"], "run_tag": tag, "created_utc": now(), "git_commit": git_commit(),
        "config_sha256": config_hash(cfg), "ledger": str(ledger.relative_to(ROOT)) if ledger.is_relative_to(ROOT) else str(ledger), "model_id": cfg["llm"]["model_id"],
        "scenarios_selected": len(selected), "scenarios_complete": len(complete),
        "missing_scenario_ids": sorted(selected - complete)[:200], "this_session": {**runner.counts, **runner.usage},
        "effective_call_params": effective_params(runner.llm), "attitude_noise_applied": runner.noise,
        "prompt_format": runner.fmt, "run_kind": run_kind, "variant": variant, "design_fingerprint": fp,
        "served_models": sorted({str(r.get("served_model")) for r in raw}),
        "system_fingerprints": sorted({str(r.get("system_fingerprint")) for r in raw}),
        "est_cost_usd_this_session": round(runner.usage["prompt_tokens"] * price(cfg)[0] + runner.usage["completion_tokens"] * price(cfg)[1], 4),
        "pricing_note": "per-token prices from config.yaml (gpt-6-luna prices are unverified aggregator figures)",
        "elapsed_sec_this_session": round(time.time() - t0, 1),
    }
    manifest.update({"config_snapshot": cfg, "seeds": cfg["seeds"], "ALL_Q_IDS": ALL_Q_IDS,
                     "status": "complete" if len(complete) == len(selected) else "incomplete"})
    atomic_write_json(manifest, out_dir / "run_manifest.json")
    print(json.dumps({k: v for k, v in manifest.items() if k not in ("config_snapshot", "ALL_Q_IDS")}, indent=1))
    if args.micro and complete:
        from gates import micro_gate
        g = micro_gate(out_dir, ledger_path=ledger, n_expected=len(selected))
        print("MICRO GATE:", json.dumps({k: (v["PASS"] if isinstance(v, dict) else v) for k, v in g.items()}))
        sys.exit(0 if g["ALL_PASS"] else 1)


if __name__ == "__main__":
    main()
