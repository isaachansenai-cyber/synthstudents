"""NPS-style net endorsement of the Current Schedule and the proposed rule, for each of the four full runs.

No run asked the standard Net Promoter question (0-10 likelihood to recommend). This script derives an NPS-*style*
score from the endorsement measure each run did collect, using one classification principle for every instrument:

  promoter  = a clear, stable endorsement of the rule
  passive   = a mild or unstable endorsement
  detractor = no endorsement (indifference or rejection)

  NPS_rule = 100 x (share of promoters - share of detractors), range -100 to +100.

Instruments and cut points (see docs/NPS_METHODOLOGY.md for the reasoning and the literature):

  fc_*      repeated forced choice between rules (P1). Each person answered k = 2 times (two policy arms, or two
            seeds). Promoter of rule R = chose R both times, passive = once, detractor = never.
  likert_*  5-point support or comparison item (survey pre-test). Proposal: promoter = 5, passive = 4,
            detractor = 1-3 (the top-box analogue of 9-10 / 7-8 / 0-6). Current rule (mirror reading of the same
            item, information only): promoter = 1, passive = 2, detractor = 3-5.

Headline instrument per run:
  Run 1  fc_bill     P1 in the decision prompt, both arms; Current / Model A / Model B offered, read as
                     per-credit (Model A) vs plateau (Current or Model B): the "harmonized" variant
  Run 2  fc_bill     same, schema 5.4 (neutral labels, Model B still offered), harmonized
  Run 3  fc_nobill   P1 asked in a separate call with no bill, seeds 42 and 43 (the repo's structure preference)
  Run 4  likert_q3   survey pre-test S_Q3, support for charging per credit from 12 to 18 credits

Sensitivity variants: a strict forced-choice rule (passive -> detractor), the three-option reading of Runs 1-2
(Model B choices count against both rules), a symmetric Likert rule (4-5 / 3 / 1-2), pooled demographic arms,
other pre-test items (S_Q2, S_Q1, S_Q13.2) and Run 3's bill-prompt P1. Uncertainty: person-level bootstrap,
stratified by college, 2,000 draws. Model noise: replicate seed 43 vs main seed 42 on the same people.

Writes outputs/nps/{nps_headline,nps_sensitivity,nps_subgroups,nps_noise,nps_cross_run,nps_person_level}.csv and
outputs/nps/nps_by_run.xlsx. Reads Run 1 from git history (commit 2ca9ec1) and Run 2 from the archive folder.
"""
from __future__ import annotations

import io
import json
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from scipy.stats import spearmanr

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
NPS_DIR = OUT / "nps"
RUN1_COMMIT = "2ca9ec1"
RUN2_DIR = OUT / "gpt4" / "archive" / "main_run_20261214_prefix"
B = 2000
SEED = 20261220
CUR, A, MB = "Current_Schedule", "Model_A_Per_Credit", "Model_B_Pooled_Plateau"
HEADLINE_ARM = "full_conditioned"
# CDS 2025-26 degree shares used to allocate Runs 2-4 (README); Run 1 (150 per college) is post-stratified to them.
CDS_SHARES = {"CAS": 432, "EEJ": 235, "HSB": 122, "ENGR": 94, "EXPL": 80, "QCANR": 37}
BANNER = ("SYNTHETIC DATA: NPS-style scores derived from model-generated answers by synthetic USU Logan undergraduates. "
          "No run asked the 0-10 recommend question; these are proxies of net endorsement, not real student NPS.")

RUN_LABEL = {
    "run1": "Run 1 (2026-12-06, schema 5.1)",
    "run2": "Run 2 (2026-12-14, schema 5.4)",
    "run3": "Run 3 (2026-12-15, schema 5.4)",
    "run4": "Run 4: survey pre-test (2026-12-19)",
}
INSTRUMENT_LABEL = {
    "fc_bill": "P1 forced choice in the decision prompt, both policy arms (k=2)",
    "fc_bill_harmonized": "P1 in the decision prompt, Model B counted with the Current plateau (per-credit vs plateau)",
    "fc_nobill": "P1 forced choice in a separate no-bill call, seeds 42 and 43 (k=2)",
    "likert_q3": "S_Q3 support for per-credit charging 12-18 credits (5-point)",
    "likert_q2": "S_Q2 support for averaging differential tuition (5-point)",
    "likert_q1": "S_Q1 support for averaging course fees (5-point)",
    "likert_q13_2": "S_Q13.2 proposal vs today: worse value (1) .. better value (5)",
}
HEADLINE = {"run1": "fc_bill", "run2": "fc_bill", "run3": "fc_nobill", "run4": "likert_q3"}
# Runs 1-2 offered a third option (Model B, pooled plateau). The headline reads them as per-credit vs plateau, with
# Model B counted with the Current plateau (its near-substitute); the three-option reading is a sensitivity row.
HEADLINE_VARIANT = {"run1": "harmonized", "run2": "harmonized", "run3": "main", "run4": "main"}


