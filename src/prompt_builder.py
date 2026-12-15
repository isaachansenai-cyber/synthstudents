"""Step 7 — render externalized prompt templates from a billing ledger record (v5.4).

Undergraduates (Sample 1) only. Calibration targets and expected response shares never enter a prompt.

v5.4 (Argyle et al. 2023 + pitfall audit):
  * the persona lives in the system message after the rules; the price card, options and questions are a separate
    user message (instruction/profile vs question separation)
  * three persona formats (fidelity.prompt_format): "card" (second-person bullets), "backstory" (first-person
    narrative) and "interview" (first-person interview transcript); all three carry exactly the same facts
  * personality is described as behavior and history (no trait labels; see data_prep's word-overlap guard)
  * borrowing appears only as the dollar ceiling: the debt_tolerance toggle label is not shown, because it restated the
    debt-aversion trait as a hard rule and made the debt items near-deterministic (holdout check, 2026-12-14)
  * demographic_conditioned profiles add sex, race/ethnicity, first-generation status and age band to the persona;
    full_conditioned profiles never see them (zero-leakage gate, per arm)
  * neutral rule labels in P1, per-person item / option / block order (design.py), no example dollar figure
"""
from __future__ import annotations

import copy
import json
from string import Template

from canonical_schema import (AUDIT_ONLY_DEMOGRAPHICS, BINDING_CONSTRAINTS, COLLEGES, PRIMARY_DECISIONS, PROMPTS,
                              SAMPLE_ID, TRAITS, frozen, load_config, read_csv_safe)
import design
import response_noise
from question_bank import load_items

SYSTEM_TPL, USER_TPL, DECISIONS_TPL = "system_v5_4.txt", "user_v5_4.txt", "decisions_s1_v5_4.txt"
FORMATS = ("card", "backstory", "interview")
POLICY_DESC = {
    "Current_Schedule": "a 12-18-credit flat tuition plateau with fees and any differential charged separately (the same "
                        "structure USU Logan uses in 2026-27)",
    "Model_A_Per_Credit": "a per-credit structure: a base charge plus tuition for each credit, with most fees and "
                          "differentials pooled into the price",
}
# P1 wording (2026-12-14, user choice "mechanism + who pays"): only the two USU-published structures; the pooling
# difference is stated with who bears it, so fairness can enter the preference. Model B (no public USU source) removed.
P1_DESC = {
    "Current_Schedule": "flat tuition from 12 to 18 credits; mandatory student fees and any program differential (for "
                        "example in business or engineering) are charged separately on top of tuition (how USU Logan "
                        "charges in 2026-27)",
    "Model_A_Per_Credit": "a base charge plus tuition for each credit you take; most fees and all undergraduate program "
                          "differentials are pooled into that price, so every program pays the same rate and the cost of "
                          "the former differentials is shared by all students",
}
PERSONA_HEADING = {"card": "WHO YOU ARE", "backstory": "YOUR BACKSTORY (in your own words)",
                   "interview": "INTERVIEW WITH YOU (you are the student answering)"}
_T = {}


def tpl(name):
    if name not in _T:
        _T[name] = (PROMPTS / name).read_text(encoding="utf-8")
    return _T[name]


def system_static() -> str:
    """The rules part of the system message (identical in every prompt); the persona follows it."""
    # The rules hold no placeholders, only escaped "$$" amounts: unescape them exactly as substitution does,
    # so this matches the start of every rendered prompt ("$$0 ceiling" renders as "$0 ceiling").
    return Template(tpl(SYSTEM_TPL).split("=== $persona_heading")[0]).substitute()


_ANCH = None
_ANCH_PATH = None      # v5.4 variant runs: an alternative anchor file (the frozen file stays untouched)
RULE_TAG = False       # v5.4: P1 does not tag the rule in effect (holdout variant c: the tag did not drive P1; one less cue)


HYPOTHESIS = None      # hypothesis-test variants (2026-12-14); None = the production prompt
# h1_budget was adopted, then reverted to opt-in at the user's request (2026-12-14: credits and attitudes are the focus;
# the retention benchmark is reported instead). h3_p1_bills (bills in P1) is now the production P1.
HYPOTHESES = ("h1_budget", "h2_friction")


