# Interpreting the Full-Run Results: A Guide to RQ1–RQ2 (Run 3)

This guide uses the real numbers from **Run 3** (2026-12-15), the current full run:
- 1,000 continuing USU Logan undergraduates (Sample 1) under the Current Schedule and Model A: 2,012 paired scenarios
  with archetypes A1–A6, which are excluded from every table;
- gpt-6-luna, seed 42;
- 200 profiles re-run with seed 43 (replicates);
- P1 asked twice: in the bill prompt, and in a separate no-bill call with seeds 42 and 43.

Earlier runs and what changed between them are in [`RUN_HISTORY.md`](RUN_HISTORY.md). An earlier version of this guide
covered Run 1, the retired two-sample run; it is in git history.

The two research questions:
- **RQ1.** How might the policy change affect attitudes among current undergraduates? This covers the five attitude
  constructs and the preferred tuition structure (P1).
- **RQ2.** How might it affect their enrollment: whether they return and how many credits they take?

Tables are in `outputs/policy_reports/` (`sample1_headline_deltas.csv`, `research_questions/`,
`calibration_audit_summary.csv`, `tuition_breakdown/`). The university-scale totals are summarized in §5;
the rollup's output tables are not committed.

---

## 1. Six reading skills to use before looking at any result

### 1.1 A paired delta is a within-person comparison
Every student answers under both rules with the same profile, household, traits, answering style, item order and
transfer option. "Model A − Current" is the change for the *same* person, which removes most between-person noise. A
paired delta is not a comparison between two groups of students.

### 1.2 Read the confidence interval before the delta
The return-rate change is +3.9 points with a 95% CI of 1.7 to 6.2. "Model A raises return" is supported; "by about
4 points" is the point estimate, and anything from about 2 to 6 points fits the data. When a CI crosses zero, say
"no detectable change", not "no change".

### 1.3 The model's own randomness sets a floor
The same model answering the same prompt with a different seed changes:
- its decision 18% of the time (replicate agreement 0.818);
- the return status 11.5% of the time.

These flips go both ways and roughly cancel in averages. Individual records flip often; group means are much more
stable. A difference between two runs is only meaningful if it is larger than this noise or runs in one direction.
Between Run 2 and Run 3, nonresident flips went 106 to return vs 14 to leave, so that difference is real.

### 1.4 Trust the differences more than the levels
**Status-quo leave is 21.1%** (students who would transfer or stop out under the *current* schedule). The retention
benchmark is 4.7% (band 3–13.4%), so the simulated level is too high, mostly from nonresidents (56%). The paired
differences are less exposed: a bias that affects both rules equally cancels in "Model A − Current".

### 1.5 Many subgroups means some false alarms
The headline tables split by college, load, aid type, program structure and residency, about 25 cells. At 95%
confidence, expect one or two "significant" cells by chance. Trust a subgroup result when:
- its CI is far from zero;
- it has a clear mechanism;
- it holds in more than one run.

### 1.6 Know the size of each person's bill change first
Under Model A at the student's usual load:

| Bill change | Students |
|---|---|
| No change | 467 |
| Decrease of more than $500 | 80 |
| Decrease of $0–500 | 74 |
| Increase of $0–250 | 84 |
| Increase of $250–750 | 80 |
| Increase of more than $750 | 215 |

Many "no change" students hold the hold-harmless credit. At their usual load the bill is identical, but dropping a
course still saves money under per-credit pricing, so the marginal price changes even when the bill does not.

---

## 2. Check that the run is sound before interpreting it

