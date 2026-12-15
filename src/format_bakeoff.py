"""v5.4 — score the prompt-format bake-off (card vs backstory vs interview) and apply the pre-registered selection rule.

Inputs (written by generate.py):
  outputs/gpt4/format_bakeoff/micro_<format>/     6 tuning profiles x 2 rules, answering style ON (micro gate)
  outputs/gpt4/format_bakeoff/holdout_<format>/   60 holdout profiles x 2 rules, answering style OFF (natural spread)

Selection rule (fixed before the run; no judge, no trait -> item correlation):
  1. eligible = micro gate ALL_PASS, every holdout scenario completed, first-try validity >= 0.90, every reverse item
     negatively related to its construct, and every construct alpha within [0.60, 0.95] on the holdout answers
     (above 0.95 suggests caricature)
  2. among eligible formats, the highest natural-spread score = mean of (item SD, within-person SD, decision entropy,
     P1 entropy), each divided by its best value across formats
  3. ties (within 0.02) go to the cheaper format (mean prompt + completion tokens)
Trait -> construct Spearman is reported for information only: it is the team's backward-continuity measure, and
choosing on it would bias that later check upward.
Writes outputs/gpt4/format_bakeoff/bakeoff_report.csv and bakeoff_report.json.
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

import fidelity_metrics as fm
from analysis_io import ledger_index, load_frame
from canonical_schema import GPT, ROOT, atomic_write_csv, atomic_write_json, read_jsonl
from gates import positive_mean, reverse_polarity, scale_bounds
from prompt_builder import FORMATS

BAKE = GPT / "format_bakeoff"
HOLDOUT_LEDGER = ROOT / "data" / "holdout" / "scenario_ledgers.jsonl"
ALPHA_RANGE = (0.60, 0.95)
MIN_FIRST_TRY = 0.90


def errors(d):
    p = d / "gpt4_errors.csv"
    return pd.read_csv(p) if p.exists() else pd.DataFrame(columns=["error_type", "scenario_id"])


def score_format(fmt: str, led: dict) -> dict:
    mdir, hdir = BAKE / f"micro_{fmt}", BAKE / f"holdout_{fmt}"
    row = {"format": fmt}
    gate = json.loads((mdir / "micro_gate_report.json").read_text()) if (mdir / "micro_gate_report.json").exists() else {}
    row["micro_ALL_PASS"] = bool(gate.get("ALL_PASS", False))
    row["micro_failed_gates"] = ",".join(k for k, v in gate.items() if isinstance(v, dict) and not v.get("PASS", True))
    raw = read_jsonl(hdir / "responses_raw.jsonl")
    man = json.loads((hdir / "run_manifest.json").read_text()) if (hdir / "run_manifest.json").exists() else {}
    n_sel = man.get("scenarios_selected", 120)
    row.update({"holdout_completed": len(raw), "holdout_selected": n_sel,
                "first_try_rate": round(float(np.mean([r["attempts"] == 1 for r in raw])), 3) if raw else 0.0,
                "final_failures": int((errors(hdir).error_type == "final_failure").sum())})
    if raw:
        df = load_frame(hdir, ledger=led)
        row.update(fm.spread(df))
        row["scale_out_of_range"] = scale_bounds(df)
        row["positive_item_mean"] = round(positive_mean(df), 3)
        rp = reverse_polarity(df)
        row["reverse_polarity_all_negative"] = all(v < 0 for v in rp.values())
        row["reverse_polarity_max"] = round(max(rp.values()), 3)
        rel = fm.reliability(df)
        row.update({f"alpha_{k}": v for k, v in rel.items()})
        row["alpha_min"], row["alpha_max"] = min(rel.values()), max(rel.values())
        row.update({f"info_spearman_{k}": v for k, v in fm.trait_construct_spearman(df).items()})
        u = [r["usage"] for r in raw]
        row["mean_prompt_tokens"] = round(float(np.mean([x["prompt_tokens"] for x in u])))
        row["mean_completion_tokens"] = round(float(np.mean([x["completion_tokens"] for x in u])))
        row["mean_total_tokens"] = row["mean_prompt_tokens"] + row["mean_completion_tokens"]
        row["blocks_attitudes_first_share"] = round(float((df.block_order == "attitudes_first").mean()), 3)
    return row


def select(rows: list[dict]) -> dict:
    df = pd.DataFrame(rows).set_index("format")
    elig = df[(df.micro_ALL_PASS) & (df.holdout_completed == df.holdout_selected) & (df.first_try_rate >= MIN_FIRST_TRY)
              & (df.get("reverse_polarity_all_negative", False) == True)  # noqa: E712
              & (df.get("alpha_min", 0) >= ALPHA_RANGE[0]) & (df.get("alpha_max", 1) <= ALPHA_RANGE[1])]
    cols = ["mean_item_sd", "within_person_sd", "decision_entropy_bits", "p1_entropy_bits"]
    if all(c in df for c in cols):
        df["spread_score"] = sum(df[c] / df[c].max() for c in cols) / len(cols)
    reasons = {f: [] for f in df.index}
    for f, r in df.iterrows():
        if not r.micro_ALL_PASS:
            reasons[f].append(f"micro gate failed ({r.micro_failed_gates})")
        if r.holdout_completed != r.holdout_selected:
            reasons[f].append(f"holdout incomplete {r.holdout_completed}/{r.holdout_selected}")
        if r.first_try_rate < MIN_FIRST_TRY:
            reasons[f].append(f"first-try {r.first_try_rate} < {MIN_FIRST_TRY}")
        if not r.get("reverse_polarity_all_negative", False):
            reasons[f].append("a reverse item is not negatively related to its construct")
        if r.get("alpha_min", 0) < ALPHA_RANGE[0] or r.get("alpha_max", 1) > ALPHA_RANGE[1]:
            reasons[f].append(f"alpha range {r.get('alpha_min')}-{r.get('alpha_max')} outside {ALPHA_RANGE}")
    out = {"rule": __doc__.split("Selection rule")[1].split("Writes")[0].strip(), "eligible": list(elig.index),
           "ineligible_reasons": {f: v for f, v in reasons.items() if v}}
    pool = df.loc[list(elig.index)] if len(elig) else df
    if "spread_score" in pool and len(pool):
        best = pool.spread_score.max()
        tied = pool[pool.spread_score >= best - 0.02]
        out["winner"] = tied.mean_total_tokens.idxmin()
        out["winner_basis"] = "eligible" if len(elig) else "NO FORMAT ELIGIBLE: highest spread shown for reference only"
        out["spread_scores"] = df.spread_score.round(3).to_dict()
    return out


def main() -> None:
    led = ledger_index((HOLDOUT_LEDGER, ROOT / "data" / "billing" / "scenario_ledgers.jsonl"))
    rows = [score_format(f, led) for f in FORMATS if (BAKE / f"holdout_{f}").exists() or (BAKE / f"micro_{f}").exists()]
    sel = select(rows)
    atomic_write_csv(pd.DataFrame(rows), BAKE / "bakeoff_report.csv")
    atomic_write_json({"formats": rows, "selection": sel}, BAKE / "bakeoff_report.json")
    print(pd.DataFrame(rows).set_index("format").T.to_string())
    print(json.dumps(sel, indent=1))


if __name__ == "__main__":
    main()
