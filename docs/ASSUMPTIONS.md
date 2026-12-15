# Assumptions and Known Gaps (as built)

This file records what the pipeline assumes where published data ran out. Each entry keeps the ID that code comments,
`config.yaml` and the reports cite (`G18`, `Q6`, `D2` and so on), so you can trace any choice back here.

It replaces the earlier `RESEARCH_OUTSTANDING.md`, which was the research request list used while building the
pipeline. That file is still in git history (`git log --all -- RESEARCH_OUTSTANDING.md`). Every individual decision
the data-preparation and billing steps take is also logged with its ID in `data/billing/billing_audit_log.csv`.

**Scope.** The pipeline now simulates continuing USU Logan undergraduates only (Sample 1, 1,000 students plus the
archetypes A1–A6). The spec's second sample, Logan-admitted Utah high-school seniors, was removed from the raw
sources, frozen data, code, prompts, schemas (version 5.2 onward; current 5.4) and reports, together with the SLCC and Snow College
data and the competitor freshman grant rules. Entries that applied only to seniors are kept below and marked
*retired* so the IDs still resolve.

**Schema 5.3 (2026-12-11).** Four changes:

1. The USU Common Data Set 2025–26 (`data/research/raw/CDS2025-26.pdf`) is the primary anchor for profile priors (C1–C9 below).
2. Profiles carry a program structure (P1–P3).
3. The attitude constructs were replaced (Q9–Q10).
4. The sample grew to 1,000 students, allocated by CDS degree shares (C6).

**Provenance labels.** Every input row carries `empirically_verified` (a primary source: USU, USHE or institution
pages, the Common Data Set, or a peer-reviewed paper), `scenario_assumed` (authored or estimated where no source
exists) or `deterministic_archetype` (the hand-checked test profiles A1–A6). Results that depend on
`scenario_assumed` inputs should be read as "under these assumptions".

---

## 1. Research inputs

The source files (T1–T10) are in `data/research/raw/`. `src/data_prep.py` checks them against the input contracts and
freezes them to `data/profiles/*_frozen_v1.csv`.

| ID | Input | Status | Effect on results |
|---|---|---|---|
| R1 | USU tuition schedules: Current and Model A | Delivered (T1). T1 also carries the spec's Model B; it is dropped in `data_prep` (F17) | — |
| R2 | USU aid rules and awards | Delivered (T2) | — |
| R3 | Differential tuition and fees by college | Delivered (T3) | — |
| R4 | Transfer-school prices (U of U, UVU, Weber State) | Delivered (T4, T4b). SLCC and Snow College removed with the senior sample | — |
| R5 | Sample 1 frame and priors | Delivered (T5). Household priors assumed (G5, G7–G9) | Absolute levels |
| R6 | Sample 2 feeder schools and priors | Retired: the senior sample (Sample 2) was removed; T6 sheets deleted from the priors workbook (now `T5_profile_priors.xlsx`) | — |
| R7 | A1–A6 archetypes with expected bills | Delivered. Used as the billing oracle in the tests | — |
| R8 | Latent-trait configuration | Correlations and binary traits delivered (T7). Cutpoints and anchor sentences authored (G17) | Attitude items |
| R9 | Likert question bank | Delivered (T10): 15 items, 5 constructs, 1 reverse item each | — |
| R10 | Calibration targets | Delivered (T8): the Hemelt & Stange targets. Senior-only targets (CDS GPA bins, first-year need-grant share, 2025 Senior RCT) removed | Calibration report |
| R11 | Item-level Likert benchmarks | **Not available.** Mode 2 metrics, ACI and the regression step are skipped (Q7) | No external check on attitude distributions |
| R12 | Weights (ODA college headcounts) | **Not available.** Headline reports are unweighted; colleges are sampled in CDS J1 proportions. `university_rollup.py` post-stratifies to published CDS shares instead (U2) | Population totals rest on CDS shares and an independence assumption, not ODA counts |
| R13 | Nonresident / WUE extension | Delivered (T9) and in use: profiles follow the CDS F1 residency mix (C1: 70% resident, 23% nonresident, 7% WUE). The `include_nonresident_extension` flag is unused | Nonresident and WUE students carry larger bills |

## 2. Gaps and the defaults adopted (G)