# ----------------------------------------------------------------------------------------------------------- loading
def _git_csv(path: str) -> pd.DataFrame:
    raw = subprocess.run(["git", "-C", str(ROOT), "show", f"{RUN1_COMMIT}:{path}"],
                         check=True, capture_output=True).stdout
    return pd.read_csv(io.BytesIO(raw))


def _profile_frame(p: pd.DataFrame) -> pd.DataFrame:
    p = p[p["sample_id"].str.startswith("sample1") & ~p["synthetic_id"].str.match(r"^A\d")]
    out = pd.DataFrame({
        "synthetic_id": p["synthetic_id"],
        "college": p["academic_and_school_context.primary_college"],
        "residency": p["financial_aid_and_billing.billed_residency"],
        "baseline_credits": p["academic_and_school_context.baseline_credits"].astype(int),
        "arm": p["conditioning_arm"],
    })
    out["load_band"] = pd.cut(out["baseline_credits"], [0, 11, 12, 14, 99],
                              labels=["9-11 (part-time)", "12", "13-14", "15+"]).astype(str)
    return out.reset_index(drop=True)


def _fc_from_decisions(dec: pd.DataFrame, prof: pd.DataFrame) -> pd.DataFrame:
    """One row per person: the P1 answer given in each policy arm."""
    dec = dec[dec["synthetic_id"].isin(prof["synthetic_id"])]
    wide = dec.pivot_table(index="synthetic_id", columns="policy_model", values="preferred_model", aggfunc="first")
    wide = wide.rename(columns={CUR: "j1", A: "j2"})[["j1", "j2"]].dropna().reset_index()
    return prof.merge(wide, on="synthetic_id", how="inner")


def load_run1() -> dict[str, pd.DataFrame]:
    prof = _profile_frame(_git_csv("data/profiles/profiles.csv"))
    return {"fc_bill": _fc_from_decisions(_git_csv("outputs/gpt4/decisions/gpt4_full_decisions.csv"), prof)}


def load_run2(prof: pd.DataFrame) -> dict[str, pd.DataFrame]:
    return {"fc_bill": _fc_from_decisions(pd.read_csv(RUN2_DIR / "decisions" / "gpt4_full_decisions.csv"), prof)}


def load_run3(prof: pd.DataFrame) -> dict[str, pd.DataFrame]:
    rows = [json.loads(line) for line in open(OUT / "gpt4" / "p1_separate" / "responses_raw.jsonl")]
    p1 = pd.DataFrame(rows).pivot_table(index="synthetic_id", columns="seed", values="preferred_model",
                                        aggfunc="first")
    p1 = p1.rename(columns={42: "j1", 43: "j2"})[["j1", "j2"]].dropna().reset_index()
    return {
        "fc_nobill": prof.merge(p1, on="synthetic_id", how="inner"),
        "fc_bill": _fc_from_decisions(pd.read_csv(OUT / "gpt4" / "decisions" / "gpt4_full_decisions.csv"), prof),
    }


def load_run4(prof: pd.DataFrame) -> dict[str, pd.DataFrame]:
    s = pd.read_csv(OUT / "survey" / "main" / "survey_responses.csv")
    base = prof.merge(s[["synthetic_id", "S_Q1", "S_Q2", "S_Q3", "S_Q13.2"]], on="synthetic_id", how="inner")
    out = {}
    for key, col in {"likert_q3": "S_Q3", "likert_q2": "S_Q2", "likert_q1": "S_Q1", "likert_q13_2": "S_Q13.2"}.items():
        d = base.drop(columns=[c for c in ["S_Q1", "S_Q2", "S_Q3", "S_Q13.2"] if c != col]).rename(columns={col: "v"})
        out[key] = d.dropna(subset=["v"]).assign(v=lambda x: x["v"].astype(int))
    return out


