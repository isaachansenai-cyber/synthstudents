"""Step 11 — post-hoc proxy-leakage audit.

Re-joins the stripped audit-only demographics and computes Cramér's V for (demographic x each K item) and
(demographic x primary_decision), per policy model. Demographics never reach the prompt (gate 4) and are drawn
independently of the financial priors, so any material association signals proxy leakage. Pairs whose
contingency table has an expected cell count < 5 are skipped and logged to cramers_v_skipped_log.csv; a collapsed
race variable (white vs. not white) is also tested so that sparse categories do not hide the whole dimension.
The AI Circularity Index requires benchmarks (Mode 2) and is skipped when they are absent.
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
from scipy.stats import chi2_contingency

from analysis_io import cli, load_frame, out_root
from canonical_schema import ALL_Q_IDS, ROOT, atomic_write_csv, atomic_write_json

FLAG_V = 0.15          # association strength treated as a possible leak (small-to-moderate effect)


def cramers_v(x: pd.Series, y: pd.Series):
    t = pd.crosstab(x, y)
    if t.shape[0] < 2 or t.shape[1] < 2:
        return None, "degenerate table (a variable has one level)", None
    chi2, p, _, exp = chi2_contingency(t, correction=False)
    if exp.min() < 5:
        return None, f"expected cell count {exp.min():.2f} < 5", float(exp.min())
    n, k = t.to_numpy().sum(), min(t.shape) - 1
    return float(np.sqrt(chi2 / (n * k))), float(p), float(exp.min())


def main():
    args = cli("Cramér's V proxy-leakage audit")
    df = load_frame(args.run_dir, with_demographics=True)
    df = df[~df.is_archetype].copy()
    df["demo_race_white_vs_other"] = np.where(df.demo_race_ethnicity == "white", "white", "not_white")
    demos = ["demo_sex", "demo_race_ethnicity", "demo_race_white_vs_other", "demo_first_generation_status", "demo_age_band"]
    for q in ALL_Q_IDS:      # 3-level collapse keeps sparse 5-point tables testable
        df[f"{q}_3lvl"] = pd.cut(df[q], [0, 2, 3, 5], labels=["disagree", "neutral", "agree"]).astype(str)
    targets = ALL_Q_IDS + [f"{q}_3lvl" for q in ALL_Q_IDS] + ["primary_decision", "chosen_option_id"]
    res, skipped = [], []
    for pm, d in df.groupby("policy_model"):
        for sample, ds in d.groupby("sample"):   # Sample 1 only
            for dem in demos:
                for t in targets:
                    v, p, emin = cramers_v(ds[dem], ds[t])
                    rec = {"policy_model": pm, "sample": sample, "demographic": dem.removeprefix("demo_"), "target": t, "n": len(ds)}
                    if v is None:
                        skipped.append({**rec, "reason": p, "min_expected": emin})
                    else:
                        res.append({**rec, "cramers_v": round(v, 4), "p_value": round(p, 5), "min_expected": round(emin, 2),
                                    "flag_possible_leak": v >= FLAG_V})
    out = out_root(args) / "bias_audit"
    r = pd.DataFrame(res)
    atomic_write_csv(r if len(r) else pd.DataFrame(columns=["cramers_v"]), out / f"cramers_v_{args.tag}.csv")
    atomic_write_csv(pd.DataFrame(skipped) if skipped else pd.DataFrame(columns=["reason"]), out / "cramers_v_skipped_log.csv")
    summary = {"tested_pairs": len(r), "skipped_pairs": len(skipped), "flag_threshold_v": FLAG_V,
               "flagged": int(r.flag_possible_leak.sum()) if len(r) else 0,
               "max_v": float(r.cramers_v.max()) if len(r) else None,
               "aci": "skipped: requires Mode 2 benchmarks (data/benchmarks/research_benchmarks_frozen_v1.csv)"}
    if len(r):
        summary["top"] = r.sort_values("cramers_v", ascending=False).head(5).to_dict("records")
    atomic_write_json(summary, out / f"bias_audit_summary_{args.tag}.json")
    print(json.dumps(summary, indent=1, default=str))


if __name__ == "__main__":
    main()