| ID | Gap | What the pipeline does | Label |
|---|---|---|---|
| G1 | Model B's published rows disagreed on where the plateau starts | Moot: Model B was removed on 2026-12-14 (F17) | retired |
| G2 | USU housing: $9,746 (sourced 2025-26) vs. $9,874 (spec) | $9,746 | verified |
| G3 | Presidential award listed as a percentage award | Treated as a waiver | corrected |
| G4 | No ACT/SAT prior for index- or test-gated awards | Index awards excluded. (The competitor GPA-only grant proxies were senior-only and are retired) | scenario_assumed |
| G5 | S1 household finances missing (family can/will pay, borrowing limit, savings, shift type, payer, dependants) | Authored priors in `data/research/supplement_scenario_assumed_priors.csv` | scenario_assumed |
| G6 | S2 household budgets by income tier missing | Retired: the senior sample (Sample 2) was removed | retired |
| G7 | S1 marginal course type and whether dropping it delays graduation | Authored priors; a delay is 1 semester | scenario_assumed |
| G8 | Differential-program exposure within a college | Authored shares (e.g. Caine Arts in CAS, LAEP in QCANR); all credits billed at the student's division rate | scenario_assumed |
| G9 | Which merit tier a fixed-dollar holder has | Equal shares across the RES_L1–L4 tiers | scenario_assumed |
| G10 | Reference term for excluding students who graduate before Fall 2027 | Counted from Spring 2027; such profiles are redrawn | decision |
| G11 | Humanities as its own stratum or a flag | 6 strata (1,000 students split by CDS J1, C6); Humanities is a flag inside CAS at 10.9% (CDS J1, C7; was an assumed 25%) | decision |
| G12 | Transfer-school program availability and credit acceptance | Availability from T4b (G22). Transferred credits are assumed accepted; the degree-timing effect is shown as unknown | scenario_assumed |
| G13 | Transfer-school housing | U of U $19,198; UVU not-with-parents $15,040; Weber State midpoint $6,798 (all away from home). The SLCC proxy and the at-home cost were senior-only and are retired | scenario_assumed |
| G14 | Dixie HS (St. George): nearby colleges are outside the competitor set | Retired: the senior sample (Sample 2) was removed | retired |
| G15 | S2 GPA prior is the CDS *enrolled* distribution, not admits | Retired: the senior sample (Sample 2) was removed. (The HH_01 audit-log entry that also cites G15 still applies) | retired |
| G16 | Question bank missing | Resolved by T10 | resolved |
| G17 | Trait cutpoints and anchor sentences missing | Tertiles at z = ±0.4307. Authored anchors, which must not paraphrase the items. S1 shift: certainty sensitivity −0.3 SD (the USU-affinity shift was retired with the trait in 5.3) | scenario_assumed |
| G18 | Hemelt & Stange measure an institution-level change, not an individual 15→12 drop | Compared with the paired change in P(planned credits > 12) among returners; tolerance 0.07–0.12 | decision |
| G19 | The CDS GPA calibration is circular (the prior is the CDS distribution) | Retired: the senior sample (Sample 2) was removed; the GPA-bin targets are deleted | retired |
| G20 | Need-grant share differs for first-years vs. all full-time | Undergraduates use 0.3715 (all full-time); the first-year 0.2687 share is no longer used | verified |
| G21 | "2025 Senior RCT" could not be found | Retired: the senior sample (Sample 2) was removed; the target is deleted. The rule that bill formatting creates no money remains (FORMAT_CLARITY_NO_LIFT) | retired |
| G22 | Program availability marked "partial" | Not available (all remaining transfer schools are 4-year; a minor is not a program). EXPL is available everywhere | decision |
| G23 | No need-based grants in household budgets | Estimated federal Pell (2026-27 max $7,395, min $740) for the lowest-capacity 37.15% of undergraduates (CDS all-full-time need-grant share). Prorated below 12 credits. Reduces "uncovered" amounts only, not bill changes. Archetypes get $0. Ignores lifetime limits and SAI detail | scenario_assumed |
| G24 | Attitude answers too clean (α 0.95–1.00) | Seeded answering style (none 55% / acquiescent 15% / extreme 15% / midpoint 15%) plus item drifts (10% of items since 2026-12-14, was 20%; 10% of those ±2), identical under both rules. Style types from the response-style literature; prevalences and sizes assumed. Causes the soft ceiling-gate flags: 17 rows in Run 1, 5 in Run 2, 1 in Run 3 (`RUN_HISTORY.md`) | scenario_assumed |

