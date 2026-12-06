"""Step 7 — render externalized prompt templates from a billing ledger record.

Audit-only demographics are stripped before anything is rendered (zero leakage). Calibration targets
and expected response shares never enter a prompt.
"""
from __future__ import annotations

import copy
import json
from string import Template

from canonical_schema import (AUDIT_ONLY_DEMOGRAPHICS, COLLEGES, PRIMARY_DECISIONS_S1, PRIMARY_DECISIONS_S2,
                              PROMPTS, TRAITS, frozen, read_csv_safe)
import response_noise
from question_bank import load_items

POLICY_DESC = {
    "Current_Schedule": "the current 2026-27 schedule (flat tuition plateau from 12 to 18 credits; fees and any differential charged separately)",
    "Model_A_Per_Credit": "the proposed per-credit model (a base charge plus tuition for each credit; most fees and differentials pooled into the price)",
    "Model_B_Pooled_Plateau": "a pooled plateau (one flat price from 12 to 18 credits with most fees and differentials pooled)",
}
_T = {}


def tpl(name):
    if name not in _T:
        _T[name] = (PROMPTS / name).read_text(encoding="utf-8")
    return _T[name]


_ANCH = None


def anchors():
    global _ANCH
    if _ANCH is None:
        a = read_csv_safe(frozen("trait_anchors"))
        _ANCH = {(r.trait, r.level): r.anchor for _, r in a.iterrows()}
    return _ANCH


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


def trait_lines(lt):
    # descriptions only: a bare "debt aversion: LOW" label invites double-negative misreadings of reverse-worded items
    out = [f"- {t.replace('_', ' ')}: {anchors()[(t, lt[t])]}" for t in TRAITS]
    out.append(f"- USU Logan is your unconditional first choice: {'yes' if lt['unconditional_first_choice'] else 'no'}")
    out.append(f"- parent/guardian has hard conditions on cost or distance: {'yes' if lt['parent_hard_constraints'] else 'no'}")
    return "\n".join(out)


def pell_line(hh):
    amt = float(hh.get("pell_grant_annual_full_time_usd") or 0)
    if amt <= 0:
        return "- federal Pell Grant: not eligible"
    return (f"- federal Pell Grant (estimated): {usd(amt)}/yr at full time (12+ credits), prorated below 12 credits; "
            f"usable at USU Logan or any other college, not if you stop out or skip college")


def household_lines(hh, tg, per):
    div = 2 if per == "semester" else 1
    return "\n".join([
        f"- family can pay: {usd(hh['family_can_pay_range_annual_usd'])}/yr; family willing to pay: {usd(hh['family_willing_to_pay_range_annual_usd'])}/yr",
        f"- most the student will borrow: {usd(hh['student_willing_to_borrow_max'])}/yr (debt tolerance: {tg['debt_tolerance']})",
        f"- work: {hh['work_hours_per_week']} hrs/week; shift: {tg['shift_flexibility']}" +
        (" (cannot add hours)" if tg["shift_flexibility"] == "fixed_shift" else " (could add hours)"),
        f"- emergency savings: {usd(hh['emergency_buffer_usd'])}; dependent children: {hh['dependent_children']}; primary payer: {hh['primary_payer']}",
        pell_line(hh),
        f"- family willing-to-pay + max borrowing = "
        f"{usd((hh['family_willing_to_pay_range_annual_usd'] + hh['student_willing_to_borrow_max']) / div)} per {per}. "
        f"'Uncovered' below = the part of an option's {'tuition bill' if per == 'semester' else 'price'} that Pell + family + borrowing does "
        f"NOT cover; any uncovered amount must come from work earnings or savings, and $0.00 uncovered means the option "
        f"fits Pell + family + borrowing alone",
    ])


def aid_text(fin):
    t = fin["aid_type"]
    if t == "fixed_dollar":
        return f"fixed-dollar award of {usd(fin['annual_or_sem_gift_aid_usd'])}/yr (stays the same in dollars)"
    if t == "percentage_of_eligible_tuition":
        return f"award covering {int(round(fin['aid_pct'] * 100))}% of eligible tuition (moves with tuition)"
    if t == "waiver":
        return "Presidential tuition-and-fees waiver"
    return "no institutional gift aid ($0)"


