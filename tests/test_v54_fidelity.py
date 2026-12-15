"""v5.4 fidelity design (Argyle et al. 2023 + pitfall audit): demographic arm, persona formats, counterbalancing,
neutral labels, anti-circularity wording, replicate selection and holdout profiles."""
import collections
import json
import re
from types import SimpleNamespace

import pytest

import design
from canonical_schema import BILLING, ROOT, frozen, load_config, read_csv_safe, read_jsonl
from gates import _LEAK
from prompt_builder import FORMATS, build_messages
from question_bank import MAX_SHARED_WORDS, anchor_overlap


@pytest.fixture(scope="module")
def recs():
    return read_jsonl(BILLING / "scenario_ledgers.jsonl")


@pytest.fixture(scope="module")
def profiles():
    return read_jsonl(ROOT / "data" / "profiles" / "profiles.jsonl")


def test_demographic_arm_is_half_and_college_stratified(profiles):
    s1 = [p for p in profiles if p["synthetic_id"].startswith("S1_")]
    arms = collections.Counter(p["conditioning_arm"] for p in s1)
    assert arms == {"full_conditioned": 500, "demographic_conditioned": 500}
    by = collections.Counter((p["academic_and_school_context"]["primary_college"], p["conditioning_arm"]) for p in s1)
    for col in {c for c, _ in by}:
        assert abs(by[(col, "full_conditioned")] - by[(col, "demographic_conditioned")]) <= 1, col
    assert all(p["conditioning_arm"] == "full_conditioned" for p in profiles if p["synthetic_id"].startswith("A"))


def test_major_field_comes_from_cds_j1(profiles):
    sup = read_csv_safe(frozen("supplement_priors"))
    fields = set(sup[sup.variable == "major_field"].category)
    assert all(p["academic_and_school_context"]["major_field"] in fields for p in profiles)
    caine = [p for p in profiles if p["academic_and_school_context"].get("differential_program") == "Caine School of the Arts"]
    assert caine and all(p["academic_and_school_context"]["major_field"] == "visual and performing arts" for p in caine)


@pytest.mark.parametrize("fmt", FORMATS)
def test_demographics_only_in_demographic_arm(recs, fmt):
    seen = collections.Counter()
    for r in recs[:400]:
        _, full = build_messages(r, fmt=fmt)
        has = bool(_LEAK.search(full))
        seen[(r["conditioning_arm"], has)] += 1
        if r["conditioning_arm"] == "full_conditioned":
            assert not has, (r["simulation_config"]["scenario_id"], _LEAK.findall(full))
        else:
            assert re.search(r"\bwom[ae]n\b|\bman\b", full), r["simulation_config"]["scenario_id"]
    assert seen[("demographic_conditioned", True)] > 0 and seen[("full_conditioned", False)] > 0


def test_persona_in_system_questions_in_user(recs):
    for fmt in FORMATS:
        m, _ = build_messages(recs[0], fmt=fmt)
        assert [x["role"] for x in m] == ["system", "user"]
        assert "Registration week" in m[0]["content"] and "Registration week" not in m[1]["content"]
        assert "ATTITUDE ITEMS" in m[1]["content"] and "ATTITUDE ITEMS" not in m[0]["content"]


def test_formats_carry_the_same_facts(recs):
    r = next(x for x in recs if x["synthetic_id"].startswith("S1_") and x["household_financing"]["emergency_buffer_usd"] > 0)
    money = lambda s: set(re.findall(r"\$[\d,]+\.\d\d", s))
    sys_msgs = {f: build_messages(r, fmt=f)[0][0]["content"] for f in FORMATS}
    users = {f: build_messages(r, fmt=f)[0][1]["content"] for f in FORMATS}
    assert money(sys_msgs["card"]) == money(sys_msgs["backstory"]) == money(sys_msgs["interview"])
    assert users["card"] == users["backstory"] == users["interview"]


def test_design_is_identical_across_policy_arms(recs):
    by = collections.defaultdict(list)
    for r in recs[:200]:
        by[r["synthetic_id"]].append(r)
    for sid, pair in by.items():
        users = [build_messages(r)[0][1]["content"] for r in pair]
        orders = [re.findall(r"^(q_\d+)\. ", u, re.M) for u in users]
        assert orders[0] == orders[1] and sorted(orders[0], key=lambda q: int(q[2:])) == [f"q_{i}" for i in range(1, 16)]
        opts = [re.findall(r"^- ((?:USU|XFER|STOP)\w*):", u, re.M) for u in users]
        assert opts[0] == opts[1] and opts[0][-1] == "STOPOUT"


