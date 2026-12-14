"""Step 5A — stratified Sample 1 profile assembly (PROFILE_SEED). Undergraduates only.

Sample 1: 1,000 eligible continuing undergraduates allocated across the 6 2025 colleges (G11) by CDS 2025-26 J1
degree shares (see generate_traits.allocation). Candidates whose expected graduation term precedes Fall 2027 are
excluded and replaced (logged). v5.3 adds program_structure (major only / major + minor / double major; shares
scenario_assumed), a CDS part-time credit band, and CDS time-to-degree (B4-B21) for the graduation term.
A1-A6 deterministic archetypes are appended verbatim (program_structure = major_only).
Also writes data/profiles/cds_conformance.csv: realized profile shares next to their CDS 2025-26 targets.
Writes data/profiles/profiles.jsonl (canonical nested) and profiles.csv (flattened).
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
from scipy.stats import norm

from canonical_schema import (PROFILES, RESEARCH, TRAITS, atomic_write_csv, atomic_write_jsonl, frozen,
                              load_config, read_csv_safe)

TERMS = ["2027_SP", "2027_FA", "2028_SP", "2028_FA", "2029_SP", "2029_FA", "2030_SP", "2030_FA", "2031_SP", "2031_FA"]
# semesters completed before Spring 2027 by class standing (scenario_assumed; +/-1 for off-cycle students)
ELAPSED = {"Sophomore": (2, 3), "Junior": (4, 5), "Senior": (6, 7)}
PART_TIME_EXTRA_SEMESTERS = 2   # scenario_assumed: a 9-11 credit load stretches time to degree
COURSE_NAMES = {"required_prerequisite": "Required prerequisite in major (3 cr)", "elective": "Elective (3 cr)",
                "gen_ed": "General education course (3 cr)", "minor_course": "Course for your minor (3 cr)",
                "second_major_requirement": "Required course in your second major (3 cr)"}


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
        self.t = pd.concat([p.assign(src="T5"), s.assign(src="supplement")], ignore_index=True)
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
def household(rng, pr, debt_tol):
    can = draw_quant(rng, *pr.quant("S1", "ALL", "family_can_pay_annual_usd"))
    buf = draw_quant(rng, *pr.quant("S1", "ALL", "emergency_buffer_usd"))
    mult = draw_quant(rng, *pr.quant("S1", "ALL", "family_willing_multiplier"), step=0)
    borrow = draw_quant(rng, *pr.quant("S1", debt_tol, "student_willing_to_borrow_max_annual_usd"))
    return {
        "family_can_pay_range_annual_usd": can,
        "family_willing_to_pay_range_annual_usd": float(round(can * mult / 100) * 100),
        "student_willing_to_borrow_max": borrow,
        "emergency_buffer_usd": buf,
        "dependent_children": int(draw_cat(rng, *pr.cat("S1", "ALL", "dependent_children"))),
        "primary_payer": draw_cat(rng, *pr.cat("S1", "ALL", "primary_payer")),
    }


def work_hours(rng, cats, probs):
    b = draw_cat(rng, cats, probs)
    return 0 if b == "0" else int(rng.integers(5, 20)) if b == "1-19" else int(rng.integers(20, 31))


def traits_block(row):
    return {t: row[t] for t in TRAITS}


def debt_tolerance(rng, lvl):
    return "debt_averse" if lvl == "HIGH" or (lvl == "MODERATE" and rng.random() < 0.5) else "credit_tolerant"


def major_field_key(p):
    """Prior key for the field-of-study draw, consistent with flags already drawn (Caine arts, humanities, LAEP)."""
    ac = p["academic_and_school_context"]
    col = ac["primary_college"]
    if col == "CAS":
        if ac.get("differential_program") == "Caine School of the Arts":
            return "CAS_arts"
        return "CAS_humanities" if ac.get("humanities_subgroup_flag") else "CAS_other"
    if col == "QCANR":
        return "QCANR_laep" if ac.get("_laep") else "QCANR_other"
    return col


def assign_major_fields(profiles, pr, cfg):
    """v5.4: field of study from CDS 2025-26 J1 (degree shares by CIP within the college). A separate seeded stream, so
    every other profile draw is unchanged. Archetypes take their college's most common field."""
    rng = np.random.default_rng(cfg["seeds"]["profile_seed"] + cfg["sampling"]["major_field_seed_offset"])
    for p in profiles:
        ac = p["academic_and_school_context"]
        cats, probs = pr.cat("S1", major_field_key(p), "major_field")
        ac["major_field"] = cats[int(np.argmax(probs))] if p["synthetic_id"].startswith("A") else draw_cat(rng, cats, probs)
        ac.pop("_laep", None)


