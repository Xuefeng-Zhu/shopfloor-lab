# Flagsmith CLI v2 and experimentation

Set the context explicitly and inspect `flagsmith config --no-input --json --jq
'{apiUrl,project,environment}'`. The environment variable `FLAGSMITH_ENVIRONMENT`
is the client key, while a server SDK key belongs in `FLAGSMITH_ENVIRONMENT_KEY`.
Management auth uses `FLAGSMITH_API_KEY`. Use injected or environment-managed
credentials and keep all server and management keys out of artifacts.

## Endpoints

Paths below are relative to `/api/v1/environments/$FLAGSMITH_ENVIRONMENT/`
unless otherwise stated. For requests use
`flagsmith api PATH -X METHOD --input BODY --no-input --json --jq FILTER`.
Omit `--input` for bodiless requests.

| Method and path | Use and projection |
| --- | --- |
| GET `warehouse-connections/ID/` | `{id,status,last_event_received_at,total_events_received}`. Smoke reports `created` even with recent accepted events. |
| GET `experiments/` | `{next,results:[.results[] | {id,status,feature:.feature.name}]}` |
| GET `experiment-metrics/` | `{next,results:[.results[] | {id,name,event:.definition.event,aggregation,direction}]}` |
| POST `experiment-metrics/` | Use `{name,definition:{event,version:1},aggregation,direction}`. Project `{id,name}`. |
| POST `experiments/` | See the draft payload below. |
| GET `experiments/ID/` | Verify `id,status,feature,metrics,experiment_rollout,rollout_decision,rollout_variant` with field projections. |
| POST `experiments/ID/start/` | Bodiless. Project `{id,status}`. |
| POST `experiments/ID/results/refresh/` | Request asynchronous refresh. Respect cooldown and inspect current status on error. |
| GET `experiments/ID/results/` | Use the helper's projection. |
| POST `experiments/ID/complete/` | Use `{"rollout_decision":"variant","rollout_variant":OPTION_ID}` or `{"rollout_decision":"control"}`. |

Create a disabled project-scoped flag with a `create-feature` approval.

```json
{"name":"checkout_banner","type":"MULTIVARIATE","initial_value":"none","default_enabled":false}
```

Use its returned ID as `feature` in a separately approved `create-variant` plan.
The dedicated `mv-options/` POST accepts the key at option creation. The nested
feature creation serializer treats the option key as read-only.

```json
{"feature":123,"type":"unicode","string_value":"free_shipping_banner","key":"free_shipping_banner","default_percentage_allocation":0}
```

Read `/api/v1/projects/PROJECT/features/FEATURE/mv-options/` and verify the
key, value, and weight. Read allocation with `flagsmith flag get FLAG --no-input
--json --jq '{enabled,value,variants,segment_overrides,identity_overrides}'`.

For `archive`, pass the experiment ID and a payload with
`multivariate_feature_state_values` in legacy environments. List each current base environment option
in state order with `multivariate_feature_option` and `percentage_allocation`.
Use 100 for the shipped option if a variant won and 0 for every other option.
The helper verifies the completed decision, options, and base environment state
before applying those exact allocations.

If the environment returns `use_v2_feature_versioning: true`, read the latest live
version at `/api/v1/environments/ENVIRONMENT_ID/features/FEATURE_ID/versions/?is_live=true`.
Read its typed base state from `versions/VERSION_UUID/featurestates/` under the
same feature. Plan the full version creation body with
`description` set to `Archive losing experiment arm #EXPERIMENT_ID`,
`publish_immediately: true`, and one `feature_states_to_update` item containing the
current `enabled`, the typed `feature_state_value`, and the target allocations.
The helper rechecks the base state and binds the entire published version body
to the approval hash. After applying, verify publication, allocation and SDK reads.

Example draft body. Project only `{id,status}` from create.

```json
{
  "feature": 123,
  "name": "Checkout banner",
  "hypothesis": "Increase revenue by at least 2% without more than 1% margin loss",
  "metrics": [
    {"metric": 957, "expected_direction": "increase"},
    {"metric": 958, "expected_direction": "not_decrease"}
  ],
  "experiment_rollout": {
    "enabled": true,
    "rollout_percentage": 10,
    "feature_state_value": {"type": "string", "value": "none"},
    "multivariate_feature_state_values": [
      {"multivariate_feature_option": 456, "percentage_allocation": 50}
    ]
  }
}
```

## Results and thresholds

- `as_of` is the warehouse snapshot time. `last_error_at` at or after it means
  hold. `is_final` indicates a final result after completion.
- `exposures_timeseries.points[].new_identities` provides deduplicated identities
  by SDK arm key. The default control arm key is `control`.
- `metrics[].variants[arm].n` is the analysis cohort and may include zero outcomes.
  `sum` is the summed outcome for sum metrics or converted identities for occurrence
  metrics. Neither field gives raw event counts for arbitrary aggregations.
- `metrics[].inference[variant]` contains relative `lift`, `ci_low` and `ci_high`.
  The directional lower bound is `ci_low` for increases or `-ci_high` for decreases.
  Require it to meet the primary MDE and each negative guardrail tolerance.
- For a 50/50 split, the helper computes a one-degree-of-freedom Pearson SRM
  test from both exposure counts and holds below the alpha cutoff.
- Example arguments are `--variant free_shipping_banner --primary 957 --mde .02
  --guardrail 958:increase:.01 --guardrail 959:increase:.01 --min-exposures 2000
  --srm-alpha .01`. Set thresholds and the analysis horizon before starting.
  A hold calls for review. It does not automatically choose a winner.
