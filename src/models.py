"""Step 7 — output validation (Pydantic + v5.4 JSON schema + economic/toggle fidelity) and table writers.

Undergraduates (Sample 1) only: any other sample_id is a parse_error (schema const) or rejected outright.

validate_response() returns (parsed_or_None, [(error_type, detail), ...]) where error_type is one of
the 3-tier taxonomy: api_error | parse_error | billing_or_toggle_violation.
"""
from __future__ import annotations

import json
from typing import Literal, Optional

import jsonschema
import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from canonical_schema import (ALL_Q_IDS, BINDING_CONSTRAINTS, GPT, POLICY_MODELS, PRIMARY_DECISIONS, SAMPLE_ID, SCHEMAS,
                              atomic_write_csv)
import design

OUTPUT_SCHEMA = json.load(open(SCHEMAS / "usu_v5_4_output.schema.json", encoding="utf-8"))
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
    preferred_model: Literal["Current_Schedule", "Model_A_Per_Credit", "Model_B_Pooled_Plateau"]


class SimOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    synthetic_id: str
    sample_id: str
    scenario_id: str
    reasoning: str = Field(min_length=20, max_length=450)
    decision_block: DecisionBlock
    attitudes_and_items: dict[str, int]


def expected_decision(opt: dict) -> str:
    oid = opt["option_id"]
    if oid == "USU_BASELINE":
        return "return_or_enroll_baseline_credits"
    if oid == "USU_MINUS1":
        return opt["decision_code_if_chosen"]
    return "transfer_or_stopout_continuing"


def validate_response(text: str, ledger: dict, stored: bool = False):
    """stored=True re-checks an answer already saved in responses_raw.jsonl, where the neutral P1 label and the scenario
    token have already been mapped back to the policy-model name and scenario id (verify.py gate 10)."""
    errs: list[tuple[str, str]] = []
    if ledger.get("sample_id") != SAMPLE_ID:
        raise ValueError(f"{ledger.get('synthetic_id')}: only {SAMPLE_ID} ledgers are supported, got {ledger.get('sample_id')!r}")
    try:
        obj = json.loads(text)
    except (json.JSONDecodeError, TypeError) as e:
        return None, [("parse_error", f"invalid JSON: {e}")]
    # v5.4: the prompt shows an opaque scenario token (the real id names the policy model); map the echo back
    if isinstance(obj, dict) and obj.get("scenario_id") == design.scenario_token(ledger["simulation_config"]["scenario_id"]):
        obj["scenario_id"] = ledger["simulation_config"]["scenario_id"]
    # v5.4: P1 is answered with the person's neutral labels (Rule_1..Rule_3); map back to the structure before validating
    labels = design.label_to_model(ledger["synthetic_id"])
    db_raw = obj.get("decision_block") if isinstance(obj, dict) else None
    if isinstance(db_raw, dict) and "preferred_model" in db_raw:
        pm = db_raw["preferred_model"]
        if pm in labels:
            db_raw["preferred_model"] = labels[pm]
        elif stored and pm in POLICY_MODELS:
            pass
        elif pm not in POLICY_MODELS or set(labels) != set(POLICY_MODELS):
            return None, [("parse_error", f"preferred_model must be one of {' | '.join(sorted(labels))}, got {pm!r}")]
    schema_errs = [f"{'/'.join(map(str, e.path))}: {e.message}" for e in _VALIDATOR.iter_errors(obj)]
    if schema_errs:
        return None, [("parse_error", "; ".join(schema_errs[:6]))]
    try:
        out = SimOutput.model_validate(obj)
    except ValidationError as e:
        return None, [("parse_error", str(e)[:500])]
    db = out.decision_block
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
    if db.primary_decision not in PRIMARY_DECISIONS:
        errs.append(("billing_or_toggle_violation", f"primary_decision {db.primary_decision} not allowed"))
    if db.binding_constraint not in BINDING_CONSTRAINTS:
        errs.append(("billing_or_toggle_violation", f"binding_constraint {db.binding_constraint} not allowed"))
    if opt is None:
        errs.append(("billing_or_toggle_violation", f"chosen_option_id {db.chosen_option_id!r} not among {list(opts)}"))
    else:
        if db.primary_decision != expected_decision(opt):
            errs.append(("billing_or_toggle_violation", f"{db.chosen_option_id} requires primary_decision {expected_decision(opt)}"))
        if db.returns_or_enrolls_usu_logan != bool(opt["logan"]):
            errs.append(("billing_or_toggle_violation", "returns_or_enrolls_usu_logan inconsistent with chosen option"))
        if db.planned_registered_credits != int(opt["credits"]):
            errs.append(("billing_or_toggle_violation", f"planned_registered_credits must be {opt['credits']} for {db.chosen_option_id}"))
        want_drop = db.chosen_option_id == "USU_MINUS1"
        if db.dropped_one_course_or_15to12 != want_drop:
            errs.append(("billing_or_toggle_violation", f"dropped_one_course_or_15to12 must be {str(want_drop).lower()}"))
        gd = opt.get("graduation_delay_semesters", "absent")
        if isinstance(gd, int) and db.graduation_delay_semesters != gd:
            errs.append(("billing_or_toggle_violation", f"graduation_delay_semesters must be {gd} for {db.chosen_option_id}"))
        if opt["logan"] and db.primary_absorber == "not_applicable_declined":
            errs.append(("billing_or_toggle_violation", "Logan choice cannot use not_applicable_declined"))
        if not opt["logan"] and (db.primary_absorber != "not_applicable_declined" or db.secondary_absorber != "none"):
            errs.append(("billing_or_toggle_violation", "non-Logan choice must use not_applicable_declined / none"))
        if opt["logan"] and db.primary_absorber == "student_retains_windfall" and delta >= 0:
            errs.append(("billing_or_toggle_violation", "student_retains_windfall requires a bill decrease (delta < 0)"))
        if opt["logan"] and db.primary_absorber == "no_change_not_applicable" and abs(delta) >= 0.005:
            errs.append(("billing_or_toggle_violation", f"no_change_not_applicable requires a $0 change (delta is {delta})"))

    # --- toggles and ceilings
    tg = ledger["simulation_config"]["toggles"]
    if tg["shift_flexibility"] == "fixed_shift" and "increased_work_hours" in (db.primary_absorber, db.secondary_absorber):
        errs.append(("billing_or_toggle_violation", "fixed_shift forbids increased_work_hours"))
    if float(ledger["household_financing"]["student_willing_to_borrow_max"]) <= 0 and \
            "additional_student_loans" in (db.primary_absorber, db.secondary_absorber):
        errs.append(("billing_or_toggle_violation", "borrowing ceiling is $0"))
    if db.secondary_absorber != "none" and db.secondary_absorber == db.primary_absorber:
        errs.append(("billing_or_toggle_violation", "secondary absorber must differ from primary"))
    return (obj if not errs else None), errs


# ------------------------------------------------------------------------------ tables
DECISION_COLS = ["effective_delta_usd_confirmed", "returns_or_enrolls_usu_logan", "primary_decision", "chosen_option_id",
                 "planned_registered_credits", "dropped_one_course_or_15to12", "graduation_delay_semesters",
                 "primary_absorber", "secondary_absorber", "binding_constraint", "preferred_model"]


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