def assign_conditioning_arms(profiles, cfg):
    """v5.4 stereotype test (Argyle et al. 2023 demographic conditioning): within each college a seeded half of Sample 1
    is demographic_conditioned (sex, race/ethnicity, first-gen status and age band appear in the prompt); the rest stay
    full_conditioned (demographics-free, the headline arm). Odd strata alternate their extra profile so the arm is exactly
    share x N. Demographics remain independent of every other attribute, so the arm measures the model's demographic
    prior, not real group differences. Archetypes stay full_conditioned."""
    share = float(cfg["sampling"].get("demographic_arm_share", 0.0))
    rng = np.random.default_rng(cfg["seeds"]["profile_seed"] + cfg["sampling"]["demographic_arm_seed_offset"])
    s1 = [p for p in profiles if p["synthetic_id"].startswith("S1_")]
    target = int(round(share * len(s1)))
    by_col = {}
    for p in s1:
        by_col.setdefault(p["academic_and_school_context"]["primary_college"], []).append(p)
    cols = sorted(by_col, key=lambda c: cfg["sampling"]["sample1_colleges"].index(c))
    k = {c: int(np.floor(share * len(by_col[c]))) for c in cols}
    for c in [c for c in cols if share * len(by_col[c]) > k[c]][: target - sum(k.values())]:
        k[c] += 1
    for c in cols:
        grp = sorted(by_col[c], key=lambda p: p["synthetic_id"])
        pick = set(rng.permutation(len(grp))[: k[c]].tolist())
        for i, p in enumerate(grp):
            p["conditioning_arm"] = "demographic_conditioned" if i in pick else "full_conditioned"


def demographics(rng, pr):
    return {v: draw_cat(rng, *pr.cat("ALL", "ALL", v)) for v in ["sex", "race_ethnicity", "first_generation_status", "age_band"]}


def credit_load(rng, pr, col, structure):
    cats, probs = pr.cat("S1", col, "baseline_credits")
    if structure != "major_only":
        w = dict(zip(*pr.cat("S1", structure, "density_credit_load_weight")))
        probs = np.asarray(probs) * np.array([w[c] for c in cats])
    b = draw_cat(rng, cats, probs)
    return {"9-11": lambda: int(rng.integers(9, 12)), "12": lambda: 12, "13-14": lambda: int(rng.integers(13, 15)),
            "15": lambda: 15, "16+": lambda: int(rng.choice([16, 17, 18], p=[.6, .25, .15]))}[b]()


