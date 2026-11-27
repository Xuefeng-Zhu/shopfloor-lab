# Complete Journey out-of-time holdout

Run `.venv/bin/python -m calibrate.holdout` from the repository root. The
script reads CSVs from `DUNNHUMBY_DIR` (default `/workspace/work/dunnhumby`),
fits the baseline on DAY 1–355, and scores observed outcomes on DAY 356–711
without refitting. It pools trips across three 14-day control runs
(`spend50_save10`, seeds 7, 11, 23), each drawing 30,000 shoppers before
catchment filtering. The run uses the baseline control behavior assumed by
the visit fit. The simulator and empirical panels use separate households.

Weekly trips and weekday shares count each household at most once per day.
The weekly rate uses households recorded in each respective period and all
days in that period. Items and spend are measured per qualifying basket in the panel and per
visit in simulation. Category shares normalize over the eight mapped
categories. Simulated category revenue allocates the threshold discount
in proportion to each category's gross spend. Deal-share mean gives equal
weight to each household with positive spend. It measures the share of net
spend on discounted lines in the panel and on threshold-redeeming baskets
in simulation. These deal measures cover different promotion mechanisms.
Both error columns report `(value − test) / test`. The magnitude of the
train-versus-test difference is the empirical drift benchmark.

| Metric | Train data | Test data | Simulated | Sim vs. test | Train vs. test (drift floor) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Trips per household per week | 0.757 | 0.928 | 0.794 | -14.4% | -18.4% |
| Items per trip | 13.02 | 13.57 | 14.55 | +7.2% | -4.0% |
| Spend per trip (mean) | $28.48 | $30.14 | $30.32 | +0.6% | -5.5% |
| Spend per trip (median) | $15.04 | $16.34 | $28.97 | +77.3% | -7.9% |
| Spend per trip (p10) | $2.30 | $2.75 | $14.94 | +443.3% | -16.4% |
| Spend per trip (p90) | $72.10 | $76.15 | $45.82 | -39.8% | -5.3% |
| Category share (produce) | 12.76% | 13.21% | 11.06% | -16.3% | -3.4% |
| Category share (dairy) | 15.10% | 14.98% | 13.74% | -8.2% | +0.8% |
| Category share (bakery) | 9.19% | 9.08% | 8.48% | -6.6% | +1.3% |
| Category share (snacks) | 10.84% | 10.94% | 9.64% | -11.9% | -0.9% |
| Category share (beverages) | 22.12% | 21.30% | 21.90% | +2.8% | +3.9% |
| Category share (household) | 8.36% | 8.54% | 9.81% | +14.9% | -2.1% |
| Category share (personal care) | 6.76% | 7.02% | 9.11% | +29.8% | -3.7% |
| Category share (frozen) | 14.88% | 14.94% | 16.26% | +8.8% | -0.5% |
| Trip share (DAY % 7 = 0) | 13.36% | 13.69% | 14.23% | +3.9% | -2.4% |
| Trip share (DAY % 7 = 1) | 13.57% | 13.33% | 13.79% | +3.5% | +1.8% |
| Trip share (DAY % 7 = 2) | 13.46% | 13.35% | 11.85% | -11.2% | +0.8% |
| Trip share (DAY % 7 = 3) | 13.94% | 13.70% | 14.45% | +5.4% | +1.8% |
| Trip share (DAY % 7 = 4) | 15.70% | 15.79% | 13.48% | -14.6% | -0.6% |
| Trip share (DAY % 7 = 5) | 15.87% | 16.02% | 15.51% | -3.2% | -0.9% |
| Trip share (DAY % 7 = 6) | 14.10% | 14.12% | 16.69% | +18.2% | -0.1% |
| Deal-share mean | 47.26% | 47.80% | 14.91% | -68.8% | -1.1% |

## Verdict

Household visit probabilities were fairly stable across time (Pearson
`r = 0.779` across 2,500 households, assigning zero visits in any period
with no qualifying activity). The aggregate visit rate still rose from
0.757 to 0.928 per household per week. The simulated rate is 14.4% below
test, on the same scale as the 18.4% train-to-test drift.

Mean spend and the beverage share generalize best. Their simulated errors
are smaller than the observed drift. Items per trip overshoot by 7.2%
against 4.0% drift. The spend distribution is too narrow despite matching
the mean. The simulated p10 is $14.94 versus $2.75 in test, and p90 is
$45.82 versus $76.15. The median and both tails miss by much more than
the corresponding train-to-test drift.

Category and weekday shares were comparatively stable in the panel.
Most simulated shares miss by more than their drift benchmarks, including
personal care (+29.8%) and DAY % 7 = 6 (+18.2%). The panel deal-share
mean barely moved. The simulated threshold-only deal share is 68.8%
lower than test. That gap is descriptive because a single basket-level
offer and the panel's line-level discounts cover different purchases.
