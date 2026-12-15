"""Billing-engine oracle: A1-A6 hand-computed bills (R7) and core invariants."""
import json

import billing_engine as be
from canonical_schema import PROFILES, RESEARCH, read_jsonl


def test_archetype_oracle_exact():
    assert be.archetype_oracle() == []


def test_spec_anchor_bills():
    u = be.USU_T
    assert u.total("Model_A_Per_Credit", "Resident", 12) == 4646.0
    assert u.total("Model_A_Per_Credit", "Resident", 15) == 5407.0
    assert u.total("Current_Schedule", "Resident", 15) == u.total("Current_Schedule", "Resident", 12) == 4532.42
    assert not any(k[0] == "Model_B_Pooled_Plateau" for k in u.t)   # USU-published plans only


def test_current_schedule_delta_zero_and_pairing():
    profs = read_jsonl(PROFILES / "profiles.jsonl")[:200]
    for p in profs:
        r = be.ledger_record(p, "Current_Schedule", "original_letter")
        b = r["financial_aid_and_billing"]["billing_deterministic"]
        assert b["effective_delta_baseline_usd"] == 0.0
        assert b["current_net_bill_baseline"] == b["active_net_bill_baseline"]
        assert all(o["option_id"] for o in r["decision_options"])


def test_hold_harmless_never_increases_bill():
    for p in read_jsonl(PROFILES / "profiles.jsonl"):
        if p["sample_id"] != "sample1_continuing_ug":
            continue
        tg = dict(p["simulation_config"]["toggles"], transition_aid="hold_harmless_2yr_continuing")
        b = be.s1_billing(p, "Model_A_Per_Credit", tg)
        assert b["effective_delta_baseline_usd"] <= 0.0


def test_pell_prorated_and_reduces_uncovered_only():
    """G23: Pell is prorated by min(1, credits/12), never touches the institutional delta, and lowers 'uncovered'."""
    from billing_engine import pell, s1_billing, s1_options
    from canonical_schema import PROFILES, read_jsonl
    hh = {"pell_grant_annual_full_time_usd": 7395.0}
    assert pell(hh, 15, 2) == 3697.5 and pell(hh, 12, 2) == 3697.5 and pell(hh, 9, 2) == 2773.13 and pell(hh, 0, 2) == 0.0
    profiles = read_jsonl(PROFILES / "profiles.jsonl")
    p = next(x for x in profiles if x["synthetic_id"].startswith("S1_") and x["household_financing"]["pell_grant_annual_full_time_usd"] > 0)
    bill = s1_billing(p, "Model_A_Per_Credit")
    opts = s1_options(p, bill)
    q = __import__("copy").deepcopy(p)
    q["household_financing"]["pell_grant_annual_full_time_usd"] = 0.0
    bill0 = s1_billing(q, "Model_A_Per_Credit")
    opts0 = s1_options(q, bill0)
    assert bill == bill0                                   # billing (and the delta) unchanged by Pell
    for o, o0 in zip(opts, opts0):
        if "shortfall_vs_family_plus_borrowing_sem_usd" in o:
            assert o["shortfall_vs_family_plus_borrowing_sem_usd"] <= o0["shortfall_vs_family_plus_borrowing_sem_usd"]


def test_pell_shares_and_archetypes():
    from canonical_schema import PROFILES, read_jsonl
    ps = read_jsonl(PROFILES / "profiles.jsonl")
    share = lambda pre: sum(p["household_financing"]["pell_grant_annual_full_time_usd"] > 0 for p in ps if p["synthetic_id"].startswith(pre)) / \
        sum(p["synthetic_id"].startswith(pre) for p in ps)
    assert abs(share("S1_") - 0.3715) < 0.002
    assert all(p["household_financing"]["pell_grant_annual_full_time_usd"] == 0 for p in ps if p["synthetic_id"].startswith("A"))


def test_attitude_noise_plan_is_person_keyed_and_deterministic():
    import response_noise as rn
    a, b = rn.plan("S1_CAS_0050"), rn.plan("S1_CAS_0050")
    assert a == b and a["style"] in rn.STYLE_TEXT
    assert all(abs(v) in (1, 2) for v in a["item_shifts"].values())


# ------------------------------------------------------------------------------ undergraduate-only edge cases
def test_profiles_and_ledgers_are_sample1_only():
    from canonical_schema import BILLING, PROFILES, SAMPLE_ID, read_jsonl
    ps = read_jsonl(PROFILES / "profiles.jsonl")
    assert len(ps) == 1006 and all(p["sample_id"] == SAMPLE_ID for p in ps)   # 1,000 sampled + A1-A6
    assert all(p["synthetic_id"].startswith(("S1_", "A")) for p in ps)
    assert all("parent_hard_constraints" not in p["latent_traits"] for p in ps)
    recs = read_jsonl(BILLING / "scenario_ledgers.jsonl")
    assert len(recs) == 2 * len(ps) and all("competing_options" not in r for r in recs)
    ids = {o["option_id"] for r in recs for o in r["decision_options"]}
    assert ids <= {"USU_BASELINE", "USU_MINUS1", "STOPOUT", "XFER_U_of_U", "XFER_UVU", "XFER_Weber_State"}


