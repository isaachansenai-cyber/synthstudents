# Micro-test iterations (undergraduate-only pipeline)

The micro test (`src/generate.py --micro`) runs 6 trait-balanced undergraduates, one per college (CAS, QCANR,
HSB, ENGR, EEJ, EXPL), under both tuition rules: 12 calls. It must pass all 6 gates before the full run.

The earlier iterations (from the two-sample pipeline) were deleted with the old results when the high-school
senior sample was removed (2026-12-11).

| Run | Folder | Result |
|---|---|---|
| u1 | `u1_gate6_miss/` | v5.2. Gates 1–5 passed. Gate 6 (substantive reasoning) failed on 1 of 12 answers: `S1_ENGR_0018` under Current_Schedule opened with "saves $150.96 …" and did not quote the "$0.00 change" first. gpt-6-luna runs only at temperature 1, so this check is stochastic. No change made. |
| u2 | `u2_v5_2_all_pass/` | v5.2. All 6 gates passed; all 12 answers passed validation on the first attempt. Superseded by v5.3. |
| u3 | `u3_v5_3_gate6_miss/` | v5.3 (CDS 2025-26 priors, program structure, new policy-tradeoff items, 1,006 profiles). Gates 1–5 passed, including the new items (positive-item mean 3.39; all 5 reverse items negative). Gate 6 failed on 2 of 12: `S1_ENGR_0005` (Model A) opened with the "$0.00/sem uncovered" amount and `S1_EEJ_0016` (Current) with a net bill, not the bill change. Fix: the output skeleton now pre-fills each person's exact bill-change string in the reasoning placeholder (`prompt_builder.delta_quote`). |
| u4 | `u4_v5_3_all_pass/` | v5.3 with the fix. All 6 gates passed; 12 of 12 answers valid on the first attempt; about $0.015. Superseded by v5.4; moved here from `../micro/` on 2026-12-14 so the v5.4 micro gate cannot resume from v5.3 answers. |
| v5.4 | `../format_bakeoff/micro_{card,backstory,interview}/` | v5.4 format micro tests before the bake-off: card and interview ALL_PASS, backstory failed gate 3 (q_7). Card was chosen. Later prompt changes (debt label and P1 tag removed, fairness anchors, q_7 reworded, noise 10%) were checked on the 60 holdout profiles only; the micro gate that opens the full run writes a fresh `../micro/`. |
