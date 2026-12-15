# USU Logan Tuition Redesign: Synthetic Undergraduate Simulation

An exploratory study of how continuing undergraduates at Utah State University's Logan campus might respond if
tuition moved from the **current schedule** to the **draft per-credit model (Model A)** in fall 2027. A language
model answers as 1,000 synthetic students whose profiles are built from public USU data. Every student faces both
tuition rules, so each result is a within-person comparison.

**Current state:** Run 3 (2026-12-15) is the current full run. Every run and what changed between them is in
[`docs/RUN_HISTORY.md`](docs/RUN_HISTORY.md).

## Purpose and exploratory intent

This is a **pre-pilot instrument, not a survey of real students**. Nothing here shows that the model reproduces how
real USU undergraduates decide. It is meant to:

- map the trade-offs a per-credit tuition rule creates for different kinds of students;
- stress-test the attitude items and decision questions before they are fielded;
- generate hypotheses, and rough orders of magnitude, for a study with real USU students;
- give the research team a dataset for its own forward and backward continuity (fidelity) analyses.

The results are read as **paired differences** (the same synthetic person under both rules), which are more
credible than levels such as the absolute share of students who would leave.

## Research questions

- **RQ1. Attitudes.** How might the policy change affect current undergraduates' attitudes toward the trade-offs it
  creates? This covers:
  - five constructs: debt aversion, cost certainty, fairness, credit efficiency and planning stress;
  - which tuition structure the student prefers (P1).
- **RQ2. Enrollment.** How might it affect their enrollment? This covers:
  - whether they return to Logan, transfer or stop out;
  - how many credits they take;
  - how they absorb a higher bill;
  - which constraint binds their choice.

A third question about admitted high-school seniors was in the original specification. It was retired with that
sample before Run 2.

## Scope

| | In scope | Out of scope |
|---|---|---|
| Population | Continuing degree-seeking undergraduates at USU Logan, in the 6 colleges eligible in 2025 | New freshmen, admitted high-school seniors, graduate students, other USU campuses |
| Sample | 1,000 synthetic students, split by the USU Common Data Set (CDS) 2025–26 degree shares (CAS 432, EEJ 235, HSB 122, ENGR 94, EXPL 80, QCANR 37), plus 6 hand-checked archetypes (A1–A6) that are billing checks only | Real student records |
| Tuition rules | 2026–27 Current Schedule (a flat 12–18-credit plateau, with fees and program differentials charged separately) vs the draft Model A per-credit schedule | Model B (pooled plateau), which has no public USU source |
| Time frame | One decision for fall 2027 | Later semesters, hold-harmless expiry, cumulative credits |
| Alternatives | Return at the usual load, return at one course fewer, transfer to a Utah 4-year public, stop out | Out-of-state transfers, community colleges |

## Design

### Paired counterfactual
Each synthetic student is run twice, once under each tuition rule. Everything else is held fixed:
- the profile, household finances and personality traits;
- the transfer option;
- the answering style;
- item and option order;
- the prompt wording.

The difference between the two answers isolates the tuition rule.

### Synthetic students
- **Anchored on the USU Common Data Set 2025–26.** It supplies residency (30% out of state), the part-time share,
  gift-aid, need-grant and borrowing shares, time to degree, and the college mix. `data/profiles/cds_conformance.csv`
  compares every realized share with its CDS target.
- **Program structure.** One major, major plus minor, or double major. This changes the course a student could drop,
  their credit load and their time to degree. The shares are assumed: the CDS gives no counts.
- **Five latent traits** (the same five constructs as the attitude items), correlated and described to the model as
  behavior rather than labels.
- **Household finances.** What the family can and will pay, the student's borrowing ceiling, savings, work hours and
  shift flexibility. These are assumed (G5) and drive levels more than any other input.
- **Aid.** Four USU aid mechanics, an estimated federal Pell Grant, hold-harmless transition aid for half the
  students and a merit-waiver credit cap for half.
- **Audit-only demographics.** These reach the prompt only in a 50% test arm (see the fidelity safeguards below).

### Deterministic billing
All dollar figures are computed before any model call; the model never does arithmetic.
- **Bills shown.** For each student and rule: the net semester bill at the usual load, at one course fewer, and at
  12 and 15 credits.
