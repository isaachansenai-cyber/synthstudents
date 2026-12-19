"""Survey pre-test (marketing survey on the proposed tuition model): bank, pre-fill, prompt, answering style, validation.

The survey is fielded verbatim to the synthetic students (user choices 2026-12-19):
  * respondents: the 1,000 Run 3 Sample 1 profiles (archetypes A1-A6 excluded), one survey each, as written
  * profile questions (Block 1) whose answers the profile holds are pre-filled from the ledger and never asked
    (first-generation status, residency, campus, college and major, credits this year, graduation term); the model
    answers the rest (home state, second major, minor, funding mix, credits earned, fee avoidance), each flagged as
    model-generated, with hard checks against the profile where one exists (home state vs residency, credits earned
    vs class standing)
  * the persona states what the student pays now (2026-27 rates, net of institutional aid, before Pell)
  * Run 3 fidelity settings: card persona, 50/50 demographic test arm, G24 answering styles (applied to the survey's
    1-5 rating questions)
Skip logic follows the survey: questions that do not apply to a person are not shown (Q6 only to double majors, Q7
only to students with a minor, Q5's intended college only to exploratory students), and follow-ups (P_Q10b, S_Q4b)
are answered "" when their trigger answer says they do not apply.
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
from string import Template

import numpy as np

from canonical_schema import PROMPTS, ROOT, TRAITS, load_config
import prompt_builder as pb
import response_noise

BANK_PATH = ROOT / "data" / "survey" / "survey_bank.json"
TEMPLATE = "survey_v1.txt"
_BANK = None

COLLEGE_LABEL = {"CAS": "Arts and Science", "ENGR": "Engineering", "EEJ": "Education, Health, and Human Sciences",
                 "HSB": "School of Business", "QCANR": "Agriculture & Natural Resources"}
RESIDENCY_LABEL = {"Resident": "Utah resident", "Nonresident": "Nonresident", "WUE": "Western Undergraduate Exchange (WUE)"}
WUE_STATES = {"Alaska", "Arizona", "California", "Colorado", "Hawaii", "Idaho", "Montana", "Nevada", "New Mexico",
              "North Dakota", "Oregon", "South Dakota", "Washington", "Wyoming"}       # WICHE members other than Utah
CREDITS_EARNED_ALLOWED = {        # P_Q9a codes: 1=0, 2=1-15, 3=16-30, 4=31-45, 5=46-60, 6=61-75, 7=76-90, 8=91-105, 9=106-120, 10=121+
    ("Freshman", False): {2, 3}, ("Sophomore", False): {3, 4, 5}, ("Junior", False): {5},
    ("Junior", True): {6, 7}, ("Senior", True): {7, 8, 9, 10}, ("Senior", False): {5},
}
TERM_CODE = {"2027_SP": 1, "2027_FA": 2, "2028_SP": 3, "2028_FA": 4, "2029_SP": 7, "2029_FA": 8, "2030_SP": 9,
             "2030_FA": 10}      # codes 5 and 6 repeat Spring/Fall 2028 in the survey; the first occurrence is used
RATING_KEYS = (["S_Q1", "S_Q2", "S_Q3", "S_Q6", "S_Q7", "S_Q8"] + [f"S_Q10.{i}" for i in range(1, 5)] +
               [f"S_Q11.{i}" for i in range(1, 8)] + [f"S_Q13.{i}" for i in range(1, 6)])
TEXT_LIMITS = {"P_Q7": (2, 120), "P_Q10b": (10, 300), "S_Q4b": (10, 400), "S_Q14": (20, 500), "S_END": (0, 400)}


def bank() -> dict:
    global _BANK
    if _BANK is None:
        b = json.loads(BANK_PATH.read_text(encoding="utf-8"))
        _BANK = {"title": b["title"], "items": {e["id"]: e for e in b["items"]}, "order": [e["id"] for e in b["items"]]}
    return _BANK


def item(i: str) -> dict:
    return bank()["items"][i]


def code_of(i: str, label: str) -> int:
    hits = [o["code"] for o in item(i)["options"] if o["label"] == label]
    if not hits:
        raise KeyError(f"{i}: no option labelled {label!r}")
    return hits[0]


def label_of(i: str, code: int, where: str = "options") -> str:
    return next(o["label"] for o in item(i)[where] if o["code"] == code)


def college_codes() -> dict:
    return {lab: code_of("P_Q5", lab) for lab in COLLEGE_LABEL.values()}


# ------------------------------------------------------------------------------ who sees what
def applies(rec: dict) -> dict:
    ac = rec["academic_and_school_context"]
    return {"intended_college": ac["primary_college"] == "EXPL",
            "second_major": ac.get("program_structure") == "double_major",
            "minor": ac.get("program_structure") == "major_plus_minor"}


def prefill(rec: dict) -> dict:
    """Block 1 answers taken from the profile (never asked). Codes are the survey's own response codes."""
    ac, fin = rec["academic_and_school_context"], rec["financial_aid_and_billing"]
    fg = rec["audit_only_demographics"]["first_generation_status"]
    col = ac["primary_college"]
    term = ac["expected_graduation_term"]
    return {
        "P_Q1": code_of("P_Q1", "Yes" if fg == "yes" else "No"),
        "P_Q2": code_of("P_Q2", RESIDENCY_LABEL[fin["billed_residency"]]),
        "P_Q4": code_of("P_Q4", "Logan"),
        "P_Q5_college": college_codes()[COLLEGE_LABEL[col]] if col in COLLEGE_LABEL else None,   # EXPL: asked
        "P_Q5_major_profile": ac["major_field"],
        "P_Q6_has_double_major": ac.get("program_structure") == "double_major",
        "P_Q7_has_minor": ac.get("program_structure") == "major_plus_minor",
        "P_Q9b": ac["baseline_credits"] + 1,            # options 0..18 -> codes 1..19
        "P_Q9c": ac["baseline_credits"] + 1,            # "Spring 2026 (currently signed up)": the usual load is assumed
        "P_Q11": TERM_CODE.get(term, 11),               # 2031 and later -> "Spring 2031 or later"
    }