## 3. Instrument decisions (Q, from the T10 question bank)

| ID | Issue | What the pipeline does |
|---|---|---|
| Q1 | No absorber code for a $0 change | Added `no_change_not_applicable` |
| Q2 | Graduation delay required even when unknown | `null` allowed when the option says the timing effect is unknown; nulls are excluded from delay estimates |
| Q3 | No constraint code for a prerequisite or fixed work shift | Added `academic_timing` and `work_schedule` |
| Q4 | Unknown family preferences | Retired: the senior sample (Sample 2) was removed, along with the parent-constraint trait and `parent_student_conflict_occurred` |
| Q5 | Costs must be comparable across options | The billing engine supplies every option's bill and total price for the same period and housing treatment; the model never does arithmetic |
| Q6 | Which transfer option a continuing student sees | One: the lowest-cost of U of U, UVU and Weber State that offers the student's program, with $0 grants |
| Q7 | No item-level target distributions | Mode 2 metrics are skipped; the verify gates (positive-item mean, variance, coherence) are the distribution checks |
| Q8 | Anchors and cutpoints still missing after T10 | See G17 |

| Q9 | Items must not measure attachment to USU (user request 2026-12-11) | USU affinity, program-fit priority and the "unconditional first choice" flag were retired. `data_prep.py` refuses any item mentioning USU, Logan, attachment, belonging or community. System rule 3 now cites switching costs, not reluctance to leave USU |
| Q10 | Items should cover the policy's trade-offs, K = 15 | 5 constructs × 3 items, 1 reverse each, framed "Under this tuition rule, …" so the paired arms measure attitude change. New constructs: **credit efficiency** (register only for the credits needed to graduate; still take classes outside requirements [reverse]; drop or skip a minor or second major to save money [v5.4 wording, F5]) and **planning stress** (planning feels stressful; plan without worrying about each class's cost [reverse]; spend a lot of time weighing whether each class is worth its cost [v5.4, F5]). Correlations with the other traits are assumed (T7). Micro gate u4: positive-item mean 3.39, all reverse items negative |

## 4. Design decisions (D)

| ID | Decision | As built |
|---|---|---|
| D1 | Include Pell and Utah state aid in bills? | Pell is now estimated outside the bill (G23). Utah state aid is not modelled. Bills include institutional gift aid only |
| D2 | How the four toggles are assigned | Drawn per profile and held fixed across both rules. Hold-harmless and the waiver cap 50/50. Shift flexibility from the priors; debt tolerance follows the person's debt-aversion trait |
| D3 | Do the attitude constructs equal the five latent traits? | Yes. Since 5.3: debt aversion, certainty sensitivity, fairness sensitivity, credit efficiency, planning stress |
| D4 | Layout of the user prompt | Shared card plus the undergraduate decision section U1–U6 (from T10) |
| D5 | Sex-dependent deferral priors? | Retired: the senior sample (Sample 2) was removed (deferral applied only to seniors) |
| D6 | Where to run | Linux, cross-platform Python, 4 concurrent API calls |
| D7 | OpenAI access | Resolved. The key is injected by the sandbox proxy (never stored in the repo); the model is gpt-6-luna |

## 4b. CDS 2025-26 anchoring (C) and program structure (P), schema 5.3

