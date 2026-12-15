# Fidelity design (schema 5.4)

This page records how the pipeline applies Argyle et al. (2023), "Out of One, Many: Using Language Models to Simulate
Human Samples" (*Political Analysis* 31:337–351), and the pitfall audit (stereotyping, flat variance, WEIRD bias,
sycophancy, prompt/order sensitivity and drift, within-study contamination). It also says what the simulated answers can and cannot support.

## What the results are

- **The synthetic students are a pre-pilot instrument, not a substitute for surveying real students.** The silicon sample is useful for:
  - finding which trade-offs a tuition rule creates;
  - stress-testing the instrument;
  - generating hypotheses to test with real USU students.
- **Fidelity is specific to the domain and the population.** Argyle et al. show it per task and per population. Nothing here shows that this model reproduces USU Logan undergraduates' tuition decisions. That question is what the research team's forward and backward continuity analyses address.
- **Differences are more credible than levels.** Read the paired Current vs per-credit differences (same person, same orders, same answering-style plan) before absolute shares.
  - Levels depend on assumed household finances (G5) and on the model's priors.
- **Subgroups under about 30 people are low confidence.** In the 500-student main arm, QCANR has 18 students and EXPL 40.
- **The full-run history** (three runs, what changed, comparability) is in [`RUN_HISTORY.md`](RUN_HISTORY.md).

## Design elements

| Element | What it does | Where |
|---|---|---|
| Demographic conditioning arm (50/50) | 500 Sample 1 students see their sex, race/ethnicity, first-generation status and age band in the persona (`demographic_conditioned`); 500 do not (`full_conditioned`, the headline arm). The split is seeded and balanced within colleges. Demographics are drawn independently of everything else, so this arm measures the model's demographic prior (a stereotype test), not real group differences. Expect some implausible combinations. | `build_profiles.assign_conditioning_arms`, `gates.leakage` (checked per arm) |
| Persona formats | Card (second-person bullets), first-person backstory, or first-person interview transcript. All three carry identical facts. The bake-off found no eligible format, and card was chosen on 2026-12-14 (`fidelity.prompt_format`). | `prompt_builder.RENDER`, `format_bakeoff.py` |
| Profile and questions in separate messages | The persona sits in the system message after the rules. The price card, options and questions form the user message. | `prompts/system_v5_4.txt`, `prompts/user_v5_4.txt` |
| Behavioral personality text | Trait levels are described as behavior and history, not trait labels. `data_prep.py` refuses an anchor that names a trait, or that shares more than one content word or any word pair with its construct's items. | `data/research/research_trait_anchors.csv`, `question_bank.anchor_overlap` |
| Sourced persona detail | Field of study comes from CDS 2025-26 J1 within each college. CIP 01 agriculture rounds to 0% in J1, so 0.5 points are assumed. Housing stays the on-campus figure because CDS F1 leaves the living-situation shares blank. | supplement priors `major_field` |
| No trait-to-rating script | System rules 3–5 no longer list example behaviors or map traits to ratings ("4-5 if it fits them"). They keep the hard budget constraints, full-scale use and the reverse-item rule. | `prompts/system_v5_4.txt` |
| Neutral rule labels | P1 lists Rule_1 / Rule_2 in a per-person random order (Rule_3 until Model B was removed on 2026-12-14). The rule in effect is not tagged (removed after holdout check c). "Proposed" is gone. The echoed scenario id is an opaque token, because the real id names the policy model. The validator maps labels and tokens back. | `design.py`, `models.validate_response` |
| Order counterbalancing | For each person: random item order, random USU/transfer option order (stop-out last), and decision-first vs attitudes-first block order (50/50). All are keyed to the person, so they are identical under both tuition rules, and all are logged. | `design.py` |
| No anchor number | The decision instructions no longer quote an example dollar figure. | `prompts/decisions_s1_v5_4.txt` |
| Item wording aligned with both arms | q14 and q15 no longer compare against an unstated baseline, which did not exist under the Current schedule. q_7 now asks about a bill that goes up or down between semesters, because the moderate certainty anchor nearly restated the old wording (check e). | `research_question_bank.csv` |
| Borrowing as a dollar ceiling | The persona shows only "most you will borrow: $X/yr"; the debt_tolerance label is hidden because it restated the debt trait as a rule (checks b–d). The ceiling is still enforced by the validator. | `prompt_builder.persona_*`, `models.validate_response` |
| Resume guard | Every run folder records a design fingerprint (templates, frozen items and anchors, ledger, config, format, noise, seed). `generate.py` refuses to resume into a folder whose answers came from a different fingerprint. | `generate.design_fingerprint`, `generate.check_resume` |
| Replicate draws | 200 main-sample profiles (100 per arm, balanced across colleges) × 2 rules are re-run with `seed` 43 and otherwise identical prompts. Agreement with the main run measures sampling noise. | `generate.py` (replicate mode), `fidelity_metrics.agreement` |
| Drift control | Logs `system_fingerprint` and the served model for every call. Re-runs the 12 micro calls at the start and end of the full run. Processes profiles in a seeded random order, keeping each person's two rules adjacent. | `generate.py` (drift-sentinel mode, start and end) |
| Holdout for tuning | The format bake-off uses 60 holdout profiles (`S1_<college>_H001…`) drawn with offset seeds, never the main sample. The 6 micro profiles that tuned earlier prompts are flagged `tuning_set`. | `holdout.py`, `fidelity.tuning_set_ids` |
| Retry flag | Answers that needed validator feedback carry `retried = true` for sensitivity analysis. | `responses_raw.jsonl`, `continuity_ready.csv` |

