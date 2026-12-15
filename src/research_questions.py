"""Research-question tables (run after generate.py; complements aggregate_policy.py).

Undergraduates (Sample 1: continuing USU Logan undergraduates) only.
RQ1 How might the policy change affect students' attitudes toward the trade-offs it creates?
    -> paired change in each attitude construct (reverse-scored 1-5 means: debt aversion, cost certainty, fairness,
       credit efficiency = taking only the credits needed / fewer minors and second majors, planning stress) and item,
       overall and by the person's own bill change, program structure and load. Two preference measures (2026-12-14):
         * P1 given your bills: the bill prompt's final question, which lists the person's own bill under both plans
           (reported by the plan in effect, which is the only difference between the arms);
         * P1 without bills: a separate call per person with the persona and the two plan descriptions only
           (src/p1_separate.py; read from <run-dir>/p1_separate if present), reported with seed-to-seed agreement.
RQ2 How might the policy change affect enrollment behaviour among current undergraduates?
    -> Current-to-Model-A choice transitions; return and credit changes by bill-change bin, toggle and aid
       subgroup; how bill increases are absorbed; decisive constraints by arm.

Every comparison is paired within person (same profile, both arms), so the difference isolates the tuition rule.
Archetypes A1-A6 are excluded. Output: outputs/policy_reports/research_questions/ (tables + rq_summary.json).
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from aggregate_policy import A, C, paired_stat
from analysis_io import cli, load_frame, out_root
from canonical_schema import ALL_Q_IDS, atomic_write_csv, atomic_write_json
from question_bank import construct_map, reverse_ids

DELTA_BINS = [-np.inf, -500, -0.005, 0.005, 250, 750, np.inf]
DELTA_LABELS = ["decrease >$500", "decrease $0-500", "no change", "increase $0-250", "increase $250-750", "increase >$750"]


def prepare(df: pd.DataFrame) -> pd.DataFrame:
    df = df[~df.is_archetype & (df.offer_format == "original_letter")].copy()
    s = df[ALL_Q_IDS].astype(float)
    for q in reverse_ids():
        s[q] = 6 - s[q]
    cm = construct_map()
    for c in dict.fromkeys(cm.values()):
        df[f"construct_{c}"] = s[[q for q in ALL_Q_IDS if cm[q] == c]].mean(axis=1)
    # the person's own bill change is the Model A arm's ledger delta (Current arm is 0 by definition)
    d = df[df.policy_model == A].set_index("synthetic_id").ledger_delta_usd
    df["person_bill_change_usd"] = df.synthetic_id.map(d)
    df["bill_change_bin"] = pd.cut(df.person_bill_change_usd, DELTA_BINS, labels=DELTA_LABELS).astype(str)
    df["pell_recipient"] = np.where(df.pell_full_time_usd > 0, "Pell", "no Pell")
    df["baseline_load"] = np.select([df.baseline_credits < 12, df.baseline_credits == 12, df.baseline_credits < 15],
                                    ["9-11 (part time)", "12", "13-14"], "15+")
    df["enroll_logan"] = df.returns_or_enrolls_usu_logan.astype(float)
    df["prefers_model_a"] = (df.preferred_model == A).astype(float)
    df["prefers_current"] = (df.preferred_model == C).astype(float)
    return df


def grouped(d, value, label, dims):
    rows = [{"outcome": label, "group_dim": "ALL", "group": "ALL", **paired_stat(d, value)}]
    for dim in dims:
        for g, dg in d.groupby(dim):
            rows.append({"outcome": label, "group_dim": dim, "group": g, **paired_stat(dg, value)})
    return rows


def transitions(d: pd.DataFrame, mapper) -> pd.DataFrame:
    w = d.pivot_table(index="synthetic_id", columns="policy_model", values="chosen_option_id", aggfunc="first").dropna()
    t = pd.crosstab(w[C].map(mapper), w[A].map(mapper), margins=True, margins_name="total")
    t.index.name, t.columns.name = "current_schedule_choice", "model_a_choice"
    return t


def s1_cat(o):
    return {"USU_BASELINE": "Logan, usual load", "USU_MINUS1": "Logan, one course fewer", "STOPOUT": "stop out"}.get(
        o, "transfer" if str(o).startswith("XFER_") else o)


def share_by_arm(d, col, dims):
    rows = []
    for dim in ["ALL"] + dims:
        groups = [("ALL", d)] if dim == "ALL" else list(d.groupby(dim))
        for g, dg in groups:
            for arm, da in dg.groupby("policy_model"):
                for k, v in da[col].value_counts(normalize=True).items():
                    rows.append({"group_dim": dim, "group": g, "policy_model": arm, col: k, "share": round(v, 4), "n": len(da)})
    return pd.DataFrame(rows)


def rq1(df):
    cons = [c for c in df.columns if c.startswith("construct_")]
    rows = []
    for c in cons:
        rows += grouped(df, c, c.removeprefix("construct_"), ["bill_change_bin", "program_structure", "baseline_load"])
    items = []
    for q in ALL_Q_IDS:
        items += [{"item": q, **r} for r in grouped(df, q, q, ["program_structure"])]
    pref = []
    for col, lab in [("prefers_model_a", "share preferring Model A (given your bills)"),
                     ("prefers_current", "share preferring Current (given your bills)")]:
        pref += grouped(df, col, lab, ["bill_change_bin", "baseline_load"])
    return pd.DataFrame(rows), pd.DataFrame(items), pd.DataFrame(pref)


def rq2(df):
    s1 = df[df["sample"] == "S1"].copy()
    dims = ["bill_change_bin", "college", "program_structure", "aid_type", "baseline_load", "toggle_transition_aid", "toggle_merit_waiver_cap",
            "toggle_shift_flexibility", "toggle_debt_tolerance", "pell_recipient"]
    ret = grouped(s1, "enroll_logan", "return_rate", dims)
    both = s1[s1.groupby("synthetic_id").enroll_logan.transform("min") == 1]
    cred = grouped(both, "planned_registered_credits", "credits_among_returners", dims)
    ab = s1[(s1.policy_model == A) & (s1.person_bill_change_usd > 0.005) & (s1.enroll_logan == 1)]
    absorb = pd.concat([ab.primary_absorber.value_counts(normalize=True).rename("share_primary"),
                        ab.secondary_absorber.value_counts(normalize=True).rename("share_secondary")], axis=1).fillna(0).round(4)
    absorb["n_returners_with_increase"] = len(ab)
    return pd.DataFrame(ret + cred), transitions(s1, s1_cat), absorb, share_by_arm(s1, "binding_constraint", [])


def p1_no_bill(df: pd.DataFrame, run_dir) -> tuple[pd.DataFrame, dict] | tuple[None, None]:
    """Separate-call P1 (no bill, no rule in effect): share preferring Model A per person (mean over draws), by group."""
    from pathlib import Path
    from canonical_schema import read_jsonl
    p = Path(run_dir) / "p1_separate" / "responses_raw.jsonl"
    if not p.exists():
        return None, None
    s = pd.DataFrame(read_jsonl(p))
    s = s[s.synthetic_id.isin(set(df.synthetic_id))]
    if s.empty:
        return None, None
    w = s.pivot_table(index="synthetic_id", columns="seed", values="preferred_model", aggfunc="first")
    person = df[df.policy_model == A].drop_duplicates("synthetic_id").set_index("synthetic_id")
    pa = s.assign(a=(s.preferred_model == A).astype(float)).groupby("synthetic_id").a.mean()
    rows = []
    for dim in ["ALL", "bill_change_bin", "baseline_load", "college", "program_structure"]:
        groups = [("ALL", pa.index)] if dim == "ALL" else [(g, gi.index) for g, gi in person.loc[pa.index].groupby(dim)]
        for g, ids in groups:
            x = pa.loc[ids]
            rows.append({"outcome": "share preferring Model A (no bill, separate call)", "group_dim": dim, "group": g,
                         "n_persons": len(x), "share": round(float(x.mean()), 4),
                         "se": round(float(x.std(ddof=1) / np.sqrt(len(x))), 4) if len(x) > 1 else np.nan})
    seeds = list(w.columns)
    agree = float((w[seeds[0]] == w[seeds[1]]).mean()) if len(seeds) > 1 else None
    return pd.DataFrame(rows), {"share_preferring_model_a": round(float(pa.mean()), 4), "n_persons": int(len(pa)),
                                "draws": seeds, "same_answer_across_draws": None if agree is None else round(agree, 4)}


def main():
    args = cli("research-question tables")
    df = prepare(load_frame(args.run_dir))
    out = out_root(args) / "policy_reports" / ("research_questions" if args.tag == "full" else f"research_questions_{args.tag}")
    a_cons, a_items, a_pref = rq1(df)
    atomic_write_csv(a_cons, out / "rq1_attitude_construct_paired_deltas.csv")
    atomic_write_csv(a_items, out / "rq1_attitude_item_paired_deltas.csv")
    atomic_write_csv(a_pref, out / "rq1_structure_preference.csv")
    nb_rows, nb_summary = p1_no_bill(df, args.run_dir)
    if nb_rows is not None:
        atomic_write_csv(nb_rows, out / "rq1_structure_preference_no_bill.csv")
    b_rows, b_trans, b_abs, b_bind = rq2(df)
    atomic_write_csv(b_rows, out / "rq2_s1_enrollment_paired_deltas.csv")
    atomic_write_csv(b_trans.reset_index(), out / "rq2_s1_choice_transitions.csv")
    atomic_write_csv(b_abs.reset_index(names="absorber"), out / "rq2_s1_how_increases_are_absorbed.csv")
    atomic_write_csv(b_bind, out / "rq2_s1_binding_constraints_by_arm.csv")
    pick = lambda t, o, dim="ALL": t[(t.outcome == o) & (t.group_dim == dim)].drop(columns=["outcome"]).to_dict("records")
    summary = {
        "n_profiles": {"S1": int(df.synthetic_id.nunique())},
        "bill_change_distribution": {"S1": df[df.policy_model == A].bill_change_bin.value_counts().to_dict()},
        "RQ1_constructs_ALL": {c: pick(a_cons, c)[0] for c in a_cons.outcome.unique()},
        "RQ1_preference_given_bills_ALL": {o: pick(a_pref, o)[0] for o in a_pref.outcome.unique()},
        "RQ1_preference_no_bill": nb_summary or "not run (no <run-dir>/p1_separate)",
        "RQ2_return_rate": pick(b_rows, "return_rate")[0], "RQ2_credits_among_returners": pick(b_rows, "credits_among_returners")[0],
    }
    atomic_write_json(summary, out / "rq_summary.json")
    print(json.dumps(summary, indent=1, default=str))
    print("\nS1 transitions\n", b_trans)


if __name__ == "__main__":
    main()
