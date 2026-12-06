"""Step 7 — output validation (Pydantic + v5.1.1 JSON schema + economic/toggle fidelity) and table writers.

validate_response() returns (parsed_or_None, [(error_type, detail), ...]) where error_type is one of
the 3-tier taxonomy: api_error | parse_error | billing_or_toggle_violation.
"""
from __future__ import annotations

import json
from typing import Literal, Optional

import jsonschema
import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from canonical_schema import (ALL_Q_IDS, GPT, PRIMARY_DECISIONS_S1, PRIMARY_DECISIONS_S2, SCHEMAS,
                              atomic_write_csv)

OUTPUT_SCHEMA = json.load(open(SCHEMAS / "usu_v5_1_1_output.schema.json", encoding="utf-8"))
_VALIDATOR = jsonschema.Draft202012Validator(OUTPUT_SCHEMA)


class DecisionBlock(BaseModel):
    model_config = ConfigDict(extra="forbid")
    effective_delta_usd_confirmed: float
    returns_or_enrolls_usu_logan: bool
    primary_decision: str
    chosen_option_id: str
    planned_registered_credits: int = Field(ge=0, le=21)
    dropped_one_course_or_15to12: bool
    graduation_delay_semesters: Optional[int] = Field(default=None, ge=0)
    primary_absorber: str
    secondary_absorber: str
    binding_constraint: str
    parent_student_conflict_occurred: bool
    preferred_model: Literal["Current_Schedule", "Model_A_Per_Credit", "Model_B_Pooled_Plateau"]


class SimOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    synthetic_id: str
    sample_id: str
    scenario_id: str
    reasoning: str = Field(min_length=20, max_length=450)
    decision_block: DecisionBlock
    attitudes_and_items: dict[str, int]


def expected_decision(sample_s1: bool, opt: dict) -> str:
    oid = opt["option_id"]
    if sample_s1:
        if oid == "USU_BASELINE":
            return "return_or_enroll_baseline_credits"
        if oid == "USU_MINUS1":
            return opt["decision_code_if_chosen"]
        return "transfer_or_stopout_continuing"
    return {"USU_15": "return_or_enroll_baseline_credits", "USU_12": "return_or_enroll_drop_one_course_or_12cr",
            "DEFER": "planned_deferral_non_price", "NO_COLLEGE": "decline_price_out_no_college"}.get(oid, "switch_to_competing_utah_college")


