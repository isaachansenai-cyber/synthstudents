"""Export the full run's raw responses and prompt logs to one Excel workbook (outputs/gpt4/full_run_workbook.xlsx).

The 2,012 logged prompts (undergraduates only) are mostly repeated instructions. To keep the workbook small, every
prompt is stored as a shared template plus the parts that differ per scenario:

  * Prompt_Template: one row per piece, in order. A piece is either literal shared text or the name of
    a variable column in Prompts.
  * Prompts: one row per scenario with only the varying text (one column per variable), plus a full_prompt column
    whose Excel formula rebuilds the exact prompt by joining the pieces.

How the template is derived (no hand-written placeholders, so it stays exact if the prompt files change):
  1. The prompt is the system message, a newline, then the user message (as generate.py logs it).
  2. The user message is split into sections at its "=== ... ===" header lines.
  3. Per sample, a section identical in every prompt is shared text. In a section whose line count is the same in
     every prompt, each run of differing lines becomes one variable; otherwise the lines between the common leading
     and trailing lines become one variable. Characters shared by every value at the start or end of a variable move
     into the template.
The script rebuilds every prompt from the saved workbook and checks it against the log and the response's
prompt_sha256; it exits non-zero on any mismatch.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from collections import OrderedDict
from pathlib import Path

import pandas as pd
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter

from canonical_schema import ALL_Q_IDS, ROOT, read_jsonl
from prompt_builder import system_static

HEADER = re.compile(r"^=== .* ===$")
SAMPLES = {"sample1_continuing_ug": "S1"}   # undergraduates (Sample 1) only


SECTION_NAMES = [("who you are", "who_you_are"), ("fall 2027 price and offer card", "price_card"), ("your options", "options"),
                 ("decision questions", "decision_questions"), ("attitude items", "attitude_items"),
                 ("final question", "final_question_p1"), ("output", "output_spec")]


def slug(header: str) -> str:
    h = header.strip("= ").lower()
    for key, name in SECTION_NAMES:
        if h.startswith(key):
            return name
    s = re.sub(r"[^a-z0-9]+", "_", h).strip("_")
    return s[:28].rstrip("_")


def sections(user: str) -> list[tuple[str, str]]:
    """[(name, text)] with each header line kept at the start of its section; text before the first header = 'intro'."""
    out, name, buf = [], "intro", []
    for line in user.split("\n"):
        if HEADER.match(line):
            if buf or out:   # v5.4: the text after the rules starts with a header, so there is no intro to keep
                out.append((name, "\n".join(buf)))
            name, buf = slug(line), []
        buf.append(line)
    out.append((name, "\n".join(buf)))
    return out


def common_prefix(strs):
    p = os.path.commonprefix(strs)
    return p


def common_suffix(strs):
    return os.path.commonprefix([s[::-1] for s in strs])[::-1]


def trim(values: list[str]) -> tuple[str, list[str], str]:
    """Split each value into shared prefix + varying middle + shared suffix (non-overlapping)."""
    pre = common_prefix(values)
    pre = pre[: max(pre.rfind(" "), pre.rfind("\n")) + 1]  # end the shared text at a word boundary
    rest = [v[len(pre):] for v in values]
    suf = common_suffix(rest)
    cut = min([i for i in (suf.find(" "), suf.find("\n")) if i >= 0], default=len(suf))
    suf = suf[cut:]  # start the shared text at a word boundary
    mids = [r[: len(r) - len(suf)] if suf else r for r in rest]
    return pre, mids, suf


def template_tag(tag: str, names: tuple[str, ...]) -> str:
    """Name a template by sample and block order (attitude items before or after the decision questions)."""
    if "attitude_items" in names and "decision_questions" in names:
        first = "attitudes_first" if names.index("attitude_items") < names.index("decision_questions") else "decisions_first"
        return f"{tag}_{first}"
    return f"{tag}_" + "-".join(n for n in names if n != "intro")


def build_template(prompts: dict[str, str], tag: str):
    """prompts: scenario_id -> user text for one sample. Returns (pieces, {scenario_id: {var: value}})."""
    ids = list(prompts)
    secs = {i: sections(prompts[i]) for i in ids}
    names = [n for n, _ in secs[ids[0]]]
    if any([n for n, _ in secs[i]] != names for i in ids):
        raise SystemExit(f"{tag}: section order differs between prompts; cannot build one template")
    pieces: list[tuple[str, str, str]] = []  # (segment, kind 'text'|'var', text or var name)
    values = {i: OrderedDict() for i in ids}

    def text(seg, s):
        if s:
            if pieces and pieces[-1][0] == seg and pieces[-1][1] == "text":
                pieces[-1] = (seg, "text", pieces[-1][2] + s)
            else:
                pieces.append((seg, "text", s))

    def var(seg, name, vals: dict[str, str]):
        pre, mids, suf = trim(list(vals.values()))
        text(seg, pre)
        pieces.append((seg, "var", name))
        for i, m in zip(vals, mids):
            values[i][name] = m
        text(seg, suf)

    for k, name in enumerate(names):
        seg_txt = {i: secs[i][k][1] for i in ids}
        sep = "\n" if k > 0 else ""
        text(name, sep)
        if len(set(seg_txt.values())) == 1:
            text(name, seg_txt[ids[0]])
            continue
        lines = {i: seg_txt[i].split("\n") for i in ids}
        n = {len(v) for v in lines.values()}
        if len(n) == 1:  # same shape: one variable per run of differing lines
            L = n.pop()
            varying = [len({lines[i][j] for i in ids}) > 1 for j in range(L)]
            j, run_no, out_lines = 0, 0, []
            while j < L:
                if not varying[j]:
                    text(name, (("\n" if j else "") + lines[ids[0]][j]))
                    j += 1
                    continue
                k2 = j
                while k2 < L and varying[k2]:
                    k2 += 1
                run_no += 1
                text(name, "\n" if j else "")
                var(name, f"{name}_{run_no}", {i: "\n".join(lines[i][j:k2]) for i in ids})
                j = k2
            total_runs = run_no
            if total_runs == 1:  # rename the single run to the plain section name
                for p_i, p in enumerate(pieces):
                    if p == (name, "var", f"{name}_1"):
                        pieces[p_i] = (name, "var", name)
                for i in ids:
                    values[i] = OrderedDict((name if kk == f"{name}_1" else kk, vv) for kk, vv in values[i].items())
        else:  # different shapes: common leading/trailing lines shared, the middle is one variable
            arrs = list(lines.values())
            lead = 0
            while all(len(a) > lead for a in arrs) and len({a[lead] for a in arrs}) == 1:
                lead += 1
            trail = 0
            while all(len(a) - trail > lead for a in arrs) and len({a[len(a) - 1 - trail] for a in arrs}) == 1:
                trail += 1
            head = "\n".join(lines[ids[0]][:lead])
            text(name, head + ("\n" if lead else ""))
            var(name, name, {i: "\n".join(lines[i][lead: len(lines[i]) - trail]) for i in ids})
            if trail:
                text(name, "\n" + "\n".join(lines[ids[0]][len(lines[ids[0]]) - trail:]))
    return pieces, values


# Readable names for the variables the current prompt files produce. Purely cosmetic: a name not found is left as is.
VAR_LABELS = {
    "who_you_are_1": "who_you_are_background",
    "who_you_are_2": "who_you_are_household",
    "who_you_are_3": "who_you_are_personality",
    "price_card": "price_card",
    "options": "options",
    "attitude_items": "answering_style",
    "output_spec_1": "output_spec_synthetic_id",
    "output_spec_2": "output_spec_scenario_id",
    "output_spec_3": "output_spec_delta",
    "output_spec_4": "output_spec_option_ids",
    "output_spec_5": "output_spec_absorber_choices",
}


def relabel(pieces, values):
    pieces = [(seg, kind, VAR_LABELS.get(t, t) if kind == "var" else t) for seg, kind, t in pieces]
    values = {i: OrderedDict((VAR_LABELS.get(k, k), v) for k, v in d.items()) for i, d in values.items()}
    return pieces, values


def rebuild(pieces, row_vals: dict[str, str]) -> str:
    return "".join(t if kind == "text" else row_vals.get(t, "") for _, kind, t in pieces)


def put(ws, r, c, v, wrap=False):
    cell = ws.cell(row=r, column=c, value=v)
    if isinstance(v, str):
        cell.data_type = "s"  # never let text such as '=== WHO YOU ARE ===' be read as a formula
    if wrap:
        cell.alignment = Alignment(wrap_text=True, vertical="top")
    return cell


def write_df(ws, df: pd.DataFrame, widths: dict[str, int] | None = None, wrap_cols=()):
    for c, name in enumerate(df.columns, 1):
        put(ws, 1, c, str(name)).font = Font(bold=True)
    for r, row in enumerate(df.itertuples(index=False), 2):
        for c, v in enumerate(row, 1):
            if v is None or (isinstance(v, float) and pd.isna(v)):
                continue
            put(ws, r, c, v.item() if hasattr(v, "item") else v, wrap=df.columns[c - 1] in wrap_cols)
    for c, name in enumerate(df.columns, 1):
        ws.column_dimensions[get_column_letter(c)].width = (widths or {}).get(name, min(40, max(10, len(str(name)) + 2)))
    ws.freeze_panes = "B2"
    ws.auto_filter.ref = ws.dimensions


def flat(d: dict, prefix="") -> dict:
    out = {}
    for k, v in d.items():
        key = f"{prefix}{k}"
        if isinstance(v, dict) and v and k not in ("item_shifts",):
            out.update(flat(v, key + "."))
        elif isinstance(v, (dict, list)):
            out[key] = json.dumps(v, ensure_ascii=False)
        else:
            out[key] = v
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--run-dir", default=str(ROOT / "outputs" / "gpt4"))
    ap.add_argument("--out", default=None, help="default: <run-dir>/full_run_workbook.xlsx")
    args = ap.parse_args()
    run = os.path.abspath(args.run_dir)
    out = args.out or os.path.join(run, "full_run_workbook.xlsx")

    raw = {r["scenario_id"]: r for r in read_jsonl(Path(run) / "responses_raw.jsonl")}
    plog = {}
    for r in read_jsonl(Path(run) / "prompt_log.jsonl"):
        if r["scenario_id"] in plog and plog[r["scenario_id"]]["prompt"] != r["prompt"]:
            raise SystemExit(f"prompt log has two different prompts for {r['scenario_id']}")
        plog[r["scenario_id"]] = r  # resumed scenarios are logged twice with the identical prompt
    missing = set(raw) - set(plog)
    if missing:
        raise SystemExit(f"{len(missing)} answered scenarios have no logged prompt, e.g. {sorted(missing)[:3]}")

    system = system_static()   # v5.4: the rules part; the persona that follows varies by person
    order = sorted(raw, key=lambda s: (SAMPLES[raw[s]["sample_id"]], raw[s]["synthetic_id"], s))
    pieces_all, vals_all, tmpl_of = [], {}, {}
    for samp, tag in SAMPLES.items():
        ids = [s for s in order if raw[s]["sample_id"] == samp]
        users = {}
        for s in ids:
            full = plog[s]["prompt"]
            if not full.startswith(system):
                raise SystemExit(f"{s}: logged prompt does not start with the prompts/system_v5_4.txt rules")
            users[s] = full[len(system):]
        # v5.4 counterbalances block order per person, so build one template per section order
        groups = OrderedDict()
        for s in ids:
            groups.setdefault(tuple(n for n, _ in sections(users[s])), []).append(s)
        for names, gids in groups.items():
            ttag = template_tag(tag, names)
            pieces, vals = relabel(*build_template({s: users[s] for s in gids}, ttag))
            pieces = [("system_message", "text", system)] + pieces
            pieces_all += [(ttag, *p) for p in pieces]
            vals_all.update(vals)
            tmpl_of.update({s: ttag for s in gids})

    var_names = list(OrderedDict.fromkeys(p[3] for p in pieces_all if p[2] == "var"))
    tmpl_tags = list(OrderedDict.fromkeys(p[0] for p in pieces_all))
    by_sample = {tag: [(seg, kind, t) for (s, seg, kind, t) in pieces_all if s == tag] for tag in tmpl_tags}

    # in-memory exactness check before writing anything
    for s in order:
        if rebuild(by_sample[tmpl_of[s]], vals_all[s]) != plog[s]["prompt"]:
            raise SystemExit(f"template rebuild mismatch for {s}")

    wb = Workbook()
    readme = wb.active
    readme.title = "README"

    # ---- Prompt_Template
    wt = wb.create_sheet("Prompt_Template")
    hdr = ["template", "piece_no", "section", "piece_type", "text_or_variable", "chars"]
    for c, h in enumerate(hdr, 1):
        put(wt, 1, c, h).font = Font(bold=True)
    piece_row = {}
    r = 2
    for tag in tmpl_tags:
        for n, (seg, kind, t) in enumerate(by_sample[tag], 1):
            put(wt, r, 1, tag)
            put(wt, r, 2, n)
            put(wt, r, 3, seg)
            put(wt, r, 4, "shared text" if kind == "text" else "variable (column in Prompts)")
            put(wt, r, 5, t, wrap=True)
            put(wt, r, 6, len(t) if kind == "text" else None)
            piece_row[(tag, n)] = r
            r += 1
    for c, w in zip("ABCDEF", (8, 9, 26, 26, 120, 8)):
        wt.column_dimensions[c].width = w
    wt.freeze_panes = "A2"
    wt.auto_filter.ref = wt.dimensions

    # ---- Prompts
    wp = wb.create_sheet("Prompts")
    fixed = ["scenario_id", "sample", "template", "synthetic_id", "policy_model", "est_prompt_tokens", "prompt_sha256", "full_prompt"]
    cols = fixed + var_names
    col_of = {c: i for i, c in enumerate(cols, 1)}
    for c, h in enumerate(cols, 1):
        put(wp, 1, c, h).font = Font(bold=True)
    for r, s in enumerate(order, 2):
        rr, tag = raw[s], SAMPLES[raw[s]["sample_id"]]
        for name, v in [("scenario_id", s), ("sample", tag), ("template", tmpl_of[s]), ("synthetic_id", rr["synthetic_id"]),
                        ("policy_model", rr["policy_model"]), ("est_prompt_tokens", plog[s]["est_prompt_tokens"]),
                        ("prompt_sha256", rr["prompt_sha256"])]:
            put(wp, r, col_of[name], v)
        for name, v in vals_all[s].items():
            put(wp, r, col_of[name], v)
        refs = []
        for n, (seg, kind, t) in enumerate(by_sample[tmpl_of[s]], 1):
            if kind == "text":
                refs.append(f"Prompt_Template!$E${piece_row[(tmpl_of[s], n)]}")
            else:
                refs.append(f"{get_column_letter(col_of[t])}{r}")
        wp.cell(row=r, column=col_of["full_prompt"], value="=" + "&".join(refs))
    for name, c in col_of.items():
        wp.column_dimensions[get_column_letter(c)].width = 44 if name == "scenario_id" else (30 if name in var_names else 14)
    wp.freeze_panes = "B2"
    wp.auto_filter.ref = wp.dimensions

    # ---- Responses (every field of each raw record, flattened)
    rows = []
    for s in order:
        rr = dict(raw[s])
        o = rr.pop("output")
        f = flat(rr)
        f["attitude_noise_plan.item_shifts"] = json.dumps(raw[s]["attitude_noise_plan"]["item_shifts"])
        f.update({"reasoning": o.get("reasoning")})
        f.update({k: v for k, v in o.get("decision_block", {}).items()})
        f.update({k: o.get("attitudes_and_items", {}).get(k) for k in ALL_Q_IDS})
        extra = {k: v for k, v in o.items() if k not in ("synthetic_id", "sample_id", "scenario_id", "reasoning",
                                                          "decision_block", "attitudes_and_items")}
        if extra:
            f["output_other_keys"] = json.dumps(extra)
        if (o.get("synthetic_id"), o.get("scenario_id")) != (raw[s]["synthetic_id"], s):
            f["output_id_echo_mismatch"] = True
        f["sample"] = SAMPLES[raw[s]["sample_id"]]
        rows.append(f)
    resp = pd.DataFrame(rows)
    lead = ["scenario_id", "sample", "synthetic_id", "policy_model", "reasoning"]
    resp = resp[lead + [c for c in resp.columns if c not in lead]]
    write_df(wb.create_sheet("Responses"), resp, widths={"scenario_id": 44, "reasoning": 70}, wrap_cols=())

    # ---- Profiles (person-level inputs; demographics are audit-only and never reach a prompt)
    profs = pd.DataFrame([flat(p) for p in read_jsonl(ROOT / "data" / "profiles" / "profiles.jsonl")])
    profs.insert(1, "sample", profs.sample_id.map(SAMPLES))
    write_df(wb.create_sheet("Profiles"), profs, widths={"synthetic_id": 16})

    # ---- Retries (validator feedback that triggered a second attempt; token-guard warnings excluded)
    ep = os.path.join(run, "gpt4_errors.csv")   # absent when every call passed on the first attempt
    err = pd.read_csv(ep) if os.path.exists(ep) else pd.DataFrame(columns=["scenario_id", "attempt", "error_type", "detail"])
    retries = err[~err.error_type.str.startswith("token_guard")].reset_index(drop=True)
    write_df(wb.create_sheet("Retries"), retries, widths={"scenario_id": 44, "detail": 100})

    # ---- Run_Info (manifest, minus the long config snapshot, which is kept as one JSON cell)
    man = json.load(open(os.path.join(run, "run_manifest.json"), encoding="utf-8"))
    info = pd.DataFrame([{"key": k, "value": v if isinstance(v, (str, int, float, bool)) or v is None
                          else json.dumps(v, ensure_ascii=False)} for k, v in man.items()])
    write_df(wb.create_sheet("Run_Info"), info, widths={"key": 30, "value": 120})

    # ---- README
    notes = [
        ("USU Logan tuition redesign: full paired run, raw responses and prompts", None),
        ("Built by src/export_workbook.py from outputs/gpt4/responses_raw.jsonl, prompt_log.jsonl, gpt4_errors.csv, "
         "run_manifest.json and data/profiles/profiles.jsonl.", None),
        ("", None),
        ("Sheet", "Contents"),
        ("Responses", f"{len(resp):,} rows, one per scenario (person x tuition rule). Every field the pipeline stored: IDs, "
         "toggles, model settings, attempts, token usage, the answering style and item shifts given to the model "
         "(attitude_noise_plan.*), the prompt hash, the written reasoning, every decision field and q_1-q_15 (raw "
         "1-5 answers; reverse items NOT flipped)."),
        ("Prompts", f"{len(order):,} rows. Only the parts of each prompt that differ between scenarios, one column per "
         "variable. full_prompt is an Excel formula that rebuilds the exact prompt sent to the model; click a cell "
         "and widen the column or copy it into a text editor to read it."),
        ("Prompt_Template", "The shared text, stored once per template (S1: continuing USU Logan undergraduates). "
         "Each person sees the attitude items before or after the decision questions (counterbalanced), so there "
         "is one template per block order; the Prompts column 'template' names the one each prompt uses. "
         "Read top to bottom: shared-text pieces are the literal text; variable pieces name the Prompts column "
         "inserted at that point. Piece 1 is the system message, piece 2 the newline joining it to the user "
         "message; everything after is the user message."),
        ("Profiles", f"Person-level inputs for all {len(profs):,} undergraduate profiles (college, credits, aid, household finances, Pell, "
         "latent traits). audit_only_demographics.* are synthetic and never appear in a prompt; they are used only "
         "by the bias audit."),
        ("Retries", f"The validator feedback that sent an answer back for another attempt ({len(retries):,} rows). Every "
         f"scenario succeeded by attempt {int(pd.to_numeric(resp['attempts'], errors='coerce').max())}. The retry message (prompt plus feedback) is not in Prompts, which holds the first-attempt "
         "prompt."),
        ("Run_Info", "run_manifest.json: model, effective call parameters, seeds, git commit, token totals."),
        ("", None),
        ("Notes", None),
        ("Join key", "scenario_id = synthetic_id|policy_model|offer_format; synthetic_id links to Profiles."),
        ("Exactness", "The script rebuilt every prompt from this saved file and matched it to the log and to the "
         "response's prompt_sha256 (first 16 hex characters of SHA-256 of the full prompt)."),
        ("Archetypes", "A1-A6 are deterministic test profiles (sample S1); the research-question tables exclude them."),
        ("Size", f"The logged prompts total {sum(len(plog[s]['prompt']) for s in order):,} characters; stored as "
         f"template plus variables they take {sum(len(v) for d in vals_all.values() for v in d.values()) + sum(len(p[3]) for p in pieces_all if p[2] == 'text'):,}."),
    ]
    for r, (a, b) in enumerate(notes, 1):
        c = put(readme, r, 1, a, wrap=True)
        if r == 1 or a in ("Sheet", "Notes"):
            c.font = Font(bold=True, size=13 if r == 1 else 11)
        if b is not None:
            put(readme, r, 2, b, wrap=True).font = Font(bold=a == "Sheet")
    readme.column_dimensions["A"].width = 20
    readme.column_dimensions["B"].width = 120

    wb.save(out)

    # ---- verify the saved file: rebuild each prompt from cell values only
    wb2 = load_workbook(out)
    t = wb2["Prompt_Template"]
    tmpl = {}
    for row in t.iter_rows(min_row=2, values_only=True):
        tmpl.setdefault(row[0], []).append(("", "text" if row[3] == "shared text" else "var", row[4] or ""))
    p = wb2["Prompts"]
    head = [c.value for c in p[1]]
    bad = 0
    for row in p.iter_rows(min_row=2, values_only=True):
        d = dict(zip(head, row))
        txt = rebuild(tmpl[d["template"]], {k: (v or "") for k, v in d.items()})
        sid = d["scenario_id"]
        if txt != plog[sid]["prompt"] or hashlib.sha256(txt.encode()).hexdigest()[:16] != raw[sid]["prompt_sha256"]:
            bad += 1
    size = os.path.getsize(out) / 1e6
    print(f"wrote {out} ({size:.1f} MB): {len(order)} scenarios, {len(var_names)} prompt variables, "
          f"{sum(1 for x in pieces_all if x[2] == 'text')} shared pieces; rebuilt-from-file mismatches: {bad}")
    if bad:
        sys.exit(1)


if __name__ == "__main__":
    main()
