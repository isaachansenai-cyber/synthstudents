"""University-scale rollup of the paired simulation: financial and organizational effects of Model A for one academic
year, scaled from the simulated Sample 1 students to the CDS continuing-undergraduate population.

Method
- Population: tuition_breakdown.scale_population (CDS 2025-26 B1 continuing degree-seeking undergraduates, 15,166).
  CDS B1 is USU-wide (all campuses), so totals are an upper bound for Logan.
- Weights: post-stratified to college x residency cells. Cell share = T5 college_share (CDS J1) x T5 residency mix
  (CDS F1: 70% resident; the Nonresident:WUE split of the 30% is scenario_assumed). No joint college x residency
  count is published, so cells assume independence.
- Two views, side by side: static (every student at their usual load, no behavioral response) and behavioral (the
  load each student chose under each plan; a student who leaves pays USU $0).
- Leave-rate recalibration (behavioral view): simulated status-quo leave is far above the retention benchmark
  (retention_benchmark.leave_target). One log-odds shift d is solved so the weighted Current-schedule leave rate equals
  the target; the same d is applied to each residency group's leave rate under both plans (this keeps the simulated
  odds ratios between plans and between residency groups). Stayers and leavers in each residency x plan cell are then
  reweighted to the shifted rates. The raw (unshifted) totals are reported alongside for reconciliation.
- Per year = 2 x one semester (Fall 2027 bills and choices assumed to repeat in spring).
- Uncertainty: stratified bootstrap over students (d re-solved in every draw) for 95% CIs, plus a replicate-noise
  band: the change in each total when the seed-43 replicate answers replace the main answers for the replicate
  students (the spread of answers the same model gives to the same student).
- Organizational conversions use CDS 2025-26 section I (Fall 2025): student-to-faculty ratio (I-2) and undergraduate
  class-section sizes (I-3). Assumptions that are not published are labelled ASSUMED in the inputs table.
- Housing and dining: no on-campus share for continuing undergraduates is published (CDS F1 left blank), so the
  auxiliary effect is a sensitivity over assumed shares, never part of the headline total.

  ./venv/bin/python src/university_rollup.py [--run-dir outputs/gpt4] [--out-root ...] [--tag full] [--boot 1000]

Writes to <out-root>/policy_reports/university_rollup[_tag]/: inputs.csv, weights.csv, recalibration.csv,
totals.csv, breakdowns.csv, org_effects.csv, housing_sensitivity.csv, summary.json.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from analysis_io import LEDGER_OVERRIDE, ledger_index, load_frame
from billing_engine import USU_T, bill_at
from build_profiles import Priors
from canonical_schema import GPT, ROOT, atomic_write_csv, atomic_write_json, load_config

C, A = "Current_Schedule", "Model_A_Per_Credit"
CDS = "https://www.usu.edu/oda/files/common-data-sets/CDS2025-26.pdf"
NAV = "https://nces.ed.gov/collegenavigator/?id=230728"
# Published or derived constants. kind: empirically_verified | derived | ASSUMED
INPUTS = {
    "required_fees_year_usd": (793, "empirically_verified", f"{CDS} G1 (2026-27, full-time, required fees)"),
    "food_housing_on_campus_year_usd": (9746, "empirically_verified", f"{CDS} G1 (double occupancy, max meal plan)"),
    "student_faculty_ratio": (20, "empirically_verified", f"{CDS} I-2 (Fall 2025, FTE students : FTE faculty)"),
    "instructional_faculty_ft": (1056, "empirically_verified", f"{CDS} I-1 A"),
    "instructional_faculty_pt": (237, "empirically_verified", f"{CDS} I-1 A"),
    "ug_class_sections_fall2025": (2406, "empirically_verified", f"{CDS} I-3 class sections (excl. subsections, distance)"),
    "ug_enrollment_fall2024_ipeds": (25706, "empirically_verified", f"{NAV} (Fall 2024, all undergraduates, all campuses)"),
    "credits_per_fte_student_sem": (15, "ASSUMED", "15 credits = 1 FTE student per semester (CDS G2 full-time band is 12-18)"),
    "credits_per_section": (3, "ASSUMED", "typical 3-credit lecture section"),
    "size_100_plus_midpoint": (150, "ASSUMED", "midpoint used for the open 100+ class-size bin in I-3"),
    "on_campus_share_scenarios": ((0.10, 0.20, 0.30), "ASSUMED", "no published on-campus share for continuing UG (CDS F1 blank)"),
}
# CDS I-3 class-section counts by size bin (Fall 2025); midpoints for the closed bins
I3_BINS = [(5.5, 503), (14.5, 630), (24.5, 656), (34.5, 252), (44.5, 97), (74.5, 164), (None, 104)]


MIN_CELL = 5   # smallest sample cell weighted on its own


def avg_section_size() -> float:
    mid100 = INPUTS["size_100_plus_midpoint"][0]
    seats = sum((m if m is not None else mid100) * n for m, n in I3_BINS)
    return seats / sum(n for _, n in I3_BINS)


# ------------------------------------------------------------------------------ person table
def person_table(df: pd.DataFrame, ledger: dict) -> pd.DataFrame:
    """One row per simulated student (archetypes excluded): cell keys, aid and Pell flags, and per plan the stay
    decision, credits chosen, graduation delay, mandatory fees, and static / behavioral net bills."""
    s = df[~df.is_archetype & (df.offer_format == "original_letter")]
    rows = []
    for sid, g in s.groupby("synthetic_id"):
        g = g.set_index("policy_model")
        if not {C, A} <= set(g.index):
            continue
        led_c = ledger[g.loc[C, "scenario_id"]]
        ac, fin = led_c["academic_and_school_context"], led_c["financial_aid_and_billing"]
        res, usual = fin["billed_residency"], int(g.loc[C, "baseline_credits"])
        row = {"synthetic_id": sid, "college": g.loc[C, "college"], "residency": res, "usual_load": usual,
               "pell": "Pell" if float(g.loc[C, "pell_full_time_usd"]) > 0 else "no Pell",
               "aid_type": g.loc[C, "aid_type"],
               "delay_if_drop": float(ac["marginal_course"].get("graduation_delay_semesters_if_dropped") or 0)}
        for m, tag in ((C, "cur"), (A, "a")):
            led = ledger[g.loc[m, "scenario_id"]]
            row.update(plan_fields(led, m, tag, g.loc[m], usual))
        rows.append(row)
    p = pd.DataFrame(rows)
    p["load_band"] = pd.cut(p.usual_load, [0, 11, 14, 99], labels=["<12", "12-14", "15+"]).astype(str)
    return p


def plan_fields(led, m, tag, r, usual) -> dict:
    res = led["financial_aid_and_billing"]["billed_residency"]
    stays = bool(r["returns_or_enrolls_usu_logan"])
    chosen = int(r["planned_registered_credits"]) if stays else 0
    fee = lambda c: 0.0 if c <= 0 else USU_T.total(m, res, c) - USU_T.tuition(m, res, c)
    delay = r.get("graduation_delay_semesters")
    return {f"stays_{tag}": stays, f"chosen_{tag}": chosen,
            f"dropped_{tag}": bool(r.get("dropped_one_course_or_15to12")) if stays else False,
            f"delay_{tag}": float(delay) if stays and pd.notna(delay) else 0.0,
            f"static_net_{tag}": bill_at(led, m, usual)["net_usd"], f"behav_net_{tag}": bill_at(led, m, chosen)["net_usd"],
            f"static_fees_{tag}": fee(usual), f"behav_fees_{tag}": fee(chosen)}


# ------------------------------------------------------------------------------ weights and recalibration
def cell_weights(p: pd.DataFrame, pop: int) -> pd.DataFrame:
    pr = Priors()
    cs = dict(zip(*pr.cat("S1", "ALL", "college_share")))
    rows = []
    for (col, res), g in p.groupby(["college", "residency"]):
        rs = dict(zip(*pr.cat("S1", col, "residency")))
        share = cs[col] / sum(cs.values()) * rs[res] / sum(rs.values())
        rows.append({"college": col, "residency": res, "n_sample": len(g), "pop_share": share,
                     "pop_count": pop * share, "weight": pop * share / len(g)})
    w = pd.DataFrame(rows)
    w["pop_count"] *= pop / w.pop_count.sum()   # renormalise over cells present in the sample
    w["weight"] = w.pop_count / w.n_sample
    # sparse cells (n < MIN_CELL): pool the college's two out-of-state cells (Nonresident + WUE) into one weight
    w["pooled"] = False
    for col, g in w[w.residency != "Resident"].groupby("college"):
        if (g.n_sample < MIN_CELL).any() and len(g) > 1:
            w.loc[g.index, "weight"] = g.pop_count.sum() / g.n_sample.sum()
            w.loc[g.index, "pooled"] = True
    return w


def logit(x):
    x = np.clip(x, 1e-6, 1 - 1e-6)
    return np.log(x / (1 - x))


def expit(x):
    return 1 / (1 + np.exp(-x))


def recalibrate(p: pd.DataFrame, w: np.ndarray, target: float):
    """Solve the common log-odds shift d and return per-plan adjusted weights plus the rate table."""
    out, table = {}, []
    groups = p.residency.values
    res_list = sorted(set(groups))
    W = {r: w[groups == r].sum() for r in res_list}
    rate = {(r, t): np.average(~p[f"stays_{t}"].values[groups == r], weights=w[groups == r]) for r in res_list for t in ("cur", "a")}
    f = lambda d: sum(W[r] * expit(logit(rate[(r, "cur")]) + d) for r in res_list) / sum(W.values()) - target
    lo, hi = -15.0, 15.0
    for _ in range(100):
        mid = (lo + hi) / 2
        lo, hi = (lo, mid) if f(mid) > 0 else (mid, hi)   # f rises with d
    d = (lo + hi) / 2
    for t in ("cur", "a"):
        adj = w.copy()
        for r in res_list:
            m = groups == r
            p0, p1 = rate[(r, t)], expit(logit(rate[(r, t)]) + d)
            leave = m & ~p[f"stays_{t}"].values
            stay = m & p[f"stays_{t}"].values
            if p0 > 0:
                adj[leave] *= p1 / p0
            if p0 < 1:
                adj[stay] *= (1 - p1) / (1 - p0)
            table.append({"residency": r, "plan": t, "pop_weight": W[r], "raw_leave": p0, "recalibrated_leave": p1})
        out[t] = adj
    return d, out, pd.DataFrame(table)


# ------------------------------------------------------------------------------ totals
METRICS = ["headcount_enrolled", "leavers", "sch_sem", "net_revenue_year", "fees_year", "students_dropping_course",
           "grad_delay_semesters_reported", "grad_delay_semesters_implied"]


def plan_totals(p: pd.DataFrame, w: np.ndarray, t: str, view: str) -> dict:
    stays = p[f"stays_{t}"].values if view == "behavioral" else np.ones(len(p), bool)
    credits = p[f"chosen_{t}"].values if view == "behavioral" else p.usual_load.values
    pre = "behav" if view == "behavioral" else "static"
    dropped = p[f"dropped_{t}"].values if view == "behavioral" else np.zeros(len(p), bool)
    return {"headcount_enrolled": (w * stays).sum(), "leavers": (w * ~stays).sum(), "sch_sem": (w * credits).sum(),
            "net_revenue_year": 2 * (w * p[f"{pre}_net_{t}"].values).sum(), "fees_year": 2 * (w * p[f"{pre}_fees_{t}"].values).sum(),
            "students_dropping_course": (w * dropped).sum(),
            "grad_delay_semesters_reported": (w * (p[f"delay_{t}"].values if view == "behavioral" else 0)).sum(),
            "grad_delay_semesters_implied": (w * dropped * p.delay_if_drop.values).sum()}


def all_totals(p, base_w, target, recal=True) -> dict:
    """{(view, plan): totals}; behavioral uses recalibrated weights when recal."""
    res = {}
    for view in ("static", "behavioral"):
        if view == "behavioral" and recal:
            _, adj, _ = recalibrate(p, base_w, target)
        for t in ("cur", "a"):
            w = adj[t] if (view == "behavioral" and recal) else base_w
            res[(view, t)] = plan_totals(p, w, t, view)
    return res


def flat(tot: dict) -> dict:
    out = {}
    for (view, t), d in tot.items():
        for k, v in d.items():
            out[(view, t, k)] = v
    for view in ("static", "behavioral"):
        for k in METRICS:
            out[(view, "change", k)] = tot[(view, "a")][k] - tot[(view, "cur")][k]
    return out


def bootstrap(p, w, target, n, seed=20261215) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    cells = [np.flatnonzero((p.college == c).values & (p.residency == r).values)
             for c, r in p[["college", "residency"]].drop_duplicates().itertuples(index=False)]
    draws = []
    for _ in range(n):
        idx = np.concatenate([rng.choice(ix, len(ix), replace=True) for ix in cells])
        q = p.iloc[idx].reset_index(drop=True)
        draws.append(flat(all_totals(q, w[idx], target)))
    return pd.DataFrame(draws)


def replicate_swap(p, rep: pd.DataFrame, ledger: dict) -> pd.DataFrame:
    """Copy of p with the replicate answers in place of the main answers for the replicate students."""
    q = p.set_index("synthetic_id").copy()
    for sid, g in rep[~rep.is_archetype].groupby("synthetic_id"):
        if sid not in q.index:
            continue
        g = g.set_index("policy_model")
        for m, tag in ((C, "cur"), (A, "a")):
            if m in g.index:
                f = plan_fields(ledger[g.loc[m, "scenario_id"]], m, tag, g.loc[m], int(q.loc[sid, "usual_load"]))
                for k, v in f.items():
                    q.loc[sid, k] = v
    return q.reset_index()


# ------------------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--run-dir", default=str(GPT))
    ap.add_argument("--tag", default="full")
    ap.add_argument("--out-root", default="")
    ap.add_argument("--ledger", default="")
    ap.add_argument("--boot", type=int, default=1000)
    args = ap.parse_args()
    if args.ledger:
        LEDGER_OVERRIDE[:] = [Path(args.ledger).resolve()]
    cfg = load_config()
    pop = int(cfg["tuition_breakdown"]["scale_population"])
    target = float(cfg["retention_benchmark"]["leave_target"])
    run_dir = Path(args.run_dir)
    out = (Path(args.out_root) if args.out_root else ROOT / "outputs") / "policy_reports" / (
        "university_rollup" if args.tag == "full" else f"university_rollup_{args.tag}")
    out.mkdir(parents=True, exist_ok=True)

    ledger = ledger_index()
    p = person_table(load_frame(run_dir, ledger=ledger), ledger)
    wt = cell_weights(p, pop)
    w = p.merge(wt[["college", "residency", "weight"]], on=["college", "residency"], how="left").weight.values

    d, adj, rtab = recalibrate(p, w, target)
    main_tot = flat(all_totals(p, w, target))
    raw_tot = flat(all_totals(p, w, target, recal=False))
    boot = bootstrap(p, w, target, args.boot)
    rep_dir = run_dir / "replicates"
    rep_tot, n_rep = None, 0
    if (rep_dir / "responses_raw.jsonl").exists():
        rep = load_frame(rep_dir, ledger=ledger)
        n_rep = rep[~rep.is_archetype].synthetic_id.nunique()
        rep_tot = flat(all_totals(replicate_swap(p, rep, ledger), w, target))

    rows = []
    for key, v in main_tot.items():
        view, plan, metric = key
        b = boot[key] if key in boot else pd.Series(dtype=float)
        rows.append({"view": view, "plan": plan, "metric": metric, "value": round(v, 2),
                     "ci95_low": round(float(b.quantile(0.025)), 2) if len(b) else None,
                     "ci95_high": round(float(b.quantile(0.975)), 2) if len(b) else None,
                     "replicate_swap_value": round(rep_tot[key], 2) if rep_tot else None,
                     "replicate_noise_abs": round(abs(rep_tot[key] - v), 2) if rep_tot else None,
                     "raw_no_recalibration": round(raw_tot[key], 2)})
    totals = pd.DataFrame(rows)

    # breakdowns: behavioral (recalibrated) and static change by group
    brk = []
    for col in ("college", "residency", "pell", "aid_type", "load_band"):
        for k in sorted(p[col].unique()):
            m = (p[col] == k).values
            for view in ("static", "behavioral"):
                tc = plan_totals(p[m], (adj["cur"] if view == "behavioral" else w)[m], "cur", view)
                ta = plan_totals(p[m], (adj["a"] if view == "behavioral" else w)[m], "a", view)
                brk.append({"dimension": col, "group": k, "view": view, "n_sample": int(m.sum()),
                            "pop_weight": round(float(w[m].sum()), 1),
                            **{f"{x}_current": round(tc[x], 1) for x in ("headcount_enrolled", "sch_sem", "net_revenue_year")},
                            **{f"{x}_model_a": round(ta[x], 1) for x in ("headcount_enrolled", "sch_sem", "net_revenue_year")},
                            **{f"{x}_change": round(ta[x] - tc[x], 1) for x in ("headcount_enrolled", "leavers", "sch_sem",
                                                                                 "net_revenue_year", "fees_year")},
                            "net_revenue_change_per_student_year": round((ta["net_revenue_year"] - tc["net_revenue_year"]) / w[m].sum(), 2)})
    breakdowns = pd.DataFrame(brk)

    # organizational conversions of the SCH change
    size = avg_section_size()
    sf, cps, cpf = INPUTS["student_faculty_ratio"][0], INPUTS["credits_per_section"][0], INPUTS["credits_per_fte_student_sem"][0]
    org = []
    for view in ("static", "behavioral"):
        key = (view, "change", "sch_sem")
        vals = {"value": main_tot[key], "ci95_low": boot[key].quantile(0.025), "ci95_high": boot[key].quantile(0.975)}
        for name, fn, basis in [
            ("SCH change per semester", lambda x: x, "weighted sum of credits"),
            ("student FTE change", lambda x: x / cpf, f"SCH / {cpf} (ASSUMED)"),
            ("instructional faculty FTE change", lambda x: x / cpf / sf, f"student FTE / {sf} (CDS I-2)"),
            ("course seats change", lambda x: x / cps, f"SCH / {cps} credits per section (ASSUMED)"),
            ("class sections change", lambda x: x / cps / size, f"seats / {size:.1f} avg section size (CDS I-3 midpoints)"),
        ]:
            org.append({"view": view, "measure": name, **{k: round(fn(v), 2) for k, v in vals.items()}, "basis": basis})
    for view in ("static", "behavioral"):
        for metric in ("headcount_enrolled", "students_dropping_course", "grad_delay_semesters_reported", "grad_delay_semesters_implied"):
            key = (view, "change", metric)
            org.append({"view": view, "measure": metric + " (change)", "value": round(main_tot[key], 2),
                        "ci95_low": round(boot[key].quantile(0.025), 2), "ci95_high": round(boot[key].quantile(0.975), 2),
                        "basis": "weighted count; semester terms per student" if "delay" in metric else "weighted count"})
    org = pd.DataFrame(org)

    rate = INPUTS["food_housing_on_campus_year_usd"][0]
    dl = main_tot[("behavioral", "change", "leavers")]
    hs = pd.DataFrame([{"on_campus_share_ASSUMED": s, "leaver_change": round(dl, 1),
                        "housing_dining_revenue_change_year_usd": round(-dl * s * rate, 0),
                        "note": "upper bound: assumes vacated beds are not refilled from the housing waitlist"}
                       for s in INPUTS["on_campus_share_scenarios"][0]])

    inputs = pd.DataFrame([{"input": k, "value": v[0] if not isinstance(v[0], tuple) else ", ".join(map(str, v[0])),
                            "kind": v[1], "source": v[2]} for k, v in INPUTS.items()] + [
        {"input": "scale_population", "value": pop, "kind": "empirically_verified",
         "source": "config tuition_breakdown.scale_population: " + cfg["tuition_breakdown"].get("scale_note", "")},
        {"input": "leave_target", "value": target, "kind": "derived", "source": "config retention_benchmark.leave_target"},
        {"input": "avg_ug_section_size", "value": round(size, 2), "kind": "derived", "source": "CDS I-3 midpoints"},
        {"input": "log_odds_shift_d", "value": round(d, 4), "kind": "derived", "source": "solved so weighted status-quo leave = leave_target"},
        {"input": "months_per_year_note", "value": "per year = 2 x semester", "kind": "ASSUMED", "source": "Fall 2027 choices repeat in spring"}])

    for name, frame in (("inputs", inputs), ("weights", wt.round(4)), ("recalibration", rtab.round(4)),
                        ("totals", totals), ("breakdowns", breakdowns), ("org_effects", org), ("housing_sensitivity", hs),
                        ("person_table", p)):
        atomic_write_csv(frame, out / f"{name}.csv")
    g = lambda view, plan, m: round(main_tot[(view, plan, m)], 1)
    summary = {
        "population": pop, "n_students_sample": len(p), "n_replicate_students": n_rep, "bootstrap_draws": args.boot,
        "leave_target": target, "log_odds_shift": round(d, 4),
        "headline": {view: {m: {"current": g(view, "cur", m), "model_a": g(view, "a", m), "change": g(view, "change", m)}
                            for m in METRICS} for view in ("static", "behavioral")},
        "notes": ["population is USU-wide (all campuses): an upper bound for Logan",
                  "behavioral view recalibrated to the leave benchmark; raw_no_recalibration column in totals.csv",
                  "housing and dining is a sensitivity over assumed on-campus shares, not in the headline"],
    }
    atomic_write_json(summary, out / "summary.json")
    print(json.dumps(summary["headline"], indent=1))
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
