"""Survey pre-test branch: frozen bank, pre-fill, skip logic, rendering, leakage and the answer validator."""
import copy
import json

import pytest

from canonical_schema import BILLING, read_jsonl
import gates
import survey

LEDGER = BILLING / "scenario_ledgers.jsonl"
pytestmark = pytest.mark.skipif(not LEDGER.exists(), reason="scenario ledger not built")


@pytest.fixture(scope="module")
def people():
    return {r["synthetic_id"]: r for r in survey.persons(read_jsonl(LEDGER))}


def pick(people, **want):
    for r in people.values():
        ac, fin = r["academic_and_school_context"], r["financial_aid_and_billing"]
        facts = {"college": ac["primary_college"], "structure": ac["program_structure"], "residency": fin["billed_residency"],
                 "arm": r["conditioning_arm"], "standing": ac["class_standing"]}
        if all(facts[k] == v for k, v in want.items()):
            return r
    raise LookupError(want)


def good_answer(rec):
    a = survey.applies(rec)
    standing = (rec["academic_and_school_context"]["class_standing"], rec["academic_and_school_context"]["completed_credits_over_60"])
    res = rec["financial_aid_and_billing"]["billed_residency"]
    obj = {"synthetic_id": rec["synthetic_id"], "P_Q3": survey.code_of("P_Q3", "Utah" if res == "Resident" else "Idaho"),
           "P_Q8": {"1": 30, "2": 20, "3": 10, "4": 40, "5": 0, "6": 0},
           "P_Q9a": min(survey.CREDITS_EARNED_ALLOWED[standing]), "P_Q10a": 12, "P_Q10b": "",
           "S_Q1": 2, "S_Q2": 2, "S_Q3": 1, "S_Q4a": 1, "S_Q4b": "I would drop the pottery elective to stay at 12 credits.",
           "S_Q5": {"1": 4, "2": 1}, "S_Q6": 5, "S_Q7": 5, "S_Q8": 4, "S_Q9": 1,
           "S_Q10": {"1": 4, "2": 3, "3": 4, "4": 4}, "S_Q11": {str(i): 3 for i in range(1, 8)},
           "S_Q12": {str(i): 2 for i in range(1, 6)}, "S_Q13": {"1": 2, "2": 2, "3": 4, "4": 3, "5": 2},
           "S_Q14": "It would cost me about $900 more a semester at 15 credits, so I would work more hours.", "S_END": ""}
    if a["intended_college"]:
        obj["P_Q5_college"] = survey.code_of("P_Q5", "Engineering")
    if a["second_major"]:
        obj["P_Q6"] = 9
    if a["minor"]:
        obj["P_Q7"] = "Psychology minor"
    return obj


def test_bank_frozen():
    b = survey.bank()
    assert len(b["items"]) == 34
    assert sum(e["source"] == "model" for e in b["items"].values()) == 23
    assert len(survey.item("P_Q3")["options"]) == 51 and len(survey.item("P_Q6")["options"]) == 130
    assert [r["code"] for r in survey.item("P_Q8")["rows"]] == [1, 2, 3, 4, 5, 6]
    assert len(survey.item("S_Q11")["rows"]) == 7 and len(survey.item("S_Q13")["rows"]) == 5
    assert "$4645" in survey.item("S_Q3")["stem"] and "$4,532" in survey.item("S_Q3")["stem"]   # verbatim prices
    assert len(survey.RATING_KEYS) == 22


def test_prefill_matches_profile(people):
    r = pick(people, college="HSB", residency="WUE")
    p = survey.prefill(r)
    assert p["P_Q2"] == survey.code_of("P_Q2", "Western Undergraduate Exchange (WUE)")
    assert p["P_Q5_college"] == survey.code_of("P_Q5", "School of Business") and p["P_Q4"] == 1
    assert p["P_Q9b"] == r["academic_and_school_context"]["baseline_credits"] + 1
    e = pick(people, college="EXPL")
    assert survey.prefill(e)["P_Q5_college"] is None


def test_skip_logic_and_keys(people):
    dm, mn, mo = pick(people, structure="double_major"), pick(people, structure="major_plus_minor"), pick(people, structure="major_only")
    assert "P_Q6" in survey.expected_keys(dm) and "P_Q7" not in survey.expected_keys(dm)
    assert "P_Q7" in survey.expected_keys(mn) and "P_Q6" not in survey.expected_keys(mn)
    assert not {"P_Q6", "P_Q7"} & set(survey.expected_keys(mo))
    assert "[P_Q6]" in survey.build_messages(dm)[1] and "[P_Q6]" not in survey.build_messages(mo)[1]