def pay_now(rec: dict) -> str:
    b = rec["financial_aid_and_billing"]["billing_deterministic"]
    return (f"- at your usual {b['baseline_credits']} credits, 2026-27 tuition + mandatory fees + any program differential, "
            f"minus your institutional aid, comes to {pb.usd(b['current_net_bill_baseline'])} per semester "
            "(before any Pell Grant)")


# ------------------------------------------------------------------------------ rendering
def _opts_inline(opts, codes=None) -> str:
    return "; ".join(f"{o['code']} = {o['label']}" for o in opts if codes is None or o["code"] in codes)


def _opts_lines(opts) -> str:
    return "\n".join(f"  {o['code']} = {o['label']}" for o in opts)


def render_question(i: str) -> str:
    """Each question is prefixed with its answer key ([P_Q3], [S_Q3]): both pages number their questions from Q1."""
    e = item(i)
    head = f"[{i}] " + e["stem"]
    if i == "P_Q6":
        groups = {}
        cols = set(college_codes().values())
        for o in e["options"]:
            if o["code"] in cols:
                groups[o["label"]] = []
            else:
                college, major = o["label"].split(" ~ ", 1)
                groups.setdefault(college, []).append(f"{o['code']} = {major}")
        body = "\n".join(f"  {c}: " + "; ".join(v) for c, v in groups.items())
        return f"{head}\nAnswer with the code of your second major:\n{body}"
    if e["type"] in ("single", "likert"):
        opts = e["options"]
        return f"{head}\n" + (f"Codes: {_opts_inline(opts)}" if len(opts) > 12 else _opts_lines(opts))
    if e["type"] == "constant_sum":
        rows = "\n".join(f"  {r['code']} = {r['label']}" for r in e["rows"])
        return f"{head}\n{rows}\n  (whole-number percents; the six must total 100)"
    if e["type"] == "grid":
        rows = "\n".join(f"  row {r['code']} = {r['label']}" for r in e["rows"])
        return f"{head}\n{rows}\n  columns: {_opts_inline(e['columns'])}"
    if e["type"] == "matrix" and i == "S_Q13":
        rows = "\n".join(f"  row {r['code']}: {r['label_low']} (1) ... (5) {r['label_high']}" for r in e["rows"])
        return f"{head}\n{rows}\n  scale: {_opts_inline(e['columns'])}"
    if e["type"] == "matrix":
        rows = "\n".join(f"  row {r['code']} = {r['label']}" for r in e["rows"])
        return f"{head}\n{rows}\n  scale for every row: {_opts_inline(e['columns'])}"
    return head      # text / info


def asked_profile_items(rec: dict) -> list[str]:
    a = applies(rec)
    ids = ["P_Q3"] + (["P_Q6"] if a["second_major"] else []) + (["P_Q7"] if a["minor"] else []) + \
          ["P_Q8", "P_Q9a", "P_Q10a", "P_Q10b"]
    return ids


