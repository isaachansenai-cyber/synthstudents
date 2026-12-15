"""Fresh 60-profile test batch (2026-12-14, after the Model B removal and the P1 revisions): one report.

Profiles S1_<COL>_H101-H110 (data/holdout_b/, never used before), production prompt (Current vs Model A, P1 lists both
of the person's bills), plus the separate no-bill P1 call with seeds 42 and 43. Run from src with PYTHONPATH=. :

  ../venv/bin/python ../scripts/checks/test_batch_v55_report.py [run_dir ledger]   # default: the batch itself
  (side check with residency-priced transfers: outputs/gpt4/test_batch_v55_resfix data/holdout_b_resfix/scenario_ledgers.jsonl)

Writes outputs/gpt4/test_batch_v55/batch_report.json and batch_report_p1_by_group.csv.
"""
import json
import sys

import numpy as np
import pandas as pd

import fidelity_metrics as fm
from analysis_io import ledger_index, load_frame
from canonical_schema import ROOT, load_config, read_jsonl
from gates import positive_mean, reverse_polarity

C, A = "Current_Schedule", "Model_A_Per_Credit"
RUN = ROOT / (sys.argv[1] if len(sys.argv) > 1 else "outputs/gpt4/test_batch_v55")
LED = ROOT / (sys.argv[2] if len(sys.argv) > 2 else "data/holdout_b/scenario_ledgers.jsonl")
SEP = RUN / "p1_separate" if (RUN / "p1_separate").exists() else ROOT / "outputs/gpt4/test_batch_v55/p1_separate"
RB = load_config()["retention_benchmark"]


def wilson(k, n, z=1.96):
    p, d = k / n, 1 + z * z / n
    c, h = (p + z * z / (2 * n)) / d, z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return round(max(0.0, c - h), 3), round(min(1.0, c + h), 3)


def kappa(x, y):
    x, y = pd.Series(list(x)), pd.Series(list(y))
    po = float((x.values == y.values).mean())
    pe = sum(float((x == k).mean()) * float((y == k).mean()) for k in set(x) | set(y))
    return round((po - pe) / (1 - pe), 3) if pe < 1 else float("nan")


def band(c):
    return "<12" if c < 12 else ("12-14" if c <= 14 else "15+")


led = ledger_index((LED,))
prof = {}
for r in led.values():
    sid, pm = r["synthetic_id"], r["simulation_config"]["policy_model"]
    b = r["financial_aid_and_billing"]["billing_deterministic"]
    base = next(o for o in r["decision_options"] if o["option_id"] == "USU_BASELINE")
    p = prof.setdefault(sid, {"college": r["academic_and_school_context"]["primary_college"],
                              "residency": r["financial_aid_and_billing"]["billed_residency"],
                              "load": int(b["baseline_credits"])})
    p[f"net_{pm}"] = b["active_net_bill_baseline"]
    if pm == C:
        p["shortfall_now"] = base["shortfall_vs_family_plus_borrowing_sem_usd"]
prof = pd.DataFrame(prof).T
prof["delta_A"] = prof[f"net_{A}"].astype(float) - prof[f"net_{C}"].astype(float)
prof["cheaper"] = np.where(prof.delta_A < -0.005, A, np.where(prof.delta_A > 0.005, C, "tie"))
prof["load_band"] = prof.load.astype(int).map(band)

d = load_frame(RUN, ledger=led)
raw = read_jsonl(RUN / "responses_raw.jsonl")
man = json.load(open(RUN / "run_manifest.json"))
d["leave"] = ~d.returns_or_enrolls_usu_logan.astype(bool)
cur = d[d.policy_model == C].set_index("synthetic_id")
a = d[d.policy_model == A].set_index("synthetic_id").loc[cur.index]
pr = prof.loc[cur.index]
k, n = int(cur.leave.sum()), len(cur)
cr = pd.concat([cur[~cur.leave].planned_registered_credits, a[~a.leave].planned_registered_credits], axis=1, join="inner")
rel, rp = fm.reliability(d), reverse_polarity(d)

rep = {
    "calls": {"decision_valid": len(raw), "decision_first_try_share": round(np.mean([x["attempts"] == 1 for x in raw]), 3),
              "decision_cost_usd": man.get("est_cost_usd_this_session")},
    "retention_benchmark": {
        "statusquo_leave_rate": round(k / n, 3), "ci95": wilson(k, n),
        "target": RB["leave_target"], "band": [RB["leave_low"], RB["leave_high"]],
        "within_band": bool(RB["leave_low"] <= k / n <= RB["leave_high"]),
        "by_residency": {g: f"{cur.leave[pr.residency == g].mean():.2f} (n={int((pr.residency == g).sum())})" for g in sorted(pr.residency.unique())},
        "leave_if_current_bill_uncovered": f"{cur.leave[pr.shortfall_now > 0].mean():.2f} (n={int((pr.shortfall_now > 0).sum())})",
        "leave_if_current_bill_covered": f"{cur.leave[pr.shortfall_now <= 0].mean():.2f} (n={int((pr.shortfall_now <= 0).sum())})",
        "leaver_reasons_current": cur[cur.leave].binding_constraint.value_counts().to_dict(),
    },
    "policy_effects": {
        "return_rate_current": round(1 - cur.leave.mean(), 3), "return_rate_model_a": round(1 - a.leave.mean(), 3),
        "return_delta_A_minus_current": round(cur.leave.mean() - a.leave.mean(), 3),
        "credits_delta_among_returners_both": round(float((cr.iloc[:, 1] - cr.iloc[:, 0]).mean()), 2) if len(cr) else None,
        "n_returners_both": len(cr),
        "same_decision_both_arms": round(float((cur.chosen_option_id == a.chosen_option_id).mean()), 3),
    },
    "attitudes": {**{f"alpha_{c}": v for c, v in rel.items()}, "positive_item_mean": round(positive_mean(d), 2),
                  "reverse_polarity": {q: round(v, 2) for q, v in sorted(rp.items())}},
}

