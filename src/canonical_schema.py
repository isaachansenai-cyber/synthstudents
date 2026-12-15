"""Shared config loader, path registry, taxonomy enums and atomic UTF-8 I/O helpers (V5.1 Step 2)."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]

# ---------------------------------------------------------------- paths
RESEARCH = ROOT / "data" / "research"
RAW = RESEARCH / "raw"
FROZEN = ROOT / "data" / "profiles"          # spec 7.1: *_frozen_v1.csv live here
PROFILES = ROOT / "data" / "profiles"
BILLING = ROOT / "data" / "billing"
BENCHMARKS = ROOT / "data" / "benchmarks"
WEIGHTS = ROOT / "data" / "weights_optional"
PROMPTS = ROOT / "prompts"
SCHEMAS = ROOT / "schemas"
OUT = ROOT / "outputs"
GPT = OUT / "gpt4"
LOGS = ROOT / "logs"


def load_config() -> dict:
    with open(ROOT / "config.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


def config_hash(cfg: dict) -> str:
    return hashlib.sha256(json.dumps(cfg, sort_keys=True).encode("utf-8")).hexdigest()[:16]


# ---------------------------------------------------------------- taxonomy
POLICY_MODELS = ["Current_Schedule", "Model_A_Per_Credit"]   # USU-published only (Model B removed 2026-12-14)
RESIDENCIES = ["Resident", "Nonresident", "WUE"]
AID_TYPES = ["fixed_dollar", "percentage_of_eligible_tuition", "waiver", "no_gift_aid"]

# 2025 consolidation (T5 S1_colleges). DVM excluded; Humanities is a flag inside CAS (G11).
COLLEGES = {
    "CAS": "College of Arts & Sciences",
    "QCANR": "S.J. & Jessie E. Quinney College of Agriculture & Natural Resources",
    "HSB": "Jon M. Huntsman School of Business",
    "ENGR": "College of Engineering",
    "EEJ": "Emma Eccles Jones College of Education & Human Services",
    "EXPL": "Exploratory / University-Level (undeclared)",
}
EXCLUDED_COLLEGES = ["DVM"]
COLLEGE_FAMILY = {  # T4b program availability families
    "CAS": "Arts_Sciences", "QCANR": "Agriculture_Natural_Resources", "HSB": "Business",
    "ENGR": "Engineering", "EEJ": "Education_Human_Services", "EXPL": None,
}
# Q6: the transfer alternative a continuing student sees is the cheapest of these 4-year Utah publics
TRANSFER_INSTITUTIONS = ["U_of_U", "UVU", "Weber_State"]
INSTITUTION_NAMES = {
    "USU_Logan": "USU Logan", "U_of_U": "University of Utah", "UVU": "Utah Valley University",
    "Weber_State": "Weber State University",
}

# v5.3: program_fit_priority and usu_affinity were replaced by credit_efficiency and planning_stress so the attitude
# items measure policy trade-offs (credits beyond graduation needs, minors / double majors, planning stress), not
# attachment to USU.
TRAITS = ["debt_aversion", "certainty_sensitivity", "fairness_sensitivity",
          "credit_efficiency", "planning_stress"]
PROGRAM_STRUCTURES = ["major_only", "major_plus_minor", "double_major"]

# ---------------------------------------------------------------- zero-leakage partition
AUDIT_ONLY_DEMOGRAPHICS = ["sex", "race_ethnicity", "first_generation_status", "age_band"]
INFERENCE_ATTRIBUTES = ["simulation_config", "academic_and_school_context", "financial_aid_and_billing",
                        "household_financing", "latent_traits", "decision_options"]

# ---------------------------------------------------------------- output enums (v5.2+ = v5.1.1 for Sample 1 only)
# Code names are kept from the v5.1 spec; "..._or_12cr" is the spec's name for the drop-one-course load.
SAMPLE_ID = "sample1_continuing_ug"
PRIMARY_DECISIONS = ["return_or_enroll_baseline_credits", "return_or_enroll_drop_one_course_or_12cr",
                     "return_drop_below_full_time", "transfer_or_stopout_continuing"]
BINDING_CONSTRAINTS = ["none_affordable_and_preferred", "tuition_increase_breached_budget",
                       "competitor_net_price_or_commute_advantage", "one_year_award_certainty_risk",
                       "unconditional_preference_for_competitor", "academic_timing", "work_schedule"]
LOGAN_DECISIONS = {"return_or_enroll_baseline_credits", "return_or_enroll_drop_one_course_or_12cr",
                   "return_drop_below_full_time"}


def all_q_ids(k: int = 15) -> list[str]:
    return [f"q_{i}" for i in range(1, k + 1)]


ALL_Q_IDS = all_q_ids(15)


# ---------------------------------------------------------------- atomic UTF-8 I/O
def read_csv_safe(path: Path, **kw) -> pd.DataFrame:
    return pd.read_csv(path, encoding="utf-8-sig", **kw)


def _atomic_replace(tmp: Path, path: Path) -> None:
    if tmp.stat().st_size == 0:
        tmp.unlink()
        raise IOError(f"refusing to write 0-byte file: {path}")
    os.replace(tmp, path)


def atomic_write_csv(df: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    df.to_csv(tmp, index=False, encoding="utf-8")
    _atomic_replace(tmp, path)


def atomic_write_json(obj, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=1, ensure_ascii=False, default=_json_default)
    _atomic_replace(tmp, path)


def atomic_write_jsonl(records, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False, default=_json_default) + "\n")
    _atomic_replace(tmp, path)


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    out.append(json.loads(line))
                except json.JSONDecodeError:  # torn final line after a crash
                    continue
    return out


def _json_default(o):
    import numpy as np
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return float(o)
    if isinstance(o, (np.bool_,)):
        return bool(o)
    raise TypeError(type(o))


def frozen(name: str) -> Path:
    return FROZEN / f"{name}_frozen_v1.csv"