def validate_response(text: str, ledger: dict):
    errs: list[tuple[str, str]] = []
    try:
        obj = json.loads(text)
    except (json.JSONDecodeError, TypeError) as e:
        return None, [("parse_error", f"invalid JSON: {e}")]
    schema_errs = [f"{'/'.join(map(str, e.path))}: {e.message}" for e in _VALIDATOR.iter_errors(obj)]
    if schema_errs:
        return None, [("parse_error", "; ".join(schema_errs[:6]))]
    try:
        out = SimOutput.model_validate(obj)
    except ValidationError as e:
        return None, [("parse_error", str(e)[:500])]
    db = out.decision_block
    s1 = ledger["sample_id"] == "sample1_continuing_ug"
    for k, v in [("synthetic_id", ledger["synthetic_id"]), ("sample_id", ledger["sample_id"]),
                 ("scenario_id", ledger["simulation_config"]["scenario_id"])]:
        if getattr(out, k) != v:
            errs.append(("parse_error", f"{k} echo mismatch: {getattr(out, k)!r} != {v!r}"))
    if sorted(out.attitudes_and_items) != sorted(ALL_Q_IDS):
        errs.append(("parse_error", "attitudes_and_items keys must be exactly q_1..q_15"))

    # --- billing fidelity (Zero Billing Drift)
    delta = ledger["financial_aid_and_billing"]["billing_deterministic"]["effective_delta_baseline_usd"]
    if abs(db.effective_delta_usd_confirmed - delta) >= 0.01:
        errs.append(("billing_or_toggle_violation", f"billing drift: confirmed {db.effective_delta_usd_confirmed} vs ledger {delta}"))

    # --- option / decision coherence
    opts = {o["option_id"]: o for o in ledger["decision_options"]}
    opt = opts.get(db.chosen_option_id)
    allowed = PRIMARY_DECISIONS_S1 if s1 else PRIMARY_DECISIONS_S2
    if db.primary_decision not in allowed:
        errs.append(("billing_or_toggle_violation", f"primary_decision {db.primary_decision} not allowed for this sample"))
    if opt is None:
        errs.append(("billing_or_toggle_violation", f"chosen_option_id {db.chosen_option_id!r} not among {list(opts)}"))
    else:
        if db.primary_decision != expected_decision(s1, opt):
            errs.append(("billing_or_toggle_violation", f"{db.chosen_option_id} requires primary_decision {expected_decision(s1, opt)}"))
        if db.returns_or_enrolls_usu_logan != bool(opt["logan"]):
            errs.append(("billing_or_toggle_violation", "returns_or_enrolls_usu_logan inconsistent with chosen option"))
        if db.planned_registered_credits != int(opt["credits"]):
            errs.append(("billing_or_toggle_violation", f"planned_registered_credits must be {opt['credits']} for {db.chosen_option_id}"))
        want_drop = db.chosen_option_id in ("USU_MINUS1", "USU_12")
        if db.dropped_one_course_or_15to12 != want_drop:
            errs.append(("billing_or_toggle_violation", f"dropped_one_course_or_15to12 must be {str(want_drop).lower()}"))
        gd = opt.get("graduation_delay_semesters", "absent")
        if s1 and isinstance(gd, int) and db.graduation_delay_semesters != gd:
            errs.append(("billing_or_toggle_violation", f"graduation_delay_semesters must be {gd} for {db.chosen_option_id}"))
        if opt["logan"] and db.primary_absorber == "not_applicable_declined":
            errs.append(("billing_or_toggle_violation", "Logan choice cannot use not_applicable_declined"))
        if not opt["logan"] and (db.primary_absorber != "not_applicable_declined" or db.secondary_absorber != "none"):
            errs.append(("billing_or_toggle_violation", "non-Logan choice must use not_applicable_declined / none"))
        if opt["logan"] and db.primary_absorber == "student_retains_windfall" and delta >= 0:
            errs.append(("billing_or_toggle_violation", "student_retains_windfall requires a bill decrease (delta < 0)"))
        if opt["logan"] and db.primary_absorber == "no_change_not_applicable" and abs(delta) >= 0.005:
            errs.append(("billing_or_toggle_violation", f"no_change_not_applicable requires a $0 change (delta is {delta})"))
        if db.chosen_option_id == "NO_COLLEGE":
            feasible = [o for o in ledger["decision_options"] if o.get("total_price_annual_usd") is not None
                        and o.get("shortfall_vs_family_plus_borrowing_annual_usd", 1) == 0]
            if feasible:
                errs.append(("billing_or_toggle_violation", f"price-out invalid: {feasible[0]['option_id']} fits household financing"))
        if db.chosen_option_id == "DEFER" and db.binding_constraint != "planned_non_price_deferral":
            errs.append(("billing_or_toggle_violation", "DEFER requires binding_constraint planned_non_price_deferral"))

    # --- toggles and ceilings
    tg = ledger["simulation_config"]["toggles"]
    if tg["shift_flexibility"] == "fixed_shift" and "increased_work_hours" in (db.primary_absorber, db.secondary_absorber):
        errs.append(("billing_or_toggle_violation", "fixed_shift forbids increased_work_hours"))
    if float(ledger["household_financing"]["student_willing_to_borrow_max"]) <= 0 and \
            "additional_student_loans" in (db.primary_absorber, db.secondary_absorber):
        errs.append(("billing_or_toggle_violation", "borrowing ceiling is $0"))
    if db.secondary_absorber != "none" and db.secondary_absorber == db.primary_absorber:
        errs.append(("billing_or_toggle_violation", "secondary absorber must differ from primary"))
    if s1 and db.parent_student_conflict_occurred:
        errs.append(("billing_or_toggle_violation", "parent_student_conflict_occurred is structurally false for Sample 1"))
    return (obj if not errs else None), errs


# ------------------------------------------------------------------------------ tables
DECISION_COLS = ["effective_delta_usd_confirmed", "returns_or_enrolls_usu_logan", "primary_decision", "chosen_option_id",
                 "planned_registered_credits", "dropped_one_course_or_15to12", "graduation_delay_semesters",
                 "primary_absorber", "secondary_absorber", "binding_constraint", "parent_student_conflict_occurred",
                 "preferred_model"]


def write_tables(raw_records: list[dict], tag: str, out_dir=GPT) -> tuple[pd.DataFrame, pd.DataFrame]:
    """1:1-linked decisions table and V3-compatible responses table (Rows x (K+4))."""
    dec, resp = [], []
    for r in raw_records:
        o = r["output"]
        base = {"synthetic_id": r["synthetic_id"], "scenario_id": r["scenario_id"]}
        dec.append({**base, "sample_id": r["sample_id"], "policy_model": r["policy_model"], "offer_format": r["offer_format"],
                    "model": r["model_id"], **{k: o["decision_block"][k] for k in DECISION_COLS}})
        resp.append({**base, "model": r["model_id"], "reasoning": o["reasoning"],
                     **{q: o["attitudes_and_items"][q] for q in ALL_Q_IDS}})
    d, s = pd.DataFrame(dec), pd.DataFrame(resp)
    assert s.shape[1] == len(ALL_Q_IDS) + 4
    atomic_write_csv(d, out_dir / "decisions" / f"gpt4_{tag}_decisions.csv")
    atomic_write_csv(s, out_dir / f"gpt4_{tag}_responses.csv")
    return d, s
