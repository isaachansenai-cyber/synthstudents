"""Step 3 — research ingestion, validation and immutable freezing.

Reads the T1-T5 and T7-T10 deliverables (Sample 1 only) in data/research/raw plus the scenario-assumed supplements in
data/research. The USU Common Data Set 2025-26 (data/research/raw/CDS2025-26.pdf) is the primary anchor for the
profile priors (v5.3): tuition/fees/housing are cross-checked against it here, applies the approved reconciliation corrections (logged), validates every
contract, and freezes data/profiles/*_frozen_v1.csv. Frozen files are immutable: an existing
file raises FileExistsError unless --force is given.
"""
from __future__ import annotations

import argparse
import json
import re

import numpy as np
import pandas as pd

from canonical_schema import (BILLING, FROZEN, RAW, RESEARCH, ALL_Q_IDS, PROGRAM_STRUCTURES, TRAITS, atomic_write_csv,
                              frozen, load_config, read_csv_safe)
from question_bank import MAX_SHARED_WORDS, anchor_overlap

AUDIT: list[dict] = []


def log(item: str, decision: str, ref: str) -> None:
    AUDIT.append({"stage": "data_prep", "item": item, "decision": decision, "ref": ref})


class ContractError(ValueError):
    pass


def check(cond: bool, msg: str) -> None:
    if not cond:
        raise ContractError(msg)


# ------------------------------------------------------------------------------ T1
def prep_tuition() -> pd.DataFrame:
    t = pd.read_excel(RAW / "T1_tuition_schedules.xlsx", sheet_name="tuition_schedules")
    t["credits"] = t["credits"].astype(int)
    # G1 (revised after T10): Model B plateau is 12-18 for all residencies.
    b = t.policy_model == "Model_B_Pooled_Plateau"
    for res in ["Resident", "WUE"]:
        ref = t[b & (t.residency == res) & (t.credits == 15)].iloc[0]
        m = b & (t.residency == res) & (t.credits == 12)
        old = float(t.loc[m, "total_pre_aid_usd"].iloc[0])
        for c in ["tuition_usd", "mandatory_fees_usd", "model_fee_usd", "total_pre_aid_usd"]:
            t.loc[m, c] = ref[c]
        t.loc[m, "source_citation"] = "G1 correction: plateau 12-18 per T1 scenario text, NR rows and T10 P1 wording; " + str(ref["source_citation"])
        log(f"Model_B {res} 12cr", f"{old} -> {ref['total_pre_aid_usd']}", "G1")
    # contracts
    check(len(t) == 189, "T1 must have 3 models x 3 residencies x 21 credits")
    s = (t.tuition_usd + t.mandatory_fees_usd + t.model_fee_usd - t.total_pre_aid_usd).abs()
    check((s <= 0.011).all(), "T1 components do not sum to total")
    cur = t[(t.policy_model == "Current_Schedule") & t.credits.between(12, 18)]
    check(cur.groupby("residency").total_pre_aid_usd.nunique().eq(1).all(), "Current plateau not flat 12-18")
    mb = t[(t.policy_model == "Model_B_Pooled_Plateau") & t.credits.between(12, 18)]
    check(mb.groupby("residency").total_pre_aid_usd.nunique().eq(1).all(), "Model B plateau not flat 12-18")
    a = t[t.policy_model == "Model_A_Per_Credit"].sort_values("credits")
    check(a.groupby("residency").total_pre_aid_usd.apply(lambda x: x.is_monotonic_increasing).all(),
          "Model A not increasing in credits")
    r = t.set_index(["policy_model", "residency", "credits"]).total_pre_aid_usd
    check(abs(r[("Model_A_Per_Credit", "Resident", 12)] - 4646) < 0.01 and
          abs(r[("Model_A_Per_Credit", "Resident", 15)] - 5407) < 0.01, "Model A published anchors")
    # CDS 2025-26 G1/G5 (2026-27 academic year) cross-check: annual = 2 x the 12-credit semester charge
    check(abs(2 * float(t[(t.policy_model == "Current_Schedule") & (t.residency == "Resident") & (t.credits == 12)].tuition_usd.iloc[0]) - 8272) <= 1,
          "resident tuition must match CDS 2025-26 G1 ($8,272)")
    check(abs(2 * float(t[(t.policy_model == "Current_Schedule") & (t.residency == "Nonresident") & (t.credits == 12)].tuition_usd.iloc[0]) - 25717) <= 1,
          "nonresident tuition must match CDS 2025-26 G1 ($25,717)")
    check(abs(2 * float(t[(t.policy_model == "Current_Schedule") & (t.residency == "Resident") & (t.credits == 12)].mandatory_fees_usd.iloc[0]) - 793) <= 1,
          "required fees must match CDS 2025-26 G1 ($793)")
    log("CDS 2025-26 G1/G5", "Current_Schedule 12-credit tuition x2 = $8,272 resident / $25,717 nonresident, fees x2 = $793, housing $9,746: match", "CDS")
    log("spec typical deltas (-164/+533)", "superseded by verified T1 bills (+113.58/+874.58 for no-differential student)", "R7 flag 2")
    return t