## Holdout checks after the bake-off (2026-12-14)

All runs below use the card format on the 60 holdout profiles, 120 calls each. Tables:
- `outputs/gpt4/format_bakeoff/variants/variant_comparison.csv`
- `outputs/gpt4/format_bakeoff/variants/combined_check_comparison.csv`
- `outputs/gpt4/format_bakeoff/variants/e_check_comparison.csv`
- `outputs/gpt4/format_bakeoff/variants/f_check_comparison.csv`

| Run | Debt alpha | Certainty alpha | Fairness alpha | Credit-eff. alpha | Planning alpha |
|---|---|---|---|---|---|
| Card, noise off (bake-off) | 0.974 | 0.755 | 0.968 | 0.843 | 0.893 |
| (a) noise on | 0.898 | 0.616 | 0.854 | 0.720 | 0.838 |
| (b) softened debt + fairness anchors, noise off | 0.964 | 0.668 | 0.674 | 0.804 | 0.844 |
| (c) no P1 tag, noise off | 0.981 | 0.755 | 0.970 | 0.831 | 0.861 |
| (d) combined: soft fairness, no debt label, no tag, noise on | 0.895 | **0.464** | **0.453** | 0.683 | 0.776 |
| (e) as d, but original low-fairness anchor and item drift 10% | **0.951** | **0.560** | 0.845 | 0.764 | 0.819 |
| (f) as e, with q_7 reworded (the full-run configuration) | **0.955** | 0.751 | 0.884 | 0.711 | 0.818 |

What these runs showed:
- **Debt answers followed the debt_tolerance label, not the anchor wording.** Moderate-trait students labelled debt_averse scored 4.92, against 3.33 for credit_tolerant. Removing the label cut that gap from 1.6 to 0.6 points.
- **The softened low-fairness anchor erased the low end.** Low-fairness students moved from 1.47 to 3.32, and with noise on, fairness alpha fell below the 0.60 floor.
- **Cost certainty is the most fragile construct.** In the combined run the q_2–q_12 correlation was 0.10 and q_7 reverse polarity was −0.17.
- **Run e restored the fairness range.** Low-fairness students averaged 2.04 (d: 3.32), and fairness alpha returned to 0.85.
- **Certainty is still below 0.60, and q_7 is the cause.** Without q_7, certainty alpha is 0.68. On q_7, moderate-certainty students (3.96) agree more than low-certainty students (3.26). The moderate anchor ("you will go ahead and enroll before every number is final") nearly answers q_7 by itself, though it passes the word-overlap guard. Under Model A, certainty alpha was 0.42; under the current rule, 0.67.
- **Debt alpha sits just above the 0.95 ceiling.** Moderate-debt students (4.49) now score close to high-debt students (4.64), so the construct mostly separates low from everyone else. The credit_tolerant vs debt_averse gap among moderate students is 0.46 points.
- Decisions matched the noise-off card baseline in 86% of scenarios, and run d in 91%.