def render_survey(rec: dict) -> str:
    a = applies(rec)
    parts = [bank()["title"], "", item("INTRO")["stem"], "", "--- Page 1 ---", item("P_INTRO")["stem"],
             "(Your answers to the other profile questions have already been filled in from your records. "
             "Answer the ones shown here.)"]
    if a["intended_college"]:
        e = item("P_Q5")
        parts += ["", "[P_Q5_college] " + e["stem"] + "\nYour major is recorded as undeclared. Select the college you intend to enter:\n" +
                  _opts_lines([o for o in e["options"] if o["code"] in set(college_codes().values())])]
    for i in asked_profile_items(rec):
        parts += ["", render_question(i)]
    parts += ["", "--- Page 2 ---", item("S_INTRO")["stem"]]
    for i in bank()["order"]:
        if item(i)["block"] == "survey" and i != "S_INTRO":
            parts += ["", render_question(i)]
    return "\n".join(parts)


def style_plan(sid: str) -> dict:
    """The person's G24 answering style (the same style as in Run 3) plus seeded drifts on the survey's rating rows."""
    c = load_config()["attitude_noise"]
    style = response_noise.plan(sid)["style"]
    seed = load_config()["seeds"]["profile_seed"] + c["seed_offset"]
    rng = np.random.default_rng(int(hashlib.sha256(f"{seed}|survey_v1|{sid}".encode()).hexdigest()[:16], 16))
    shifts = {}
    for k in RATING_KEYS:
        if rng.random() < c["item_shift_prob"]:
            size = 2 if rng.random() < c["large_shift_share"] else 1
            shifts[k] = int(size if rng.random() < 0.5 else -size)
    return {"style": style, "item_shifts": shifts}


def _key_text(k: str) -> str:
    q, _, row = k.partition(".")
    return f"{q} row {row}" if row else q


def style_block(sid: str) -> str:
    p = style_plan(sid)
    lines = ["ANSWERING STYLE (how this person actually fills in surveys; apply it to the 1-5 rating questions only: "
             "S_Q1-S_Q3, S_Q6-S_Q8, S_Q10, S_Q11 and S_Q13):"]
    t = response_noise.STYLE_TEXT[p["style"]]
    lines.append(f"- {t}" if t else "- no particular answering style")
    if p["item_shifts"]:
        lines.append("- momentary deviations (mood, how the sentence reads to them): compared with what this person would "
                     "otherwise answer, answer " + "; ".join(
                         f"{_key_text(k)} {abs(v)} point{'s' if abs(v) > 1 else ''} {'higher' if v > 0 else 'lower'}"
                         for k, v in p["item_shifts"].items()) + " (stay within 1-5)")
    return "\n".join(lines)


def expected_keys(rec: dict) -> list[str]:
    a = applies(rec)
    return (["synthetic_id"] + (["P_Q5_college"] if a["intended_college"] else []) + ["P_Q3"] +
            (["P_Q6"] if a["second_major"] else []) + (["P_Q7"] if a["minor"] else []) +
            ["P_Q8", "P_Q9a", "P_Q10a", "P_Q10b", "S_Q1", "S_Q2", "S_Q3", "S_Q4a", "S_Q4b", "S_Q5", "S_Q6", "S_Q7",
             "S_Q8", "S_Q9", "S_Q10", "S_Q11", "S_Q12", "S_Q13", "S_Q14", "S_END"])


def output_spec(rec: dict) -> str:
    a = applies(rec)
    rows = lambda i, scale: "{" + ", ".join(f'"{r["code"]}": <{scale}>' for r in item(i)["rows"]) + "}"
    lines = [f'  "synthetic_id": "{rec["synthetic_id"]}"']
    if a["intended_college"]:
        lines.append('  "P_Q5_college": <code of the college you intend to enter>')
    lines.append('  "P_Q3": <code>')
    if a["second_major"]:
        lines.append('  "P_Q6": <code of your second major>')
    if a["minor"]:
        lines.append('  "P_Q7": "<the name of your minor or certificate>"')
    lines += [
        '  "P_Q8": ' + rows("P_Q8", "percent") + "   (whole numbers, total 100)",
        '  "P_Q9a": <code>',
        '  "P_Q10a": <code>',
        '  "P_Q10b": "<the class and the fee, 10-300 characters; \\"\\" if P_Q10a is 12 (0 times)>"',
        '  "S_Q1": <1-5>', '  "S_Q2": <1-5>', '  "S_Q3": <1-5>',
        '  "S_Q4a": <1, 2 or 3>',
        '  "S_Q4b": "<your explanation, 10-400 characters; \\"\\" if S_Q4a is 2>"',
        '  "S_Q5": {"1": <column code under the current plan>, "2": <column code under the proposal>}',
        '  "S_Q6": <1-5>', '  "S_Q7": <1-5>', '  "S_Q8": <1-5>',
        '  "S_Q9": <1 or 2>',
        '  "S_Q10": ' + rows("S_Q10", "1-5"),
        '  "S_Q11": ' + rows("S_Q11", "1-5"),
        '  "S_Q12": ' + rows("S_Q12", "1-3"),
        '  "S_Q13": ' + rows("S_Q13", "1-5"),
        '  "S_Q14": "<your answer in your own words, 20-500 characters>"',
        '  "S_END": "<anything else you want to share, up to 400 characters; \\"\\" if nothing>"',
    ]
    return "{\n" + ",\n".join(lines) + "\n}"


