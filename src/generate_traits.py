"""Step 4 — correlated latent traits (TRAIT_SEED) for the full synthetic roster.

M=5 multivariate-normal z-scores using the frozen T7 correlation matrix, discretized at tertiles
(z = +/-0.4307, G17) into LOW / MODERATE / HIGH with verbal anchors. S1 (continuing) mean shift:
usu_affinity +0.3 SD, certainty_sensitivity -0.3 SD. Binary HSLS-derived traits from T7.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from canonical_schema import PROFILES, TRAITS, atomic_write_csv, frozen, load_config, read_csv_safe

CUT = 0.4307
S1_SHIFT = {"usu_affinity": 0.3, "certainty_sensitivity": -0.3}


def roster(cfg: dict) -> list[tuple[str, str, str]]:
    """(synthetic_id, sample, stratum) for every generated (non-archetype) profile."""
    s = cfg["sampling"]
    out = []
    for col in s["sample1_colleges"]:
        out += [(f"S1_{col}_{i:04d}", "S1", col) for i in range(1, s["sample1_n_per_college"] + 1)]
    n_school = (s["pilot_seniors_total"] // s["sample2_num_schools"]) if s["pilot_mode"] else s["sample2_n_per_school"]
    for k in range(1, s["sample2_num_schools"] + 1):
        out += [(f"S2_HS{k:02d}_{i:04d}", "S2", f"HS{k:02d}") for i in range(1, n_school + 1)]
    return out


def level(z: float) -> str:
    return "LOW" if z < -CUT else ("HIGH" if z > CUT else "MODERATE")


def main() -> None:
    cfg = load_config()
    rng = np.random.default_rng(cfg["seeds"]["trait_seed"])
    corr = read_csv_safe(frozen("trait_correlation")).set_index("trait")[TRAITS].values
    binary = read_csv_safe(frozen("trait_binary"))
    ids = roster(cfg)
    z = rng.multivariate_normal(np.zeros(5), corr, size=len(ids))
    df = pd.DataFrame(ids, columns=["synthetic_id", "sample", "stratum"])
    for j, t in enumerate(TRAITS):
        df[f"z_{t}"] = z[:, j] + np.where(df["sample"] == "S1", S1_SHIFT.get(t, 0.0), 0.0)
        df[t] = df[f"z_{t}"].map(level)
    prev = {(r.trait, r["sample"]): r.prevalence for _, r in binary.iterrows()}
    for t in ["unconditional_first_choice", "parent_hard_constraints"]:
        p = df["sample"].map(lambda s: prev.get((t, s)))
        p = p.fillna(0.0).astype(float)
        df[t] = rng.random(len(df)) < p
    atomic_write_csv(df, PROFILES / "latent_traits.csv")
    print(df.groupby("sample")[TRAITS].agg(lambda x: (x == "HIGH").mean()).round(3))
    print("rows", len(df))


if __name__ == "__main__":
    main()
