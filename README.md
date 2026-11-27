# Shopfloor Lab

Shopfloor Lab runs one experiment on a **simulated** retail store. It compares
`spend50_save10` (spend $50, save $10) with `bogo_half` (the second item in a
promoted category is half price). Simulated results describe the assumptions
in the model. They provide no evidence about real shoppers.

## Choice model and ground truth

A seeded population varies in distance, household size, income, price
sensitivity, deal preferences, habit, and category affinity. Daily visit
probability comes from a binary logit with distance, prices, weekday,
weather, promotion appeal, and individual noise. With Complete Journey
calibration, a persistent lognormal household multiplier and a per-trip
negative binomial draw set the initial item count. A multinomial logit
assigns items to eight categories based on household affinity and price.
The synthetic defaults use a Poisson basket count. Threshold shoppers can add items
within $12 of the $50 cutoff. Multi-buy shoppers may add units in the
promoted categories. Discounts reduce both net revenue and gross profit.

The original synthetic parameters in `shopfloor/config.py` encode higher BOGO appeal for multi-buy
shoppers and larger households, with stronger threshold appeal for threshold
shoppers. Under control, shoppers within 2 km average about 1.6 visits per
week and net revenue averages about $41 per visit. Across four A/B seeds
with 40,000 generated shoppers each, BOGO averaged +4.75% net revenue per
exposed shopper, +2.07% relative daily visit rate, and −1.61% gross margin
per exposed shopper.
A/A serves `spend50_save10` in both assigned arms, so its true treatment effect
is exactly zero. See the [preregistration](docs/PREREGISTRATION.md) for the
planned sample, horizon, and decision rule.

## Run locally

Use the prepared `.venv` with Flagsmith Python SDK 6.7.0, NumPy, SciPy,
pandas, pytest, Typer, and Rich.

```sh
run=$(.venv/bin/python -m shopfloor simulate --backend local --mode ab --shoppers 30000 --days 14 --seed 7)
.venv/bin/python -m shopfloor analyze "$run"
.venv/bin/python -m shopfloor power --mde 0.03
.venv/bin/python -m pytest -q
```

The local backend hashes each identity into a stable 50/50 assignment.
Use `--mode aa` to check calibration. Power uses a fixed A/A pilot by default,
or takes a saved pilot directory with `--pilot`.
At a 3% revenue MDE and 80% power, the pilot calls for 11,505 exposed
shoppers per arm. The default 30,000 generated shoppers allow for catchment
exclusion over the 14-day run.

## Run with Flagsmith

1. Use an isolated test environment. Follow the commented CLI v2 commands
   in [scripts/setup_flagsmith.sh](scripts/setup_flagsmith.sh) to set up the
   enabled multivariate flag `weekly_promo`, add the zero-weight
   `bogo_half` alternative outside the experiment, create the three
   metrics, and start a fully enrolled 50/50 experiment. Check the command
   templates against your instance before running them.
2. Set `FLAGSMITH_ENVIRONMENT_KEY` to the server-side SDK key. Set
   `FLAGSMITH_API_URL` if you use a custom API endpoint.
3. Run `.venv/bin/python -m shopfloor simulate --backend flagsmith --mode ab --shoppers 30000 --days 14 --seed 7`.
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

## Visual replay

Run `scripts/serve_ui.sh` and open <http://127.0.0.1:8000>. The script
regenerates `web/replay.json` with seed 7 and serves the static UI. Set
`PORT` to use another port. To regenerate without starting the server, run
`.venv/bin/python -m shopfloor.export_replay --out web/replay.json --sample 240 --seed 7`.

The town animates up to 240 sampled shoppers per arm. The dashboard uses
the full exposed cohort, including people who never visit. At 1× the
14-day replay takes 70 seconds. Use 4× or 16× to skim, Pause to hold a
frame, Restart to start over, and H to open the experiment walkthrough.

The bundled replay uses the deterministic local split and runs offline.
To use live Flagsmith assignments and send experiment events, configure
the environment as described above and run
`scripts/serve_ui.sh --backend flagsmith`.
