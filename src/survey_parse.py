"""Survey pre-test: freeze the marketing survey (Qualtrics Word export) into a machine-readable bank.

Reads the .docx directly (zip + XML; no python-docx dependency) and writes
  data/survey/survey_extracted.txt   every paragraph and table row in document order (the verbatim record)
  data/survey/survey_bank.json       one entry per question: id, block, type, verbatim stem, options / rows, source
  data/survey/survey_bank.csv        the same, flattened (one row per question)

Wording is kept verbatim (user choice 2026-12-19: "verbatim, list issues"). Two formatting-only restorations are
applied and logged in the bank's "formatting_notes": the intro's three bullet points (flattened into one run-on
line by the export) are put back on separate lines, and the Qualtrics export tags that precede question numbers
(for example "support_fee_average", "Q32") are removed from the displayed stem.

Profile questions (Block 1) whose answers the synthetic profile already holds are marked source=profile and are
filled in from the ledger, never asked (user choice: "pre-fill known, model the rest").
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

import pandas as pd

from canonical_schema import ROOT, atomic_write_csv, atomic_write_json

SURVEY_DIR = ROOT / "data" / "survey"
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

# (id, block, anchor at the start of the paragraph, export tag to strip, type, source)
# type: single | likert | matrix | grid | constant_sum | text | info
SPEC = [
    ("INTRO", "intro", "Q16 USU central administration", "Q16 ", "info", "shown"),
    ("CONSENT", "intro", "Q35 ", "Q35 ", "single", "skipped"),
    ("P_INTRO", "profile", "Q38 We first have", "Q38 ", "info", "shown"),
    ("P_Q1", "profile", "1stgen Q1.", "1stgen ", "single", "profile"),
    ("P_Q2", "profile", "residenc Q2.", "residenc ", "single", "profile"),
    ("P_Q3", "profile", "home Q3.", "home ", "single", "model"),
    ("P_Q4", "profile", "campus Q4.", "campus ", "single", "profile"),
    ("P_Q5", "profile", "college_major Q5.", "college_major ", "single", "profile"),
    ("P_Q6", "profile", "college_major Q6.", "college_major ", "single", "model"),
    ("P_Q7", "profile", "Q37 Q7.", "Q37 ", "text", "model"),
    ("P_Q8", "profile", "Q8. About what percent", "", "constant_sum", "model"),
    ("P_Q9a", "profile", "Q34 Q9a.", "Q34 ", "single", "model"),
    ("P_Q9b", "profile", "Q9b.", "", "single", "profile"),
    ("P_Q9c", "profile", "9c.", "", "single", "profile"),
    ("P_Q10a", "profile", "Q8 Q10a.", "Q8 ", "single", "model"),
    ("P_Q10b", "profile", "Q26 Q10b.", "Q26 ", "text", "model"),
    ("P_Q11", "profile", "Q10 Q11.", "Q10 ", "single", "profile"),
    ("S_INTRO", "survey", "Q44 Page 2 of 2.", "Q44 ", "info", "shown"),
    ("S_Q1", "survey", "support_fee_average ", "support_fee_average ", "likert", "model"),
    ("S_Q2", "survey", "support_difftui_ave ", "support_difftui_ave ", "likert", "model"),
    ("S_Q3", "survey", "support_linear_tuiti ", "support_linear_tuiti ", "likert", "model"),
    ("S_Q4a", "survey", "Q32 Q4a.", "Q32 ", "single", "model"),
    ("S_Q4b", "survey", "Q27 Q4b.", "Q27 ", "text", "model"),
    ("S_Q5", "survey", "Q28 Q5.", "Q28 ", "grid", "model"),
    ("S_Q6", "survey", "Q32 Q6.", "Q32 ", "likert", "model"),
    ("S_Q7", "survey", "Q36 Q7.", "Q36 ", "likert", "model"),
    ("S_Q8", "survey", "Q30 Q8.", "Q30 ", "likert", "model"),
    ("S_Q9", "survey", "Q46 Q9.", "Q46 ", "single", "model"),
    ("S_Q10", "survey", "Q48 Q10.", "Q48 ", "matrix", "model"),
    ("S_Q11", "survey", "Q11. If tuition increases", "", "matrix", "model"),
    ("S_Q12", "survey", "Q49 Q12.", "Q49 ", "matrix", "model"),
    ("S_Q13", "survey", "Q31 Q13.", "Q31 ", "matrix", "model"),
    ("S_Q14", "survey", "Q14. How would", "", "text", "model"),
    ("S_END", "survey", "Q50 Thank you", "Q50 ", "text", "model"),
]
BULLETS = ["all course-specific fees are all averaged", "all differential tuition of the past",
           "elimination of the normal college full tuition plateau"]
CODE = re.compile(r"^(.*?)\s*\((\d+)\)\s*$")


def stream(docx: Path) -> list[dict]:
    """Paragraphs and tables in document order: {"kind": "p", "style", "list", "text"} or {"kind": "table", "rows"}."""
    root = ET.fromstring(zipfile.ZipFile(docx).read("word/document.xml"))
    text = lambda el: "".join(t.text or "" for t in el.iter(W + "t"))
    out = []
    for el in root.find(W + "body"):
        if el.tag == W + "p":
            s = text(el).strip()
            if s:
                st = el.find(f".//{W}pStyle")
                out.append({"kind": "p", "style": st.get(W + "val") if st is not None else "",
                            "list": el.find(f".//{W}numPr") is not None, "text": s})
        elif el.tag == W + "tbl":
            rows = [[text(c).strip() for c in r.iter(W + "tc")] for r in el.iter(W + "tr")]
            out.append({"kind": "table", "rows": rows})
    return out


def split_code(s: str):
    m = CODE.match(s)
    return (m.group(1).strip(), int(m.group(2))) if m else (s.strip(), None)


def build(items: list[dict]) -> list[dict]:
    starts = {}
    for sid, block, anchor, tag, typ, src in SPEC:
        hits = [i for i, x in enumerate(items) if x["kind"] == "p" and x["text"].startswith(anchor)]
        if sid == "P_Q8":
            hits = [i for i in hits if "percent" in items[i]["text"]]
        if len(hits) != 1:
            sys.exit(f"{sid}: anchor {anchor!r} matched {len(hits)} paragraphs (expected 1); has the survey changed?")
        starts[sid] = hits[0]
    order = sorted(SPEC, key=lambda s: starts[s[0]])
    bank = []
    for k, (sid, block, anchor, tag, typ, src) in enumerate(order):
        i0 = starts[sid]
        i1 = starts[order[k + 1][0]] if k + 1 < len(order) else len(items)
        body = items[i0 + 1:i1]
        stem = items[i0]["text"][len(tag):] if tag and items[i0]["text"].startswith(tag) else items[i0]["text"]
        notes = []
        if sid == "INTRO":
            for b in BULLETS:
                stem = stem.replace(b, "\n- " + b, 1)
            stem = stem.replace("  Some students, faculty", "\n\nSome students, faculty", 1)
            notes.append("bullet and paragraph line breaks restored (flattened in the Word export)")
        if tag:
            notes.append(f"export tag {tag.strip()!r} removed from the displayed stem")
        e = {"id": sid, "block": block, "type": typ, "source": src, "stem": stem.strip(), "options": [], "rows": [],
             "columns": [], "formatting_notes": notes}
        paras = [x for x in body if x["kind"] == "p" and x["style"] not in ("BlockEndLabel", "BlockStartLabel", "TextEntryLine")]
        tables = [x for x in body if x["kind"] == "table" and not (len(x["rows"]) == 1 and x["rows"][0][0] == "Page Break")]
        if typ in ("single", "likert"):
            opts = [x for x in paras if x["list"]]
            e["options"] = [{"code": c, "label": l} for l, c in map(split_code, (x["text"] for x in opts))]
            if sid in ("P_Q5", "P_Q6"):     # the college / major drop-down: college headers are the bare college names
                e["sub_prompts"] = [x["text"] for x in paras if not x["list"]]
        elif typ == "constant_sum":
            lines = [x["text"] for x in paras if re.search(r":\s*_+", x["text"]) and not x["text"].startswith("Total")]
            e["rows"] = [{"code": c, "label": l.split(":")[0].strip()} for l, c in map(split_code, lines)]
            e["total_label"] = "Total"
        elif typ in ("matrix", "grid"):
            if len(tables) != 1:
                sys.exit(f"{sid}: expected one table, found {len(tables)}")
            rows = tables[0]["rows"]
            head = rows[0][1:]
            if sid == "S_Q13":   # bipolar: left label | 1..5 | right label
                e["columns"] = [{"code": c, "label": l} for l, c in map(split_code, [h for h in head if h])]
                e["rows"] = [{"code": n + 1, "label_low": r[0], "label_high": r[-1]} for n, r in enumerate(rows[1:])]
            else:
                e["columns"] = [{"code": c, "label": l} for l, c in map(split_code, head)]
                e["rows"] = [{"code": c, "label": l} for l, c in map(split_code, (r[0] for r in rows[1:]))]
        bank.append(e)
    return bank


def flat(bank: list[dict]) -> pd.DataFrame:
    def opts(e):
        if e["options"]:
            return " | ".join(f"{o['code']}={o['label']}" for o in e["options"])
        if e["columns"]:
            return " | ".join(f"{o['code']}={o['label']}" for o in e["columns"])
        return ""

    def rows(e):
        return " | ".join(f"{r['code']}={r.get('label') or r['label_low'] + ' .. ' + r['label_high']}" for r in e["rows"])
    return pd.DataFrame([{"id": e["id"], "block": e["block"], "type": e["type"], "source": e["source"],
                          "stem": e["stem"], "options_or_columns": opts(e), "rows": rows(e),
                          "n_options": len(e["options"]) or len(e["columns"]), "n_rows": len(e["rows"]),
                          "formatting_notes": "; ".join(e["formatting_notes"])} for e in bank])


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("docx", help="the Qualtrics Word export of the survey")
    ap.add_argument("--out", default=str(SURVEY_DIR))
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    items = stream(Path(args.docx))
    lines = []
    for x in items:
        if x["kind"] == "p":
            lines.append(f"[{x['style']}{' list' if x['list'] else ''}] {x['text']}")
        else:
            lines += ["--- table"] + [" | ".join(r) for r in x["rows"]] + ["--- end table"]
    (out / "survey_extracted.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    bank = build(items)
    atomic_write_json({"title": items[0]["text"], "source_file": Path(args.docx).name, "items": bank}, out / "survey_bank.json")
    atomic_write_csv(flat(bank), out / "survey_bank.csv")
    print(f"{len(bank)} entries -> {out}/survey_bank.json; "
          f"{sum(e['source'] == 'model' for e in bank)} asked of the model, {sum(e['source'] == 'profile' for e in bank)} pre-filled")


if __name__ == "__main__":
    main()
