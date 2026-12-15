"""v5.3: CDS 2025-26 anchoring, 1,000-student allocation, program structure and policy-tradeoff attitude items."""
import re
from collections import Counter

import pandas as pd

from canonical_schema import (BILLING, PROFILES, PROGRAM_STRUCTURES, TRAITS, frozen, load_config, read_csv_safe,
                              read_jsonl)


def s1_profiles():
    return [p for p in read_jsonl(PROFILES / "profiles.jsonl") if p["synthetic_id"].startswith("S1_")]


def test_allocation_follows_cds_degree_shares():
    from generate_traits import allocation
    cfg = load_config()
    alloc = allocation(cfg)
    assert sum(alloc.values()) == cfg["sampling"]["sample1_total_n"] == 1000
    assert alloc == {"CAS": 432, "QCANR": 37, "HSB": 122, "ENGR": 94, "EEJ": 235, "EXPL": 80}
    got = Counter(p["academic_and_school_context"]["primary_college"] for p in s1_profiles())
    assert dict(got) == alloc


def test_profile_shares_track_cds_targets():
    c = read_csv_safe(PROFILES / "cds_conformance.csv")
    cds = c[~c.cds_2025_26_item.str.startswith("scenario")]
    # 1,000 draws: allow ~3 binomial SE (0.015 at p=0.5) plus rounding
    assert ((cds.profiles_share - cds.target).abs() <= 0.03).all(), cds.to_string()


def test_costs_match_cds_g1():
    t = read_csv_safe(frozen("tuition_schedules"))
    r = t[(t.policy_model == "Current_Schedule") & (t.credits == 12)].set_index("residency")
    assert abs(2 * r.loc["Resident", "tuition_usd"] - 8272) <= 1
    assert abs(2 * r.loc["Nonresident", "tuition_usd"] - 25717) <= 1
    assert abs(2 * r.loc["Resident", "mandatory_fees_usd"] - 793) <= 1
    assert load_config()["billing"]["housing_usu_logan_yr"] == 9746


def test_program_structure_present_and_effective():
    ps = s1_profiles()
    st = Counter(p["academic_and_school_context"]["program_structure"] for p in ps)
    assert set(st) == set(PROGRAM_STRUCTURES)
    roles = Counter((p["academic_and_school_context"]["program_structure"], p["academic_and_school_context"]["marginal_course"]["role"]) for p in ps)
    assert roles[("major_plus_minor", "minor_course")] > 0 and roles[("double_major", "second_major_requirement")] > 0
    assert not any(r in ("minor_course", "second_major_requirement") for (s, r) in roles if s == "major_only")
    arch = [p for p in read_jsonl(PROFILES / "profiles.jsonl") if p["synthetic_id"].startswith("A")]
    assert all(p["academic_and_school_context"]["program_structure"] == "major_only" for p in arch)


def test_part_time_band_and_renewal_flag():
    recs = read_jsonl(BILLING / "scenario_ledgers.jsonl")
    pt = [r for r in recs if r["academic_and_school_context"]["baseline_credits"] < 12]
    assert pt and all(9 <= r["academic_and_school_context"]["baseline_credits"] <= 11 for r in pt)
    for r in pt:
        base = next(o for o in r["decision_options"] if o["option_id"] == "USU_BASELINE")
        assert base["below_full_time"]
        aid = r["financial_aid_and_billing"]["aid_type"] != "no_gift_aid" and r["financial_aid_and_billing"].get("min_credits_for_renewal")
        assert base["award_renewal_risk"] == bool(aid)


def test_traits_are_policy_tradeoff_constructs():
    assert TRAITS == ["debt_aversion", "certainty_sensitivity", "fairness_sensitivity", "credit_efficiency", "planning_stress"]
    for p in read_jsonl(PROFILES / "profiles.jsonl"):
        assert set(p["latent_traits"]) == set(TRAITS)


def test_question_bank_is_15_tradeoff_items_without_usu_attachment():
    q = read_csv_safe(frozen("question_bank"))
    assert len(q) == 15 and set(q.construct) == set(TRAITS)
    g = q.groupby("construct").agg(n=("q_id", "size"), rev=("is_reverse_coded", "sum"))
    assert (g.n == 3).all() and (g.rev == 1).all()
    assert not q.item_text.str.contains(r"USU|Logan|attach|affinit|loyal|Aggie|belong|community|connection", case=False).any()
    text = " ".join(q.item_text).lower()
    for topic in ["only for the credits i need to graduate", "minor or a second major", "stressful"]:
        assert topic in text, topic


def test_prompts_have_program_line_and_no_first_choice_line():
    from prompt_builder import build_messages
    recs = read_jsonl(BILLING / "scenario_ledgers.jsonl")
    for r in recs[::97]:
        _, txt = build_messages(r)
        assert "- program: " in txt and "unconditional first choice" not in txt
        assert not re.search(r"usu affinity|program fit priority", txt, re.I)