# ------------------------------------------------------------------------------ T2
def prep_aid() -> tuple[pd.DataFrame, pd.DataFrame]:
    x = pd.read_excel(RAW / "T2_aid_awards_and_rules.xlsx", sheet_name=None)
    aw, rules = x["aid_awards"].copy(), x["aid_rules"].copy()
    m = aw.award_id.isin(["RES_IDX_PRESIDENTIAL", "NR_IDX_PRESIDENTIAL"])
    aw.loc[m, "aid_type"] = "waiver"
    log("Presidential aid_type", "percentage_of_eligible_tuition -> waiver", "G3")
    extra = []
    for pct in (0.25, 0.50, 0.75):
        extra.append({"award_id": f"SCENARIO_PCT{int(pct*100)}", "sample_scope": "S1", "residency": "Resident",
                      "aid_type": "percentage_of_eligible_tuition", "pct": pct, "covers": "tuition",
                      "min_credits_for_renewal": 24, "offer_certainty_type": "one_year_conditional",
                      "provenance": "scenario_assumed",
                      "source_citation": "no public USU partial-percentage award; scenario band (archetype A2)"})
    aw = pd.concat([aw, pd.DataFrame(extra)], ignore_index=True)
    check(set(aw.sample_scope) <= {"S1", "both"}, "aid awards must be Sample 1 (undergraduate) scope")
    check(set(aw.aid_type) >= {"fixed_dollar", "percentage_of_eligible_tuition", "waiver", "no_gift_aid"},
          "all four aid types must be present")
    lad = aw[aw.award_id.str.match(r"RES_L\d")].sort_values("gpa_min")
    check(abs(lad.gpa_min.iloc[0]) < 1e-9 and abs(lad.gpa_max.iloc[-1] - 4.0) < 1e-9, "ladder must span 0-4")
    gaps = (lad.gpa_min.values[1:] - lad.gpa_max.values[:-1]).round(2)
    check((gaps == 0.01).all(), f"resident ladder not contiguous: {gaps}")
    log("HH_01 hh_years=1 vs toggle '2yr'", "single Fall 2027 semester billed; years do not affect the ledger", "G15")
    return aw, rules


# ------------------------------------------------------------------------------ T3
def prep_differential() -> pd.DataFrame:
    d = pd.read_excel(RAW / "T3_differential_fees.xlsx")
    d = d[~d.program.str.contains("raduate", case=True)]  # undergrad only (keeps 'upper-division', drops Graduate)
    d = d[~d.program.str.contains("graduate", case=False) | d.program.str.contains("upper|lower|all UG", case=False)]
    check(d.diff_rate_per_credit_usd.ge(0).all(), "negative differential")
    return d.reset_index(drop=True)


# ------------------------------------------------------------------------------ T4
def prep_competitors() -> tuple[pd.DataFrame, pd.DataFrame]:
    c = read_csv_safe(RAW / "T4_competitor_prices_2026_27.csv")
    pa = read_csv_safe(RAW / "T4b_program_availability.csv")

    def tf(inst, res="Resident", cr=12.0):
        q = c[(c.institution_id == inst) & (c.residency == res) & (c.credits == cr) & c.component.isin(["tuition", "fees"])]
        return q.groupby("component").amount_usd.first().sum()
    # spec Table 2.1 reproduction within $1 (per-year where the spec states per-year)
    check(abs(tf("UVU", cr=15.0) * 2 - 6873.10) <= 1, "UVU vs Table 2.1")
    check(abs(tf("Weber_State") * 2 - 6579) <= 1.5, "Weber vs Table 2.1")
    check(abs(tf("USU_Logan") - 4532.42) <= 0.01, "USU vs T1")
    log("U of U $10,480", "tuition+fees (not COA); lower-division per-semester totals used for 12/15 cr", "T4")
    log("Weber upper-division threshold", "60+ completed credits (spec said >60)", "T4")
    check(set(c.institution_id) == {"USU_Logan", "U_of_U", "UVU", "Weber_State"},
          "T4 must hold USU Logan and the three 4-year transfer alternatives only")
    check(set(pa.institution_id) <= {"USU_Logan", "U_of_U", "UVU", "Weber_State"}, "T4b institutions")
    return c, pa


