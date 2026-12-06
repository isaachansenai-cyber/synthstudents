# Research Outstanding — USU Logan Fall 2027 Tuition Redesign Pipeline (V5.1)

**Purpose.** This file lists all research and data inputs that the V5.1 build spec assumes but does not supply. Each item gives the exact file, the fields and types, how it will be checked, where to source it, and what happens if it can't be found. The code will be built against these contracts. A deliverable that doesn't match its contract fails `data_prep.py`.

**Status as of 2026-12-06:**
- **R7 received:** `data/research/continuing_archetypes_a1_a6.json`. It is internally consistent. Its open flags are listed under R7.
- **D1–D7 accepted** with their defaults. D6: build and run on the Linux sandbox. D7: an OpenAI key was provided, but `api.openai.com` is currently blocked by the sandbox network proxy (CONNECT 403).
- **T1–T6 received** and stored in `data/research/raw/`. They cover R1–R6. All probability groups sum to 1 ± 0.005 and every T1 row adds up. Remaining gaps are in §G below.
- **T7, T8, T4b (program availability), T9 received** (all stored in `data/research/raw/`). R10 and R13 are covered. R8 is partly covered: the correlation matrix (PSD, min eigenvalue 0.63) and the binary traits arrived, but the **cutpoints and the 15 anchor sentences are missing**.
- **Still open:** **R9 question bank (not delivered in any file)**, the R8 anchors/cutpoints, and R11 benchmarks (optional, so Mode 2 is skipped). §G items have defaults. Added items:

| # | Gap | Default if unanswered |
|---|---|---|
| G16 | ~~**R9 question bank missing entirely**~~ **RESOLVED by T10** (see §Q) (K items × 5 constructs, reverse-coded flags). This blocks the prompts and the micro-test gate. | Claude authors 20 items (4 per construct, 1 reversed each), tagged `scenario_assumed`, for review |
| G17 | **R8 cutpoints and LOW/MODERATE/HIGH anchors missing.** The S1/S2 mean shifts are recommended but not quantified. | Tertile cutpoints ±0.4307. Claude authors the 15 anchors. S1 mean shift +0.3 SD usu_affinity, −0.3 SD certainty_sensitivity |
| G18 | **Hemelt & Stange measures something different.** It estimates institution-level P(attempt >12 cr), −7.5 pp, not an individual 15→12 drop. | Compare the paired change in P(planned credits >12) among returners; tolerance 0.07–0.12 |
| G19 | **The CDS GPA calibration is circular.** The S2 GPA prior *is* the CDS enrolled distribution, so matching it proves little. | Report it as a diagnostic, not a pass/fail check |
| G20 | **Need-grant share:** 0.2687 is first-year only. For all full-time undergrads it is 0.3715, but S1_aid_mix uses 0.2687. | Use 0.3715 for S1 and 0.2687 for S2 |
| G21 | **"2025 Senior RCT" not found.** | Dropped as a calibration target. Kept as a design assertion (formatting adds no money) |
| G22 | **Program availability "partial"** and the missing EXPL row. | 2-year colleges partial = available (transfer pathway); 4-year partial = not available; EXPL = available everywhere |
| G23 | **No need-based grants in household budgets** (approved option b, 2026-12-06). | Federal Pell estimate: 2026-27 max $7,395 / min $740 (FSA GEN-26-01). Recipients = lowest family_can_pay share per sample (S1 0.3715, S2 0.2687, the CDS need-grant shares, so that calibration is now by construction). Lowest half of recipients get the max, rest taper to the min. Prorated min(1, credits/12). Enters "uncovered" amounts, not the institutional net bill (deltas and A1-A6 oracle unchanged). Archetypes Pell = 0. Ignores lifetime-eligibility limits and SAI detail. scenario_assumed |
| G24 | **Attitude answers too clean** (alpha 0.95-1.00 on gpt-6-luna; user request 2026-12-06). | Seeded per-person answering style (none 0.55 / acquiescent 0.15 / extreme 0.15 / midpoint 0.15) plus item drifts (each item 20%, 10% of those +/-2), stated in the prompt. Keyed to synthetic_id, so identical under every policy arm. Style types follow the documented response-style literature (Paulhus 1991; Baumgartner & Steenkamp 2001; Weijters et al. 2010; Krosnick 1991); the prevalences and magnitudes are scenario_assumed. Calibration (40 profiles x 2 arms): 88% of instructed shifts moved the right way; alpha 0.95-0.99 -> 0.88-0.94; Logan share unchanged; decision agreement 81% vs 88% run-to-run without noise. Tunable in config attitude_noise | scenario_assumed |

## §G — Gaps remaining after T1–T6 (2026-12-06)

