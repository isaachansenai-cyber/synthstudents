"""Step 4 — correlated latent traits (TRAIT_SEED) for the Sample 1 roster (continuing undergraduates).

Roster: sample1_total_n students allocated across the 6 colleges by the frozen college_share prior (CDS 2025-26 J1
degree shares mapped to colleges, EXPL assumed), largest-remainder rounding.
M=5 multivariate-normal z-scores using the frozen T7 correlation matrix, discretized at tertiles
(z = +/-0.4307, G17) into LOW / MODERATE / HIGH with verbal anchors. S1 (continuing) mean shift:
certainty_sensitivity -0.3 SD. v5.3 constructs: debt_aversion, certainty_sensitivity, fairness_sensitivity,
credit_efficiency, planning_stress (no binary traits).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from canonical_schema import PROFILES, TRAITS, atomic_write_csv, frozen, load_config, read_csv_safe

CUT = 0.4307
S1_SHIFT = {"certainty_sensitivity": -0.3}


def allocation(cfg: dict) -> dict[str, int]:
    """Largest-remainder split of sample1_total_n over the configured colleges by the frozen college_share prior."""
    pri = read_csv_safe(frozen("profile_priors"))
    sh = pri[pri.variable == "college_share"].set_index("category").probability.astype(float)
    cols, n = cfg["sampling"]["sample1_colleges"], int(cfg["sampling"]["sample1_total_n"])
    raw = {c: n * sh[c] / sh[cols].sum() for c in cols}
    out = {c: int(np.floor(v)) for c, v in raw.items()}
    for c in sorted(cols, key=lambda c: (-(raw[c] - out[c]), cols.index(c)))[: n - sum(out.values())]:
        out[c] += 1
    return out


def roster(cfg: dict) -> list[tuple[str, str, str]]:
    """(synthetic_id, sample, stratum) for every generated (non-archetype) Sample 1 profile."""
    out = []
    for col, k in allocation(cfg).items():
        out += [(f"S1_{col}_{i:04d}", "S1", col) for i in range(1, k + 1)]
    return out


def level(z: float) -> str:
    return "LOW" if z < -CUT else ("HIGH" if z > CUT else "MODERATE")


def main() -> None:
    cfg = load_config()
    rng = np.random.default_rng(cfg["seeds"]["trait_seed"])
    corr = read_csv_safe(frozen("trait_correlation")).set_index("trait")[TRAITS].values
    ids = roster(cfg)
    z = rng.multivariate_normal(np.zeros(len(TRAITS)), corr, size=len(ids))
    df = pd.DataFrame(ids, columns=["synthetic_id", "sample", "stratum"])
    for j, t in enumerate(TRAITS):
        df[f"z_{t}"] = z[:, j] + np.where(df["sample"] == "S1", S1_SHIFT.get(t, 0.0), 0.0)
        df[t] = df[f"z_{t}"].map(level)
    atomic_write_csv(df, PROFILES / "latent_traits.csv")
    print("allocation", allocation(cfg))
    print(df.groupby("sample")[TRAITS].agg(lambda x: (x == "HIGH").mean()).round(3))
    print("rows", len(df))


if __name__ == "__main__":
    main()
