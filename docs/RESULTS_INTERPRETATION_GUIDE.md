# Interpreting the Full-Run Results: A Mentoring Guide to RQ1–RQ3

> **Out of date (schemas 5.3 and 5.4, 2026-12-11 and 2026-12-14).** This guide describes the retired two-sample run of 2026-12-06. Since then
> the high-school sample was removed, the profiles were re-anchored on the CDS 2025–26 with 1,000 undergraduates and
> a program structure, and the attitude items were replaced with policy trade-off constructs (credit efficiency,
> planning stress). Schema 5.4 added the fidelity design in [`FIDELITY.md`](FIDELITY.md): a 50/50 demographic test arm
> (read headline results from the `full_conditioned` arm), neutral P1 labels, and randomized orders.
> On 2026-12-14 Model B (no public USU source) was removed everywhere: the study compares the Current Schedule with
> Model A only. P1 is now measured twice: in the bill prompt, with the person's own net bill under both plans listed
> ("preference given your bills"), and in a separate call with no bill ("structure preference"). The Model B results
> in §3.2 and the Model B limitation and exercise below no longer apply.
> None of the numbers below apply to the current pipeline. The guide will be rewritten after the next full run.

This guide uses the real numbers from the full paired run of 2026-12-06:

- 3,812 scenarios, 1,906 profiles × 2 tuition rules, gpt-6-luna
- 900 continuing undergraduates (Sample 1, "S1") and 1,000 admitted Utah seniors (Sample 2, "S2"). The six archetypes are excluded from every table.

It is written as a walkthrough. Each section shows how to read a table before saying what it means. Every figure here comes from a file in the repo, so you can check it and redo the reasoning yourself.

| What | Where |
|---|---|
| Research-question tables | `outputs/policy_reports/research_questions/` (headline numbers in `rq_summary.json`) |
| Headline policy tables and calibration | `outputs/policy_reports/` |
| Verification report | `outputs/gpt4/verified/verify_report_full.json` |
| Reliability and bias audit | `outputs/metrics/`, `outputs/bias_audit/` |
| Per-person answers (with rationales) | `outputs/gpt4/decisions/gpt4_full_decisions.csv`, `outputs/gpt4/gpt4_full_responses.csv` |
| Every raw answer and the exact prompt behind it, in Excel | `outputs/gpt4/full_run_workbook.xlsx` |
| Regenerate the RQ tables | `./venv/bin/python src/research_questions.py` |

---

## 1. Six reading skills to learn before looking at any result

### 1.1 A paired delta is a within-person comparison

Every synthetic person was run twice: once with their Current Schedule bill and once with their Model A bill. These were kept fixed across the two runs:

- traits
- household finances
- aid
- answering style
- competitor prices

So for any outcome, the **delta = Model A value − Current value, averaged over people**. Because each person is compared with themselves, differences between people cancel out. What remains is the effect of the tuition rule plus the model's own randomness (see 1.3).

Every row in the `rq*_paired_deltas.csv` files has these columns:

| Column | Meaning |
|---|---|
| `n_pairs` | people in the group |
| `current_schedule`, `model_a` | the group's average under each rule |
| `delta` | the average within-person difference |
| `se` | standard error of the delta (sd of the person-level differences ÷ √n) |
| `ci95_low`, `ci95_high` | delta ± 1.96 × se |

For a yes/no outcome such as "returns to Logan", the averages are shares, so the delta is in **percentage points (pp)**. For example, 0.0689 means +6.9 pp.

### 1.2 Read the confidence interval before the delta

Treat a result as a real difference only if its 95% CI excludes zero. If the CI straddles zero, say "no detectable change". Do not say "a small decrease": the data are consistent with no change, or with a change in either direction.

**Exercise.** Find the RQ3 headline row: Logan share delta −0.015, CI −0.035 to +0.005. Before reading on, decide what you can claim.
*(Answer: no detectable change in whether seniors choose Logan. A drop of up to 3.5 pp or a rise of up to 0.5 pp would both be consistent with these data.)*

### 1.3 The model's randomness, and gross versus net flows

gpt-6-luna only runs at temperature 1, so the same prompt can get different answers. The two identical no-noise calibration runs (`outputs/gpt4/noise_calibration/`, 80 scenarios) measured how much answers change with nothing changed:

