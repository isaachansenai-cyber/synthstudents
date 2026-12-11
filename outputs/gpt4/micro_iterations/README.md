# Micro-test iterations (undergraduate-only pipeline)

The micro test (`src/generate.py --micro`) runs 6 trait-balanced undergraduates, one per college (CAS, QCANR,
HSB, ENGR, EEJ, EXPL), under both tuition rules: 12 calls. It must pass all 6 gates before the full run.

The earlier iterations (from the two-sample pipeline) were deleted with the old results when the high-school
senior sample was removed (2026-12-11).

| Run | Folder | Result |
|---|---|---|
| u1 | `u1_gate6_miss/` | Gates 1–5 passed. Gate 6 (substantive reasoning) failed on 1 of 12 answers: `S1_ENGR_0018` under Current_Schedule opened with "saves $150.96 …" and did not quote the "$0.00 change" first. gpt-6-luna runs only at temperature 1, so this check is stochastic. No change made. |
| u2 | `../micro/` | All 6 gates passed; all 12 answers passed validation on the first attempt. The full run used this configuration. |
