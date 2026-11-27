# Complete Journey calibration

From the repository root, run `.venv/bin/python calibrate/dunnhumby.py`.
Set `DUNNHUMBY_DIR` to override the default input directory
`/workspace/work/dunnhumby`. The script reads transaction, product, household
demographic, campaign description, campaign targeting, and coupon redemption CSVs. It
writes only aggregates to `data/calibration.json`. The simulator loads that
file on startup and uses the original synthetic defaults when it is absent.

## Fitted inputs

- **Visits.** The panel has 2,500 households over 711 days and 250,969
  qualifying baskets. Visit probability counts each household at most once
  per day, matching the simulator's binary daily choice. The empirical
  per-household probability has mean 11.98%, median 9.42%, and p10–p90 of
  2.25%–25.18%. The basket count including multiple trips on the same day gives
  0.988 baskets per household per week.
- **Visit utility.** The fitted Normal habit has mean -1.288 and SD
  0.974. The SD subtracts the modeled variance of persistent
  non-habit utility from the empirical logit variance. The weekday fit
  inverts marginal visit probabilities after allowing for shopper
  heterogeneity and shocks. Centered effects in `DAY % 7` order are
  -0.059, -0.082, -0.085, -0.047, +0.124, +0.154, -0.006. Weather is shared
  within each week and individual noise varies daily.
- **Basket size.** The mean is 10.084 base units plus 1.473 per
  household member. The slope uses baskets linked to the 801 households
  with demographics, with `5+` encoded as 5. The intercept matches the
  overall mean basket size. Counts above one have a mean-one household
  lognormal multiplier (log SD 0.556) and a trip-level negative
  binomial with variance `mean + 0.979 × mean²`. The household
  fit removes the within-household sampling variance of the observed means.
- **Trip spend and deal proneness.** A trip is a household and basket ID.
  Items sum quantities and spend sums recorded sales value on qualifying
  lines. Mean spend is $29.39, median $15.76, p10 $2.50 and p90 $74.26.
  A household's deal share uses recorded sales value on lines with
  `RETAIL_DISC < 0` or `COUPON_DISC < 0`. Its cross-household mean and
  variance give Beta(8.545, 9.391).
- **Category mix and pricing.** Department and commodity rules map products
  into the eight simulator categories. Fuel, pharmacy, kiosk and
  miscellaneous transaction lines are excluded. Grocery products outside
  the eight categories contribute to trip totals, with category spend
  shares normalized over mapped products. Mapped products account for
  59.1% of qualifying spend. The fitted log-affinity intercepts and persistent
  log-affinity SD of 0.642 target aggregate category spend shares and the
  sum of cross-household share variances. Unit prices start from
  `(SALES_VALUE - RETAIL_DISC) / QUANTITY`, weighted by units sold. The
  simulator interpolates those quantiles, with endpoints clipped to the
  1st and 99th percentiles. A common price multiplier of 1.1225 matches
  mean basket spend in the fit, allowing for the expected threshold
  discount. Margins and promo eligibility use the configured category rules.
- **Threshold diagnostic.** The JSON records one-dollar bins from $0 to $60.
  Each bin count is divided by the count of all qualifying trips, including
  trips above $60. The bins immediately below and above $50 contain 0.469%
  and 0.435% of trips, respectively. These are descriptive counts.

## Promo response

A trip is one qualifying basket. For each campaign, the estimator computes
basket counts and recorded sales per household per week in the inclusive
campaign window and in the preceding 56 days. Households with no activity
in a window contribute zeros. Campaign 24 ends on day 719 in the campaign
file and contributes data through the panel's last day, 711.

The difference-in-differences subtracts the non-targeted households' mean
change from the targeted households' mean change over the same dates. The
relative lift divides this difference by the targeted households' pre-period
mean plus the non-targeted change, the estimated campaign-period rate under
parallel trends. Each campaign has equal weight within its type and in the
overall estimate. The 95% percentile intervals use 2,000 bootstrap samples
of households, retaining each sampled household's full history across
campaigns. Assignment defines targeting. In-window coupon redemption
among targeted households is reported as an aggregate diagnostic.
Overlapping campaigns and differences in household trends can affect these
observational estimates.

