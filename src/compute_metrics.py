"""Step 10 — psychometrics.

Mode 1 (always): Cronbach's alpha (> 0.60) and mean within-construct correlation (>= 0.30), overall and by
policy_model; item summary statistics by policy_model.
Mode 2 (only if data/benchmarks/research_benchmarks_frozen_v1.csv exists): Jensen-Shannon distance (base 2) and L1
mean absolute percentage-point gap per item vs the benchmark distribution, with alignment tiers. Q7: no benchmark
distribution exists for this instrument, so Mode 2 is skipped and the skip is logged.
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
from scipy.spatial.distance import jensenshannon

from analysis_io import cli, load_frame, out_root
from canonical_schema import ALL_Q_IDS, ROOT, atomic_write_csv, atomic_write_json
from question_bank import construct_map, reverse_ids

BENCH = ROOT / "data" / "benchmarks" / "research_benchmarks_frozen_v1.csv"


def scored(df):
    s = df[ALL_Q_IDS].astype(float).copy()
    for q in reverse_ids():
        s[q] = 6 - s[q]
    return s


def reliability(df, group_label="ALL"):
    s, cm, rows = scored(df), construct_map(), []
    for c in dict.fromkeys(cm.values()):
        qs = [q for q in ALL_Q_IDS if cm[q] == c]
        X = s[qs]
        k, tot_var = len(qs), X.sum(axis=1).var()
        alpha = k / (k - 1) * (1 - X.var().sum() / tot_var) if tot_var > 0 else np.nan
        r = X.corr().to_numpy()[np.triu_indices(k, 1)]
        rows.append({"group": group_label, "construct": c, "items": ",".join(qs), "n": len(X),
                     "cronbach_alpha": round(alpha, 4), "mean_within_construct_r": round(float(np.nanmean(r)), 4),
                     "alpha_pass_gt_0.60": bool(alpha > 0.60), "r_pass_ge_0.30": bool(np.nanmean(r) >= 0.30)})
    return rows


def item_stats(df):
    cm, rev, rows = construct_map(), set(reverse_ids()), []
    for (pm, sample), d in df.groupby(["policy_model", "sample"]):
        for q in ALL_Q_IDS:
            v = d[q]
            rows.append({"policy_model": pm, "sample": sample, "q_id": q, "construct": cm[q], "reverse": q in rev,
                         "n": len(v), "mean": round(v.mean(), 4), "sd": round(v.std(), 4),
                         **{f"share_{k}": round((v == k).mean(), 4) for k in range(1, 6)}})
    return rows


def mode2(df):
    b = pd.read_csv(BENCH, encoding="utf-8-sig")
    rows = []
    for _, r in b.iterrows():
        bench = np.array([r[f"share_{k}"] for k in range(1, 6)], float)
        synth = np.array([(df[r.q_id] == k).mean() for k in range(1, 6)])
        js = float(jensenshannon(synth, bench / bench.sum(), base=2))
        l1 = float(np.abs(synth - bench / bench.sum()).mean() * 100)
        tier = "strong" if js < 0.10 else "moderate" if js < 0.20 else "divergence_flag"
        rows.append({"q_id": r.q_id, "js_gpt4": round(js, 4), "l1_mean_abs_pp_gap": round(l1, 3), "alignment_tier": tier})
    return rows


def main():
    args = cli("psychometric metrics")
    df = load_frame(args.run_dir)
    out = out_root(args) / "metrics"
    rel = reliability(df) + [r for pm, d in df.groupby("policy_model") for r in reliability(d, pm)]
    atomic_write_csv(pd.DataFrame(rel), out / f"reliability_{args.tag}.csv")
    atomic_write_csv(pd.DataFrame(item_stats(df)), out / f"item_stats_by_policy_model_{args.tag}.csv")
    summary = {"rows": len(df), "mode1": "complete"}
    if BENCH.exists():
        atomic_write_csv(pd.DataFrame(mode2(df)), out / f"benchmark_alignment_{args.tag}.csv")
        summary["mode2"] = "complete"
    else:
        summary["mode2"] = f"skipped: {BENCH.relative_to(ROOT)} not present (Q7: no item-level benchmark distribution)"
    atomic_write_json(summary, out / f"metrics_summary_{args.tag}.json")
    print(json.dumps(summary, indent=1))
    print(pd.DataFrame(rel).query("group == 'ALL'")[["construct", "cronbach_alpha", "mean_within_construct_r"]].to_string(index=False))


if __name__ == "__main__":
    main()
