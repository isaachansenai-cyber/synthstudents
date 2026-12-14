"""v5.4 — holdout profiles for the prompt-format bake-off.

The bake-off must not reuse the 1,000 main profiles (choosing a format on the people later analysed would tune the
prompt to them). This draws fidelity.holdout_n_per_college profiles per college with seeds offset by
fidelity.holdout_seed_offset, using exactly the same trait, profile, Pell, field-of-study and billing code as the main
sample. Holdout profiles are all full_conditioned (no demographics in the prompt) and their ids carry an H
(S1_CAS_H001), so they can never collide with the main roster.
Writes data/holdout/profiles.jsonl and data/holdout/scenario_ledgers.jsonl (paired Current / Model A records).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

import billing_engine
import build_profiles as bp
from canonical_schema import ROOT, TRAITS, atomic_write_jsonl, frozen, load_config, read_csv_safe
from generate_traits import S1_SHIFT, level

HOLDOUT = ROOT / "data" / "holdout"


def main() -> None:
    cfg = load_config()
    fid = cfg["fidelity"]
    off, n = int(fid["holdout_seed_offset"]), int(fid["holdout_n_per_college"])
    cols = cfg["sampling"]["sample1_colleges"]
    ids = [(f"S1_{c}_H{i:03d}", c) for c in cols for i in range(1, n + 1)]
    corr = read_csv_safe(frozen("trait_correlation")).set_index("trait")[TRAITS].values
    z = np.random.default_rng(cfg["seeds"]["trait_seed"] + off).multivariate_normal(np.zeros(len(TRAITS)), corr, size=len(ids))
    traits = pd.DataFrame(ids, columns=["synthetic_id", "stratum"])
    for j, t in enumerate(TRAITS):
        traits[f"z_{t}"] = z[:, j] + S1_SHIFT.get(t, 0.0)
        traits[t] = traits[f"z_{t}"].map(level)

    rng = np.random.default_rng(cfg["seeds"]["profile_seed"] + off)
    pr = bp.Priors()
    aw = read_csv_safe(frozen("aid_awards"))
    awards = {r.award_id: {k: bp.clean(v) for k, v in r.items()} for _, r in aw.iterrows()}
    awards["NR_NONE"] = {"aid_type": "no_gift_aid", "covers": "tuition", "offer_certainty_type": "one_year_conditional",
                         "provenance": "empirically_verified"}
    profiles = []
    for _, row in traits.iterrows():
        p = bp.s1_profile(rng, pr, awards, row.synthetic_id, row.stratum, row, cfg)
        p["latent_traits"] = bp.traits_block(row)
        p["audit_only_demographics"] = bp.demographics(rng, pr)
        p["data_provenance_tag"] = "scenario_assumed"   # holdout status is carried by the H in the id
        profiles.append(p)
    hcfg = {**cfg, "seeds": {**cfg["seeds"], "profile_seed": cfg["seeds"]["profile_seed"] + off}}
    bp.assign_pell(profiles, hcfg)
    bp.assign_major_fields(profiles, pr, hcfg)
    for p in profiles:
        p["conditioning_arm"] = "full_conditioned"
    recs = [billing_engine.ledger_record(p, m, f) for (m, f) in billing_engine.scenario_runs(False) for p in profiles]
    recs.sort(key=lambda r: (r["synthetic_id"], r["simulation_config"]["scenario_id"]))
    atomic_write_jsonl(profiles, HOLDOUT / "profiles.jsonl")
    atomic_write_jsonl(recs, HOLDOUT / "scenario_ledgers.jsonl")
    lv = traits[TRAITS].apply(lambda s: s.value_counts(normalize=True)).T.round(2)
    print(f"holdout profiles {len(profiles)}, ledger records {len(recs)} -> {HOLDOUT.relative_to(ROOT)}")
    print(lv)


if __name__ == "__main__":
    main()
