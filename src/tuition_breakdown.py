"""End-of-run tuition breakdown: credit-load histograms, average bills by credit band and plan, and the estimated
change in tuition paid under Model A (user request 2026-12-14).

Two views, both on the same students (S1, archetypes excluded, original offer format):
- static: every student at their usual (assigned) load, billed under each plan. Pure arithmetic, no model answers.
- behavioral: each student at the load they chose under each plan in the simulation; a student who leaves USU Logan
  (transfer or stop-out) pays USU $0 and is shown at 0 credits.

Bills are per semester (Fall 2027). "Net" = tuition + mandatory fees + program differential - institutional gift aid
- any hold-harmless transition credit (Pell is federal and is not subtracted). "Sticker" = the same charges before any
aid. Totals are scaled to tuition_breakdown.scale_population (CDS 2025-26 B1 continuing degree-seeking
undergraduates, USU-wide, so an upper bound for Logan); the sample follows the CDS residency mix (70% resident) and
is unweighted.

  ./venv/bin/python src/tuition_breakdown.py [--run-dir outputs/gpt4] [--ledger ...] [--out-root ...] [--tag full]

Writes to <out-root>/policy_reports/tuition_breakdown[_tag]/: credit_histogram.csv, bills_by_band.csv, totals.csv,
summary.json and three PNG charts.
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from analysis_io import cli, ledger_index, load_frame, out_root
from billing_engine import bill_at
from canonical_schema import atomic_write_csv, atomic_write_json, load_config

C, A = "Current_Schedule", "Model_A_Per_Credit"
PLAN_NAME = {C: "Current schedule", A: "Model A (per credit)"}
# reference categorical slots 1-2 (dataviz default palette, validated on white) and chart chrome
COLOR = {C: "#257de0", A: "#f47230"}
INK, INK2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
NEUTRAL = "#8c8c8c"   # single-series histogram: not a plan, so no plan color


def band_of(credits: int, bands) -> str:
    if credits <= 0:
        return "left USU (0)"
    for lo, hi in bands:
        if lo <= credits <= hi:
            return f"{lo}-{hi}"
    return f"<{bands[0][0]}" if credits < bands[0][0] else f">{bands[-1][1]}"


def band_order(bands) -> list[str]:
    return ["left USU (0)", f"<{bands[0][0]}"] + [f"{lo}-{hi}" for lo, hi in bands] + [f">{bands[-1][1]}"]


def person_table(df: pd.DataFrame, ledger: dict) -> pd.DataFrame:
    """One row per student: usual load, and per plan the chosen load and the static / behavioral bills."""
    s = df[~df.is_archetype & (df.offer_format == "original_letter")].copy()
    rows = []
    for sid, g in s.groupby("synthetic_id"):
        g = g.set_index("policy_model")
        if not {C, A} <= set(g.index):
            continue
        row = {"synthetic_id": sid, "conditioning_arm": g.loc[C, "conditioning_arm"], "college": g.loc[C, "college"],
               "usual_load": int(g.loc[C, "baseline_credits"]),
               "residency": ledger[g.loc[C, "scenario_id"]]["financial_aid_and_billing"]["billed_residency"]}
        for m, tag in ((C, "cur"), (A, "a")):
            led = ledger[g.loc[m, "scenario_id"]]
            stays = bool(g.loc[m, "returns_or_enrolls_usu_logan"])
            chosen = int(g.loc[m, "planned_registered_credits"]) if stays else 0
            st, be = bill_at(led, m, row["usual_load"]), bill_at(led, m, chosen)
            row.update({f"chosen_{tag}": chosen, f"stays_{tag}": stays,
                        f"static_net_{tag}": st["net_usd"], f"static_sticker_{tag}": st["sticker_usd"],
                        f"behav_net_{tag}": be["net_usd"], f"behav_sticker_{tag}": be["sticker_usd"]})
        rows.append(row)
    return pd.DataFrame(rows)


def histogram(p: pd.DataFrame) -> pd.DataFrame:
    top = int(max(p.usual_load.max(), p.chosen_cur.max(), p.chosen_a.max()))
    h = pd.DataFrame({"credits": range(0, top + 1)})
    h["usual_load"] = h.credits.map(p.usual_load.value_counts()).fillna(0).astype(int)
    h["chosen_current"] = h.credits.map(p.chosen_cur.value_counts()).fillna(0).astype(int)
    h["chosen_model_a"] = h.credits.map(p.chosen_a.value_counts()).fillna(0).astype(int)
    h["note"] = np.where(h.credits == 0, "0 = left USU Logan (transfer or stop-out); usual load is never 0", "")
    return h[(h[["usual_load", "chosen_current", "chosen_model_a"]].sum(axis=1) > 0) | (h.credits == 0)]


def by_band(p: pd.DataFrame, bands) -> pd.DataFrame:
    order, rows = band_order(bands), []
    for view in ("static", "behavioral"):
        for m, tag in ((C, "cur"), (A, "a")):
            key = p.usual_load if view == "static" else p[f"chosen_{tag}"]
            b = key.map(lambda c: band_of(int(c), bands))
            pre = "static" if view == "static" else "behav"
            for band in order:
                sel = p[b == band]
                if not len(sel):
                    continue
                rows.append({"view": view, "plan": m, "band": band, "n_students": len(sel),
                             "share_of_students": round(len(sel) / len(p), 4),
                             "mean_net_bill_sem_usd": round(sel[f"{pre}_net_{tag}"].mean(), 2),
                             "median_net_bill_sem_usd": round(sel[f"{pre}_net_{tag}"].median(), 2),
                             "mean_sticker_sem_usd": round(sel[f"{pre}_sticker_{tag}"].mean(), 2),
                             "band_defined_by": "usual load" if view == "static" else "credits chosen under this plan"})
        if view == "static":       # same students in both plans: a paired change per band
            b = p.usual_load.map(lambda c: band_of(int(c), bands))
            for band in order:
                sel = p[b == band]
                if len(sel):
                    rows.append({"view": view, "plan": "change_A_minus_Current", "band": band, "n_students": len(sel),
                                 "share_of_students": round(len(sel) / len(p), 4),
                                 "mean_net_bill_sem_usd": round((sel.static_net_a - sel.static_net_cur).mean(), 2),
                                 "median_net_bill_sem_usd": round((sel.static_net_a - sel.static_net_cur).median(), 2),
                                 "mean_sticker_sem_usd": round((sel.static_sticker_a - sel.static_sticker_cur).mean(), 2),
                                 "band_defined_by": "usual load (paired: same students under both plans)"})
    return pd.DataFrame(rows)


def totals(p: pd.DataFrame, pop: int) -> pd.DataFrame:
    rows = []
    groups = [("ALL", p)] + [(f"{col}={k}", g) for col in ("conditioning_arm", "residency") for k, g in p.groupby(col)]
    for gname, g in groups:
        for view, pre in (("static", "static"), ("behavioral", "behav")):
            for measure in ("net", "sticker"):
                cur, a = g[f"{pre}_{measure}_cur"], g[f"{pre}_{measure}_a"]
                d = a - cur
                se = float(d.std(ddof=1) / np.sqrt(len(d))) if len(d) > 1 else float("nan")
                rows.append({
                    "group": gname, "view": view, "measure": measure, "n_students": len(g),
                    "mean_current_sem_usd": round(cur.mean(), 2), "mean_model_a_sem_usd": round(a.mean(), 2),
                    "mean_change_sem_usd": round(d.mean(), 2),
                    "change_ci95_low_sem_usd": round(d.mean() - 1.96 * se, 2), "change_ci95_high_sem_usd": round(d.mean() + 1.96 * se, 2),
                    "pct_change": round(100 * d.sum() / cur.sum(), 2) if cur.sum() else None,
                    "mean_change_year_usd": round(2 * d.mean(), 2),
                    "sample_total_change_sem_usd": round(d.sum(), 2),
                    "share_paying_more": round(float((d > 0.005).mean()), 4),
                    "share_paying_less": round(float((d < -0.005).mean()), 4),
                    "scaled_population": pop,
                    "scaled_change_sem_usd": round(pop * d.mean(), 0),
                    "scaled_change_year_usd": round(2 * pop * d.mean(), 0),
                    "scaled_change_year_ci95_low_usd": round(2 * pop * (d.mean() - 1.96 * se), 0),
                    "scaled_change_year_ci95_high_usd": round(2 * pop * (d.mean() + 1.96 * se), 0),
                    "share_leaving_current": round(1 - g.stays_cur.mean(), 4) if view == "behavioral" else None,
                    "share_leaving_model_a": round(1 - g.stays_a.mean(), 4) if view == "behavioral" else None,
                })
    return pd.DataFrame(rows)


# ------------------------------------------------------------------------------ charts (static PNG, 2x)
def _style(ax, ylabel):
    ax.set_facecolor("white")
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(AXIS)
    ax.tick_params(colors=INK2, labelsize=9, length=0)
    ax.yaxis.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.set_ylabel(ylabel, color=INK2, fontsize=9)


def _bar(ax, x, h, w, color, label=None):
    return ax.bar(x, h, w, color=color, label=label, edgecolor="white", linewidth=1.0)   # white gap between fills


def charts(p: pd.DataFrame, hist: pd.DataFrame, band: pd.DataFrame, bands, out, n_label: str):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.family": "DejaVu Sans", "text.color": INK})
    files = []

    # 1. usual (assigned) load: one series, no legend
    u = hist[hist.usual_load > 0]
    fig, ax = plt.subplots(figsize=(7.5, 3.8), dpi=200)
    bars = _bar(ax, u.credits, u.usual_load, 0.8, NEUTRAL)
    for b, v in zip(bars, u.usual_load):
        ax.annotate(f"{v}", (b.get_x() + b.get_width() / 2, v), xytext=(0, 2), textcoords="offset points",
                    ha="center", va="bottom", fontsize=8, color=INK2)
    _style(ax, "students")
    ax.set_xticks(u.credits)
    ax.set_xlabel("usual credits per semester (assigned in the profile)", color=INK2, fontsize=9)
    ax.set_title(f"Usual credit load of the simulated students ({n_label})", loc="left", fontsize=11, color=INK)
    fig.tight_layout()
    f = out / "fig1_usual_load_histogram.png"
    fig.savefig(f, facecolor="white"); plt.close(fig); files.append(f.name)

    # 2. credits chosen under each plan (0 = left USU Logan)
    h = hist[(hist.chosen_current + hist.chosen_model_a) > 0]
    x = np.arange(len(h))
    fig, ax = plt.subplots(figsize=(8.5, 4.0), dpi=200)
    _bar(ax, x - 0.2, h.chosen_current, 0.4, COLOR[C], PLAN_NAME[C])
    _bar(ax, x + 0.2, h.chosen_model_a, 0.4, COLOR[A], PLAN_NAME[A])
    _style(ax, "students")
    ax.set_xticks(x, ["left\nUSU" if c == 0 else str(c) for c in h.credits])
    ax.set_xlabel("credits chosen for Fall 2027 in the simulation", color=INK2, fontsize=9)
    ax.set_title(f"Credits chosen under each plan ({n_label})", loc="left", fontsize=11, color=INK)
    ax.legend(frameon=False, fontsize=9, labelcolor=INK2, loc="lower right", bbox_to_anchor=(1.0, 1.0), ncol=2)
    fig.tight_layout()
    f = out / "fig2_chosen_credits_by_plan.png"
    fig.savefig(f, facecolor="white"); plt.close(fig); files.append(f.name)

    # 3. average net bill per band, static (usual load) and behavioral (chosen credits), shared y-axis
    order = band_order(bands)
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.6), dpi=200, sharey=True)
    for ax, view, title, xl in ((axes[0], "static", "At the usual load", "usual credits"),
                                (axes[1], "behavioral", "At the credits chosen (leavers pay $0)", "credits chosen under each plan")):
        v = band[(band.view == view) & band.plan.isin([C, A])]
        cats = [c for c in order if c in set(v.band)]
        x = np.arange(len(cats))
        for m, dx in ((C, -0.2), (A, 0.2)):
            vv = v[v.plan == m].set_index("band").reindex(cats)
            bars = _bar(ax, x + dx, vv.mean_net_bill_sem_usd.fillna(0), 0.4, COLOR[m], PLAN_NAME[m])
            for b, val, n in zip(bars, vv.mean_net_bill_sem_usd, vv.n_students):
                if pd.notna(val):
                    ax.annotate(f"${val:,.0f}", (b.get_x() + b.get_width() / 2, val), xytext=(0, 2),
                                textcoords="offset points", ha="center", va="bottom", fontsize=7, color=INK2)
        _style(ax, "average net bill per semester (USD)" if view == "static" else "")
        ns = v.pivot_table(index="band", columns="plan", values="n_students").reindex(cats)
        ax.set_xticks(x, [f"{c}\nn={int(ns.loc[c, C]) if pd.notna(ns.loc[c, C]) else 0} / {int(ns.loc[c, A]) if pd.notna(ns.loc[c, A]) else 0}"
                          for c in cats], fontsize=8)
        ax.set_xlabel(xl + " (n = students, current / Model A)", color=INK2, fontsize=8.5)
        ax.set_title(title, loc="left", fontsize=10, color=INK)
        ax.yaxis.set_major_formatter(matplotlib.ticker.StrMethodFormatter("${x:,.0f}"))
    fig.legend(*axes[0].get_legend_handles_labels(), frameon=False, fontsize=9, labelcolor=INK2, loc="upper right", ncol=2)
    fig.suptitle(f"Average net bill by credit band and plan ({n_label}; after institutional aid, before Pell)",
                 x=0.01, ha="left", fontsize=11, color=INK)
    fig.tight_layout(rect=(0, 0, 1, 0.97))
    f = out / "fig3_average_bill_by_band.png"
    fig.savefig(f, facecolor="white"); plt.close(fig); files.append(f.name)
    return files


def main():
    args = cli("tuition breakdown: credit histograms, bills by band and plan, total change")
    cfg = load_config()["tuition_breakdown"]
    bands, pop = [tuple(b) for b in cfg["credit_bands"]], int(cfg["scale_population"])
    df = load_frame(args.run_dir)
    p = person_table(df, ledger_index())
    out = out_root(args) / "policy_reports" / ("tuition_breakdown" if args.tag == "full" else f"tuition_breakdown_{args.tag}")
    out.mkdir(parents=True, exist_ok=True)
    hist, band, tot = histogram(p), by_band(p, bands), totals(p, pop)
    atomic_write_csv(p, out / "per_student_bills.csv")
    atomic_write_csv(hist, out / "credit_histogram.csv")
    atomic_write_csv(band, out / "bills_by_band.csv")
    atomic_write_csv(tot, out / "totals.csv")
    files = charts(p, hist, band, bands, out, f"n = {len(p):,}")
    al = tot[tot.group == "ALL"].set_index(["view", "measure"])
    summary = {
        "n_students": len(p), "period": "per semester unless stated; per year = 2 semesters",
        "bill_definition": "net = tuition + mandatory fees + program differential - institutional gift aid - hold-harmless "
                           "credit (Pell not subtracted); sticker = charges before any aid",
        "scaled_population": pop, "scale_note": cfg["scale_note"],
        **{f"{v}_{m}": al.loc[(v, m), ["mean_current_sem_usd", "mean_model_a_sem_usd", "mean_change_sem_usd",
                                       "mean_change_year_usd", "pct_change", "sample_total_change_sem_usd",
                                       "scaled_change_year_usd", "scaled_change_year_ci95_low_usd",
                                       "scaled_change_year_ci95_high_usd"]].to_dict()
           for v in ("static", "behavioral") for m in ("net", "sticker")},
        "figures": files,
    }
    atomic_write_json(summary, out / "summary.json")
    print(json.dumps(summary, indent=1, default=str))


if __name__ == "__main__":
    main()