def test_counterbalancing_is_roughly_balanced(profiles):
    sids = [p["synthetic_id"] for p in profiles if p["synthetic_id"].startswith("S1_")]
    blocks = collections.Counter(design.plan(s)["block_order"] for s in sids)
    assert 0.44 < blocks["attitudes_first"] / len(sids) < 0.56
    first_item = collections.Counter(design.plan(s)["item_order"][0] for s in sids)
    assert len(first_item) == 15 and max(first_item.values()) < 110
    first_label = collections.Counter(design.plan(s)["rule_labels"]["Rule_1"] for s in sids)
    assert len(first_label) == 2 and min(first_label.values()) > 440          # two published plans


def test_no_status_quo_or_anchor_cues(recs):
    for r in recs[:50]:
        _, full = build_messages(r)
        assert "proposed" not in full.lower()
        assert "119.78" not in full
        assert not re.search(r"Current_Schedule|Model_[AB]|current schedule", full), r["synthetic_id"]
        for rule in ("hesitate to switch schools", "4-5 if it fits them", "Penalize conditional"):
            assert rule not in full


def test_neutral_label_round_trip():
    from models import validate_response
    rec = read_jsonl(BILLING / "scenario_ledgers.jsonl")[0]
    labels = design.label_to_model(rec["synthetic_id"])
    assert sorted(labels) == ["Rule_1", "Rule_2"] and sorted(labels.values()) == sorted(design.POLICY_MODELS)
    assert design.model_to_label(rec["synthetic_id"])[labels["Rule_2"]] == "Rule_2"
    bad = json.dumps({"decision_block": {"preferred_model": "Current_Schedule"}})
    _, errs = validate_response(bad, rec)
    assert errs and "Rule_1" in errs[0][1]


def test_anchors_describe_behavior_without_item_wording():
    a = read_csv_safe(frozen("trait_anchors"))
    q = read_csv_safe(frozen("question_bank"))
    for _, r in a.iterrows():
        for col in ("anchor", "anchor_first_person"):
            assert not re.search(r"debt|avers|certain|fair|efficien|stress|worr|anxi|predict", r[col], re.I), (r.trait, r.level)
            ov = anchor_overlap(r[col], list(q.loc[q.construct == r.trait, "item_text"]))
            assert len(ov["shared_words"]) <= MAX_SHARED_WORDS and not ov["shared_bigrams"], (r.trait, r.level, ov)


def test_items_have_no_implied_baseline():
    q = read_csv_safe(frozen("question_bank")).set_index("q_id").item_text
    assert "drop or skip a minor" in q["q_14"] and "a lot of time weighing" in q["q_15"]
    assert not q.str.contains(r"\b(?:more|less) likely\b|\bspend more\b", regex=True).any()


def test_replicate_selection(recs):
    from generate import replicate_selection
    cfg = load_config()
    sel = replicate_selection(recs, cfg)
    sids = {r["synthetic_id"] for r in sel}
    assert len(sids) == cfg["fidelity"]["replicate_n_profiles"] and len(sel) == 2 * len(sids)
    arms = collections.Counter(r["conditioning_arm"] for r in sel if "Current" in r["simulation_config"]["scenario_id"])
    assert arms == {"full_conditioned": 100, "demographic_conditioned": 100}
    assert sel == replicate_selection(recs, cfg)        # deterministic
    assert cfg["fidelity"]["replicate_seed"] != cfg["llm"]["seed"]


def test_holdout_is_disjoint_and_valid(recs):
    hold = read_jsonl(ROOT / "data" / "holdout" / "scenario_ledgers.jsonl")
    cfg = load_config()
    assert len(hold) == 2 * 6 * cfg["fidelity"]["holdout_n_per_college"]
    assert not {r["synthetic_id"] for r in hold} & {r["synthetic_id"] for r in recs}
    assert all("_H" in r["synthetic_id"] and r["conditioning_arm"] == "full_conditioned" for r in hold)
    for r in hold[:6]:
        build_messages(r, fmt="interview")


def test_processing_order_keeps_pairs_adjacent(recs):
    from generate import processing_order
    out = processing_order(recs, load_config())
    assert len(out) == len(recs)
    assert all(out[i]["synthetic_id"] == out[i + 1]["synthetic_id"] for i in range(0, len(out), 2))
    firsts = [r["synthetic_id"] for r in out[::2]]
    assert firsts != sorted(firsts) and len(set(firsts)) == len(firsts)


