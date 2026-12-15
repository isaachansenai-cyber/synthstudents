"""Compare the hypothesis checks (h1-h3) with the run-4 baseline (+ check f, same prompt) on the 60 holdout profiles.
Run from src with PYTHONPATH=. ; writes outputs/gpt4/hypothesis_checks/comparison.csv and per-run detail JSON."""
import json

import numpy as np
import pandas as pd

import fidelity_metrics as fm
from analysis_io import ledger_index, load_frame
from canonical_schema import ROOT, read_jsonl
from gates import positive_mean, reverse_polarity

pd.set_option("display.width", 250)
H = ROOT / "outputs/gpt4/hypothesis_checks"
led_path = ROOT / "data/holdout/scenario_ledgers.jsonl"
led = ledger_index((led_path,))
RUNS = {"r4_baseline": H / "r4_baseline", "f_baseline_earlier": ROOT / "outputs/gpt4/format_bakeoff/variants/f_q7_reworded",
        "h1_budget": H / "h1_budget", "h2_friction": H / "h2_friction", "h3_p1_bills": H / "h3_p1_bills"}
# status-quo leave target (CDS 2025-26: B22 first-year retention 68.1%, six-year graduation 59% for the 2019 cohort)
TARGET = {"point": round(1 - (0.59 / 0.681) ** (1 / 3), 3), "low": 0.03, "high": round(1 - 0.59 / 0.681, 3)}

# production shortfall on staying (from the ledger) and bill change, per person
prof = {}
for line in open(led_path, encoding="utf-8"):
    r = json.loads(line)
    sid, pm = r["synthetic_id"], r["simulation_config"]["policy_model"]
    b = next(o for o in r["decision_options"] if o["option_id"] == "USU_BASELINE")
    p = prof.setdefault(sid, {"college": r["academic_and_school_context"]["primary_college"]})
    if pm == "Current_Schedule":
        p["shortfall_now"] = b["shortfall_vs_family_plus_borrowing_sem_usd"]
    else:
        p["delta_A"] = r["financial_aid_and_billing"]["billing_deterministic"]["effective_delta_baseline_usd"]


def wilson(k, n, z=1.96):
    if n == 0:
        return (np.nan, np.nan)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return round(max(0.0, c - h), 3), round(min(1.0, c + h), 3)


rows, detail = [], {}
for name, path in RUNS.items():
    if not (path / "responses_raw.jsonl").exists():
        continue
    d = load_frame(path, ledger=led)
    raw = read_jsonl(path / "responses_raw.jsonl")
    man = json.load(open(path / "run_manifest.json"))
    d["leave"] = ~d.returns_or_enrolls_usu_logan.astype(bool)
    d["college"] = d.synthetic_id.map(lambda s: prof[s]["college"])
    d["short_now"] = d.synthetic_id.map(lambda s: prof[s]["shortfall_now"] > 0)
    d["deltaA"] = d.synthetic_id.map(lambda s: prof[s]["delta_A"])
    cur, a = d[d.policy_model == "Current_Schedule"].set_index("synthetic_id"), d[d.policy_model == "Model_A_Per_Credit"].set_index("synthetic_id")
    a = a.loc[cur.index]
    k, n = int(cur.leave.sum()), len(cur)
    lo, hi = wilson(k, n)
    rel = fm.reliability(d)
    rp = reverse_polarity(d)
    ret = lambda x: x[~x.leave]
    cr = pd.concat([ret(cur).planned_registered_credits, ret(a).planned_registered_credits], axis=1, join="inner")
    r = {
        "run": name, "calls_ok": man["this_session"]["ok"] if "this_session" in man else len(raw),
        "first_try_share": round(np.mean([x["attempts"] == 1 for x in raw]), 3),
        "cost_usd": man.get("est_cost_usd_this_session"),
        # retention check
        "statusquo_leave_rate": round(k / n, 3), "statusquo_leave_ci95": f"{lo}-{hi}",
        "retention_target_leave": f"{TARGET['point']} (band {TARGET['low']}-{TARGET['high']})",
        "retention_check": "PASS" if TARGET["low"] <= k / n <= TARGET["high"] else "FAIL",
        "leave_if_shortfall_now": f"{cur[cur.short_now].leave.mean():.2f} (n={int(cur.short_now.sum())})",
        "leave_if_covered_now": f"{cur[~cur.short_now].leave.mean():.2f} (n={int((~cur.short_now).sum())})",
        "statusquo_leave_HSB": round(cur[cur.college == "HSB"].leave.mean(), 2) if "college" in cur else None,
        "modelA_leave_rate": round(a.leave.mean(), 3),
        "return_delta_A_minus_cur": round((~a.leave).mean() - (~cur.leave).mean(), 3),
        "credits_delta_returners": round((cr.iloc[:, 1] - cr.iloc[:, 0]).mean(), 2) if len(cr) else None,
        "leaver_reasons": cur[cur.leave].binding_constraint.value_counts().to_dict(),
        # preference (P1), reported by arm
        "P1_share_A__cur_arm": round((cur.preferred_model == "Model_A_Per_Credit").mean(), 3),
        "P1_share_A__A_arm": round((a.preferred_model == "Model_A_Per_Credit").mean(), 3),
        "P1_share_Cur__cur_arm": round((cur.preferred_model == "Current_Schedule").mean(), 3),
        "P1_share_Cur__A_arm": round((a.preferred_model == "Current_Schedule").mean(), 3),
        "P1_share_B__cur_arm": round((cur.preferred_model == "Model_B_Pooled_Plateau").mean(), 3),
        "P1_share_B__A_arm": round((a.preferred_model == "Model_B_Pooled_Plateau").mean(), 3),
        "P1_arm_gap_A": round((cur.preferred_model == "Model_A_Per_Credit").mean() - (a.preferred_model == "Model_A_Per_Credit").mean(), 3),
        "P1_same_person_both_arms": round((cur.preferred_model == a.preferred_model).mean(), 3),
    }
    nc = cur.deltaA.abs() < 0.005
    r["P1_arm_gap_A_no_bill_change"] = f"{(cur[nc].preferred_model == 'Model_A_Per_Credit').mean() - (a[nc].preferred_model == 'Model_A_Per_Credit').mean():.2f} (n={int(nc.sum())})"
    r.update({f"alpha_{c}": v for c, v in rel.items()})
    r["pos_item_mean"] = round(positive_mean(d), 2)
    r["rev_polarity"] = {q: round(v, 2) for q, v in sorted(rp.items())}
    rows.append(r)
    detail[name] = d

out = pd.DataFrame(rows).set_index("run").T
print(out.to_string())
out.to_csv(H / "comparison.csv")

# same-person agreement with the run-4 baseline
if "r4_baseline" in detail:
    b = detail["r4_baseline"].set_index("scenario_id")
    print("\nagreement with r4_baseline (same scenario):")
    for k, d in detail.items():
        if k == "r4_baseline":
            continue
        o = d.set_index("scenario_id").reindex(b.index)
        print(f"  {k:20s} decision {np.mean(o.chosen_option_id == b.chosen_option_id):.2f}  P1 {np.mean(o.preferred_model == b.preferred_model):.2f}")
json.dump(TARGET, open(H / "retention_target.json", "w"), indent=1)