# P1 given bills (in the bill prompt; both bills listed, identical in both arms)
pa_cur, pa_a = (cur.preferred_model == A), (a.preferred_model == A)
nt = pr.cheaper != "tie"
cheap_pick = pd.concat([cur.preferred_model[nt] == pr.cheaper[nt], a.preferred_model[nt] == pr.cheaper[nt]])
rep["P1_given_bills"] = {
    "share_A_current_arm": round(pa_cur.mean(), 3), "share_A_modelA_arm": round(pa_a.mean(), 3),
    "arm_gap_A": round(pa_cur.mean() - pa_a.mean(), 3),
    "same_answer_both_arms": round(float((cur.preferred_model == a.preferred_model).mean()), 3),
    "kappa_across_arms": kappa(cur.preferred_model, a.preferred_model),
    "picks_cheaper_plan_when_bills_differ": f"{cheap_pick.mean():.2f} (n={int(nt.sum())} people x 2 arms; chance 0.50)",
    "share_A_when_A_cheaper": round(float(pd.concat([pa_cur, pa_a])[pd.concat([pr.cheaper, pr.cheaper]) == A].mean()), 3),
    "share_A_when_A_dearer": round(float(pd.concat([pa_cur, pa_a])[pd.concat([pr.cheaper, pr.cheaper]) == C].mean()), 3),
    "share_A_when_same_bill": round(float(pd.concat([pa_cur, pa_a])[pd.concat([pr.cheaper, pr.cheaper]) == "tie"].mean()), 3),
    "n_A_cheaper_tie_dearer": [int((pr.cheaper == A).sum()), int((pr.cheaper == "tie").sum()), int((pr.cheaper == C).sum())],
    "same_bill_only__share_A_current_arm": round(float(pa_cur[pr.cheaper == "tie"].mean()), 3),
    "same_bill_only__share_A_modelA_arm": round(float(pa_a[pr.cheaper == "tie"].mean()), 3),
    "same_bill_only__same_answer_both_arms": round(float((cur.preferred_model == a.preferred_model)[pr.cheaper == "tie"].mean()), 3),
}

# P1 with no bill (separate call, two seeds)
sep = pd.DataFrame(read_jsonl(SEP / "responses_raw.jsonl"))
w = sep.pivot_table(index="synthetic_id", columns="seed", values="preferred_model", aggfunc="first").reindex(cur.index)
s42, s43 = w[42], w[43]
nb_share = sep.assign(x=(sep.preferred_model == A).astype(float)).groupby("synthetic_id").x.mean().reindex(cur.index)
smf = json.load(open(SEP / "run_manifest.json"))
rep["P1_no_bill"] = {
    "calls_valid": len(sep), "cost_usd": smf.get("est_cost_usd_this_session", smf.get("est_cost_usd")),
    "share_A": round(float(nb_share.mean()), 3),
    "same_answer_across_seeds": round(float((s42 == s43).mean()), 3), "kappa_across_seeds": kappa(s42, s43),
    "picks_cheaper_plan_when_bills_differ": f"{float(pd.concat([s42[nt] == pr.cheaper[nt], s43[nt] == pr.cheaper[nt]]).mean()):.2f} (bills never shown; chance 0.50)",
    "agreement_with_given_bills_P1_seed42_vs_current_arm": round(float((s42 == cur.preferred_model).mean()), 3),
    "agreement_with_given_bills_P1_seed42_vs_modelA_arm": round(float((s42 == a.preferred_model).mean()), 3),
}

# by group: both measures
g = pr[["college", "residency", "load_band", "cheaper"]].copy()
g["A_given_bills"] = (pa_cur.astype(float) + pa_a.astype(float)) / 2
g["A_no_bill"] = nb_share
rows = []
for dim in ("load_band", "residency", "cheaper", "college"):
    for lev, gg in g.groupby(dim):
        rows.append({"dim": dim, "level": lev, "n": len(gg), "share_A_given_bills": round(gg.A_given_bills.mean(), 3),
                     "share_A_no_bill": round(gg.A_no_bill.mean(), 3)})
byg = pd.DataFrame(rows)
rep["P1_by_load_band"] = byg[byg.dim == "load_band"].set_index("level")[["n", "share_A_given_bills", "share_A_no_bill"]].to_dict("index")

json.dump(rep, open(RUN / "batch_report.json", "w"), indent=1, default=str)
byg.to_csv(RUN / "batch_report_p1_by_group.csv", index=False)
print(json.dumps(rep, indent=1, default=str))
print(byg.to_string(index=False))
