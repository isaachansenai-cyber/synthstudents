# Survey pre-test (branch `claude/marketing-survey-pretest`)

A synthetic pre-test of a USU marketing faculty survey, *Student Feedback on Proposed Increased Tuition Rates*, fielded
to the Run 3 synthetic undergraduates instead of the project's own question bank. Its purpose is to test the
instrument (how the questions read, how answers distribute, where wording or skip logic causes trouble) before real
students see it. It does not estimate real student opinion.

## Design

| Element | Choice |
|---|---|
| Respondents | The 1,000 Sample 1 profiles of Run 3, one survey each. Archetypes are excluded. |
| Survey text | Fielded verbatim from the Qualtrics Word export, frozen in `data/survey/survey_bank.json` by `src/survey_parse.py`. The survey's own response codes are kept. Wording issues are listed in the report, not fixed. |
| Block 1 (profile questions) | Facts the profile already holds are pre-filled, not asked: first generation, residency, campus, college and major, credits this term and next, graduation term. The model answers the rest (home state, second major, minor, funding mix, credits earned, fee avoidance), and each is flagged `source = model`. |
| What the student pays | Each persona states the student's current net bill at their usual load. The survey's prices (resident Model A) are shown as written. |
| Skip logic | Second major only for double majors, minor only for major + minor, intended college only for exploratory students. Q10b is empty when Q10a is 0 times, and Q4b is empty when Q4a is "no change". These rules are enforced by the validator, together with funding % totalling 100, home state vs residency (WUE states), and credits earned vs class standing. |
| Fidelity | As in Run 3: 50/50 demographic conditioning arm (results pool both arms) and G24 answering styles on the 22 rating rows. |
| Cadence | 12 drift-check calls at the start (the micro gate), 1,000 main calls (seed 42), 200 replicates (seed 43, 100 per arm, college-proportional), and the same 12 drift calls at the end. |
| Open text | Coded in a separate blind pass (`src/survey_code_text.py`, `prompts/survey_coding_v1.txt`). It sees only the question and answer, uses a fixed codebook per field, and assigns 1-3 codes per answer. |

## Micro gate (drift_start)

Five checks:
1. Completion.
2. Zero demographic leakage in the headline arm.
3. At most one straight-lined respondent.
4. At least 80% of rating rows use more than one value.
5. Distinct, substantive Q14 answers.

## Report

`src/survey_report.py` writes one workbook, `outputs/survey/survey_pretest_report.xlsx`, with three tabs:

- **Results**: every item.
  - Count and % per response, with the skip-logic base.
  - Mean and 95% CI for rating rows.
  - Theme counts and one example quote for open text.
  - Answer source (profile or model).
- **Breakdowns**: key items by college, residency and usual credit load.
- **Run quality + issues**:
  - Validity, first-try rate and cost per stage.
  - Replicate and drift agreement.
  - Consistency checks: Q5 vs usual load, and Q4a vs Q5.
  - The conditioning-arm comparison.
  - The survey wording issues.

## Caveats

- Answers are model-generated from synthetic profiles. They show how a plausible respondent population would move
  through the instrument, not what USU students think.
- The intro's course-fee examples ($120 ceramics, etc.) come before the fee-avoidance question, and synthetic answers
  repeat them. Real respondents may do the same.
- Course-fee averaging is not in the persona's current bill, and nonresident and WUE students see resident prices
  (as the survey shows them).