def test_ledger_record_refuses_other_samples():
    import copy
    import pytest
    import billing_engine as be
    from canonical_schema import PROFILES, read_jsonl
    p = copy.deepcopy(read_jsonl(PROFILES / "profiles.jsonl")[0])
    p["sample_id"] = "sample2_utah_admit_senior"
    with pytest.raises(ValueError):
        be.ledger_record(p, "Current_Schedule", "original_letter")


def test_transfer_alternative_is_cheapest_available_four_year_with_zero_grants():
    import billing_engine as be
    from canonical_schema import COLLEGE_FAMILY, PROFILES, TRANSFER_INSTITUTIONS, read_jsonl
    assert set(be.COMP.c.institution_id) == {"USU_Logan", *TRANSFER_INSTITUTIONS}
    for p in read_jsonl(PROFILES / "profiles.jsonl")[:200]:
        ac = p["academic_and_school_context"]
        opts = be.s1_options(p, be.s1_billing(p, "Model_A_Per_Credit"))
        x = [o for o in opts if o["option_id"].startswith("XFER_")]
        avail = [i for i in TRANSFER_INSTITUTIONS if be.COMP.available(i, ac["primary_college"])]
        assert len(x) == (1 if avail else 0)
        if x:
            assert x[0]["grants_sem_usd"] == 0.0 and x[0]["option_id"].removeprefix("XFER_") in avail
        if COLLEGE_FAMILY[ac["primary_college"]] == "Agriculture_Natural_Resources":
            assert not x                                    # UVU "partial" (minor only) does not count; U of U, Weber "no"


def test_config_has_no_sample2_settings():
    from canonical_schema import load_config
    cfg = load_config()
    flat = json.dumps(cfg)
    for key in ["sample2", "pilot", "recipient_share_s2", "at_home_living_cost", "commute_max"]:
        assert key not in flat, key


def test_prompts_have_no_senior_content():
    import re
    from canonical_schema import BILLING, read_jsonl
    from prompt_builder import build_messages
    recs = read_jsonl(BILLING / "scenario_ledgers.jsonl")
    pat = re.compile(r"senior|high school|parent|guardian|Sample 2|SLCC|Snow|no_college|deferral|GPA", re.I)
    for r in recs[::50]:
        _, txt = build_messages(r)
        hits = [m.group(0) for m in pat.finditer(txt)]
        # "Senior" survives only as a class-standing value for continuing students
        assert all(h == "Senior" for h in hits), (r["synthetic_id"], hits)


def test_prompt_builder_refuses_other_samples():
    import copy
    import pytest
    from canonical_schema import BILLING, read_jsonl
    from prompt_builder import build_messages
    r = copy.deepcopy(read_jsonl(BILLING / "scenario_ledgers.jsonl")[0])
    r["sample_id"] = "sample2_utah_admit_senior"
    with pytest.raises(ValueError):
        build_messages(r)


def test_transfer_price_by_residency_switch():
    """Adopted 2026-12-14: an out-of-state student sees each school's T4 nonresident price (WUE: the school's WUE line
    where one exists). Residents keep the resident price."""
    import billing_engine as be
    assert be.B.get("transfer_price_by_residency") is True
    c = be.COMP
    assert c.tuition_fees_sem("Weber_State", 15) == c.tuition_fees_sem("Weber_State", 15, residency="Resident")
    assert c.tuition_fees_sem("UVU", 12, residency="Nonresident") == 9454.00 + 334.55
    assert c.tuition_fees_sem("Weber_State", 15, upper=False, residency="Nonresident") == 16756 / 2
    assert c.tuition_fees_sem("Weber_State", 15, upper=True, residency="Nonresident") == 17156 / 2
    assert c.tuition_fees_sem("U_of_U", 15, residency="Nonresident") == 32932 / 2
    assert c.tuition_fees_sem("U_of_U", 15, residency="WUE") == 15720 / 2
    assert c.tuition_fees_sem("UVU", 15, residency="WUE") == c.tuition_fees_sem("UVU", 15, residency="Nonresident")
    for inst in ("U_of_U", "UVU", "Weber_State"):
        assert c.tuition_fees_sem(inst, 15, residency="Nonresident") > c.tuition_fees_sem(inst, 15)


def test_ledger_transfer_prices_follow_residency():
    import billing_engine as be
    from canonical_schema import BILLING, read_jsonl
    for r in read_jsonl(BILLING / "scenario_ledgers.jsonl")[:400]:
        x = [o for o in r["decision_options"] if o["option_id"].startswith("XFER_")]
        if not x:
            continue
        res, inst = r["financial_aid_and_billing"]["billed_residency"], x[0]["option_id"][5:]
        upper = bool(r["academic_and_school_context"].get("completed_credits_over_60"))
        base = int(r["academic_and_school_context"]["baseline_credits"])
        assert x[0]["tuition_fees_sem_usd"] == be.money(be.COMP.tuition_fees_sem(inst, base, upper=upper, residency=res))