# ------------------------------------------------------------------------------ Sample 1
def s1_card(r):
    ac, fin, hh, tg = r["academic_and_school_context"], r["financial_aid_and_billing"], r["household_financing"], r["simulation_config"]["toggles"]
    mc = ac["marginal_course"]
    prof = [
        f"- continuing USU Logan undergraduate, {COLLEGES[ac['primary_college']]}" +
        (" (humanities major)" if ac.get("humanities_subgroup_flag") else ""),
        f"- class standing: {ac['class_standing']}; expected graduation: {ac['expected_graduation_term'].replace('_', ' ')}",
        f"- usual load: {ac['baseline_credits']} credits" +
        (f"; differential program: {ac['differential_program']}" if ac.get("differential_program") else ""),
        f"- course you could drop: {mc['name']}" +
        (f" - dropping it delays graduation by {mc['graduation_delay_semesters_if_dropped']} semester(s)" if mc["delays_prereq_or_graduation"] else " - dropping it does not delay graduation"),
        f"- residency: {fin['billed_residency']}; aid: {aid_text(fin)}; award certainty: {fin['offer_certainty_type']}",
        "HOUSEHOLD AND LIMITS:", household_lines(hh, tg, "semester"),
        "PERSONALITY:", trait_lines(r["latent_traits"]),
    ]
    return "\n".join(prof)


def s1_bill(r):
    b = r["financial_aid_and_billing"]["billing_deterministic"]
    tg = r["simulation_config"]["toggles"]
    lines = [
        f"- effective_delta_baseline_usd = {b['effective_delta_baseline_usd']:+.2f}  (your net semester bill at {b['baseline_credits']} credits under this rule minus the current schedule; copy exactly)",
        f"- net bill at {b['baseline_credits']} credits: {usd(b['active_net_bill_baseline'])}/semester (current schedule: {usd(b['current_net_bill_baseline'])})",
        f"- net bill at {b['minus_one_course_credits']} credits (one fewer course): {usd(b['active_net_bill_minus_one_course'])}/semester; saving {usd(b['savings_if_drop_one_course_usd'])}",
        f"- transition aid: {tg['transition_aid']}" + (f" (hold-harmless credit {usd(b['hold_harmless_credit_usd'])} already applied)" if b["hold_harmless_credit_usd"] else ""),
        f"- merit waiver cap: {tg['merit_waiver_cap']}",
    ]
    return "\n".join(lines)


def s1_options(r, gao):
    out = []
    for o in r["decision_options"]:
        oid = o["option_id"]
        if oid == "USU_BASELINE":
            d = f"Return to Logan at {o['credits']} credits: net bill {usd(o['net_bill_sem_usd'])}/sem (change {usd(o['change_vs_current_schedule_sem_usd'], True)}); housing & food {usd(o['housing_food_sem_usd'])}/sem; graduation on time"
        elif oid == "USU_MINUS1":
            d = (f"Return to Logan without '{o['course_dropped']}' at {o['credits']} credits: net bill {usd(o['net_bill_sem_usd'])}/sem "
                 f"(saves {usd(o['savings_vs_baseline_sem_usd'])}); {'below full time; ' if o['below_full_time'] else ''}"
                 f"graduation delay {o['graduation_delay_semesters']} semester(s)"
                 f"{'; award renewal at risk (24 credits/yr rule)' if o['award_renewal_risk'] else ''}; decision code {o['decision_code_if_chosen']}")
        elif oid.startswith("XFER_"):
            d = (f"Transfer to {o['institution']} (full-time, {o['transfer_credits_load']} cr there; Logan credits 0): tuition & fees {usd(o['tuition_fees_sem_usd'])}/sem, grants $0, "
                 f"housing & food {usd(o['housing_food_sem_usd'])}/sem; credits assumed accepted; graduation-timing effect unknown")
        else:
            d = "Take fall 2027 off (stop out): $0 bill; graduation-timing effect unknown"
        if "shortfall_vs_family_plus_borrowing_sem_usd" in o and oid != "STOPOUT":
            if o.get("pell_grant_sem_usd"):
                d += f"; Pell {usd(o['pell_grant_sem_usd'])}/sem"
            d += f"; tuition bill uncovered by Pell + family + borrowing: {usd(o['shortfall_vs_family_plus_borrowing_sem_usd'])}/sem"
        out.append(f"- {oid}: {d}" if not gao else f"| {oid} | {d.replace('; ', ' | ')} |")
    return "\n".join(out)


