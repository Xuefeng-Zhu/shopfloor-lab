# Build task: shopfloor-lab (Toggle Wars Track 1 entry)

Goal: a Python project that runs ONE well-designed A/B test with Flagsmith Experimentation on a simulated retail store, where simulated shoppers decide whether to visit and what to buy using a behavioural decision (choice) model.

First experiment: promotion type.
- control = "spend50_save10" (spend $50, save $10)
- variant key "bogo_half" = "second item half price" in promoted categories
- Exposure: a shopper in the store's catchment sees the weekly promo (flyer/app) -> get_experiment_flag + track_exposure (the SDK's get_experiment_flag already records exposure; check).
- Events per shopper identity: `store_visit` (occurrence), `purchase` with numeric value = net revenue after discount (Sum metric = primary: revenue per exposed shopper), `gross_margin` with value = margin after discount (guardrail, Sum, must not drop).

Environment already prepared: `.venv/` has flagsmith 6.7.0, numpy, scipy, pandas, pytest, typer, rich. Use `.venv/bin/python`. Do NOT pip install anything else. Do not explore library internals.

Flagsmith Python SDK 6.7.0 signatures (verified):
- `Flagsmith(environment_key=..., api_url=None, enable_events=False, event_processor_config=EventProcessorConfig(...))` (from flagsmith.analytics import EventProcessorConfig; use max_buffer_items for flushing in sims)
- `get_experiment_flag(feature_name, identifier, traits=None) -> Flag` (flag.value is the variation value)
- `track_event(event, identifier=None, value=None, traits=None, metadata=None)`
- `track_exposure_event(feature_name, identifier=None, value=None, ...)`
- `flush_events()`, `close()`

## Package layout (create these)
- `shopfloor/population.py`: synthetic shopper population (seeded). Attributes per shopper: id ("shopper-00001"), distance_km (lognormal), household_size, income_band, price_sensitivity, deal_proneness (some are threshold-chasers, some multi-buy lovers), visit_habit (base weekly visit propensity), category affinities over ~8 categories (produce, dairy, bakery, snacks, beverages, household, personal care, frozen) with price ranges.
- `shopfloor/choice.py`: decision model.
  - Visit: binary logit per day: U = habit + beta_dist*distance + day_of_week + weather shock + promo_appeal(promo, shopper) + noise. Promo appeal depends on shopper type (threshold-chasers like spend50_save10 more; multi-buy lovers + larger households like bogo_half).
  - Basket: number of items ~ Poisson by household; per-category choice multinomial logit with affinity and price; for spend50_save10 model "basket padding" (shoppers within ~$12 below $50 add items with prob rising as gap shrinks); for bogo_half model extra unit purchase in promoted categories with prob tied to deal_proneness. Compute gross, discount, net revenue, margin (category margins ~25-40%).
  - Keep the true effects as explicit parameters in `shopfloor/config.py` so the README can say what the ground truth is, and allow an `aa` mode where both arms are identical.
- `shopfloor/assign.py`: `Assigner` protocol with `LocalAssigner` (deterministic hash split, for offline tests) and `FlagsmithAssigner` (get_experiment_flag per shopper identity; tracks events via track_event; flush at end). Both expose `variant(shopper_id) -> str` and `track(event, shopper_id, value=None)`. Env vars: FLAGSMITH_ENVIRONMENT_KEY (server-side key), optional FLAGSMITH_API_URL.
- `shopfloor/simulate.py`: run N days for M shoppers: each day each shopper decides to visit; exposure once per shopper at start of week (only shoppers within catchment, e.g. distance < 8 km, are exposed/enrolled); records events; returns a pandas DataFrame per shopper (variant, visits, revenue, margin, items) and writes `runs/<timestamp>/shoppers.csv` and `summary.json`.
- `shopfloor/analysis.py`: local readout to cross-check Flagsmith: per-arm means, Welch t-test and bootstrap CI for revenue per exposed shopper, margin guardrail, visit rate, sample-ratio-mismatch chi-square check, and comparison against the configured ground truth.
- `shopfloor/power.py`: sample size for a target MDE on revenue per shopper using a pilot run's variance.
- `shopfloor/cli.py` (typer): `python -m shopfloor simulate --shoppers 5000 --days 14 --backend local|flagsmith --mode ab|aa --seed 7`, `python -m shopfloor analyze runs/<dir>`, `python -m shopfloor power --mde 0.03`.
- `scripts/setup_flagsmith.sh`: Flagsmith CLI v2 commands (documented in comments, not executed now) to create multivariate flag `weekly_promo` with control value `spend50_save10` and variant `--value bogo_half --key bogo_half --weight 0`, metrics via `flagsmith api api/v1/environments/<env>/experiment-metrics/` (purchase revenue Sum up; store_visit Occurrence up; gross_margin Sum up as guardrail), experiment 50/50, and start. Read env key from env var; never hardcode keys.
- `docs/PREREGISTRATION.md`: hypothesis (bogo_half increases net revenue per exposed shopper by >=3% without reducing gross margin per shopper by >1%), primary/guardrail/secondary metrics, unit = shopper identity, allocation 50/50, sample size from power.py, run length, stopping rule (fixed horizon, no peeking), SRM check, decision rule.
- `tests/`: pytest for choice model sanity (higher price sensitivity -> lower visit; padding only near threshold), assignment determinism and ~50/50 split, A/A run shows no significant difference (fixed seed), A/B run recovers the ground-truth direction, analysis SRM detection, FlagsmithAssigner with a fake client object (no network).
- `README.md`: what it is, why a choice model, ground truth, how Flagsmith is used (flag, exposure, events, metrics, experiment), setup steps, running locally and against Flagsmith, reading results. Keep it clear and honest that traffic is simulated.

## Constraints
- Work only in this directory. Commit small steps locally with git (author "Hark <hark@local>"). Do NOT push, deploy, or send anything anywhere. No network calls in tests.
- Keep it runnable: `.venv/bin/python -m pytest -q` must pass, and `.venv/bin/python -m shopfloor simulate --backend local --shoppers 3000 --days 14 && .venv/bin/python -m shopfloor analyze <latest run>` must work and run in < 60 s.
- Finish by printing the test result and a sample analyze output.
