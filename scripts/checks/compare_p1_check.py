"""P1 check: the separate-call P1 vs P1 asked inside the bill prompt (run 4 control, check f, h3) on the 60 holdout
profiles. Run from src with PYTHONPATH=. ; writes outputs/gpt4/hypothesis_checks/p1_check_comparison.csv."""
import json

import numpy as np
import pandas as pd
from scipy.stats import chi2_contingency

import prompt_builder as pb
from analysis_io import ledger_index, load_frame
from canonical_schema import ROOT, TRAITS, read_jsonl

H = ROOT / "outputs/gpt4/hypothesis_checks"
LED = ROOT / "data/holdout/scenario_ledgers.jsonl"
led = ledger_index((LED,))
recs = {}
for line in open(LED, encoding="utf-8"):
    r = json.loads(line)
    recs.setdefault(r["synthetic_id"], {})[r["simulation_config"]["policy_model"]] = r
MODELS = ["Current_Schedule", "Model_A_Per_Credit", "Model_B_Pooled_Plateau"]


def person(sid):
    r = recs[sid]["Current_Schedule"]
    return {"traits": r["latent_traits"], "load": r["academic_and_school_context"]["baseline_credits"],
            "bills": pb.p1_bills(r)}


P = {sid: person(sid) for sid in recs}


def cramers_v(a, b):
    t = pd.crosstab(a, b)
    if t.shape[0] < 2 or t.shape[1] < 2:
        return np.nan
    chi2 = chi2_contingency(t, correction=False)[0]
    return chi2 / (t.values.sum() * (min(t.shape) - 1))


def cheapest_share(sids, prefs):
    hit = n = 0
    for s, p in zip(sids, prefs):
        b = P[s]["bills"]
        lows = [m for m, v in b.items() if abs(v - min(b.values())) < 0.005]
        if len(lows) == 1:
            n += 1
            hit += p == lows[0]
    return round(hit / n, 2), n


def describe(name, sids, prefs, agree_label, agree):
    s = pd.Series(list(prefs), index=list(sids))
    dist = s.value_counts(normalize=True).reindex(MODELS).fillna(0).round(2)
    ch, n = cheapest_share(sids, prefs)
    tr = {t: round(np.sqrt(cramers_v(s.values, [P[x]["traits"][t] for x in s.index])), 2) for t in TRAITS}
    load = pd.Series([("15+" if P[x]["load"] >= 15 else "12-14" if P[x]["load"] >= 12 else "<12") for x in s.index], index=s.index)
    a_by_load = {k: round((s[load == k] == "Model_A_Per_Credit").mean(), 2) for k in ["<12", "12-14", "15+"] if (load == k).any()}
    return {"method": name, "n_answers": len(s),
            "share Current / A / B": " / ".join(f"{dist[m]:.2f}" for m in MODELS),
            agree_label: agree,
            "picks own cheapest rule (untied rows)": f"{ch} (n={n}; chance 0.33)",
            "Cramer's V with trait level": tr, "share preferring A by usual load": a_by_load}


rows = []
# in-context P1 (bill prompt), control run 4 and earlier check f; h3 (all bills shown)
F = {k: load_frame(H / k if k != "f" else ROOT / "outputs/gpt4/format_bakeoff/variants/f_q7_reworded", ledger=led)
     for k in ["r4_baseline", "f", "h3_p1_bills"]}
for k, d in F.items():
    cur = d[d.policy_model == "Current_Schedule"].set_index("synthetic_id").preferred_model
    a = d[d.policy_model == "Model_A_Per_Credit"].set_index("synthetic_id").preferred_model.reindex(cur.index)
    rows.append(describe({"r4_baseline": "in bill prompt (run 4 control)", "f": "in bill prompt (check f, earlier)",
                          "h3_p1_bills": "in bill prompt, all bills shown (h3)"}[k],
                         list(cur.index) + list(a.index), list(cur.values) + list(a.values),
                         "same answer, same person, other rule's prompt", round((cur == a).mean(), 2)))
r4 = F["r4_baseline"].set_index("scenario_id").preferred_model
f = F["f"].set_index("scenario_id").preferred_model.reindex(r4.index)
rows[0]["same answer, same prompt, rerun (r4 vs f)"] = round((r4 == f).mean(), 2)

# separate call
sep = pd.DataFrame(read_jsonl(H / "p1_separate/responses_raw.jsonl"))
w = sep.pivot(index="synthetic_id", columns="seed", values="preferred_model")
seeds = list(w.columns)
rows.append(describe("separate call (seeds " + ",".join(map(str, seeds)) + ")", list(sep.synthetic_id), list(sep.preferred_model),
                     "same answer, same person, other seed", round((w[seeds[0]] == w[seeds[1]]).mean(), 2)))
# separate vs in-context (same person): does the separate answer match either in-context answer?
cur = F["r4_baseline"][F["r4_baseline"].policy_model == "Current_Schedule"].set_index("synthetic_id").preferred_model
a = F["r4_baseline"][F["r4_baseline"].policy_model == "Model_A_Per_Credit"].set_index("synthetic_id").preferred_model
rows[-1]["matches in-bill-prompt answer: current-bill / Model-A-bill prompt"] = \
    f"{(w[seeds[0]] == cur.reindex(w.index)).mean():.2f} / {(w[seeds[0]] == a.reindex(w.index)).mean():.2f}"

out = pd.DataFrame(rows).set_index("method").T
pd.set_option("display.width", 250)
pd.set_option("display.max_colwidth", 80)
print(out.to_string())
out.to_csv(H / "p1_check_comparison.csv")
print("\nseparate-call reasons (seed", seeds[0], "), 8 examples:")
for _, x in sep[sep.seed == seeds[0]].head(8).iterrows():
    print(f"  {x.synthetic_id} {x.preferred_model:24s} {x.reasoning}")

# chance-corrected stability (Cohen's kappa), three-way and per-credit vs plateau
from sklearn.metrics import cohen_kappa_score as kappa


def stab(x, y):
    isA = lambda s: pd.Series(list(s)).eq("Model_A_Per_Credit")
    return (f"agree {np.mean(np.array(list(x)) == np.array(list(y))):.2f}, kappa {kappa(list(x), list(y)):.2f}; "
            f"per-credit vs plateau: agree {np.mean(isA(x).values == isA(y).values):.2f}, kappa {kappa(isA(x), isA(y)):.2f}")


main = {x["scenario_id"]: x["output"]["decision_block"]["preferred_model"] for x in read_jsonl(ROOT / "outputs/gpt4/responses_raw.jsonl")}
rep = {x["scenario_id"]: x["output"]["decision_block"]["preferred_model"] for x in read_jsonl(ROOT / "outputs/gpt4/replicates/responses_raw.jsonl")}
ks = [s for s in rep if s in main]
st = {
    "separate call, seed 42 vs 43 (n=60)": stab(w[seeds[0]], w[seeds[1]]),
    "in bill prompt, rerun of the same prompt (r4 vs f, n=120)": stab(r4, f),
    "in bill prompt, main vs seed-43 replicate (n=400, full run)": stab([main[s] for s in ks], [rep[s] for s in ks]),
    "in bill prompt, same person under the other rule (r4, n=60)": stab(cur.reindex(w.index), a.reindex(w.index)),
}
print("\nstability:")
for k_, v in st.items():
    print(f"  {k_}: {v}")
pd.Series(st).to_csv(H / "p1_check_stability.csv", header=["stability"])
