# USU Logan Tuition Redesign: Synthetic Undergraduate Simulation Pipeline Overview

This document covers the pipeline end to end: what goes in, what each stage does, and where results are written.
The pipeline simulates **continuing USU Logan undergraduates only** (Sample 1); the spec's high-school senior sample
has been removed throughout. Scope, design and research questions are summarized in `README.md`. Assumptions and gap defaults (G1–G24, decisions D/Q, inputs R) are in
`docs/ASSUMPTIONS.md`. All settings are in `config.yaml`. Every full run, the changes between runs and the open issues
are in `docs/RUN_HISTORY.md`. This page describes the pipeline as of Run 3 (2026-12-15).

1. **Processes publicly available data** (`src/data_prep.py`, reading `data/research/`)
   1. Current and proposed USU tuition rules and references
      1. T1: 2026–27 Current Schedule (12–18-credit base-tuition plateau, with fees and differentials charged
         separately), plus the draft Model A per-credit schedule. Only these two USU-published plans are studied:
         the spec's Model B (pooled plateau) has no public USU source and was removed on 2026-12-14 (data_prep drops
         its 63 T1 rows).
         - Model A: a $900 base charge plus $296.08/credit up to 12, $253.67 for credits 13–15, $192.67 above 15, plus
           the $193 building fee (resident totals $4,646 at 12 credits, $5,407 at 15, $5,985 at 18).
         - Program differentials are charged only under the Current Schedule; under Model A they are pooled into the
           per-credit price (T3).
      2. T2: aid awards and rules. Four aid mechanics: fixed-dollar, percentage-of-eligible-tuition, waiver and
         no-gift-aid. Rules include the 9-credit pay floor, the HH_01 hold-harmless credit and the merit-waiver
         12-credit cap.
      3. T3: college and program differential tuition (applies under the Current Schedule only).
   2. USU student profile details
      1. T5: priors by college for class standing, time to degree, baseline load, residency, aid type and work
         hours, plus the college shares used to split the 1,000 students. Since schema 5.3 the USU Common Data Set
         2025–26 (`data/research/raw/CDS2025-26.pdf`) is the primary anchor:
         - residency: 30% out of state (F1); the Nonresident/WUE split within that is assumed
         - part-time (9–11 credit) share: 3,375 / 20,236 = 16.7% (B1)
         - any gift aid: (3,931 + 5,241) / 16,218 = 56.6% (H2 line G + H2A line N); need-based grant 37.15% (H2 E)
         - borrowing: 35% of the 2025 bachelor's class (H5); credit-tolerant borrowing median $4,300 (H2 M)
         - time to degree: 8 / 10 / 12 semesters = 53.3% / 28.7% / 18.0% of six-year graduates (B4–B21, 2019 cohort)
         - college shares: J1 bachelor's-degree fields mapped to colleges (mapping assumed); EXPL 8% assumed
         - humanities flag 10.9%, Caine arts 6.5% (in CAS) and LAEP 25% (in QCANR), all from J1
         - audit-only sex (B1), race/ethnicity (B2) and age 25+ (F1)
         - tuition $8,272 / $25,717, fees $793 and housing $9,746 (G1/G5) are checked against T1
      2. Program structure (supplement priors, assumed: the CDS confirms double majors exist but gives no counts):
         one major 65%, major + minor 27%, double major 8%.
      3. T7: correlation matrix for the 5 traits (no binary traits since schema 5.3).
      3. T8: calibration targets: Hemelt & Stange (2016), plus the USU Common Data Set (CDS) 2025–26 need-grant
         share for all full-time undergraduates (diagnostic).
      4. T10: the 15-item attitude question bank, with 5 traits and 1 reverse-coded item per trait. Since schema
         5.3 the items are about the trade-offs the tuition rule creates ("Under this tuition rule, …"); none asks
         about attachment to USU, and `data_prep.py` refuses any item that does.
      5. Pell estimate (G23): 2026–27 federal maximum $7,395 and minimum $740 (FSA GEN-26-01).
   3. Transfer alternatives
      1. T4: verified 2026–27 resident and nonresident tuition and fees (plus WUE lines where published), and
         housing costs, for the University of Utah, UVU and Weber State (the Utah 4-year publics a continuing
         student could transfer to).
      2. T4b: program availability by college family, used to decide whether a transfer school is a real
         alternative for the student's program.
   4. Validates every file contract, applies the approved corrections (logged to
      `data/billing/billing_audit_log.csv`) and freezes 12 artifacts as `data/profiles/*_frozen_v1.csv`. Frozen files
      are never silently overwritten.

