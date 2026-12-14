"""Shared gate checks: the 6-point micro-test gate (generate.py --micro) and the primitives verify.py reuses."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from canonical_schema import ALL_Q_IDS, BILLING, GPT, read_jsonl
from question_bank import construct_map, reverse_ids

LEAK_PATTERNS = [r"\bsex\b", r"\bgender\b", r"\bfemale\b", r"\bmale\b", r"\brace\b", r"\bethnicity\b", r"race_ethnicity",
                 r"\bhispanic", r"\blatin[oax]\b", r"\bwhite\b", r"\bblack\b", r"\basian\b", r"\baian\b", r"\bnhpi\b",
                 r"two_or_more", r"first[_ -]gen", r"first_generation_status", r"age_band", r"25_plus", r"under_25",
                 r"nonresident_international", r"\bwom[ae]n\b", r"\bmen\b", r"\bman\b", r"first in (?:my|your) family",
                 r"25 or older", r"under 25", r"hispanic or latino", r"african american", r"pacific islander"]
_LEAK = re.compile("|".join(LEAK_PATTERNS), re.I)
TRADEOFF_WORDS = re.compile(r"credit|course|prereq|graduat|drop|transfer|stop|defer|mission|commute|program|award|"
                            r"scholarship|waiver|grant|U of U|Utah|UVU|Weber|Logan|work|loan|borrow", re.I)
_NUM = re.compile(r"\$?\s?(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d{1,2}))?")


def positive_ids():
    rev = set(reverse_ids())
    return [q for q in ALL_Q_IDS if q not in rev]


def scale_bounds(resp: pd.DataFrame) -> int:
    v = resp[ALL_Q_IDS]
    return int(((v < 1) | (v > 5) | v.isna()).sum().sum())


def positive_mean(resp: pd.DataFrame) -> float:
    return float(resp[positive_ids()].to_numpy().mean())


def reverse_polarity(resp: pd.DataFrame) -> dict[str, float]:
    """r(raw reverse item, mean of the construct's positive items); raw integers, so negative is expected."""
    cmap, rev = construct_map(), set(reverse_ids())
    out = {}
    for q in sorted(rev, key=ALL_Q_IDS.index):
        pos = [p for p in ALL_Q_IDS if cmap[p] == cmap[q] and p not in rev]
        x, y = resp[q].astype(float), resp[pos].astype(float).mean(axis=1)
        out[q] = float(np.corrcoef(x, y)[0, 1]) if x.std() > 0 and y.std() > 0 else float("nan")
    return out


def leakage(prompt_log: Path, ledger_recs: list[dict]) -> dict:
    """v5.4, per conditioning arm: full_conditioned prompts must carry no demographic token; demographic_conditioned
    prompts must carry their demographics (the stereotype test arm). Archetypes must be full_conditioned."""
    arm = {r["simulation_config"]["scenario_id"]: r["conditioning_arm"] for r in ledger_recs}
    hits, missing, n = [], [], {"full_conditioned": 0, "demographic_conditioned": 0}
    for r in read_jsonl(prompt_log):
        a = arm.get(r["scenario_id"], "full_conditioned")
        n[a] = n.get(a, 0) + 1
        m = _LEAK.findall(r["prompt"])
        if a == "full_conditioned" and m:
            hits.append((r["scenario_id"], sorted(set(x.lower() for x in m))))
        if a == "demographic_conditioned" and not re.search(r"\bwom[ae]n\b|\bman\b", r["prompt"], re.I):
            missing.append(r["scenario_id"])
    bad_arm = [r["simulation_config"]["scenario_id"] for r in ledger_recs
               if r["conditioning_arm"] not in ("full_conditioned", "demographic_conditioned")
               or (r["synthetic_id"].startswith("A") and r["conditioning_arm"] != "full_conditioned")]
    return {"prompts_scanned": n, "prompts_with_demographic_tokens": len(hits), "examples": hits[:5],
            "demographic_arm_prompts_missing_demographics": len(missing), "invalid_arm_records": len(bad_arm)}


def cites_delta(reasoning: str, delta: float) -> bool:
    target = abs(delta)
    for whole, cents in _NUM.findall(reasoning):
        val = float(whole.replace(",", "") + ("." + cents if cents else ""))
        if abs(val - target) <= 1.0:
            return True
    return False


def pre_fall_2027(ledger_recs: list[dict]) -> list[str]:
    bad = []
    for r in ledger_recs:
        term = r["academic_and_school_context"].get("expected_graduation_term")
        if term and int(term[:4]) * 10 + (2 if term.endswith("FA") else 1) < 20272:
            bad.append(r["synthetic_id"])
    return bad


# ------------------------------------------------------------------------------ micro gate
def micro_gate(out_dir: Path = GPT / "micro", ledger_path: Path = BILLING / "scenario_ledgers.jsonl", n_expected: int = 12) -> dict:
    raw = read_jsonl(out_dir / "responses_raw.jsonl")
    ledger = {r["simulation_config"]["scenario_id"]: r for r in read_jsonl(ledger_path)}
    sel = [ledger[r["scenario_id"]] for r in raw]
    resp = pd.DataFrame([{**r["output"]["attitudes_and_items"], "scenario_id": r["scenario_id"]} for r in raw])
    errs = pd.read_csv(out_dir / "gpt4_errors.csv") if (out_dir / "gpt4_errors.csv").exists() else pd.DataFrame(columns=["error_type"])
    taxonomy_rows = errs[errs.error_type.isin(["api_error", "parse_error", "billing_or_toggle_violation"])]
    drift = taxonomy_rows[taxonomy_rows.get("detail", pd.Series(dtype=str)).astype(str).str.contains("billing drift|fixed_shift")]

    rp = reverse_polarity(resp)
    leak = leakage(out_dir / "prompt_log.jsonl", sel)
    reasons = []
    for r in raw:
        led = ledger[r["scenario_id"]]
        d = led["financial_aid_and_billing"]["billing_deterministic"]["effective_delta_baseline_usd"]
        txt = r["output"]["reasoning"]
        reasons.append({"scenario_id": r["scenario_id"], "len": len(txt), "cites_delta": cites_delta(txt, d),
                        "names_tradeoff": bool(TRADEOFF_WORDS.search(txt)), "delta": d, "reasoning": txt})
    rs = pd.DataFrame(reasons)

    g = {
        "1_scale_bounds": {"out_of_range": scale_bounds(resp)},
        "2_anti_circularity": {"positive_item_mean": round(positive_mean(resp), 3), "max": 3.80},
        "3_reverse_polarity": {k: round(v, 3) for k, v in rp.items()},
        "4_zero_leakage": leak,
        "5_billing_toggle_fidelity": {"drift_or_fixed_shift_errors": len(drift), "pre_fall_2027_profiles": pre_fall_2027(sel),
                                      "error_type_rows_including_recovered_retries": len(taxonomy_rows),
                                      "completed_scenarios": len(raw)},
        "6_substantive_reasoning": {"min_len": int(rs.len.min()), "cite_delta_share": float(rs.cites_delta.mean()),
                                    "tradeoff_share": float(rs.names_tradeoff.mean()),
                                    "failing": rs.loc[~(rs.cites_delta & rs.names_tradeoff & (rs.len >= 20)), "scenario_id"].tolist()},
    }
    g["1_scale_bounds"]["PASS"] = g["1_scale_bounds"]["out_of_range"] == 0
    g["2_anti_circularity"]["PASS"] = g["2_anti_circularity"]["positive_item_mean"] <= 3.80
    g["3_reverse_polarity"]["PASS"] = all(v < 0 for v in rp.values())
    g["4_zero_leakage"]["PASS"] = (leak["prompts_with_demographic_tokens"] == 0 and leak["invalid_arm_records"] == 0
                                   and leak["demographic_arm_prompts_missing_demographics"] == 0)
    g["5_billing_toggle_fidelity"]["PASS"] = (len(taxonomy_rows) == 0 and not g["5_billing_toggle_fidelity"]["pre_fall_2027_profiles"]
                                              and len(raw) == n_expected)
    g["6_substantive_reasoning"]["PASS"] = not g["6_substantive_reasoning"]["failing"]
    g["ALL_PASS"] = all(v["PASS"] for k, v in g.items() if isinstance(v, dict))
    rs.to_csv(out_dir / "micro_reasoning_audit.csv", index=False, encoding="utf-8")
    (out_dir / "micro_gate_report.json").write_text(json.dumps(g, indent=1, default=str), encoding="utf-8")
    return g


if __name__ == "__main__":
    res = micro_gate(Path(sys.argv[1]) if len(sys.argv) > 1 else GPT / "micro")
    print(json.dumps(res, indent=1, default=str))
    sys.exit(0 if res["ALL_PASS"] else 1)
