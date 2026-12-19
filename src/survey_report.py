"""Survey pre-test report: one minimalist workbook, three tabs.

  Results          every survey item: counts and % per response (base = respondents the item applies to), mean and
                   95% CI for rating rows, theme counts with one example quote for open text, and the answer's
                   source (profile = pre-filled from the synthetic profile, model = answered by the model)
  Breakdowns       key items by college, residency and usual credit load
  Run quality      validity and cost per stage, replicate and drift agreement, consistency checks, the conditioning-arm
                   comparison, and the survey wording issues found while fielding it

Reads outputs/survey/<stage>/ (responses_raw.jsonl, survey_responses.csv, run_manifest.json, coding/text_codes.csv).
Stages that have not run yet are reported as "not run". --primary drift_start builds a test report from the
12 drift-check answers.
"""
from __future__ import annotations

import argparse
import json
import math
import re
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from canonical_schema import OUT, read_jsonl
import survey
import survey_code_text as stc

SDIR = OUT / "survey"
BANNER = ("SYNTHETIC PRE-TEST: model-generated answers from synthetic USU Logan undergraduates (gpt-6-luna personas). "
          "Not real student data; use it to test the instrument, not to estimate student opinion.")
COLLEGES = ["CAS", "QCANR", "HSB", "ENGR", "EEJ", "EXPL"]
S_Q5_ORD = {8: 11, 1: 12, 2: 13, 3: 14, 4: 15, 5: 16, 6: 17, 7: 18}      # column code -> credits (<12 shown as 11)
LIKELY = (4, 5)

ISSUES = [
    ("Title / intro", "Title 'Increased Tuition Rates' and the intro frame the proposal as an increase before any question.",
     "Leading framing; may push support items toward oppose."),
    ("Intro, S_Q2", "The business school's opposition is noted twice (intro and Q2).",
     "Cue that an authority opposes the policy; leading."),
    ("Intro vs S_Q2", "Intro says '9 business school majors'; Q2 says '8 different business majors'.", "Inconsistent fact."),
    ("Intro", "'the business school administration is opposed this proposal' (missing 'to').", "Typo."),
    ("Intro, S_Q1", "The course-fee examples ($120 ceramics, $250 JCOM newscast, ...) are shown before P_Q10b.",
     "Primes the fee-avoidance answer: most synthetic P_Q10b answers named a ceramics or studio fee near $120."),
    ("Intro, S_Q3", "Only resident prices are quoted; nonresident and WUE students see prices that are not theirs.",
     "Nonresidents cannot judge their own change."),
    ("S_Q3, S_Q4a, S_Q5", "Q3 says 'every credit hour beyond 12', but the 12-credit price also rises ($4,532 to $4,645).",
     "Understates the change for 12-credit students."),
    ("S_Q4a", "'take less classes' (fewer).", "Grammar."),
    ("S_Q4b", "'If you marked yes' does not say which yes (less or more).", "Minor; both yes options apply."),
    ("S_Q9", "Asks 'to what extent do you support' but offers only yes/no.", "Stem and scale disagree."),
    ("S_Q13 row 3", "'less stressful' to 'more stressful' runs opposite to the other rows (1 = bad elsewhere, 1 = good here).",
     "Reverse-keyed row; respondents may answer it in the wrong direction. Reverse it before indexing."),
    ("S_Q12", "Stem asks which areas are 'most' affected, but each row is rated separately.", "Stem and format disagree."),
    ("P_Q9c", "'signed up to take during Spring 2026' (likely Spring 2027).", "Wrong term."),
    ("P_Q11", "Spring 2028 and Fall 2028 appear twice (codes 3/4 and 5/6).", "Duplicate options split the answers."),
    ("P_Q5 / P_Q6", "Option text 'Mechanical Engineering (B' is truncated in the export.", "Cosmetic."),
    ("Intro", "Policy is dated Fall 2028.", "The pipeline's prices are 2026-27 with the change at fall 2027; no effect "
                                           "on the answers, which use the survey's own numbers."),
]
METHOD = [
    "Survey text fielded verbatim (Qualtrics Word export); the Word export's flattened intro bullets were restored.",
    "Block 1 facts the profile already holds were pre-filled, not asked: P_Q1, P_Q2, P_Q4, P_Q5 (college and major), "
    "P_Q9b, P_Q9c, P_Q11. The model answered the rest, including home state, second major, minor, funding mix, "
    "credits earned and fee avoidance (source = model).",
    "Each persona was told what the student pays now (2026-27 net bill at their usual load). Course-fee averaging is "
    "not in that bill.",
    "Respondents: the 1,000 Sample 1 synthetic profiles of Run 3; 500 see their demographics (test arm), 500 do not. "
    "Results pool both arms, as in Run 3 (the arm comparison is in this tab).",
    "Answering styles (Run 3 G24) applied to the 22 rating rows: 55% none, 15% each acquiescent, extreme, midpoint.",
    "Open text coded in a separate blind pass (question and answer only, fixed codebook, 1-3 codes each).",
]

