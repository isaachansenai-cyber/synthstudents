# USU Logan Tuition Redesign: Synthetic Undergraduate Simulation Pipeline (V5.1 spec, schema 5.4)

This pipeline runs paired counterfactual simulations of Fall 2027 enrollment decisions under the **current USU Logan
tuition schedule** and the **draft per-credit model (Model A)** for **undergraduates only**:

- **Sample 1:** 1,000 continuing USU Logan undergraduates across the 6 eligible 2025 colleges, allocated by the
  USU Common Data Set 2025–26 degree shares (CAS 432, EEJ 235, HSB 122, ENGR 94, EXPL 80, QCANR 37), plus the
  deterministic archetypes A1–A6: 1,006 profiles and 2,012 paired scenarios.

**Primary data anchor (since schema 5.3):** the USU Common Data Set 2025–26 (`data/research/raw/CDS2025-26.pdf`). It sets
residency (30% out of state), the part-time share (16.7%), gift-aid and need-grant shares, the borrowing rate, time to
degree, college mix and the humanities / arts / LAEP shares, plus audit-only sex, race/ethnicity and age. Tuition,
fees and housing are checked against it in `data_prep.py`. `data/profiles/cds_conformance.csv` lists each realized
profile share next to its CDS target. Each profile also has a **program structure** (one major / major + minor /
double major; shares assumed because the CDS publishes no counts). It changes the course the student could drop, the
time to degree and the credit load.

The spec's second sample (Logan-admitted Utah high-school seniors) has been removed from the data, code, prompts and
reports. Schema 5.4 (like 5.2 and 5.3) is the v5.1.1 contract restricted to Sample 1; the pipeline refuses any other sample.

All bills are computed deterministically before inference. The LLM (`llm.model_id` in `config.yaml`, currently
`gpt-6-luna`) only chooses among priced options and answers 15 Likert attitude items. The items measure the
trade-offs the tuition rule creates (5 constructs × 3 items, 1 reverse each): debt aversion, cost certainty, fairness,
**credit efficiency** (taking only the credits needed to graduate; adding or keeping a minor or second major) and
**planning stress**. None asks about attachment to USU.

**Fidelity design (schema 5.4):** [`docs/FIDELITY.md`](docs/FIDELITY.md) applies Argyle et al. (2023) and a pitfall audit:
- **Demographic test arm:** half of Sample 1 (500, balanced across colleges) sees demographics in the prompt, as a stereotype test; the other 500 are the headline arm.
- **Persona formats:** three were tested in a holdout bake-off (card / first-person backstory / interview); **card** is in use. The persona sits in the system message and the questions in the user message.
- **Holdout tuning:** anchor, borrowing-label, P1-tag and noise changes were checked on 60 holdout profiles, never on the main sample (results in `docs/FIDELITY.md`).
- **Personality wording:** described as behavior, with no trait labels.
- **Neutral labels:** P1 uses Rule_1 and Rule_2 (order randomized per person).
- **Counterbalancing:** item, option and block order vary per person.
- **Replicates:** 200 profiles × 2 rules are re-run with seed 43.
- **Drift logging:** served model and `system_fingerprint` are recorded, and drift-check calls run at the start and end.
- **Analysis export:** a continuity-ready file for the team's own forward and backward continuity analyses.

Full stage-by-stage description: [`docs/PIPELINE_OVERVIEW.md`](docs/PIPELINE_OVERVIEW.md). How to read the full-run
results against the two research questions: [`docs/RESULTS_INTERPRETATION_GUIDE.md`](docs/RESULTS_INTERPRETATION_GUIDE.md).

Spec: `USU_Logan_Tuition_Redesign_Unified_Pipeline_Plan_v5.1.docx`. Assumptions, gap defaults and design decisions
(the G/Q/D/R IDs cited in code) are in [`docs/ASSUMPTIONS.md`](docs/ASSUMPTIONS.md).

## Setup (Linux)

```bash
python3 -m venv venv
```

```bash
./venv/bin/pip install -r requirements.txt
```

```bash
cp .env.example .env
```

`.env` is gitignored. In the cloud sandbox the network proxy injects the real OpenAI key, so the placeholder value
`proxy-injected` stays. On your own machine, put your key in `.env`. Never commit it.

## Runbook

Phase 1: research ingestion, traits, profiles and deterministic billing (each step takes seconds).