2. **Constructs a database of profiles** (`src/generate_traits.py`, `src/build_profiles.py`, with seeds 42/42/123)
   1. Latent traits for every profile
      1. Five correlated traits: debt aversion, certainty sensitivity, fairness sensitivity, credit efficiency
         (prefers taking only the credits needed to graduate) and planning stress. They are drawn from a multivariate
         normal using the T7 correlation matrix and cut at the tertiles (z = ±0.4307) into LOW, MODERATE or HIGH.
      2. Continuing students get a shift: certainty sensitivity −0.3 SD.
      3. Schema 5.3 retired USU affinity, program-fit priority and the "USU is the unconditional first choice" flag.
   2. Sample 1 (continuing undergraduates, `sample1_continuing_ug`)
      1. 1,000 synthetic students across the 6 eligible 2025 colleges, split by the CDS college shares with
         largest-remainder rounding: CAS 432, EEJ 235, HSB 122, ENGR 94, EXPL 80, QCANR 37.
      2. Program structure (one major / major + minor / double major) is drawn first. It tilts the credit load
         upward and can add a semester to time to degree.
      3. The expected graduation term comes from the CDS time to degree, plus the extra program semester, plus 2
         semesters for part-time loads, minus the semesters already completed for the student's class standing
         (assumed: sophomore 2–3, junior 4–5, senior 6–7). Anyone graduating before Fall 2027 is rejected and
         redrawn. The per-college counts of rejections are in `data/profiles/sample1_exclusions.csv`.
      4. Each student also gets:
         - a baseline credit load (9–18; 9–11 is the CDS part-time band)
         - differential-program exposure
         - one marginal 3-credit course, which may delay graduation if dropped: a required prerequisite, elective
           or gen-ed course, or (for minors and double majors) a course for the minor or a second-major requirement
         - residency
         - an aid award
         - household finances
         - scenario toggles: shift flexibility, debt tolerance, hold-harmless transition aid for 50% of students,
           and the merit-waiver 12-credit cap for 50%
      5. Six deterministic archetypes (A1–A6, program structure "one major") from the archetype research file are appended to Sample 1 as fixed
         oracle profiles. Each has a hand-computed expected bill. They are not randomized and are excluded from
         headline results.
   3. Household finances
      - what the family can pay and is willing to pay
      - the student's maximum willingness to borrow (by debt tolerance)
      - emergency savings
      - work hours and shift flexibility
      - an estimated Pell Grant: assigned to the lowest-capacity 37.15% of the 1,000 students (the CDS share of all
        full-time undergraduates with need-based grants). The lowest half of recipients get the maximum and the
        rest taper to the minimum. Archetypes get $0.
   4. Audit-only demographics (sex, race/ethnicity, first-generation status, age band) are drawn for each profile but
      kept in a separate block that never reaches a prompt.
   5. Output: 1,006 profiles in `data/profiles/profiles.jsonl` and `profiles.csv`, plus
      `data/profiles/cds_conformance.csv` (each realized share next to its CDS target).

