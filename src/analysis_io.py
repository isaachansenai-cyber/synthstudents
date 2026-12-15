"""Shared loader for the Phase 3 analysis scripts: one analysis row per completed scenario (decision + items +
ledger context). Undergraduates (Sample 1) only. Audit-only demographics are attached only when explicitly requested (bias_audit.py)."""
from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from canonical_schema import ALL_Q_IDS, BILLING, GPT, ROOT, SAMPLE_ID, read_jsonl

PRIMARY_LEDGER = BILLING / "scenario_ledgers.jsonl"
SECONDARY_LEDGER = BILLING / "scenario_ledgers_secondary.jsonl"
LEDGER_OVERRIDE: list[Path] = []   # set by cli(--ledger) for runs on another ledger (e.g. a holdout test batch)


def cli(desc: str) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=desc)
    ap.add_argument("--run-dir", default=str(GPT), help="generation output dir (default outputs/gpt4)")
    ap.add_argument("--tag", default="full", help="table tag: full | micro | secondary")
    ap.add_argument("--out-root", default="", help="override outputs/ root (for test runs on micro data)")
    ap.add_argument("--ledger", default="", help="ledger the run used, if not the main one (e.g. data/holdout_b/scenario_ledgers.jsonl)")
    args = ap.parse_args()
    if args.ledger:
        LEDGER_OVERRIDE[:] = [Path(args.ledger).resolve()]
    return args


def out_root(args) -> Path:
    return Path(args.out_root) if args.out_root else ROOT / "outputs"


def ledger_index(paths=None) -> dict:
    paths = paths or LEDGER_OVERRIDE or (PRIMARY_LEDGER, SECONDARY_LEDGER)
    idx = {}
    for p in paths:
        if Path(p).exists():
            for r in read_jsonl(p):
                idx[r["simulation_config"]["scenario_id"]] = r
    return idx


def load_frame(run_dir: Path, with_demographics: bool = False, ledger: dict | None = None) -> pd.DataFrame:
    run_dir = Path(run_dir)
    raw = read_jsonl(run_dir / "responses_raw.jsonl")
    ledger = ledger or ledger_index()
    rows = []
    for r in raw:
        led = ledger[r["scenario_id"]]
        ac, fin = led["academic_and_school_context"], led["financial_aid_and_billing"]
        db, items = r["output"]["decision_block"], r["output"]["attitudes_and_items"]
        if led["sample_id"] != SAMPLE_ID:
            raise ValueError(f"{r['scenario_id']}: only {SAMPLE_ID} records are analysed, got {led['sample_id']!r}")
        row = {
            "synthetic_id": r["synthetic_id"], "scenario_id": r["scenario_id"], "sample_id": led["sample_id"],
            "sample": "S1", "is_archetype": r["synthetic_id"].startswith("A"),
            "policy_model": r["policy_model"], "offer_format": r["offer_format"],
            "college": ac.get("primary_college"), "program_structure": ac.get("program_structure", "major_only"),
            "baseline_credits": int(ac["baseline_credits"]), "aid_type": fin["aid_type"],
            "award_id": fin.get("award_id"), "gift_aid_usd": fin.get("annual_or_sem_gift_aid_usd"),
            "expected_graduation_term": ac.get("expected_graduation_term"),
            "pell_full_time_usd": float(led["household_financing"].get("pell_grant_annual_full_time_usd") or 0),
            "ledger_delta_usd": fin["billing_deterministic"]["effective_delta_baseline_usd"],
            **{f"toggle_{k}": v for k, v in led["simulation_config"]["toggles"].items()},
            **{f"trait_{k}": v for k, v in led["latent_traits"].items()},
            **db, **{q: items[q] for q in ALL_Q_IDS}, "reasoning": r["output"]["reasoning"],
            "attempts": r.get("attempts"),
            # v5.4 fidelity metadata
            "conditioning_arm": led.get("conditioning_arm"), "major_field": ac.get("major_field"),
            "prompt_format": r.get("prompt_format"), "run_kind": r.get("run_kind", "main"), "llm_seed": r.get("seed"),
            "retried": r.get("retried", (r.get("attempts") or 1) > 1), "tuning_set": r.get("tuning_set", False),
            "block_order": (r.get("design") or {}).get("block_order"),
            "served_model": r.get("served_model"), "system_fingerprint": r.get("system_fingerprint"),
        }
        if with_demographics:
            row.update({f"demo_{k}": v for k, v in led["audit_only_demographics"].items()})
        rows.append(row)
    return pd.DataFrame(rows)


def paired(df: pd.DataFrame, value: str, a="Model_A_Per_Credit", b="Current_Schedule", fmt="original_letter") -> pd.DataFrame:
    """Wide paired frame: one row per synthetic_id with value under each policy model (same offer format)."""
    d = df[df.offer_format == fmt]
    w = d.pivot_table(index="synthetic_id", columns="policy_model", values=value, aggfunc="first")
    return w.dropna(subset=[c for c in (a, b) if c in w.columns]) if {a, b} <= set(w.columns) else w.iloc[0:0]
