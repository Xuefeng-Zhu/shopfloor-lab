# Shopfloor Lab

Retail teams need to know whether a promotion could erode gross margin before they put it in front of customers. Shopfloor Lab rehearses competing offers on synthetic shoppers calibrated to dunnhumby shopping data, checks revenue and margin against decision thresholds, and reports whether to keep control or size a customer test. Flagsmith assigns offers, records exposures and outcomes, and controls rollout and the emergency pause. A retail or growth team can use the same workflow to review a promotion before allocating customer traffic.

**Hypothesis (#956).** Showing `bogo_half` instead of `spend50_save10` raises net revenue per exposed shopper by at least 3% while gross margin per exposed shopper falls by at most 1%. Metrics come from synthetic purchase, margin, and visit events sent to Flagsmith for each exposed shopper. [Preregistration](docs/PREREGISTRATION.md)

## Demo
[Open the hosted demo](https://shopfloor-lab.vercel.app) · landing page, store replay, and Retail Console.

[![Watch the Shopfloor Lab demo on YouTube](https://img.youtube.com/vi/HmjLU9zRpmc/maxresdefault.jpg)](https://youtu.be/HmjLU9zRpmc)

[Weekly promo](https://youtu.be/HmjLU9zRpmc?t=0) · [Rehearsal](https://youtu.be/HmjLU9zRpmc?t=16) · [Agent](https://youtu.be/HmjLU9zRpmc?t=50) · [Skill](https://youtu.be/HmjLU9zRpmc?t=98) · [Self-hosting](https://youtu.be/HmjLU9zRpmc?t=126) · [Next idea](https://youtu.be/HmjLU9zRpmc?t=148)

[Chapter index](docs/demo/chapters.txt) · [Regenerate the demo from Remotion source](video/README.md)

## Quickstart

### Offline with no keys

From the repo root in Bash, with Python 3.12 installed:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m shopfloor rehearse --backend offline --config examples/weekly_promo.yaml
```

The command prints a verdict and writes Markdown and JSON under `runs/`. Cached calibration and decision inputs are included. [Offline replay and agent setup](docs/SETUP.md)

### Flagsmith mode

Prepare a running test experiment using the `weekly_promo` flag, a 50/50 split, and a connected warehouse with the required metrics. Copy the environment template if needed, then fill in the server-side SDK key, Admin environment ID, and Admin API token privately. [Flagsmith setup](docs/FLAGSMITH.md#rehearsal-backend)

```bash
cp -n .env.example .env
```

With the virtual environment active and `.env` configured:

```bash
set -a
source .env
set +a
python -m shopfloor rehearse --backend flagsmith --config examples/weekly_promo.yaml
```

## Toggle Wars tracks

| Track | What judges can verify | Proof |
| --- | --- | --- |
| 1 · Test Something Real | Rehearsed a grocery promotion with revenue and margin thresholds, then kept control on the same Flagsmith flag. | [Experiment #956 results card](docs/demo/experiment-956-results.png) · [Reconciliation](docs/RECONCILIATION.md#experiment-956) |
| 2 · AI Agents | Shopfloor Agent generated and ranked offers, sized the leading candidate, and started Smoke #1508 after a GitHub issue approval. | [Smoke #1508 timeline](docs/evidence/t2-live-1508.md) · [Agent workflow](docs/AGENT.md) |
| 3 · Open Source self-hosted | Flagsmith Retail Edition ran an experiment against ClickHouse on GCP and verified that pausing and restoring the promo changed effective offers on staging. | [GCP results](retail/DEPLOY_GCP.md#experiment-2-results) · [Kill-switch transcript](retail/evidence/kill-switch-live.md) · [Console screenshot](retail/console/shots/retail-console.png) |
| 4 · Agent Skills | The Flagsmith CLI skill rehearsed offline, rejected a changed approval payload, then completed and archived Smoke #1500 with SDK verification of the winning allocation. **Demo run: 6,242 tokens** (SKILL.md 788 + command output 5,454, o200k_base). | [Recorded workflow](skills/flagsmith-prove-it-works/demo/transcript-v2.md) · [Skill instructions](skills/flagsmith-prove-it-works/SKILL.md) |

## How Flagsmith is used

- **Multivariate flag**. `weekly_promo` serves the spend-threshold control or `bogo_half` to each enrolled shopper. [Flag setup](scripts/setup_promo.py) · [Example YAML](examples/weekly_promo.yaml)
- **Experiments and Results API**. The backend gets arm assignments and sends synthetic exposures, purchases, margin, and visits. Admin API tooling reads warehouse results and verifies the flag allocation after completion. [Rehearsal backend](shopfloor/rehearsal_backend.py) · [Rollout script](scripts/ship_winner.py)
- **Segments and traits**. Flagsmith evaluates synthetic identities with household size, deal type, price band, and distance band. Shopfloor also uses the traits for exploratory `multibuy_lovers` and `large_households` readouts. [SDK assignment](shopfloor/assign.py) · [Segment definitions](scripts/setup_promo.py)
- **Remote config**. `promo_config` holds offer values and eligible categories for the legacy simulator. The Retail Console reads evaluated offer values from `weekly_promo`. YAML rehearsals take their offer definitions from the plan. [Simulator config](shopfloor/assign.py) · [Retail Console](retail/console/console.js)
- **Kill switch**. `promo_kill_switch` suppresses effective offers in the console and can halt an active Flagsmith rehearsal. The agent can propose activation for operator approval. [Rehearsal backend](shopfloor/rehearsal_backend.py) · [Agent workflow](docs/AGENT.md#watch-results-and-manage-rollout)
- **Self-hosting with ClickHouse**. The GCP Compose stack sends ingestion events to a local ClickHouse warehouse and serves experiment results through the Flagsmith API. [Compose overlay](retail/docker-compose.gcp.yml) · [Deployment](retail/DEPLOY_GCP.md#clickhouse-experimentation)
- **Flagsmith CLI**. The skill uses projected CLI reads for preflight and results, and hash-bound manifests for experiment writes. [Skill scripts](skills/flagsmith-prove-it-works/scripts/) · [CLI evidence](skills/flagsmith-prove-it-works/demo/transcript-v2.md)

## Architecture

```mermaid
flowchart LR
    Data["dunnhumby aggregates"] --> Sim["Synthetic shopper simulator"]
    Plan["Offer YAML or agent proposal"] --> Sim
    Sim -->|Offline| Local["Local 50/50 assignment"]
    Local --> Report["Rehearsal report"]
    Sim -->|Flagsmith mode| Flags["Flagsmith SDK assignment and kill switch"]
    Flags -->|Arm assignment| Sim
    Sim -->|Exposures and outcomes| Warehouse["Experiment warehouse"]
    Warehouse --> Results["Flagsmith Results API"]
    Sim --> Report
    Report --> Review["Operator review"]
    Results --> Review
    Review -->|Approved write| Admin["Flagsmith Admin API"]
    Admin --> Flags
```

## Results and limits

| Source | Recorded result |
| --- | --- |
| [Flagsmith Cloud Results API · #956](runs/rehearsal-live-956/flagsmith.json) | Control had 13,440 exposures and challenger had 13,425. Challenger revenue fell 6.66% and gross margin fell 28.50%. The experiment kept control. |
| [Flagsmith Smoke Results API · #1508](docs/evidence/t2-live-1508.md) | The challenger cleared the margin guardrail at +18.08% [95% CI +5.64%, +30.51%]. Revenue was inconclusive at +7.70% [−3.70%, +19.09%]. The owner completed Smoke #1508 with control at 1:37 PM PST on 2026-11-27. |
| [Self-hosted Flagsmith Results API · GCP #2](retail/DEPLOY_GCP.md#experiment-2-results) | Control had 2,259 exposures and challenger had 2,248. Challenger gross margin fell 25.06% [95% CI −32.28%, −17.84%]. |
| [Offline robustness runs](docs/ROBUSTNESS.md) | All 20 runs withheld a live recommendation. The bundled browser replay uses a separate offline cohort. |

Every exposure above was synthetic. [Calibration](docs/CALIBRATION.md) uses historical basket, category, visit, and promotion aggregates. The [holdout](docs/HOLDOUT.md) basket p90 remains about 21% low, and customer response is unmeasured. The in-run instrumentation check for #956 failed on Admin configuration. Final reconciliation matched exposure counts, means, and point lifts, and the separate A/A check had intervals spanning zero. The preregistration write-up was retrospective. [Reconciliation](docs/RECONCILIATION.md) · [Preregistration](docs/PREREGISTRATION.md)

## Repo map

| Path | Contents |
| --- | --- |
| [shopfloor/](shopfloor/) · [examples/](examples/) | Simulator, agent, and example rehearsal plans |
| [data/](data/) · [calibrate/](calibrate/) | Derived calibration aggregates, cached model inputs, and calibration scripts |
| [docs/](docs/) · [runs/](runs/) | Setup, methodology, evidence, and saved results |
| [retail/](retail/) | Self-hosted Flagsmith Retail Edition and operator console |
| [skills/](skills/) | Flagsmith CLI agent skill and recorded workflows |
| [web/](web/) · [video/](video/) | Offline browser replay and Remotion source |

## License

Shopfloor Lab code is released under the [MIT License](LICENSE). The repository includes derived dunnhumby aggregates. Reproducing calibration requires obtaining the raw dataset separately. [Calibration instructions and data source](docs/CALIBRATION.md)
