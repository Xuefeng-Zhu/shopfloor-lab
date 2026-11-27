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
All relative error columns report `(value − test) / test`. The magnitude of the
train-versus-test difference is the empirical drift benchmark.

The before columns record the original Poisson basket model and independent
daily weather. The after columns use the same periods, seeds and cohort
size. The refit uses only the train period.

| Metric | Train data | Test data | Sim before | Sim after | Before vs. test | After vs. test | Train vs. test (drift floor) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Trips per household per week | 0.757 | 0.928 | 0.794 | 0.731 | -14.4% | -21.2% | -18.4% |
| Items per trip | 13.02 | 13.57 | 14.55 | 12.95 | +7.2% | -4.6% | -4.0% |
| Spend per trip (mean) | $28.48 | $30.14 | $30.32 | $28.14 | +0.6% | -6.6% | -5.5% |
| Spend per trip (median) | $15.04 | $16.34 | $28.97 | $16.81 | +77.3% | +2.9% | -7.9% |
| Spend per trip (p10) | $2.30 | $2.75 | $14.94 | $2.88 | +443.3% | +4.7% | -16.4% |
| Spend per trip (p90) | $72.10 | $76.15 | $45.82 | $60.37 | -39.8% | -20.7% | -5.3% |
| Category share (produce) | 12.76% | 13.21% | 11.06% | 12.60% | -16.3% | -4.6% | -3.4% |
| Category share (dairy) | 15.10% | 14.98% | 13.74% | 15.13% | -8.2% | +1.0% | +0.8% |
| Category share (bakery) | 9.19% | 9.08% | 8.48% | 8.98% | -6.6% | -1.1% | +1.3% |
| Category share (snacks) | 10.84% | 10.94% | 9.64% | 10.99% | -11.9% | +0.5% | -0.9% |
| Category share (beverages) | 22.12% | 21.30% | 21.90% | 21.72% | +2.8% | +2.0% | +3.9% |
| Category share (household) | 8.36% | 8.54% | 9.81% | 8.64% | +14.9% | +1.2% | -2.1% |
| Category share (personal care) | 6.76% | 7.02% | 9.11% | 6.93% | +29.8% | -1.3% | -3.7% |
| Category share (frozen) | 14.88% | 14.94% | 16.26% | 15.01% | +8.8% | +0.4% | -0.5% |
| Trip share (DAY % 7 = 0) | 13.36% | 13.69% | 14.23% | 13.48% | +3.9% | -1.5% | -2.4% |
| Trip share (DAY % 7 = 1) | 13.57% | 13.33% | 13.79% | 13.39% | +3.5% | +0.5% | +1.8% |
| Trip share (DAY % 7 = 2) | 13.46% | 13.35% | 11.85% | 13.41% | -11.2% | +0.5% | +0.8% |
| Trip share (DAY % 7 = 3) | 13.94% | 13.70% | 14.45% | 13.80% | +5.4% | +0.7% | +1.8% |
| Trip share (DAY % 7 = 4) | 15.70% | 15.79% | 13.48% | 15.62% | -14.6% | -1.1% | -0.6% |
| Trip share (DAY % 7 = 5) | 15.87% | 16.02% | 15.51% | 15.87% | -3.2% | -0.9% | -0.9% |
| Trip share (DAY % 7 = 6) | 14.10% | 14.12% | 16.69% | 14.43% | +18.2% | +2.2% | -0.1% |
| Deal-share mean | 47.26% | 47.80% | 14.91% | 24.49% | -68.8% | -48.8% | -1.1% |

## Results

The household visit probabilities have Pearson `r = 0.779` across 2,500
households, with zero visits assigned in periods with no qualifying activity.
The observed rate rose from 0.757 to 0.928 trips per household per week.
The revised simulation gives 0.731 trips per week, down from 0.794 in the
original run. Its test error of 21.2% exceeds the 18.4% drift benchmark.

A mean-one lognormal household multiplier preserves the items-per-trip
relationship with household size. A shifted negative binomial fits the
within-household variance and ensures at least one item per qualifying
basket. Median spend moved from $28.97 to $16.81, p10 from $14.94 to
$2.88, and p90 from $45.82 to $60.37. The upper tail still falls
short of the test p90 of $76.15.

The refit calibrates category intercepts and the spread of persistent
household affinities jointly with the price level. Personal care moved
from 9.11% to 6.93%, household from 9.81% to 8.64%, and produce
from 11.06% to 12.60%.

Both calibration and simulation index weekdays by `DAY % 7`. The weekday
fit adjusts for the number of occurrences of each weekday in train and
inverts the marginal visit probability. The simulator uses a common
weekly weather shock with the variance of a seven-day average and keeps
its independent daily shopper noise. The largest difference from the
observed train weekday shares is 0.32 percentage points.

The deal-share gap is descriptive. The simulator's basket-level promotion
and the panel's line-level discounts cover different purchases.