BOLD, TITLE, GREY = Font(bold=True), Font(bold=True, size=12), Font(color="808080", italic=True)
HEAD = PatternFill("solid", fgColor="E7E6E6")


# ------------------------------------------------------------------------------ data
def load(stage: str) -> dict | None:
    d = SDIR / stage
    if not (d / "responses_raw.jsonl").exists():
        return None
    raw = read_jsonl(d / "responses_raw.jsonl")
    df = pd.read_csv(d / "survey_responses.csv", keep_default_na=False, na_values=[""])
    codes = d / "coding" / "text_codes.csv"
    man = json.loads((d / "run_manifest.json").read_text()) if (d / "run_manifest.json").exists() else {}
    cman = d / "coding" / "run_manifest.json"
    return {"raw": raw, "df": df, "codes": pd.read_csv(codes) if codes.exists() else None, "manifest": man,
            "coding_manifest": json.loads(cman.read_text()) if cman.exists() else {}}


def mean_ci(s: pd.Series):
    s = pd.to_numeric(s, errors="coerce").dropna()
    if len(s) < 2:
        return (float(s.mean()) if len(s) else None), None
    h = 1.96 * s.std(ddof=1) / math.sqrt(len(s))
    return float(s.mean()), (float(s.mean() - h), float(s.mean() + h))


def ci_text(ci):
    return f"{ci[0]:.2f} to {ci[1]:.2f}" if ci else ""


def label(i: str, code, where="options") -> str:
    try:
        return survey.label_of(i, int(code), where)
    except Exception:
        return str(code)


def short(stem: str, n: int = 140) -> str:
    s = " ".join(stem.split())
    m = re.search(r"\bQ\d+[ab]?\. ", s)          # start at the question, after any preamble
    s = s[m.start():] if m and m.start() > 0 else s
    return s if len(s) <= n else s[: n - 1] + "…"


def rating_scale(i: str) -> bool:
    it = survey.item(i)
    return it["type"] in ("likert", "matrix")


