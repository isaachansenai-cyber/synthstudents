"""Step 5A — stratified dual-sample profile assembly (PROFILE_SEED).

Sample 1: 150 eligible continuing undergraduates per 2025 college (6 strata, G11). Candidates whose
expected graduation term precedes Fall 2027 are excluded and replaced (logged).
Sample 2: 100 Logan-admitted Utah seniors with offers (incl. $0) per feeder school; household
budgets depend on household income only, never on school affluence.
A1-A6 deterministic archetypes are appended verbatim.
Writes data/profiles/profiles.jsonl (canonical nested) and profiles.csv (flattened).
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
from scipy.stats import norm

from canonical_schema import (PROFILES, RESEARCH, TRAITS, atomic_write_csv, atomic_write_jsonl, frozen,
                              load_config, read_csv_safe)

TERMS = ["2027_SP", "2027_FA", "2028_SP", "2028_FA", "2029_SP", "2029_FA", "2030_SP", "2030_FA"]
CLIFFS = [3.50, 3.60, 3.80, 3.95]


_DIFF = None


def diff_table():
    global _DIFF
    if _DIFF is None:
        d = read_csv_safe(frozen("differential_fees"))
        _DIFF = d[d.applies_under == "Current_Schedule"]
    return _DIFF


class Priors:
    def __init__(self):
        p = read_csv_safe(frozen("profile_priors"))
        s = read_csv_safe(frozen("supplement_priors"))
        self.t = pd.concat([p.assign(src="T5_T6"), s.assign(src="supplement")], ignore_index=True)
        self.t["key"] = self.t["key"].astype(str)
        self.g = {k: g for k, g in self.t.groupby(["sample", "key", "variable"])}
        self._cat, self._q = {}, {}

    def cat(self, sample, key, var):
        k = (sample, key, var)
        if k not in self._cat:
            q = self.g[k]  # KeyError if missing
            self._cat[k] = (list(q.category.astype(str)), q.probability.astype(float).values)
        return self._cat[k]

    def quant(self, sample, key, var):
        k = (sample, key, var)
        if k not in self._q:
            q = self.g[k].iloc[0]
            self._q[k] = (float(q.p10), float(q.p50), float(q.p90))
        return self._q[k]


def draw_cat(rng, cats, probs):
    return cats[rng.choice(len(cats), p=np.asarray(probs) / np.sum(probs))]


def draw_quant(rng, p10, p50, p90, step=100.0):
    lo, hi = max(0.0, p10 - (p50 - p10) * 0.5), p90 + (p90 - p50) * 0.5
    v = np.interp(rng.random(), [0, .1, .5, .9, 1], [lo, p10, p50, p90, hi])
    return float(round(v / step) * step) if step else float(v)


def ordered_draw(z, cats, probs):
    """Map a standard-normal draw onto ordered categories (Gaussian copula)."""
    edges = norm.ppf(np.cumsum(probs)[:-1] / np.sum(probs))
    return cats[int(np.searchsorted(edges, z))]


# ------------------------------------------------------------------------------ shared pieces
def household(rng, pr, sample, key_income, debt_tol):
    if sample == "S1":
        can = draw_quant(rng, *pr.quant("S1", "ALL", "family_can_pay_annual_usd"))
        buf = draw_quant(rng, *pr.quant("S1", "ALL", "emergency_buffer_usd"))
        wh_cat = None
    else:
        can = draw_quant(rng, *pr.quant("S2", key_income, "family_can_pay_annual_usd"))
        buf = draw_quant(rng, *pr.quant("S2", key_income, "emergency_buffer_usd"))
    mult = draw_quant(rng, *pr.quant(sample, "ALL", "family_willing_multiplier"), step=0)
    borrow = draw_quant(rng, *pr.quant(sample, debt_tol, "student_willing_to_borrow_max_annual_usd"))
    return {
        "family_can_pay_range_annual_usd": can,
        "family_willing_to_pay_range_annual_usd": float(round(can * mult / 100) * 100),
        "student_willing_to_borrow_max": borrow,
        "emergency_buffer_usd": buf,
        "dependent_children": int(draw_cat(rng, *pr.cat(sample, "ALL", "dependent_children"))),
        "primary_payer": draw_cat(rng, *pr.cat(sample, "ALL", "primary_payer")),
    }


def work_hours(rng, cats, probs):
    b = draw_cat(rng, cats, probs)
    return 0 if b == "0" else int(rng.integers(5, 20)) if b == "1-19" else int(rng.integers(20, 31))


def traits_block(row):
    d = {t: row[t] for t in TRAITS}
    d["unconditional_first_choice"] = bool(row["unconditional_first_choice"])
    d["parent_hard_constraints"] = bool(row["parent_hard_constraints"])
    return d


def debt_tolerance(rng, lvl):
    return "debt_averse" if lvl == "HIGH" or (lvl == "MODERATE" and rng.random() < 0.5) else "credit_tolerant"


def demographics(rng, pr):
    return {v: draw_cat(rng, *pr.cat("ALL", "ALL", v)) for v in ["sex", "race_ethnicity", "first_generation_status"]}


# ------------------------------------------------------------------------------ Sample 1
def s1_profile(rng, pr, awards, sid, col, tr, cfg):
    std_cats, std_p = pr.cat("S1", col, "class_standing")
    order = ["Senior", "Junior", "Sophomore"]
    std_p = [dict(zip(std_cats, std_p))[c] for c in order]
    t_cats, t_p = pr.cat("S1", col, "terms_to_graduation")
    rho = 0.8
    while True:  # rejection loop: exclude pre-Fall 2027 graduates (G10)
        z1 = rng.standard_normal()
        z2 = rho * z1 + np.sqrt(1 - rho ** 2) * rng.standard_normal()
        standing = ordered_draw(z1, order, std_p)
        bucket = ordered_draw(z2, t_cats, t_p)
        lo = {"<=2": 1, "3-4": 3, "5-6": 5, "7+": 7}[bucket]
        terms = lo + int(rng.integers(0, 2))
        if terms >= 2:
            break
        s1_profile.excluded[col] = s1_profile.excluded.get(col, 0) + 1
    gt60 = standing in ("Junior", "Senior")
    cr_bucket = draw_cat(rng, *pr.cat("S1", col, "baseline_credits"))
    base = {"12": 12, "13-14": int(rng.integers(13, 15)), "15": 15,
            "16+": int(rng.choice([16, 17, 18], p=[.6, .25, .15]))}[cr_bucket]
    # differential exposure (G8): all credits at the student's division rate
    prog, rate = None, 0.0
    cur = diff_table()
    if col in ("HSB", "EEJ", "ENGR"):
        prog = f"{col} UG {'upper' if gt60 else 'lower'}-division"
        rate = float(cur[(cur.college_id == col) & cur.program.str.contains("upper" if gt60 else "lower")].diff_rate_per_credit_usd.iloc[0])
    elif col == "CAS" and draw_cat(rng, *pr.cat("S1", "CAS", "differential_program")) == "arts_caine":
        prog, rate = "Caine School of the Arts", float(cur[cur.college_id == "CAS"].diff_rate_per_credit_usd.iloc[0])
    elif col == "QCANR" and draw_cat(rng, *pr.cat("S1", "QCANR", "differential_program")) == "laep" and gt60:
        prog, rate = "LAEP upper-division", float(cur[cur.college_id == "QCANR"].diff_rate_per_credit_usd.iloc[0])
    diff_credits = base if rate > 0 else 0
    role = draw_cat(rng, *pr.cat("S1", standing, "marginal_course_role"))
    delays = role == "required_prerequisite" and draw_cat(rng, *pr.cat("S1", "required_prerequisite", "delays_graduation")) == "yes"
    names = {"required_prerequisite": "Required prerequisite in major (3 cr)", "elective": "Elective (3 cr)",
             "gen_ed": "General education course (3 cr)"}
    residency = draw_cat(rng, *pr.cat("S1", col, "residency"))
    aid_type = draw_cat(rng, *pr.cat("S1", col, "aid_type"))
    award_id = {"no_gift_aid": "RES_L5_NONE" if residency == "Resident" else "NR_NONE"}.get(aid_type)
    if award_id is None:
        award_id = draw_cat(rng, *pr.cat("S1", aid_type, "award_id"))
    aw = awards.get(award_id, {})
    hh_draw = rng.random()
    cap_draw = rng.random()
    debt_tol = debt_tolerance(rng, tr["debt_aversion"])
    wh = work_hours(rng, *pr.cat("S1", col, "work_hours_per_week"))
    shift = draw_cat(rng, *pr.cat("S1", "ALL", "shift_flexibility"))
    hh = household(rng, pr, "S1", None, debt_tol)
    return {
        "synthetic_id": sid, "sample_id": "sample1_continuing_ug", "conditioning_arm": "full_conditioned",
        "data_provenance_tag": "scenario_assumed",
        "simulation_config": {"toggles": {
            "shift_flexibility": shift, "debt_tolerance": debt_tol,
            "transition_aid": "hold_harmless_2yr_continuing" if hh_draw < cfg["experiment"]["hold_harmless_share_s1"] else "none",
            "merit_waiver_cap": "capped_at_12_credits" if cap_draw < cfg["experiment"]["waiver_cap_share"] else "uncapped"}},
        "academic_and_school_context": {
            "primary_college": col,
            "humanities_subgroup_flag": bool(col == "CAS" and draw_cat(rng, *pr.cat("S1", "CAS", "humanities_subgroup")) == "yes"),
            "class_standing": standing, "completed_credits_over_60": gt60,
            "expected_graduation_term": TERMS[terms - 1], "terms_to_graduation_from_2027_SP": terms,
            "baseline_credits": base, "differential_program": prog, "differential_credits": diff_credits,
            "marginal_course": {"name": names[role], "credits": 3, "role": role,
                                "delays_prereq_or_graduation": bool(delays),
                                "graduation_delay_semesters_if_dropped": 1 if delays else 0,
                                "is_differential": diff_credits > 0}},
        "financial_aid_and_billing": {
            "billed_residency": residency, "aid_type": aid_type, "award_id": award_id,
            "annual_or_sem_gift_aid_usd": aw.get("amount_usd_annual") if aid_type == "fixed_dollar" else None,
            "aid_pct": aw.get("pct") if aid_type == "percentage_of_eligible_tuition" else None,
            "covered_fees": aw.get("covers", "tuition"),
            "min_credits_for_renewal": aw.get("min_credits_for_renewal"),
            "residency_establishment_allowed": residency == "Nonresident",
            "offer_certainty_type": aw.get("offer_certainty_type", "one_year_conditional"),
            "housing_and_food_usd": cfg["billing"]["housing_usu_logan_yr"],
            "differential_rate_per_credit_usd": rate,
            "aid_provenance": aw.get("provenance", "scenario_assumed")},
        "household_financing": {**hh, "work_hours_per_week": wh},
    }


s1_profile.excluded = {}


# ------------------------------------------------------------------------------ Sample 2
def ladder(gpa, awards):
    for aid in ["RES_L1_SCHOLAR", "RES_L2_MERIT", "RES_L3_LANDGRANT", "RES_L4_TRUSTEE", "RES_L5_NONE"]:
        a = awards[aid]
        if a["gpa_min"] - 1e-9 <= gpa <= a["gpa_max"] + 0.0099:
            return aid
    return "RES_L5_NONE"


def draw_gpa(rng, pr):
    cats, p = pr.cat("S2", "ALL", "cds_hs_gpa_bin_share_enrolled_first_year")
    b = draw_cat(rng, cats, p)
    if b == "4.00":
        return 4.00
    if b.startswith("<"):
        return round(float(rng.uniform(0.5, 0.99)), 2)
    lo, hi = (float(x) for x in b.split("-"))
    return round(float(rng.uniform(lo, hi + 0.0099)) // 0.01 * 0.01, 2)


def s2_profile(rng, pr, awards, sid, school, tr, cfg):
    gpa = draw_gpa(rng, pr)
    award_id = ladder(gpa, awards)
    aw = awards[award_id]
    ce_b = draw_cat(rng, *pr.cat("S2", school["school_id"], "concurrent_enrollment_credits"))
    ce = {"0": 0, "1-11": int(rng.integers(1, 12)), "12-29": int(rng.integers(12, 30)), "30+": int(rng.integers(30, 46))}[ce_b]
    income = draw_cat(rng, *pr.cat("S2", school["school_id"], "household_income_tier"))
    college = draw_cat(rng, *pr.cat("S2", "ALL", "intended_college"))
    cur = diff_table()
    prog, rate = None, 0.0
    if college in ("HSB", "EEJ", "ENGR"):
        prog = f"{college} UG lower-division"
        rate = float(cur[(cur.college_id == college) & cur.program.str.contains("lower")].diff_rate_per_credit_usd.iloc[0])
    elif college == "CAS" and draw_cat(rng, *pr.cat("S2", "CAS", "differential_program")) == "arts_caine":
        prog, rate = "Caine School of the Arts", float(cur[cur.college_id == "CAS"].diff_rate_per_credit_usd.iloc[0])
    deferral = draw_cat(rng, *pr.cat("S2", school["school_id"], "deferral_status"))
    debt_tol = debt_tolerance(rng, tr["debt_aversion"])
    wh = work_hours(rng, *pr.cat("S2", "ALL", "work_hours_per_week"))
    shift = draw_cat(rng, *pr.cat("S2", "ALL", "shift_flexibility"))
    cap_draw = rng.random()
    hh = household(rng, pr, "S2", income, debt_tol)
    band = {"RES_L1_SCHOLAR": "Scholar 3.95-4.00", "RES_L2_MERIT": "Merit 3.80-3.94", "RES_L3_LANDGRANT": "Land Grant 3.60-3.79",
            "RES_L4_TRUSTEE": "Trustee 3.50-3.59", "RES_L5_NONE": "No GPA-only award (<3.50)"}[award_id]
    return {
        "synthetic_id": sid, "sample_id": "sample2_utah_admit_senior", "conditioning_arm": "full_conditioned",
        "data_provenance_tag": "scenario_assumed",
        "simulation_config": {"toggles": {
            "shift_flexibility": shift, "debt_tolerance": debt_tol, "transition_aid": "none",
            "merit_waiver_cap": "capped_at_12_credits" if cap_draw < cfg["experiment"]["waiver_cap_share"] else "uncapped"}},
        "academic_and_school_context": {
            "school_id": school["school_id"], "school_name": school["name"], "region_stratum": school["region_stratum"],
            "travel_time_to_logan_min": float(school["drive_time_to_logan_min"]),
            "can_live_at_home": str(school["can_live_at_home_logan"]).lower() == "yes",
            "school_admit_volume_tier": school["admit_volume_tier"],
            "school_historical_yield_tier": school["historical_yield_tier"],
            "district_affluence_tier": school["district_affluence_tier"],
            "unweighted_hs_gpa": gpa, "gpa_scholarship_band": band,
            "gpa_cliff_flag": any(abs(gpa - c) <= 0.03 + 1e-9 for c in CLIFFS),
            "offer_provenance": "published_gpa_ladder", "degree_applicable_concurrent_credits": ce,
            "intended_college": college, "differential_program": prog,
            "baseline_credits": 15, "differential_credits": 15 if rate > 0 else 0,
            "pre_existing_deferral_plan": deferral},
        "financial_aid_and_billing": {
            "billed_residency": "Resident", "aid_type": aw["aid_type"], "award_id": award_id,
            "annual_or_sem_gift_aid_usd": float(aw["amount_usd_annual"]), "aid_pct": None,
            "covered_fees": aw["covers"], "min_credits_for_renewal": aw.get("min_credits_for_renewal"),
            "residency_establishment_allowed": False, "offer_certainty_type": aw["offer_certainty_type"],
            "housing_and_food_usd": cfg["billing"]["housing_usu_logan_yr"],
            "differential_rate_per_credit_usd": rate, "aid_provenance": aw["provenance"],
            "household_income_tier": income},
        "household_financing": {**hh, "work_hours_per_week": wh},
    }


# ------------------------------------------------------------------------------ main
def clean(v):
    if isinstance(v, float) and np.isnan(v):
        return None
    if isinstance(v, (np.floating,)):
        return float(v)
    if isinstance(v, (np.integer,)):
        return int(v)
    return v


def assign_pell(profiles, cfg):
    """G23 post-pass (scenario_assumed). Profiles carry no SAI, so ability to pay is proxied by family_can_pay:
    within each sample the lowest-capacity share (the CDS need-grant share) receives Pell. The lowest-capacity half of
    recipients receive the maximum award and the rest taper linearly to the minimum (rounded to $5). A separate seeded
    RNG breaks ties, so every pre-existing profile draw is unchanged. Archetypes A1-A6 are oracles: Pell = 0."""
    pc = cfg["billing"]["pell"]
    for p in profiles:
        p["household_financing"]["pell_grant_annual_full_time_usd"] = 0.0
        p["household_financing"]["pell_provenance"] = "deterministic_archetype" if p["synthetic_id"].startswith("A") else "scenario_assumed"
    if not pc.get("enabled", False):
        return
    rng = np.random.default_rng(cfg["seeds"]["profile_seed"] + pc["tiebreak_seed_offset"])
    for prefix, share in [("S1_", pc["recipient_share_s1"]), ("S2_", pc["recipient_share_s2"])]:
        pool = [p for p in profiles if p["synthetic_id"].startswith(prefix)]
        key = rng.random(len(pool))
        order = sorted(range(len(pool)), key=lambda i: (pool[i]["household_financing"]["family_can_pay_range_annual_usd"], key[i]))
        k = int(round(share * len(pool)))
        n_max = int(round(pc["max_award_share_of_recipients"] * k))
        hi, lo = float(pc["max_award_2026_27"]), float(pc["min_award_2026_27"])
        for rank, i in enumerate(order[:k]):
            if rank < n_max:
                amt = hi
            else:
                frac = (rank - n_max) / max(1, k - n_max - 1)
                amt = round((hi - frac * (hi - lo)) / 5) * 5
            pool[i]["household_financing"]["pell_grant_annual_full_time_usd"] = float(amt)


def main() -> None:
    cfg = load_config()
    rng = np.random.default_rng(cfg["seeds"]["profile_seed"])
    pr = Priors()
    aw = read_csv_safe(frozen("aid_awards"))
    awards = {r.award_id: {k: clean(v) for k, v in r.items()} for _, r in aw.iterrows()}
    awards["NR_NONE"] = {"aid_type": "no_gift_aid", "covers": "tuition", "offer_certainty_type": "one_year_conditional",
                         "provenance": "empirically_verified"}
    traits = read_csv_safe(PROFILES / "latent_traits.csv").set_index("synthetic_id")
    schools = read_csv_safe(frozen("s2_schools")).set_index("school_id", drop=False)

    profiles = []
    for sid, row in traits.iterrows():
        if row["sample"] == "S1":
            p = s1_profile(rng, pr, awards, sid, row["stratum"], row, cfg)
        else:
            p = s2_profile(rng, pr, awards, sid, schools.loc[row["stratum"]], row, cfg)
        p["latent_traits"] = traits_block(row)
        p["audit_only_demographics"] = demographics(rng, pr)
        profiles.append(p)
    if cfg["sampling"]["include_archetypes_a1_a6"]:
        arch = json.load(open(RESEARCH / "continuing_archetypes_a1_a6.json", encoding="utf-8"))
        for a in arch:
            a = {k: v for k, v in a.items() if k not in ("expected", "spec_reference", "calc_notes")}
            a["simulation_config"] = {"toggles": a["simulation_config"]["toggles"]}
            a["academic_and_school_context"]["differential_program"] = "HSB UG upper-division" if a["academic_and_school_context"]["differential_credits"] else None
            a["academic_and_school_context"]["marginal_course"]["is_differential"] = a["academic_and_school_context"]["differential_credits"] > 0
            if a["financial_aid_and_billing"]["award_id"] == "SCENARIO_PCT50":
                a["financial_aid_and_billing"]["aid_pct"] = 0.5
            profiles.append(a)

    assign_pell(profiles, cfg)
    atomic_write_jsonl(profiles, PROFILES / "profiles.jsonl")
    flat = pd.json_normalize(profiles)
    atomic_write_csv(flat, PROFILES / "profiles.csv")
    ex = pd.DataFrame([{"college": k, "excluded_pre_fall_2027_grads": v} for k, v in s1_profile.excluded.items()])
    atomic_write_csv(ex, PROFILES / "sample1_exclusions.csv")
    print("profiles", len(profiles), "| S1 excluded pre-Fall-2027 candidates:", dict(s1_profile.excluded))


if __name__ == "__main__":
    main()