**After check e (2026-12-14):** q_7 was reworded to "Under this tuition rule, I would not mind if my bill went up or down somewhat from one semester to another." The new wording shares no content word with the certainty anchors.

**Full-run start check and check f (2026-12-14).** The start drift check (12 calls) failed micro gate 3: q_7 polarity +0.19 on 12 answers, because almost everyone disagreed with q_7 (mean about 2.2) and 4 of the 6 micro students are low-certainty yet rated q_2 at 4–5. Check f re-ran the 60 holdout profiles with the new q_7: q_7 polarity −0.58 (e: −0.24), certainty alpha 0.75 (e: 0.56), and moderate-certainty students now sit between low and high (2.70 / 3.83 / 4.57). The pre-agreed condition (q_7 negative and certainty alpha ≥ 0.60) was met, so the main run started with the micro gate overridden on that evidence (user decision). Debt alpha stays just above 0.95 (0.955).
Settings carried into the full run: card format, original low-fairness anchor, softened high-fairness anchor, borrowing ceiling without the debt label, no P1 tag, item drift 10%.

## Run 3: full run, revised pipeline (2026-12-15, current results)

Current vs Model A only; P1 with both bills in the prompt plus a separate no-bill call; transfer options priced at each
student's own residency. 1,000 students + 6 archetypes, gpt-6-luna, seed 42.

| Step | Result | Cost |
|---|---|---|
| Start drift check | 12/12; gate 3 (polarity on 12 answers) failed on q_10 +0.07, as in the previous run's checks | $0.01 |
| Main paired run | 2,012/2,012 valid (2,011 first try) | $2.43 |
| Replicates (seed 43) | 400/400 | $0.49 |
| End drift check | 12/12, all gates pass; vs start: 10/12 same decision, 11/12 same P1, items within 1 point 94% | $0.01 |
| No-bill P1 (seeds 42, 43) | 2,000/2,000 | $0.44 |

Quality: verify 9/10 (all hard stops pass; the soft ceiling gate flags 1 answer). Reverse items all negative (q_10
−0.46). Alphas 0.96 / 0.78 / 0.92 / 0.76 / 0.77; full vs demographic arm within 0.03. Bias audit 0 flags (max Cramér's V
0.13). Replicate vs main: decision 82%, P1 90%, items within 1 point 97%.

Headline (paired, n = 1,000 unless stated; Model A minus Current):

| Outcome | Current | Model A | Change (95% CI) |
|---|---|---|---|
| Return rate | 78.9% | 82.8% | +3.9 points (1.7 to 6.2) |
| Credits among returners (n = 742) | 13.17 | 12.74 | −0.43 (−0.52 to −0.34) |
| Planning stress (construct) | | | +0.42 (0.38 to 0.46) |
| Credit efficiency | | | +0.11 (0.08 to 0.14) |
| Cost certainty | | | −0.05 (−0.08 to −0.02) |
| q_10 "could plan without worrying what each class costs" | 2.86 | 1.91 | −0.94 |
| q_15 "would weigh whether each class is worth what it costs" | 3.48 | 3.74 | +0.26 |
| q_9 "would still take classes outside my requirements because they interest me" | 3.37 | 3.27 | −0.09 |
| q_14 "would drop a minor or second major to save money" | 3.33 | 3.48 | +0.15 |
| Status-quo leave rate (benchmark 4.7%, band 3–13.4%) | 21.1% | 17.2% | residents 10.5% → 5.2%; nonresidents 56% |

P1: no bill, separate call: 25% prefer Model A (same answer across seeds 78%); part-time 57%, 15+ credits 16%;
engineering 48% and business 43% (programs whose differentials are pooled), CAS 14%. P1 given bills: 36–39% prefer
Model A, by arm gap +2.6 points (CI −0.1 to 5.3).

Tuition (`outputs/policy_reports/tuition_breakdown/`): at the usual load the mean net bill rises $197 a semester (+3.4%;
sticker +$703, +10.1%); +$394 for 15–18-credit students, −$59 for 9–11. Behavioral (credits chosen, leavers $0):
+$99 a semester net (+2.8%). Scaled to 15,166 students (upper bound): +$6.0M a year net at usual loads (3.8–8.1M),
+$3.0M behavioral (−2.7 to +8.7M).

