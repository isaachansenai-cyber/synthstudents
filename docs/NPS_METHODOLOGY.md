# NPS-style net endorsement by run

`src/nps_by_run.py` scores net endorsement of the Current Schedule and the proposed rule for each of the four
full runs. No run asked the 0–10 recommend question, so these are **NPS-style proxies**: NPS arithmetic and bands
applied to the endorsement item each run did ask. They are not real-student NPS and not comparable to NPS benchmarks.

## Method

`NPS_R = 100 × (share of promoters of R − share of detractors of R)`.

One classification principle for every instrument, mirroring the asymmetric 0–10 bands (only 9–10 promote; the
midpoint counts against): promoter = clear, stable endorsement; passive = mild or unstable; detractor = indifference
or rejection.

| Instrument | Promoter of R | Passive | Detractor |
|---|---|---|---|
| Forced choice P1, 2 answers per person (Runs 1–3) | chose R both times | once | never |
| 5-point support item, proposal (Run 4 S_Q3) | 5 | 4 | 1–3 |
| Same item, current rule (mirror reading, information only) | 1 | 2 | 3–5 |

| Run | Headline instrument | n |
|---|---|---|
| Run 1 | P1 in the decision prompt under both arms; Model B counted with the Current plateau (per-credit vs plateau); post-stratified to CDS college shares | 900 |
| Run 2 | Same, harmonized; headline (no-demographics) arm | 500 |
| Run 3 | No-bill P1 (`p1_separate`), seeds 42 and 43; headline arm | 500 |
| Run 4 | Survey pre-test S_Q3 (support for per-credit charging 12–18 credits); headline arm | 500 |

Excluded: Run 1 admitted seniors, archetypes A1–A6. CIs: person bootstrap within college, 2,000 draws, weights
re-applied; paired for the proposed-minus-current gap. Sensitivity: strict forced-choice rule (split = detractor),
three-option reading of Runs 1–2, symmetric Likert rule (4–5 / 3 / 1–2), pooled arms, other pre-test items, Run 3
bill-prompt P1. Model noise: replicate seed 43 vs seed 42 on the same people.

## Results (headline)

| Run | NPS current (95% CI) | NPS proposed (95% CI) |
|---|---|---|
| Run 1 | +44 (+40 to +49) | −44 (−49 to −40) |
| Run 2 | +26 (+19 to +32) | −26 (−32 to −19) |
| Run 3 | +50 (+44 to +55) | −50 (−55 to −44) |
| Run 4 | +56 (+52 to +61), mirror | −100 (−100 to −99) |

In Runs 1–3 the two scores are mirror images of one forced choice. Full tables: `outputs/nps/` and
`outputs/nps/nps_by_run.xlsx`.

## Comparability

- **Run 2 vs Run 3** (same people, decision-prompt P1, harmonized): +26 vs +25, difference −1 (CI −8 to +7).
  Comparable at the level.
- **Run 3 no-bill vs bill P1** (same people): no-bill is 25 points higher (CI +17 to +33). Always name the instrument.
- **Run 1 vs later runs**: different people under the same IDs, older schema; direction and rough size only.
- **Run 4 vs Runs 1–3**: different instrument and proposal; direction only. Same-person Spearman between Run 3
  no-bill choices and S_Q3 is 0.08.

## Main sources

Reichheld (2003, HBR); Keiningham et al. (2007, *Journal of Marketing* 71(3)); Rocks (2016, arXiv 1601.07235);
Alós-Ferrer & Garagnani (2021, *Economics Letters* 198; 2025, *Management Science*); Argyle et al. (2023,
*Political Analysis* 31); Bisbee et al. (2024, *Political Analysis* 32); Dominguez-Olmedo et al. (NeurIPS 2024);
Wang, Morgenstern & Dickerson (2025, *Nature Machine Intelligence* 7); Hemelt & Stange (2016, *JPAM* 35(2)).

Run: `python src/nps_by_run.py` (about 40 s; needs git history for Run 1 at commit 2ca9ec1). Tests: `tests/test_nps.py`.