| Check | Run 3 | Read as |
|---|---|---|
| Completion | 2,012/2,012 valid (2,011 first try); 1 error-log row | complete |
| Verify gates | 9 of 10 pass; all three hard stops pass (reverse polarity, billing drift, toggle fidelity) | sound |
| Gate 4 (ceiling, soft) | 1 row answered 5 on more than 70% of items, from a scripted extreme or acquiescent answering style (G24) | documented side-effect |
| Reverse items | all negative; q_10 weakest at −0.46 | items read correctly |
| Cronbach's alpha | debt 0.96, certainty 0.78, fairness 0.92, credit efficiency 0.76, planning stress 0.77 | all above 0.70; debt slightly redundant |
| Demographic arm vs headline arm | alphas within 0.03; bias audit 0 flags (max Cramér's V 0.13) | no stereotype signal |
| Replicates (seed 43) | decision 82%, P1 90%, items within 1 point 97% | noise floor for §1.3 |
| Hemelt–Stange calibration | 3 of 4 in band; the 15+ raw row is 0.136 vs a 0.135 limit | the credit response is in the empirical range |
| Retention benchmark | 21.1% vs 4.7%: **fails** (soft benchmark, not a gate) | levels need care (§1.4) |

**What to say:** the run is complete and internally consistent. The credit-load response matches the empirical
evidence. The level of leaving is too high, so lead with paired differences.

---

## 3. RQ1: attitudes

### 3.1 The five constructs: planning stress moves, the rest barely do
Paired change, Model A − Current, on the 1–5 scale (n = 1,000):

| Construct | Current | Model A | Change (95% CI) |
|---|---|---|---|
| Planning stress | 3.40 | 3.82 | **+0.42** (0.38 to 0.46) |
| Credit efficiency | 2.97 | 3.09 | +0.11 (0.08 to 0.14) |
| Debt aversion | 3.71 | 3.73 | +0.03 (0.01 to 0.05) |
| Cost certainty | 3.67 | 3.62 | −0.05 (−0.08 to −0.02) |
| Fairness | 3.32 | 3.32 | 0.00 (−0.02 to 0.03) |

The planning-stress change comes almost entirely from one item:

| Item | Current | Model A | Change |
|---|---|---|---|
| q_10 "could plan my class schedule without worrying about what each class costs" | 2.86 | 1.91 | **−0.94** |
| q_15 "would spend a lot of time weighing whether each class is worth what it costs" | 3.48 | 3.74 | +0.26 |
| q_14 "would drop or skip a minor or a second major to save money" | 3.33 | 3.48 | +0.15 |
| q_9 "would still take classes outside my degree requirements just because they interest me" | 3.37 | 3.27 | −0.09 |

**Teaching point.** Per-credit pricing puts a price tag on each class, and students say so. The main attitudinal cost of
Model A is the cognitive load of pricing every course, not a change in how fair or affordable the system feels.

### 3.2 Preferred tuition structure (P1): use the no-bill measure
P1 is asked two ways, and they measure different things.

**Given your bills (in the decision prompt).** Both arms' prompts list the student's own net bill under both plans:
- 36% prefer Model A in the Current-schedule prompt and 39% in the Model A prompt;
- the arm difference is +2.6 points (CI −0.1 to 5.3).

This measure follows the bill almost entirely:
- where Model A raises the bill, 0–4% prefer it;
- where it lowers the bill, 93–100% prefer it.

So it restates the bill difference; it is not a stable attitude.

**Structure preference (separate call, no bill).** 25% prefer Model A. The same person gives the same answer across
the two seeds 78% of the time. It follows the student's situation:

| Group | Share preferring Model A |
|---|---|
| Part-time (9–11 credits) | **57%** |
| 12 credits / 13–14 / 15+ | 25% / 22% / 16% |
| ENGR / HSB (differentials pooled under Model A) | 48% / 43% |
| CAS | 14% |
| Bill falls under Model A (≤ $500 / > $500) | 59% / 48% |
| Bill rises by more than $750 | 13% |

### 3.3 Answer to RQ1
> In this simulation, Model A barely changes students' debt, fairness or cost-certainty attitudes, but it clearly
> raises planning stress: under per-credit pricing students no longer feel they can plan classes without weighing each
> one's cost. Without seeing a bill, a quarter of continuing students prefer the per-credit structure. Support is a
> majority only among part-time students and those whose program differential would be pooled (engineering,
> business), and lowest among full-time students whose bills would rise most.

What the data do **not** show:
- whether real students feel this planning stress (no item benchmarks exist; R11);
- campus-wide opinion shares (see §5 for population scaling).

---

## 4. RQ2: enrollment

### 4.1 Return rate rises
| Outcome | Current | Model A | Change (95% CI) |
|---|---|---|---|
| Return rate (n = 1,000) | 78.9% | 82.8% | **+3.9 points** (1.7 to 6.2) |

Why does a price change that raises many bills *raise* return? The subgroups show where it comes from.

| Group | Change in return rate |
|---|---|
| HSB (Model A removes the business differential) | **+17.2 points** (9.1 to 25.3) |
| ENGR | +7.5 (0.7 to 14.2) |
| CAS / EEJ / QCANR | +1.9 / +0.4 / 0.0 (CIs cross zero) |
| Residents (leave 10.5% → 5.2%) | +5.2 points |
| Nonresidents / WUE | +0.8 / +1.3 points |
| Bill falls by more than $500 | **+26.3 points** (15.9 to 36.6) |
| Bill unchanged at the usual load | +5.6 (2.4 to 8.7) |
| Bill rises by more than $750 | −4.2 (−9.2 to +0.9) |

- **Most of the gain comes from students whose bill falls** (business and engineering) or for whom Model A makes a
  lighter load cheaper. Students facing large increases return slightly less, but that CI crosses zero.
- **The +5.6 points among students whose bill does not change** suggest the per-credit option (staying at one fewer
  course for less money) keeps some would-be leavers. Status-quo leaving is high in this simulation, so this gain may
  be overstated (§1.4).

### 4.2 Returners take fewer credits: the main effect
| Outcome | Current | Model A | Change (95% CI) |
|---|---|---|---|
| Credits among students who return under both rules (n = 742) | 13.17 | 12.74 | **−0.43** (−0.52 to −0.34) |

The reduction is concentrated where per-credit pricing bites:

| Group | Change in credits |
|---|---|
| Usual load 15+ | **−0.84** (−0.98 to −0.69) |
| Usual load 12, and part-time | about 0 |
| Bill rises by more than $750 | −1.22 (−1.49 to −0.95) |
| Bill unchanged at the usual load | −0.44: the marginal course now has a price |

This matches the Hemelt & Stange (2016) evidence on marginal pricing: 3 of the 4 calibration targets are in band.

### 4.3 Choice transitions (n = 1,000)

| Current-schedule choice → Model A choice | Students |
|---|---|
| Usual load → one course fewer | 125 |
| Transfer → stay at USU (45 at one fewer course, 31 at the usual load) | 76 |
| Stop-out → stay at USU | 10 |
| Usual load → transfer or stop-out | 30 |

Under Model A, the transfer count falls from 140 to 95, and one-course-fewer rises from 135 to 275.

### 4.4 How returners absorb an increase (277 returners whose bill rises)
| Primary way of absorbing it | Share |
|---|---|
| Fewer credits | 41% |
| More student loans | 21% |
| More work hours | 18% |
| Family contribution | 14% |
| Emergency savings | 6.5% |

Binding constraint under Model A vs Current:
- "tuition increase breached the budget": 4.3% → 11.5%;
- "competitor net price or commute advantage": 14.1% → 9.5%.

### 4.5 Answer to RQ2
> In this simulation, Model A changes how much continuing students enroll more than whether they enroll. Returners
> take 0.43 fewer credits on average, and about 0.8 fewer among students who usually take 15 or more, mostly by
> dropping one course. Return rises about 4 points, driven by students whose bills fall (business, engineering)
> and by students who use the cheaper lighter load to stay instead of leaving. Students facing the largest
> increases return slightly less often, a difference the data cannot separate from zero.

---

## 5. Population scale (what it means for USU)

`src/university_rollup.py` scales Run 3 to the 15,166 CDS 2025-26 continuing degree-seeking undergraduates. Two
caveats apply first:
- The 15,166 is USU-wide (all campuses), so these totals are an upper bound for Logan.
- Leave rates are recalibrated to the 4.7% benchmark before scaling (assumptions U1–U10 in `ASSUMPTIONS.md`).

| One year, Model A − Current | Static (usual loads) | Behavioral (recalibrated) | Behavioral, raw |
|---|---|---|---|
| Net revenue (tuition + fees − institutional aid) | +$6.0M (4.4 to 7.6) | −$0.5M (−5.2 to +3.8) | +$3.4M |
| Headcount | 0 | +108 (−10 to +206) | +606 |
| Student credit hours per semester | 0 | −4,359 (−2.3%) | +3,098 |
| Class sections / instructional faculty FTE per semester | 0 | about −51 / −15 | — |

Read this as:
- **Pricing alone raises revenue.** At current loads, Model A brings in about $6M more a year.
- **The credit response can erase it.** Once students take fewer credits, the net change is about zero and its sign
  depends on the leave-rate assumption.
- **Nonresidents pay more and HSB students less.** At usual loads, nonresidents pay about $1,900 more per student per
  year; HSB students pay about $2,650 less.

---

## 6. Talking points

1. **Model A mainly changes how many credits students take.** Among 15+ credit students, the average falls by almost a
   full credit.
2. **Return does not fall; it rises modestly.** The gain is concentrated where bills fall and where a lighter load
   becomes a cheaper way to stay.
3. **The attitudinal cost is planning stress.** Students no longer feel they can plan classes without weighing each
   one's cost. Fairness and affordability attitudes barely move.
4. **A quarter prefer per-credit pricing**, rising to a majority of part-time students. Full-time students facing
   increases are the least supportive.
5. **The revenue gain at current loads is largely offset by the credit response.**

## 7. Limitations to state whenever you present these results

- **Synthetic students.** This is a pre-pilot instrument (`FIDELITY.md`), not a survey of real USU students.
- **Status-quo leaving is miscalibrated** (21.1% vs 4.7%). Return-rate levels and the retention part of any total are
  the least reliable numbers.
- **Household finances are assumed** (G5). They drive levels more than anything else.
- **Results are unweighted** except the rollup. Colleges are sampled in CDS proportions; QCANR (37) and EXPL (80) are
  small.
- **One semester** of choices. Hold-harmless expiry, cumulative credits and time to degree are not simulated.
- **The answering styles are scripted** (G24), so part of the attitude-item variance is injected.

## 8. Exercises

1. Recompute the return-rate change for residents only. Explain why residents drive the gain although nonresidents
   leave far more often.
2. The rollup recalibrates status-quo leaving to 4.7%; its assumptions are in
   `ASSUMPTIONS.md` §4d. Explain why the behavioral revenue change depends on this
   target, and which way a target at the top of the band (13.4%) would push it.
3. Compare P1 "given your bills" with the no-bill measure for the 467 students whose bill does not change. Which
   measure moves with the rule shown?
4. Using `outputs/fidelity/run_agreement.csv` and the replicate files, estimate how much of the +3.9-point return
   change could be seed noise.