def test_no_demographics_in_headline_arm(people):
    for r in list(people.values())[:300]:
        full = survey.build_messages(r)[1]
        for w in survey.LEAK_EXEMPT:
            full = full.replace(w, "")
        hit = gates._LEAK.search(full)
        assert bool(hit) == (r["conditioning_arm"] == "demographic_conditioned"), (r["synthetic_id"], hit)


def test_validator_accepts_good_and_rejects_bad(people):
    for kind in ("double_major", "major_plus_minor", "major_only"):
        r = pick(people, structure=kind)
        obj, errs = survey.validate(json.dumps(good_answer(r)), r)
        assert not errs, errs
    r = pick(people, structure="major_only", residency="Nonresident")
    bad = good_answer(r)
    for mutate, msg in [
        (lambda o: o["P_Q8"].update({"1": 31}), "total exactly 100"),
        (lambda o: o.update({"P_Q3": survey.code_of("P_Q3", "Utah")}), "not from Utah"),
        (lambda o: o.update({"S_Q4b": ""}), "S_Q4b must be"),
        (lambda o: o.update({"P_Q10b": "Ceramics, $120 fee"}), "P_Q10b must be \"\""),
        (lambda o: o.update({"S_Q11": {"1": 6}}), "S_Q11"),
        (lambda o: o.update({"P_Q9a": 10 if r["academic_and_school_context"]["class_standing"] != "Senior" else 2}), "class standing"),
        (lambda o: o.update({"P_Q7": "x"}), "keys must be exactly"),
        (lambda o: o.update({"S_Q1": True}), "S_Q1"),
    ]:
        o = copy.deepcopy(bad)
        mutate(o)
        _, errs = survey.validate(json.dumps(o), r)
        assert errs and any(msg in m for _, m in errs), (msg, errs)


def test_wue_home_state(people):
    r = pick(people, residency="WUE", structure="major_only")
    o = good_answer(r)
    o["P_Q3"] = survey.code_of("P_Q3", "Texas")
    _, errs = survey.validate(json.dumps(o), r)
    assert any("WUE state" in m for _, m in errs)


def test_style_plan_stable_and_seeded():
    a, b = survey.style_plan("S1_CAS_0001"), survey.style_plan("S1_CAS_0001")
    assert a == b and set(a["item_shifts"]) <= set(survey.RATING_KEYS)


def test_drift_selection_balanced(people):
    d = survey.drift_selection(list(people.values()))
    assert len(d) == 12 and len({r["synthetic_id"] for r in d}) == 12
    assert sum(r["conditioning_arm"] == "demographic_conditioned" for r in d) == 6


def test_coding_validator_and_prompt():
    import survey_code_text as stc
    texts = {"S_Q14": "I would cut credits and work more.", "S_END": "Show total costs before registration."}
    msgs, full = stc.build_messages(texts)
    assert "[S_Q14]" in full and "[P_Q10b]" in full and "Answer: I would cut credits" in full
    assert "WHAT YOU PAY NOW" not in full and "USU Logan undergraduate" not in full    # blind: no persona text
    ok, errs = stc.validate('{"S_Q14": ["take_fewer_credits", "more_work_hours"], "S_END": ["transparency"]}', texts)
    assert ok and not errs
    for bad in ('{"S_Q14": ["take_fewer_credits"]}',                                    # missing field
                '{"S_Q14": ["not_a_code"], "S_END": ["transparency"]}',                 # outside the codebook
                '{"S_Q14": [], "S_END": ["transparency"]}',                             # no code
                '{"S_Q14": ["other", "other"], "S_END": ["none"]}',                     # repeated code
                'not json'):
        assert stc.validate(bad, texts)[0] is None
    assert set(stc.CODEBOOK) == {k for k, v in survey.TEXT_LIMITS.items()}        # every open-text field has a codebook


def test_report_builds_from_drift_stage(tmp_path):
    import survey_report
    if not (survey_report.SDIR / "drift_start" / "responses_raw.jsonl").exists():
        pytest.skip("drift_start not run")
    from openpyxl import load_workbook
    out = survey_report.build("drift_start", tmp_path / "r.xlsx")
    wb = load_workbook(out)
    assert wb.sheetnames == ["Results", "Breakdowns", "Run quality + issues"]
    assert all(ws["A1"].value.startswith("SYNTHETIC PRE-TEST") for ws in wb)
    items = {r[0].value for r in wb["Results"].iter_rows(min_row=5) if r[0].value}
    assert {"P_Q3", "P_Q8", "S_Q1", "S_Q5.2", "S_Q13.5", "S_Q14", "S_END"} <= items