def test_fidelity_metrics_basics():
    import numpy as np
    import pandas as pd
    import fidelity_metrics as fm
    from canonical_schema import ALL_Q_IDS
    assert fm.entropy(pd.Series(["a"] * 5)) == 0.0 and abs(fm.entropy(pd.Series(["a", "b"])) - 1.0) < 1e-9
    rng = np.random.default_rng(0)
    base = rng.integers(1, 6, size=(40, 1))
    df = pd.DataFrame(np.repeat(base, 15, axis=1), columns=ALL_Q_IDS)
    df["chosen_option_id"], df["preferred_model"], df["binding_constraint"] = "USU_BASELINE", "Current_Schedule", "academic_timing"
    s = fm.spread(df)
    assert s["decision_entropy_bits"] == 0.0 and s["within_person_sd"] == 0.0
    a = df.assign(scenario_id=range(40))
    assert fm.agreement(a, a, "self")["item_exact_agreement"] == 1.0


def test_bakeoff_selection_rule():
    from format_bakeoff import select
    common = dict(holdout_completed=120, holdout_selected=120, reverse_polarity_all_negative=True, alpha_min=0.7,
                  alpha_max=0.9, within_person_sd=1.0, p1_entropy_bits=1.0, mean_total_tokens=5000)
    rows = [dict(format="card", micro_ALL_PASS=True, micro_failed_gates="", first_try_rate=0.95, mean_item_sd=1.0,
                 decision_entropy_bits=1.0, **common),
            dict(format="backstory", micro_ALL_PASS=True, micro_failed_gates="", first_try_rate=0.95, mean_item_sd=1.3,
                 decision_entropy_bits=1.2, **common),
            dict(format="interview", micro_ALL_PASS=False, micro_failed_gates="3_reverse_polarity", first_try_rate=0.99,
                 mean_item_sd=2.0, decision_entropy_bits=2.0, **common)]
    out = select(rows)
    assert out["winner"] == "backstory" and out["eligible"] == ["card", "backstory"]
    assert "interview" in out["ineligible_reasons"]


def test_resume_guard_refuses_mixed_prompt_versions(tmp_path):
    """A folder with answers from another prompt/config version must not be resumed (stale micro answers would
    otherwise 'pass' the gate without a single new call)."""
    from generate import check_resume, design_fingerprint
    cfg = load_config()
    ledger = BILLING / "scenario_ledgers.jsonl"
    v = {"anchors_file": None, "rule_tag": False}
    fp = design_fingerprint(cfg, "card", True, 42, v, ledger)
    assert fp == design_fingerprint(cfg, "card", True, 42, v, ledger)
    assert fp != design_fingerprint(cfg, "backstory", True, 42, v, ledger)
    assert fp != design_fingerprint(cfg, "card", False, 42, v, ledger)
    assert fp != design_fingerprint(cfg, "card", True, 43, v, ledger)
    alt = dict(cfg, attitude_noise=dict(cfg["attitude_noise"], item_shift_prob=0.2))
    assert fp != design_fingerprint(alt, "card", True, 42, v, ledger)
    check_resume(tmp_path, fp)                                    # empty folder: fine
    (tmp_path / "responses_raw.jsonl").write_text('{"scenario_id": "x"}\n', encoding="utf-8")
    with pytest.raises(SystemExit):
        check_resume(tmp_path, fp)                                # answers but no recorded fingerprint
    (tmp_path / "run_manifest.json").write_text(json.dumps({"design_fingerprint": "other"}), encoding="utf-8")
    with pytest.raises(SystemExit):
        check_resume(tmp_path, fp)
    check_resume(tmp_path, fp, allow_mixed=True)
    (tmp_path / "run_manifest.json").write_text(json.dumps({"design_fingerprint": fp}), encoding="utf-8")
    check_resume(tmp_path, fp)                                    # same version: resume allowed


def test_system_static_matches_rendered_prompt_start():
    """export_workbook checks each logged prompt starts with system_static(); escaped "$$" must be unescaped."""
    from prompt_builder import system_static
    s = system_static()
    assert "$$" not in s and "$0 ceiling" in s


def _holdout_pairs():
    import json
    by = {}
    for line in open(ROOT / "data" / "holdout" / "scenario_ledgers.jsonl", encoding="utf-8"):
        r = json.loads(line)
        by.setdefault(r["synthetic_id"], {})[r["simulation_config"]["policy_model"]] = r
    return by