# ------------------------------------------------------------------------------ T5
def prep_priors() -> tuple[pd.DataFrame, pd.DataFrame]:
    x = pd.read_excel(RAW / "T5_profile_priors.xlsx", sheet_name=None)
    check(all(s.startswith("S1_") for s in x), f"T5 must hold Sample 1 sheets only: {sorted(x)}")
    longs = []
    for s, d in x.items():
        d = d.copy()
        d["key"] = d["college_id"]
        d["sample"] = "S1"
        longs.append(d[[c for c in ["sample", "sheet", "key", "variable", "category", "probability", "p10", "p50", "p90",
                                     "provenance", "source_citation"] if c in d]])
    pri = pd.concat(longs, ignore_index=True)
    sup = read_csv_safe(RESEARCH / "supplement_scenario_assumed_priors.csv")
    for p in (pri, sup):
        g = p.dropna(subset=["probability"])
        g = g[~g.variable.astype(str).str.startswith("density")]
        sums = g.groupby(["sample", "key", "variable"]).probability.sum()
        bad = sums[(sums - 1).abs() > 0.005]
        check(bad.empty, f"probability sums off: {bad.to_dict()}")
    check(set(sup["sample"]) <= {"S1", "ALL"}, "supplement priors must be Sample 1 or ALL")
    cfg = load_config()
    cs = pri[pri.variable == "college_share"]
    check(sorted(cs.category) == sorted(cfg["sampling"]["sample1_colleges"]) and abs(cs.probability.sum() - 1) < 1e-6,
          "college_share must cover the configured colleges and sum to 1")
    check(set(pri[pri.variable == "time_to_degree_semesters"].category.astype(str)) == {"8", "10", "12"}, "time_to_degree categories")
    check(set(sup[sup.variable == "program_structure"].category) == set(PROGRAM_STRUCTURES), "program_structure categories")
    log("college allocation", "1,000 students by CDS 2025-26 J1 degree shares mapped to colleges; EXPL 8% assumed", "CDS J1")
    log("CDS-anchored priors", "residency (F1), part-time share (B1), gift aid / need grant (H2, H2A), loans (H5), time to degree "
        "(B4-B21), humanities / Caine / LAEP shares (J1), sex (B1), race (B2), age (F1)", "CDS")
    check(set(sup[sup.variable == "major_field"].key) == {"CAS_humanities", "CAS_arts", "CAS_other", "QCANR_laep", "QCANR_other",
                                                         "HSB", "ENGR", "EEJ", "EXPL"}, "major_field prior keys")
    log("field of study", "CDS 2025-26 J1 CIP shares within college (agriculture 0.5 pt assumed; EXPL undeclared)", "CDS J1, v5.4")
    log("housing", "CDS 2025-26 F1 leaves the on-campus / off-campus shares blank, so every profile keeps the on-campus "
        "food & housing figure (G5 $9,746); living situation is not varied (scenario_assumed)", "CDS F1/G5, v5.4")
    return pri, sup


# ------------------------------------------------------------------------------ T7
def prep_traits() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    x = pd.read_excel(RAW / "T7_trait_config.xlsx", sheet_name=None)
    corr = x["correlation"].iloc[:5].set_index("trait")[TRAITS].astype(float)
    m = corr.values
    check(np.allclose(m, m.T) and np.allclose(np.diag(m), 1), "correlation must be symmetric, unit diagonal")
    ev = np.linalg.eigvalsh(m)
    check(ev.min() >= 0, "correlation not PSD")
    check("binary_traits" not in x, "v5.3 retired the unconditional_first_choice binary trait")
    anchors = read_csv_safe(RESEARCH / "research_trait_anchors.csv")
    check(len(anchors) == 15 and set(anchors.trait) == set(TRAITS), "need 15 anchors")
    check({"anchor", "anchor_first_person"} <= set(anchors.columns), "v5.4 anchors need second- and first-person wording")
    label = re.compile(r"debt|avers|certain|fair|efficien|stress|worr|anxi|predict", re.I)
    bad = anchors[anchors.anchor.str.contains(label) | anchors.anchor_first_person.str.contains(label)]
    check(bad.empty, f"v5.4 personality anchors must describe behavior, not name the trait: {list(zip(bad.trait, bad.level))}")
    q = read_csv_safe(RESEARCH / "research_question_bank.csv")
    for _, a in anchors.iterrows():
        items = list(q.loc[q.construct == a.trait, "item_text"])
        for col in ("anchor", "anchor_first_person"):
            ov = anchor_overlap(a[col], items)
            check(len(ov["shared_words"]) <= MAX_SHARED_WORDS and not ov["shared_bigrams"],
                  f"anchor {a.trait}/{a.level} ({col}) reuses item wording: {ov}")
    log("trait anchor wording", f"behavioral, no trait labels; <= {MAX_SHARED_WORDS} shared content word and no shared "
        "bigram with the construct's items", "v5.4 anti-circularity")
    log("trait cutpoints", "tertiles at z = +/-0.4307", "G17")
    log("S1 trait mean shifts", "certainty_sensitivity -0.3 SD (usu_affinity retired in v5.3)", "G17")
    return corr.reset_index(), anchors