3. **Calculations** (`src/billing_engine.py`; deterministic and run before any LLM call)
   1. Compiles every rate and bill under the current and proposed tuition policies
      1. For each profile, under both Current_Schedule and Model_A_Per_Credit, it computes the net semester bill at
         the baseline load, at one course fewer, and at 12 and 15 credits. Each bill reflects:
         - the student's aid mechanic and the 9-credit pay floor
         - the hold-harmless credit: max(0, Model A − Current) at the baseline load, never increasing a bill
         - the waiver cap
         - differentials (Current only)
      2. The signed **effective delta** (Model A minus Current at baseline load) is the figure the model must copy
         back exactly.
      3. The A1–A6 oracle check must reproduce every hand-computed bill with zero mismatches. Every ledger is also
         checked against the input schema.
   2. Calculates the alternatives for comparison
      1. Each student gets one transfer alternative: the cheapest of the University of Utah, UVU and Weber State
         that fully offers the student's program (a "partial" offering such as a minor does not count), at full
         time with away housing and $0 grants (competitor freshman awards do not apply to continuing transfers).
         Prices follow the student's own residency (F20, `billing.transfer_price_by_residency: true`):
         - out-of-state students stay out-of-state at any Utah public, so nonresidents see the T4 nonresident price;
         - WUE students see the WUE line where T4 has one.

         Run 2 and earlier priced every transfer at the Utah resident rate.
      2. Stop-out (take Fall 2027 off) is always offered.
   3. Every option shows Pell (prorated by credits/12) and the amount **uncovered**: the part of the tuition bill that
      Pell plus family willingness to pay plus borrowing does not cover, which must come from work or savings. (A
      variant that counts the current bill as already covered, hypothesis h1, is opt-in only: the user chose on
      2026-12-14 to keep the decision prompt as in the main run and report a retention benchmark instead.)
   4. Output: 2,012 scenario ledgers (1,006 profiles × 2 policies) in `data/billing/scenario_ledgers.jsonl`.
      An optional secondary sweep (the standardized "GAO" offer format) goes to `scenario_ledgers_secondary.jsonl`.

4. **API calling** (`src/generate.py`)
   1. Uses OpenAI **gpt-6-luna** (switched from gpt-4o on 2026-12-06) to run each profile twice, once under the
      current schedule and once under the proposed one. Everything else is held fixed: profile, household,
      traits, toggles, transfer alternative, answering style and prompt wording.
   2. Sends each scenario's full profile, bill card, options, decision questions and all 15 attitude items in one
      call, so decisions and attitudes come from the same reasoning.
   3. Model settings
      - gpt-6-luna is a reasoning model. It accepts only the default temperature (1), so the spec's 0.2
        (archetypes) and 0.4 (panels) temperatures are recorded but cannot be sent.
      - Reasoning effort: medium. Completion budget: 8,000 tokens. Seed: 42 (best-effort reproducibility).
      - The parameters actually sent are written to the run manifest.
      - The A1–A6 archetypes serve as billing oracles, not as temperature calibration.
   4. Validates every answer
      1. JSON schema, then Pydantic, then economic and toggle checks:
         - the delta must be copied exactly
         - the option, decision code, credits and absorber must be consistent
         - fixed-shift students cannot add work hours
         - borrowing must stay within the student's ceiling
         - only Sample 1 records, decision codes and constraints are accepted (schema 5.4)
      2. A failed answer is re-asked with the validator's feedback, up to 3 attempts. Network errors retry with
         exponential backoff.
   5. Runs 4 concurrent workers. A token guard warns above 3,500 estimated prompt tokens and skips above 4,500.
   6. Full-run stages, in order:
      1. Start drift check: the 12 micro calls, which also serve as the micro gate.
      2. The main paired run: 2,012 calls in a seeded random order, with each person's two rules adjacent.
      3. Replicates: 200 profiles × 2 rules re-run with seed 43.
      4. End drift check: the same 12 calls again.
      5. Separate P1 call (`src/p1_separate.py`, seeds 42 and 43): P1 asked with the persona and the two plan
         descriptions only, no bill.

      Each run folder stores a design fingerprint (templates, frozen items and anchors, ledger, config, format,
      noise, seed). A run cannot be resumed into a folder whose answers were written under a different fingerprint,
      so one results folder never mixes prompt or config versions.
   7. Gate before the full run: the micro test runs 6 trait-balanced paired profiles (12 calls), one from each college.
      It must pass 6 gates:
      - scale bounds
      - positive-item mean ≤ 3.80
      - reverse-item polarity
      - zero demographic leakage
      - billing and toggle fidelity
      - substantive reasoning

