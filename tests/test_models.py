"""Validator tests (undergraduates / Sample 1 only): a coherent answer passes and each class of economic/toggle
violation is caught. Retired Sample 2 (high-school senior) codes and fields must now be rejected."""
import copy
import json

import design

import pytest

from canonical_schema import ALL_Q_IDS, BILLING, BINDING_CONSTRAINTS, PRIMARY_DECISIONS, SAMPLE_ID, read_jsonl
from models import DECISION_COLS, OUTPUT_SCHEMA, validate_response


@pytest.fixture(scope="module")
def recs():
    return read_jsonl(BILLING / "scenario_ledgers.jsonl")


@pytest.fixture(scope="module")
def s1(recs):
    return next(r for r in recs if r["synthetic_id"].startswith("S1_") and
                r["financial_aid_and_billing"]["billing_deterministic"]["effective_delta_baseline_usd"] > 0)


@pytest.fixture(scope="module")
def s1_xfer(recs):
    return next(r for r in recs if r["synthetic_id"].startswith("S1_") and
                any(o["option_id"].startswith("XFER_") for o in r["decision_options"]))


def answer(rec, **db):
    d = rec["financial_aid_and_billing"]["billing_deterministic"]["effective_delta_baseline_usd"]
    base = {"effective_delta_usd_confirmed": d, "returns_or_enrolls_usu_logan": True,
            "primary_decision": "return_or_enroll_baseline_credits", "chosen_option_id": "USU_BASELINE",
            "planned_registered_credits": rec["decision_options"][0]["credits"], "dropped_one_course_or_15to12": False,
            "graduation_delay_semesters": 0, "primary_absorber": "family_contribution", "secondary_absorber": "none",
            "binding_constraint": "none_affordable_and_preferred",
            "preferred_model": design.model_to_label(rec["synthetic_id"])["Current_Schedule"]}   # v5.4 neutral P1 label
    base.update(db)
    return json.dumps({"synthetic_id": rec["synthetic_id"], "sample_id": rec["sample_id"],
                       "scenario_id": rec["simulation_config"]["scenario_id"],
                       "reasoning": "The +$10.00 change is manageable and keeps my course plan on track.",
                       "decision_block": base, "attitudes_and_items": {q: 3 for q in ALL_Q_IDS}})


def kinds(text, rec):
    return [e for e, _ in validate_response(text, rec)[1]]


def leave(rec, oid, **kw):
    db = dict(chosen_option_id=oid, returns_or_enrolls_usu_logan=False, primary_decision="transfer_or_stopout_continuing",
              planned_registered_credits=0, graduation_delay_semesters=None, primary_absorber="not_applicable_declined")
    return answer(rec, **{**db, **kw})


def test_valid_answer_passes(s1):
    assert validate_response(answer(s1), s1)[1] == []


def test_billing_drift(s1):
    assert "billing_or_toggle_violation" in kinds(answer(s1, effective_delta_usd_confirmed=0.0), s1)
    assert kinds(answer(s1, effective_delta_usd_confirmed=s1["financial_aid_and_billing"]["billing_deterministic"]
                        ["effective_delta_baseline_usd"] + 0.004), s1) == []          # sub-cent rounding tolerated


def test_type_errors_are_parse_errors(s1):
    bad = json.loads(answer(s1))
    bad["decision_block"]["effective_delta_usd_confirmed"] = "+1.00"
    assert kinds(json.dumps(bad), s1) == ["parse_error"]
    assert kinds("not json", s1) == ["parse_error"]
    assert kinds("", s1) == ["parse_error"]


def test_transfer_and_stopout_require_zero_logan_credits_and_declined_absorber(s1_xfer):
    xfer = next(o["option_id"] for o in s1_xfer["decision_options"] if o["option_id"].startswith("XFER_"))
    ok = leave(s1_xfer, xfer, binding_constraint="competitor_net_price_or_commute_advantage")
    assert validate_response(ok, s1_xfer)[1] == []
    assert validate_response(leave(s1_xfer, "STOPOUT", binding_constraint="tuition_increase_breached_budget"), s1_xfer)[1] == []
    bad = json.loads(ok)
    bad["decision_block"]["planned_registered_credits"] = 15
    assert "billing_or_toggle_violation" in kinds(json.dumps(bad), s1_xfer)
    assert kinds(leave(s1_xfer, xfer, primary_absorber="family_contribution"), s1_xfer)       # must be not_applicable_declined
    assert kinds(leave(s1_xfer, xfer, returns_or_enrolls_usu_logan=True), s1_xfer)


