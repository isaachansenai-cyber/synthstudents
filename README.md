# USU Logan Tuition Redesign: Unified Synthetic Student Simulation Pipeline (V5.1)

This pipeline runs paired counterfactual simulations of Fall 2027 enrollment decisions under the **current USU Logan
tuition schedule** and the **draft per-credit model (Model A)**. There are two synthetic samples:

- **Sample 1:** 150 continuing undergraduates per eligible 2025 college, plus the deterministic archetypes A1–A6.
- **Sample 2:** 100 Logan-admitted Utah seniors at each of 10 feeder high schools.

All bills are computed deterministically before inference. The LLM (`llm.model_id` in `config.yaml`, currently
`gpt-6-luna`) only chooses among priced options and answers 15 Likert attitude items.

Full stage-by-stage description: [`docs/PIPELINE_OVERVIEW.md`](docs/PIPELINE_OVERVIEW.md). How to read the full-run
results against the three research questions: [`docs/RESULTS_INTERPRETATION_GUIDE.md`](docs/RESULTS_INTERPRETATION_GUIDE.md).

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

Phase 2: the micro-test gate (12 calls, about $0.02 on gpt-6-luna) must pass before the full run.

```bash
./venv/bin/python src/generate.py --dry-run   # render all prompts, token and cost estimate, no API calls
./venv/bin/python src/generate.py --micro     # exits non-zero unless all 6 gates pass
```

Full paired run: 3,812 calls, about $5 on gpt-6-luna (about 3.3k input and 1.8k output tokens per call, reasoning
included, at unverified aggregator prices of $0.10/$0.50 per million). The 2026-12-06 run took about 2.8 hours with 4
workers (about 10 s per call). If it is stopped part-way, re-run the same command: it resumes where it left off.

```bash
./venv/bin/python src/generate.py             # crash-safe: re-run the same command to resume
```

The optional secondary sweeps add Model B and the gao_standardized offer format.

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
./venv/bin/python src/research_questions.py     # RQ1-RQ3 tables -> outputs/policy_reports/research_questions/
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
| `outputs/policy_reports/sample2_headline_deltas.csv` | Change in Logan share (H3) and switching shares, by feeder school |
| `outputs/policy_reports/research_questions/` | RQ1–RQ3 tables: attitude and structure-preference deltas, S1 enrollment and credits, S2 school choice, transitions, absorbers, binding constraints |
| `outputs/policy_reports/calibration_audit_summary.csv` | Hemelt–Stange, CDS diagnostics, need-grant disclosure, format assertion, weighting guardrail |

## Design notes

- **Zero leakage.** Sex, race/ethnicity and first-generation status never reach a prompt. The gate scans every
  prompt; they are re-joined only in `bias_audit.py`.
- **Validation.** Each answer passes a JSON schema, then Pydantic, then economic checks:
  - The billing delta must be copied exactly.
  - The option, decision code, credits and absorber must be consistent with each other.
  - fixed_shift profiles may not use extra work hours.
  - Borrowing must stay within the student's ceiling.
  - Price-out is valid only if no option fits the household's financing.

  A failed answer is re-asked with the validator's feedback, up to 3 attempts.
- **Micro-test selection.** It is trait-balanced within the 3 colleges and 3 GPA-cliff schools. Trait descriptions
  appear without bare LOW/MODERATE/HIGH labels. See `outputs/gpt4/micro_iterations/README.md` for why.
- **Model.** `gpt-6-luna` is a reasoning model. It requires `max_completion_tokens` and accepts only the default
  temperature (1), so the spec's 0.2 and 0.4 temperatures are recorded but not sent. The setting actually used is
  written to `run_manifest.json`. To switch back to gpt-4o, set `model_id: gpt-4o`, `supports_temperature: true`
  and `token_param: max_tokens`.
- **Pell (G23).** An estimated federal Pell Grant (2026-27: $7,395 max, $740 min) goes to the lowest-capacity
  households at the CDS need-grant shares and is prorated below 12 credits. It reduces the 'uncovered' amounts but
  not the institutional bill deltas.
- **Attitude noise (G24).** Each person gets a seeded answering style (acquiescent, extreme, midpoint or none) and a
  few item drifts, stated in the prompt and saved with each answer (`attitude_noise_plan`). The plan is the same
  under both policy arms. Parameters are in `config.yaml` (`attitude_noise`). `generate.py --no-attitude-noise` gives
  a baseline for comparison. Calibration results are in `outputs/gpt4/noise_calibration/`.
- **Weighting.** All results are unweighted equal-group comparisons. Weighted totals stay suppressed until ODA or
  admit-cohort weights are added to `data/weights_optional/`.
