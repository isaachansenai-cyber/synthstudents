"""Step 6 — frozen K-item Likert bank with reverse-scoring guardrails."""
from __future__ import annotations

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


if __name__ == "__main__":
    for i in load_items():
        print(i["q_id"], i["construct"], i["text"])