def test_hypothesis_variants_leave_production_prompt_unchanged():
    import prompt_builder as pb
    r = next(iter(_holdout_pairs().values()))["Current_Schedule"]
    pb.set_hypothesis(None)
    base = pb.build_messages(r)[1]
    for h in pb.HYPOTHESES:
        pb.set_hypothesis(h)
        try:
            assert pb.build_messages(r)[1] != base
        finally:
            pb.set_hypothesis(None)
    assert pb.build_messages(r)[1] == base


def test_h1_status_quo_is_never_uncovered_and_h3_bills_match_both_arms():
    import prompt_builder as pb
    for d in _holdout_pairs().values():
        cur, a = d["Current_Schedule"], d["Model_A_Per_Credit"]
        base = next(o for o in cur["decision_options"] if o["option_id"] == "USU_BASELINE")
        assert pb.h1_uncovered(cur, base) == 0.0
        bc, ba = pb.p1_bills(cur), pb.p1_bills(a)
        assert bc == ba
        for rec, model in ((cur, "Current_Schedule"), (a, "Model_A_Per_Credit")):
            assert abs(bc[model] - rec["financial_aid_and_billing"]["billing_deterministic"]["active_net_bill_baseline"]) < 0.005


def test_budget_line_only_under_h1_and_p1_lists_both_bills_and_p1_separate_has_no_bill():
    import billing_engine
    import prompt_builder as pb
    pair = next(iter(_holdout_pairs().values()))
    r = pair["Model_A_Per_Credit"]
    try:
        for fmt in pb.FORMATS:
            full = pb.build_messages(r, fmt=fmt)[1]
            assert "2026-27 bill now" not in full and "beyond what you pay now" not in full   # production: budget fix off
        pb.set_hypothesis("h1_budget")
        assert all("2026-27 bill now" in pb.build_messages(r, fmt=f)[1] for f in pb.FORMATS)
    finally:
        pb.set_hypothesis(None)
    # P1 in the bill prompt lists the person's own net bill under BOTH plans, identical whichever plan is in effect
    blocks = {m: pb.p1_block(rec) for m, rec in pair.items()}
    assert blocks["Current_Schedule"] == blocks["Model_A_Per_Credit"]
    for m in pb.P1_DESC:
        assert pb.usd(billing_engine.s1_billing(r, m)["active_net_bill_baseline"]) in blocks[m]
    assert set(pb.P1_DESC) == {"Current_Schedule", "Model_A_Per_Credit"} and "Model_B" not in blocks[m]
    msgs, full = pb.build_p1_messages(r)
    assert "Rule_1" in full and "Rule_2" in full and "Rule_3" not in full
    assert "OPTIONS" not in full and "PRICE AND OFFER CARD" not in full and "net bill" not in full
    assert "$" not in msgs[1]["content"]                     # the question part quotes no price at all
    assert "effective_delta" not in full and "rule in effect" not in full.lower()
    assert pb.build_p1_messages(r)[1] == pb.build_p1_messages(pair["Current_Schedule"])[1]


def test_bill_at_matches_ledger_bills():
    import billing_engine
    for pair in list(_holdout_pairs().values())[:20]:
        for m, r in pair.items():
            b = r["financial_aid_and_billing"]["billing_deterministic"]
            assert billing_engine.bill_at(r, m, b["baseline_credits"])["net_usd"] == b["active_net_bill_baseline"]
            assert billing_engine.bill_at(r, m, 12)["net_usd"] == b["scenario_12cr_net_price"]
            assert billing_engine.bill_at(r, m, 0) == {"sticker_usd": 0.0, "net_usd": 0.0}
            assert billing_engine.bill_at(r, m, 15)["sticker_usd"] >= billing_engine.bill_at(r, m, 15)["net_usd"]


def test_p1_separate_validator():
    import json
    import design
    from p1_separate import validate_p1
    sid = "S1_CAS_H002"
    lab = next(iter(design.label_to_model(sid)))
    ok, errs = validate_p1(json.dumps({"synthetic_id": sid, "reasoning": "x" * 30, "preferred_model": lab}), sid)
    assert ok and not errs
    _, errs = validate_p1(json.dumps({"synthetic_id": sid, "reasoning": "x" * 30, "preferred_model": "Model_A_Per_Credit"}), sid)
    assert errs
