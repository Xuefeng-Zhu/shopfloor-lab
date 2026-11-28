# Track 2 · Shopfloor Agent

Shopfloor Agent generates grocery promo challengers and rehearses each valid, distinct
offer offline with 15,000 synthetic shoppers over 14 days. It keeps the existing
spend-$50/save-$10 control, a revenue primary, and a 1% relative gross-margin
guardrail fixed across candidates. The goal guides challenger generation. The
CLI checks the schema and the common preregistration, then ranks by verdict,
guardrail clearance and expected directional primary lift. It saves one plan when the leading candidate earns **Run it live** or **Run it live (sized)**.

The default minimum detectable effect is 3%. When the lift reaches the MDE,
the margin interval clears tolerance, and only enrollment falls short,
**Run it live (sized)** includes required exposed shoppers and days in the
approval plan. Use `--mde 0.05` if a 5% effect is the experiment's target.

## Generate and review

Run from the repository root. Export the Flagsmith environment, project and
Admin API token before creating a plan so the approval is bound to the
intended destination. Load a configured local `.env` using the [setup instructions](SETUP.md).

```sh
.venv/bin/python -m shopfloor agent \
  --goal "raise net revenue per shopper without dropping gross margin more than 1%" \
  --model vertex-gemini --candidates 4
```

Choose a provider with `--model` or `SHOPFLOOR_LLM`. Use
`provider:model-name` to override a provider's model.

| Provider | Configuration |
| --- | --- |
| `vertex-gemini` | Google Application Default Credentials and `google-genai`. Uses the required `GOOGLE_CLOUD_PROJECT`, the global location, and `VERTEX_GEMINI_MODEL` (default `gemini-4-carbon`). |
| `openai-compatible` | `OPENAI_BASE_URL` (including the API prefix, typically `/v1`), `OPENAI_API_KEY`, and optionally `OPENAI_MODEL`. |
| `stub` | Deterministic JSON offers without a provider request. |

Copy the exact approval command from the selected plan after reviewing its
offer, metrics and destination. The command uses
`python -m shopfloor agent approve PLAN_ID --apply`. Type the reviewed SHA-256 at
the prompt. For a recorded demo, `--demo-approver /path/to/operator-file` reads the
hash from a separate file supplied by the operator. Omitting `--apply` previews
the saved plan.
Approval is single-use and expires 30 minutes after proposal.

Creating an experiment provisions a dedicated multivariate flag with the
approved offers and creates an inactive 50/50 experiment using the Shopfloor
Flagsmith metric IDs. Adding `--start` when reviewing a create-only plan
prints a replacement plan and a new approval command. Review and approve
that hash to create and start the experiment. A client must evaluate the
new flag to enroll shoppers. For a measured Shopfloor rehearsal, save the
plan's rehearsal config, replace `flag_key` with the feature name from the
apply output, and use the matching behaviour model path relative to the
saved YAML.

## Watch results and manage rollout

```sh
.venv/bin/python -m shopfloor agent watch --experiment ID
```

Watch reads the latest available results. Add `--refresh` to request asynchronous warehouse processing.
If results are pending, rerun watch after processing. If the directional
gross-margin confidence bound falls below the allowed loss, watch proposes
turning on `promo_kill_switch`. The operator reviews and applies that plan.
Shopfloor's Flagsmith rehearsal checks this switch at enrollment and during
simulation. Other flag consumers need their own switch integration.

Use `propose_plan` to stage these actions through MCP or Python.

| Action | Parameters |
| --- | --- |
| `create_experiment` | `config` (rehearsal object), `goal`, optional `start` boolean |
| `set_promo_config` | `config` (legacy `control` and `bogo_half` promo flag config) |
| `kill_switch_on` / `kill_switch_off` | Optional `experiment_id` for context |
| `ship_winner` | `experiment_id`, `winner` (`control` or `variant`), `variant_id` for a variant win |
| `archive_variant` | `experiment_id`, `loser` (`control` or `variant`) |

Shipping a winner proposes a separate archive plan. Archive retires the
losing arm from traffic by assigning the full allocation to the shipped arm,
preserving the variant record and its experiment history.

## MCP and audit trail

[.mcp.json](../.mcp.json) configures the stdio server for Claude Code.
For Codex, add the server from the repository root, using absolute paths if
you launch Codex from elsewhere.

```sh
codex mcp add shopfloor -- .venv/bin/python -m shopfloor.agent.mcp_server
```

Launch with the same Flagsmith environment variables as the CLI. MCP tools
can browse flags, read results, rehearse and propose plans.
`approve_and_apply` requires the displayed hash and a human-entered copy
through MCP form elicitation. If the client lacks elicitation support, use
the terminal approval command.

Plans and approval receipts are appended to `runs/agent/plans.jsonl`.
Each tool call records its timestamp, actor, arguments and result summary
in `runs/agent/audit.jsonl`. A confirmed approval is consumed before the
first HTTP operation. If Flagsmith fails partway through, inspect the
remote state before preparing a new plan. A failed request can leave a
new flag or an inactive experiment behind.

The [Vertex smoke run](../runs/agent/demo-run.txt) screened four candidates
and stopped at the approval gate. The selected offer, Spend $75, save $12,
returned **Run it live (sized)** with +6.40% revenue lift and a +6.23% margin
CI lower bound. The plan calls for 114,304 exposed shoppers and 126 days at
the rehearsal's enrollment pace.

## Recorded Smoke #1508

The warehouse readout cleared the margin guardrail and left the revenue
effect inconclusive. The owner completed Smoke #1508 with control at
**1:37 PM PST on 2026-11-27**. [Recorded Flagsmith results and approval timeline](evidence/t2-live-1508.md)

## Track 2 Smoke runner

Export the Smoke Flagsmith Admin credentials and server-side SDK key before
running these commands. Proposal generation also needs the Vertex environment.
Use the same GitHub approval issue throughout. Set `GITHUB_TOKEN` if the issue
requires authentication to read.

```sh
.venv/bin/python -m scripts.t2_live_run --repo OWNER/REPO --issue NUMBER --stage propose
.venv/bin/python -m scripts.t2_live_run --repo OWNER/REPO --issue NUMBER --stage apply --plan CREATE_PLAN_ID
.venv/bin/python -m scripts.t2_live_run --repo OWNER/REPO --issue NUMBER --stage kill --plan KILL_PLAN_ID
```

Post the printed `approve HASH_PREFIX` command on the issue after reviewing
each plan. Apply and kill each check the issue once and return exit code 3
with `not yet approved` when the approval is missing. Rerun the same command
after approval. Apply starts the experiment, sends Smoke traffic, and refreshes
the margin results. Run kill only if apply prints a kill-switch plan. Kill
disables enrollment, verifies five SDK identities, and completes with control.

Track 2 plans have a six-hour approval window from proposal. Other plans keep
the 30-minute default. You can start at apply using a saved, unused Track 2
create-and-start plan from an earlier invocation. `--plan` accepts a full
plan ID or a unique ID or SHA-256 prefix of at least eight characters.
The staged commands share `runs/agent/t2-state.json` and append to the same
timestamped Markdown timeline. Omit `--stage` and `--plan` to run the original
flow, which polls for both approvals. Add `--dry-run` to simulate the flow
offline with automatic fake approvals.
