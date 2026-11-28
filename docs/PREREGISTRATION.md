# Weekly promotion preregistration

This revision was written after experiment 956. Its numeric thresholds and
14-day horizon are unchanged from the first simulator commit,
`0c13e70cbcc674c7603a82662a7a451707d9a947`, as verified across the history
of `shopfloor/config.py`. Experiment 956 used the configurable rehearsal
rule set and weekly promo YAML committed in
`29fe4ece21257100156c223dd4bb6035496e581c` before the experiment started.
The stored report records the same thresholds. The SHA-256 printed by
`python scripts/prereg_hash.py` fingerprints this retrospective document.

**Hypothesis.** Showing `bogo_half` instead of `spend50_save10` increases
net revenue per exposed shopper by at least 3%, while gross margin per
exposed shopper falls by at most 1%.

**Population and allocation.** Enroll generated shoppers within 8 km at
first exposure and allocate 50/50 by shopper identity. Hold assignment
throughout follow-up. Analyze all exposed shoppers in their assigned arm,
including those with zero purchases or visits.

| Role | Event | Shopper-level outcome |
| --- | --- | --- |
| Primary | `purchase` (954) | Net revenue after discounts, summed over follow-up |
| Guardrail | `gross_margin` (955) | Gross profit after discounts, summed over follow-up |
| Secondary | `store_visit` (956) | Indicator for at least one visit |

**Design.** Target a relative minimum detectable effect (MDE) of 3% with
two-sided alpha 0.05 and power 0.80. Set the relative margin tolerance at
1%. Experiment 956 generated 30,000 shoppers with seed 7. The configurable
rehearsal uses the observed primary per-shopper means and variances to
estimate required enrollment. This estimates the sample to detect a 3%
effect against zero and does not power the margin criterion. The 956 readout
estimated 54,471 exposed shoppers per arm for the revenue target and observed
13,440 control and 13,425 treatment exposures.

**Stopping rule.** Follow the same cohort for a fixed 14 simulated days
with no peeking at interim effects, early stopping, or extending follow-up
to reach a target sample.

**Analysis plan.** Verify enrollment, event delivery, and metric definitions.
Test the 50/50 split with Pearson chi-square and flag SRM at p < 0.05.
Calculate shopper-level means, treatment minus control, and two-sided 95%
Welch intervals on the difference. Divide the difference and its bounds by
the absolute control mean for the relative lift and interval. Report visit
occurrence and segment summaries as secondary or exploratory.

**Decision rule used by 956.** Redesign when instrumentation or SRM fails,
or the primary relative effect is unavailable. Return Don't bother if the
primary interval is wholly unfavorable, or if the point estimate is below
half the MDE and the upper bound is below the MDE. On remaining runs require
the margin interval's lower bound to be at least −1%, adequate power at the
rehearsal size, and a revenue point estimate of at least +3% for Run it live.
Experiment 956 returned Redesign at the instrumentation check. Its local
event delivery counts matched the queue, and the later reconciliation
verified the remote aggregates. The earlier preregistration's live ship
criterion required a revenue lift point estimate of at least +3%, a
two-sided Welch p < 0.05, and a nonnegative one-sided 95% lower bound on
`treatment margin − 0.99 × control margin` with positive control margin.
That live ship criterion and the configurable rehearsal verdict answer
different questions.

**Simulator version for 956.** The Git commit for `data/calibration.json`
was `0c3d78752fe2d7a9ee0f8f3f6d97e921739bf483`. Its Git blob at the
rehearsal commit was `9cbf291ecb1ea90e1f294995141d859940c297ed`.
The pinned behaviour table `data/behaviour/cloudflare__clef-flash.json`
at that commit has SHA-256
`3d5858c0978d42f2cec749a9d8f0404c18d1526ff5121a9ef3ad39f639fa1b63`.
