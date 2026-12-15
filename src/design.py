"""v5.4 — seeded per-person prompt design factors (order and label counterbalancing).

Pitfall audit (prompt / order sensitivity, status-quo cues, within-call contamination):
  * item_order       : the 15 attitude items in a per-person random order
  * option_rank      : the USU / transfer options in a per-person random order (STOPOUT always last)
  * rule_labels      : P1 shows neutral labels Rule_1, Rule_2 mapped to the two USU-published structures in a per-person
                       random order (Model B removed 2026-12-14; the shuffle still draws three slots so the RNG stream,
                       and with it every person's block order, is unchanged)
  * block_order      : decision_first or attitudes_first (fidelity.block_order_attitudes_first_share)
Every factor is keyed to synthetic_id only (sha256(profile_seed + design_seed_offset | id)), so a person sees the same
orders and labels under every policy arm: the paired Current vs Model A difference is never confounded by order, and
the orders average out across people. All factors are logged with each answer.
"""
from __future__ import annotations

import hashlib

import numpy as np

from canonical_schema import ALL_Q_IDS, POLICY_MODELS, load_config

_CFG = None


def cfg():
    global _CFG
    if _CFG is None:
        _CFG = load_config()
    return _CFG


def _rng(synthetic_id: str) -> np.random.Generator:
    c = cfg()
    seed = c["seeds"]["profile_seed"] + c["fidelity"]["design_seed_offset"]
    return np.random.default_rng(int(hashlib.sha256(f"{seed}|{synthetic_id}".encode()).hexdigest()[:16], 16))


def plan(synthetic_id: str) -> dict:
    f = cfg()["fidelity"]
    rng = _rng(synthetic_id)
    # draw every factor unconditionally so switching one off never changes the others
    item_perm = [ALL_Q_IDS[i] for i in rng.permutation(len(ALL_Q_IDS))]
    opt_keys = rng.random(8).tolist()
    rule_perm = [POLICY_MODELS[i] for i in rng.permutation(3) if i < len(POLICY_MODELS)]   # 3 = legacy slot count
    attitudes_first = bool(rng.random() < float(f["block_order_attitudes_first_share"]))
    return {
        "item_order": item_perm if f["randomize_item_order"] else list(ALL_Q_IDS),
        "option_keys": opt_keys if f["randomize_option_order"] else None,
        "rule_labels": ({f"Rule_{k + 1}": m for k, m in enumerate(rule_perm)} if f["neutral_rule_labels"]
                        else {m: m for m in POLICY_MODELS}),
        "block_order": "attitudes_first" if attitudes_first else "decision_first",
    }


def order_options(options: list[dict], synthetic_id: str) -> list[dict]:
    """USU and transfer options shuffled per person; STOPOUT stays last (a fixed exit option)."""
    keys = plan(synthetic_id)["option_keys"]
    rank = {"USU_BASELINE": 0, "USU_MINUS1": 1}
    body = [o for o in options if o["option_id"] != "STOPOUT"]
    tail = [o for o in options if o["option_id"] == "STOPOUT"]
    if keys is None:
        return body + tail
    pos = lambda o: keys[rank.get(o["option_id"], 2 + sum(map(ord, o["option_id"])) % 6)]
    return sorted(body, key=pos) + tail


def scenario_token(scenario_id: str) -> str:
    """Opaque echo token shown in the prompt instead of the scenario_id, whose text names the policy model
    ("...|Model_A_Per_Credit|...") and would undo the neutral P1 labels. The validator maps it back."""
    sid = scenario_id.split("|")[0]
    return f"{sid}|scn_{hashlib.sha256(scenario_id.encode()).hexdigest()[:10]}"


def label_to_model(synthetic_id: str) -> dict[str, str]:
    return plan(synthetic_id)["rule_labels"]


def model_to_label(synthetic_id: str) -> dict[str, str]:
    return {m: k for k, m in label_to_model(synthetic_id).items()}


def log_record(synthetic_id: str, options: list[dict] | None = None) -> dict:
    p = plan(synthetic_id)
    out = {"item_order": p["item_order"], "rule_labels": p["rule_labels"], "block_order": p["block_order"]}
    if options is not None:
        out["option_order"] = [o["option_id"] for o in order_options(options, synthetic_id)]
    return out