| Outcome | Agreement between two identical runs |
|---|---|
| Enrolls at Logan or not | 97.5% |
| Exact option chosen | 87.5% |
| Preferred tuition structure (P1) | 67.5% |

This randomness is already inside the standard errors: it adds variance to each person's difference, which widens the CI. It matters most when reading **transition tables** (current choice in rows, Model A choice in columns):

- **Gross flows** (each off-diagonal cell) include randomness. Even with no policy change, roughly 1 in 8 people would land in a different cell.
- **Net flows** are what the policy did: people moving A→B minus people moving B→A. Randomness moves people in both directions and largely cancels; a policy pushes mostly one way.

### 1.4 Trust the differences more than the levels

Absolute levels, such as "68.7% of continuing students return under the Current Schedule", depend on assumed inputs. These include household ability to pay, borrowing limits, and the scenario-assumed competitor prices. Even after the Pell estimate, 53% of S1 students had no fully covered Logan option under the Current Schedule. That is why the baseline return rate is lower than you would expect for continuing students.

Paired differences are much less sensitive to those inputs, because the same inputs appear on both sides. **Report deltas and say that levels are not calibrated.**

### 1.5 Many subgroups means some false alarms

Each RQ table cuts the data dozens of ways: college, aid type, toggles, school, Pell and others. At 95% confidence, about 1 in 20 subgroup cells will exclude zero by chance alone.

Put weight on a subgroup result only if:

- it is large, or
- it has a mechanism you can point to in the billing (see 1.6), or
- it matches a neighbouring subgroup.

### 1.6 Know the size of each person's bill change first

