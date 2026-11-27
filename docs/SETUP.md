# Shopfloor Lab setup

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

**Rehearse with Flagsmith.** Use a dedicated test environment and a running 50/50 experiment with the flag, variant keys, and metrics in the YAML. Copy [`.env.example`](../.env.example) to `.env` and fill in `FLAGSMITH_ENVIRONMENT_KEY` (server-side SDK key), `FLAGSMITH_ENVIRONMENT_ID` (Admin API environment identifier), and `FLAGSMITH_API_TOKEN`. The optional `CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_API_TOKEN` refresh decision-model probes. `GOOGLE_CLOUD_PROJECT` configures the optional Vertex Gemini provider. [Backend setup](FLAGSMITH.md#rehearsal-backend)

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

### Install the agent skill

For a Claude Code project, install the skill from the repository root.

```sh
mkdir -p .claude/skills
cp -R skills/flagsmith-prove-it-works .claude/skills/
```

Set the Flagsmith CLI project, environment, and management credentials. Give
the agent the flag, warehouse, intended audience, and decision thresholds.
[Skill instructions](../skills/flagsmith-prove-it-works/SKILL.md)

### Connect the Shopfloor MCP server

```sh
python -m pip install mcp
codex mcp add shopfloor -- .venv/bin/python -m shopfloor.agent.mcp_server
```

Use the repository root and export the Flagsmith environment and project.
The server supports rehearsal, inventory, results, and planning. Apply
requires client form elicitation. The CLI has its own operator prompt.
[Agent providers and approval](AGENT.md)