def set_hypothesis(name) -> None:
    """h1_budget: the bill the student already pays counts as covered (budget limits apply beyond it).
    h2_friction: the transfer and stop-out options describe their real frictions."""
    global HYPOTHESIS
    if name not in (None,) + HYPOTHESES:
        raise ValueError(f"unknown hypothesis {name!r}")
    HYPOTHESIS = name


def current_cover_sem(r) -> float:
    """h1 (opt-in): what the student already pays each semester after Pell under the 2026-27 structure at the usual load."""
    b = r["financial_aid_and_billing"]["billing_deterministic"]
    base = next(o for o in r["decision_options"] if o["option_id"] == "USU_BASELINE")
    return max(0.0, b["current_net_bill_baseline"] - base.get("pell_grant_sem_usd", 0.0))


def h1_uncovered(r, o) -> float:
    """The tuition bill after Pell beyond the larger of what the student pays now and family + borrowing. The profile's
    money limits were drawn independently of the bill, so for 58% of students they could not cover what they already
    pay; counting the current bill as covered removed the resulting status-quo exits (hypothesis check h1)."""
    hh = r["household_financing"]
    room = max(capacity_sem(hh), current_cover_sem(r))
    return round(max(0.0, o["net_bill_sem_usd"] - o.get("pell_grant_sem_usd", 0.0) - room), 2)


def use_anchor_file(path) -> None:
    global _ANCH, _ANCH_PATH
    _ANCH, _ANCH_PATH = None, path


def set_rule_tag(flag: bool) -> None:
    global RULE_TAG
    RULE_TAG = bool(flag)


def anchors():
    global _ANCH
    if _ANCH is None:
        a = read_csv_safe(_ANCH_PATH or frozen("trait_anchors"))
        _ANCH = {(r.trait, r.level): (r.anchor, r.anchor_first_person) for _, r in a.iterrows()}
    return _ANCH


def prompt_format() -> str:
    return load_config()["fidelity"]["prompt_format"]


def strip_demographics(rec: dict) -> dict:
    r = copy.deepcopy(rec)
    r.pop("audit_only_demographics", None)
    for k in AUDIT_ONLY_DEMOGRAPHICS:
        r.pop(k, None)
    return r


def usd(x, signed=False):
    if x is None:
        return "n/a"
    s = f"${abs(x):,.2f}"
    if signed:
        return ("+" if x > 0 else "-" if x < 0 else "") + s
    return ("-" if x < 0 else "") + s


# ------------------------------------------------------------------------------ facts shared by every format
PROGRAM_TEXT = {"major_only": "one major, no minor", "major_plus_minor": "one major plus a minor",
                "double_major": "a double major (two majors)"}
SEX_TEXT = {"female": "a woman", "male": "a man"}
RACE_TEXT = {"white": "White", "hispanic_latino": "Hispanic or Latino", "two_or_more": "of two or more races",
             "asian": "Asian", "black": "Black or African American",
             "aian_nhpi": "American Indian, Alaska Native, Native Hawaiian or Pacific Islander"}   # unknown / international: omitted
AGE_TEXT = {"25_plus": "25 or older", "under_25": "under 25"}
RESIDENCY_1P = {"Resident": "I pay Utah resident tuition", "Nonresident": "I'm billed as a nonresident",
                "WUE": "I'm billed at the Western Undergraduate Exchange (WUE) rate"}
CERTAINTY_TEXT = {"one_year_conditional": "renewed one year at a time, with conditions",
                  "four_year_renewable": "renewable for four years while I meet its conditions"}
PAYER_1P = {"student": "I'm the main one paying for school", "family": "my family is the main payer",
            "shared": "my family and I split the costs"}


def term_text(t: str) -> str:
    y, s = t.split("_")
    return f"{'spring' if s == 'SP' else 'fall'} {y}"


def demographic_parts(r) -> list[str] | None:
    """Rendered only for demographic_conditioned profiles (the stereotype test arm)."""
    if r.get("conditioning_arm") != "demographic_conditioned":
        return None
    d = r["audit_only_demographics"]
    parts = [SEX_TEXT[d["sex"]]]
    if d["race_ethnicity"] in RACE_TEXT:
        parts.append(RACE_TEXT[d["race_ethnicity"]])
    parts.append(f"age {AGE_TEXT[d['age_band']]}")
    parts.append("the first in my family to go to college" if d["first_generation_status"] == "yes"
                 else "not the first in my family to go to college")
    return parts


