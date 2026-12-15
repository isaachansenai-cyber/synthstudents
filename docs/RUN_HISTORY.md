# Full-run history

Every full run so far, from each run's `run_manifest.json`, the error log and git history. "Full run" means a run
that completed every stage end to end; partial or test runs are listed separately. The runs are called **Run 1–3**
here so they are not confused with the research-input IDs R1–R13 in `ASSUMPTIONS.md`.

**Current results = Run 3.** Its outputs are the live files under `outputs/`. Run 2 is archived; Run 1 exists only in
git history.

## Inventory

| | Run 1 | Run 2 | Run 3 (current) |
|---|---|---|---|
| Main run created (UTC) | 2026-12-06 05:00 | 2026-12-14 20:44 | 2026-12-15 02:17 |
| Code commit (manifest) | b343c5a; resumed at acef607 / 10d406c (only `research_questions.py` changed) | 94e74ae | 2cc5174 |
| Results committed in | 2ca9ec1 | 372455f | outputs/ on the PR branch |
| Schema / prompts | 5.1.1 / v5_1 | 5.4.0 / v5_4 | 5.4.0 / v5_4 |
| Design fingerprint | none (added in 5.4) | 230f0e960570974c | 87428a0c850aa096 |
| Sample | 1,906 profiles: 900 continuing UG (150 per college) + 1,000 admitted seniors + A1–A6 → 3,812 scenarios | 1,006 profiles (1,000 by CDS shares + A1–A6) → 2,012 | same 1,006 profiles → 2,012 |
| Plans | Current, Model A (Model B only in P1) | Current, Model A (Model B only in P1) | Current, Model A |
| Stages | main | main, replicates, drift start / end | main, replicates, drift start / end, no-bill P1 (2,000 calls), tuition breakdown, university rollup |
| Cost (logged) | $1.24 (resumed session only; first session not logged) | $2.93 | $3.38 |
| Runtime (logged) | 2,845 s (resumed session only); about 3 h wall clock | 8,479 s | 9,425 s |
| Error-log rows | 1,798 (1,791 token-guard warnings, 6 parse errors, 1 billing/toggle violation) | 3 | 1 |
| Where the outputs are | `git show 2ca9ec1:outputs/...` (`responses_raw.jsonl` was never committed) | `outputs/gpt4/archive/main_run_20261214_prefix/` | `outputs/gpt4/`, `outputs/{metrics,bias_audit,fidelity,policy_reports}/` |

Excluded: a schema 5.2 run on 2026-12-11 that was cancelled at 432 of 1,812 scenarios (snapshot 85e184e, 8c0884d).

## What changed between runs

**Run 1 → Run 2.**

| Change | Commit |
|---|---|
| Admitted-senior sample (S2) removed | ce1f575 |
| CDS 2025-26 anchoring: 1,000 students allocated by CDS college shares (Run 1: 150 per college) | 659ac0c |
| Items and constructs rewritten (USU affinity and program fit replaced by credit efficiency and planning stress) | 659ac0c |
| v5.4 fidelity design: demographic arm, card persona, neutral P1 labels, replicates, drift sentinels, design fingerprint | 63963c3 |
| Anchor fixes and 10% item drift | b372f2c, 414349c |
| q_7 reworded | 491f069 |

**Run 2 → Run 3.**

| Change | Commit |
|---|---|
| Model B removed; P1 lists both of the person's bills, plus a separate no-bill P1 call | 9efba09 |
| Retention benchmark (4.7% status-quo leave) and tuition breakdown added | 9efba09 |
| Transfer alternative priced at the student's own residency (`billing.transfer_price_by_residency`) | fff0298 |

Profiles, items and scenario IDs are identical in Runs 2 and 3, so those two runs can be compared record by record.
Run 1 used different people under the same IDs (for example `S1_CAS_0001` is resident in Run 1 and nonresident now),
different items and a different schema. Compare it with the later runs at summary level only.

## Results by run

| Measure | Run 1 | Run 2 | Run 3 |
|---|---|---|---|
| Verify gates passed | 9/10 | 9/10 | 9/10 |
| Ceiling rows (gate 4, soft) | 17 | 5 | 1 |
| Status-quo leave (target 4.7%, band 3–13.4%) | 31.3% | 26.3% | 21.1% |
| … resident / nonresident / WUE | 23% / 82% / 50% | 9% / 76% / 30% | 10% / 56% / 8% |
| Return rate, Model A − Current | +6.9 pts (4.5 to 9.3)* | +2.7 (0.7 to 4.7) | +3.9 (1.7 to 6.2) |
| Credits among returners, Model A − Current | −0.39* | −0.40 (−0.50 to −0.31) | −0.43 (−0.52 to −0.34) |
| Hemelt–Stange targets in band (of 4) | 4 | 4 | 3 (15P_RAW 0.136 > 0.135) |
| Replicate agreement: decision / P1 | — | 0.868 / 0.655 | 0.818 / 0.900 |
| Bias audit flags | 0 | 0 | 0 |

\* Run 1's sample was 150 students per college, so its deltas mix sampling and pipeline changes.

Between Runs 2 and 3:
- Nonresident and WUE students moved from leaving to returning in one direction only (106 to return vs 14 to leave;
  WUE 30 vs 1).
- Resident flips were symmetric (33 vs 38) and inside the main-vs-replicate noise.
- This points to the transfer-price fix (fff0298) as the likely cause. The only ablation evidence is the 60-profile
  side check, where nonresident leave went from 71% to 50%.

## Open issues after Run 3

- **Status-quo leave is still too high.** 21.1% against the 4.7% benchmark. Nonresidents leave at 56%. Report levels
  with caution, and prefer the paired differences.
- **One Hemelt–Stange target is out of band.** HS_ATTEMPT_15P_RAW is 0.136, just above the 0.135 limit.
- **Replicate decision agreement fell** from 0.868 to 0.818. This is mostly compositional: more nonresidents now sit
  near 50% leave, where repeat answers flip most.
- **The start drift sentinel fails micro gate 3** (reverse polarity on 12 answers) in both Run 2 and Run 3. The
  full-run polarity passes.
- **Population totals** (`src/university_rollup.py`) recalibrate the leave rate to the benchmark before scaling. With
  recalibration the behavioral revenue change is −$0.5M a year (CI −5.2 to +3.8M); without it, +$3.4M. The sign
  depends on that choice.
