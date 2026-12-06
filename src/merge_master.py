"""Step 12A — unified K-row master table (one row per survey item).

Joins the frozen item metadata with per-item statistics by policy model, construct reliability, the strongest
demographic association from the bias audit and, when Mode 2 benchmarks exist, js_gpt4 / L1 gaps.
Run after compute_metrics.py and bias_audit.py.
"""
from __future__ import annotations

import pandas as pd

from analysis_io import cli, out_root
from canonical_schema import ALL_Q_IDS, atomic_write_csv, frozen, read_csv_safe


def main():
    args = cli("merge master results")
    root = out_root(args)
    m, b = root / "metrics", root / "bias_audit"
    q = read_csv_safe(frozen("question_bank"))[["q_id", "construct", "item_text", "is_reverse_coded", "item_order"]]
    st = pd.read_csv(m / f"item_stats_by_policy_model_{args.tag}.csv")
    wide = st.groupby(["q_id", "policy_model"]).apply(
        lambda d: pd.Series({"mean": (d["mean"] * d.n).sum() / d.n.sum(), "n": d.n.sum()}), include_groups=False).unstack()
    wide.columns = [f"{a}_{p}" for a, p in wide.columns]
    out = q.merge(wide.reset_index(), on="q_id", how="left")
    rel = pd.read_csv(m / f"reliability_{args.tag}.csv").query("group == 'ALL'")[["construct", "cronbach_alpha", "mean_within_construct_r"]]
    out = out.merge(rel, on="construct", how="left")
    cv = b / f"cramers_v_{args.tag}.csv"
    if cv.exists() and cv.stat().st_size > 20:
        c = pd.read_csv(cv)
        if len(c):
            c["q_id"] = c.target.str.replace("_3lvl", "", regex=False)
            top = c[c.q_id.isin(ALL_Q_IDS)].groupby("q_id").cramers_v.max().rename("max_cramers_v_demographic")
            out = out.merge(top.reset_index(), on="q_id", how="left")
    bench = m / f"benchmark_alignment_{args.tag}.csv"
    if bench.exists():
        out = out.merge(pd.read_csv(bench), on="q_id", how="left")
    else:
        out["js_gpt4"] = pd.NA
    out = out.sort_values("item_order")
    assert len(out) == len(ALL_Q_IDS), "master table must have exactly K rows"
    atomic_write_csv(out, root / "master_results.csv")
    print(f"master_results.csv: {out.shape[0]} rows x {out.shape[1]} cols -> {root / 'master_results.csv'}")


if __name__ == "__main__":
    main()