- **What each bill reflects.** Aid, the 9-credit pay floor, the hold-harmless credit and program differentials
  (charged only under the Current Schedule; pooled into Model A's per-credit price).
- **Effective delta.** The signed change between the two rules at the usual load. The model must copy it back
  exactly.
- **Transfer option.** The cheapest of the University of Utah, UVU and Weber State that fully offers the student's
  program, priced at the student's own residency and with no grants.
- **Coverage.** Each option shows how much Pell, family support and borrowing leave uncovered.

### What the model answers
- **The decision.** Which option it chooses, the credits it plans, any graduation delay, how it would absorb a higher
  bill (fewer credits, loans, work, family, savings) and the binding constraint.
- **P1, asked two ways.** First in the decision prompt, with both of the person's bills listed. Then in a separate
  call that shows only the two plan descriptions, with no bill, to measure structure preference.
- **15 Likert items** (1 = strongly disagree to 5 = strongly agree), 3 per construct with 1 reverse-scored item
  each. All are phrased "Under this tuition rule, …", and none asks about attachment to USU.

### Model and prompt
- **Model.** gpt-6-luna (OpenAI) with medium reasoning effort and seed 42. As a reasoning model it accepts only the
  default temperature.
- **Persona and messages.** The persona is a second-person "card", chosen in a three-format bake-off on holdout
  profiles. It sits in the system message; the bill card, options and questions are in the user message.
- **Neutral labels and order.** The rules are labelled neutrally (Rule_1 and Rule_2, in random order), and item,
  option and block order are counterbalanced per person.
- **Answering style.** Each person gets a seeded, scripted style (acquiescent, extreme, midpoint or none) plus small
  item drifts, so the synthetic answers have survey-like spread. The style is identical under both rules.

### Fidelity safeguards
Built on Argyle et al. (2023) and a pitfall audit (see [`docs/FIDELITY.md`](docs/FIDELITY.md)):
- **Demographic test arm.** 500 students see their demographics and 500 (the headline arm) do not. A bias audit
  checks whether demographics move answers.
- **Holdout tuning.** All prompt tuning was done on separate holdout profiles, never on the main sample.
- **Replicates.** 200 students × 2 rules are re-run with a second seed to measure the model's own randomness.
- **Drift checks.** These run at the start and end of the run, and the served model version is logged for every call.
- **Validation.** Every answer is checked against a JSON schema and economic consistency rules, and re-asked with
  feedback if it fails.
- **Verification.** Ten gates run after the run, including exact re-billing of every scenario.

### Analysis
- **Paired changes.** Model A minus Current, with paired standard errors and 95% CIs, overall and by college, load,
  aid type, program structure, residency and the size of the student's bill change.
- **Calibration.** Against Hemelt & Stange (2016) on how credit loads respond to per-credit pricing, and against a
  4.7% one-semester retention benchmark (soft; decisions are not tuned to it).
- **University scale.** One-year totals for the 15,166 CDS continuing undergraduates:
  - post-stratified by college × residency;
  - leave rates recalibrated to the benchmark;
  - reported as revenue, headcount, credit hours, class sections and faculty FTE.

## Run 3 at a glance

**Run size.** 1,006 profiles × 2 rules = 2,012 scenarios, plus 400 replicate calls, 24 drift-check calls and 2,000
no-bill P1 calls.

**Soundness.**
- All 2,012 answers are valid; 9 of 10 verification gates pass, including every hard stop.
- Construct reliabilities (Cronbach's α) are 0.76–0.96.
- The bias audit flagged nothing.
- The replicate seed changes 18% of individual decisions, but group averages are stable.

**RQ1 (attitudes).**
- Planning stress rises clearly (+0.42 on the 1–5 scale), driven by "I could plan my class schedule without worrying
  about what each class costs" (−0.94).
- Debt, fairness and cost-certainty attitudes barely move.
- With no bill shown, 25% prefer the per-credit structure: 57% of part-time students but 16% of those taking 15+
  credits.

**RQ2 (enrollment).**
- Returners take 0.43 fewer credits (95% CI −0.52 to −0.34), and about 0.84 fewer among 15+ credit students, mostly
  by dropping one course.
- Return rises 3.9 points (95% CI 1.7 to 6.2). The gain is concentrated among students whose bills fall (business
  +17 points) and those who stay at a lighter, cheaper load instead of leaving.

**University scale** (upper bound; the CDS count covers all campuses).
- At current loads, Model A adds about $6.0M net revenue a year.
- Once the credit response is included, the change is about −$0.5M (95% CI −5.2 to +3.8).
- Student credit hours fall about 2.3%.

**Open issues.**
- Status-quo leaving is too high (21.1% against the 4.7% benchmark), mostly among nonresidents. Return-rate levels are
  therefore the least reliable numbers.
- One of four Hemelt–Stange targets is just outside its band.

How to read these results, with all tables and caveats:
[`docs/RESULTS_INTERPRETATION_GUIDE.md`](docs/RESULTS_INTERPRETATION_GUIDE.md).

## Key assumptions and limitations
- **Synthetic answers.** The answers are a language model's, conditioned on synthetic profiles. They are hypotheses,
  not measurements.
- **Assumed household finances.** These are assumed rather than observed and set the level of leaving and borrowing.
- **One semester.** Effects that build over time (time to degree, hold-harmless expiry) are not simulated.
- **Unweighted results.** Only the university-scale totals are weighted. Colleges are sampled in CDS proportions, but
  QCANR (37) and EXPL (80) are small.
- **Scripted answering styles.** Part of the item variance is injected by design.
- **Full register.** Every assumption, data gap default and design decision, with its source or rationale, is in
  [`docs/ASSUMPTIONS.md`](docs/ASSUMPTIONS.md); IDs such as G5, F20 or U1 are cited in the code.

## Repository contents

| Path | What it holds |
|---|---|
| [`docs/PIPELINE_OVERVIEW.md`](docs/PIPELINE_OVERVIEW.md) | Stage-by-stage design: data, profiles, billing, prompting, validation, verification and analysis |
| [`docs/FIDELITY.md`](docs/FIDELITY.md) | Fidelity design, holdout checks, run quality and what the results can and cannot support |
| [`docs/ASSUMPTIONS.md`](docs/ASSUMPTIONS.md) | Assumption and decision register |
| [`docs/RESULTS_INTERPRETATION_GUIDE.md`](docs/RESULTS_INTERPRETATION_GUIDE.md) | Run 3 results for RQ1 and RQ2, how to read them, limitations |
| [`docs/RUN_HISTORY.md`](docs/RUN_HISTORY.md) | Runs 1–3, what changed between them, open issues |
| `data/research/` | Public source data: USU tuition schedules, aid rules, differentials, transfer prices, CDS 2025–26, calibration targets, question bank |
| `data/profiles/` | Frozen inputs and the 1,006 synthetic profiles, with CDS conformance |
| `prompts/`, `schemas/` | Versioned prompt templates (v5.4) and the input and output JSON schemas (5.4) |
| `src/` | Pipeline code: data preparation, profiles, billing, prompting, validation, verification, analysis and reporting |
| `tests/` | Billing oracle checks (A1–A6), validation and analysis tests |
| `outputs/gpt4/` | Run 3 responses and decisions, replicates, drift checks, the no-bill P1 answers, a workbook of every response with its exact prompt, and archived earlier runs |
| `outputs/policy_reports/` | Headline paired deltas, research-question tables, calibration audit and tuition breakdown. The university-scale totals are summarized in the results guide (their output tables are not committed) |
| `outputs/metrics/`, `outputs/bias_audit/`, `outputs/fidelity/` | Reliability, demographic bias audit, and continuity-ready export with fidelity diagnostics |
| `config.yaml` | Every setting used in Run 3 |

## Sources
- USU Common Data Set 2025–26 (`data/research/raw/CDS2025-26.pdf`); USU 2026–27 tuition and fee schedules and the
  draft Model A schedule.
- Argyle, L. P., et al. (2023). Out of One, Many: Using Language Models to Simulate Human Samples. *Political
  Analysis* 31:337–351.
- Hemelt, S. W., & Stange, K. M. (2016). Marginal pricing and student investment in higher education. *Journal of
  Policy Analysis and Management*.
- Specification: *USU Logan Tuition Redesign Unified Pipeline Plan v5.1* (not included in this repository).