# ------------------------------------------------------------------------------ tab 1
def results_rows(P: dict) -> list[list]:
    df, codes = P["df"], P["codes"]
    rows = []

    def dist(key, i, where, base, src, qtext, rlabel="", mean=False, long=False):
        s = pd.to_numeric(df.loc[base, key], errors="coerce").dropna().astype(int)
        n = len(s)
        opts = survey.item(i)[where] if where else []
        vc = s.value_counts()
        m, ci = mean_ci(s) if mean else (None, None)
        seq = ([o["code"] for o in opts if vc.get(o["code"], 0) > 0] if long else [o["code"] for o in opts]) or list(vc.index)
        if long:
            seq = sorted(seq, key=lambda c: -vc.get(c, 0))
        first = True
        for c in seq:
            k = int(vc.get(c, 0))
            lab = label(i, c, where) if where else str(c)
            rows.append([key, qtext if first else "", rlabel if first else "", c, lab, k, k / n if n else None,
                         m if first else None, ci_text(ci) if first else "", n if first else None, src if first else "", ""])
            first = False

    for it in (survey.item(k) for k in survey.bank()["order"]):
        i, t, src = it["id"], it["type"], it["source"]
        if src in ("shown", "skipped"):
            continue
        q = short(it["stem"])
        allr = df.index == df.index
        if i == "P_Q5":
            col = df["P_Q5_college"]
            dist("P_Q5_college", "P_Q5", "options", col.notna(), "profile (EXPL: model)", q, "college", long=True)
            continue
        if i == "P_Q6":
            base = df["P_Q6_has_double_major"].astype(str) == "True"
            dist("P_Q6", "P_Q6", "options", base, src, q, long=True)
            continue
        if t in ("single", "likert"):
            dist(i, i, "options", allr, src, q, mean=t == "likert", long=len(it["options"]) > 12)
        elif t == "constant_sum":
            first = True
            for r in it["rows"]:
                s = pd.to_numeric(df[f"{i}.{r['code']}"], errors="coerce")
                m, ci = mean_ci(s)
                rows.append([i, q if first else "", r["label"], r["code"], "mean % of tuition and fees (n, % = any share > 0)",
                             int((s > 0).sum()), float((s > 0).mean()), m, ci_text(ci), int(s.notna().sum()), src if first else "", ""])
                first = False
        elif t in ("matrix", "grid"):
            first = True
            for r in it["rows"]:
                rl = r.get("label") or f"{r['label_low']}  (1) ... (5)  {r['label_high']}"
                key = f"{i}.{r['code']}"
                if t == "grid":
                    s = df[key].map(S_Q5_ORD)
                    m, ci = mean_ci(s.where(s > 11))
                    vc = df[key].value_counts()
                    for j, c in enumerate([c["code"] for c in it["columns"]]):
                        k = int(vc.get(c, 0))
                        rows.append([key, q if first and j == 0 else "", rl if j == 0 else "", c, label(i, c, "columns"), k, k / len(df),
                                     m if j == 0 else None, f"{ci_text(ci)} (12+ cr only)" if j == 0 and ci else "",
                                     len(df) if j == 0 else None, src if first and j == 0 else "", ""])
                    first = False
                    continue
                dist(key, i, "columns", allr, src if first else "", q if first else "", rl, mean=True)
                first = False
        elif t == "text":
            base = {"P_Q7": df["P_Q7_has_minor"].astype(str) == "True",
                    "P_Q10b": pd.to_numeric(df["P_Q10a"]) != 12,         # skip: avoided a course at least once
                    "S_Q4b": pd.to_numeric(df["S_Q4a"]) != 2}.get(i, allr)  # skip: Q4a yes (fewer or more)
            txt = df.loc[base, i].fillna("").astype(str).str.strip()
            answered = int((txt != "").sum())
            book = stc.CODEBOOK[i]
            rows.append([i, q, f"themes ({book[0]}; multi-code, % of {answered} answering)", "", "(no answer)",
                         int((txt == "").sum()), (txt == "").mean() if len(txt) else None, None, "", int(base.sum()), src, ""])
            if codes is not None:
                c = codes[codes.field == i].copy()
                c["first"] = c.codes.str.split("|").str[0]
                ex = c.assign(code=c.codes.str.split("|")).explode("code")
                vc = ex.code.value_counts()
                used = set()
                for code in sorted(book[1], key=lambda k: -vc.get(k, 0)):
                    k = int(vc.get(code, 0))
                    if not k:
                        continue
                    pool = pd.concat([c[c["first"] == code], ex[ex.code == code]]).sort_values("synthetic_id").text
                    quote = [t for t in pool if t not in used][:1] or pool.head(1).tolist()
                    used.update(quote)
                    rows.append([i, "", "", "", code, k, k / answered if answered else None, None, "", None, "",
                                 short(quote[0], 220) if quote else ""])
        else:
            dist(i, i, "options", allr, src, q)
    return rows


# ------------------------------------------------------------------------------ tab 2
def groups(df: pd.DataFrame) -> list[tuple[str, str, pd.Series]]:
    out = [("All", "all respondents", df.index == df.index)]
    out += [("College", c, df.college == c) for c in COLLEGES]
    out += [("Residency", r, df.residency == r) for r in ("Resident", "Nonresident", "WUE")]
    b = df.baseline_credits.astype(int)
    out += [("Usual load", "under 12 cr", b < 12), ("Usual load", "12 cr", b == 12), ("Usual load", "13-14 cr", b.between(13, 14)),
            ("Usual load", "15 cr", b == 15), ("Usual load", "16-18 cr", b >= 16)]
    return out


