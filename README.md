# Shopfloor Lab

Shopfloor Lab runs one experiment on a **simulated** retail store. It compares
`spend50_save10` (spend $50, save $10) with `bogo_half` (the second item in a
promoted category is half price). Simulated results describe the assumptions
in the model. They provide no evidence about real shoppers.

## Choice model and ground truth

A seeded population varies in distance, household size, income, price
sensitivity, deal preferences, habit, and category affinity. Daily visit
probability comes from a binary logit with distance, prices, weekday,
weather, promotion appeal, and individual noise. On a visit, a Poisson draw
sets the initial item count and a multinomial logit assigns items to eight
categories based on affinity and price. Threshold shoppers can add items
within $12 of the $50 cutoff. Multi-buy shoppers may add units in the
promoted categories. Discounts reduce both net revenue and gross profit.

The parameters in `shopfloor/config.py` encode higher BOGO appeal for multi-buy
shoppers and larger households, with stronger threshold appeal for threshold
shoppers. The configured A/B expectation is higher revenue, margin, and visit
rate under BOGO. The lifts are emergent from those settings and the population.
A/A serves `spend50_save10` in both assigned arms, so its true treatment effect
is exactly zero. See the [preregistration](docs/PREREGISTRATION.md) for the
planned sample, horizon, and decision rule.

## Run locally

Use the prepared `.venv` with Flagsmith Python SDK 6.7.0, NumPy, SciPy,
pandas, pytest, Typer, and Rich.

```sh
run=$(.venv/bin/python -m shopfloor simulate --backend local --mode ab --shoppers 3000 --days 14 --seed 7)
.venv/bin/python -m shopfloor analyze "$run"
.venv/bin/python -m shopfloor power --mde 0.03
.venv/bin/python -m pytest -q
```

The local backend hashes each identity into a stable 50/50 assignment.
Use `--mode aa` to check calibration. Power uses a fixed A/A pilot by default,
or takes a saved pilot directory with `--pilot`.

## Run with Flagsmith

1. Use an isolated test environment. Follow the commented CLI v2 commands
   in [scripts/setup_flagsmith.sh](scripts/setup_flagsmith.sh) to set up the
   enabled multivariate flag `weekly_promo`, add the zero-weight
   `bogo_half` alternative outside the experiment, create the three
   metrics, and start a fully enrolled 50/50 experiment. Check the command
   templates against your instance before running them.
2. Set `FLAGSMITH_ENVIRONMENT_KEY` to the server-side SDK key. Set
   `FLAGSMITH_API_URL` if you use a custom API endpoint.
3. Run `.venv/bin/python -m shopfloor simulate --backend flagsmith --mode ab --shoppers 5000 --days 14 --seed 7`.
   Use a fresh isolated experiment for each measured cohort because the
   generated identity strings repeat across runs. Use the local backend
   for A/A checks of a live A/B design.

Only shoppers within 8 km are enrolled. The SDK's `get_experiment_flag` call
resolves each shopper once and automatically records their exposure. The
simulation sends `store_visit` on each visit, `purchase` with net revenue
when the shopper buys, and `gross_margin` for that basket. It flushes
events at the end. Configure Flagsmith with purchase Sum as the primary,
gross-margin Sum as the guardrail, and visit Occurrence as secondary. SDK
events arrive in wall-clock time, so the 14 simulated days can appear in
one real-time burst in Flagsmith.

## Read results

Each run writes `shoppers.csv` and `summary.json` under a timestamped
`runs/` directory. The CSV has one row per exposed identity, including
nonvisitors. The readout checks for sample-ratio mismatch, shows per-arm
means and lifts, gives a Welch p-value and bootstrap interval for revenue,
and evaluates the margin guardrail. It compares the observed directions
with the configured expectations. Compare Flagsmith against the same
experiment cohort and event window.