def aid_text(fin):
    t = fin["aid_type"]
    if t == "fixed_dollar":
        return f"fixed-dollar award of {usd(fin['annual_or_sem_gift_aid_usd'])}/yr (stays the same in dollars)"
    if t == "percentage_of_eligible_tuition":
        return f"award covering {int(round(fin['aid_pct'] * 100))}% of eligible tuition (moves with tuition)"
    if t == "waiver":
        return "Presidential tuition-and-fees waiver"
    return "no institutional gift aid ($0)"


def pell_text(hh, first_person=False):
    amt = float(hh.get("pell_grant_annual_full_time_usd") or 0)
    if amt <= 0:
        return "I'm not eligible for a federal Pell Grant." if first_person else "federal Pell Grant: not eligible"
    core = (f"{usd(amt)}/yr at full time (12+ credits), prorated below 12 credits; usable at USU Logan or any other "
            f"college, not if {'I' if first_person else 'you'} stop out")
    return f"My federal Pell Grant (estimated) is {core}." if first_person else f"federal Pell Grant (estimated): {core}"


def capacity_sem(hh):
    return (hh["family_willing_to_pay_range_annual_usd"] + hh["student_willing_to_borrow_max"]) / 2


def course_text(mc):
    if mc["delays_prereq_or_graduation"]:
        return (f"{mc['name']}; dropping it delays graduation by {mc['graduation_delay_semesters_if_dropped']} semester(s)")
    return f"{mc['name']}; dropping it does not delay graduation"


def personality(r, first_person):
    lt = r["latent_traits"]
    return [anchors()[(t, lt[t])][1 if first_person else 0] for t in TRAITS]


# ------------------------------------------------------------------------------ format 1: card (second person)
def persona_card(r):
    ac, fin, hh, tg = r["academic_and_school_context"], r["financial_aid_and_billing"], r["household_financing"], r["simulation_config"]["toggles"]
    lines = [
        f"- continuing USU Logan undergraduate, {COLLEGES[ac['primary_college']]}; field of study: {ac['major_field']}",
        f"- program: {PROGRAM_TEXT[ac.get('program_structure', 'major_only')]}",
        f"- class standing: {ac['class_standing']}; expected graduation: {term_text(ac['expected_graduation_term'])}",
        f"- usual load: {ac['baseline_credits']} credits" + (" (part time)" if ac["baseline_credits"] < 12 else "") +
        (f"; differential program: {ac['differential_program']}" if ac.get("differential_program") else ""),
        f"- course you could drop: {course_text(ac['marginal_course'])}",
        f"- residency: {fin['billed_residency']}; aid: {aid_text(fin)}; award certainty: {fin['offer_certainty_type']}",
    ]
    demo = demographic_parts(r)
    if demo:
        lines.append("- background: " + "; ".join(p.replace("my family", "your family") for p in demo))
    lines += [
        "HOUSEHOLD AND LIMITS:",
        f"- family can pay: {usd(hh['family_can_pay_range_annual_usd'])}/yr; family willing to pay: {usd(hh['family_willing_to_pay_range_annual_usd'])}/yr",
        f"- most you will borrow: {usd(hh['student_willing_to_borrow_max'])}/yr",
        f"- work: {hh['work_hours_per_week']} hrs/week; shift_flexibility: {tg['shift_flexibility']}" +
        (" (cannot add hours)" if tg["shift_flexibility"] == "fixed_shift" else " (could add hours)"),
        f"- emergency savings: {usd(hh['emergency_buffer_usd'])}; dependent children: {hh['dependent_children']}; primary payer: {hh['primary_payer']}",
        f"- {pell_text(hh)}",
        f"- family willing-to-pay + max borrowing = {usd(capacity_sem(hh))} per semester",
    ] + ([f"- you are paying your 2026-27 bill now: after Pell it comes to {usd(current_cover_sem(r))} per semester, and "
          "your family, borrowing, work and savings already cover it; the limits above apply to anything beyond what you pay now"]
         if HYPOTHESIS == "h1_budget" else []) + [
        "WHAT YOU ARE LIKE:",
    ] + [f"- {s}" for s in personality(r, False)]
    return "\n".join(lines)


