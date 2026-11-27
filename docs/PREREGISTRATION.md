# Weekly promotion preregistration

**Hypothesis.** Showing `bogo_half` increases net revenue per exposed shopper
by at least 3% versus `spend50_save10`, while gross margin per exposed shopper
falls by at most 1%.

**Simulated ground truth.** Across four A/B runs with 40,000 generated
shoppers each (seeds 7, 12, 83, and 101), the mean relative lifts were
+4.75% for net revenue per exposed shopper, +2.07% for daily visit rate,
and −1.61% for gross margin per exposed shopper. The margin decline is close
to the 1% guardrail. Under control, shoppers within 2 km average about 1.6
visits per week, and net revenue averages about $41 per visit.

**Population and allocation.** The experimental unit is the simulated shopper
identity. Enroll shoppers within 8 km when they first see the weekly flyer or
app promotion on day 1. Allocate 50/50 and keep each shopper's assignment
throughout the 14-day horizon. Include all exposed shoppers in their assigned
arm, including those who never visit.

| Role | Event | Shopper-level outcome |
| --- | --- | --- |
| Primary | `purchase` | Sum of net revenue after discounts |
| Guardrail | `gross_margin` | Sum of category gross profit less discounts |
| Secondary | `store_visit` | Occurrence of at least one visit |

The local readout also reports visits per exposed shopper-day. Sum metrics
include zero for shoppers with no purchases.

**Sample size.** The seeded 14-day A/A pilot uses 3,000 generated shoppers
and yields 2,697 exposed shoppers. Run
`.venv/bin/python -m shopfloor power --mde 0.03` to reproduce the estimate of
11,505 exposed shoppers per arm, or 23,010 total. This uses the pilot mean and
variance, equal allocation, 80% power, and two-sided alpha of 0.05. This
calculation powers the revenue test against zero lift at a true lift of 3%.
The additional revenue point-estimate threshold and margin criterion have
their own operating characteristics. Fix the planned input cohort at 30,000
generated shoppers, which yields about 26,900 exposed shoppers at the pilot rate.
A run that misses the planned exposed sample is exploratory.

**Stopping rule.** Expose once and collect the full 14 simulated days from
the same cohort. Read the results at the fixed horizon, with no interim
peeking, early stopping, or extending the horizon to meet the target.

**Decision rule.** First run a Pearson chi-square test against the 50/50
allocation. Treat `p < 0.05` as a sample-ratio mismatch and investigate before
interpreting effects. For a valid planned A/B run, declare success if the
revenue lift point estimate is at least 3%, the two-sided Welch test gives
`p < 0.05`, and the one-sided 95% lower confidence bound on
`variant margin − 0.99 × control margin` is at least zero with positive
control margin. Report a two-sided 95% shopper bootstrap interval for the
absolute revenue difference. Use visit occurrence and daily visit rate for
interpretation. Smaller demo runs can illustrate the thresholds.