def metrics(df: pd.DataFrame) -> list[tuple[str, callable]]:
    num = lambda k: pd.to_numeric(df[k], errors="coerce")
    cur, prop = df["S_Q5.1"].map(S_Q5_ORD), df["S_Q5.2"].map(S_Q5_ORD)
    return [
        ("Q1 fee averaging (mean 1-5)", lambda m: num("S_Q1")[m].mean()),
        ("Q2 differential averaging (mean 1-5)", lambda m: num("S_Q2")[m].mean()),
        ("Q3 per-credit pricing (mean 1-5)", lambda m: num("S_Q3")[m].mean()),
        ("Q4a would take fewer classes (%)", lambda m: (num("S_Q4a")[m] == 1).mean()),
        ("Q5 fewer credits under proposal (%)", lambda m: (prop[m] < cur[m]).mean()),
        ("Q5 mean credit change", lambda m: (prop[m] - cur[m]).mean()),
        ("Q6 show course fees (mean 1-5)", lambda m: num("S_Q6")[m].mean()),
        ("Q8 4-year increase cap (mean 1-5)", lambda m: num("S_Q8")[m].mean()),
        ("Q9 average online fee (% yes)", lambda m: (num("S_Q9")[m] == 2).mean()),
        ("Q10 value index (mean of 4 rows, 1-5)", lambda m: df.loc[m, [f"S_Q10.{k}" for k in range(1, 5)]].apply(pd.to_numeric).mean(axis=1).mean()),
        ("Q11 likely to reduce credits (% 4-5)", lambda m: num("S_Q11.1")[m].isin(LIKELY).mean()),
        ("Q11 likely to transfer (% 4-5)", lambda m: num("S_Q11.4")[m].isin(LIKELY).mean()),
        ("Q11 likely to drop out (% 4-5)", lambda m: num("S_Q11.5")[m].isin(LIKELY).mean()),
        ("Q11 likely to work more (% 4-5)", lambda m: num("S_Q11.7")[m].isin(LIKELY).mean()),
        ("Q13 affordability (mean 1-5; 1 = less)", lambda m: num("S_Q13.1")[m].mean()),
    ]


# ------------------------------------------------------------------------------ tab 3
def rating_matrix(raw: list[dict]) -> pd.DataFrame:
    return pd.DataFrame({x["synthetic_id"]: {k: survey.answer_rows(x["answer"])[k] for k in survey.RATING_KEYS} for x in raw}).T


def agreement(a: list[dict], b: list[dict]) -> dict | None:
    A, B = rating_matrix(a), rating_matrix(b)
    ids = A.index.intersection(B.index)
    if not len(ids):
        return None
    d = (A.loc[ids].astype(int) - B.loc[ids].astype(int)).abs()
    q14 = {x["synthetic_id"]: x["answer"]["S_Q4a"] for x in a}
    q14b = {x["synthetic_id"]: x["answer"]["S_Q4a"] for x in b}
    return {"pairs": len(ids), "exact": float((d == 0).values.mean()), "within_1": float((d <= 1).values.mean()),
            "mean_abs_diff": float(d.values.mean()), "S_Q4a_same": sum(q14[i] == q14b[i] for i in ids) / len(ids)}


def stage_rows(stages: dict) -> list[list]:
    out = [["Stage", "Respondents", "Valid", "First-try valid", "Calls", "Est. cost (USD)", "Seed", "Status"]]
    for s, P in stages.items():
        if P is None:
            out.append([s, "", "", "", "", "", "", "not run"])
            continue
        m, raw = P["manifest"], P["raw"]
        u = m.get("this_session", {})
        out.append([s, m.get("respondents_selected", len(raw)), len(raw),
                    sum(x["attempts"] == 1 for x in raw) / len(raw) if raw else None, u.get("calls"),
                    m.get("est_cost_usd_this_session"), m.get("llm_seed"), m.get("status")])
        cm = P.get("coding_manifest") or {}
        if cm:
            cu = cm.get("this_session", {})
            out.append([f"{s} (theme coding)", cm.get("respondents_to_code"), cm.get("respondents_coded"),
                        cu.get("first_try_ok", 0) / max(cu.get("ok", 0), 1) if cu.get("ok") else None, cu.get("calls"),
                        cm.get("est_cost_usd_this_session"), "", cm.get("status")])
    return out