# ------------------------------------------------------------------------------ shared first-person sentences
def fp_school(r):
    ac, fin = r["academic_and_school_context"], r["financial_aid_and_billing"]
    field = ac["major_field"]
    study = "I haven't declared a major yet and am still exploring" if field.startswith("undeclared") else f"I study {field}"
    s = (f"I'm a {ac['class_standing'].lower()} at USU Logan in the {COLLEGES[ac['primary_college']]}. {study}, with "
         f"{PROGRAM_TEXT[ac.get('program_structure', 'major_only')]}. I usually take {ac['baseline_credits']} credits a semester"
         f"{' (part time)' if ac['baseline_credits'] < 12 else ''} and expect to graduate in {term_text(ac['expected_graduation_term'])}.")
    if ac.get("differential_program"):
        s += f" My program carries a differential charge ({ac['differential_program']})."
    s += f" The course I could drop this fall is: {course_text(ac['marginal_course'])}."
    return s


def fp_aid(r):
    fin = r["financial_aid_and_billing"]
    aid_s = "I have no institutional gift aid ($0)" if fin["aid_type"] == "no_gift_aid" else f"I have a {aid_text(fin)}"
    return (f"{RESIDENCY_1P[fin['billed_residency']]} (residency: {fin['billed_residency']}). {aid_s}; award certainty: "
            f"{fin['offer_certainty_type']} ({CERTAINTY_TEXT.get(fin['offer_certainty_type'], fin['offer_certainty_type'].replace('_', ' '))}).")


def fp_money(r):
    hh, tg = r["household_financing"], r["simulation_config"]["toggles"]
    shift = ("I work a fixed shift (shift_flexibility: fixed_shift), so I can't add hours" if tg["shift_flexibility"] == "fixed_shift"
             else "my shifts are flexible (shift_flexibility: flexible_shift), so I could add hours")
    return (f"My family can pay about {usd(hh['family_can_pay_range_annual_usd'])} a year and is willing to pay "
            f"{usd(hh['family_willing_to_pay_range_annual_usd'])} a year. The most I'll borrow is "
            f"{usd(hh['student_willing_to_borrow_max'])} a year. I work "
            f"{hh['work_hours_per_week']} hours a week; {shift}. I have {usd(hh['emergency_buffer_usd'])} in emergency savings "
            f"and {hh['dependent_children']} dependent children, and {PAYER_1P[hh['primary_payer']]} (primary payer: "
            f"{hh['primary_payer']}). {pell_text(hh, True)} Family willing-to-pay + max borrowing = "
            f"{usd(capacity_sem(hh))} per semester." +
            (f" I'm paying my 2026-27 bill now: after Pell it comes to {usd(current_cover_sem(r))} per semester, and my "
             "family, borrowing, work and savings already cover it; those limits apply to anything beyond what I pay now."
             if HYPOTHESIS == "h1_budget" else ""))


def fp_demo(r):
    demo = demographic_parts(r)
    if not demo:
        return None
    return "About me: I'm " + ", ".join(demo[:-1]) + f", and {demo[-1]}."


# ------------------------------------------------------------------------------ format 2: backstory (first person)
def persona_backstory(r):
    p = personality(r, True)
    paras = [fp_school(r), fp_aid(r) + " " + fp_money(r)]
    if fp_demo(r):
        paras.append(fp_demo(r))
    paras.append(" ".join(p))
    return "\n\n".join(paras)


# ------------------------------------------------------------------------------ format 3: interview transcript
def persona_interview(r):
    p = personality(r, True)   # TRAITS order: debt, certainty, fairness, credit_efficiency, planning_stress
    qa = [("Tell me about where you are in school.", fp_school(r)),
          ("How are you paying for school?", fp_aid(r) + " " + fp_money(r))]
    if fp_demo(r):
        qa.append(("Tell me a little about yourself.", fp_demo(r).replace("About me: ", "")))
    qa += [("How do you handle paying for things like this?", f"{p[0]} {p[1]}"),
           ("What do you notice when the university changes how it charges?", p[2]),
           ("How do you put your schedule together?", f"{p[3]} {p[4]}")]
    return "\n".join(f"Interviewer: {q}\nMe: {a}" for q, a in qa)


RENDER = {"card": persona_card, "backstory": persona_backstory, "interview": persona_interview}