University rollup (`src/university_rollup.py`, `ASSUMPTIONS.md` §4d; the rollup's output tables are not committed): post-stratified to college ×
residency, with leave rates recalibrated to the 4.7% benchmark. Per year:

| View | Net revenue change (95% CI) |
|---|---|
| Static (usual loads) | +$6.0M (4.4 to 7.6) |
| Behavioral | −$0.5M (−5.2 to +3.8), replicate noise ±$0.8M |
| Behavioral without recalibration | +$3.4M |

Behavioral effects on enrollment and capacity:
- Headcount +108 (−10 to +206).
- −4,359 SCH a semester (−2.3%).
- About −51 class sections and −15 instructional FTE.

**Calibration.** 3 of the 4 Hemelt–Stange targets are inside their band. HS_ATTEMPT_15P_RAW is 0.136 against a
0.135 limit; it was in band in Run 2 at 0.125. The 15-to-12 diagnostic is 0.200. Need-grant share 0.372 is
calibrated by construction.

**Issues to read before using Run 3**
- **Status-quo leaving is still far above the benchmark** (21.1% vs 4.7%).
  - Residents 10.5% (just inside the 3–13.4% band); nonresidents 56.4%; WUE 7.8%.
  - Most of the Model A return gain comes from residents (10.5% → 5.2% leave) and HSB (+17 points, where Model A
    removes the differential).
  - Treat levels with caution. Paired differences are less exposed.
- **P1 given bills follows the bill.** Report the no-bill structure preference (25% prefer Model A) as the attitude
  measure.
- **Replicate decision agreement is 82%, lower than Run 2's 87%.** Most of the drop is compositional: nonresidents
  now sit near 50% leave, where repeat answers flip most (nonresident replicate flips 15% → 28%; residents 3% → 6%).
  See `RUN_HISTORY.md`.

## Run 2: full run (2026-12-14, superseded; archived in `outputs/gpt4/archive/main_run_20261214_prefix/`)

Main run 2,012/2,012 (0 failures, 3 recovered retries), replicates 400/400, drift checks 12 + 12. About 2,436 calls, $2.93 at the configured prices.

| Check | Result |
|---|---|
| Alpha, full arm (debt / certainty / fairness / credit eff. / planning) | 0.957 / 0.776 / 0.921 / 0.777 / 0.781 |
| Alpha, demographic arm | 0.955 / 0.768 / 0.923 / 0.745 / 0.775 |
| Reverse polarity, full run (q_6–q_10) | −0.896, −0.624, −0.844, −0.739, −0.466 (hard stop passes) |
| Replicate (seed 43) vs main, 400 answers | decision 86.8%, P1 65.5%, binding constraint 79.7%, items exact 77.6%, within 1 point 96.5% |
| Drift start vs end, 12 answers | decision 75%, P1 66.7%, items within 1 point 95% |
| End drift micro gate | fails gate 3 on q_10 (+0.24 in 12 answers; −0.47 in the full run). Informational only |
| Verify | 9 of 10 gates pass; gate 4 (ceiling, soft) flags 5 answers with 11 of 15 items at 5. Four carry the scripted extreme style and one acquiescent, with reverse items at the other end |
| Bias audit | 241 pairs, 0 flagged, max Cramér's V 0.127 |
| Homogenization | item SD ratio demographic vs main arm about 1.0 in every cell with n ≥ 100 (no stereotype compression) |

**Issues to read before using the results**

- **Status-quo attrition looks too high.** Under the current schedule 26% of continuing undergraduates transfer or stop out (HSB 43%). No calibration target covers status-quo retention, so nothing caught it. Treat level estimates with caution; paired deltas are less exposed.
- **P1 depends on the rule the person was shown.** 52% prefer Model A after seeing their current-schedule bill but 24% after seeing their Model A bill. It holds even when the bill does not change (49% vs 30%). Report P1 by arm, not pooled.

## Hypothesis checks after the full run (2026-12-14)

Three hypotheses for the two full-run problems (status-quo attrition, P1 depending on the rule shown), each drawn from a failure mode in the foundational notes. Each run used the same 60 holdout profiles under both rules (120 calls) and changed one thing (one `generate.py` hypothesis switch). Run 4 used the unchanged prompt and adds the retention check and P1-by-arm reporting; it is also the control. Check f (same prompt, earlier) gives the run-to-run noise: decisions agree 87%, P1 69%. Script: `scripts/checks/compare_hypothesis_checks.py`; table: `outputs/gpt4/hypothesis_checks/comparison.csv`.

**Retention target (new).** CDS 2025-26: first-year retention 68.1% (B22) and six-year graduation 59% (2019 cohort). Students still enrolled after year 1 graduate at USU about 87% of the time (0.59 / 0.681), so about 4.7% of continuing students leave per year if the rest leave evenly over three more years. The band runs from 3% to 13.4% (13.4% = every remaining departure in one year). This is a derived figure, not an observed continuing-student rate.

| Run | Hypothesis (source) | Change | Status-quo leave (95% CI) | Leave if current bill not covered / covered | P1 share preferring Model A, current-bill arm vs Model A arm | Same P1 in both arms |
|---|---|---|---|---|---|---|
| 4 (control) | none | retention check + P1 by arm | 20.0% (11.8–31.8) **fails** | 39% / 0% | 38% vs 15% (gap 0.23) | 43% |
| f (earlier control) | none | none | 21.7% | 42% / 0% | 35% vs 18% | 47% |
| 1 | Context inconsistency: profile money limits cannot cover the bill the student already pays; "never exceed" makes the model leave (Argyle conditioning context, forward continuity; instruction-following sycophancy) | the current bill counts as covered; limits apply beyond it | **0% (0–6)** | 0% / 0% | 32% vs 18% | 48% |
| 2 | Frictionless exit: transfer is a pure price comparison ("credits assumed accepted"), so a hyper-rational respondent takes the cheaper school (Pew: less uncertainty; WEIRD/national priors) | transfer and stop-out describe their real frictions | 15.0% (8.1–26.1) | 29% / 0% | 33% vs 12% | 38% |
| 3 | Information asymmetry / within-study contamination: only the rule in effect has a personal bill, so P1 anchors on it (prompt/order sensitivity, context contamination) | P1 shows the person's own bill under all three rules | 20.0% | 39% / 0% | **28% vs 33% (gap −0.05)** | **78%** |

All 480 calls valid on the first try ($0.56); alphas stayed at 0.70–0.96 and reverse polarity held in every run.

**What the checks show**

- **H1 supported: it is the main cause of the attrition.** In every run nobody whose current bill is covered leaves; all exits come from the 31 of 60 profiles whose stated limits cannot cover what they already pay (58% of the main sample). With the bill counted as covered, status-quo exits fall from 20% to 0%. Model A exits also fall to 0%: the 17 students whose increase exceeds their room drop a course (47%) or add work, loans or savings. The main run's +2.7-point return gain was driven by HSB students escaping a shortfall under the current schedule; under H1 the return delta is 0, while the credits delta (−0.40) is unchanged.
- **H2 partly supported, minor.** Friction lowers exits among students with a shortfall (39% → 29%), but the decisions agree with the control 90% of the time, inside run-to-run noise.
- **H3 supported for the arm effect, but the fix overcorrects.** With all three bills shown, the arm gap disappears (−0.05, and 0.00 where the bill does not change) and the same person gives the same P1 in both arms 78% of the time (vs 43%). But P1 then picks the person's single cheapest rule 98% of the time (control 47%, chance 33%), so it becomes a bill comparison and no longer measures a structure preference.
- **Run 4.** The retention check fails (20% vs a 4.7% target), and reporting P1 by arm exposes a 23-point gap. That gap also appears where the bill does not change (15 points), so by-arm reporting describes the problem but does not fix it.

## P1 check: preference asked in a separate call (2026-12-14)

`src/p1_separate.py` asks P1 on its own: the persona plus the three structure descriptions, with no bill, no options and no rule in effect. Same 60 holdout profiles, two draws each (seeds 42 and 43): 120 calls, all valid, $0.025. Script: `scripts/checks/compare_p1_check.py`; tables: `outputs/gpt4/hypothesis_checks/p1_check_comparison.csv`, `p1_check_stability.csv`.

| P1 asked … | Current / A / pooled plateau | Picks own cheapest rule (chance 0.33) | Same answer again: three-way kappa | Same answer again: per-credit vs plateau kappa |
|---|---|---|---|---|
| in the bill prompt (run 4) | 0.36 / 0.27 / 0.38 | 0.47 | 0.53 (rerun, same rule); **0.17 under the other rule** | 0.57; **0.20 under the other rule** |
| in the bill prompt, all bills shown (h3) | 0.48 / 0.31 / 0.22 | **0.98** | n/a | n/a |
| in a separate call | 0.30 / 0.13 / 0.57 | 0.24 | 0.36 (other seed) | **0.71** (other seed) |

For reference, the full run's seed-43 replicates agree with the main run at kappa 0.48 (three-way) and 0.59 (per-credit vs plateau).

- **The rule shown no longer matters,** by design, and the answer is not a cheapest-bill pick (0.24, vs 0.98 with bills shown).
- **Per-credit vs plateau is the most stable measure tested** (kappa 0.71). It follows the person's load: 93% of part-time (<12 credit) students prefer per-credit, 9% at 12–14 and 0% at 15+. The reasons cite the student's own load, wish to explore classes and predictability.
- **Current vs pooled plateau is barely identified.** 18 of the 22 seed-to-seed disagreements are between the two plateaus, which differ only in whether fees and differentials are pooled. Fairness no longer relates to P1 (Cramér's V 0.06, vs 0.17–0.22 in the bill prompt).
- The persona now carries the current semester bill (budget fix), the same for both rules; it may anchor P1 slightly toward the status quo.
- **After this check (user decisions, 2026-12-14):** Model B was removed (no public USU source), so P1 is now Current vs Model A, the per-credit vs not comparison that proved most stable here. The budget fix was reverted. P1 is now asked both ways: in the bill prompt with both of the person's bills listed, and in this separate no-bill call. See the test-batch section below.

## Fresh test batch after the revisions (2026-12-14)

After Model B was removed, the budget fix reverted and P1 asked both ways, a new batch of 60 profiles was run:
S1_<COL>_H101–H110, new seeds (offset 2000), never in the main sample or the earlier holdout, 10 per college,
41 resident / 14 nonresident / 5 WUE. Production prompt (seed 42), plus the no-bill P1 call with seeds 42 and 43
(`scripts/checks/batch_v55_report.py`; files in `outputs/gpt4/test_batch_v55/`).

| Check | Result | Main run (1,000) for reference |
|---|---|---|
| Valid answers, first try | 120/120 decisions, 120/120 no-bill P1 ($0.14 + $0.03) | 2,012/2,012 |
| Verification gates | 10/10 pass | 9/10 (gate 4 soft) |
| Alphas (debt, certainty, fairness, credit efficiency, planning stress) | 0.96, 0.84, 0.89, 0.72, 0.71 | 0.96, 0.78, 0.92, 0.78, 0.78 |
| Reverse items all negative | yes (q_10 weakest, −0.30) | yes |
| Return rate, Model A minus Current | +1.7 points (CI −4.0 to +7.4) | +2.7 (0.7 to 4.7) |
| Credits among returners, Model A minus Current | −0.45 (−0.85 to −0.05); −0.67 at 15+ credits | −0.40 |
| Planning stress, Model A minus Current | +0.43 (0.28 to 0.59) | |
| Credit efficiency | +0.17 (0.02 to 0.31) | |
| "Take classes just because they interest me" (q_9) | −0.13 (−0.25 to −0.01) | |
| Status-quo leave rate (benchmark 4.7%, band 3–13.4%) | **20% (11.8–31.8): outside the band** | 26.3% |
| … residents / nonresidents / WUE | 2% / 71% / 20% | 9% / 76% / 30% |

**P1 given bills (in the bill prompt).** When the person's two bills differ (37 people), every answer picks the cheaper
plan (100%). When they are equal (23 people, mostly hold-harmless), the answer follows the plan just shown: 39% prefer
Model A after the Current bill, 74% after the Model A bill, and only 57% give the same answer in both arms. So this
measure restates the bill difference; it is not a stable attitude.

**P1 with no bill (separate call).** 36% prefer Model A. Same answer across seeds 78% (kappa 0.53). It follows the
person's load: 81% of part-time (<12 credit) students prefer Model A, 32% at 12–14 and 15% at 15+. It agrees with the
cheaper plan 73% of the time without seeing a bill. This is the measure to report as the structure preference
(average the two seeds per person).

**Status-quo leaving is a pricing artefact for out-of-state students.** The transfer alternative is priced at the Utah
*resident* rate for everyone (`Competitors.tuition_fees_sem`), so a nonresident paying $13,255 a semester at USU is offered
Weber State at about $3,400. Out-of-state students stay out-of-state at any Utah public school; T4 already holds the
sourced nonresident prices (Weber $8,378–8,578, UVU $9,789, U of U $16,466 a semester). 10 of the 12 status-quo leavers
cite a competitor's net price. Residents leave at 2% here and 9% in the main run, inside or near the benchmark band.
The switch `billing.transfer_price_by_residency` prices transfers at the student's own residency; it was **adopted for
the full run** (user decision, 2026-12-14) after the side check below.

**Side check: transfers priced at the student's own residency** (`outputs/gpt4/test_batch_v55_resfix/`, 120 calls,
$0.15, same seed; only the 16 nonresident and WUE profiles' prompts change):

| | Resident prices for all (production) | Own-residency prices |
|---|---|---|
| Status-quo leave, all | 20.0% (11.8–31.8) | 18.3% (10.6–29.9) |
| … nonresidents (n=14) | 71% | 50% |
| … residents (n=41, prompts identical) | 2% | 7% |
| Return rate, Model A minus Current | +1.7 points | +6.7 points |
| Credits among returners | −0.45 | −0.38 |
| Alphas | 0.71–0.96 | 0.72–0.95 |

- 8 of the 16 nonresident transfers under the current schedule become returns, 7 of them at one fewer course: with a
  realistic transfer price, the cheaper move is to drop a course and stay.
- The resident rows show the run-to-run noise: identical prompts give the same decision 85% of the time (88% same P1).
  Resident leaving at 2–7% is inside or near the benchmark band.
- Nonresident leaving is still high (50%). The transfer option still shows full credit acceptance, no grants and no
  timing cost, and Weber stays about $4,900 a semester cheaper than USU for an out-of-state student.
- The return-rate effect is small and noisy at n = 60 (+1.7 to +6.7 points); the credit reduction and the attitude
  effects are consistent across runs.

## What is deliberately not here

The research team runs the forward and backward continuity checks after the full run. So the pipeline has:
- no ablation arm;
- no blind inference judge;
- no economic-rules scorecard.

The format bake-off also does **not** choose on trait-to-answer correlation (backward continuity), which would bias that later check upward. Trait → construct Spearman correlations are reported for information only.

## Exports for the continuity analyses

`src/fidelity_export.py` writes `outputs/fidelity/`:

- `continuity_ready.csv`: one row per answer from the main run, replicates and drift checks. It holds:
  - every profile attribute, trait levels and z-scores, and the audit demographics;
  - the raw items and each item's display position;
  - the scripted answering style and each item's intended shift (`noise_shift_q_k`), so it can be subtracted or modelled;
  - block, option and label orders;
  - decisions, attempts and retry flag, seed, served model and fingerprint, and the tuning-set flag.
- `spread_diagnostics.csv`: flat-variance checks (item SD, within-person SD, share of 3s and of 1/5, decision and P1 entropy) by arm, college, policy model, block order and format.
- `homogenization.csv`: within-demographic-cell spread, demographic arm vs main arm. A ratio below 1 means stereotype compression.
- `reliability.csv`: Cronbach's alpha per construct, by arm.
- `run_agreement.csv`: replicate vs main run, and drift check start vs end.

## Known limits

- The answering-style noise (G24) is scripted into the prompt, so part of the item variance is injected, not emergent. The bake-off measures each format's natural spread with the noise off.
- Temperature is fixed at the API default for this reasoning model, so spread can only come from the persona and the prompt.
- The model's idea of how students respond to price comes from national text. The USU-specific context (colleges, CDS shares, Utah transfer options, aid rules) narrows this but does not remove it. Marriage, mission history and commuting are not modelled: no USU source gives their shares.
