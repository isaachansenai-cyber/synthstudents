"""Step 12B — primary policy deliverables: headline paired deltas, weighting guardrail, calibration audit.

Headline 1 (S1): change in return rate, Model_A_Per_Credit minus Current_Schedule, by 2025 college (pre-Fall-2027
            graduates are excluded upstream; re-asserted here).
Headline 2 (S1): change in planned credits among students who return under both rules, by baseline load, all four
            aid_type mechanics and college.
Headline 3 (S2): change in the share choosing Logan by feeder school (overall only in pilot mode), with switching
            shares to each Utah competitor, planned deferral and no college.
All estimates are unweighted equal-group comparisons (150/college, 100/school). Archetypes A1-A6 are oracles and are
excluded from the headlines. Paired standard errors: sd(within-profile difference)/sqrt(n).
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from analysis_io import cli, ledger_index, load_frame, out_root
from canonical_schema import COMPETITORS, WEIGHTS, atomic_write_csv, atomic_write_json, frozen, load_config, read_csv_safe
from gates import pre_fall_2027

A, C = "Model_A_Per_Credit", "Current_Schedule"


def paired_stat(d: pd.DataFrame, value: str) -> dict:
    w = d.pivot_table(index="synthetic_id", columns="policy_model", values=value, aggfunc="first").dropna()
    if not {A, C} <= set(w.columns) or len(w) == 0:
        return {"n_pairs": 0}
    diff = w[A].astype(float) - w[C].astype(float)
    se = float(diff.std(ddof=1) / np.sqrt(len(diff))) if len(diff) > 1 else np.nan
    return {"n_pairs": len(w), "current_schedule": round(float(w[C].astype(float).mean()), 4),
            "model_a": round(float(w[A].astype(float).mean()), 4), "delta": round(float(diff.mean()), 4),
            "se": round(se, 4), "ci95_low": round(float(diff.mean() - 1.96 * se), 4), "ci95_high": round(float(diff.mean() + 1.96 * se), 4)}


def by_groups(d, value, metric, dims):
    rows = [{"metric": metric, "group_dim": "ALL", "group": "ALL", **paired_stat(d, value)}]
    for dim in dims:
        for g, dg in d.groupby(dim):
            rows.append({"metric": metric, "group_dim": dim, "group": g, **paired_stat(dg, value)})
    return rows


def load_bin(c):
    return "12_or_less" if c <= 12 else "13_14" if c < 15 else "15_plus"


def sample1(df):
    s1 = df[(df["sample"] == "S1") & ~df.is_archetype & (df.offer_format == "original_letter")].copy()
    s1["returns"] = s1.returns_or_enrolls_usu_logan.astype(float)
    s1["baseline_load"] = s1.baseline_credits.map(load_bin)
    rows = by_groups(s1, "returns", "H1_return_rate", ["college", "aid_type"])
    both = s1.groupby("synthetic_id").returns.transform("min") == 1          # returns under both rules
    rows += by_groups(s1[both], "planned_registered_credits", "H2_credits_among_returners", ["baseline_load", "aid_type", "college"])
    return pd.DataFrame(rows), s1


def sample2(df, pilot):
    s2 = df[(df["sample"] == "S2") & (df.offer_format == "original_letter")].copy()
    s2["logan"] = s2.returns_or_enrolls_usu_logan.astype(float)
    outcomes = {f"switch_{c}": s2.chosen_option_id.eq(c).astype(float) for c in COMPETITORS}
    outcomes.update({"planned_deferral": s2.chosen_option_id.eq("DEFER").astype(float),
                     "no_college": s2.chosen_option_id.eq("NO_COLLEGE").astype(float),
                     "logan_12_credits": s2.chosen_option_id.eq("USU_12").astype(float)})
    for k, v in outcomes.items():
        s2[k] = v
    dims = [] if pilot else ["school_name"]
    rows = by_groups(s2, "logan", "H3_share_choosing_logan", dims)
    for k in outcomes:
        rows += by_groups(s2, k, f"H3_{k}_share", dims)
    return pd.DataFrame(rows), s2


def weighting_guardrail():
    files = sorted(p.name for p in WEIGHTS.glob("*.csv")) if WEIGHTS.exists() else []
    if files:
        return {"status": "weights_found", "files": files,
                "note": "weights present but weighted totals are not yet wired: report unweighted results until reviewed"}
    return {"status": "suppressed", "files": [],
            "disclosure": "No ODA headcounts or 3-cohort school admit/yield weights in data/weights_optional/. Campus-wide and "
                          "statewide weighted totals are suppressed; results are unweighted equal-group comparisons "
                          "(150 per college, 100 per feeder school)."}


def calibration(s1, s2, df, targets):
    t = targets.set_index("target_id")
    rows = []

    def add(tid, observed, note, status=None):
        r = t.loc[tid] if tid in t.index else None
        lo, hi = (r.tolerance_low, r.tolerance_high) if r is not None else (np.nan, np.nan)
        st = status or (r.status if r is not None else "diagnostic_only")
        ok = None if observed is None or (isinstance(observed, float) and np.isnan(observed)) else bool(lo <= observed <= hi) if not np.isnan(lo) else None
        rows.append({"target_id": tid, "target_value": None if r is None else r.value, "tolerance_low": lo, "tolerance_high": hi,
                     "observed": None if observed is None else round(float(observed), 4) + 0.0, "within_tolerance": ok,
                     "status": st, "note": note, "source": None if r is None else r.source_citation})

    both = s1[s1.groupby("synthetic_id").returns.transform("min") == 1].copy()
    both["gt12"] = (both.planned_registered_credits > 12).astype(float)
    both["ge15"] = (both.planned_registered_credits >= 15).astype(float)
    p_gt12, p_ge15 = paired_stat(both, "gt12"), paired_stat(both, "ge15")
    cred = paired_stat(both, "planned_registered_credits")
    add("HS_ATTEMPT_GT12_REG", -p_gt12["delta"] if p_gt12["n_pairs"] else None,
        "G18: paired drop in P(planned credits > 12) among S1 students returning under both rules (Current minus Model A)")
    add("HS_ATTEMPT_GT12_RAW", -p_gt12["delta"] if p_gt12["n_pairs"] else None, "same outcome vs the raw (uncontrolled) gap")
    add("HS_ATTEMPT_15P_RAW", -p_ge15["delta"] if p_ge15["n_pairs"] else None, "paired drop in P(planned credits >= 15)")
    add("HS_EARNED_NULL", -cred["delta"] if cred["n_pairs"] else None,
        "proxy: change in PLANNED credits (Current minus Model A); credits earned are not simulated")
    b15 = both[both.baseline_credits >= 15].copy()
    b15["to12"] = (b15.planned_registered_credits <= 12).astype(float)
    d15 = paired_stat(b15, "to12")
    rows.append({"target_id": "DIAG_15_TO_12_DROP_RATE", "observed": d15.get("delta"), "status": "diagnostic_only",
                 "note": "Model A minus Current share of baseline >=15-credit returners planning <=12 credits (spec's ~7-12% framing)"})

    logan_cur = s2[(s2.policy_model == C) & (s2.logan == 1)]
    gpa = logan_cur.unweighted_hs_gpa.astype(float)
    for tid, lo, hi in [("CDS_GPA_400", 4.0, 4.01), ("CDS_GPA_375_399", 3.75, 3.995), ("CDS_GPA_350_374", 3.50, 3.745),
                        ("CDS_GPA_325_349", 3.25, 3.495)]:
        add(tid, float(((gpa >= lo) & (gpa < hi)).mean()) if len(gpa) else None,
            "G19: S2 seniors choosing Logan under Current_Schedule; circular (the GPA prior is the CDS distribution), diagnostic only")
    any_aid_s2 = float((s2[s2.policy_model == C].gift_aid_usd.astype(float) > 0).mean()) if len(s2) else None
    any_aid_s1 = float((s1[s1.policy_model == C].gift_aid_usd.astype(float) > 0).mean()) if len(s1) else None
    add("CDS_NEED_GRANT_SHARE", None, f"not modeled: profiles carry merit/index/scenario awards only, no need-based grants. "
        f"Non-comparable diagnostic: S2 share with any institutional gift aid = {any_aid_s2 if any_aid_s2 is None else round(any_aid_s2, 4)}",
        status="not_modeled_disclosed")
    add("CDS_NEED_GRANT_SHARE_ALL_FT", None, f"not modeled (see above). S1 share with any institutional gift aid = "
        f"{any_aid_s1 if any_aid_s1 is None else round(any_aid_s1, 4)}", status="not_modeled_disclosed")

    fmt = df[~df.is_archetype].copy()
    fmt["enroll"] = fmt.returns_or_enrolls_usu_logan.astype(float)
    if fmt.offer_format.nunique() > 1:
        w = fmt.pivot_table(index=["synthetic_id", "policy_model"], columns="offer_format", values="enroll").dropna()
        diff = w["gao_standardized"] - w["original_letter"]
        se = diff.std(ddof=1) / np.sqrt(len(diff))
        rows.append({"target_id": "FORMAT_CLARITY_NO_LIFT", "observed": round(float(diff.mean()), 4), "status": "design_assertion",
                     "within_tolerance": bool(abs(diff.mean()) <= 1.96 * se),
                     "note": f"paired gao minus letter enrollment, n={len(diff)}, se={se:.4f}; deterministic bills are identical across formats"})
    else:
        rows.append({"target_id": "FORMAT_CLARITY_NO_LIFT", "status": "not_run",
                     "note": "secondary gao_standardized sweep not run; billing is format-invariant by construction (G21: 2025 Senior RCT dropped)"})
    rows.append({"target_id": "SENIOR_RCT_2025", "status": "dropped_design_assertion",
                 "note": "G21: source not identifiable; kept only as the assertion that formatting creates no money"})
    return pd.DataFrame(rows)


def main():
    args = cli("headline policy deltas and calibration")
    cfg = load_config()
    df = load_frame(args.run_dir)
    pre = pre_fall_2027([r for sc, r in ledger_index().items() if sc in set(df.scenario_id)])
    assert not pre, f"pre-Fall-2027 graduates present: {pre[:5]}"
    pilot = bool(cfg["sampling"].get("pilot_mode"))
    h1, s1 = sample1(df)
    h3, s2 = sample2(df, pilot)
    cal = calibration(s1, s2, df, read_csv_safe(frozen("calibration_targets")))
    guard = weighting_guardrail()
    out = out_root(args) / "policy_reports"
    suffix = "" if args.tag == "full" else f"_{args.tag}"
    atomic_write_csv(h1, out / f"sample1_headline_deltas{suffix}.csv")
    atomic_write_csv(h3, out / f"sample2_headline_deltas{suffix}.csv")
    cal = pd.concat([cal, pd.DataFrame([{"target_id": "WEIGHTING_GUARDRAIL", "status": guard["status"],
                                         "note": guard.get("disclosure", guard.get("note"))}])], ignore_index=True)
    atomic_write_csv(cal, out / f"calibration_audit_summary{suffix}.csv")
    head = {
        "H1_return_rate_delta": h1.query("metric=='H1_return_rate' and group_dim=='ALL'").iloc[0].to_dict(),
        "H2_credits_delta_among_returners": h1.query("metric=='H2_credits_among_returners' and group_dim=='ALL'").iloc[0].to_dict(),
        "H3_logan_share_delta": h3.query("metric=='H3_share_choosing_logan' and group_dim=='ALL'").iloc[0].to_dict(),
        "weighting": guard, "pilot_mode": pilot,
        "calibration": cal[["target_id", "observed", "within_tolerance", "status"]].to_dict("records"),
    }
    atomic_write_json(head, out / f"headline_summary{suffix}.json")
    print(json.dumps({k: v for k, v in head.items() if k != "calibration"}, indent=1, default=str))
    print(cal[["target_id", "observed", "tolerance_low", "tolerance_high", "within_tolerance", "status"]].to_string(index=False))


if __name__ == "__main__":
    main()
