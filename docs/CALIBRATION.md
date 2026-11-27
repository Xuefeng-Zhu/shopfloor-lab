# Complete Journey baseline calibration

From the repository root, run `.venv/bin/python calibrate/dunnhumby.py`.
Set `DUNNHUMBY_DIR` to override the default input directory
`/workspace/work/dunnhumby`. The script reads the transaction, product and
household demographic CSVs and writes only aggregates to
`data/calibration.json`. The simulator loads that file on startup and uses
the original synthetic defaults when it is absent.

## Fitted inputs

- **Visits.** The panel has 2,500 households over 711 days and 250,969
  qualifying baskets. Visit probability counts each household at most once
  per day, matching the simulator's binary daily choice. The empirical
  per-household probability has mean 11.98%, median 9.42%, and p10–p90 of
  2.25%–25.18%. The basket count including multiple trips on the same day gives
  0.988 baskets per household per week.
- **Visit utility.** The fitted Normal habit has mean −1.301 and SD 0.974.
  The SD subtracts the modeled variance of persistent non-habit utility from
  the empirical logit variance. The intercept matches the mean visit
  probability after averaging over the catchment cohort's distance, price
  sensitivity and control-offer utility, plus weather, daily noise and
  weekday effects. Centered log-odds effects in `DAY % 7` order are
  −0.052, −0.072, −0.075, −0.041, +0.109, +0.135, −0.005.
- **Basket size.** A Poisson model with an identity link gives 11.428 base
  units plus 1.473 units per household member. The fit uses baskets linked to
  the 801 households with demographic records, with `5+` encoded as 5.
  Simulated household sizes use the distribution of those same records
  (31.84%, 39.70%, 13.61%, 6.62%, 8.24% in size order).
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
  59.1% of qualifying spend. Mean category affinity is the natural log of
  spend share. Unit prices use `(SALES_VALUE - RETAIL_DISC) / QUANTITY`,
  weighted by units sold. The simulator interpolates the empirical
  quantiles with endpoints clipped to the 1st and 99th percentiles. The
  original margins, category promo eligibility and promo response parameters
  remain in effect.
- **Threshold diagnostic.** The JSON records one-dollar bins from $0 to $60.
  Each bin count is divided by the count of all qualifying trips, including
  trips above $60. The bins immediately below and above $50 contain 0.469%
  and 0.435% of trips, respectively. These are descriptive counts.

## Control comparison

The control run used local assignment in A/A mode, with both arms exposed to
the threshold promotion. It drew 30,000 shoppers (26,865 inside the catchment)
for 14 days with seed 7. The data column uses household shopping days for the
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

The same seed and cohort size in A/B mode yield a 5.97% decrease in
variant revenue per exposed shopper. The earlier 4–6% lift band describes
the original synthetic baseline.

## Data access

The dunnhumby source data is subject to its provider's terms and is not
redistributed here. Obtain it from [dunnhumby Source Files](https://www.dunnhumby.com/source-files/)
or [Kaggle's Complete Journey listing](https://www.kaggle.com/datasets/frtgnn/dunnhumby-the-complete-journey).
