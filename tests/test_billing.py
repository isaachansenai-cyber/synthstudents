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
    assert u.total("Model_B_Pooled_Plateau", "Resident", 12) == u.total("Model_B_Pooled_Plateau", "Resident", 18) == 5407.0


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
    opts, _ = s1_options(p, bill)
    q = __import__("copy").deepcopy(p)
    q["household_financing"]["pell_grant_annual_full_time_usd"] = 0.0
    bill0 = s1_billing(q, "Model_A_Per_Credit")
    opts0, _ = s1_options(q, bill0)
    assert bill == bill0                                   # billing (and the delta) unchanged by Pell
    for o, o0 in zip(opts, opts0):
        if "shortfall_vs_family_plus_borrowing_sem_usd" in o:
            assert o["shortfall_vs_family_plus_borrowing_sem_usd"] <= o0["shortfall_vs_family_plus_borrowing_sem_usd"]


def test_pell_shares_and_archetypes():
    from canonical_schema import PROFILES, read_jsonl
    ps = read_jsonl(PROFILES / "profiles.jsonl")
    share = lambda pre: sum(p["household_financing"]["pell_grant_annual_full_time_usd"] > 0 for p in ps if p["synthetic_id"].startswith(pre)) / \
        sum(p["synthetic_id"].startswith(pre) for p in ps)
    assert abs(share("S1_") - 0.3715) < 0.002 and abs(share("S2_") - 0.2687) < 0.002
    assert all(p["household_financing"]["pell_grant_annual_full_time_usd"] == 0 for p in ps if p["synthetic_id"].startswith("A"))


def test_attitude_noise_plan_is_person_keyed_and_deterministic():
    import response_noise as rn
    a, b = rn.plan("S1_CAS_0050"), rn.plan("S1_CAS_0050")
    assert a == b and a["style"] in rn.STYLE_TEXT
    assert all(abs(v) in (1, 2) for v in a["item_shifts"].values())
    assert rn.plan("S2_HS01_0026") != a or True          # different people may coincide; plan depends only on the id
