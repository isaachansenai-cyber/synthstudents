# Micro-test gate: iteration log (6 paired profiles, 12 gpt-4o calls per run)

Final, passing runs: `outputs/gpt4/micro/` and `outputs/gpt4/micro_confirm/` (two independent runs, both ALL_PASS,
12/12 valid on the first attempt). The directories here are the earlier runs, kept for the audit trail.

| Run | Prompt change | Result |
|---|---|---|
| run1_baseline | first draft | Gates 2, 5 and 6 failed. Positive-item mean 4.05. 11 retried errors: quoted numbers, "+" signs, 15 Logan credits for a competitor. Rationales cited the shortfall, not the delta. |
| run2 (not kept) | typed output skeleton with the exact delta pre-filled; "Logan credits 0" shown on competitor options; shortfall relabelled "uncovered by family + borrowing"; rationale must quote the bill change | 11/12 valid on the first try. Gate 2 still 4.05. |
| run3 | trait-balanced micro selection (closest to the population HIGH/LOW mix within each college or GPA-cliff school) | Gates 2, 3 and 6 pass (mean 3.48). One retried error: "no change" coded on a +$113.58 change. |
| run4 | only the absorber codes valid for the signed delta are offered | Gate 3 failed: double reversals (a HIGH-fairness person rated q_9 a 5). One retried error. |
| run5 / run6 | explicit polarity rule for reverse-worded items | ALL_PASS twice. But LOW-trait people still rated reverse items 1-2: debt-aversion alpha 0.70, while fairness, program fit and affinity were near-deterministic (r 0.93-0.99), a circularity signal. |
| run7 | worked polarity example (outside the bank) | Gate 3 failed on q_6. |
| **final** | trait descriptions shown **without** the bare LOW/MODERATE/HIGH word (avoids double-negative misreadings such as "debt aversion: LOW"); items rated by fit to the description | ALL_PASS twice. 12/12 first-try valid. Alpha: certainty 0.91, debt 0.86, fit 0.95, fairness 0.68, affinity 0.99 (all > 0.60, within-construct r >= 0.47). Positive-item mean 3.57. |

Why the selection is trait-balanced: the first micro sample was 60% HIGH trait levels against 35% in the population.
In that sample the model followed the levels almost exactly (HIGH 4.97, MODERATE 3.18, LOW 1.95), so Gate 2 was
measuring sample composition, not acquiescence bias. The strata are unchanged: 3 S1 colleges and 3 S2 GPA-cliff
schools.

## gpt-6-luna and the Pell estimate (2026-12-06)

| Run | Change | Result |
|---|---|---|
| run8 / run9 | (the final gpt-4o runs above, archived) | ALL_PASS |
| run10_luna_gate6_miss | model switched to gpt-6-luna (reasoning effort medium, default temperature); Pell lines added to prompts | Gate 6 failed on 1 of 12: a $0.00-change transfer rationale did not quote the change. Every other gate passed; 12/12 valid on the first try. |
| run11_luna_pass | same prompts, independent run | ALL_PASS |
| **final** (`micro/`, `micro_confirm/`) | rationale must quote the change "even when it is $0.00 or you leave Logan" | ALL_PASS twice, 24/24 valid on the first try, 0 error rows, positive-item mean 3.57-3.58, reverse r -0.82 to -1.00. |

Reliability (alpha, final runs pooled): gpt-6-luna 0.95-1.00 for every construct, against 0.68-0.99 for gpt-4o. Values
this close to 1 mean the items closely echo the trait descriptions. Reverse polarity (micro Gate 3, verify Gate 6) is very clean, but the
attitude items add little information beyond the assigned traits.

## Attitude response-style noise (G24, 2026-12-06)

| Run | Change | Result |
|---|---|---|
| run12 / run13 | (the gpt-6-luna + Pell final runs above, archived) | ALL_PASS |
| **final** (`micro/`, `micro_confirm/`) | seeded answering style and item drifts in the prompt | ALL_PASS twice, 24/24 valid on the first try, 0 error rows. Positive-item mean 3.64-3.65; reverse r -0.58 to -0.90 (was -0.82 to -1.00). |

40-profile calibration (`outputs/gpt4/noise_calibration/`, 80 scenarios each run):
- 88% of instructed item shifts moved the right way; 74% hit the exact target.
- Answering styles worked as described:
  - acquiescent: mean +0.59 points
  - midpoint: answers at 1 or 5 fell from 56% to 5%
  - extreme: answers at 1 or 5 rose from 59% to 91%
- Alpha by construct fell from 0.95-0.99 to 0.88-0.94.
- Chosen-option agreement:
  - two no-noise runs: 88% (temperature is fixed at 1)
  - noise vs no-noise: 81%
  - Logan share: 0.56 with noise, 0.56 and 0.59 without