5. **Prompting strategy** (`prompts/`, `src/prompt_builder.py`, `src/question_bank.py`, `src/response_noise.py`)
   1. Uses versioned prompt templates:
      - `system_v5_4.txt`: 6 rules, then the person's persona in one of three formats (card, first-person
        backstory, interview transcript; `fidelity.prompt_format` = card, chosen after the format bake-off)
      - `user_v5_4.txt`: the price card, options, questions and output format (a separate message from the persona)
      - `decisions_s1_v5_4.txt` (decision questions U1–U6)
      - v5.4 counterbalancing (`src/design.py`): per-person item, option, P1-label and block order, identical under both
        rules; P1 uses neutral labels Rule_1 and Rule_2. See `docs/FIDELITY.md`.
      - the frozen 15-item question bank, with reverse items labelled `[REVERSE SCORED]`
   2. For each scenario: strip audit variables → inject the calculated costs → apply the scenario toggles → add the
      person's answering style → send the prompt within the boundaries below.
      1. Strip: for the headline `full_conditioned` arm, audit-only demographics are removed before rendering and any
         demographic term in its prompts fails the gate. The `demographic_conditioned` arm (500 students, the stereotype
         test) shows them in the persona, and the gate checks that they are there.
      2. Inject: the price and offer card, signed effective delta, bills at each load, Pell, uncovered amounts and
         the list of options.
      3. Toggles: shift flexibility, transition aid and the waiver cap, stated as hard constraints. Debt tolerance
         appears only as the borrowing ceiling in dollars (the label is not shown; F11).
      4. Answering style (G24): a seeded, person-specific survey response style plus a few ±1 (occasionally ±2) item
         drifts. The plan is the same under both policies.
         - Styles: none 55%, acquiescent 15%, extreme 15%, midpoint 15%.
         - Item drifts: each item 10% (20% before 2026-12-14).
      5. Boundaries:
         1. Billing is anchored in the ledger: the model never recalculates, copies the delta exactly, and uses only
            the figures supplied.
         2. Hard constraints on format: one JSON object with exactly the schema's keys, typed values, and a
            20–450-character rationale that quotes the bill change and names the trade-off.
         3. Award terms and bill format are stated as facts: a one-year conditional award must be renewed, a
            four-year award continues while its conditions are met. A clearer format never creates money.
         4. Anti-circularity: personality is described as behavior, and the rules no longer map traits to
            ratings. The model is told to use the whole scale and not to agree by default. Reverse items are
            answered literally, and no LOW/HIGH labels appear. JSON typing rules protect the output.

6. **Recording results** (`outputs/gpt4/`)
   1. Each validated answer is appended as one line to `responses_raw.jsonl` and flushed immediately; the file is
      the resume source. Each line holds:
      - the full JSON answer
      - the model ID and the temperature actually used
      - reasoning effort and attempt number
      - token usage, including reasoning tokens
      - a prompt hash, a timestamp and the answering-style plan
   2. Every exact prompt sent is logged to `prompt_log.jsonl`, which records which questions were asked of whom.
      This file is gitignored.
   3. `run_manifest.json` is written at startup and refreshed at the end. It records:
      - git commit, config snapshot and hash
      - seeds, item IDs and the parameters actually sent
      - completion counts, missing scenarios, token usage and estimated cost
   4. Errors are logged automatically to `gpt4_errors.csv`, one row per event: `api_error`, `parse_error`,
      `billing_or_toggle_violation`, token-guard warnings or skips, and final failures. An interrupted run resumes only
      the incomplete scenarios.
   5. Tables are rebuilt from the raw stream at the end of each run:
      - `gpt4_full_responses.csv`: (rows, K+4) with synthetic_id, scenario_id, model, reasoning and q_1..q_15
      - `decisions/gpt4_full_decisions.csv`: decisions linked 1:1 to the responses