**Resolved by T1–T6:** Model A non-linearity (piecewise rates: $296.08/cr up to 12 cr, $253.67/cr at 13–15, $192.67/cr above 15, back-solved from published anchors). Differential tuition folded into the Model A base (cited to usu.edu/president/tuition-model). Model A $193 building fee replacing current student fees. U of U "$10,480" clarified as tuition and fees. SLCC credit structure and nonresident rate verified. Weber upper-division threshold is 60+ credits (not >60 as the spec says). College list: CAS, QCANR, HSB, ENGR, EEJ, EXPL. Pell/state aid are not modeled (D1).

| # | Gap | Default if unanswered |
|---|---|---|
| G1 | **Model B is inconsistent.** Its scenario text says the plateau is 12–18 cr at $5,407. The resident row at 12 cr is $4,646 (plateau starts at 13), but the nonresident row at 12 cr is $16,729 (plateau starts at 12). | **Revised after T10:** plateau 12–18 for all residencies (matches the T1 scenario text, the nonresident rows and the P1 wording). Resident and WUE 12-cr rows will be corrected to $5,407 / $8,014. Secondary sweep only. |
| G2 | **USU housing:** $9,746 (T4/archetypes, 2025-26 Fast Facts/CDS) vs. $9,874 (spec, labelled 2026-27). | $9,746 (sourced) |
| G3 | **Presidential award type:** T2 lists `percentage_of_eligible_tuition` 100%, but the spec and A6 say `waiver`. | Treat as `waiver` |
| G4 | **No eligibility rule for index awards** (USU Presidential/Deans) and **no ACT/SAT prior.** UVU, Weber and Snow tiers also need test scores. | Need an S2 ACT prior conditional on GPA. Otherwise index awards are excluded and competitor test-gated tiers fall back to the GPA-only lower tier. |
| G5 | **S1 household/finance priors missing:** P(fixed_shift), family_can_pay, family_willing_to_pay, borrow max, emergency buffer, dependent_children, primary_payer. Only work hours and has_loan are given. | Required (scenario_assumed OK) |
| G6 | **S2 household budgets conditional on income tier missing.** Only the income-tier distribution per school is given. Same 7 variables as G5, plus P(fixed_shift). | Required (scenario_assumed OK) |
| G7 | **S1 marginal course:** P(role = required_prerequisite / elective / gen_ed) and P(delays graduation) by college and standing. Only value-per-credit is given. | Required (scenario_assumed OK) |
| G8 | **S1 differential exposure:** P(student in a differential program within the college), e.g., the Caine Arts share of CAS. Also the number of differential credits. | Upper-division credits = all credits if completed_credits_gt60, else 0; P(Arts in CAS) needed |
| G9 | **S1 award tier for fixed_dollar holders:** which ladder amount ($1,500–$5,000, Deans $7,500). | Equal shares across the RES_L1–L4 tiers |
| G10 | **`terms_to_graduation` reference term** is not stated, so the pre-Fall-2027 exclusion is ambiguous. Is "≤2" counted from Fall 2026? | Counted from Spring 2027, so ≤1 term = excluded |
| G11 | **Humanities stratum:** 6 strata (N=900) or 7 with CAS_HUM (N=1,050)? If 6, the P(humanities) share within CAS is needed for the flag. | 6 strata, with the CAS_HUM share needed |
| G12 | **Competitor `program_available` / `credits_accepted`** (concurrent-credit transfer) not provided. | program_available = true; CE credits accepted in full at Utah publics |
| G13 | **SLCC living cost** is blank (commute only). | Use the U of U "living with parents" $13,000 as a proxy, flagged |
| G14 | **HS09 Dixie (St. George):** its realistic local options (Utah Tech, SUU) aren't in the 5-competitor set, and listed competitors are 4–5 hours away. | Keep, flagged; or swap the school |
| G15 | **S2 GPA prior is the CDS enrolled-student distribution,** not admits (selection bias). The HH_01 `hh_years=1` doesn't match the toggle name "2yr" (only matters if multi-term bills are modeled). | Accept, flagged |

## How to read this

| Field | Meaning |
|---|---|
| **Priority** | **P0** blocks building or running Phase 1 (billing and profiles). **P1** blocks the GPT-4o micro-test and full run. **P2** is optional or conditional (unlocks Mode 2, weighting, or extensions). |
| **Consumer** | The `src/*.py` module that reads the item. |
| **Provenance** | Every row of every deliverable must carry `provenance ∈ {empirically_verified, scenario_assumed, deterministic_archetype}` and a `source_citation` (URL or document plus page/table, and an access date). `empirically_verified` requires a primary source: a USU, USHE, or institution PDF or webpage, the CDS, or a peer-reviewed paper. |
| **Fallback** | What the pipeline does if the item can't be obtained. A fallback is allowed only where one is listed. |

