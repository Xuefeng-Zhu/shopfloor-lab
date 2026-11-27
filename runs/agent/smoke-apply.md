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

## Approval, readback, and cleanup

The CLI tests cover stdin and operator-file approval against an HTTP fixture.
The live Smoke run is pending the operator-supplied approval file.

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