You cannot interpret behaviour without knowing who faces what change. This is the most important table in the run (`rq_summary.json → bill_change_distribution`; the change is per semester, at the person's usual load):

| Bill change under Model A | S1 continuing (n=900) | S2 seniors at 15 credits (n=1,000) |
|---|---|---|
| decrease more than $500 | 104 | 0 |
| decrease $0–500 | 49 | 0 |
| no change | 407 | 0 |
| increase $0–250 | 64 | 0 |
| increase $250–750 | 96 | 63 |
| increase more than $750 | 180 | 937 |

**S1, continuing students, faces a mix:**

- **No change (407).** This is almost entirely the two-year hold-harmless toggle: 394 of the 477 hold-harmless students see $0.
- **Decreases (153).** Most are in the Huntsman School of Business (HSB). 98 of its 150 students save more than $500 a semester (median −$2,529), because pooling removes the business differential.
- **Increases (340).** These are concentrated in CAS, EXPL and QCANR.
- **Overall:** the mean change is +$60 a semester; the median is $0.

**S2, admitted seniors, all face an increase at 15 credits.** The median is +$843 a semester; the average annual 15-credit price rises $1,630. The detail that drives RQ3 is the 12-credit price, from the ledger averages:

| Annual price | Current Schedule | Model A |
|---|---|---|
| 15 credits | $15,316 | $16,946 (+$1,630) |
| 12 credits | $15,293 | $15,424 (+$132) |

Under the Current Schedule, 12 and 15 credits cost the same: that is the plateau. Under Model A, the extra three credits cost about $1,500 a year. **Keep this in mind for every RQ3 result.**

---

## 2. Check that the run is sound before interpreting it

Before interpreting results, confirm the run is valid. Here is what to check and what this run shows.

1. **Completeness.**
   - 3,812 of 3,812 scenarios, all valid after at most one retry.
   - Only 7 answers needed a retry, all accepted on the second attempt: 6 had a code outside the allowed list and 1 had the wrong absorber for a competitor choice.
   - The other 1,791 rows in `gpt4_errors.csv` are long-prompt warnings, not errors.
2. **Verification: 9 of 10 gates pass**, including all three hard stops:
   - billing drift: 100% of the 3,812 bill changes copied exactly
   - toggle fidelity: 0 violations
   - reverse-item polarity: all five reverse items correlate negatively (−0.61 to −0.85)

   Gate 4 (ceiling) failed on **17 of 3,812 rows (0.45%)**. In those rows a person answered 5 on 11 or 12 of the 15 attitude items, past the spec's 70% limit. All 17 people had been assigned an *acquiescent* or *extreme* answering style. Producing that pattern is what those styles do (G24, `src/response_noise.py`), so this is a documented side-effect, not a defect in the decision data. The threshold was not loosened. The spec's remedy is to tighten the anti-circularity wording (`prompts/system_v5_1.txt`) or lower the extreme/acquiescent prevalence in `config.yaml → attitude_noise`.
3. **Reliability** (`outputs/metrics/`). Cronbach's α by construct:

   | Construct | α |
   |---|---|
   | certainty sensitivity | 0.86 |
   | debt aversion | 0.90 |
   | program fit priority | 0.92 |
   | fairness sensitivity | 0.93 |
   | USU affinity | 0.94 |

   These are high but no longer near 1.0 (gpt-6-luna without noise gave 0.95–1.00). The items are coherent without simply echoing the trait text.
4. **Leakage and bias** (`outputs/bias_audit/`).
   - 555 demographic × answer pairs were tested and none were flagged. The largest Cramér's V was 0.13, under the 0.15 flag line.
   - Sex, race/ethnicity and first-generation status never appear in a prompt, so this is a check on proxies (for example college or finances).
5. **External calibration** (`outputs/policy_reports/calibration_audit_summary.csv`). This is the strongest external-validity check in the project.
   - Hemelt & Stange (2016) studied real per-credit pricing. They found the share of students attempting more than 12 credits fell by about 7–12 pp.
   - In this run, among continuing students who return under both rules, that share fell by **8.7 pp**, inside the range.
   - The share at 15 or more credits fell 11.9 pp (target 7.1–13.5).
   - The change in planned credits was −0.39, inside the "no large change in credits earned" tolerance. Planned credits stand in here, because credits actually earned are not simulated.

   The CDS GPA-bin rows are diagnostic only: they are circular by construction.

**What to say:** the run is complete and internally consistent, and its main credit-load response matches the best real-world estimate. One soft gate fails for a documented reason. The levels are not calibrated, and the results are unweighted.

---

## 3. RQ1: How might the policy change affect attitudes toward USU among current and potential future undergraduates?

### 3.1 The five attitude constructs barely move

File: `rq1_attitude_construct_paired_deltas.csv`. Each construct is the mean of 3 items on a 1–5 scale, with reverse items flipped.

| Construct | Current | Model A | Delta | 95% CI |
|---|---|---|---|---|
| USU affinity | 3.599 | 3.597 | −0.002 | −0.015 to +0.011 |
| debt aversion | 3.179 | 3.181 | +0.003 | −0.010 to +0.016 |
| certainty sensitivity | 3.181 | 3.179 | −0.003 | −0.014 to +0.008 |
| program-fit priority | 3.503 | 3.500 | −0.003 | −0.013 to +0.008 |
| **fairness sensitivity** | 3.558 | 3.543 | **−0.016** | **−0.027 to −0.005** |

**How to read it.**

- **USU affinity.** This is the direct measure of attitude toward USU, and it shows **no detectable change** overall or in either sample:

  | Sample | Delta | 95% CI |
  |---|---|---|
  | S1 | +0.005 | −0.012 to +0.023 |
  | S2 | −0.009 | −0.028 to +0.010 |

- **Fairness sensitivity.** Only fairness sensitivity moves. Its delta is statistically real but tiny: 0.016 on a 3-item mean is about 1 person in 20 moving one item by one point.
  - The movement comes from seniors (S2: −0.034, CI −0.049 to −0.018) and from people whose bill rises more than $750 (−0.034).
  - People with no change move the other way (+0.035, CI +0.011 to +0.059).
  - A plausible reading: when a person's own bill rises, the model rates the fairness-of-pricing items a little differently. That fits the system prompt's instruction that people may object to pricing changes on fairness grounds.

**Why attitudes are so stable, and why that is partly by design.** Each person's attitude answers are anchored to fixed traits, and their answering style and item drifts are seeded identically in both arms (G24). The simulation therefore only detects attitude change if seeing a different bill changes how the model reads an item. It cannot detect slower processes that move real attitudes: word of mouth, news coverage, or a semester of paying the new bill. **A flat construct result means "no immediate framing effect", not "no attitude effect".** Say this explicitly when you present it.

### 3.2 Where attitude does respond: preferred tuition structure

File: `rq1_structure_preference.csv`. Question P1 asks every person which of three structures they would prefer for USU Logan:

- **Current**: plateau plus separate fees
- **Model A**: per-credit with pooled fees
- **Model B**: plateau with pooled fees, never priced for the person

Distribution by arm, from `decisions/gpt4_full_decisions.csv`:

| Arm the person saw | Prefers Current | Prefers Model A | Prefers Model B |
|---|---|---|---|
| S1 shown Current bill | 47.6% | 33.9% | 18.6% |
| S1 shown Model A bill | 25.6% | 18.7% | 55.8% |
| S2 shown Current bill | 46.5% | 23.0% | 30.5% |
| S2 shown Model A bill | 41.7% | 0.9% | 57.4% |

Support for Model A by bill change (paired deltas):

| Bill change | Prefers Model A (Current arm → Model A arm) | Delta | 95% CI |
|---|---|---|---|
| decrease >$500 | 33.7% → 48.1% | +14.4 pp | −2.0 to +30.8 |
| no change | 33.2% → 22.4% | −10.8 pp | −17.5 to −4.1 |
| increase $0–250 | 45.3% → 0.0% | −45.3 pp | — |
| increase $250–750 | 37.7% → 0.6% | −37.1 pp | — |
| increase >$750 | 22.8% → 1.0% | −21.8 pp | — |

**How to read it.**

1. **Seeing your own Model A bill sharply lowers support for Model A.** The delta is −18.8 pp (CI −21.4 to −16.3). That is far larger than the random churn, even though this item agrees only 67.5% of the time between identical runs. Seniors go from 23% to 0.9%.
2. **The response follows each person's own bill.** Among people with an increase, support collapses to about 0–1% at every size of increase. Among people with a large decrease, it rises to 48%, though the CI just includes zero.
3. **The biggest winner is Model B, which nobody was billed under.** Read this carefully. Model B is described without a price, so once someone has seen a concrete Model A bill, it works as a "none of the above" option. **The jump to Model B is best read as "I don't like the Model A bill I was shown", not as informed support for Model B.** Running the optional `--secondary-sweeps` (which prices Model B) would test this.
4. **"No change" people also move away from Model A** (−10.8 pp). They are mostly hold-harmless students. A plausible reading is that the prompt's fairness framing, or the knowledge that protection is temporary, lowers support even when today's bill is unchanged.

### 3.3 Answer to RQ1

> In this simulation, Model A does not change how current students or admitted seniors feel about USU itself: USU affinity is flat in both groups. It does sharply change how they feel about the *pricing structure*. Once shown their own Model A bill, almost no one facing an increase prefers Model A, including nearly every admitted senior. Most shift to an unpriced pooled-plateau alternative. Students whose bills fall, mostly in business, become more favourable. Expect the redesign's reputational risk to centre on perceived pricing fairness, not on attachment to USU, and to be concentrated among prospective students.

What you **cannot** claim from RQ1:

- long-run attitude change
- that Model B would actually be preferred once it is priced
- campus-wide percentages (the results are unweighted)

---

## 4. RQ2: How might the policy change affect enrollment behaviour among current undergraduates?

There are two margins:

- **Extensive:** does the student return to Logan at all?
- **Intensive:** how many credits do returners plan?

Always report both. Here they move in opposite directions.

### 4.1 Return rate rises, which seems backwards at first

`rq2_s1_enrollment_paired_deltas.csv`: return to Logan goes from **68.7% to 75.6%, +6.9 pp (CI +4.5 to +9.3)**.

A policy that raises the average bill increased returns. Do not report that without explaining it. The explanation comes from the bill-change table (1.6) and the option menu:

| Bill change | Return rate, Current → Model A | Delta | 95% CI |
|---|---|---|---|
| decrease >$500 | 50.0% → 80.8% | **+30.8 pp** | +21.5 to +40.1 |
| decrease $0–500 | 77.6% → 83.7% | +6.1 pp | −0.7 to +12.9 |
| no change | 73.2% → 79.9% | **+6.6 pp** | +3.3 to +10.0 |
| increase $0–250 | 75.0% → 78.1% | +3.1 pp | −4.4 to +10.7 |
| increase $250–750 | 74.0% → 74.0% | 0.0 pp | −7.1 to +7.1 |
| increase >$750 | 61.7% → 60.6% | −1.1 pp | −5.7 to +3.5 |

Three things drive the rise.

1. **Large decreases bring students back.** These are mostly HSB students whose business differential disappears. HSB's own return rate goes from 49.3% to 73.3% (+24.0 pp).
2. **Hold-harmless students get a cheaper lighter-load option.**
   - The hold-harmless credit freezes the usual-load bill, but dropping one course becomes cheaper under per-credit pricing.
   - Across S1, the one-course-fewer bill averages $5,012 under the Current Schedule and $4,544 under Model A.
   - In the no-change group, net movement out of transfer and into Logan is +28 people: 37 moved transfer→Logan, 9 moved Logan→transfer.
   - The model's own rationales say so, for example: *"$0.00 change; I would stay at Logan and drop the General education course, since it does not delay graduation and lowers my bill by $761 per semester."*
   - Overall, the share of S1 students with at least one fully covered Logan option rises from 46.7% to 52.9%.
3. **Large increases do not push students out on this margin.** For increases over $750, the change is −1.1 pp with a CI of ±4.6. In this simulation, students facing large increases adjust their load instead of leaving (4.2).

**Teaching point.** The headline rise is a *composition* result: it depends on who gets decreases and on hold-harmless. If hold-harmless were dropped, or the HSB differential were not pooled, the sign could flip. Present the bill-change breakdown, not just the headline.

### 4.2 Returners take fewer credits: the main effect of the increases

Among the 588 students who return under both rules, planned credits go from **14.21 to 13.82, −0.39 (CI −0.49 to −0.29)**.

| Subgroup | Delta in planned credits | 95% CI |
|---|---|---|
| increase >$750 | **−1.22** | −1.51 to −0.93 |
| increase $250–750 | −0.55 | −0.89 to −0.22 |
| decrease >$500 | +0.47 | +0.13 to +0.81 |
| usual load 15+ | −0.59 | −0.73 to −0.45 |
| usual load 12 | +0.02 | −0.06 to +0.11 |
| debt-averse | **−0.62** | −0.78 to −0.46 |
| comfortable with debt | −0.16 | −0.27 to −0.04 |
| no hold-harmless | −0.57 | −0.73 to −0.40 |
| hold-harmless | −0.25 | −0.37 to −0.13 |
| Pell recipient | −0.50 | −0.68 to −0.32 |
| no Pell | −0.34 | −0.45 to −0.22 |

Note the comparison in each pair. Debt-averse students cut credits about four times as much as debt-tolerant students. Hold-harmless halves the cut. Students already at 12 credits cannot go lower without losing full-time status, so they do not.

Transitions (`rq2_s1_choice_transitions.csv`): 94 people move from usual load to one course fewer, and 17 move back. The net flow toward a lighter load is 77, far beyond random churn. As shown in §2, the share planning more than 12 credits falls 8.7 pp, inside the Hemelt–Stange range. **This is the most externally validated finding in the run.**

### 4.3 How students absorb increases

`rq2_s1_how_increases_are_absorbed.csv`: 230 returners face a bill increase under Model A. Their main way of absorbing it:

| Primary absorber | Share |
|---|---|
| take fewer credits | 32.2% |
| family pays more | 25.7% |
| more student loans | 24.8% |
| work more hours | 10.4% |
| draw down emergency savings | 7.0% |

92% name no secondary absorber.

**How to read it:** about a third respond by cutting credits, which can delay graduation. Half shift the cost to family or debt. Roughly one in six cover it by working more or drawing down savings. That last group is at risk if a second shock follows.

### 4.4 What drives the decision

`rq2_s1_binding_constraints_by_arm.csv`:

| Binding constraint | Current | Model A |
|---|---|---|
| the increase broke the budget | 1.8% | **8.1%** |
| a competitor's price or commute advantage | 29.9% | 21.3% |
| no binding constraint (the preferred option is affordable) | 60.6% | 60.4% |

Under Model A, budget limits become the deciding reason more often, and competitor advantage less often. That matches 4.1: some students now have a cheap Logan option, and others are squeezed.

### 4.5 Answer to RQ2

> In this simulation, Model A changes **how much** continuing students enroll more than **whether** they enroll. Returners plan about 0.4 fewer credits on average and about 1.2 fewer when their bill rises by more than $750. The size of the cut matches published evidence on per-credit pricing. Debt-averse students, Pell recipients and those without hold-harmless cut the most. The return rate rises by about 7 points. That comes from students whose bills fall (mainly in business) and from hold-harmless students who can take a cheaper, lighter load. It is not a sign that increases are harmless: for students facing large increases, the return rate does not improve, and their credits fall.

Policy implications to flag:

- The credit-load drop has a likely **time-to-degree cost**, which this model does not simulate (credits *earned*).
- **Hold-harmless is doing a lot of work.** Its two-year expiry is a cliff worth modelling.
- The HSB result depends on pooling the business differential.

---

## 5. RQ3: How might the policy change affect school selection among admitted high-school seniors?

### 5.1 Headline: no detectable change in choosing Logan

`rq3_s2_selection_paired_deltas.csv`:

| Outcome | Current | Model A | Delta | 95% CI |
|---|---|---|---|---|
| chooses USU Logan | 44.6% | 43.1% | −1.5 pp | −3.5 to +0.5 |
| chooses a listed competitor | 48.5% | 48.8% | +0.3 pp | −1.7 to +2.3 |

The CI includes zero. The defensible statement is: **at most a modest effect.** The data rule out a drop larger than about 3.5 points in Logan's share among these admitted seniors.

Transitions (`rq3_s2_choice_transitions.csv`):

- 60 seniors leave Logan: 52 to competitors (Weber State 19, Snow 14, SLCC 10, UVU 5, U of U 4), 7 to no college and 1 to deferral.
- 45 move from a competitor or no college to Logan.
- Net −15, the −1.5 pp.
- Gross flows in both directions are expected (§1.3), so the net is the result.

### 5.2 The main effect is how many credits seniors plan, not where they go

The same transition table shows that **143 of the 445 seniors who chose Logan at 15 credits switch to Logan at 12 credits** under Model A. Planned credits among Logan enrollees fall from **14.99 to 13.87**.

The reason is the 12-versus-15 price gap in §1.6: under Model A, the last three credits cost about $1,500 a year, while 12 credits costs almost the same as today. A typical rationale: *"+$874.58; I'd stay at USU Logan but take 12 credits to reduce the cost. Weber State costs $9,878.08 a year and requires moving 65 minutes away…"*

**Teaching point.** If you look only at the Logan share, you'd conclude "no effect". The real effect is on the intensive margin. Per-credit pricing gives seniors a way to absorb the increase without leaving: enroll at Logan with a lighter load. For USU, this means tuition revenue and the pace of entering students' progress toward a degree change, even though headcount does not.

### 5.3 Who is most sensitive

| Subgroup | Logan share delta | 95% CI | Read as |
|---|---|---|---|
| Pell recipients (n=269) | **−4.1 pp** | −7.6 to −0.6 | lowest-resource seniors are most price-sensitive; their competitor share rises +2.2 pp |
| no Pell | −0.6 pp | −3.0 to +1.9 | no detectable change |
| not near a GPA cutoff | −2.5 pp | −5.0 to −0.1 | borderline |
| within 0.03 of a GPA cutoff | +1.1 pp | −2.4 to +4.5 | no detectable change |
| commutable to Logan (HS01–03) | −1.7 pp | −5.2 to +1.9 | no difference by distance |
| would move to Logan | −1.4 pp | −3.9 to +1.0 | |
| Sky View HS | −7.0 pp | −14.0 to −0.0 | one of 10 schools, borderline: treat as a lead, not a finding (§1.5) |

The Pell result is the subgroup finding to take forward: it is the largest, its CI excludes zero, and its mechanism is clear (least ability to pay). The GPA-cliff hypothesis — that seniors near a scholarship GPA cutoff would be especially sensitive — is **not supported**.

### 5.4 Constraints and family dynamics

`rq3_s2_binding_constraints_by_arm.csv` and `rq3_s2_parent_student_conflict_by_arm.csv`:

| Constraint | Current | Model A |
|---|---|---|
| the increase broke the budget | 1.6% | **8.3%** |
| no binding constraint (the preferred option is affordable) | 44.8% | 39.6% |
| a competitor's price or commute advantage | 39.6% | 40.1% |
| parent hard veto | 10.9% | 8.9% |

Parent–student conflict: 10.0% under Current, 8.8% under Model A.

Under Model A, budget limits decide far more seniors' choices, even though most still choose the same school, often at 12 credits.

### 5.5 Answer to RQ3

> In this simulation, Model A does not measurably change whether admitted Utah seniors choose USU Logan: −1.5 points, not statistically distinguishable from zero. It strongly changes how they plan to enroll: about a third of Logan-bound seniors plan 12 credits instead of 15, because per-credit pricing makes the extra credits cost about $1,500 a year. Pell-eligible seniors are the exception: their Logan share falls about 4 points, with small gains for Weber State, Snow and SLCC. Distance from Logan and closeness to a GPA cutoff make no detectable difference.

---

## 6. Putting it together: talking points

1. **Model A affects how much students enroll more than whether they enroll.** Both continuing students and incoming seniors respond mainly by planning fewer credits. The continuing-student response matches the Hemelt–Stange evidence.
2. **Who benefits and who pays depends on the billing details.** Business students (differential pooled) and hold-harmless students gain options. Students facing increases of $750 or more without hold-harmless absorb them through fewer credits, family money and loans.
3. **Attitude toward USU holds; attitude toward the pricing does not.** Most people who see an increase reject Model A, and admitted seniors almost unanimously. Expect the communication challenge to centre on fairness.
4. **Equity flag: Pell recipients.** They are the one group where seniors' Logan share clearly drops, and among continuing students they cut credits more than non-Pell students.

---

## 7. Limitations to state whenever you present these results

- **This is a simulation, not a forecast.** The answers come from an LLM role-playing synthetic people built from published data. They show how the policy *could* play out under stated assumptions, not what *will* happen.
- **The results are unweighted.** Each college has 150 people and each feeder school 100. They are equal-group comparisons, not campus or statewide totals. Weighted totals stay suppressed until ODA headcounts and admit/yield weights are added.
- **Levels are not calibrated; differences are better grounded.** Household finances, borrowing limits and competitor prices are partly scenario-assumed (`docs/ASSUMPTIONS.md`). Only the credit-load response has a published benchmark, and it passes.
- **Pell is estimated** (G23). It goes to the lowest-capacity households at Common Data Set (CDS) need-grant shares, so the Pell share matches by construction.
- **Attitude noise is assumed** (G24). Its parameters are scenario-assumed, and it causes the 17-row ceiling-gate failure.
- **Temperature cannot be controlled.** gpt-6-luna runs only at temperature 1, so about 12% of exact choices would change on a rerun. The paired standard errors include this, but treat any single subgroup cell with care.
- **Model B is unpriced**, so the preference shift toward it reflects reaction to the Model A bill, not an evaluated alternative.
- **What is not simulated:** credits *earned*, time to degree, later semesters (including hold-harmless expiry), word of mouth, and the cost of the model (the token prices are unverified aggregator figures).

---

## 8. Exercises to build your judgment

1. Open `rq2_s1_enrollment_paired_deltas.csv` and find the `college` rows. Explain why QCANR's return rate barely moves (97.3% → 95.3%) while HSB's jumps. *(Hint: look at `bill_change_distribution` by college in §1.6 and at QCANR's baseline level.)*
2. In `rq3_s2_choice_transitions.csv`, compute the net flow for each competitor (column total − row total). Which school gains most from Model A, and is that gain larger than random churn would produce?
3. Filter `decisions/gpt4_full_decisions.csv` to S1 students who move from usual load to one course fewer. Read 20 `reasoning` entries and check that the rationale matches the priced trade-off. This is a qualitative check that the model isn't just following a formula.
4. Rerun `src/research_questions.py` after a second full run (or a `--no-attitude-noise` run into a different `--out`) and see which headline CIs overlap. If findings hold across runs, you can defend them.
5. Run the secondary sweeps (`--secondary-sweeps`) to price Model B, then check whether the shift in preference toward Model B (§3.2) survives once people see a real Model B bill.