```bash
./venv/bin/python src/data_prep.py            # freeze data/research -> data/profiles/*_frozen_v1.csv (--force to refreeze)
./venv/bin/python src/generate_traits.py
./venv/bin/python src/build_profiles.py
./venv/bin/python src/billing_engine.py --validate-schema
./venv/bin/python -m pytest -q
```

Phase 2: the micro-test gate (12 calls, about $0.02 on gpt-6-luna) must pass before the full run. The start drift
check below runs the same 12 calls and the same gates, so in the full-run sequence it doubles as the micro gate.

```bash
./venv/bin/python src/generate.py --dry-run   # render all prompts, token and cost estimate, no API calls
./venv/bin/python src/generate.py --micro     # exits non-zero unless all 6 gates pass
```

v5.4 format bake-off (done 2026-12-14; card chosen; about 396 calls, $0.50):

```bash
./venv/bin/python src/holdout.py              # 60 holdout profiles (never in the main sample)
for f in card backstory interview; do
  ./venv/bin/python src/generate.py --micro --format $f --out outputs/gpt4/format_bakeoff/micro_$f
  ./venv/bin/python src/generate.py --ledger data/holdout/scenario_ledgers.jsonl --format $f --no-attitude-noise \
      --out outputs/gpt4/format_bakeoff/holdout_$f
done
./venv/bin/python src/format_bakeoff.py       # pre-registered selection rule -> bakeoff_report.json
```

Full-run sequence: about 4,450 calls and $3.40 on gpt-6-luna (decision calls about 3.3k input and 1.8k output tokens,
reasoning included, at unverified aggregator prices of $0.10/$0.50 per million), roughly 3–3.5 hours with 4 workers:
the main paired run is 2,012 calls (about $2.45, 2–2.25 hours), the replicates 400 (about $0.50, 25–30 minutes), the
two drift checks 12 each, and the no-bill P1 call 2,012 (1,006 people × seeds 42 and 43; about $0.40, 25–40 minutes). If a step is stopped part-way, re-run the same command: it resumes where it left off.
Each run folder records a design fingerprint, and `generate.py` refuses to resume into a folder whose answers came
from a different prompt or config version (`--allow-mixed-resume` overrides).

```bash
./venv/bin/python src/generate.py --drift-sentinel start   # 12 calls; also the micro gate: stop unless ALL_PASS
./venv/bin/python src/generate.py             # crash-safe: re-run the same command to resume
./venv/bin/python src/generate.py --replicates             # 400 calls, seed 43 -> outputs/gpt4/replicates/
./venv/bin/python src/generate.py --drift-sentinel end     # 12 calls
./venv/bin/python src/p1_separate.py --seeds 42,43          # 2,012 calls (~$0.40): P1 with no bill -> outputs/gpt4/p1_separate/
./venv/bin/python src/fidelity_export.py      # -> outputs/fidelity/ (continuity-ready file + diagnostics)
```

The optional secondary sweep adds the gao_standardized offer format (Model B was removed on 2026-12-14: no public USU source).

```bash
./venv/bin/python src/billing_engine.py --secondary-sweeps && ./venv/bin/python src/generate.py --secondary-sweeps
```

Phase 3: verification, psychometrics, leakage audit and policy reports.

```bash
./venv/bin/python src/verify.py               # 10 gates; exits non-zero on failure
./venv/bin/python src/compute_metrics.py
./venv/bin/python src/bias_audit.py
./venv/bin/python src/merge_master.py
./venv/bin/python src/regression.py           # skipped unless Mode 2 benchmarks exist
./venv/bin/python src/aggregate_policy.py
./venv/bin/python src/research_questions.py     # RQ1-RQ2 tables, both P1 measures -> outputs/policy_reports/research_questions/
./venv/bin/python src/tuition_breakdown.py      # credit histograms, bills by band x plan, total change -> outputs/policy_reports/tuition_breakdown/
./venv/bin/python src/university_rollup.py      # one-year totals scaled to 15,166 continuing UG (revenue, SCH, sections, FTE) -> outputs/policy_reports/university_rollup/
./venv/bin/python src/export_workbook.py        # raw responses + prompts -> outputs/gpt4/full_run_workbook.xlsx
```

Every Phase 3 script accepts `--run-dir`, `--tag` and `--out-root`. For example, to dry-run the reports on the
micro-test data:

```bash
./venv/bin/python src/aggregate_policy.py --run-dir outputs/gpt4/micro --tag micro --out-root /tmp/p3
```

## Outputs

