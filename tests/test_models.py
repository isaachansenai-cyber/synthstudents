"""Validator tests: a coherent answer passes and each class of economic/toggle violation is caught."""
import copy
import json

import pytest

from canonical_schema import ALL_Q_IDS, BILLING, read_jsonl
from models import validate_response


@pytest.fixture(scope="module")
def ledgers():
    recs = read_jsonl(BILLING / "scenario_ledgers.jsonl")
    s1 = next(r for r in recs if r["synthetic_id"].startswith("S1_") and
              r["financial_aid_and_billing"]["billing_deterministic"]["effective_delta_baseline_usd"] > 0)
    s2 = next(r for r in recs if r["synthetic_id"].startswith("S2_") and
              any(not o["logan"] and o["option_id"] not in ("NO_COLLEGE", "DEFER") for o in r["decision_options"]))
    return s1, s2


def answer(rec, **db):
    d = rec["financial_aid_and_billing"]["billing_deterministic"]["effective_delta_baseline_usd"]
    base = {"effective_delta_usd_confirmed": d, "returns_or_enrolls_usu_logan": True,
            "primary_decision": "return_or_enroll_baseline_credits",
            "chosen_option_id": "USU_BASELINE" if rec["synthetic_id"].startswith("S1_") else "USU_15",
            "planned_registered_credits": rec["decision_options"][0]["credits"], "dropped_one_course_or_15to12": False,
            "graduation_delay_semesters": 0, "primary_absorber": "family_contribution", "secondary_absorber": "none",
            "binding_constraint": "none_affordable_and_preferred", "parent_student_conflict_occurred": False,
            "preferred_model": "Current_Schedule"}
    base.update(db)
    return json.dumps({"synthetic_id": rec["synthetic_id"], "sample_id": rec["sample_id"],
                       "scenario_id": rec["simulation_config"]["scenario_id"],
                       "reasoning": "The +$10.00 change is manageable and keeps my course plan on track.",
                       "decision_block": base, "attitudes_and_items": {q: 3 for q in ALL_Q_IDS}})


def kinds(text, rec):
    return [e for e, _ in validate_response(text, rec)[1]]


def test_valid_answers_pass(ledgers):
    for rec in ledgers:
        assert validate_response(answer(rec), rec)[1] == []


def test_billing_drift(ledgers):
    s1, _ = ledgers
    assert "billing_or_toggle_violation" in kinds(answer(s1, effective_delta_usd_confirmed=0.0), s1)


def test_type_errors_are_parse_errors(ledgers):
    s1, _ = ledgers
    bad = json.loads(answer(s1))
    bad["decision_block"]["effective_delta_usd_confirmed"] = "+1.00"
    assert kinds(json.dumps(bad), s1) == ["parse_error"]
    assert kinds("not json", s1) == ["parse_error"]


def test_competitor_requires_zero_logan_credits_and_declined_absorber(ledgers):
    _, s2 = ledgers
    comp = next(o["option_id"] for o in s2["decision_options"] if not o["logan"] and o["option_id"] not in ("NO_COLLEGE", "DEFER"))
    ok = answer(s2, chosen_option_id=comp, returns_or_enrolls_usu_logan=False, primary_decision="switch_to_competing_utah_college",
                planned_registered_credits=0, primary_absorber="not_applicable_declined",
                binding_constraint="competitor_net_price_or_commute_advantage")
    assert validate_response(ok, s2)[1] == []
    bad = json.loads(ok)
    bad["decision_block"]["planned_registered_credits"] = 15
    assert "billing_or_toggle_violation" in kinds(json.dumps(bad), s2)


def test_toggle_and_absorber_rules(ledgers):
    s1, _ = ledgers
    assert kinds(answer(s1, primary_absorber="no_change_not_applicable"), s1)          # delta > 0
    assert kinds(answer(s1, primary_absorber="student_retains_windfall"), s1)          # delta > 0
    assert kinds(answer(s1, parent_student_conflict_occurred=True), s1)
    fixed = copy.deepcopy(s1)
    fixed["simulation_config"]["toggles"]["shift_flexibility"] = "fixed_shift"
    assert kinds(answer(fixed, primary_absorber="increased_work_hours"), fixed)