def checks(P: dict, stages: dict) -> list[list]:
    df, raw = P["df"], P["raw"]
    n = len(df)
    out = [["Check", "Result", "Note"]]
    out.append(["Straight-lining (all 22 rating rows identical)", f"{sum(survey.straightlined(x['answer']) for x in raw)} of {n}", ""])
    rm = rating_matrix(raw)
    out.append(["Rating rows using more than one value", f"{sum(rm[k].nunique() > 1 for k in rm)} of {len(rm.columns)}", ""])
    rep = stages.get("replicates")
    ag = agreement(raw, rep["raw"]) if rep else None
    out.append(["Replicate agreement (seed 42 vs 43, 22 rating rows)",
                f"exact {ag['exact']:.0%}, within 1 point {ag['within_1']:.0%}, mean |diff| {ag['mean_abs_diff']:.2f}; "
                f"Q4a same {ag['S_Q4a_same']:.0%} ({ag['pairs']} respondents)" if ag else "not run", "same person, same prompt, new seed"])
    ds, de = stages.get("drift_start"), stages.get("drift_end")
    ag = agreement(ds["raw"], de["raw"]) if ds and de else None
    out.append(["Drift: start vs end (same 12 respondents, seed 42)",
                f"exact {ag['exact']:.0%}, within 1 point {ag['within_1']:.0%}, mean |diff| {ag['mean_abs_diff']:.2f}" if ag else "not run",
                "model drift over the run"])
    cur = df["S_Q5.1"].map(S_Q5_ORD)
    usual = df.baseline_credits.astype(int).clip(lower=11)
    out.append(["Q5 current-plan credits match the usual load", f"{(cur == usual).mean():.0%}",
                "usual load is in the persona; under 12 counts as '<12 cr'"])
    prop = df["S_Q5.2"].map(S_Q5_ORD)
    for code, rel, txt in ((1, prop < cur, "fewer"), (2, prop == cur, "the same"), (3, prop > cur, "more")):
        m = df["S_Q4a"].astype(int) == code
        out.append([f"Q4a '{label('S_Q4a', code)}' -> Q5 proposal credits are {txt}",
                    f"{rel[m].mean():.0%} of {int(m.sum())}" if m.any() else "no respondents", "internal consistency"])
    t = df["P_Q10b"].fillna("").astype(str)
    said = t.str.strip() != ""
    out.append(["P_Q10b answers naming ceramics or an art studio fee", f"{t[said].str.contains('ceramic|studio', case=False).mean():.0%} of {int(said.sum())}"
                if said.any() else "none", "the survey intro's own example; see wording issues"])
    arms = df.conditioning_arm
    diffs = []
    for k in survey.RATING_KEYS:
        v = pd.to_numeric(df[k])
        diffs.append((k, v[arms == "demographic_conditioned"].mean() - v[arms == "full_conditioned"].mean()))
    big = [f"{k} {d:+.2f}" for k, d in sorted(diffs, key=lambda x: -abs(x[1])) if abs(d) >= 0.3]
    out.append(["Conditioning arm: demographic minus headline mean, 22 rating rows",
                f"max |diff| {max(abs(d) for _, d in diffs):.2f}; rows >= 0.3: {', '.join(big) or 'none'}",
                f"n = {int((arms == 'full_conditioned').sum())} headline, {int((arms == 'demographic_conditioned').sum())} demographic"])
    out.append(["Home state vs residency, credits earned vs class standing, skip logic", "enforced by the validator (100%)",
                "invalid answers were re-asked"])
    return out


# ------------------------------------------------------------------------------ workbook
def write_table(ws, r0: int, table: list[list], pct_cols=(), num_cols=(), wrap_cols=()) -> int:
    for j, h in enumerate(table[0], 1):
        c = ws.cell(r0, j, h)
        c.font, c.fill = BOLD, HEAD
    for i, row in enumerate(table[1:], r0 + 1):
        for j, v in enumerate(row, 1):
            c = ws.cell(i, j, v)
            if j in pct_cols and isinstance(v, (int, float)):
                c.number_format = "0%"
            elif j in num_cols and isinstance(v, float):
                c.number_format = "0.00"
            if j in wrap_cols:
                c.alignment = Alignment(wrap_text=True, vertical="top")
    return r0 + len(table) + 1


