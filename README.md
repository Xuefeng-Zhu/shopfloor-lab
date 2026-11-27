# Shopfloor Lab

## Rehearse your own experiment

Shopfloor rehearses a two-arm retail experiment with calibrated synthetic
shoppers. Use the expected effects, guardrails and sample size to assess the
design before enrolling real shoppers. The results describe the simulator.

1. Copy [weekly_promo.yaml](examples/weekly_promo.yaml) or
   [percent_off_vs_threshold.yaml](examples/percent_off_vs_threshold.yaml).
   Set your flag and arm keys, offers, metrics, relative MDE, alpha and power.
   Set `behaviour_model` to a table path relative to the YAML file.
2. Run offline with the prepared virtual environment.

   ```sh
   .venv/bin/python -m shopfloor rehearse --config examples/weekly_promo.yaml --backend offline
   ```

   The defaults are 30,000 generated shoppers, 14 days and seed 7. Use
   `--shoppers`, `--days` and `--seed` to override them. For an
   instrumentation check in a dedicated Flagsmith environment, see the
   [Flagsmith rehearsal setup](docs/FLAGSMITH.md#rehearsal-backend).
3. Read the printed report or open `report.md` and `report.json` in the
   generated `runs/` directory. Set `--out runs/my-rehearsal/report.md` to
   choose the path. In the [replay UI](#visual-replay), choose **Load rehearsal
   report** and select the JSON file. The end card shows the loaded experiment's
   verdict and power plan alongside the recorded replay results.

Each arm accepts a labeled offer with `threshold` and `discount`,
`multibuy_discount` and `eligible` categories, or `percent_off` and optional
`eligible` categories. Percent-off is a fraction of eligible basket spend and
has zero modeled visit lift. The threshold and multibuy offers use the modeled
visit shifts for their respective offer types.

Metrics use `event` and `direction` (`increase` or `decrease`).
`purchase` and `gross_margin` default to `sum`. `store_visit` defaults to
`occurrence` (at least one visit) and also supports `count`. Each guardrail
adds a nonnegative relative `tolerance`. Optional `secondary` metrics appear
in the report without affecting the verdict.

The power plan uses the primary outcome's shopper-level variance, including
zero outcomes for enrolled nonvisitors. The day estimate uses independent
cohorts at the rehearsal's enrollment pace, with a full follow-up window
for each cohort. Use your expected live enrollment pace to interpret it.
The report shows Welch intervals for the difference, scaled by the
absolute control mean for relative lifts. A live verdict requires an
expected primary lift at least as large as the MDE, passing checks, and
guardrail intervals within tolerance. When only enrollment falls short,
**Run it live (sized)** supplies the required enrollment and duration.

## Evidence

- [Preregistration](docs/PREREGISTRATION.md) records the criteria used by experiment 956.
  The 3% revenue MDE, 1% margin tolerance, alpha 0.05, 80% power, and fixed 14-day
  horizon predate the run.
- [Reconciliation](docs/RECONCILIATION.md) compares experiment 956 and the Flagsmith
  A/A pipeline check. Experiment 956 recorded 26,865 exposures, −6.66% revenue
  lift, and −28.50% margin lift in both readouts. The A/A exposed 26,900 shoppers,
  passed the allocation check (p = 0.157), and had intervals spanning zero for
  all three metrics in both systems.
- [Robustness](docs/ROBUSTNESS.md) covers five seeds and four behaviour settings.
  All 20 runs withheld a live recommendation. Revenue lift ranged from −12.42% to
  −1.17% and margin lift from −32.85% to −25.48%.

## Track 2 · Shopfloor Agent

Generate promo candidates with Vertex Gemini or an OpenAI-compatible provider.
The agent rehearses each valid offer offline and presents a ranked table. A
candidate that passes the rehearsal earns a local Flagsmith experiment plan.
A human reviews its terms and approves the exact plan hash before any rollout
change. Watching live results can propose a kill switch for a margin breach
and also stops for approval.

```sh
.venv/bin/python -m shopfloor agent --goal "raise net revenue per shopper without dropping gross margin more than 1%" --candidates 4
```

See [Shopfloor Agent](docs/AGENT.md) for provider setup, CLI and MCP approval,
and the audit trail.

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
pandas, pytest, Typer, Rich, and PyYAML.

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

Use the Development environment and follow the setup and rollout commands
in [Flagsmith setup and operations](docs/FLAGSMITH.md). The calibrated
experiment is created inactive unless you explicitly pass `--start` with
`--apply`.

Once the measured experiment is running, load `FLAGSMITH_ENVIRONMENT_KEY`
from `.env` and run
`.venv/bin/python -m shopfloor simulate --backend flagsmith --mode ab --shoppers 30000 --days 14 --seed 7`.
Use a fresh experiment for each measured cohort because shopper IDs repeat
across runs. Use the local backend for A/A checks.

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
and evaluates the margin guardrail. It also shows bootstrap lift intervals
for multibuy lovers and large households. It compares the observed directions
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

The bundled replay uses the deterministic local split and runs offline. It
shows the configured offer labels, captured kill-switch state and segment
lifts on the end card.
To use live Flagsmith assignments and send experiment events, configure
the environment as described above and run
`scripts/serve_ui.sh --backend flagsmith`.
