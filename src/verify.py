"""Step 9 — 10-point economic, psychometric and file-integrity gate.

    ./venv/bin/python src/verify.py                       # full run (outputs/gpt4, tag full)
    ./venv/bin/python src/verify.py --run-dir outputs/gpt4/micro --tag micro
Exit code 1 on any failed gate. Gates 6 and 9-10 are HARD STOPs (see spec remediation column).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from analysis_io import cli, ledger_index, load_frame
from billing_engine import ledger_record
from canonical_schema import ALL_Q_IDS, PROFILES, atomic_write_json, read_jsonl
from gates import positive_mean, pre_fall_2027, reverse_polarity, scale_bounds
from models import validate_response
from question_bank import construct_map, reverse_ids


def within_construct(resp: pd.DataFrame) -> dict[str, float]:
    s = resp[ALL_Q_IDS].astype(float).copy()
    for q in reverse_ids():
        s[q] = 6 - s[q]
    cm, out = construct_map(), {}
    for c in dict.fromkeys(cm.values()):
        qs = [q for q in ALL_Q_IDS if cm[q] == c]
        m = s[qs].corr().to_numpy()
        out[c] = float(np.nanmean(m[np.triu_indices(len(qs), 1)]))
    return out


def main():
    args = cli("10-point verification gate")
    run = Path(args.run_dir)
    K = len(ALL_Q_IDS)
    files = {"raw": run / "responses_raw.jsonl", "responses": run / f"gpt4_{args.tag}_responses.csv",
             "decisions": run / "decisions" / f"gpt4_{args.tag}_decisions.csv", "manifest": run / "run_manifest.json"}
    g = {}
    sizes = {k: (p.stat().st_size if p.exists() else 0) for k, p in files.items()}
    g["1_integrity_nonzero"] = {"sizes": sizes, "PASS": all(v > 0 for v in sizes.values())}
    if not g["1_integrity_nonzero"]["PASS"]:
        print(json.dumps(g, indent=1)); sys.exit(1)

    resp = pd.read_csv(files["responses"], encoding="utf-8-sig")
    dec = pd.read_csv(files["decisions"], encoding="utf-8-sig")
    ledger = ledger_index()
    df = load_frame(run, ledger=ledger)
    manifest = json.loads(files["manifest"].read_text(encoding="utf-8"))
    selected = manifest.get("scenarios_selected")
    per_sid = df.groupby(["synthetic_id", "offer_format"]).policy_model.nunique()
    unpaired = per_sid[per_sid < 2].index.tolist()
    g["2_paired_shape"] = {"rows": len(resp), "cols": resp.shape[1], "expected_cols": K + 4, "decision_rows": len(dec),
                           "scenarios_selected": selected, "unpaired_profiles": [list(u) for u in unpaired[:20]],
                           "PASS": resp.shape[1] == K + 4 and len(resp) == len(dec) == len(df) == selected and not unpaired}
    g["3_bounds"] = {"out_of_range": scale_bounds(resp), "PASS": scale_bounds(resp) == 0}

    max_share = (resp[ALL_Q_IDS] == 5).mean(axis=1)
    g["4_ceiling"] = {"rows_maxing_over_70pct_of_K": int((max_share > 0.70).sum()), "worst_share": float(max_share.max()),
                      "PASS": bool((max_share <= 0.70).all())}
    pm = positive_mean(resp)
    g["5_positivity"] = {"positive_item_mean": round(pm, 3), "PASS": pm <= 3.80}
    rp = reverse_polarity(resp)
    g["6_reverse_polarity_HARD_STOP"] = {**{k: round(v, 3) for k, v in rp.items()}, "PASS": all(v < 0 for v in rp.values())}
    sd = float(resp[ALL_Q_IDS].std().mean())
    g["7_variance"] = {"mean_item_sd": round(sd, 3), "PASS": sd >= 0.60}
    wc = within_construct(resp)
    g["8_coherence"] = {**{k: round(v, 3) for k, v in wc.items()}, "PASS": all(v >= 0.30 for v in wc.values())}

    # 9: billing drift — decisions vs ledger, and ledger vs a fresh deterministic recomputation (stale-ledger guard)
    drift = (df.effective_delta_usd_confirmed - df.ledger_delta_usd).abs() >= 0.01
    prof_path = Path(args.ledger).parent / "profiles.jsonl" if args.ledger else PROFILES / "profiles.jsonl"
    profiles = {p["synthetic_id"]: p for p in read_jsonl(prof_path)}
    stale = []
    for sc in df.scenario_id:
        sid, model, fmt = sc.split("|")
        fresh = ledger_record(profiles[sid], model, fmt)["financial_aid_and_billing"]["billing_deterministic"]
        if fresh != ledger[sc]["financial_aid_and_billing"]["billing_deterministic"]:
            stale.append(sc)
    g["9_billing_drift_HARD_STOP"] = {"delta_mismatches": int(drift.sum()), "stale_ledger_records": stale[:20],
                                      "exact_match_share": float(1 - drift.mean()), "PASS": not drift.any() and not stale}

    # 10: toggles — re-validate every stored answer against its ledger (fixed_shift, borrowing ceiling, waiver cap via
    # the recomputation above, option coherence) and confirm no pre-Fall-2027 graduates entered the frame
    viol = []
    for r in read_jsonl(files["raw"]):
        _, errs = validate_response(json.dumps(r["output"]), ledger[r["scenario_id"]], stored=True)
        viol += [(r["scenario_id"], d) for _, d in errs]
    pre = sorted(set(pre_fall_2027([ledger[s] for s in df.scenario_id])))
    g["10_toggle_fidelity_HARD_STOP"] = {"validator_violations": len(viol), "examples": viol[:10], "pre_fall_2027": pre[:20],
                                         "fixed_shift_work_hours": int(((df.toggle_shift_flexibility == "fixed_shift") & (
                                             (df.primary_absorber == "increased_work_hours") | (df.secondary_absorber == "increased_work_hours"))).sum()),
                                         "PASS": not viol and not pre}
    g["ALL_PASS"] = all(v["PASS"] for v in g.values() if isinstance(v, dict))
    out = run / "verified" / f"verify_report_{args.tag}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(g, out)
    print(json.dumps({k: (v["PASS"] if isinstance(v, dict) else v) for k, v in g.items()}, indent=1))
    print(f"report -> {out}")
    sys.exit(0 if g["ALL_PASS"] else 1)


if __name__ == "__main__":
    main()