# ------------------------------------------------------------------------------ price card, options, questions
def s1_bill(r):
    b = r["financial_aid_and_billing"]["billing_deterministic"]
    tg = r["simulation_config"]["toggles"]
    lines = [
        f"- effective_delta_baseline_usd = {b['effective_delta_baseline_usd']:+.2f}  (your net semester bill at {b['baseline_credits']} credits under this rule minus what the 2026-27 structure would charge you; copy exactly)",
        f"- net bill at {b['baseline_credits']} credits: {usd(b['active_net_bill_baseline'])}/semester (2026-27 structure: {usd(b['current_net_bill_baseline'])})",
        f"- net bill at {b['minus_one_course_credits']} credits (one fewer course): {usd(b['active_net_bill_minus_one_course'])}/semester; saving {usd(b['savings_if_drop_one_course_usd'])}",
        f"- transition aid: {tg['transition_aid']}" + (f" (hold-harmless credit {usd(b['hold_harmless_credit_usd'])} already applied)" if b["hold_harmless_credit_usd"] else ""),
        f"- merit waiver cap: {tg['merit_waiver_cap']}",
    ]
    return "\n".join(lines)


def s1_options(r, gao):
    out = []
    for o in design.order_options(r["decision_options"], r["synthetic_id"]):
        oid = o["option_id"]
        if oid == "USU_BASELINE":
            d = f"Return to Logan at {o['credits']} credits: net bill {usd(o['net_bill_sem_usd'])}/sem (change {usd(o['change_vs_current_schedule_sem_usd'], True)} vs the 2026-27 structure); housing & food {usd(o['housing_food_sem_usd'])}/sem; graduation on time"
            if o.get("award_renewal_risk"):
                d += "; part time, so award renewal is already at risk (24 credits/yr rule)"
        elif oid == "USU_MINUS1":
            d = (f"Return to Logan without '{o['course_dropped']}' at {o['credits']} credits: net bill {usd(o['net_bill_sem_usd'])}/sem "
                 f"(saves {usd(o['savings_vs_baseline_sem_usd'])}); {'below full time; ' if o['below_full_time'] else ''}"
                 f"graduation delay {o['graduation_delay_semesters']} semester(s)"
                 f"{'; award renewal at risk (24 credits/yr rule)' if o['award_renewal_risk'] else ''}; decision code {o['decision_code_if_chosen']}")
        elif oid.startswith("XFER_"):
            d = (f"Transfer to {o['institution']} (full-time, {o['transfer_credits_load']} cr there; Logan credits 0): tuition & fees {usd(o['tuition_fees_sem_usd'])}/sem, grants $0, "
                 f"housing & food {usd(o['housing_food_sem_usd'])}/sem; ")
            if HYPOTHESIS == "h2_friction":
                d += ("you would apply and be admitted as a transfer student and move away from Logan; completed general "
                      "education transfers as a block within Utah's public system, but major and upper-division courses are "
                      "evaluated course by course and some may not count toward the degree there; graduation-timing effect unknown")
            else:
                d += "credits assumed accepted; graduation-timing effect unknown"
        elif HYPOTHESIS == "h2_friction":
            d = ("Take fall 2027 off (stop out): $0 bill; no Pell for a term you are not enrolled; any federal student loans "
                 "you have enter repayment after a 6-month grace period; you would have to re-enroll for a later term; "
                 "graduation-timing effect unknown")
        else:
            d = "Take fall 2027 off (stop out): $0 bill; graduation-timing effect unknown"
        if "shortfall_vs_family_plus_borrowing_sem_usd" in o and oid != "STOPOUT":
            if o.get("pell_grant_sem_usd"):
                d += f"; Pell {usd(o['pell_grant_sem_usd'])}/sem"
            if HYPOTHESIS == "h1_budget":
                d += f"; tuition bill uncovered (beyond what you pay now and Pell + family + borrowing): {usd(h1_uncovered(r, o))}/sem"
            else:
                d += f"; tuition bill uncovered by Pell + family + borrowing: {usd(o['shortfall_vs_family_plus_borrowing_sem_usd'])}/sem"
        out.append(f"- {oid}: {d}" if not gao else f"| {oid} | {d.replace('; ', ' | ')} |")
    return "\n".join(out)


def ordered_items(sid):
    by = {i["q_id"]: i for i in load_items()}
    return [by[q] for q in design.plan(sid)["item_order"]]