# ------------------------------------------------------------------------------ Sample 2
def s2_card(r):
    ac, fin, hh, tg = r["academic_and_school_context"], r["financial_aid_and_billing"], r["household_financing"], r["simulation_config"]["toggles"]
    prof = [
        f"- Utah high school senior at {ac['school_name']} ({ac['region_stratum']}), admitted to USU Logan with an aid offer",
        f"- unweighted HS GPA {ac['unweighted_hs_gpa']:.2f}; USU award band: {ac['gpa_scholarship_band']}",
        f"- intended program area: {COLLEGES[ac['intended_college']]}; concurrent-enrollment credits: {ac['degree_applicable_concurrent_credits']}",
        f"- Logan is {ac['travel_time_to_logan_min']:.0f} min from home ({'can live at home' if ac['can_live_at_home'] else 'would need to move'})",
        f"- already-planned deferral: {ac['pre_existing_deferral_plan'].replace('_', ' ')}",
        "HOUSEHOLD AND LIMITS (decided together by student and parent/guardian):", household_lines(hh, tg, "year"),
        "PERSONALITY:", trait_lines(r["latent_traits"]),
    ]
    return "\n".join(prof)


def s2_bill(r):
    b = r["financial_aid_and_billing"]["billing_deterministic"]
    return "\n".join([
        f"- effective_delta_baseline_usd = {b['effective_delta_baseline_usd']:+.2f}  (USU Logan net semester bill at 15 credits under this rule minus the current schedule; copy exactly)",
        f"- USU Logan net bill at 15 credits: {usd(b['active_net_bill_baseline'])}/semester (current schedule: {usd(b['current_net_bill_baseline'])})",
        f"- USU Logan net bill at 12 credits: {usd(b['scenario_12cr_net_price'])}/semester (saves {usd(b['savings_if_drop_one_course_usd'])} vs 15)",
        "- All option prices below are ANNUAL (two semesters) and already net of gift aid; do not subtract anything.",
    ])


def s2_options(r, gao):
    comp = {c["option_id"]: c for c in r.get("competing_options", [])}
    out = []
    if gao:
        out.append("| option_id | school | Logan credits if chosen | tuition & fees | gift aid | net tuition | housing & food | total annual price | award terms | Pell (est.) | uncovered by Pell + family + borrowing |")
    for o in r["decision_options"]:
        oid = o["option_id"]
        if o["logan"]:
            cells = [oid, "USU Logan", o["credits"], usd(o["tuition_fees_annual_usd"]), usd(o["gift_aid_annual_usd"]),
                     usd(o["net_tuition_annual_usd"]), usd(o["housing_food_annual_usd"]) + (" (at home)" if o["lives_at_home"] else " (on/near campus)"),
                     usd(o["total_price_annual_usd"]), f"{o['award']}; {o['award_duration']}", usd(o.get("pell_grant_annual_usd", 0)), usd(o["shortfall_vs_family_plus_borrowing_annual_usd"])]
        elif oid in comp:
            c = comp[oid]
            cells = [oid, c["institution"], "0 (full-time there)", usd(c["verified_tuition_fees_usd"]), usd(c["competitor_grants_usd"]),
                     usd(c["net_tuition_usd"]), usd(c["competitor_housing_usd"]) + (f" (commute {c['drive_minutes']:.0f} min)" if c["can_commute"] else f" (move; {c['drive_minutes']:.0f} min away)"),
                     usd(c["net_price_usd"]), f"{c['grant_name'].replace(' (GPA proxy)', '')}; {c['grant_certainty']}", usd(o.get("pell_grant_annual_usd", 0)), usd(o["shortfall_vs_family_plus_borrowing_annual_usd"])]
        else:
            out.append(f"- {oid}: {o['note']}" if not gao else f"| {oid} | {o['note']} |")
            continue
        if gao:
            out.append("| " + " | ".join(str(x) for x in cells) + " |")
        else:
            load = f"at {cells[2]} credits" if o["logan"] else "full-time there (Logan credits if chosen: 0)"
            out.append(f"- {oid}: {cells[1]} {load}. Tuition and fees {cells[3]} a year, gift aid {cells[4]}, "
                       f"so net tuition {cells[5]}; housing and food {cells[6]}; total annual price {cells[7]}. "
                       f"Award: {cells[8]}." + (f" Pell Grant (est.) {cells[9]} a year." if o.get("pell_grant_annual_usd") else "") +
                       f" Uncovered by Pell + family + borrowing: {cells[10]}.")
    return "\n".join(out)