| Campaign type | Campaigns | Trips/week lift (95% CI) | Spend/week lift (95% CI) |
| --- | ---: | ---: | ---: |
| TypeA | 5 | −1.88% [−3.72%, −0.02%] | −0.11% [−2.09%, +1.93%] |
| TypeB | 19 | −3.07% [−5.43%, −0.26%] | +0.08% [−2.58%, +3.63%] |
| TypeC | 6 | −4.60% [−12.19%, +6.29%] | −0.25% [−7.37%, +9.04%] |
| Overall | 30 | −3.18% [−5.26%, −0.24%] | −0.02% [−2.36%, +3.09%] |

The visit fit uses Clef-flash and a seeded draw of 60,000 calibrated
shoppers, retaining those inside the catchment. It averages each shopper's
daily visit probability over the seven weekdays and integrates Normal
weather and visit shocks. A numerical root solve targets the overall trip
lift for BOGO versus no offer. The empirical target is −3.18%, below the
range attainable on [0, 1]. The constrained solution is
`VISIT_SHIFT_SCALE = 0`, yielding 0% modeled visit lift versus no offer.
This boundary ties the modeled visit responses across offers.

Across transaction lines, 24.4203% of lines with `RETAIL_DISC < 0` had
`QUANTITY >= 2`, compared with 16.4074% where `RETAIL_DISC == 0`. The
8.0130 percentage-point difference anchors the incremental probability of
adding a unit. The fit weights the Clef-flash scores by the shopper's BOGO
visit probability and the probability of exactly one unit in each eligible
category. The latter averages 16 price draws per shopper and uses the
singleton probability from the required first item and the thinned
negative binomial count of additional items. The resulting
`MULTIBUY_UPTAKE_SCALE = 0.144925` yields 8.0130% expected uptake per
eligible opportunity.

The [holdout](HOLDOUT.md) compares the original and revised control models
on later baskets, using the same seeds and an early-period calibration.

## Historical Poisson control comparison

The original Poisson model control run used `SHOPFLOOR_BEHAVIOUR=none` and local
assignment in A/A mode. Both arms received the threshold promotion for 14
days. The seed-7 run drew 30,000 shoppers, with 26,865 inside the catchment. The data column uses household shopping days for the
visit rate and basket-level totals for the item and spend averages.

| Metric | Complete Journey | Simulated control | Relative difference |
| --- | ---: | ---: | ---: |
| Trips per household per week | 0.838 | 0.900 | +7.4% |
| Items per trip | 13.32 | 14.69 | +10.3% |
| Mean spend per trip | $29.39 | $30.83 | +4.9% |

Simulated category spend allocates the basket discount in proportion to each
category's gross spend. Prices and price sensitivity influence choice
alongside the log-share affinities, so the resulting shares differ from the
input shares.

| Category | Data spend share | Control spend share | Log-share affinity | Unit price p10 | Unit price p90 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Produce | 13.01% | 11.11% | −2.039 | $0.50 | $3.79 |
| Dairy | 15.03% | 13.77% | −1.895 | $0.76 | $3.19 |
| Bakery | 9.13% | 8.69% | −2.394 | $0.76 | $3.39 |
| Snacks | 10.89% | 9.80% | −2.217 | $0.58 | $3.38 |
| Beverages | 21.66% | 21.20% | −1.530 | $0.59 | $5.99 |
| Household | 8.46% | 9.79% | −2.470 | $0.99 | $7.49 |
| Personal care | 6.91% | 9.34% | −2.673 | $1.50 | $8.70 |
| Frozen | 14.91% | 16.31% | −1.903 | $0.99 | $4.99 |

The same seed and cohort size in historical A/B mode yielded a 5.97%
decrease in variant revenue per exposed shopper. The earlier 4–6% lift band describes
the original synthetic baseline.

## Data access

The dunnhumby source data is subject to its provider's terms and is not
redistributed here. Obtain it from [dunnhumby Source Files](https://www.dunnhumby.com/source-files/)
or [Kaggle's Complete Journey listing](https://www.kaggle.com/datasets/frtgnn/dunnhumby-the-complete-journey).
