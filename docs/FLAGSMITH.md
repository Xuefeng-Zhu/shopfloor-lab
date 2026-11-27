# Flagsmith in Shopfloor Lab

Shopfloor Lab uses the Development environment (ID 121265) in “My first
project” (ID 56693). Set `FLAGSMITH_ENVIRONMENT_KEY` to the server-side SDK
key from `.env` for simulation. For the scripts below, set
`FLAGSMITH_ENVIRONMENT_ID` to the Development environment API identifier
used in Admin API URLs, or pass it with `--env`. Set `FLAGSMITH_PROJECT_ID`
for the flag and segment scripts, or pass it with `--project`. The scripts accept
`FLAGSMITH_API_TOKEN` for environments without sandbox-injected auth.

## Rehearsal backend

`python -m shopfloor rehearse --backend offline --config examples/weekly_promo.yaml`
uses local 50/50 assignment and skips instrumentation. To exercise the
integration, use `--backend flagsmith` with a dedicated test environment
and a running 50/50 experiment. Set `FLAGSMITH_ENVIRONMENT_KEY` for SDK
local evaluation, and set `FLAGSMITH_ENVIRONMENT_ID` and
`FLAGSMITH_API_TOKEN` for read-only Admin API access to the same environment.
`FLAGSMITH_API_URL` and `FLAGSMITH_ADMIN_API_URL` override the respective
API base URLs.

Use the Flagsmith flag name and SDK variant keys in YAML. The weekly
promo's control variant key is `control` and its served value is
`spend50_save10`. Configure the eligible synthetic traits and rollout so
all shoppers in scope can enroll. The rehearsal applies its YAML offers
to those assignments. The `promo_config` and `promo_kill_switch` flags
described below apply to the legacy weekly-promo simulation commands.

The Flagsmith rehearsal emits synthetic exposures and `purchase`,
`gross_margin`, and `store_visit` events in wall-clock time, using
a fresh `shopfloor-rehearsal-` identity namespace per run. Use a test
experiment to keep those events out of production results. The report
checks that both configured arms were served, counts queued and HTTP-accepted
events by type, and compares event names and aggregations with metrics
attached to the resolved experiment via Admin API GET requests. Event
acceptance measures SDK delivery to the event API. Warehouse processing is
asynchronous. [Flagsmith experiment setup](https://docs.flagsmith.com/experimentation/set-up-with-a-coding-agent)

## Flags and targeting

| Feature | Use |
| --- | --- |
| Multivariate flag `weekly_promo` (306454) | Assigns each enrolled identity to the spend-threshold control or `bogo_half` (option 37660). Its baseline serves control at 0% alternative allocation. |
| Standard flag `promo_config` (306500) | Stores JSON for offer labels, threshold, fixed discount, multibuy discount and eligible categories. The simulator reads the enabled flag at run start. Local runs and missing or disabled config use the defaults in `shopfloor/config.py`. Invalid enabled JSON stops a promotional run. `summary.json` saves the effective config and its SHA-256 hash over sorted, compact JSON. |
| Standard boolean flag `promo_kill_switch` (306501) | The enabled state is the switch. It defaults to off. A run beginning with the switch on uses the no-promotion visit and basket mechanics and sends no exposure or outcome events. When the SDK's refreshed document first shows activation at an enrollment or simulated-day check, an active promotional run ends early without a readout. |
| Identities and traits | The SDK evaluates stable synthetic shopper IDs with `household_size`, `deal_type`, `price_band` (below or at/above the modeled median sensitivity), and `distance_band` (near under 2 km, mid under 5 km, far from 5 km). Local evaluation uses traits in memory and includes them in the exposure event. It avoids a per-shopper SDK API call or trait upsert within the 50,000 calls/month budget. |
| Segments | `multibuy_lovers` (1206430) matches `deal_type = multibuy`. `large_households` (1206431) matches `household_size >= 4`. The simulator saves the traits, so local analysis can report shopper-level lifts and 95% bootstrap intervals for both segments. Shoppers can belong to both groups. These comparisons are exploratory. |

```sh
.venv/bin/python scripts/setup_promo.py --apply
.venv/bin/python scripts/kill_switch.py status
.venv/bin/python scripts/kill_switch.py on
.venv/bin/python scripts/kill_switch.py off
```

Setup reuses existing names and preserves operator edits on rerun. Switch
changes use the Development environment's flag state. SDK polling determines
when a running process sees an updated switch.

## Experimentation, metrics and warehouse events

At 100% rollout the experiment enrolls the eligible simulation cohort
within 8 km. It splits traffic 50/50 between control and `bogo_half`.
`get_experiment_flag` records one exposure per assigned shopper. The
simulator batches warehouse events and flushes them at close. The warehouse
computes shopper-level revenue (954, sum of `purchase`), gross margin
(955, sum of `gross_margin`) and store visits (956, occurrence of
`store_visit`). Event timestamps use wall-clock time. Use one measured run
per experiment since synthetic IDs repeat across runs.

The published Admin API schema exposes an experiment rollout `audience`
with `match` and up to one `segment_ids` entry. It controls enrollment
and can be changed before the experiment serves traffic. The v2 setup
leaves the audience unrestricted. The per-experiment results endpoint
exposes arm-level metrics, inference and time series, with no documented
segment breakdown parameter. The CLI and replay compute the segment
breakdowns from the saved shopper traits. [Admin API schema](https://api.flagsmith.com/api/v1/swagger.json)

## Setup and rollout

```sh
.venv/bin/python scripts/setup_experiment.py --supersede 909
.venv/bin/python scripts/setup_experiment.py --supersede 909 --apply
```

The first command is a dry run. The second records
`superseded: simulator recalibrated` in experiment 909's hypothesis because
the API schema exposes no separate note field. It completes 909 with control
and creates or reuses “Weekly promo v2 (calibrated shoppers)” with the
original hypothesis and metrics. Add `--start` to an apply command when
you intend to start the calibrated experiment.

```sh
.venv/bin/python scripts/ship_winner.py --experiment ID --run runs/RUN_DIRECTORY
```

For a saved YAML rehearsal, the report must identify the requested experiment
and recommend `Run it live` before the script can ship the challenger.
The script defaults to the newest matching saved Flagsmith A/B run when
`--run` is omitted. It compares the local preregistered decision with the
warehouse result for the same experiment. The warehouse must show at least
3% revenue lift, a positive revenue interval lower bound, a margin interval
lower bound of at least −1%, and a passing sample-ratio check when reported.
When both readouts support shipping, the alternative gets 100%. A failed
decision keeps control and returns the alternative to 0%.

Add `--apply` to publish. The Admin API's
`POST …/experiments/{id}/complete/` removes the experiment override and sets
what the environment serves next. The script checks for `completed` and
verifies the environment allocation. [Admin API schema](https://api.flagsmith.com/api/v1/swagger.json)
