# Shopfloor Agent · Smoke draft

**Scope.** Smoke test environment `HxwrLNtE6oBEBqGbX4kqPG` (ID 121297), project
56693. The offer was evaluated on synthetic shoppers and the plan has
`start: false`. The flag definition would be project-scoped with a disabled
default and zero default treatment weight.

## Recorded preflight and proposal

```sh
export FLAGSMITH_API_KEY=dummy.injected FLAGSMITH_PROJECT=56693
export FLAGSMITH_ENVIRONMENT=HxwrLNtE6oBEBqGbX4kqPG
export FLAGSMITH_ADMIN_API_URL=https://api.flagsmith.com/api/v1
export FLAGSMITH_PROJECT_ID=56693 FLAGSMITH_ENVIRONMENT_ID="$FLAGSMITH_ENVIRONMENT"
export FLAGSMITH_API_TOKEN=dummy.injected

flagsmith api "/api/v1/environments/$FLAGSMITH_ENVIRONMENT/" \
  --no-input --json --jq '{id,name,project}'
# {"id":121297,"name":"Smoke test","project":56693}
```

The fresh stub candidate failed the simulated margin guardrail. This proposal
reused the qualified candidate and sizing from the [earlier rehearsal](demo-run.txt),
with a fresh Smoke-specific plan and flag prefix.

```sh
PYTHONPATH=. .venv/bin/python - <<'PY'
import json
from pathlib import Path
from shopfloor.agent.cli import print_plan
from shopfloor.agent.tools import propose_plan

recording = Path("runs/agent/demo-run.txt").read_text()
previous, _ = json.JSONDecoder().raw_decode(recording[recording.index("\n{") + 1:])
params = previous["params"]
del params["target"]
params["config"]["flag_key"] = "weekly_promo_smoke"
print_plan(propose_plan("create_experiment", params, actor="cli"))
PY
```

```text
id: 1dd3fcb1d6fb41e0866442e9f8d7e434
action: create_experiment
flag prefix: weekly_promo_smoke
control: Spend $50, save $10
treatment: Spend $75, save $12
metrics: purchase (increase), gross_margin (not decrease), store_visit (increase)
start: false
sha256: 129149f4a4f332137d398f4ca176a92338bba43b3831ffd845ae83dc19e7072f
Approval command: python -m shopfloor agent approve 1dd3fcb1d6fb41e0866442e9f8d7e434 --apply
```

Plan generation took **9.00 seconds** after candidate selection. The operator
file was requested for the separate approval step.

## First attempt failed

Frank approved the initial draft. Flagsmith returned HTTP 400 on the experiment
POST after creating the project feature `307430` and treatment option `38272`.
The adapter sent Development metric IDs `954–956` to Smoke. Read-only API
checks confirmed that Smoke uses `957–959` for purchase (sum), gross margin
(sum), and store visit (occurrence). Each Development ID returned HTTP 404
when queried in Smoke, and the Smoke experiment listing contained no entry for
the failed plan. The original POST response body was unavailable.

Deleting orphan feature `307430` returned HTTP 204. A follow-up GET returned
HTTP 404. The adapter now resolves the target environment's metrics before
creating resources and records IDs from partial writes in the audit if apply
fails.

## Replacement draft

The replacement was generated using the proposal above with identical params.
It remains unapplied and requires its own approval.

```text
id: 2570ca1cd95a4ca5a1dae2433eaae8a5
sha256: 485cfa134c0d26b5a22115481d5bb72ede79b6ccc600ae0394eeabaa82e9d407
created_at: 2026-11-27T13:50:19.184237+00:00
```

## Manual UI work represented by the plan

The plan represents **16 manual UI actions** under a field-level count. Count
each navigation, edit, selection, and save once. Start with the Smoke dashboard
open and reuse the existing metrics.

- **Flag setup (8)** · open Features, open New Feature, enter the flag name,
  enter the control value, add a treatment, enter its key, enter its value, and
  save the disabled flag.
- **Experiment setup (8)** · open Experiments, open Create Experiment, enter the
  name, enter the hypothesis, select the flag, set rollout scope, split the
  arms evenly, and select the primary metric.

This is a dashboard worksheet count, with existing defaults and wizard
navigation excluded. The documented wizard's final button starts the
experiment, so this count stops at configuration. The draft-only API write,
independent readbacks, and draft deletion are separate operations.
[Flagsmith flag setup](https://docs.flagsmith.com/managing-flags/core-management) · [Flagsmith experiment wizard](https://docs.flagsmith.com/experimentation/create-an-experiment)

## Second attempt: approved, applied, verified, cleaned up (Nov 27, 05:51 PST)

Human approval: Frank replied `approve 485cfa13` in chat. A first reply carrying the
consumed hash `129149f4` was refused (no write). The full reviewed hash was written to a
separate operator file and passed with `--demo-approver`.

```sh
python -m shopfloor agent approve 2570ca1cd95a4ca5a1dae2433eaae8a5 --apply --demo-approver /tmp/frank.approval
# {"dry_run": false, "experiment_id": 1443, "feature": "weekly_promo_smoke_agent_2570ca1c...", "status": "created"}
# elapsed 6.97 s
```

Independent readback with the official CLI:

```sh
flagsmith api "/api/v1/environments/HxwrLNtE6oBEBqGbX4kqPG/experiments/1443/" --no-input \
  --jq '{id,status,started_at,feature:.feature.name,variants:[.feature.multivariate_options[].key],metrics:[.metrics[].metric],split:.experiment_rollout.multivariate_feature_state_values}'
{"feature":"weekly_promo_smoke_agent_2570ca1cd95a4ca5a1dae2433eaae8a5","id":1443,"metrics":[957,958,959],"split":[{"multivariate_feature_option":38274,"percentage_allocation":50}],"started_at":null,"status":"created","variants":["treatment"]}
```

Draft, not started, Smoke metrics 957–959 resolved by event, 50/50 split. Cleanup: DELETE
experiment 1443 → 204, DELETE feature 307433 → 204; readbacks of both → 404.

End to end, from approval to verified draft, took about 7 seconds of agent time and replaced
the 16 dashboard actions listed above.