def question_blocks(r, noise: bool):
    sid = r["synthetic_id"]
    dec = "=== DECISION QUESTIONS ===\n" + tpl(DECISIONS_TPL).strip()
    items = "\n".join(f"{q['q_id']}. {q['text']}" for q in ordered_items(sid))
    att = ("=== ATTITUDE ITEMS (1 Strongly disagree | 2 Disagree | 3 Neither agree nor disagree | 4 Agree | 5 Strongly agree) ===\n"
           "Score what each sentence says, as this person. \"This tuition rule\" means the fall 2027 rule in effect for you, shown above.\n"
           + ((response_noise.prompt_block(sid) + "\n\n") if noise else "") + items)
    first = design.plan(sid)["block_order"] == "attitudes_first"
    return "\n\n".join([att, dec] if first else [dec, att])


def p1_bills(r) -> dict:
    """The person's net semester bill at the usual load under each P1 arrangement, with the person's own aid and
    transition-aid toggles (identical whichever rule is in effect for them). Shown in the bill prompt's P1 since
    2026-12-14 (user decision, after check h3); the separate no-bill P1 call is the bill-free structure preference."""
    import billing_engine
    return {m: billing_engine.s1_billing(r, m)["active_net_bill_baseline"] for m in P1_DESC}


def p1_block(r):
    sid, active = r["synthetic_id"], r["simulation_config"]["policy_model"]
    out = []
    for label, model in design.label_to_model(sid).items():
        tag = " [the rule in effect for you in fall 2027]" if model == active and RULE_TAG else ""
        b = p1_bills(r)
        tag += f"; your net bill at {r['financial_aid_and_billing']['billing_deterministic']['baseline_credits']} credits: {usd(b[model])}/semester"
        out.append(f"- {label}: {P1_DESC[model]}{tag}")
    return "\n".join(out)


# ------------------------------------------------------------------------------ output spec
def delta_quote(delta: float) -> str:
    """The exact bill-change string the reasoning must open with (gate 6), e.g. "+$1,817.76" or "$0.00 change"."""
    return "'$0.00 change'" if abs(delta) < 0.005 else f"'{usd(delta, True)}'"


def output_spec(r):
    """Typed skeleton: string fields quoted, numeric/boolean placeholders unquoted, the exact delta pre-filled.
    Key order follows the person's block order; item keys follow their item order; P1 uses their neutral labels."""
    sid = r["synthetic_id"]
    delta = r["financial_aid_and_billing"]["billing_deterministic"]["effective_delta_baseline_usd"]
    opts = " | ".join(o["option_id"] for o in design.order_options(r["decision_options"], sid))
    absorbers = (["student_retains_windfall"] if delta < 0 else []) + [
        "institutional_waiver_or_transition_aid", "reduced_credit_attempt", "increased_work_hours", "additional_student_loans",
        "family_contribution", "emergency_savings_depletion", "not_applicable_declined"] + \
        (["no_change_not_applicable"] if abs(delta) < 0.005 else [])
    q = ",\n".join(f'    "{i["q_id"]}": <integer 1-5>' for i in ordered_items(sid))
    labels = " | ".join(design.label_to_model(sid))
    reasoning = f'  "reasoning": "<20-450 characters; begin with {delta_quote(delta)} (your bill change, not a net bill or uncovered amount)>"'
    decision = f"""  "decision_block": {{
    "effective_delta_usd_confirmed": {json.dumps(round(float(delta), 2))},
    "returns_or_enrolls_usu_logan": <true or false>,
    "primary_decision": "<{' | '.join(PRIMARY_DECISIONS)}>",
    "chosen_option_id": "<{opts}>",
    "planned_registered_credits": <integer: Logan credits of the chosen option>,
    "dropped_one_course_or_15to12": <true or false>,
    "graduation_delay_semesters": <integer or null>,
    "primary_absorber": "<{' | '.join(absorbers)}>",
    "secondary_absorber": "<none | increased_work_hours | additional_student_loans | family_contribution | co_curricular_department_loss>",
    "binding_constraint": "<{' | '.join(BINDING_CONSTRAINTS)}>",
    "preferred_model": "<{labels}>"
  }}"""
    attitudes = f'  "attitudes_and_items": {{\n{q}\n  }}'
    head = [f'  "synthetic_id": "{sid}"', f'  "sample_id": "{r["sample_id"]}"',
            f'  "scenario_id": "{design.scenario_token(r["simulation_config"]["scenario_id"])}"']
    body = [attitudes, reasoning, decision] if design.plan(sid)["block_order"] == "attitudes_first" else [reasoning, decision, attitudes]
    return "{\n" + ",\n".join(head + body) + "\n}"


