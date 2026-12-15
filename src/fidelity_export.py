"""v5.4 — fidelity exports for the research team's own continuity analyses.

Writes outputs/fidelity/:
  continuity_ready.csv      one row per answer (main run, replicates, drift sentinels): every profile attribute, trait
                            levels and z-scores, raw items, each item's display position, the scripted answering-style
                            plan (style + intended per-item shift), block / option / label order, decision fields,
                            attempts, seed, served model and system fingerprint, tuning-set flag
  spread_diagnostics.csv    flat-variance checks: item SD, share of 3s, share of 1/5, decision and P1 entropy, by
                            group (overall, conditioning arm, college, policy model, block order)
  homogenization.csv        within-demographic-cell spread, demographic arm vs main arm (stereotype check)
  reliability.csv           Cronbach's alpha per construct, by conditioning arm
  run_agreement.csv         replicate draws vs the main run; drift sentinel start vs end
Usage: ./venv/bin/python src/fidelity_export.py [--run-dir outputs/gpt4]
"""
from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

import fidelity_metrics as fm
from analysis_io import ledger_index, load_frame
from canonical_schema import ALL_Q_IDS, GPT, PROFILES, ROOT, TRAITS, atomic_write_csv, read_csv_safe, read_jsonl

OUT = ROOT / "outputs" / "fidelity"
DEMO = ["demo_sex", "demo_race_ethnicity", "demo_first_generation_status", "demo_age_band"]


def frame(run_dir: Path, ledger: dict) -> pd.DataFrame:
    if not (run_dir / "responses_raw.jsonl").exists():
        return pd.DataFrame()
    df = load_frame(run_dir, with_demographics=True, ledger=ledger)
    raw = {r["scenario_id"]: r for r in read_jsonl(run_dir / "responses_raw.jsonl")}
    extra = []
    for sid in df.scenario_id:
        r = raw[sid]
        d, plan = r.get("design") or {}, r.get("attitude_noise_plan") or {}
        order = d.get("item_order") or ALL_Q_IDS
        extra.append({
            "noise_style": plan.get("style", "none_applied" if not plan else "none"),
            **{f"noise_shift_{q}": (plan.get("item_shifts") or {}).get(q, 0) for q in ALL_Q_IDS},
            **{f"pos_{q}": order.index(q) + 1 for q in ALL_Q_IDS},
            "option_order": "|".join(d.get("option_order") or []),
            "rule_labels": "|".join(f"{k}={v}" for k, v in (d.get("rule_labels") or {}).items()),
            "timestamp": r.get("timestamp"), "prompt_sha256": r.get("prompt_sha256"),
        })
    return pd.concat([df.reset_index(drop=True), pd.DataFrame(extra)], axis=1)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir", default=str(GPT))
    a = ap.parse_args()
    run = Path(a.run_dir)
    led = ledger_index()
    parts = {k: frame(p, led) for k, p in {"main": run, "replicate": run / "replicates",
                                            "drift_start": run / "drift_sentinel_start",
                                            "drift_end": run / "drift_sentinel_end"}.items()}
    parts = {k: v.assign(run_kind=k) for k, v in parts.items() if not v.empty}
    if not parts:
        raise SystemExit(f"no responses under {run}")
    allf = pd.concat(parts.values(), ignore_index=True)
    lt = read_csv_safe(PROFILES / "latent_traits.csv").set_index("synthetic_id")
    for t in TRAITS:
        allf[f"z_{t}"] = allf.synthetic_id.map(lt[f"z_{t}"])
    atomic_write_csv(allf, OUT / "continuity_ready.csv")

    main_df = parts.get("main", allf)
    s1 = main_df[~main_df.is_archetype]
    rows = [{"group": "overall", "value": "all", **fm.spread(s1)}]
    for col in ("conditioning_arm", "college", "policy_model", "block_order", "prompt_format"):
        for val, g in s1.groupby(col):
            rows.append({"group": col, "value": val, **fm.spread(g)})
    atomic_write_csv(pd.DataFrame(rows), OUT / "spread_diagnostics.csv")
    atomic_write_csv(fm.homogenization(s1, DEMO), OUT / "homogenization.csv")
    atomic_write_csv(pd.DataFrame([{"conditioning_arm": arm, **fm.reliability(g)} for arm, g in s1.groupby("conditioning_arm")]),
                     OUT / "reliability.csv")
    agr = []
    if "replicate" in parts:
        agr.append(fm.agreement(main_df, parts["replicate"], "replicate_seed_vs_main"))
    if {"drift_start", "drift_end"} <= set(parts):
        agr.append(fm.agreement(parts["drift_start"], parts["drift_end"], "drift_sentinel_start_vs_end"))
    if agr:
        atomic_write_csv(pd.DataFrame(agr), OUT / "run_agreement.csv")
    print(f"wrote {OUT.relative_to(ROOT)}: {len(allf)} answers ({', '.join(f'{k} {len(v)}' for k, v in parts.items())})")


if __name__ == "__main__":
    main()
