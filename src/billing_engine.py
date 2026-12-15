"""Step 5B — deterministic billing first (zero LLM arithmetic).

Sample 1: exact net semester bills under each policy model at baseline credits and baseline minus
one course (-3 cr), applying the four aid mechanics, the 9-credit pay floor, the merit_waiver_cap
toggle and hold_harmless_2yr_continuing (HH_01). Also prices one transfer alternative (Q6: the
lowest-cost program-available Utah 4-year public, verified 2026-27 prices, $0 grants) and a stop-out
option. Undergraduates (Sample 1) only.

    python src/billing_engine.py                    # default paired ledgers
    python src/billing_engine.py --secondary-sweeps # + the gao_standardized offer format
    python src/billing_engine.py --validate-schema  # build + Step 5B gate
"""
from __future__ import annotations

import argparse
import json
import sys
from decimal import ROUND_HALF_UP, Decimal

import jsonschema
import pandas as pd

from canonical_schema import (BILLING, INSTITUTION_NAMES, PROFILES, RESEARCH, SAMPLE_ID, SCHEMAS,
                              TRANSFER_INSTITUTIONS, COLLEGE_FAMILY, atomic_write_csv, atomic_write_jsonl, frozen, load_config,
                              read_csv_safe, read_jsonl)

CFG = load_config()
B = CFG["billing"]
AUDIT: list[dict] = []