Global formatting rules:
- CSVs are UTF-8 (`utf-8-sig` tolerated on read). Dollars are plain numbers with no `$` or commas. Rates are decimals (0.50, not 50%).
- Terms use the form `YYYY_FA` / `YYYY_SP` / `YYYY_SU` (e.g., `2027_FA`).
- Each `.xlsx` workbook must contain only the sheets named below.

---

## Summary checklist

| ID | Deliverable | Priority | Consumer | Blocks |
|---|---|---|---|---|
| R1 | USU Logan tuition schedules: Current, Model A, Model B (resident, nonresident, WUE, part-time) | **P0** | billing_engine | All billing |
| R2 | USU aid rules: Fall 2027 freshman awards, continuing awards, waivers, renewal, hold-harmless, Pell treatment | **P0** | billing_engine | All net bills |
| R3 | USU differential tuition and course/program fees by college | **P0** | billing_engine | Sample 1 bills |
| R4 | Competitor price table completion (U of U, UVU, Weber, SLCC, Snow) incl. per-credit, housing, auto-merit | **P0** | billing_engine | Sample 2 bills |
| R5 | Sample 1 frame: exact 2025 college list and within-college priors | **P0** | build_profiles | Sample 1 |
| R6 | Sample 2 frame: 10 feeder schools, admit-senior priors, household budget priors | **P0** | build_profiles | Sample 2 |
| R7 | A1–A6 deterministic archetypes with hand-computed expected bills | **P0** | billing_engine gate | Step 5B check |
| R8 | Latent trait config: 5×5 correlation matrix, cutpoints, verbal anchors, HSLS binaries | **P1** | generate_traits | Prompts |
| R9 | Likert question bank (K items × 5 constructs) | **P1** | question_bank | Micro-test |
| R10 | Calibration targets (Hemelt & Stange, USU CDS 2025–26, "2025 Senior RCT") | **P1** | aggregate_policy | Calibration report |
| R11 | Empirical Likert benchmarks | P2 | compute_metrics (Mode 2) | JSD/L1/ACI/OLS |
| R12 | Optional weights: ODA headcounts, 3-cohort school admit/yield | P2 | aggregate_policy | Weighted totals |
| R13 | Nonresident/WUE extension data | P2 | billing_engine | `--include-nonresident` |

Design decisions that aren't research but are also unresolved are listed in §D at the end.

---

## R1 — USU Logan tuition schedules (P0)

**File:** `data/research/research_billing_rules.xlsx`, sheet `tuition_schedules`
**Consumer:** `billing_engine.py`

### Gaps in the spec
1. **Current_Schedule decomposition.** The spec gives a base of **$4,532/sem** but "typical paid" amounts of **$4,810 at 12 cr** and **$4,874 at 15 cr**. Under a flat 12+ plateau those two shouldn't differ. Identify each component (tuition, mandatory student fees, differential, course fees) that produces $4,810 and $4,874.
2. **Part-time rates below 12 credits (Current_Schedule).** These are needed because minus-one-course takes a 12-cr student to 9 cr, and `return_drop_below_full_time` is a valid decision. Provide the per-credit rate for each credit count from 1 to 11.
3. **Model_A_Per_Credit exact formula (Dec 3, 2026 draft).** Spec values are 12 cr = $4,646 and 15 cr = $5,407, which imply ≈$253.67/cr and a base of ≈$1,602 including the $193 fee. *This is inferred, not sourced.* Get the base charge, the per-credit rate, the $193 fee definition (per semester? mandatory?), whether there is a credit cap (e.g., per-credit stops at 18?), and how charges apply from 1 to 21 cr.
4. **Model_B_Pooled_Plateau.** The spec names it but **never defines it**. Get the plateau range, the pooled rate, and its source (draft memo or presentation).
5. **Nonresident under Current and Model A.** The spec gives $13,255/sem (current) and deltas of +$808 (12 cr) and +$3,205 (15 cr) under Model A. Get the full nonresident base and per-credit rates.
6. **WUE.** Confirm 150% of the resident rate under both models, whether the $193 fee is multiplied by 1.5, and whether WUE applies to continuing students.
7. **Source document.** Give the citation for the "Dec 3, 2026 Draft" and the "UBHE vote March 31, 2027".

### Contract (one row per policy_model × residency × credit count)
| Column | Type | Allowed / rule |
|---|---|---|
| policy_model | str | `Current_Schedule`, `Model_A_Per_Credit`, `Model_B_Pooled_Plateau` |
| residency | str | `Resident`, `Nonresident`, `WUE` |
| credits | int | 1–21 (all 21 rows required per model × residency) |
| tuition_usd | float | ≥ 0, per semester |
| mandatory_fees_usd | float | ≥ 0, per semester (separate from the Model A $193 fee) |
| model_fee_usd | float | e.g., 193 under Model A, else 0 |
| total_pre_aid_usd | float | Must equal the sum of the three columns above (±0.01) |
| provenance, source_citation | str | See global rules |

