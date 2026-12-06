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
