"""Step 6 — frozen K-item Likert bank with reverse-scoring guardrails."""
from __future__ import annotations

import re

from canonical_schema import ALL_Q_IDS, frozen, read_csv_safe

REVERSE_GUARD = "[REVERSE SCORED: answer the wording as written; enter the original rating]"


def load_items():
    q = read_csv_safe(frozen("question_bank")).sort_values("item_order")
    assert list(q.q_id) == ALL_Q_IDS, "question bank keys must align with ALL_Q_IDS"
    items = []
    for _, r in q.iterrows():
        rev = str(r.is_reverse_coded).lower() == "true"
        text = f"{REVERSE_GUARD} {r.item_text}" if rev else r.item_text
        items.append({"q_id": r.q_id, "construct": r.construct, "reverse": rev, "text": text, "raw_text": r.item_text})
    return items


def reverse_ids():
    return [i["q_id"] for i in load_items() if i["reverse"]]


def construct_map():
    return {i["q_id"]: i["construct"] for i in load_items()}


# v5.4 anti-circularity guard: a personality description must not reuse the wording of the items that measure it,
# otherwise trait -> item agreement can come from copied words instead of the persona.
_STOP = set("this that with would what when your from have than they their them about each just more under rule tuition "
            "being which whether every only into over also because before after even still could will without rather "
            "class classes semester schedule costs students".split())
MAX_SHARED_WORDS = 1


def content_words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]+", text.lower()) if len(w) >= 4 and w not in _STOP}


def content_bigrams(text: str) -> set[tuple[str, str]]:
    w = [x for x in re.findall(r"[a-z]+", text.lower()) if len(x) >= 3 and x not in _STOP]
    return set(zip(w, w[1:]))


def anchor_overlap(anchor: str, item_texts: list[str]) -> dict:
    items = " ".join(item_texts)
    return {"shared_words": sorted(content_words(anchor) & content_words(items)),
            "shared_bigrams": sorted(content_bigrams(anchor) & content_bigrams(items))}


if __name__ == "__main__":
    for i in load_items():
        print(i["q_id"], i["construct"], i["text"])