**Validation:** Current_Schedule total must be identical for credits 12–18 (excluding differential). Model A must be strictly increasing in credits. Resident Model A minus Current must equal **−164** at 12 cr and **+533** at 15 cr ±1 (these are the spec's typical-student deltas). If the source contradicts this, the spec value is wrong: flag it and don't force a match.
**Fallback:** None for Current and Model A. Model B may be marked `scenario_assumed` and kept as a secondary sweep only.

---

## R2 — USU institutional aid rules (P0)

**File:** `research_billing_rules.xlsx`, sheets `aid_awards`, `aid_rules`

### Gaps
1. **Fall 2027 resident freshman GPA-only awards.** The spec lists 3.95–4.00 = $5,000, 3.80–3.94 = $3,500, 3.60–3.79 = $2,500, 3.50–3.59 = $1,500, <3.50 = $0. Confirm with a primary source and confirm these are **annual** amounts. Are they renewable for 4 years or 1 year? What are the renewal GPA and credit minimums?
2. **Nonresident Fall 2027 freshman awards**, needed for R13 only.
3. **Continuing-student institutional aid** (Sample 1). Which award types continuing students hold and their typical dollar amounts, the shares on fixed-dollar vs. percentage-of-tuition vs. waiver, and renewal floors (`min_credits_for_renewal`, usually 12 or 15?).
4. **Waivers.** Presidential and Premier Scholar: do they cover tuition only, or tuition plus fees? How do they behave under per-credit pricing? Does `capped_at_12_credits` mean the waiver covers at most 12 credits' worth of Model A tuition?
5. **Percentage awards.** A real example of a percentage-of-tuition award at USU and its "eligible tuition" base (does it include differential? the $193 fee?).
6. **`hold_harmless_2yr_continuing`.** Is this a real proposal in the Dec 3 draft or a hypothetical? Define whether it caps the increase at $0 or at the old bill, whether it applies at the student's baseline credits or any load, its duration, and who qualifies.
7. **Pell / federal / state aid treatment.** The spec's `aid_type` covers **institutional** gift aid only. Decide (D1) whether Pell and Utah state aid are netted into the bills. If yes, add a Pell eligibility prior to R5 and R6.
8. **Offer certainty.** For each award, is `offer_certainty_type` `four_year_renewable` or `one_year_conditional`? Gate 5's certainty penalty depends on this.

### Contracts
`aid_awards`: `award_id, sample_scope (S1|S2|both), residency, aid_type (fixed_dollar|percentage_of_eligible_tuition|waiver|no_gift_aid), gpa_min, gpa_max, amount_usd_annual (fixed_dollar), pct (percentage), covers (tuition|tuition_and_fees), min_credits_for_renewal, renewal_gpa_min, offer_certainty_type, provenance, source_citation`
`aid_rules`: one row per rule (`rule_id, applies_to, formula_text, parameters_json, provenance, source_citation`) for hold-harmless, the waiver cap, renewal-floor behavior when dropping below the floor, and WUE residency establishment.

**Validation:** GPA bands are contiguous and non-overlapping on [0, 4.00]. Every `aid_type` has at least one award row.
**Fallback:** Continuing-student mix may be `scenario_assumed` (spec Gap 3), but **fixed_dollar, percentage, waiver and no_gift_aid must all appear**.

---

## R3 — Differential tuition and course fees by college (P0)

**File:** `research_billing_rules.xlsx`, sheet `differential_fees`

### Gaps
- Which 2025 colleges and programs charge differential tuition, the per-credit rate, any caps, and how it is treated under Model A and B (unchanged? folded in?).
- The typical number of differential-bearing credits per student by college and class standing (also R5 Gap 2).

**Contract:** `college_id, program (optional), diff_rate_per_credit_usd, diff_cap_usd_per_sem, applies_under (all|current_only|...), provenance, source_citation`
**Fallback:** `scenario_assumed` rates, flagged in report footers (spec §2.4, Gap 2).

---

## R4 — Competitor price table completion (P0)

**File:** `data/research/research_competitor_prices_2026_27.csv` (extend Table 2.1)

### Gaps by institution
| Institution | Missing |
|---|---|
| U of Utah | **Per-credit structure**: base charge plus per-credit rate, per-semester fees, totals at 12 and 15 cr. The spec gives $10,480/yr as "on-campus COA", which looks like tuition and fees, not COA. Clarify and add on-campus housing and food. |
| UVU | Per-semester split of the $6,873.10/yr (15 cr). Rate below 12 cr. Commuter vs. on-campus housing cost. |
| Weber State | Confirm the 11–18 plateau. Per-semester figures. Exact rule for the >60-credit upper-division bump. Housing. |
| SLCC | **Credit structure not retrieved.** Get the per-credit or plateau schedule. Nonresident rate (required for R13). SLCC has no housing, so commute only. |
| Snow College | Confirm $2,297.25/sem is tuition plus fees at 12–18 cr. Housing and food (Ephraim/Richfield). |
| All five | **Automatic freshman merit awards for Utah residents** (GPA tiers and amounts) so `competitor_grants_usd` isn't $0 by default. Also renewal terms and a source for each. |
| All five | Program-availability flags for the 2025 USU college families (e.g., an agriculture program at SLCC = no). Coarse yes/no per college family is enough. |

**Contract (long format, one row per institution × residency × credits × component):**
`institution_id (USU_Logan|U_of_U|UVU|Weber_State|SLCC|Snow_College), academic_year (2026_27), residency, credits, component (tuition|fees|housing_food|auto_merit_award), amount_usd, period (sem|yr), applies_condition (e.g., "completed_credits>60"), provenance, source_citation`

**Validation:** Every institution has resident tuition and fees at 12 and 15 cr. The 2.1 values in the spec are reproduced within ±$1, or the discrepancy is documented.
**Fallback:** The flat-equivalent assumption for SLCC is allowed (spec Gap 5) and must be logged in `billing_audit_log.csv`. Competitor merit awards can fall back to $0 only if tagged `scenario_assumed`.

---

## R5 — Sample 1 frame and within-college priors (P0)

**File:** `data/research/research_profile_priors.xlsx`, sheets prefixed `S1_`

### Gaps
1. **`S1_colleges`.** The exact list of USU's **2025 college consolidation**: official names and a stable `college_id`. Confirm DVM is the only exclusion and confirm the Exploratory / University-Level slot. List which departments make up the Humanities subgroup inside Arts & Sciences. *The spec says "6-college" but sizes N as 900–1,050 (6–7 strata × 150). Confirm the count.*
2. **`S1_credit_load`.** Per college, P(baseline credits ∈ {12, 13–14, 15, 16+}) for continuing Logan undergrads. Optionally split by residency.
3. **`S1_residency`.** Per college: P(Resident, Nonresident, WUE).
4. **`S1_class_standing`.** Per college: P(So, Jr, Sr). Also P(completed_credits > 60).
5. **`S1_grad_term`.** Distribution of `expected_graduation_term` by class standing, and the share graduating before 2027_FA (excluded from the denominator).
6. **`S1_aid_mix`.** Per college (or campus-wide): P(aid_type) across the 4 types, plus award-amount bands. Calibrate to CDS H2 (1,136/4,228). Define exactly what this CDS ratio measures.
7. **`S1_work_finance`.** Work hours/week distribution. P(fixed_shift job). Emergency buffer, family contribution, and borrowing priors for continuing students.
8. **`S1_marginal_course`.** Per college: the share of "one fewer course" cases that are a required prerequisite (and so delay graduation) vs. an elective/gen-ed, plus typical credits per course (3 assumed; confirm whether 4-cr labs matter).

**Contract (long format):** `sheet, college_id, variable, category, probability (or p10/p50/p90 for continuous), provenance, source_citation`
**Validation:** Categorical probabilities for each college × variable sum to 1 ± 0.005. No college is missing any variable.
**Fallback:** Items 2–8 may be `scenario_assumed` (ODA data is deferred). **Item 1 has no fallback.**
**Candidate sources:** USU Office of Data Analytics (ODA) public dashboards, USU CDS 2025–26, USHE data books, USU catalog and college pages.

---

## R6 — Sample 2 frame: feeder schools and admit priors (P0)

**File:** `research_profile_priors.xlsx`, sheets prefixed `S2_`

### Gaps
1. **`S2_schools`.** Exactly 10 Utah public high schools, chosen to contrast on four dimensions. Per school: `school_id (HS01–HS10), name, district, city, drive_time_to_logan_min, can_live_at_home_logan (bool), admit_volume_tier (L/M/H), historical_yield_tier (L/M/H), district_affluence_tier (L/M/H), median_household_income_usd (ACS/EDGE), primary_competitors (1–3 institution_ids), drive_time_to_each_competitor_min`. Include a short selection rationale showing coverage of the contrast grid: at least one Cache Valley school, Wasatch Front north and south, rural central/southern, and a mix of affluence levels.
2. **`S2_gpa`.** Distribution of unweighted HS GPA among **Logan admits** from each school (or the statewide admit pool). It needs density around the 3.50/3.60/3.80/3.95 cliffs, because ±0.03 cliff flags need mass there.
3. **`S2_offers`.** P(offer = $0) and the offer distribution conditional on GPA. Also `offer_provenance` categories (published tier vs. need-based vs. departmental).
4. **`S2_concurrent`.** Distribution of degree-applicable concurrent-enrollment credits (0, 1–15, 16–30, 31+) and P(>60 cr equivalents). This affects the Weber >60 bump and time-to-degree.
5. **`S2_household`.** Priors **independent of district affluence** (spec rule): family_can_pay_range, family_willing_to_pay_range, student_willing_to_borrow_max, work_hours_per_week, emergency_buffer_usd, dependent_children, primary_payer. Give p10/p50/p90 for each, by household income band, with the income-band distribution per school drawn separately.
6. **`S2_deferral`.** P(planned_deferral_non_price) for Utah seniors (e.g., religious mission or service deferrals), possibly by sex. **Sex is audit-only and must not reach the prompt.** If deferral depends on sex, apply it upstream as a prior only and confirm this doesn't violate the zero-leakage design (D5).

**Contract:** Same long format as R5, with `school_id` in place of `college_id`.
**Fallback:** Items 2–6 may be `scenario_assumed`. Item 1 needs real school identities and real drive times and incomes.
**Candidate sources:** USHE High School Feedback Reports, NCES EDGE / ACS 5-year, Utah State Board of Education school profiles, USU admissions profiles, Google/OSRM drive times (document the method).

---

## R7 — A1–A6 deterministic archetypes (P0)

**File:** `data/research/continuing_archetypes_a1_a6.json`
**Consumer:** `billing_engine.py --validate-schema` (gate: "A1–A6 deltas exact")

### Gap
The spec mentions A1–A6 but only defines A6 (Presidential/Premier waiver). Six fully specified continuing-student profiles are needed. Together they must cover:

| Required coverage | Suggested archetype |
|---|---|
| fixed_dollar at 15 cr (big Model A increase) | A1 |
| percentage_of_eligible_tuition | A2 |
| no_gift_aid at 12 cr (Model A decrease of −$164) | A3 |
| Nonresident or WUE | A4 |
| Differential-fee college, plus a prerequisite course that delays graduation | A5 |
| Waiver (Presidential/Premier) under both `merit_waiver_cap` values | A6 |

**Each object must contain:** every input-schema field (§3.2, demographics included) **plus** an `expected` block with hand-computed `current_net_bill_baseline`, `active_net_bill_baseline`, `effective_delta_baseline_usd`, `active_net_bill_minus_one_course`, and `savings_if_drop_one_course_usd` for each policy_model × toggle combination used. Include the arithmetic in a `calc_notes` string. These values are the unit-test oracle for the billing engine, so they must be computed independently of the code.
**Fallback:** None. They're built from R1–R3 once those exist.

**Received 2026-12-06. Open flags:**
1. **Model A is not linear in credits.** 9→12 cr adds $906 ($302/cr), but 12→15 cr adds $761 ($253.67/cr). Confirm the T1 schedule, or explain why a step exists below 12 cr.
2. **Spec deltas don't match the verified bills.** The resident 12-cr delta is +$113.58 here vs. the spec's −$164 (the sign flips). Resident 15 cr is +$874.58 vs. +$533. Nonresident is +$1,032/+$3,474 vs. +$808/+$3,205. The verified T1 figures will govern, and the spec's "typical paid" numbers become documentation only. Confirm.
3. **Housing:** the archetypes use $9,746/yr, but the spec says $9,874. Confirm which is current.
4. **Differential under Model A is "folded into base"** (A5: −$1,167.70 under Model A). This is a major policy assumption, so cite its source (T3).
5. **Hold-harmless (HH_01, scenario_assumed):** the credit is fixed at the baseline-load gap and then applied at any load, so it grows drop savings for A1–A4. Confirm this is the intended rule.
6. **Model A fees are $193 vs. current mandatory fees of $396.55.** Model A totals appear to replace the current fees entirely. Confirm.
7. **College codes** `CAS` and `HSB` must match the R5 college enum.

---

## R8 — Latent trait configuration (P1)

**File:** `data/research/research_trait_config.xlsx`, sheets `correlation`, `anchors`, `cutpoints`, `binary_traits`

### Gaps
1. **`correlation`.** A 5×5 symmetric matrix over `debt_aversion, certainty_sensitivity, program_fit_priority, fairness_sensitivity, usu_affinity`, with a cited or justified basis for each off-diagonal value. It must be PSD (all eigenvalues ≥ 0) and have a unit diagonal. State whether it differs between Sample 1 and Sample 2.
2. **`cutpoints`.** z-score thresholds for LOW/MODERATE/HIGH (default tertiles at ±0.4307 unless justified otherwise).
3. **`anchors`.** One behavioural sentence per trait × level (15 sentences). Each sentence must describe behaviour and must not state the Likert answer (anti-circularity).
4. **`binary_traits`.** Prevalence of HSLS-derived `unconditional_first_choice` and `parent_hard_constraints`, with the HSLS:09 variable names used and whether rates differ by sample. Sample 1 continuing students may not need the parent constraint; confirm.

**Fallback:** `scenario_assumed` correlations from the literature (e.g., debt-aversion scale studies), flagged.

---

## R9 — Likert question bank (P1)

**File:** `data/research/research_question_bank.xlsx`, sheet `items`

### Gap
K and the item text are completely undefined. Constraints from the spec gates:
- **Constructs:** assume the M attitude constructs = the 5 latent traits (confirm, D3).
- **Items per construct:** ≥ 3 (Cronbach's α > 0.60 and within-construct r ≥ 0.30 need it). **≥ 1 reverse-coded item per construct** (Gate 3 / Gate 6).
- **Size:** K ≈ 15–25 so the full prompt stays under the 3,500-token warning alongside billing and competitor blocks. Recommended K = 20 (4 per construct, 1 reversed each).
- **Wording:** each item must be answerable by both samples, or tagged `applies_to` with a sample-specific variant pair that shares the same `q_id`.

**Contract:** `q_id (q_1..q_K, contiguous), construct, item_text, is_reverse_coded (bool), scale_min=1, scale_max=5, anchor_1..anchor_5, applies_to (both|S1|S2), source (adapted-from citation or "original"), provenance`
**Validation:** `q_id`s are contiguous and unique. Every construct has ≥ 3 items and ≥ 1 reversed item. No item text contains a dollar amount or policy name that would leak the scenario arm.
**Fallback:** Original items authored for this study (`scenario_assumed`). Adapted validated scales are preferred where they exist (e.g., debt-aversion items).

---

## R10 — Calibration targets (P1)

**File:** `data/research/research_calibration_targets.csv`
**Consumer:** `aggregate_policy.py` → `calibration_audit_summary.csv`

| Target | Spec value | Needed |
|---|---|---|
| Hemelt & Stange credit-drop response | "~7–12%" 15→12 drop rate under per-credit pricing | Full citation (paper, year, table). Exact outcome definition (share reducing credits? share dropping below 15?), the population, and the price-change magnitude. Pass/fail tolerance. |
| USU CDS 2025–26 GPA distribution | 36.5% in 3.75–3.99, 12.5% at 4.00 | CDS section/item number. Confirm the population (first-time freshmen?) and that it maps to Sample 2 admits rather than Sample 1. |
| USU CDS need-grant share | 26.9% | CDS item (H2 row) and definition. Reconcile with "1,136 / 4,228" (= 26.87%, consistent, but name the numerator and denominator). |
| "2025 Senior RCT" (formatting clarity → no lift) | Referenced, not cited | **Identify the study**: authors, year, finding. If it can't be identified, drop the check or relabel it as a design assertion. |

**Contract:** `target_id, metric_definition, population, value, tolerance_low, tolerance_high, source_citation, page_or_table`

---

## R11 — Empirical Likert benchmarks (P2)

**File:** `data/benchmarks/research_benchmarks_frozen_v1.csv`
Unlocks Mode 2 (JSD, L1, alignment tiers), ACI, and OLS. Needs per-`q_id` response distributions from real students (USU or comparable), with N per item.
**Contract:** `q_id, p_1, p_2, p_3, p_4, p_5 (sum 1±0.005), n, population, source_citation`
**Fallback:** Skip Mode 2. The pipeline reports Mode 1 only. **This is the expected default.**

## R12 — Optional weights (P2)

- `data/weights_optional/weights_sample1_oda.csv`: `college_id, eligible_headcount_2025, residency, credit_band, headcount` (ODA request).
- `data/weights_optional/weights_sample2_schools.csv`: `school_id, cohort_year (3 cohorts), logan_admits, admits_with_offers, enrolled_logan`.
**Fallback:** Suppress campus-wide and statewide weighted totals (spec default).

## R13 — Nonresident / WUE extension (P2)

Requires nonresident and WUE rows in R1, R2 item 2, and R4 (incl. the SLCC nonresident rate, currently unverified). It also needs a nonresident/WUE admit prior (home states, WUE eligibility) for Sample 2.
**Fallback:** Extension disabled (`include_nonresident_extension: false`).

---

## §D — Design decisions outstanding (not research; owner sign-off needed)

| ID | Decision | Default if unanswered |
|---|---|---|
| D1 | Net Pell and Utah state aid into bills? | No. Institutional gift aid only, disclosed in the report. |
| D2 | How the 4 toggles are assigned per profile: random from priors, fixed per run, or a full factorial (multiplies calls) | Drawn per profile from priors in R5/R6 and held fixed across the pair. |
| D3 | Likert constructs = the 5 latent traits? | Yes. |
| D4 | `prompts/user_v5_1.txt` layout (spec gives only the system prompt) | Drafted from the §3.2 fields, for review before the micro-test. |
| D5 | Use sex-dependent mission deferral priors upstream despite zero-leakage? | No. Apply a sex-independent deferral prior. |
| D6 | Execution host: the spec targets Windows PowerShell; this repo builds on Linux with pathlib | Cross-platform code. PowerShell runbook kept as documentation. |
| D7 | OpenAI API key and network access to `api.openai.com` for the run | Must be provided before Step 8. |

## §Q — Question bank and instrument (T10) reconciliation (2026-12-06)

**Source:** `data/research/raw/T10_question_bank_v5_1.xlsx` (sheets: Administration, 1 Continuing undergrads, 2 Admitted seniors, research_question_bank, Output codebook, Schema exceptions).
**Normalized to the R9 contract:** `data/research/research_question_bank.csv`.

**Instrument as adopted**
- **K = 15.** Items `q_1`–`q_15` cover the 5 constructs (= the 5 latent traits, so D3 holds), 3 items each. The reverse items are q_6–q_10, one per construct. Responses use a 1–5 agreement scale. The same 15 items go to both samples and every respondent, including those who choose another option. The R9 contract passes: ≥3 items and ≥1 reverse item per construct, no dollar amounts or policy names in the items, and contiguous IDs.
- **Responses CSV shape:** (Rows, 19) = synthetic_id, scenario_id, model, reasoning, q_1..q_15.
- **Reverse label:** `[REVERSE SCORED: answer the wording as written; enter the original rating]`. Raw integers are stored. Scale scoring uses 6 − raw. The Gate 3/6 polarity check uses raw correlations, where negative is expected.
- **Call order (one call, one scenario):** profile and price/offer card → the sample-specific decision block (U1–U6 for S1, S1–S6 for S2) → q_1–q_15 in order → P1 (structure preference) last. Calibration targets and expected shares are never shown in the prompt.
- **P1 → `preferred_model`:** a forced choice among the three structures. It is shown in every run with fixed descriptions, and no Model B quote is invented.
- **D4 resolved:** `prompts/user_v5_1.txt` gets a shared card header plus two decision sections, selected by `sample_id`. The student instructions follow the Administration text.

**Mapping to the v5.1 output schema (codebook)**
| Area | S1 (continuing) | S2 (seniors) |
|---|---|---|
| primary_decision | baseline / drop-one-course / below-full-time / transfer_or_stopout_continuing | Logan 15 = `return_or_enroll_baseline_credits`; Logan 12 = `..._drop_one_course_or_12cr`; switch; planned deferral; price-out |
| chosen_option_id | Distinct IDs: `USU_BASELINE`, `USU_MINUS1`, `XFER_<institution_id>`, `STOPOUT` | `USU_15`, `USU_12`, `<institution_id>`, `DEFER`, `NO_COLLEGE` |
| Reference load for `effective_delta` | Baseline credits | **15 credits** (12 is the alternative) |
| parent_student_conflict_occurred | Structural `false`, excluded from conflict estimates | Answered (S5) |
| effective_delta_usd_confirmed | Ledger echo, ±0.01 | same |

**Schema conflicts and adopted resolutions (output schema becomes v5.1.1, additive only)**
| # | Issue (from T10 "Schema exceptions") | Adopted default |
|---|---|---|
| Q1 | No neutral absorber for a $0 change. Every Current_Schedule record has delta = 0, so this hits ~50% of calls. | Add `primary_absorber` = `no_change_not_applicable` |
| Q2 | `graduation_delay_semesters` is a required integer even when unknown | Allow `null` for unknown or structurally inapplicable cases. Precompute from `graduation_delay_semesters_if_dropped` where known. Nulls are excluded from delay estimates |
| Q3 | No binding-constraint code for a prerequisite or fixed shift | Add `academic_timing` and `work_schedule` |
| Q4 | Unknown family preferences | S2 profiles always carry parent constraints (the T7 binary trait), so the Boolean stays required. A missingness flag is kept outside the response |
| Q5 | Comparable costs | The billing engine supplies, per option: net tuition bill and total attendance price (same period, same housing/commute treatment). The model never subtracts |

**New gaps raised by T10**
| # | Gap | Default if unanswered |
|---|---|---|
| Q6 | **S1 transfer alternative.** U1 offers "transfer to the supplied alternative", but the build plan has no rule for which competitor an S1 student sees. | One alternative per S1 profile: the lowest-net-price 4-year competitor (U of U, UVU, Weber) with `available = yes` for the college family (T4b). Lower-division vs. upper-division rate by `completed_credits_gt60`. Commute treated as not living at home |
| Q7 | **The workbook has no "synthetic distribution plan".** There are no item-level target distributions, only an instruction to keep expected shares out of prompts. | Mode 2 (JSD/L1) stays off. The 6-profile test run and verify gates (positive-item mean ≤ 3.80, SD ≥ 0.60, within-construct r ≥ 0.30) are the distribution checks |
| Q8 | **R8 anchors and cutpoints** (G17) are still not supplied by T10. | Tertile cutpoints ±0.4307. Claude authors the 15 anchor sentences, which must not paraphrase q_1–q_15 (anti-circularity) |