def build(primary: str, out: Path):
    stages = {s: load(s) for s in ("drift_start", "main", "replicates", "drift_end")}
    P = stages[primary]
    if P is None:
        raise SystemExit(f"no responses for {primary}")
    df = P["df"]
    wb = Workbook()

    ws = wb.active
    ws.title = "Results"
    ws["A1"], ws["A1"].font = BANNER, TITLE
    ws["A2"] = f"Respondents: {len(df)} ({primary} stage). % = share of the base (respondents shown the item). Mean and 95% CI on the item's codes."
    ws["A2"].font = GREY
    head = ["Item", "Question", "Row", "Code", "Response / theme", "n", "%", "Mean", "95% CI", "Base", "Source", "Example quote"]
    write_table(ws, 4, [head] + results_rows(P), pct_cols=(7,), num_cols=(8,), wrap_cols=(2, 3, 12))
    for j, w in enumerate([12, 50, 30, 6, 40, 7, 7, 7, 14, 7, 18, 60], 1):
        ws.column_dimensions[get_column_letter(j)].width = w
    ws.freeze_panes = "A5"

    ws = wb.create_sheet("Breakdowns")
    ws["A1"], ws["A1"].font = BANNER, TITLE
    ws["A2"] = "Means on the item's 1-5 codes; % of the group. Grey rows: fewer than 30 respondents."
    ws["A2"].font = GREY
    mets = metrics(df)
    table = [["Group", "Value", "n"] + [m[0] for m in mets]]
    small = []
    for g, v, m in groups(df):
        table.append([g, v, int(m.sum())] + [(float(f(m)) if m.any() else None) for _, f in mets])
        if m.sum() < 30:
            small.append(len(table) + 3)
    write_table(ws, 4, table, num_cols=range(4, 4 + len(mets)))
    for j, (name, _) in enumerate(mets, 4):
        if "(%" in name:
            for r in range(5, 5 + len(table)):
                ws.cell(r, j).number_format = "0%"
        ws.cell(4, j).alignment = Alignment(wrap_text=True, vertical="top")
        ws.column_dimensions[get_column_letter(j)].width = 14
    for r in small:
        for j in range(1, 4 + len(mets)):
            ws.cell(r, j).font = GREY
    ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = 12, 16
    ws.row_dimensions[4].height = 60
    ws.freeze_panes = "D5"

    ws = wb.create_sheet("Run quality + issues")
    ws["A1"], ws["A1"].font = BANNER, TITLE
    r = 3
    ws.cell(r, 1, "Run").font = TITLE
    r = write_table(ws, r + 1, stage_rows(stages), pct_cols=(4,))
    ws.cell(r, 1, f"Fidelity and consistency checks ({primary})").font = TITLE
    r = write_table(ws, r + 1, checks(P, stages), wrap_cols=(1, 2, 3))
    ws.cell(r, 1, "Survey wording issues (fielded verbatim; not corrected)").font = TITLE
    r = write_table(ws, r + 1, [["Where", "Issue", "Likely effect"]] + [list(x) for x in ISSUES], wrap_cols=(1, 2, 3))
    ws.cell(r, 1, "Method").font = TITLE
    for k, line in enumerate(METHOD, r + 1):
        ws.cell(k, 1, f"{k - r}. {line}").alignment = Alignment(wrap_text=False)
    for j, w in enumerate([44, 60, 50, 14, 8, 14, 8, 12], 1):
        ws.column_dimensions[get_column_letter(j)].width = w

    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--primary", default="main", choices=("main", "drift_start", "drift_end", "replicates"))
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    out = Path(a.out) if a.out else SDIR / ("survey_pretest_report.xlsx" if a.primary == "main" else f"{a.primary}/report_test.xlsx")
    print(build(a.primary, out))


if __name__ == "__main__":
    main()
