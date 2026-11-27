# Shopfloor Lab

Rehearse your Flagsmith experiment on calibrated synthetic shoppers before you spend real traffic.

**Tracks entered** · Track 1 and Track 2 (Shopfloor Agent)

![Offline replay end card with the weekly promotion verdict](web/shots/end.png)
![Mid-replay view of synthetic shoppers visiting the store](web/shots/mid.png)

## The experiment

**Hypothesis.** A second item at half price increases net revenue per exposed shopper by at least 3% while reducing gross margin per exposed shopper by at most 1%.

The `weekly_promo` multivariate flag assigned eligible shoppers 50/50 for 14 simulated days. The `control` arm served `spend50_save10` (spend $50, save $10). The `bogo_half` arm offered a second item half price in dairy, bakery, snacks, beverages, and frozen food.

| Metric | Shopper-level outcome | Flagsmith experiment 956 lift |
| --- | --- | ---: |
| Net revenue (primary) | Sum of `purchase` after discounts | −6.66% (95% CI [−10.73%, −2.58%]) |
| Gross margin (guardrail) | Sum of `gross_margin` after discounts, with a 1% loss tolerance | −28.50% |
| Visits (secondary) | Occurrence of at least one `store_visit` | +1.36% |

**Don't ship.** The experiment exposed 26,865 synthetic shoppers. The higher visit occurrence came with lower revenue and a margin loss beyond the guardrail. Experiment 956 was completed with control on the same `weekly_promo` flag, returning the challenger allocation to 0%. The screenshots show the bundled offline replay, which uses its own local assignments. [Flagsmith results snapshot](runs/rehearsal-live-956/flagsmith.json) · [Local and warehouse comparison](docs/RECONCILIATION.md)

## How Flagsmith is used

| Flagsmith feature | What Shopfloor Lab does |
| --- | --- |
| Multivariate flag | Evaluates `weekly_promo` once per eligible synthetic shopper to assign an arm and record exposure. |
| Remote config | The weekly-promo simulator reads `promo_config` JSON for labels, thresholds, discounts, and eligible categories. |
| Kill switch | The weekly-promo simulator checks `promo_kill_switch` before enrollment and between simulated days. Activation stops promotional event delivery. |
| Identities and traits | Evaluates stable shopper identities with household size, deal preference, price sensitivity band, and distance band. |
| Segments | Defines `multibuy_lovers` and `large_households`. The local readout and replay use saved traits to show exploratory segment lifts. |
| Experimentation metrics and warehouse events | Sends exposure and outcome events and reads purchase Sum, gross-margin Sum, and visit Occurrence per exposed shopper. |
| Results API | Reads warehouse results and compares exposure counts, means, lifts, and intervals with the saved local readout. |
| Rollout via `ship_winner` | Previews the decision by default. With `--apply`, completes the experiment and verifies the winning allocation on the same flag. |
| A/A experiment 1026 | Served the same offer to both arms. All three intervals spanned zero, and the final warehouse point estimates matched the local readout. |

[Flagsmith setup and operations](docs/FLAGSMITH.md)

## Setup

From the repository root, create and activate a Python virtual environment.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install flagsmith==6.7.0 numpy scipy pandas typer rich pyyaml requests pytest
```

**Rehearse offline.** The checked-in calibration aggregates and choice tables are sufficient. Copy an example YAML to try different offers, metrics, or thresholds.

```sh
python -m shopfloor rehearse --backend offline --config examples/weekly_promo.yaml
```

The command prints a verdict and writes Markdown and JSON reports under `runs/`. The defaults are 30,000 generated shoppers, 14 days, and seed 7.

**Rehearse with Flagsmith.** Use a dedicated test environment and a running 50/50 experiment with the flag, variant keys, and metrics in the YAML. Copy [`.env.example`](.env.example) to `.env` and fill in `FLAGSMITH_ENVIRONMENT_KEY` (server-side SDK key), `FLAGSMITH_ENVIRONMENT_ID` (Admin API environment identifier), and `FLAGSMITH_API_TOKEN`. The optional `CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_API_TOKEN` refresh decision-model probes. `GOOGLE_CLOUD_PROJECT` configures the optional Vertex Gemini provider. [Backend setup](docs/FLAGSMITH.md#rehearsal-backend)

```sh
set -a
source .env
set +a
python -m shopfloor rehearse --backend flagsmith --config examples/weekly_promo.yaml
```

**Play the replay.** Serve the bundled replay and open <http://127.0.0.1:8000>. Choose **Load rehearsal report** to display your own report's verdict and power plan on the end card.

```sh
python -m http.server 8000 --bind 127.0.0.1 --directory web
```

**Try the agent.** The deterministic stub runs without provider credentials.

```sh
python -m shopfloor agent --model stub --candidates 4 \
  --goal "raise net revenue per shopper without dropping gross margin more than 1%"