| ID | Prior | CDS item | Value | Status |
|---|---|---|---|---|
| C1 | Residency | F1: 30% of undergraduates from out of state | Resident 0.70; Nonresident 0.2333 / WUE 0.0667 (14:4 split kept from the old placeholder) | total verified, split assumed. F1 counts origin, so students who later became Utah residents still count as out-of-state; billed nonresident share may be overstated |
| C2 | Part-time load | B1: 3,375 / 20,236 degree-seeking part-time | New 9–11 credit band at 0.1668; full-time buckets rescaled. Part-time adds 2 semesters to time to degree (assumed); its baseline option is flagged for award-renewal risk when 2 × load < 24 | verified share, band and extra semesters assumed |
| C3 | Gift aid / need grant | H2 G + H2A N: (3,931 + 5,241) / 16,218; H2 E: 6,025 / 16,218 | Any gift aid 0.5655 (fixed : percentage : waiver kept at 36:3:3); need grant 0.3715 (Pell share, unchanged) | total verified, split assumed |
| C4 | Borrowing | H5: 35% of the 2025 bachelor's class borrowed; H2 M: average need-based loan $4,338 | has_student_loan 0.35 (descriptive); credit-tolerant borrowing ceiling median $4,300 (p10/p90 assumed) | verified |
| C5 | Time to degree | B4–B21, fall 2019 cohort: 995 / 535 / 337 graduated in 4 / 5 / 6 years | 8 / 10 / 12 semesters at 0.533 / 0.287 / 0.180. Replaces the placeholder terms-to-graduation buckets and the class-standing copula | verified; elapsed semesters by standing assumed |
| C6 | College mix (1,000 students) | J1 bachelor's degrees by CIP (majors incl. 2nd majors; rounded) | CAS 46, EEJ 25, HSB 13, ENGR 10, QCANR 4 (of 98 rounded points) × 0.92, EXPL 0.08 → 432 / 235 / 122 / 94 / 37 / 80 | shares verified; CIP-to-college mapping and EXPL share assumed. QCANR is small (37) |
| C7 | Humanities, Caine arts, LAEP | J1 | Humanities 5/46 = 0.109 and arts 3/46 = 0.065 within CAS; LAEP 1/4 = 0.25 within QCANR | verified, coarse (1% rounding) |
| C8 | Audit-only demographics | B1, B2, F1 | Female 0.5358; B2 race/ethnicity incl. nonresident international 0.53%; age 25+ 0.14 (new age_band field). First-generation status stays assumed (no CDS item) | verified |
| C9 | Costs | G1 / G5 (2026-27) | Resident tuition $8,272, nonresident $25,717, fees $793, housing $9,746 already equal T1 × 2; `data_prep.py` now checks this | verified, no bill change |
| P1 | Program structure shares | E1 lists double majors; J1 counts 2nd majors; no counts published | One major 0.65, major + minor 0.27, double major 0.08 | scenario_assumed |
| P2 | What it changes | none | Marginal course is a minor course (35% of minors; delays graduation 30%) or a second-major requirement (40% of double majors; delays 60%); credit-load weights tilt heavier; +1 semester to degree for 20% of minors / 50% of double majors. Shown in the prompt as "program: …" | scenario_assumed |
| P3 | Transfer pricing for part-time students | T4 lacks part-time U of U / Weber rates | The transfer option stays priced at a full-time 12-credit load | decision |

Realized profile shares against each target are in `data/profiles/cds_conformance.csv` (all within ±0.03).

## 4c. Fidelity design (F), schema 5.4

See [`FIDELITY.md`](FIDELITY.md) for the full design and how to read the results.