# ------------------------------------------------------------------------------ Sample 1
def s1_profile(rng, pr, awards, sid, col, tr, cfg):
    structure = draw_cat(rng, *pr.cat("S1", "ALL", "program_structure"))
    base = credit_load(rng, pr, col, structure)
    std_cats, std_p = pr.cat("S1", col, "class_standing")
    ttd_cats, ttd_p = pr.cat("S1", col, "time_to_degree_semesters")
    extra_p = 0.0 if structure == "major_only" else dict(zip(*pr.cat("S1", structure, "extra_semester_to_degree")))["yes"]
    while True:  # rejection loop: exclude pre-Fall 2027 graduates (G10)
        standing = draw_cat(rng, std_cats, std_p)
        ttd = int(draw_cat(rng, ttd_cats, ttd_p)) + int(rng.random() < extra_p) + (PART_TIME_EXTRA_SEMESTERS if base < 12 else 0)
        terms = min(len(TERMS), ttd - int(rng.integers(ELAPSED[standing][0], ELAPSED[standing][1] + 1)))
        if terms >= 2:
            break
        s1_profile.excluded[col] = s1_profile.excluded.get(col, 0) + 1
    gt60 = standing in ("Junior", "Senior")
    # differential exposure (G8): all credits at the student's division rate
    prog, rate, laep = None, 0.0, False
    cur = diff_table()
    if col in ("HSB", "EEJ", "ENGR"):
        prog = f"{col} UG {'upper' if gt60 else 'lower'}-division"
        rate = float(cur[(cur.college_id == col) & cur.program.str.contains("upper" if gt60 else "lower")].diff_rate_per_credit_usd.iloc[0])
    elif col == "CAS" and draw_cat(rng, *pr.cat("S1", "CAS", "differential_program")) == "arts_caine":
        prog, rate = "Caine School of the Arts", float(cur[cur.college_id == "CAS"].diff_rate_per_credit_usd.iloc[0])
    elif col == "QCANR" and (laep := draw_cat(rng, *pr.cat("S1", "QCANR", "differential_program")) == "laep") and gt60:
        prog, rate = "LAEP upper-division", float(cur[cur.college_id == "QCANR"].diff_rate_per_credit_usd.iloc[0])
    diff_credits = base if rate > 0 else 0
    role = "standard" if structure == "major_only" else draw_cat(rng, *pr.cat("S1", structure, "program_course_role"))
    if role == "standard":
        role = draw_cat(rng, *pr.cat("S1", standing, "marginal_course_role"))
    delays = role in ("required_prerequisite", "minor_course", "second_major_requirement") and \
        draw_cat(rng, *pr.cat("S1", role, "delays_graduation")) == "yes"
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
    hh = household(rng, pr, debt_tol)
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
            "program_structure": structure, "_laep": bool(laep),
            "baseline_credits": base, "differential_program": prog, "differential_credits": diff_credits,
            "marginal_course": {"name": COURSE_NAMES[role], "credits": 3, "role": role,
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
    within Sample 1 the lowest-capacity share (the CDS need-grant share) receives Pell. The lowest-capacity half of
    recipients receive the maximum award and the rest taper linearly to the minimum (rounded to $5). A separate seeded
    RNG breaks ties, so every pre-existing profile draw is unchanged. Archetypes A1-A6 are oracles: Pell = 0."""
    pc = cfg["billing"]["pell"]
    for p in profiles:
        p["household_financing"]["pell_grant_annual_full_time_usd"] = 0.0
        p["household_financing"]["pell_provenance"] = "deterministic_archetype" if p["synthetic_id"].startswith("A") else "scenario_assumed"
    if not pc.get("enabled", False):
        return
    rng = np.random.default_rng(cfg["seeds"]["profile_seed"] + pc["tiebreak_seed_offset"])
    pool = [p for p in profiles if p["synthetic_id"].startswith("S1_")]
    key = rng.random(len(pool))
    order = sorted(range(len(pool)), key=lambda i: (pool[i]["household_financing"]["family_can_pay_range_annual_usd"], key[i]))
    k = int(round(pc["recipient_share_s1"] * len(pool)))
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
    if set(traits["sample"]) != {"S1"}:
        raise ValueError(f"latent_traits.csv must hold Sample 1 only, got {sorted(set(traits['sample']))}")

    profiles = []
    for sid, row in traits.iterrows():
        p = s1_profile(rng, pr, awards, sid, row["stratum"], row, cfg)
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
            a["academic_and_school_context"].setdefault("program_structure", "major_only")
            if a["financial_aid_and_billing"]["award_id"] == "SCENARIO_PCT50":
                a["financial_aid_and_billing"]["aid_pct"] = 0.5
            profiles.append(a)

    assign_pell(profiles, cfg)
    assign_major_fields(profiles, pr, cfg)
    assign_conditioning_arms(profiles, cfg)
    atomic_write_jsonl(profiles, PROFILES / "profiles.jsonl")
    flat = pd.json_normalize(profiles)
    atomic_write_csv(flat, PROFILES / "profiles.csv")
    ex = pd.DataFrame([{"college": k, "excluded_pre_fall_2027_grads": v} for k, v in s1_profile.excluded.items()])
    atomic_write_csv(ex, PROFILES / "sample1_exclusions.csv")
    atomic_write_csv(cds_conformance(profiles, pr), PROFILES / "cds_conformance.csv")
    print("profiles", len(profiles), "| S1 excluded pre-Fall-2027 candidates:", dict(s1_profile.excluded))


def cds_conformance(profiles, pr):
    """Realized Sample 1 shares next to the CDS 2025-26 figure each prior was anchored on (sampling noise only)."""
    s1 = [p for p in profiles if p["synthetic_id"].startswith("S1_")]
    n = len(s1)
    share = lambda f: round(sum(1 for p in s1 if f(p)) / n, 4)
    ac = lambda p: p["academic_and_school_context"]
    fin = lambda p: p["financial_aid_and_billing"]
    rows = [
        ("out_of_state_billed (Nonresident + WUE)", share(lambda p: fin(p)["billed_residency"] != "Resident"), 0.30, "F1"),
        ("part_time (baseline < 12 credits)", share(lambda p: ac(p)["baseline_credits"] < 12), round(3375 / 20236, 4), "B1"),
        ("any institutional / non-need gift aid", share(lambda p: fin(p)["aid_type"] != "no_gift_aid"), round(9172 / 16218, 4), "H2 G + H2A N"),
        ("Pell (need-based grant) recipients", share(lambda p: p["household_financing"]["pell_grant_annual_full_time_usd"] > 0), 0.3715, "H2 E"),
        ("female (audit only)", share(lambda p: p["audit_only_demographics"]["sex"] == "female"), round(10842 / 20236, 4), "B1"),
        ("white (audit only)", share(lambda p: p["audit_only_demographics"]["race_ethnicity"] == "white"), round(16366 / 20236, 4), "B2"),
        ("age 25+ (audit only)", share(lambda p: p["audit_only_demographics"]["age_band"] == "25_plus"), 0.14, "F1"),
        ("humanities flag within CAS", round(sum(1 for p in s1 if ac(p)["humanities_subgroup_flag"]) /
                                             max(1, sum(1 for p in s1 if ac(p)["primary_college"] == "CAS")), 4), round(5 / 46, 4), "J1"),
    ]
    for col in ["CAS", "QCANR", "HSB", "ENGR", "EEJ", "EXPL"]:
        tgt = dict(zip(*pr.cat("S1", "ALL", "college_share")))[col]
        rows.append((f"college {col}", share(lambda p, c=col: ac(p)["primary_college"] == c), float(tgt), "J1 (EXPL assumed)"))
    for st in ["major_only", "major_plus_minor", "double_major"]:
        tgt = dict(zip(*pr.cat("S1", "ALL", "program_structure")))[st]
        rows.append((f"program {st}", share(lambda p, s=st: ac(p)["program_structure"] == s), float(tgt), "scenario_assumed (no CDS count)"))
    for arm in ("full_conditioned", "demographic_conditioned"):
        rows.append((f"conditioning arm {arm}", share(lambda p, a=arm: p["conditioning_arm"] == a), 0.5, "v5.4 design (not CDS)"))
    return pd.DataFrame(rows, columns=["measure", "profiles_share", "target", "cds_2025_26_item"]).assign(n=n)


if __name__ == "__main__":
    main()
