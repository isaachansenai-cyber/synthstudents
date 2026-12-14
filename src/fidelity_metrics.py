"""v5.4 — shared fidelity diagnostics (flat variance, homogenization, reliability, replicate agreement).

These are descriptive checks on the silicon sample itself. The forward / backward continuity analyses (Argyle et al.
2023) are run by the research team on the continuity_ready export; nothing here scores the answers against an
economic rulebook or a judge.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from canonical_schema import ALL_Q_IDS
from question_bank import construct_map, reverse_ids


def entropy(series: pd.Series) -> float:
    """Shannon entropy in bits of a categorical column (0 = everyone gave the same answer)."""
    p = series.value_counts(normalize=True).to_numpy()
    return max(0.0, float(-(p * np.log2(p)).sum())) if len(p) else float("nan")


def spread(df: pd.DataFrame) -> dict:
    v = df[ALL_Q_IDS].astype(float)
    out = {"n": len(df), "mean_item_sd": round(float(v.std().mean()), 3),
           "within_person_sd": round(float(v.std(axis=1).mean()), 3),
           "share_3": round(float((v == 3).to_numpy().mean()), 3), "share_1_or_5": round(float(v.isin([1, 5]).to_numpy().mean()), 3)}
    for col, name in (("chosen_option_id", "decision"), ("preferred_model", "p1")):
        if col in df:
            out[f"{name}_entropy_bits"] = round(entropy(df[col]), 3)
            out[f"{name}_modal_share"] = round(float(df[col].value_counts(normalize=True).iloc[0]), 3) if len(df) else float("nan")
    return out


def scored(df: pd.DataFrame) -> pd.DataFrame:
    """Items with reverse-coded items flipped (6 - x), for reliability and construct scores."""
    v = df[ALL_Q_IDS].astype(float).copy()
    for q in reverse_ids():
        v[q] = 6 - v[q]
    return v


def cronbach_alpha(items: pd.DataFrame) -> float:
    k = items.shape[1]
    if len(items) < 3 or k < 2:
        return float("nan")
    tot = items.sum(axis=1).var(ddof=1)
    if tot == 0:
        return float("nan")
    return float(k / (k - 1) * (1 - items.var(ddof=1).sum() / tot))


def construct_scores(df: pd.DataFrame) -> pd.DataFrame:
    v, cmap = scored(df), construct_map()
    return pd.DataFrame({c: v[[q for q in ALL_Q_IDS if cmap[q] == c]].mean(axis=1) for c in dict.fromkeys(cmap.values())})


def reliability(df: pd.DataFrame) -> dict:
    v, cmap = scored(df), construct_map()
    return {c: round(cronbach_alpha(v[[q for q in ALL_Q_IDS if cmap[q] == c]]), 3) for c in dict.fromkeys(cmap.values())}


def trait_construct_spearman(df: pd.DataFrame) -> dict:
    """Reported for information only (it is the research team's backward-continuity measure: never used to choose
    a prompt format, which would bias that later check upward)."""
    lv = {"LOW": 0, "MODERATE": 1, "HIGH": 2}
    cs = construct_scores(df)
    out = {}
    for c in cs:
        t = df.get(f"trait_{c}")
        if t is None:
            continue
        x = t.map(lv).astype(float)
        out[c] = round(float(x.rank().corr(cs[c].rank())), 3) if x.std() > 0 and cs[c].std() > 0 else float("nan")
    return out


def homogenization(df: pd.DataFrame, demo_cols: list[str]) -> pd.DataFrame:
    """Within-demographic-cell spread in each conditioning arm. Both arms carry the same (audit-only) demographics, but
    only the demographic_conditioned arm sees them, so a lower within-cell SD / entropy in that arm means the model
    collapses people toward a demographic stereotype."""
    rows = []
    for col in demo_cols:
        for (val, arm), g in df.groupby([col, "conditioning_arm"]):
            s = spread(g)
            rows.append({"demographic": col.replace("demo_", ""), "value": val, "conditioning_arm": arm, **s})
    out = pd.DataFrame(rows)
    if out.empty:
        return out
    w = out.pivot_table(index=["demographic", "value"], columns="conditioning_arm",
                        values=["n", "mean_item_sd", "decision_entropy_bits"], aggfunc="first")
    w.columns = [f"{a}__{b}" for a, b in w.columns]
    w = w.reset_index()
    if {"mean_item_sd__demographic_conditioned", "mean_item_sd__full_conditioned"} <= set(w.columns):
        w["item_sd_ratio_demo_vs_main"] = (w["mean_item_sd__demographic_conditioned"] / w["mean_item_sd__full_conditioned"]).round(3)
    if {"decision_entropy_bits__demographic_conditioned", "decision_entropy_bits__full_conditioned"} <= set(w.columns):
        w["decision_entropy_diff_demo_minus_main"] = (w["decision_entropy_bits__demographic_conditioned"]
                                                      - w["decision_entropy_bits__full_conditioned"]).round(3)
    return w


def agreement(a: pd.DataFrame, b: pd.DataFrame, label: str) -> dict:
    """Answer agreement between two runs of the same scenarios (replicate draws or drift sentinels)."""
    m = a.merge(b, on="scenario_id", suffixes=("_a", "_b"))
    if m.empty:
        return {"comparison": label, "n_scenarios": 0}
    ia, ib = m[[f"{q}_a" for q in ALL_Q_IDS]].to_numpy(float), m[[f"{q}_b" for q in ALL_Q_IDS]].to_numpy(float)
    return {"comparison": label, "n_scenarios": len(m),
            "decision_agreement": round(float((m.chosen_option_id_a == m.chosen_option_id_b).mean()), 3),
            "p1_agreement": round(float((m.preferred_model_a == m.preferred_model_b).mean()), 3),
            "binding_constraint_agreement": round(float((m.binding_constraint_a == m.binding_constraint_b).mean()), 3),
            "item_exact_agreement": round(float((ia == ib).mean()), 3),
            "item_mean_abs_diff": round(float(np.abs(ia - ib).mean()), 3),
            "item_within_1_point": round(float((np.abs(ia - ib) <= 1).mean()), 3)}