# ------------------------------------------------------------------------------ output spec
def output_spec(r):
    """Typed skeleton: string fields quoted, numeric/boolean placeholders unquoted, the exact delta pre-filled."""
    s1 = r["sample_id"] == "sample1_continuing_ug"
    decisions = PRIMARY_DECISIONS_S1 if s1 else PRIMARY_DECISIONS_S2
    delta = r["financial_aid_and_billing"]["billing_deterministic"]["effective_delta_baseline_usd"]
    opts = " | ".join(o["option_id"] for o in r["decision_options"])
    # only the absorber codes that are logically valid for this signed bill change are offered
    absorbers = (["student_retains_windfall"] if delta < 0 else []) + [
        "institutional_waiver_or_transition_aid", "reduced_credit_attempt", "increased_work_hours", "additional_student_loans",
        "family_contribution", "emergency_savings_depletion", "not_applicable_declined"] + \
        (["no_change_not_applicable"] if abs(delta) < 0.005 else [])
    q = ",\n".join(f'    "{i["q_id"]}": <integer 1-5>' for i in load_items())
    return f"""{{
  "synthetic_id": "{r['synthetic_id']}",
  "sample_id": "{r['sample_id']}",
  "scenario_id": "{r['simulation_config']['scenario_id']}",
  "reasoning": "<20-450 characters>",
  "decision_block": {{
    "effective_delta_usd_confirmed": {json.dumps(round(float(delta), 2))},
    "returns_or_enrolls_usu_logan": <true or false>,
    "primary_decision": "<{' | '.join(decisions)}>",
    "chosen_option_id": "<{opts}>",
    "planned_registered_credits": <integer: Logan credits of the chosen option>,
    "dropped_one_course_or_15to12": <true or false>,
    "graduation_delay_semesters": <integer or null>,
    "primary_absorber": "<{' | '.join(absorbers)}>",
    "secondary_absorber": "<none | increased_work_hours | additional_student_loans | family_contribution | co_curricular_department_loss>",
    "binding_constraint": "<none_affordable_and_preferred | tuition_increase_breached_budget | competitor_net_price_or_commute_advantage | one_year_award_certainty_risk | parent_hard_veto | unconditional_preference_for_competitor | planned_non_price_deferral | academic_timing | work_schedule>",
    "parent_student_conflict_occurred": {"false" if s1 else "<true or false>"},
    "preferred_model": "<Current_Schedule | Model_A_Per_Credit | Model_B_Pooled_Plateau>"
  }},
  "attitudes_and_items": {{
{q}
  }}
}}"""


def build_messages(ledger_rec: dict, attitude_noise: bool | None = None) -> tuple[list[dict], str]:
    """attitude_noise: None = follow config (attitude_noise.enabled); True/False forces it (calibration runs)."""
    r = strip_demographics(ledger_rec)
    s1 = r["sample_id"] == "sample1_continuing_ug"
    gao = r["simulation_config"]["offer_format"] == "gao_standardized"
    items = "\n".join(f"{q['q_id']}. {q['text']}" for q in load_items())
    user = Template(tpl("user_v5_1.txt")).substitute(
        profile_card=s1_card(r) if s1 else s2_card(r),
        offer_format_label="standardized comparison format" if gao else "as presented in your bill / award letter",
        policy_description=POLICY_DESC[r["simulation_config"]["policy_model"]],
        billing_card=s1_bill(r) if s1 else s2_bill(r),
        options_block=s1_options(r, gao) if s1 else s2_options(r, gao),
        decision_section=tpl("decisions_s1_v5_1.txt" if s1 else "decisions_s2_v5_1.txt").strip(),
        items_block=((response_noise.prompt_block(r["synthetic_id"]) + "\n\n") if
                     (response_noise.enabled() if attitude_noise is None else attitude_noise) else "") + items,
        output_spec=output_spec(r),
    )
    system = tpl("system_v5_1.txt")
    return [{"role": "system", "content": system}, {"role": "user", "content": user}], system + "\n" + user