def build_messages(rec: dict, noise: bool = True, fmt: str | None = None) -> tuple[list[dict], str]:
    fmt = fmt or pb.prompt_format()
    keep_demo = rec.get("conditioning_arm") == "demographic_conditioned"
    r = copy.deepcopy(rec) if keep_demo else pb.strip_demographics(rec)
    sys_t, user_t = (PROMPTS / TEMPLATE).read_text(encoding="utf-8").split("USER:\n")
    sys_t = sys_t.replace("SYSTEM:\n", "", 1)
    system = Template(sys_t).substitute(persona_heading=pb.PERSONA_HEADING[fmt], persona=pb.RENDER[fmt](r),
                                        pay_now=pay_now(r)).rstrip("\n")
    user = Template(user_t).substitute(survey=render_survey(r), answering_style=("\n" + style_block(r["synthetic_id"]) + "\n")
                                       if noise else "", output_spec=output_spec(r)).rstrip("\n")
    return [{"role": "system", "content": system}, {"role": "user", "content": user}], system + "\n" + user


# ------------------------------------------------------------------------------ validation
def _int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _codes(i: str, where: str = "options") -> set:
    return {o["code"] for o in item(i)[where]}


def validate(text: str, rec: dict):
    """Returns (answer, errors). Errors are (type, message) pairs; the message is fed back to the model on a re-ask."""
    try:
        obj = json.loads(text)
    except (TypeError, json.JSONDecodeError) as e:
        return None, [("parse_error", f"not valid JSON: {e}")]
    if not isinstance(obj, dict):
        return None, [("parse_error", "return one JSON object")]
    want = expected_keys(rec)
    if set(obj) != set(want):
        miss, extra = sorted(set(want) - set(obj)), sorted(set(obj) - set(want))
        return None, [("parse_error", f"keys must be exactly: {', '.join(want)}"
                       + (f" (missing {miss})" if miss else "") + (f" (unexpected {extra})" if extra else ""))]
    e, ac, fin = [], rec["academic_and_school_context"], rec["financial_aid_and_billing"]
    add = lambda m: e.append(("parse_error", m))
    if obj["synthetic_id"] != rec["synthetic_id"]:
        add(f"synthetic_id must be {rec['synthetic_id']}")

    def code(k, allowed):
        if not _int(obj[k]) or obj[k] not in allowed:
            add(f"{k} must be one of the listed codes ({', '.join(map(str, sorted(allowed)))})")
            return False
        return True

    def text_ok(k, need: bool | None = None):
        v = obj[k]
        lo, hi = TEXT_LIMITS[k]
        if not isinstance(v, str):
            add(f"{k} must be a string")
            return
        if need is False and v.strip():
            add(f'{k} must be "" here (the question does not apply)')
        elif need is not False and not lo <= len(v.strip()) <= hi:
            add(f"{k} must be {lo}-{hi} characters")

    def rows(k, n, allowed):
        v = obj[k]
        keys = [str(i) for i in range(1, n + 1)]
        if not isinstance(v, dict) or sorted(v) != sorted(keys):
            add(f'{k} must be an object with keys {", ".join(keys)}')
            return
        for rk in keys:
            if not _int(v[rk]) or v[rk] not in allowed:
                add(f"{k} row {rk} must be one of {sorted(allowed)}")

    # profile items asked of the model, checked against the profile where it has a fact
    if "P_Q5_college" in obj:
        code("P_Q5_college", set(college_codes().values()))
    if code("P_Q3", _codes("P_Q3")):
        home = label_of("P_Q3", obj["P_Q3"])
        res = fin["billed_residency"]
        if res in ("Nonresident", "WUE") and home == "Utah":
            add(f"P_Q3: a {res} student is not from Utah")
        if res == "WUE" and home not in WUE_STATES:
            add("P_Q3: a WUE student comes from a western WUE state other than Utah")
    if "P_Q6" in obj:
        code("P_Q6", _codes("P_Q6") - set(college_codes().values()))
    if "P_Q7" in obj:
        text_ok("P_Q7", True)
    v = obj["P_Q8"]
    if not isinstance(v, dict) or sorted(v) != [str(i) for i in range(1, 7)]:
        add('P_Q8 must be an object with keys "1"-"6"')
    elif not all(_int(x) and 0 <= x <= 100 for x in v.values()) or sum(v.values()) != 100:
        add("P_Q8 must be six whole-number percents (0-100) that total exactly 100")
    allowed = CREDITS_EARNED_ALLOWED.get((ac["class_standing"], bool(ac.get("completed_credits_over_60"))), set(range(1, 11)))
    if code("P_Q9a", _codes("P_Q9a")) and obj["P_Q9a"] not in allowed:
        add(f"P_Q9a must fit your class standing ({ac['class_standing'].lower()}): one of codes {sorted(allowed)}")
    if code("P_Q10a", _codes("P_Q10a")):
        text_ok("P_Q10b", obj["P_Q10a"] != code_of("P_Q10a", "0 times"))
    # survey block
    for k in ("S_Q1", "S_Q2", "S_Q3", "S_Q6", "S_Q7", "S_Q8"):
        code(k, set(range(1, 6)))
    if code("S_Q4a", _codes("S_Q4a")):
        text_ok("S_Q4b", obj["S_Q4a"] != code_of("S_Q4a", "No, it would not change it"))
    v = obj["S_Q5"]
    if not isinstance(v, dict) or sorted(v) != ["1", "2"] or not all(_int(x) and x in _codes("S_Q5", "columns") for x in v.values()):
        add(f'S_Q5 must be {{"1": code, "2": code}} with column codes {sorted(_codes("S_Q5", "columns"))}')
    code("S_Q9", _codes("S_Q9"))
    rows("S_Q10", 4, set(range(1, 6)))
    rows("S_Q11", 7, set(range(1, 6)))
    rows("S_Q12", 5, {1, 2, 3})
    rows("S_Q13", 5, set(range(1, 6)))
    text_ok("S_Q14", True)
    text_ok("S_END", None)
    return (None if e else obj), e