```

## Shopfloor Agent (Track 2)

The agent generates candidate promotions, validates and deduplicates them, runs offline rehearsals, ranks the results, and sizes a qualified candidate for live traffic. It can watch Flagsmith results and propose a kill-switch action when the margin guardrail is breached.

A human reviews the offer, metrics, and destination and approves the exact plan hash before the agent creates or starts an experiment, changes rollout, or toggles the kill switch. Approvals expire after 30 minutes and are single-use. The repo includes a recorded agent run that stops at the approval gate. [Agent operations](docs/AGENT.md) · [Audit sample](runs/agent/demo-run.txt)

The checked-in [MCP configuration](.mcp.json) starts `.venv/bin/python -m shopfloor.agent.mcp_server` over stdio from the repository root. Install the MCP dependency and launch your client with the Flagsmith environment exported. Include `FLAGSMITH_PROJECT_ID` for apply actions.

```sh
python -m pip install mcp
codex mcp add shopfloor -- .venv/bin/python -m shopfloor.agent.mcp_server
```

The MCP server exposes rehearsal, flag browsing, results, and planning tools. Applying through MCP requires human form input. Clients without form elicitation can use the CLI approval command printed by the plan. For Vertex Gemini, install `google-genai` and configure Google Application Default Credentials. The agent also supports an OpenAI-compatible provider. [Provider and approval setup](docs/AGENT.md)

## Track 4: Agent Skill

Install the skill in your agent's skill directory. For a Claude Code project:

```sh
mkdir -p .claude/skills
cp -R skills/flagsmith-prove-it-works .claude/skills/
```

Set the Flagsmith CLI's project, environment and management credentials. Ask
your agent to “Use flagsmith-prove-it-works to test this flag and roll out the
winner if it meets our thresholds.” Provide the warehouse connection, flag and
intended audience. Shopfloor can optionally rehearse a compatible experiment
offline before it uses live traffic.

Starting and rolling out each require a separate five-line plan and an explicit
human `approve <hash>`. Production writes, archiving and rollback also require
approval. The isolated Smoke canary uses its printed hashes explicitly to
demonstrate the gates with synthetic traffic.

The skill guide is approximately 1,458 tokens by UTF-8 bytes ÷ 4.
See the command-by-command demo and tool output count in the [Smoke transcript](skills/flagsmith-prove-it-works/demo/transcript.md).

## Evidence

- [Calibration](docs/CALIBRATION.md) fits basket sizes, category mixes, visit cadence, and promotion anchors from Complete Journey aggregates.
- [Holdout](docs/HOLDOUT.md) tests fit on a later time window and reports the remaining basket and visit errors.
- [Behaviour](docs/BEHAVIOUR.md) describes the decision-model prompts, cached choice tables, and how the simulator uses them.
- [Preregistration](docs/PREREGISTRATION.md) records the decision rules. The document was written after experiment 956. The numeric thresholds and 14-day horizon date to the first simulator commit.
- [Reconciliation](docs/RECONCILIATION.md) compares the local and warehouse results for 956 and A/A 1026. It also records the failed Admin API instrumentation check in 956's original run.
- [Robustness](docs/ROBUSTNESS.md) checks five seeds across four behaviour settings. All 20 runs withheld a live recommendation.

## Honest limitations

- Every exposure and outcome here comes from simulated traffic. Live customer response remains unmeasured.
- Decision-model probabilities enter only as relative shifts around the simulator baselines. The dunnhumby campaign anchor zeroes the modeled promotional visit shift in the calibrated scenario.
- The simulated holdout basket p90 is still about 21% low.
- The preregistration document is retrospective. Experiment 956 used thresholds and a horizon that were already in the first simulator commit.

## Data & licensing

- **dunnhumby The Complete Journey.** dunnhumby provides the dataset for research and education. The Kaggle mirror `frtgnn/dunnhumby-the-complete-journey` lists Open Database / Database Contents licensing. The repo ships only derived aggregates from this dataset. To reproduce calibration, download the raw data yourself into `data/raw/` and run `DUNNHUMBY_DIR=data/raw python calibrate/dunnhumby.py`. [dunnhumby Source Files](https://www.dunnhumby.com/source-files/) · [Kaggle mirror](https://www.kaggle.com/datasets/frtgnn/dunnhumby-the-complete-journey) · [Calibration instructions](docs/CALIBRATION.md)
- **Decision models.** Cloudflare Clef-flash outputs are cached in [`data/behaviour/`](data/behaviour/). Jev-Style 2B Decision v4 weights are published under Apache-2.0. [Jev-Style model card](https://huggingface.co/chaoliangUNSW/Jev-Style-2B-Decision-v4)
- **Shopfloor Lab code.** [MIT License](LICENSE).
