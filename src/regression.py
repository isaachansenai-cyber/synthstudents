"""Step 12A (conditional) — exploratory standardized OLS of item-level benchmark divergence (js_gpt4) on item
features. Runs only when Mode 2 benchmarks populated js_gpt4 in master_results.csv; otherwise logs the skip."""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from analysis_io import cli, out_root
from canonical_schema import atomic_write_csv, atomic_write_json


def main():
    args = cli("conditional exploratory OLS")
    root = out_root(args)
    m = pd.read_csv(root / "master_results.csv")
    out = root / "metrics"
    if "js_gpt4" not in m or m.js_gpt4.isna().all():
        atomic_write_json({"status": "skipped", "reason": "js_gpt4 unavailable: Mode 2 benchmarks absent (Q7)"},
                          out / f"regression_{args.tag}.json")
        print("regression skipped: no js_gpt4 (Mode 2 benchmarks absent)")
        return
    d = m.dropna(subset=["js_gpt4"]).copy()
    d["reverse"] = d.is_reverse_coded.astype(str).str.lower().eq("true").astype(float)
    d["text_len"] = d.item_text.str.len().astype(float)
    feats = [c for c in ["reverse", "text_len", "cronbach_alpha", "max_cramers_v_demographic"] if c in d and d[c].notna().all()]
    z = lambda s: (s - s.mean()) / s.std(ddof=0) if s.std(ddof=0) > 0 else s * 0
    X = np.column_stack([np.ones(len(d))] + [z(d[f]) for f in feats])
    y = z(d.js_gpt4.astype(float)).to_numpy()
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    resid = y - X @ beta
    r2 = 1 - resid.var() / y.var() if y.var() > 0 else np.nan
    res = pd.DataFrame({"term": ["intercept"] + feats, "std_beta": np.round(beta, 4)})
    atomic_write_csv(res, out / f"regression_{args.tag}.csv")
    atomic_write_json({"status": "complete", "n_items": len(d), "r2": round(float(r2), 4),
                       "note": "exploratory: K items only, no inference"}, out / f"regression_{args.tag}.json")
    print(res.to_string(index=False), f"\nR2={r2:.3f}")


if __name__ == "__main__":
    main()
