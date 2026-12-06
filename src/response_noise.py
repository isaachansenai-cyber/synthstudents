"""G24 — seeded, documented attitude-response deviations (scenario_assumed parameters).

Real survey answers are not a clean readout of underlying traits. Two well-documented sources of deviation are
modelled:
  * response styles: a person-level tendency to agree (acquiescence), to use the scale ends (extreme responding) or
    to hedge toward the middle (midpoint responding). See Paulhus (1991), "Measurement and control of response bias";
    Baumgartner & Steenkamp (2001), J. Marketing Research 38(2):143-156; Weijters, Geuens & Schillewaert (2010),
    Applied Psychological Measurement 34(2):105-121.
  * item-level drift: momentary mood, how a sentence is read, and low-effort satisficing (Krosnick 1991, Applied
    Cognitive Psychology 5(3):213-236) move individual answers by about one scale point.
The prevalence and magnitude parameters live in config.yaml (attitude_noise) and are scenario_assumed, NOT estimates
taken from those papers. The plan is keyed to synthetic_id only, so a person has the same style and the same drifts
under every policy model and offer format: the deviations add realism without creating spurious paired effects.
"""
from __future__ import annotations

import hashlib

import numpy as np

from canonical_schema import ALL_Q_IDS, load_config

STYLE_TEXT = {
    "acquiescent": "tends to agree a bit more readily than their views alone imply (acquiescent responding)",
    "extreme": "readily uses the ends of the scale (1 or 5) whenever they lean one way (extreme responding)",
    "midpoint": "hedges toward the middle of the scale and rarely picks 1 or 5 (midpoint responding)",
    "none": None,
}
_CFG = None


def cfg():
    global _CFG
    if _CFG is None:
        _CFG = load_config()
    return _CFG


def plan(synthetic_id: str) -> dict:
    c, seed = cfg()["attitude_noise"], cfg()["seeds"]["profile_seed"] + cfg()["attitude_noise"]["seed_offset"]
    h = int(hashlib.sha256(f"{seed}|{synthetic_id}".encode()).hexdigest()[:16], 16)
    rng = np.random.default_rng(h)
    styles, probs = zip(*c["style_probs"].items())
    style = str(rng.choice(styles, p=np.asarray(probs, float) / sum(probs)))
    shifts = {}
    for q in ALL_Q_IDS:
        if rng.random() < c["item_shift_prob"]:
            size = 2 if rng.random() < c["large_shift_share"] else 1
            shifts[q] = int(size if rng.random() < 0.5 else -size)
    return {"style": style, "item_shifts": shifts}


def enabled() -> bool:
    return bool(cfg().get("attitude_noise", {}).get("enabled", False))


def prompt_block(synthetic_id: str) -> str:
    p = plan(synthetic_id)
    lines = ["ANSWERING STYLE (how this person actually fills in surveys; apply it to the attitude items only):"]
    lines.append(f"- {STYLE_TEXT[p['style']]}" if STYLE_TEXT[p["style"]] else "- no particular answering style")
    if p["item_shifts"]:
        parts = [f"{q} {abs(v)} point{'s' if abs(v) > 1 else ''} {'higher' if v > 0 else 'lower'}" for q, v in p["item_shifts"].items()]
        lines.append("- momentary deviations (mood, how the sentence reads to them): compared with what their personality "
                     "alone suggests, answer " + "; ".join(parts) + " (stay within 1-5)")
    return "\n".join(lines)