| Path | Contents |
|---|---|
| `outputs/gpt4/run_manifest.json` | Config snapshot, git commit, seeds, model, temperatures, K item ids, completion counts, token cost |
| `outputs/gpt4/responses_raw.jsonl` | Append-only validated responses (one JSON line per scenario; the resume source) |
| `outputs/gpt4/full_run_workbook.xlsx` | Excel copy of the raw responses and the exact prompts (shared prompt text stored once in `Prompt_Template`; each row holds only what differs, and a `full_prompt` formula rebuilds the whole prompt), plus profiles, retries and run info |
| `outputs/gpt4/gpt4_errors.csv` | api_error / parse_error / billing_or_toggle_violation, plus token-guard and final-failure rows |
| `outputs/gpt4/gpt4_full_responses.csv` | V3-compatible (rows, K+4) table: synthetic_id, scenario_id, model, reasoning, q_1..q_15 |
| `outputs/gpt4/decisions/gpt4_full_decisions.csv` | Decisions linked 1:1 to responses |
| `outputs/gpt4/verified/verify_report_full.json` | 10-gate verification |
| `outputs/metrics/` | Cronbach's alpha, within-construct r, item stats by policy model (Mode 2 skipped: no benchmarks) |
| `outputs/bias_audit/` | Cramér's V for demographics × items and decisions, plus `cramers_v_skipped_log.csv` |
| `outputs/master_results.csv` | One row per item (K rows) |
| `outputs/policy_reports/sample1_headline_deltas.csv` | Change in return rate (H1) and in credits among returners (H2), by college, load and aid_type |
| `outputs/policy_reports/research_questions/` | RQ1–RQ2 tables: attitude and structure-preference deltas, enrollment and credits, choice transitions, absorbers, binding constraints |
| `outputs/policy_reports/calibration_audit_summary.csv` | Hemelt–Stange targets, need-grant disclosure, 15-to-12 diagnostic, format assertion, weighting guardrail |

## Design notes

- **Zero leakage (per arm).** Sex, race/ethnicity, first-generation status and age band never reach a prompt in the
  `full_conditioned` (headline) arm. They appear only for `demographic_conditioned` profiles, the stereotype test arm.
  The gate scans every prompt against its arm.
- **Validation.** Each answer passes a JSON schema, then Pydantic, then economic checks:
  - The billing delta must be copied exactly.
  - The option, decision code, credits and absorber must be consistent with each other.
  - fixed_shift profiles may not use extra work hours.
  - Borrowing must stay within the student's ceiling.

  A failed answer is re-asked with the validator's feedback, up to 3 attempts.
- **Micro-test selection.** One trait-balanced undergraduate from each of the 6 colleges (12 calls). Trait
  descriptions appear without bare LOW/MODERATE/HIGH labels (a bare label invites double-negative misreadings of
  reverse items). Earlier micro attempts are kept in `outputs/gpt4/micro_iterations/`.
- **Model.** `gpt-6-luna` is a reasoning model. It requires `max_completion_tokens` and accepts only the default
  temperature (1), so the spec's 0.2 and 0.4 temperatures are recorded but not sent. The setting actually used is
  written to `run_manifest.json`. To switch back to gpt-4o, set `model_id: gpt-4o`, `supports_temperature: true`
  and `token_param: max_tokens`.
- **Pell (G23).** An estimated federal Pell Grant (2026-27: $7,395 max, $740 min) goes to the lowest-capacity
  households at the CDS all-full-time-undergraduate need-grant share (37.15%) and is prorated below 12 credits. It reduces the 'uncovered' amounts but
  not the institutional bill deltas.
- **Attitude noise (G24).** Each person gets a seeded answering style (acquiescent, extreme, midpoint or none) and a
  few item drifts, stated in the prompt and saved with each answer (`attitude_noise_plan`). The plan is the same
  under both policy arms. Parameters are in `config.yaml` (`attitude_noise`). `generate.py --no-attitude-noise` gives
  a baseline for comparison.
- **Weighting.** The college mix follows CDS 2025–26 J1 degree shares, so pooled results are roughly
  population-shaped by college. QCANR has only 37 profiles, so its subgroup results are imprecise. No further
  weighting is applied.
- **Transfer alternative.** Each undergraduate sees one transfer option: the cheapest program-available Utah 4-year
  public (University of Utah, UVU or Weber State) at verified 2026–27 prices, with $0 grants. SLCC and Snow College
  were removed along with the senior sample.
