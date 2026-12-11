# Assumptions and Known Gaps (as built)

This file records what the pipeline assumes where published data ran out. Each entry keeps the ID that code comments,
`config.yaml` and the reports cite (`G18`, `Q6`, `D2` and so on), so you can trace any choice back here.

It replaces the earlier `RESEARCH_OUTSTANDING.md`, which was the research request list used while building the
pipeline. That file is still in git history (`git log --all -- RESEARCH_OUTSTANDING.md`). Every individual decision
the data-preparation and billing steps take is also logged with its ID in `data/billing/billing_audit_log.csv`.

**Scope.** The pipeline now simulates continuing USU Logan undergraduates only (Sample 1, 900 students plus the
archetypes A1–A6). The spec's second sample, Logan-admitted Utah high-school seniors, was removed from the raw
sources, frozen data, code, prompts, schemas (now version 5.2) and reports, together with the SLCC and Snow College
data and the competitor freshman grant rules. Entries that applied only to seniors are kept below and marked
*retired* so the IDs still resolve.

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
| R1 | USU tuition schedules: Current, Model A, Model B | Delivered (T1). Model B corrected (G1) | — |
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
| R12 | Weights (ODA college headcounts) | **Not available.** Weighted campus totals are suppressed | All results are unweighted equal-group comparisons |
| R13 | Nonresident / WUE extension | Delivered (T9). Off by default (`include_nonresident_extension: false`) | Residents only |

## 2. Gaps and the defaults adopted (G)

| ID | Gap | What the pipeline does | Label |
|---|---|---|---|
| G1 | Model B's published rows disagreed on where the plateau starts | Plateau 12–18 credits for every residency. Model B is only used in the optional secondary sweep and in the P1 wording | corrected |
| G2 | USU housing: $9,746 (sourced 2025-26) vs. $9,874 (spec) | $9,746 | verified |
| G3 | Presidential award listed as a percentage award | Treated as a waiver | corrected |
| G4 | No ACT/SAT prior for index- or test-gated awards | Index awards excluded. (The competitor GPA-only grant proxies were senior-only and are retired) | scenario_assumed |
| G5 | S1 household finances missing (family can/will pay, borrowing limit, savings, shift type, payer, dependants) | Authored priors in `data/research/supplement_scenario_assumed_priors.csv` | scenario_assumed |
| G6 | S2 household budgets by income tier missing | Retired: the senior sample (Sample 2) was removed | retired |
| G7 | S1 marginal course type and whether dropping it delays graduation | Authored priors; a delay is 1 semester | scenario_assumed |
| G8 | Differential-program exposure within a college | Authored shares (e.g. Caine Arts in CAS, LAEP in QCANR); all credits billed at the student's division rate | scenario_assumed |
| G9 | Which merit tier a fixed-dollar holder has | Equal shares across the RES_L1–L4 tiers | scenario_assumed |
| G10 | Reference term for excluding students who graduate before Fall 2027 | Counted from Spring 2027; such profiles are redrawn | decision |
| G11 | Humanities as its own stratum or a flag | 6 strata (900 students); Humanities is a 25% flag inside CAS | decision |
| G12 | Transfer-school program availability and credit acceptance | Availability from T4b (G22). Transferred credits are assumed accepted; the degree-timing effect is shown as unknown | scenario_assumed |
| G13 | Transfer-school housing | U of U $19,198; UVU not-with-parents $15,040; Weber State midpoint $6,798 (all away from home). The SLCC proxy and the at-home cost were senior-only and are retired | scenario_assumed |
| G14 | Dixie HS (St. George): nearby colleges are outside the competitor set | Retired: the senior sample (Sample 2) was removed | retired |
| G15 | S2 GPA prior is the CDS *enrolled* distribution, not admits | Retired: the senior sample (Sample 2) was removed. (The HH_01 audit-log entry that also cites G15 still applies) | retired |
| G16 | Question bank missing | Resolved by T10 | resolved |
| G17 | Trait cutpoints and anchor sentences missing | Tertiles at z = ±0.4307. Authored anchors, which must not paraphrase the items. S1 shifts: USU affinity +0.3 SD, certainty sensitivity −0.3 SD | scenario_assumed |
| G18 | Hemelt & Stange measure an institution-level change, not an individual 15→12 drop | Compared with the paired change in P(planned credits > 12) among returners; tolerance 0.07–0.12 | decision |
| G19 | The CDS GPA calibration is circular (the prior is the CDS distribution) | Retired: the senior sample (Sample 2) was removed; the GPA-bin targets are deleted | retired |
| G20 | Need-grant share differs for first-years vs. all full-time | Undergraduates use 0.3715 (all full-time); the first-year 0.2687 share is no longer used | verified |
| G21 | "2025 Senior RCT" could not be found | Retired: the senior sample (Sample 2) was removed; the target is deleted. The rule that bill formatting creates no money remains (FORMAT_CLARITY_NO_LIFT) | retired |
| G22 | Program availability marked "partial" | Not available (all remaining transfer schools are 4-year; a minor is not a program). EXPL is available everywhere | decision |
| G23 | No need-based grants in household budgets | Estimated federal Pell (2026-27 max $7,395, min $740) for the lowest-capacity 37.15% of undergraduates (CDS all-full-time need-grant share). Prorated below 12 credits. Reduces "uncovered" amounts only, not bill changes. Archetypes get $0. Ignores lifetime limits and SAI detail | scenario_assumed |
| G24 | Attitude answers too clean (α 0.95–1.00) | Seeded answering style (none 55% / acquiescent 15% / extreme 15% / midpoint 15%) plus item drifts (20% of items, 10% of those ±2), identical under both rules. Style types from the response-style literature; prevalences and sizes assumed. Causes the 17-row ceiling-gate failure in the full run | scenario_assumed |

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

## 4. Design decisions (D)

| ID | Decision | As built |
|---|---|---|
| D1 | Include Pell and Utah state aid in bills? | Pell is now estimated outside the bill (G23). Utah state aid is not modelled. Bills include institutional gift aid only |
| D2 | How the four toggles are assigned | Drawn per profile and held fixed across both rules. Hold-harmless and the waiver cap 50/50. Shift flexibility from the priors; debt tolerance follows the person's debt-aversion trait |
| D3 | Do the attitude constructs equal the five latent traits? | Yes |
| D4 | Layout of the user prompt | Shared card plus the undergraduate decision section U1–U6 (from T10) |
| D5 | Sex-dependent deferral priors? | Retired: the senior sample (Sample 2) was removed (deferral applied only to seniors) |
| D6 | Where to run | Linux, cross-platform Python, 4 concurrent API calls |
| D7 | OpenAI access | Resolved. The key is injected by the sandbox proxy (never stored in the repo); the model is gpt-6-luna |

## 5. Open items that would most strengthen the results

1. **Weights (R12).** ODA college headcounts would allow campus totals.
2. **Household finances (G5).** These drive absolute return and enrollment rates more than anything else. Survey or FAFSA-based distributions would make levels interpretable, not just differences.
3. **Item benchmarks (R11).** A real distribution of answers to the 15 attitude items would enable the Mode 2 checks and a test of the answering-style assumptions (G24).
4. **Model B pricing.** P1 asks about Model B without a bill. Running `--secondary-sweeps` prices it.
5. **Multi-semester effects.** Hold-harmless expiry, credits earned and time to degree are not simulated.