7. **Verification and analysis** (run after the full run)
   1. `verify.py` checks 10 gates:
      1. integrity (all core files non-empty)
      2. exact pairing and table shape
      3. scale bounds
      4. ceiling: no answer row at 5 on more than 70% of items
      5. positive-item mean ≤ 3.80
      6. reverse polarity (hard stop)
      7. mean item SD ≥ 0.60
      8. within-construct r ≥ 0.30
      9. billing drift (hard stop): every ledger is re-billed from scratch and must match exactly
      10. toggle fidelity (hard stop): every stored answer is re-validated

      The report goes to `outputs/gpt4/verified/verify_report_full.json`.
   2. `compute_metrics.py`: Cronbach's α, within-construct r and item statistics by policy model, in
      `outputs/metrics/`. Benchmark comparison (Mode 2) is skipped because no item-level benchmarks exist.
   3. `bias_audit.py`: Cramér's V between the re-joined demographics and every item and decision. Sparse pairs are
      skipped and listed in `cramers_v_skipped_log.csv`. Output in `outputs/bias_audit/`.
   4. `merge_master.py` → `outputs/master_results.csv`, one row per item. `regression.py` is conditional on
      benchmarks.
   5. `aggregate_policy.py` → `outputs/policy_reports/`:
      1. H1: change in return rate for continuing students, by college and aid type.
      2. H2: change in planned credits among students who return under both rules, by baseline load, aid type and
         college.
      3. Calibration (`calibration_audit_summary.csv`):
         - Hemelt & Stange: drop in the share planning more than 12 credits, tolerance 0.07–0.12 (plus the raw-gap,
           15+ and earned-credit rows)
         - need-grant share (all full-time undergraduates): calibrated by construction
         - 15-to-12 drop rate among 15+ credit returners: diagnostic only
         - status-quo leave rate against the retention benchmark (4.7%, band 3–13.4%; F18): soft, not a gate, and
           decisions are not tuned to it
         - format-clarity assertion
         - weighting guardrail
      4. Results are paired comparisons with paired standard errors. They are unweighted, but colleges are sampled in
         CDS proportions, so pooled figures are roughly population-shaped by college. Population totals come only
         from `university_rollup.py` (below).
   6. `research_questions.py` → `outputs/policy_reports/research_questions/`: RQ1 (attitudes and both P1
      measures) and RQ2 (enrollment and credits), all paired within person.
   7. `tuition_breakdown.py` → `outputs/policy_reports/tuition_breakdown/`: credit histograms, bills by credit band
      and plan, and the total bill change. It has two views:
      - static: every student at their usual load;
      - behavioral: the load each student chose, and $0 for leavers.

      Totals are the unweighted sample scaled to 15,166.
   8. `university_rollup.py`: one-year totals for the 15,166 CDS continuing undergraduates (USU-wide, so an upper
      bound for Logan). Its output tables are not committed; the Run 3 totals are in `FIDELITY.md` and the results guide.
      - Weighting: post-stratified to college × residency cells.
      - Leave recalibration: one common log-odds shift brings the weighted status-quo leave rate to the 4.7%
        benchmark. Raw totals are kept alongside.
      - Totals reported: net revenue and the fee line, headcount, SCH, course drops and graduation delay.
      - Conversions: SCH to student FTE, faculty FTE (CDS I-2) and class sections (CDS I-3).
      - Housing and dining: a sensitivity over assumed on-campus shares.
      - Uncertainty: stratified bootstrap CIs and a seed-43 replicate-noise band.
      - Assumptions: listed in `inputs.csv` and in `ASSUMPTIONS.md` §4d.
   9. `fidelity_export.py` → `outputs/fidelity/` (continuity-ready export and diagnostics; see `FIDELITY.md`).
      `export_workbook.py` writes the raw responses and exact prompts to `outputs/gpt4/full_run_workbook.xlsx`.