# ------------------------------------------------------------------------------ respondents
def persons(ledger_recs: list[dict]) -> list[dict]:
    """One record per Sample 1 person (the persona and current bill do not depend on the rule; Current_Schedule is
    used). Archetypes are billing oracles, not respondents."""
    by = {r["synthetic_id"]: r for r in ledger_recs
          if r["simulation_config"]["policy_model"] == "Current_Schedule" and r["synthetic_id"].startswith("S1_")}
    return [by[k] for k in sorted(by)]


def drift_selection(recs: list[dict], per_college: int = 2) -> list[dict]:
    """The 12 drift-check respondents: per college, one per conditioning arm, each the profile whose trait-level mix
    is closest to the population's (the same rule as the Run 3 micro test, ties by id)."""
    lv = lambda r: [r["latent_traits"][t] for t in TRAITS]
    pop = {k: sum(lv(r).count(k) for r in recs) / len(recs) for k in ("HIGH", "LOW")}
    dist = lambda r: sum(abs(lv(r).count(k) - pop[k]) for k in pop)
    arms = ["full_conditioned", "demographic_conditioned"]
    out = []
    for col in ["CAS", "QCANR", "HSB", "ENGR", "EEJ", "EXPL"]:
        for arm in arms[:per_college]:
            pool = [r for r in recs if r["academic_and_school_context"]["primary_college"] == col and r["conditioning_arm"] == arm]
            out.append(min(pool, key=lambda r: (dist(r), r["synthetic_id"])))
    return out


def answer_rows(obj: dict) -> dict:
    """Flatten one answer into survey-coded columns (matrix rows as S_Q10.1 etc.)."""
    flat = {}
    for k, v in obj.items():
        if isinstance(v, dict):
            for rk, x in v.items():
                flat[f"{k}.{rk}"] = x
        else:
            flat[k] = v
    return flat


def straightlined(obj: dict) -> bool:
    f = answer_rows(obj)
    vals = [f[k] for k in RATING_KEYS]
    return len(set(vals)) == 1


LEAK_EXEMPT = ["Asian Studies"]      # a survey major option (P_Q6), not a demographic attribute