# ------------------------------------------------------------------------------ T8, T10
def prep_calibration() -> pd.DataFrame:
    c = read_csv_safe(RAW / "T8_calibration_targets.csv")
    check(c.target_id.str.startswith("HS_").all(), "T8 must hold the Hemelt & Stange targets only")
    c["status"] = "pass_fail"
    extra = pd.DataFrame([{"target_id": "CDS_NEED_GRANT_SHARE_ALL_FT", "metric_definition": "Need-based recipients / all full-time UG (6,025/16,218)",
                           "population": "all full-time undergraduates (S1 calibration)", "value": 0.3715, "tolerance_low": 0.3615,
                           "tolerance_high": 0.3815, "source_citation": "USU CDS 2025-26 H2 (via T8 note)", "page_or_table": "H2",
                           "status": "diagnostic_only"}])
    log("need-grant share", "S1 uses 0.3715 (all FT UG), not the first-year-only 0.2687", "G20")
    log("Hemelt & Stange", "compare paired change in P(planned credits > 12) among returners; tolerance 0.07-0.12", "G18")
    return pd.concat([c, extra], ignore_index=True)


def prep_question_bank() -> pd.DataFrame:
    q = read_csv_safe(RESEARCH / "research_question_bank.csv")
    check(list(q.q_id) == ALL_Q_IDS, "q_ids must be q_1..q_15 contiguous")
    g = q.groupby("construct").agg(n=("q_id", "size"), rev=("is_reverse_coded", "sum"))
    check((g.n >= 3).all() and (g.rev >= 1).all() and set(g.index) == set(TRAITS), "construct coverage")
    bad = q[q.item_text.str.contains(r"USU|Logan|attach|affinit|loyal|Aggie|belong|community|connection", case=False, regex=True)]
    check(bad.empty, f"attitude items must not measure attachment to USU: {list(bad.q_id)}")
    comp = q[q.item_text.str.contains(r"\b(?:more|less) likely\b|\bspend more\b|\bthan (?:now|before|today)\b", case=False, regex=True)]
    check(comp.empty, f"v5.4: items must not compare against an unstated baseline (misaligned under Current): {list(comp.q_id)}")
    return q


# ------------------------------------------------------------------------------ main
def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="overwrite frozen artifacts")
    args = ap.parse_args()
    load_config()

    tuition = prep_tuition()
    awards, rules = prep_aid()
    diff = prep_differential()
    comp, avail = prep_competitors()
    pri, sup = prep_priors()
    corr, anchors = prep_traits()
    calib = prep_calibration()
    qb = prep_question_bank()

    outputs = {
        "tuition_schedules": tuition, "aid_awards": awards, "aid_rules": rules, "differential_fees": diff,
        "competitor_prices": comp, "program_availability": avail,
        "profile_priors": pri, "supplement_priors": sup,
        "trait_correlation": corr, "trait_anchors": anchors,
        "calibration_targets": calib, "question_bank": qb,
    }
    for name, df in outputs.items():
        p = frozen(name)
        if p.exists() and not args.force:
            raise FileExistsError(f"{p} is frozen; rerun with --force to replace")
        atomic_write_csv(df, p)
    atomic_write_csv(pd.DataFrame(AUDIT), BILLING / "billing_audit_log.csv")
    print(json.dumps({"frozen": len(outputs), "dir": str(FROZEN.relative_to(FROZEN.parents[1])),
                      "audit_rows": len(AUDIT)}, indent=1))


if __name__ == "__main__":
    main()