| ID | Item | Value | Status |
|---|---|---|---|
| F1 | Demographic conditioning arm | 50% of Sample 1 (500, balanced within colleges, seed profile_seed + 21); demographics stay independent of finances | decision (user, 2026-12-14) |
| F2 | Field of study | CDS J1 CIP shares within college; agriculture 0.5 pt assumed; EXPL undeclared | verified except agriculture |
| F3 | Housing / living situation | CDS F1 shares blank, so on-campus G5 figure for all | scenario_assumed |
| F4 | Personality wording | Behavioral, no trait labels; at most 1 shared content word and 0 shared word pairs with the construct's items | decision |
| F5 | q14 / q15 | Rewritten without comparatives: "drop or skip a minor or a second major to save money"; "spend a lot of time weighing whether each class is worth what it costs" | decision |
| F6 | Counterbalancing | Item order, USU/transfer option order, P1 label order and block order (50/50) per person; identical across policy arms | decision |
| F7 | Replicates | 200 profiles × 2 rules, llm seed 43 | decision (user) |
| F8 | Format choice | Bake-off on 60 holdout profiles with noise off; selection rule in `format_bakeoff.py` (no judge, no continuity measure). No format was eligible (debt and fairness alpha about 0.97 in all three); card was chosen (highest spread, fewest tokens) | decision (user, 2026-12-14) |
| F10 | Fairness anchors (high / low) | Softened ("…though when money is tight what you pay still weighs heavily"; "…though a change that hit some students much harder would catch your attention") after holdout variant b (alpha 0.97 → 0.67, noise off). Combined check with noise on: alpha 0.45, low-fairness students average 3.32. The low anchor was then restored to the original wording; check e (drift 10%): alpha 0.85, low-fairness students average 2.04. High stays softened | decision (user, 2026-12-14) |
| F11 | Borrowing in the prompt | Dollar ceiling only; the debt_tolerance label is no longer shown and system rule 2 enforces the ceiling ("never plan to borrow more than the most you will borrow per year; a $0 ceiling means no new loans"). The toggle stays in the data and the analysis | decision (user, 2026-12-14) |
| F12 | P1 "rule in effect" tag | Removed (holdout variant c: the tag did not drive the prefer-the-other-rule pattern) | decision (user, 2026-12-14) |
| F13 | q_7 (cost certainty, reverse) | Reworded from "comfortable registering for classes without knowing exactly what my bill would be" to "would not mind if my bill went up or down somewhat from one semester to another". In holdout check e the moderate certainty anchor ("go ahead and enroll before every number is final") nearly answered the old item, so moderate students agreed more than low students and certainty alpha was 0.56. The new wording passes the overlap guard. Holdout check f: q_7 polarity −0.58, certainty alpha 0.75. The Run 2 start micro gate failed on q_7 polarity with 12 answers (+0.19); the main run went ahead on the check f evidence. In Run 3 the start gate failed on q_10 (+0.07, 12 answers) and the end gate passed; full-run polarity is negative for every reverse item in both runs | decision (user, 2026-12-14) |
| F14 | Hypothesis checks after the full run | H1 (current bill counted as covered) removes the status-quo attrition (20% → 0%); H2 (exit friction) has a small effect; H3 (all three bills in P1) removes the arm effect but makes P1 a cheapest-bill choice (98%). Retention target: 4.7% status-quo leave (band 3–13.4%), derived from CDS B22 and six-year graduation. Variants are opt-in (`--hypothesis`); the production prompt is unchanged pending a decision | evidence (holdout checks, 2026-12-14) |
| F15 | Budget consistency (h1) in production | Adopted briefly on 2026-12-14, then **reverted** the same day: the decision prompt stays as in the main run (+2.7-point return effect), and the level of leaving is reported against the retention benchmark (F18) instead. h1 remains an opt-in variant (`--hypothesis h1_budget`) | decision (user, 2026-12-14) |
| F16 | P1 measured twice | (1) In the bill prompt, each arrangement lists the person's own net bill at the usual load under both plans (identical in both arms), so P1 reads as "preference given your bills". (2) A separate call with the persona and the two descriptions only, no bill (`src/p1_separate.py`, seeds 42 and 43), the "structure preference". Holdout evidence: bills in P1 removed the arm effect (h3); the separate call had no arm effect and was stable for per-credit vs not (kappa 0.71) | decision (user, 2026-12-14) |
| F17 | Plans studied | Current Schedule vs Model A only, the two plans USU has published. Model B (pooled plateau) had no public USU source and was removed from prompts, design, schemas, config and analysis; the raw T1 rows are kept and dropped in `data_prep` | decision (user, 2026-12-14) |
| F18 | Retention benchmark | Status-quo leave target 4.7% (band 3–13.4%): even yearly attrition after year 1 that reproduces CDS 2025-26 B22 first-year retention (68.1%) and the 59% six-year graduation rate; the upper bound puts all that attrition in one year. Reported in the calibration audit as a soft benchmark, not a gate; decisions are not tuned to it | decision (user, 2026-12-14) |
| F19 | P1 wording | Each arrangement states its mechanism and who pays: under Model A most fees and all undergraduate program differentials are pooled into the per-credit price, so every program pays the same rate and the former differentials are shared by all students | decision (user, 2026-12-14) |
| F20 | Transfer prices by residency | Found 2026-12-14 in the test batch: the transfer alternative was priced at Utah resident rates for every student, so nonresident and WUE students saw in-state prices elsewhere. `billing.transfer_price_by_residency: true` uses the sourced T4 nonresident prices (WUE line where T4 has one, at U of U). **Adopted for the full run** (side check: nonresident status-quo leaving 71% → 50%). Run 2 (2026-12-14) used the pre-fix prices; Run 3 (2026-12-15) used the fix: nonresident status-quo leave 75.9% → 56.4%, WUE 29.9% → 7.8% | decision (user, 2026-12-14) |
| F9 | Removed | Ablation arm, blind inference judge, economic-rules scorecard (the team runs continuity checks itself) | decision (user) |

## 4d. University-scale rollup (U), `src/university_rollup.py`

Added 2026-12-15 after Run 3 (user choices in brackets). Every input, with its source or ASSUMED label, is also written
to `outputs/policy_reports/university_rollup/inputs.csv`.