def test_drop_one_course_rules(s1):
    m1 = next(o for o in s1["decision_options"] if o["option_id"] == "USU_MINUS1")
    ok = answer(s1, chosen_option_id="USU_MINUS1", primary_decision=m1["decision_code_if_chosen"],
                planned_registered_credits=m1["credits"], dropped_one_course_or_15to12=True,
                graduation_delay_semesters=m1["graduation_delay_semesters"], primary_absorber="reduced_credit_attempt")
    assert validate_response(ok, s1)[1] == []
    for change in [{"dropped_one_course_or_15to12": False}, {"planned_registered_credits": m1["credits"] + 3},
                   {"graduation_delay_semesters": m1["graduation_delay_semesters"] + 1},
                   {"primary_decision": "return_or_enroll_baseline_credits"}]:
        d = json.loads(ok)
        d["decision_block"].update(change)
        assert kinds(json.dumps(d), s1), change
    assert kinds(answer(s1, dropped_one_course_or_15to12=True), s1)          # baseline choice cannot mark a drop


def test_unknown_option_is_rejected(s1):
    for oid in ["USU_15", "USU_12", "NO_COLLEGE", "DEFER", "SLCC", "Snow_College"]:     # retired Sample 2 option ids
        assert "billing_or_toggle_violation" in kinds(answer(s1, chosen_option_id=oid), s1), oid


def test_toggle_and_absorber_rules(s1):
    assert kinds(answer(s1, primary_absorber="no_change_not_applicable"), s1)          # delta > 0
    assert kinds(answer(s1, primary_absorber="student_retains_windfall"), s1)          # delta > 0
    assert kinds(answer(s1, secondary_absorber="family_contribution"), s1)             # same as primary
    fixed = copy.deepcopy(s1)
    fixed["simulation_config"]["toggles"]["shift_flexibility"] = "fixed_shift"
    assert kinds(answer(fixed, primary_absorber="increased_work_hours"), fixed)
    assert kinds(answer(fixed, secondary_absorber="increased_work_hours"), fixed)
    broke = copy.deepcopy(s1)
    broke["household_financing"]["student_willing_to_borrow_max"] = 0
    assert kinds(answer(broke, primary_absorber="additional_student_loans"), broke)


def test_retired_sample2_codes_and_fields_are_parse_errors(s1):
    """The v5.2 output schema is Sample 1 only: senior decisions, constraints, sample id and the parent field fail."""
    for pd_code in ["switch_to_competing_utah_college", "planned_deferral_non_price", "decline_price_out_no_college"]:
        assert kinds(answer(s1, primary_decision=pd_code), s1) == ["parse_error"], pd_code
    for bc in ["parent_hard_veto", "planned_non_price_deferral"]:
        assert kinds(answer(s1, binding_constraint=bc), s1) == ["parse_error"], bc
    assert kinds(answer(s1, parent_student_conflict_occurred=False), s1) == ["parse_error"]
    d = json.loads(answer(s1))
    d["sample_id"] = "sample2_utah_admit_senior"
    assert kinds(json.dumps(d), s1) == ["parse_error"]


def test_non_sample1_ledger_is_refused(s1):
    s2 = copy.deepcopy(s1)
    s2["sample_id"] = "sample2_utah_admit_senior"
    with pytest.raises(ValueError):
        validate_response(answer(s1), s2)


def test_enums_are_consistent_across_schema_validator_and_tables():
    db = OUTPUT_SCHEMA["properties"]["decision_block"]
    assert OUTPUT_SCHEMA["properties"]["sample_id"] == {"const": SAMPLE_ID}
    assert db["properties"]["primary_decision"]["enum"] == PRIMARY_DECISIONS
    assert db["properties"]["binding_constraint"]["enum"] == BINDING_CONSTRAINTS
    assert sorted(db["required"]) == sorted(DECISION_COLS)
    assert "parent_student_conflict_occurred" not in DECISION_COLS


def test_stored_answer_revalidates_clean(s1):
    """verify.py gate 10 re-checks saved answers, whose P1 label is already mapped back to the policy-model name.
    A live model answer must still use Rule_k (a canonical name is a parse_error), a stored one must pass."""
    out, errs = validate_response(answer(s1), s1)
    assert errs == [] and out is not None
    stored = json.loads(answer(s1, preferred_model="Current_Schedule"))
    assert kinds(json.dumps(stored), s1) == ["parse_error"]
    assert validate_response(json.dumps(stored), s1, stored=True)[1] == []