# -------------------------------------------------------------------------------------------------- classification
def classify_fc(d: pd.DataFrame, rule: str, strict: bool = False, harmonize: bool = False) -> np.ndarray:
    """+1 promoter, 0 passive, -1 detractor of `rule` from k=2 forced choices."""
    j1, j2 = d["j1"].copy(), d["j2"].copy()
    if harmonize:  # per-credit vs plateau: Model B (pooled plateau) joins the Current plateau
        j1, j2 = j1.replace(MB, CUR), j2.replace(MB, CUR)
    n = (j1 == rule).astype(int) + (j2 == rule).astype(int)
    cls = np.where(n == 2, 1, np.where(n == 0, -1, 0))
    if strict:
        cls = np.where(cls == 0, -1, cls)
    return cls


def classify_likert(v: pd.Series, rule: str, symmetric: bool = False) -> np.ndarray:
    """Proposal: 5 / 4 / 1-3 (top box). Current = mirror reading: 1 / 2 / 3-5. Symmetric: 4-5 / 3 / 1-2."""
    x = v.to_numpy() if rule == A else 6 - v.to_numpy()
    if symmetric:
        return np.where(x >= 4, 1, np.where(x == 3, 0, -1))
    return np.where(x == 5, 1, np.where(x == 4, 0, -1))


# ------------------------------------------------------------------------------------------------------ statistics
def weights(d: pd.DataFrame, poststratify: bool) -> np.ndarray:
    if not poststratify:
        return np.ones(len(d))
    tot = sum(CDS_SHARES.values())
    share = d["college"].map(lambda c: CDS_SHARES[c] / tot)
    samp = d["college"].map(d["college"].value_counts(normalize=True))
    return (share / samp).to_numpy()


def nps(cls: np.ndarray, w: np.ndarray) -> tuple[float, float, float, float]:
    ws = w.sum()
    p = w[cls == 1].sum() / ws
    q = w[cls == 0].sum() / ws
    dd = w[cls == -1].sum() / ws
    return 100 * (p - dd), 100 * p, 100 * q, 100 * dd