| ID | Item | As built | Status |
|---|---|---|---|
| U1 | Population | 15,166 = CDS 2025-26 B1 continuing degree-seeking undergraduates (full-time 12,615 + part-time 2,551). USU-wide (all campuses); no Logan-only count is published in a readable form (the ODA dashboards are interactive), so totals are an upper bound for Logan [continuing UG only] | verified count; Logan share unknown |
| U2 | Weights | Post-stratified to college × residency cells: T5 college share (CDS J1) × residency mix (CDS F1 70/30; Nonresident:WUE 14:4 assumed, C1). No joint count exists, so the two margins are treated as independent. A college's two out-of-state cells are pooled when one has n < 5 (QCANR: WUE n = 1) [college × residency] | shares verified; independence and split assumed |
| U3 | Leave recalibration | One common log-odds shift d makes the weighted status-quo leave rate equal the 4.7% benchmark (F18). The same d is applied to each residency group under both plans, preserving the simulated odds ratios. Stayers and leavers are reweighted to the shifted rates. In Run 3, d = −2.01 (resident leave 10.5% → 1.5%, nonresident 57% → 15%), and the Model A retention gain falls from +606 to +108 students. Raw totals are reported alongside [recalibrate, odds shift by residency] | decision (user, 2026-12-15) |
| U4 | Time horizon | One academic year = 2 × the Fall 2027 semester; spring choices repeat fall; no cohort compounding [one year] | decision |
| U5 | Views | Static (usual loads, no behavior change) and behavioral (simulated choices), side by side [both] | decision |
| U6 | Revenue definition | Net = tuition + mandatory fees + differential − institutional gift aid − hold-harmless credit (Pell not subtracted, state aid not modelled). Model A replaces mandatory fees with a $193/semester model fee and folds the rest into tuition, so the fee-line change is a reclassification inside net revenue | as billed |
| U7 | Organizational conversions | Student FTE = SCH / 15 (ASSUMED; CDS G2 full-time band 12–18). Faculty FTE = student FTE / 20 (CDS I-2). Class sections = SCH / 3 credits per section (ASSUMED) / 28.6 average section size (CDS I-3 Fall 2025 bin midpoints; the open 100+ bin set to 150, ASSUMED). Linear; real staffing moves in whole sections and with lags | mixed |
| U8 | Housing and dining | $9,746/yr (CDS G1). No on-campus share for continuing undergraduates is published (CDS F1 blank), so the effect is a sensitivity at 10% / 20% / 30% and is never in the headline. It assumes vacated beds are not refilled from the waitlist (an upper bound) | rate verified; shares assumed |
| U9 | Uncertainty | Stratified bootstrap over students within cells (1,000 draws; d re-solved in each), plus a replicate-noise band: the change in each total when the seed-43 replicate answers replace the main answers for the 200 replicate students | decision [CI + replicate band] |
| U10 | Graduation delay | Model-reported `graduation_delay_semesters` and the profile-implied delay (dropped course × the marginal course's delay). In Run 3, 214 of the 216 students whose dropped course would delay graduation kept it under both plans, so both measures are about 0 | as built |

## 5. Open items that would most strengthen the results

1. **Enrollment by college, class standing, minors and double majors (R12).** The CDS publishes degree shares only. ODA headcounts by college, standing and program structure would replace C6, the class-standing placeholder and P1.
2. **Household finances (G5).** These drive absolute return and enrollment rates more than anything else. Survey or FAFSA-based distributions would make levels interpretable, not just differences.
3. **Item benchmarks (R11).** A real distribution of answers to the 15 attitude items would enable the Mode 2 checks and a test of the answering-style assumptions (G24).
4. **Confirmation that Model A folds every undergraduate differential.** T3 says the differentials are folded into the Model A base; the wording says "all undergraduate program differentials". If USU keeps some (e.g. LAEP), the Model A bills for those programs are too low.
5. **Multi-semester effects.** Hold-harmless expiry, credits earned and time to degree are not simulated.
6. **Status-quo retention is still miscalibrated after Run 3.** Simulated status-quo leave is 21.1% against the 4.7%
   benchmark (F18), driven by nonresidents (56%). Hypothesis check h1 (current bill counted as covered) removes it
   but was reverted (F15). Until this is resolved, levels need the U3 recalibration and paired differences are the
   safer read.
7. **Logan-only enrollment and an on-campus housing share (U1, U8).** Either would turn the rollup's upper bounds and
   housing sensitivity into point estimates.