def money(x: float) -> float:
    return float(Decimal(repr(float(x))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


# ------------------------------------------------------------------------------ USU tables
class USU:
    def __init__(self):
        t = read_csv_safe(frozen("tuition_schedules"))
        self.t = {(r.policy_model, r.residency, int(r.credits)): r for _, r in t.iterrows()}

    def row(self, model, res, credits):
        return self.t[(model, res, int(credits))]

    def tuition(self, model, res, credits):
        return 0.0 if credits <= 0 else float(self.row(model, res, credits).tuition_usd)

    def total(self, model, res, credits):
        return 0.0 if credits <= 0 else float(self.row(model, res, credits).total_pre_aid_usd)


USU_T = USU()


def differential(model, rate, dcredits):
    # T3: undergraduate differential exists only under the current schedule (folded into the Model A base).
    return rate * dcredits if model == "Current_Schedule" else 0.0


def charges(model, res, credits, rate, dcredits):
    return USU_T.total(model, res, credits) + differential(model, rate, dcredits)


def aid_amount(fin, model, res, credits, chg, toggles, rate, dcredits_at):
    """Institutional gift aid applied this semester (WAIVER_CAP_01: never above eligible charges)."""
    t = fin["aid_type"]
    if t == "no_gift_aid" or credits < B["pay_floor_credits"]:
        return 0.0
    tuition = USU_T.tuition(model, res, credits)
    if t == "fixed_dollar":
        return money(min(float(fin["annual_or_sem_gift_aid_usd"]) / 2.0, tuition))
    if t == "percentage_of_eligible_tuition":
        return money(float(fin["aid_pct"]) * tuition)
    if t == "waiver":  # Presidential: tuition + fees + 100% differential
        if toggles["merit_waiver_cap"] == "capped_at_12_credits" and credits > 12:
            return money(min(chg, charges(model, res, 12, rate, dcredits_at(12))))
        return money(chg)
    raise ValueError(t)


def net_bill(fin, model, res, credits, toggles, rate, dcredits_at):
    if credits <= 0:
        return 0.0
    chg = money(charges(model, res, credits, rate, dcredits_at(credits)))
    return money(max(0.0, chg - aid_amount(fin, model, res, credits, chg, toggles, rate, dcredits_at)))


# ------------------------------------------------------------------------------ Sample 1
def _s1_context(p, toggles=None):
    toggles = toggles or p["simulation_config"]["toggles"]
    ac, fin = p["academic_and_school_context"], p["financial_aid_and_billing"]
    res, base = fin["billed_residency"], int(ac["baseline_credits"])
    m1 = base - B["minus_one_course_credits"]
    rate, dc = float(fin.get("differential_rate_per_credit_usd") or 0), int(ac.get("differential_credits") or 0)
    is_diff = bool(ac["marginal_course"].get("is_differential", dc > 0))

    def dcredits_at(load):
        if dc == 0:
            return 0
        if dc == base:
            return load
        if load == m1 and is_diff:
            return max(0, dc - B["minus_one_course_credits"])
        return min(dc, load)

    return toggles, fin, res, base, m1, rate, dcredits_at


def bill_at(p, model, credits, toggles=None) -> dict:
    """Sticker (tuition + mandatory fees + differential, before any aid) and net bill (after institutional gift aid
    and any hold-harmless transition credit) for one semester at an arbitrary credit load. Used by the tuition
    breakdown report; s1_billing gives the same net values at the loads it prices (tested)."""
    toggles, fin, res, base, m1, rate, dcredits_at = _s1_context(p, toggles)
    credits = int(credits)
    if credits <= 0:
        return {"sticker_usd": 0.0, "net_usd": 0.0}
    nb = lambda m, c: net_bill(fin, m, res, c, toggles, rate, dcredits_at)
    credit = 0.0
    if toggles["transition_aid"] == "hold_harmless_2yr_continuing" and model != "Current_Schedule":
        credit = money(max(0.0, nb(model, base) - nb("Current_Schedule", base)))
    return {"sticker_usd": money(charges(model, res, credits, rate, dcredits_at(credits))),
            "net_usd": money(max(0.0, nb(model, credits) - credit))}


def s1_billing(p, model, toggles=None):
    toggles, fin, res, base, m1, rate, dcredits_at = _s1_context(p, toggles)
    nb = lambda m, c: net_bill(fin, m, res, c, toggles, rate, dcredits_at)
    cur_b, cur_m1 = nb("Current_Schedule", base), nb("Current_Schedule", m1)
    raw = {c: nb(model, c) for c in {base, m1, 12, 15}}
    credit = 0.0
    if toggles["transition_aid"] == "hold_harmless_2yr_continuing" and model != "Current_Schedule":
        credit = money(max(0.0, raw[base] - cur_b))  # HH_01 at baseline load, applied to any priced load
    act = {c: money(max(0.0, v - credit)) for c, v in raw.items()}
    return {
        "current_net_bill_baseline": cur_b,
        "active_net_bill_baseline": act[base],
        "effective_delta_baseline_usd": money(act[base] - cur_b),
        "active_net_bill_minus_one_course": act[m1],
        "savings_if_drop_one_course_usd": money(act[base] - act[m1]),
        "current_net_bill_minus_one_course": cur_m1,
        "scenario_12cr_net_price": act[12],
        "scenario_15cr_net_price": act[15],
        "hold_harmless_credit_usd": credit,
        "baseline_credits": base, "minus_one_course_credits": m1,
        "period": "per semester (Fall 2027), tuition + mandatory fees + differential - institutional gift aid",
    }


# ------------------------------------------------------------------------------ transfer alternatives (Q6)
class Competitors:
    def __init__(self):
        c = read_csv_safe(frozen("competitor_prices"))
        self.c = c
        self.avail = read_csv_safe(frozen("program_availability"))

    def tuition_fees_sem(self, inst, credits, upper=False, residency="Resident"):
        if residency != "Resident":
            return self.nonresident_sem(inst, residency, upper)
        c = self.c[(self.c.institution_id == inst) & (self.c.residency == "Resident")]
        if inst == "U_of_U":
            cr = 15.0 if credits >= 15 else 12.0
            q = c[(c.credits == cr) & (c.period == "sem")]
            if upper:
                return float(q[q.applies_condition.str.contains("upper-division")].amount_usd.iloc[0])
            q = q[q.applies_condition.str.contains("lower-division")]
            return float(q.amount_usd.sum())
        q = c[(c.credits == 12.0) & c.component.isin(["tuition", "fees"])]
        if inst == "Weber_State":
            tag = "upper-division" if upper else "lower-division"
            tu = q[(q.component == "tuition") & q.applies_condition.str.contains(tag)].amount_usd.iloc[0]
            fe = q[q.component == "fees"].amount_usd.iloc[0]
            return float(tu + fe)
        return float(q.groupby("component").amount_usd.first().sum())

    def nonresident_sem(self, inst, residency, upper=False):
        """Out-of-state students stay out-of-state at any Utah public school. T4 prices: UVU semester tuition + fees
        (12-18 plateau); Weber and U of U annual tuition-and-fees lines (Weber: under / over 60 credits completed).
        WUE students get the school's WUE line where T4 has one (U of U), otherwise the nonresident price."""
        c = self.c[self.c.institution_id == inst]
        for res in ([residency, "Nonresident"] if residency == "WUE" else ["Nonresident"]):
            q = c[c.residency == res]
            if q.empty:
                continue
            if (q.period == "sem").any():
                q = q[(q.period == "sem") & (q.credits == 12.0)]
                return float(q.groupby("component").amount_usd.first().sum())
            if inst == "Weber_State" and len(q) > 1:
                q = q[q.applies_condition.str.startswith("60+") if upper else q.applies_condition.str.startswith("under 60")]
            return float(q.amount_usd.iloc[0]) / 2.0
        raise KeyError(f"no {residency} price for {inst}")

    def available(self, inst, college):
        fam = COLLEGE_FAMILY.get(college)
        if fam is None:
            return True
        v = self.avail[(self.avail.institution_id == inst) & (self.avail.usu_college_family == fam)].available.iloc[0]
        return v == "yes"  # a "partial" offering (e.g. a minor only) at a 4-year transfer school is not a full program

    @staticmethod
    def away_housing(inst):
        return {"U_of_U": 19198.0, "UVU": 15040.0, "Weber_State": money((4024 + 9572) / 2)}[inst]


COMP = Competitors()
AUDIT += [
    {"stage": "billing_engine", "item": "Weber housing", "decision": "midpoint of $4,024-$9,572 room+board range = $6,798", "ref": "T4"},
    {"stage": "billing_engine", "item": "UVU away housing", "decision": "UVU not-with-parents $15,040", "ref": "Q5"},
    {"stage": "billing_engine", "item": "part-time transfer load", "decision": "transfer alternative priced at a full-time 12-credit load even for 9-11 credit students (T4 has no part-time U of U / Weber rates)", "ref": "v5.3"},
    {"stage": "billing_engine", "item": "transfer grants", "decision": "competitor freshman awards do not apply to continuing transfers; transfer alternative has $0 grants", "ref": "Q6"},
]


def pell(hh, credits, period_div=1):
    """G23: federal Pell at a given per-semester load, prorated by enrollment intensity min(1, credits/12)."""
    pc = CFG["billing"].get("pell", {})
    if not pc.get("enabled") or credits <= 0:
        return 0.0
    ft = float(hh.get("pell_grant_annual_full_time_usd") or 0)
    return money(ft * min(1.0, credits / pc["full_time_credits"]) / period_div)


def household_capacity(hh, period_div=1):
    return money((float(hh["family_willing_to_pay_range_annual_usd"]) + float(hh["student_willing_to_borrow_max"])) / period_div)


def s1_options(p, bill):
    ac, fin, hh = p["academic_and_school_context"], p["financial_aid_and_billing"], p["household_financing"]
    base, m1 = bill["baseline_credits"], bill["minus_one_course_credits"]
    cap = household_capacity(hh, 2)
    usu_housing = money(B["housing_usu_logan_yr"] / 2)
    renew = fin.get("min_credits_for_renewal")
    mc = ac["marginal_course"]
    opts = [
        {"option_id": "USU_BASELINE", "logan": True, "credits": base, "net_bill_sem_usd": bill["active_net_bill_baseline"],
         "change_vs_current_schedule_sem_usd": bill["effective_delta_baseline_usd"],
         "housing_food_sem_usd": usu_housing, "graduation_delay_semesters": 0,
         "below_full_time": base < 12,   # v5.3: CDS B1 part-time band (9-11 credits)
         "award_renewal_risk": bool(renew and fin["aid_type"] != "no_gift_aid" and base * 2 < float(renew))},
        {"option_id": "USU_MINUS1", "logan": True, "credits": m1, "course_dropped": mc["name"],
         "net_bill_sem_usd": bill["active_net_bill_minus_one_course"],
         "savings_vs_baseline_sem_usd": bill["savings_if_drop_one_course_usd"],
         "below_full_time": m1 < 12, "housing_food_sem_usd": usu_housing,
         "graduation_delay_semesters": int(mc.get("graduation_delay_semesters_if_dropped", 0)),
         "award_renewal_risk": bool(renew and fin["aid_type"] != "no_gift_aid" and m1 * 2 < float(renew)),
         "decision_code_if_chosen": "return_drop_below_full_time" if m1 < 12 else "return_or_enroll_drop_one_course_or_12cr"},
    ]
    # Q6: one transfer alternative = lowest-cost program-available 4-year competitor
    best = None
    for inst in TRANSFER_INSTITUTIONS:
        if not COMP.available(inst, ac["primary_college"]):
            continue
        res = fin["billed_residency"] if B.get("transfer_price_by_residency") else "Resident"
        tf = money(COMP.tuition_fees_sem(inst, base, upper=bool(ac.get("completed_credits_over_60")), residency=res))
        hs = money(COMP.away_housing(inst) / 2)
        cand = {"option_id": f"XFER_{inst}", "logan": False, "credits": 0, "institution": INSTITUTION_NAMES[inst],
                "transfer_credits_load": 15 if base >= 15 else 12, "tuition_fees_sem_usd": tf, "grants_sem_usd": 0.0,
                "net_bill_sem_usd": tf, "housing_food_sem_usd": hs, "total_cost_sem_usd": money(tf + hs),
                "credits_accepted": True, "graduation_delay_semesters": None,
                "note": "credit acceptance assumed full; degree-timing effect unknown"}
        if best is None or cand["total_cost_sem_usd"] < best["total_cost_sem_usd"]:
            best = cand
    if best:
        opts.append(best)
    opts.append({"option_id": "STOPOUT", "logan": False, "credits": 0, "net_bill_sem_usd": 0.0,
                 "note": "take fall 2027 off", "graduation_delay_semesters": None})
    for o in opts:
        if "net_bill_sem_usd" in o:
            tot = o.get("total_cost_sem_usd", money(o["net_bill_sem_usd"] + o.get("housing_food_sem_usd", 0)))
            o["total_cost_sem_usd"] = tot
            load = o["credits"] if o["logan"] else o.get("transfer_credits_load", 0)
            o["pell_grant_sem_usd"] = pell(hh, load, 2)
            o["shortfall_vs_family_plus_borrowing_sem_usd"] = money(max(0.0, o["net_bill_sem_usd"] - o["pell_grant_sem_usd"] - cap))
    return opts


# ------------------------------------------------------------------------------ expansion
def scenario_runs(secondary: bool):
    e = CFG["experiment"]
    runs = [(m, e["default_offer_format"]) for m in e["default_policy_models"]]
    if secondary:
        runs += [(m, e["default_offer_format"]) for m in e["secondary_policy_models"]]
        runs += [(m, f) for m in e["default_policy_models"] for f in e["secondary_offer_formats"]]
    return runs


def ledger_record(p, model, fmt):
    rec = json.loads(json.dumps(p))
    rec["simulation_config"] = {"scenario_id": f"{p['synthetic_id']}|{model}|{fmt}", "policy_model": model,
                                "offer_format": fmt, "toggles": p["simulation_config"]["toggles"]}
    if p["sample_id"] != SAMPLE_ID:
        raise ValueError(f"{p['synthetic_id']}: only {SAMPLE_ID} profiles are supported, got {p['sample_id']!r}")
    bill = s1_billing(p, model)
    opts = s1_options(p, bill)
    rec["financial_aid_and_billing"]["billing_deterministic"] = bill
    rec["household_financing"]["financing_capacity_note"] = "family willing-to-pay + student borrowing max; work hours and emergency buffer listed separately"
    rec["decision_options"] = opts
    return rec


def build(secondary=False):
    profiles = read_jsonl(PROFILES / "profiles.jsonl")
    recs = [ledger_record(p, m, f) for (m, f) in scenario_runs(False) for p in profiles]
    recs.sort(key=lambda r: (r["synthetic_id"], r["simulation_config"]["scenario_id"]))
    atomic_write_jsonl(recs, BILLING / "scenario_ledgers.jsonl")
    out = {"default_records": len(recs)}
    if secondary:
        sec = [ledger_record(p, m, f) for (m, f) in scenario_runs(True)[len(scenario_runs(False)):] for p in profiles]
        atomic_write_jsonl(sec, BILLING / "scenario_ledgers_secondary.jsonl")
        out["secondary_records"] = len(sec)
    prev = read_csv_safe(BILLING / "billing_audit_log.csv") if (BILLING / "billing_audit_log.csv").exists() else pd.DataFrame()
    prev = prev[prev.get("stage", pd.Series(dtype=str)) != "billing_engine"] if len(prev) else prev
    atomic_write_csv(pd.concat([prev, pd.DataFrame(AUDIT)], ignore_index=True), BILLING / "billing_audit_log.csv")
    return recs, out


# ------------------------------------------------------------------------------ Step 5B gate
FIELDS = ["current_net_bill_baseline", "active_net_bill_baseline", "effective_delta_baseline_usd",
          "active_net_bill_minus_one_course", "savings_if_drop_one_course_usd", "current_net_bill_minus_one_course"]


def archetype_oracle() -> list[str]:
    errs = []
    arch = json.load(open(RESEARCH / "continuing_archetypes_a1_a6.json", encoding="utf-8"))
    profs = {p["synthetic_id"]: p for p in read_jsonl(PROFILES / "profiles.jsonl") if p["synthetic_id"].startswith("A")}
    for a in arch:
        p = profs[a["synthetic_id"]]
        for key, exp in a["expected"].items():
            model, ta, cap = key.split("|")
            tg = dict(p["simulation_config"]["toggles"], transition_aid=ta.split("=")[1], merit_waiver_cap=cap.split("=")[1])
            got = s1_billing(p, model, tg)
            for f in FIELDS:
                if abs(got[f] - exp[f]) > 0.005:
                    errs.append(f"{a['synthetic_id']} {key} {f}: got {got[f]} expected {exp[f]}")
    return errs


def validate(recs) -> dict:
    schema = json.load(open(SCHEMAS / "usu_v5_4_input.schema.json", encoding="utf-8"))
    v = jsonschema.Draft202012Validator(schema)
    schema_errs = sum(1 for r in recs for _ in v.iter_errors(r))
    oracle = archetype_oracle()
    pre_fall = [r["synthetic_id"] for r in recs
                if r["academic_and_school_context"].get("expected_graduation_term", "9999") < "2027_FA"]
    size = (BILLING / "scenario_ledgers.jsonl").stat().st_size
    ids = {r["synthetic_id"] for r in recs}
    res = {"jsonschema_errors": schema_errs, "archetype_oracle_mismatches": len(oracle),
           "pre_fall_2027_grads_in_s1": len(pre_fall), "non_s1_records": sum(r["sample_id"] != SAMPLE_ID for r in recs),
           "scenario_ledgers_bytes": size, "profiles": len(ids), "records": len(recs),
           "paired_complete": all(sum(1 for r in recs if r["synthetic_id"] == i) == 2 for i in list(ids)[:50])}
    res["PASS"] = (schema_errs == 0 and not oracle and not pre_fall and res["non_s1_records"] == 0 and size > 0)
    for e in oracle[:20]:
        print("ORACLE:", e)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--secondary-sweeps", action="store_true")
    ap.add_argument("--validate-schema", action="store_true")
    a = ap.parse_args()
    recs, out = build(a.secondary_sweeps)
    print(json.dumps(out))
    if a.validate_schema:
        res = validate(recs)
        print(json.dumps(res, indent=1))
        if not res["PASS"]:
            sys.exit(1)


if __name__ == "__main__":
    main()