def _boot_index(strata: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    idx = []
    for s in np.unique(strata):
        pos = np.flatnonzero(strata == s)
        idx.append(rng.choice(pos, size=len(pos), replace=True))
    return np.concatenate(idx)


def score(d: pd.DataFrame, cls_cur: np.ndarray, cls_a: np.ndarray, poststratify: bool, seed: int = SEED) -> dict:
    """Point estimates, analytic SE, and a paired, college-stratified bootstrap for NPS_cur, NPS_A and their gap."""
    w = weights(d, poststratify)
    c, pc, qc, dc = nps(cls_cur, w)
    a, pa, qa, da = nps(cls_a, w)
    n = len(d)
    n_eff = w.sum() ** 2 / (w ** 2).sum()
    se = lambda P, D: 100 * np.sqrt(max(P / 100 + D / 100 - ((P - D) / 100) ** 2, 0) / n_eff)
    rng = np.random.default_rng(seed)
    strata = d["college"].to_numpy()
    bc, ba, bg = np.empty(B), np.empty(B), np.empty(B)
    for b in range(B):
        i = _boot_index(strata, rng)
        wi = weights(d.iloc[i], poststratify) if poststratify else w[i]
        bc[b] = nps(cls_cur[i], wi)[0]
        ba[b] = nps(cls_a[i], wi)[0]
        bg[b] = ba[b] - bc[b]
    ci = lambda x: (float(np.percentile(x, 2.5)), float(np.percentile(x, 97.5)))
    return {
        "n": n, "n_effective": round(n_eff, 1),
        "nps_current": c, "current_ci_lo": ci(bc)[0], "current_ci_hi": ci(bc)[1], "current_se_analytic": se(pc, dc),
        "current_promoter_pct": pc, "current_passive_pct": qc, "current_detractor_pct": dc,
        "nps_proposed": a, "proposed_ci_lo": ci(ba)[0], "proposed_ci_hi": ci(ba)[1],
        "proposed_se_analytic": se(pa, da),
        "proposed_promoter_pct": pa, "proposed_passive_pct": qa, "proposed_detractor_pct": da,
        "gap_proposed_minus_current": a - c, "gap_ci_lo": ci(bg)[0], "gap_ci_hi": ci(bg)[1],
    }


def classes(d: pd.DataFrame, instrument: str, variant: str = "main") -> tuple[np.ndarray, np.ndarray]:
    if instrument.startswith("fc"):
        kw = {"strict": variant.endswith("strict"), "harmonize": variant.startswith("harmonized")}
        return classify_fc(d, CUR, **kw), classify_fc(d, A, **kw)
    sym = variant == "symmetric"
    return classify_likert(d["v"], CUR, sym), classify_likert(d["v"], A, sym)


# ------------------------------------------------------------------------------------------------------------ main
def build() -> dict[str, pd.DataFrame]:
    prof3 = _profile_frame(pd.read_csv(ROOT / "data" / "profiles" / "profiles.csv"))
    data = {"run1": load_run1(), "run2": load_run2(prof3), "run3": load_run3(prof3), "run4": load_run4(prof3)}
    post = {"run1": True, "run2": False, "run3": False, "run4": False}

    def arm_filter(d: pd.DataFrame, arm: str) -> pd.DataFrame:
        return d if arm == "pooled" else d[d["arm"] == HEADLINE_ARM].reset_index(drop=True)

    # headline
    head_rows, sens_rows = [], []
    for run, inst in HEADLINE.items():
        d = arm_filter(data[run][inst], "headline")
        hv = HEADLINE_VARIANT[run]
        cc, ca = classes(d, inst, hv)
        head_rows.append({"run": RUN_LABEL[run],
                          "instrument": INSTRUMENT_LABEL["fc_bill_harmonized" if hv == "harmonized" else inst],
                          "arm": "headline (no demographics)" if run != "run1" else "all (Run 1 had no demographic arm)",
                          "weighting": "post-stratified to CDS college shares" if post[run] else "none (CDS-allocated)",
                          **score(d, cc, ca, post[run])})

    # sensitivity grid
    grid = []
    for run, insts in data.items():
        for inst in insts:
            variants = ["main", "strict"] + (["harmonized", "harmonized_strict"]
                                             if run in ("run1", "run2") and inst == "fc_bill" else [])
            if inst.startswith("likert"):
                variants = ["main", "symmetric"]
            for v in variants:
                for arm in ("headline", "pooled"):
                    if run == "run1" and arm == "pooled":
                        continue
                    grid.append((run, inst, v, arm))
    for run, inst, v, arm in grid:
        d = arm_filter(data[run][inst], arm)
        cc, ca = classes(d, inst, v)
        sens_rows.append({"run": RUN_LABEL[run], "instrument": INSTRUMENT_LABEL[inst], "rule_variant": v,
                          "arm": arm, "is_headline": inst == HEADLINE[run] and v == HEADLINE_VARIANT[run] and arm == "headline",
                          **score(d, cc, ca, post[run])})

    # subgroups (headline instrument, pooled arms so cells are large enough; bias audit flagged no arm effect)
    sub_rows = []
    for run, inst in HEADLINE.items():
        d_all = arm_filter(data[run][inst], "pooled")
        for dim in ("college", "residency", "load_band"):
            for g, d in d_all.groupby(dim):
                d = d.reset_index(drop=True)
                cc, ca = classes(d, inst, HEADLINE_VARIANT[run])
                r = score(d, cc, ca, poststratify=False)
                sub_rows.append({"run": RUN_LABEL[run], "dimension": dim, "group": g, "small_cell": len(d) < 30,
                                 **{k: r[k] for k in ("n", "nps_current", "current_ci_lo", "current_ci_hi",
                                                      "nps_proposed", "proposed_ci_lo", "proposed_ci_hi",
                                                      "gap_proposed_minus_current")}})

    noise = model_noise(prof3, data)
    cross = cross_run(data)
    person = person_level(data)
    return {"nps_headline": pd.DataFrame(head_rows), "nps_sensitivity": pd.DataFrame(sens_rows),
            "nps_subgroups": pd.DataFrame(sub_rows), "nps_noise": noise, "nps_cross_run": cross,
            "nps_person_level": person}


def model_noise(prof3: pd.DataFrame, data: dict) -> pd.DataFrame:
    """Same people, same instrument, replicate seed 43 vs main seed 42."""
    rows = []
    reps = {"run2": RUN2_DIR / "replicates" / "decisions" / "gpt4_replicates_decisions.csv",
            "run3": OUT / "gpt4" / "replicates" / "decisions" / "gpt4_replicates_decisions.csv"}
    for run, path in reps.items():
        rep = _fc_from_decisions(pd.read_csv(path), prof3)
        main = data[run]["fc_bill"]
        main = main[main["synthetic_id"].isin(rep["synthetic_id"])].reset_index(drop=True)
        rep = rep.set_index("synthetic_id").loc[main["synthetic_id"]].reset_index()
        for lab, d in (("main seed 42", main), ("replicate seed 43", rep)):
            cc, ca = classes(d, "fc_bill", HEADLINE_VARIANT[run])
            r = score(d, cc, ca, False)
            rows.append({"run": RUN_LABEL[run], "instrument": INSTRUMENT_LABEL["fc_bill_harmonized" if run == "run2" else "fc_bill"],
                         "draw": lab, "n": r["n"],
                         "nps_current": r["nps_current"], "nps_proposed": r["nps_proposed"]})
        agree = ((main["j1"] == rep["j1"]) & (main["j2"] == rep["j2"])).mean()
        rows.append({"run": RUN_LABEL[run], "instrument": INSTRUMENT_LABEL["fc_bill"], "draw": "both P1 answers identical",
                     "n": len(main), "share": round(100 * agree, 1)})
    d = data["run3"]["fc_nobill"]
    rows.append({"run": RUN_LABEL["run3"], "instrument": INSTRUMENT_LABEL["fc_nobill"],
                 "draw": "same answer at seeds 42 and 43", "n": len(d), "share": round(100 * (d["j1"] == d["j2"]).mean(), 1)})
    rep = pd.read_csv(OUT / "survey" / "replicates" / "survey_responses.csv")[["synthetic_id", "S_Q3"]]
    main = data["run4"]["likert_q3"]
    main = main[main["synthetic_id"].isin(rep["synthetic_id"])].reset_index(drop=True)
    rv = rep.set_index("synthetic_id").loc[main["synthetic_id"], "S_Q3"].astype(int).reset_index(drop=True)
    for lab, v in (("main seed 42", main["v"]), ("replicate seed 43", rv)):
        dd = main.assign(v=v.to_numpy())
        cc, ca = classes(dd, "likert_q3")
        r = score(dd, cc, ca, False)
        rows.append({"run": RUN_LABEL["run4"], "instrument": INSTRUMENT_LABEL["likert_q3"], "draw": lab, "n": r["n"],
                     "nps_current": r["nps_current"], "nps_proposed": r["nps_proposed"]})
    rows.append({"run": RUN_LABEL["run4"], "instrument": INSTRUMENT_LABEL["likert_q3"], "draw": "same S_Q3 answer",
                 "n": len(main), "share": round(100 * (main["v"].to_numpy() == rv.to_numpy()).mean(), 1)})
    return pd.DataFrame(rows)


def cross_run(data: dict) -> pd.DataFrame:
    """Record-level comparisons where people are identical (Runs 2, 3 and 4 share the 1,000 Run 3 profiles)."""
    rows = []
    # Run 2 vs Run 3, same instrument family (P1 in the decision prompt), harmonized per-credit vs plateau
    r2, r3 = data["run2"]["fc_bill"], data["run3"]["fc_bill"]
    m = r2.merge(r3[["synthetic_id", "j1", "j2"]], on="synthetic_id", suffixes=("_r2", "_r3"))
    m = m[m["arm"] == HEADLINE_ARM].reset_index(drop=True)
    d2 = m.rename(columns={"j1_r2": "j1", "j2_r2": "j2"})
    d3 = m.rename(columns={"j1_r3": "j1", "j2_r3": "j2"})
    rng = np.random.default_rng(SEED)
    for rule, name in ((CUR, "current"), (A, "proposed")):
        c2 = classify_fc(d2, rule, harmonize=True)
        c3 = classify_fc(d3, rule, harmonize=True)
        w = np.ones(len(m))
        diff = nps(c3, w)[0] - nps(c2, w)[0]
        strata = m["college"].to_numpy()
        bd = []
        for _ in range(B):
            i = _boot_index(strata, rng)
            bd.append(nps(c3[i], w[i])[0] - nps(c2[i], w[i])[0])
        rows.append({"comparison": f"Run 3 minus Run 2, NPS {name}, P1 in decision prompt (harmonized), same people",
                     "n": len(m), "estimate": diff, "ci_lo": np.percentile(bd, 2.5), "ci_hi": np.percentile(bd, 97.5)})
    # Run 3 bridge: the same people answered P1 with bills (comparable to Runs 1-2) and without (Run 3 headline)
    bill, nob = data["run3"]["fc_bill"], data["run3"]["fc_nobill"]
    m = bill.merge(nob[["synthetic_id", "j1", "j2"]], on="synthetic_id", suffixes=("_b", "_n"))
    m = m[m["arm"] == HEADLINE_ARM].reset_index(drop=True)
    cb = classify_fc(m.rename(columns={"j1_b": "j1", "j2_b": "j2"}), CUR)
    cn = classify_fc(m.rename(columns={"j1_n": "j1", "j2_n": "j2"}), CUR)
    w = np.ones(len(m))
    strata = m["college"].to_numpy()
    bd = []
    for _ in range(B):
        i = _boot_index(strata, rng)
        bd.append(nps(cn[i], w[i])[0] - nps(cb[i], w[i])[0])
    rows.append({"comparison": "Run 3 bridge: NPS current, no-bill P1 minus bill-prompt P1, same people",
                 "n": len(m), "estimate": nps(cn, w)[0] - nps(cb, w)[0],
                 "ci_lo": np.percentile(bd, 2.5), "ci_hi": np.percentile(bd, 97.5)})
    # Convergent validity: Run 3 no-bill structure preference vs Run 4 support items, same people
    nb = data["run3"]["fc_nobill"]
    nb = nb.assign(n_a=(nb["j1"] == A).astype(int) + (nb["j2"] == A).astype(int))[["synthetic_id", "n_a"]]
    for key, lab in (("likert_q3", "S_Q3"), ("likert_q2", "S_Q2"), ("likert_q13_2", "S_Q13.2")):
        j = nb.merge(data["run4"][key][["synthetic_id", "v"]], on="synthetic_id")
        rho, p = spearmanr(j["n_a"], j["v"])
        rows.append({"comparison": f"Spearman: Run 3 no-bill Model A choices (0-2) vs Run 4 {lab}, same people",
                     "n": len(j), "estimate": rho, "p_value": p})
    return pd.DataFrame(rows)


def person_level(data: dict) -> pd.DataFrame:
    out = []
    for run, inst in HEADLINE.items():
        d = data[run][inst]
        cc, ca = classes(d, inst, HEADLINE_VARIANT[run])
        lab = {1: "promoter", 0: "passive", -1: "detractor"}
        out.append(pd.DataFrame({"run": RUN_LABEL[run], "instrument": inst, "synthetic_id": d["synthetic_id"],
                                 "arm": d["arm"], "college": d["college"], "residency": d["residency"],
                                 "load_band": d["load_band"],
                                 "answer_1": d["j1"] if "j1" in d else d["v"],
                                 "answer_2": d["j2"] if "j2" in d else "",
                                 "current_class": [lab[x] for x in cc], "proposed_class": [lab[x] for x in ca]}))
    return pd.concat(out, ignore_index=True)


def write_workbook(tables: dict[str, pd.DataFrame], path: Path) -> None:
    wb = Workbook()
    wb.remove(wb.active)
    order = [("Headline", "nps_headline"), ("Sensitivity", "nps_sensitivity"), ("Subgroups", "nps_subgroups"),
             ("Model noise", "nps_noise"), ("Cross-run", "nps_cross_run"), ("Person level", "nps_person_level")]
    head_fill = PatternFill("solid", fgColor="DDE4EE")
    for title, key in order:
        df = tables[key].copy()
        ws = wb.create_sheet(title)
        ws.append([BANNER])
        ws["A1"].font = Font(bold=True, color="9C0006")
        ws.append([])
        ws.append(list(df.columns))
        for c in ws[3]:
            c.font = Font(bold=True)
            c.fill = head_fill
            c.alignment = Alignment(wrap_text=True, vertical="top")
        for row in df.itertuples(index=False):
            ws.append([round(x, 2) if isinstance(x, (float, np.floating)) else
                       (bool(x) if isinstance(x, np.bool_) else x) for x in row])
        for i, col in enumerate(df.columns, 1):
            width = min(60, max(10, len(str(col)) + 2, *(len(str(v)) + 2 for v in df[col].head(200))))
            ws.column_dimensions[get_column_letter(i)].width = width
        ws.freeze_panes = "A4"
    wb.save(path)


def main() -> None:
    NPS_DIR.mkdir(parents=True, exist_ok=True)
    tables = build()
    for name, df in tables.items():
        df.to_csv(NPS_DIR / f"{name}.csv", index=False)
    write_workbook(tables, NPS_DIR / "nps_by_run.xlsx")
    cols = ["run", "n", "nps_current", "current_ci_lo", "current_ci_hi", "nps_proposed", "proposed_ci_lo",
            "proposed_ci_hi", "gap_proposed_minus_current"]
    print(tables["nps_headline"][cols].round(1).to_string(index=False))


if __name__ == "__main__":
    main()