def build_messages(ledger_rec: dict, attitude_noise: bool | None = None, fmt: str | None = None) -> tuple[list[dict], str]:
    """attitude_noise: None = follow config (attitude_noise.enabled); True/False forces it (calibration runs).
    fmt: persona format (card | backstory | interview); None = config fidelity.prompt_format."""
    fmt = fmt or prompt_format()
    if fmt not in FORMATS:
        raise ValueError(f"unknown prompt format {fmt!r}")
    if ledger_rec.get("sample_id") != SAMPLE_ID:
        raise ValueError(f"{ledger_rec.get('synthetic_id')}: only {SAMPLE_ID} records can be prompted, got {ledger_rec.get('sample_id')!r}")
    keep_demo = ledger_rec.get("conditioning_arm") == "demographic_conditioned"
    r = copy.deepcopy(ledger_rec) if keep_demo else strip_demographics(ledger_rec)
    gao = r["simulation_config"]["offer_format"] == "gao_standardized"
    noise = response_noise.enabled() if attitude_noise is None else attitude_noise
    system = Template(tpl(SYSTEM_TPL)).substitute(persona_heading=PERSONA_HEADING[fmt], persona=RENDER[fmt](r))
    user = Template(tpl(USER_TPL)).substitute(
        offer_format_label="standardized comparison format" if gao else "as presented in your bill / award letter",
        policy_description=POLICY_DESC[r["simulation_config"]["policy_model"]],
        billing_card=s1_bill(r),
        options_block=s1_options(r, gao),
        question_blocks=question_blocks(r, noise),
        p1_block=p1_block(r),
        output_spec=output_spec(r),
    )
    user = apply_hypothesis_text(user)
    return [{"role": "system", "content": system}, {"role": "user", "content": user}], system + "\n" + user


P1_SEPARATE_TPL = "p1_separate_v5_4.txt"


def build_p1_messages(ledger_rec: dict, fmt: str | None = None) -> tuple[list[dict], str]:
    """P1 asked on its own (P1 check, 2026-12-14): the persona and the two structure descriptions only, in a separate
    call with no bill, no options and no rule in effect, so the answer cannot depend on which rule's bill was shown.
    Neutral labels follow the person's design plan (same as in the main prompt)."""
    fmt = fmt or prompt_format()
    keep_demo = ledger_rec.get("conditioning_arm") == "demographic_conditioned"
    r = copy.deepcopy(ledger_rec) if keep_demo else strip_demographics(ledger_rec)
    sid = r["synthetic_id"]
    sys_t, user_t = tpl(P1_SEPARATE_TPL).split("USER:\n")
    sys_t = sys_t.replace("SYSTEM:\n", "", 1)
    lines = "\n".join(f"- {label}: {P1_DESC[model]}" for label, model in design.label_to_model(sid).items())
    labels = " | ".join(design.label_to_model(sid))
    system = Template(sys_t).substitute(persona_heading=PERSONA_HEADING[fmt], persona=RENDER[fmt](r)).rstrip("\n")
    user = Template(user_t).substitute(p1_block=lines, synthetic_id=sid, labels=labels).rstrip("\n")
    return [{"role": "system", "content": system}, {"role": "user", "content": user}], system + "\n" + user


H_TEXT = {
    "h1_budget": [(
        "\"Uncovered\" = the part of an option's tuition bill that Pell + family + borrowing does NOT cover; any uncovered amount\n"
        "must come from work earnings or savings, and $0.00 uncovered means the option fits Pell + family + borrowing alone.",
        "\"Uncovered\" = the part of an option's tuition bill, after Pell, beyond both what you pay now and family + borrowing;\n"
        "any uncovered amount must come from work earnings or savings, and $0.00 uncovered means the option fits what you\n"
        "already pay or Pell + family + borrowing.")],
}


def apply_hypothesis_text(user: str) -> str:
    for old, new in H_TEXT.get(HYPOTHESIS, []):
        if user.count(old) != 1:
            raise RuntimeError(f"{HYPOTHESIS}: template text to replace not found exactly once")
        user = user.replace(old, new)
    return user
