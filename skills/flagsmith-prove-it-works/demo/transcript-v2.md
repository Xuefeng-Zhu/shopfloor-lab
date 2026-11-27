# Smoke proof · experiment #1500 · 2026-11-27 UTC

| Measured with `o200k_base` | Tokens |
| --- | ---: |
| `SKILL.md` | 788 |
| Command stdout | 5,163 |
| Command stderr | 291 |
| All command output | 5,454 |
| **Skill plus all command output** | **6,242** |

Counted each raw stdout and stderr stream separately across 51 recorded commands, including refusals, errors, and diagnostic reads, with tiktoken 0.14.0. The scope is the proof commands below. It excludes command text, runner formatting and wrapper tracebacks caused by failed commands, separate pytest runs, and assistant or tool metadata. Recorded command durations sum to **57.75 s**, excluding waits between commands.

## Run and decision

- Target was Flagsmith Cloud project 56693, Smoke test environment 121297, with workspace-injected management auth and a server-side SDK key read from `.env.smoke`. Feature 307759 was created disabled at project scope. Enrollment, rollout and archive targeted Smoke.
- The offline rehearsal used the offers and behavior model from `examples/weekly_promo.yaml`, with the flag and challenger renamed for this run. It returned **Don't bother** on the modeled offer, with −10.45% revenue and −31.21% margin lift. Frank's approval covered the fixed-effect Smoke integration canary, which continued on a synthetic cohort with $100 control revenue, $105 treatment revenue, $30 margin, and one visit per identity.
- Before exposure the draft specified a 50/50 split across 100% of Smoke traffic, at least 2,000 exposed identities, revenue lower bound of +2%, margin and visit lower bounds of −1%, and sample-ratio p ≥ 0.01. The draft response reported `warehouse: null` despite the request naming warehouse 13281. The subsequent environment results contained the exact 972 control and 1,028 treatment exposures sent by the traffic generator and all three metrics. `decide.py` returned `ship_variant` with SRM p = 0.210498 and the planted +5% revenue lift.
- Demo mode passed each printed SHA-256 into its matching apply command under the run authorization. Normal use requires the operator to independently review each plan and type `approve HASH`. Gate 1 started enrollment, gate 2 completed the rollout, and gate 3 recorded the losing arm's retirement through a published feature version. The control fallback and experiment history are available for a separately approved rollback.
- Before gate 2, changing the approved payload to a control rollout caused a hash refusal before a write or a consumption marker. Live readback confirmed the experiment was still running and base treatment allocation was 0%. Restoring the original bytes let the same approval complete the variant rollout.
- After gate 2 the Admin API showed 100% and the remote SDK returned the winner for prior control, prior treatment, and a new identity. Local SDK evaluation initially returned the control fallback for two probes. Gate 3's first legacy PATCH was rejected because Smoke uses v2 versioning. The helper gained a version-aware route, the run applied a fresh manifest, and the published version and 100% allocation read back successfully. Both remote and local SDK evaluation then returned the winner for all three probes. [Flagsmith version create serializer](https://github.com/Flagsmith/flagsmith/blob/main/api/features/versioning/serializers.py)

## Recorded commands

The run set `FLAGSMITH_API_URL=https://api.flagsmith.com`, `FLAGSMITH_PROJECT=56693`, `FLAGSMITH_ENVIRONMENT=HxwrLNtE6oBEBqGbX4kqPG`, `FLAGSMITH_API_KEY=dummy.injected`, and a private temporary `FLAGSMITH_PLANS_DIR`. Temporary JSON payloads are reproduced inside their printed manifests. `decide.py` read the preceding projected results JSON from stdin. The temporary SDK probes used the Python Flagsmith client with the server key from `.env.smoke`: local evaluation during enrollment, fresh remote clients for the rollout checks, and fresh local and remote clients for the comparison. Commands ran from the repository root.

### 1. 13.936 s · exit 0

```sh
.venv/bin/python -m shopfloor rehearse --backend offline --config /tmp/shopfloor-proof-v2/rehearsal.yaml --out /tmp/shopfloor-proof-v2/rehearsal.md
```

stdout

```text
# Experiment rehearsal · loyalty_banner_v2

**Don't bother** — The primary interval is entirely in the unfavorable direction.

offline · 30,000 generated shoppers · 14 days · seed 7 · cloudflare:clef-flash

- control — Spend $50, save $10
- loyalty_banner — 2nd item half price

## Instrumentation

**skipped**
Offline assignment sends no Flagsmith requests.

## Sample-ratio mismatch

50/50 split · control 13,338, loyalty_banner 13,527 · pass, p=0.2489

## Power plan

Relative MDE 3.00% · alpha 0.05 · target power 80.0%
Require 51,354 exposed shoppers per arm (102,708 total) and 56 days at the simulated enrollment pace in independent 14-day cohorts.

## Expected effects · 95% confidence intervals

- purchase/sum (increase) — 41.515 → 37.176 per shopper, lift -10.45% [-14.56%, -6.35%]
- gross_margin/sum (increase, tolerance 1.00%) — 12.157 → 8.362 per shopper, lift -31.21% [-34.86%, -27.56%]
- store_visit/occurrence (increase) — 0.623 → 0.614 per shopper, lift -1.53% [-3.39%, +0.34%]

### multibuy_lovers

control 7,153, loyalty_banner 7,218

- purchase/sum (increase) — 41.491 → 36.919 per shopper, lift -11.02% [-16.65%, -5.40%]
- gross_margin/sum (increase, tolerance 1.00%) — 12.204 → 8.281 per shopper, lift -32.14% [-37.13%, -27.15%]
- store_visit/occurrence (increase) — 0.623 → 0.613 per shopper, lift -1.61% [-4.16%, +0.94%]

### large_households

control 2,038, loyalty_banner 1,935

- purchase/sum (increase) — 48.814 → 46.242 per shopper, lift -5.27% [-16.10%, +5.56%]
- gross_margin/sum (increase, tolerance 1.00%) — 14.175 → 10.115 per shopper, lift -28.64% [-38.15%, -19.13%]
- store_visit/occurrence (increase) — 0.622 → 0.611 per shopper, lift -1.74% [-6.60%, +3.13%]

Reports written to /tmp/shopfloor-proof-v2/rehearsal.md and /tmp/shopfloor-proof-v2/rehearsal.json
```

### 2. 1.155 s · exit 0

```sh
skills/flagsmith-prove-it-works/scripts/fs_preflight.sh 13281
```

stdout

```text
{"apiUrl":{"source":"env","value":"https://api.flagsmith.com"},"environment":{"source":"env","value":"HxwrLNtE6oBEBqGbX4kqPG"},"project":{"source":"env","value":56693}}
{"id":121297,"name":"Smoke test","project":56693}
{"id":13281,"last_event_received_at":"2026-11-27T09:25:12.747000+00:00","status":"created","total_events_received":10224}
```

### 3. 0.325 s · exit 0

```sh
flagsmith feature list --no-input --json --jq 'map(select(.name=="loyalty_banner_v2"))|length'
```

stdout

```text
0
```

### 4. 0.282 s · exit 0

```sh
flagsmith api /api/v1/environments/HxwrLNtE6oBEBqGbX4kqPG/experiments/ --no-input --json --jq '{next,results:[.results[]|{id,status,feature:.feature.name}]}'
```

stdout

```text
{"next":null,"results":[{"feature":"checkout_banner","id":1233,"status":"completed"},{"feature":"weekly_promo","id":911,"status":"running"}]}
```

### 5. 0.595 s · exit 0

```sh
flagsmith api /api/v1/environments/HxwrLNtE6oBEBqGbX4kqPG/experiment-metrics/ --no-input --json --jq '{next,results:[.results[]|select(.id>=957 and .id<=959)|{id,event:.definition.event,aggregation,direction}]}'
```

stdout

```text
{"next":null,"results":[{"aggregation":"sum","direction":"up","event":"purchase","id":957},{"aggregation":"sum","direction":"up","event":"gross_margin","id":958},{"aggregation":"occurrence","direction":"up","event":"store_visit","id":959}]}
```

### 6. 0.108 s · exit 0

```sh
skills/flagsmith-prove-it-works/scripts/fs_experiment.sh plan create-feature --payload /tmp/shopfloor-proof-v2/create-feature.json
```

stdout

```text
{"api_origin":"https://api.flagsmith.com","created_at":"2026-11-27T20:15:17.464084+00:00","environment":"HxwrLNtE6oBEBqGbX4kqPG","experiment_id":null,"operation":"create-feature","payload":{"default_enabled":false,"initial_value":"none","name":"loyalty_banner_v2","type":"MULTIVARIATE"},"project":56693}
SHA-256 20491ef69da8395debb74e101c52cf0875bf3064cf7a16814d17e7fe259edd6b
```

### 7. 1.062 s · exit 0

```sh
skills/flagsmith-prove-it-works/scripts/fs_experiment.sh apply 20491ef69da8395debb74e101c52cf0875bf3064cf7a16814d17e7fe259edd6b
```

stdout

```text
{"id":307759,"name":"loyalty_banner_v2","type":"MULTIVARIATE"}
```

### 8. 0.049 s · exit 0

```sh
skills/flagsmith-prove-it-works/scripts/fs_experiment.sh plan create-variant --payload /tmp/shopfloor-proof-v2/create-variant.json
```

stdout

```text
{"api_origin":"https://api.flagsmith.com","created_at":"2026-11-27T20:15:18.577855+00:00","environment":"HxwrLNtE6oBEBqGbX4kqPG","experiment_id":null,"operation":"create-variant","payload":{"default_percentage_allocation":0,"feature":307759,"key":"loyalty_banner","string_value":"loyalty_banner","type":"unicode"},"project":56693}
SHA-256 029392212c043ab4ba77e24b71909aed30e44dca718f0ec9160eb72d174c407e
```

### 9. 0.853 s · exit 0

```sh
skills/flagsmith-prove-it-works/scripts/fs_experiment.sh apply 029392212c043ab4ba77e24b71909aed30e44dca718f0ec9160eb72d174c407e
```

stdout

```text
{"id":38388,"key":"loyalty_banner"}
```

### 10. 0.246 s · exit 0

```sh
flagsmith api /api/v1/projects/56693/features/307759/mv-options/ --no-input --json --jq '{next,results:[.results[]|{id,key,string_value,default_percentage_allocation}]}'
```

stdout

```text
{"next":null,"results":[{"default_percentage_allocation":0,"id":38388,"key":"loyalty_banner","string_value":"loyalty_banner"}]}
```

### 11. 0.927 s · exit 0

```sh
flagsmith flag get loyalty_banner_v2 --no-input --json --jq '{enabled,value,variants,segment_overrides,identity_overrides}'
```

stdout

```text
{"enabled":false,"identity_overrides":0,"segment_overrides":0,"value":"none","variants":[{"id":38388,"key":"loyalty_banner","value":"loyalty_banner","weight":0}]}
```

### 12. 0.053 s · exit 0

```sh
skills/flagsmith-prove-it-works/scripts/fs_experiment.sh plan create --payload /tmp/shopfloor-proof-v2/create.json
```

stdout

```text
{"api_origin":"https://api.flagsmith.com","created_at":"2026-11-27T20:15:20.656652+00:00","environment":"HxwrLNtE6oBEBqGbX4kqPG","experiment_id":null,"operation":"create","payload":{"experiment_rollout":{"enabled":true,"feature_state_value":{"type":"string","value":"none"},"multivariate_feature_state_values":[{"multivariate_feature_option":38388,"percentage_allocation":50}],"rollout_percentage":100},"feature":307759,"hypothesis":"Synthetic canary: revenue lower CI >= +2%, margin and visit lower CIs >= -1%, SRM p >= 0.01. Analyze after 2000 unique exposures, one outcome per metric per identity.","metrics":[{"expected_direction":"increase","metric":957},{"expected_direction":"not_decrease","metric":958},{"expected_direction":"not_decrease","metric":959}],"name":"Loyalty banner v2 Smoke","warehouse":13281},"project":56693}
SHA-256 21bd8f49fb8a3c9cafbf25991ceec0d4282bbb2bb84dcc4663ac689bf3642fe2
```

### 13. 1.076 s · exit 0

```sh
skills/flagsmith-prove-it-works/scripts/fs_experiment.sh apply 21bd8f49fb8a3c9cafbf25991ceec0d4282bbb2bb84dcc4663ac689bf3642fe2
```

stdout

```text
{"id":1500,"status":"created"}
```

### 14. 0.315 s · exit 0

```sh
flagsmith api /api/v1/environments/HxwrLNtE6oBEBqGbX4kqPG/experiments/1500/ --no-input --json --jq '{id,status,warehouse,feature:.feature.name,metrics:[.metrics[]|{metric,expected_direction}],rollout:.experiment_rollout}'
```

stdout

```text
{"feature":"loyalty_banner_v2","id":1500,"metrics":[{"expected_direction":"increase","metric":957},{"expected_direction":"not_decrease","metric":958},{"expected_direction":"not_decrease","metric":959}],"rollout":{"audience":{"match":"any","segments":[]},"enabled":true,"feature_state_value":{"type":"string","value":"none"},"multivariate_feature_state_values":[{"multivariate_feature_option":38388,"percentage_allocation":50}],"rollout_percentage":100},"status":"created","warehouse":null}
```

### 15. 0.053 s · exit 0

```sh
skills/flagsmith-prove-it-works/scripts/fs_experiment.sh plan start --experiment-id 1500
```

stdout

```text
{"api_origin":"https://api.flagsmith.com","created_at":"2026-11-27T20:15:22.099983+00:00","environment":"HxwrLNtE6oBEBqGbX4kqPG","experiment_id":1500,"operation":"start","payload":null,"project":56693}
SHA-256 1b6061a71341cceef355a3ffe60113a74065174380d7b7d600b16e365cce1569
```

### 16. 0.772 s · exit 0

```sh
skills/flagsmith-prove-it-works/scripts/fs_experiment.sh apply 1b6061a71341cceef355a3ffe60113a74065174380d7b7d600b16e365cce1569
```

stdout

```text
{"id":1500,"status":"running"}
```

### 17. 8.111 s · exit 0

```sh
.venv/bin/python skills/flagsmith-prove-it-works/demo/traffic.py 1500 --flag loyalty_banner_v2 --variant loyalty_banner
```

stdout

```text
{"identities": 2000, "exposures": {"none": 972, "loyalty_banner": 1028}, "warehouse_arms": {"none": "control", "loyalty_banner": "loyalty_banner"}, "events": {"purchase": 2000, "gross_margin": 2000, "store_visit": 2000}}
```

### 18. 0.275 s · exit 0

```sh
skills/flagsmith-prove-it-works/scripts/fs_experiment.sh results 1500 refresh
```

stdout

```text
{"refresh":"empty response; poll results"}
```

### 19. 0.270 s · exit 0

```sh
skills/flagsmith-prove-it-works/scripts/fs_experiment.sh results 1500 get
```

stdout

```text
{"results":{"as_of":"2026-11-27T20:16:12.727548Z","is_final":false,"last_error_at":null,"payload":{"exposures_timeseries":{"points":[{"new_identities":{"control":972,"loyalty_banner":1028}}]},"metrics":[{"inference":{"loyalty_banner":{"ci_high":0.05,"ci_low":0.05,"lift":0.05}},"metric_id":957,"variants":{"control":{"n":972,"sum":97200},"loyalty_banner":{"n":1028,"sum":107940}}},{"inference":{"loyalty_banner":{"ci_high":0,"ci_low":0,"lift":0}},"metric_id":958,"variants":{"control":{"n":972,"sum":29160},"loyalty_banner":{"n":1028,"sum":30840}}},{"inference":{"loyalty_banner":{"ci_high":0,"ci_low":0,"lift":0}},"metric_id":959,"variants":{"control":{"n":972,"sum":972},"loyalty_banner":{"n":1028,"sum":1028}}}]}}}
```

### 20. 0.161 s · exit 0

```sh
.venv/bin/python skills/flagsmith-prove-it-works/scripts/decide.py --variant loyalty_banner --primary 957 --mde .02 --guardrail 958:increase:.01 --guardrail 959:increase:.01 --min-exposures 2000 --srm-alpha .01
```

stdout

```text
{"verdict":"ship_variant","exposures":{"control":972,"loyalty_banner":1028},"srm_p":0.210498,"metrics":{"957":{"lift":0.05,"directional_bound":0.05,"pass":true},"958":{"lift":0,"directional_bound":0,"pass":true},"959":{"lift":0,"directional_bound":0,"pass":true}}}
```

### 21. 0.784 s · exit 0

```sh
.venv/bin/python /tmp/shopfloor-proof-v2/sdk.py before
```

stdout

```text
{"control": "t4-smoke-1500-0000", "loyalty_banner": "t4-smoke-1500-0005"}
```

### 22. 0.323 s · exit 0

```sh
flagsmith api /api/v1/environments/HxwrLNtE6oBEBqGbX4kqPG/experiments/1500/ --no-input --json --jq '{id,status,rollout_decision,rollout_variant,feature:.feature.name}'
```

stdout

```text
{"feature":"loyalty_banner_v2","id":1500,"rollout_decision":null,"rollout_variant":null,"status":"running"}
```

### 23. 0.071 s · exit 0

```sh
skills/flagsmith-prove-it-works/scripts/fs_experiment.sh plan complete --experiment-id 1500 --payload /tmp/shopfloor-proof-v2/complete.json
```

stdout

```text
{"api_origin":"https://api.flagsmith.com","created_at":"2026-11-27T20:16:46.164885+00:00","environment":"HxwrLNtE6oBEBqGbX4kqPG","experiment_id":1500,"operation":"complete","payload":{"rollout_decision":"variant","rollout_variant":38388},"project":56693}
SHA-256 99eb9c19f15d37632246d2223f2fd67e86bc4c69ed41b195a1114637642e7878
```

### 24. 0.056 s · exit 0

```sh
.venv/bin/python -c 'import json,sys; from pathlib import Path; p=Path(sys.argv[1]); doc=json.loads(p.read_bytes()); doc["payload"]={"rollout_decision":"control"}; p.write_text(json.dumps(doc,sort_keys=True,separators=(",",":")))' /tmp/shopfloor-proof-v2/plans/99eb9c19f15d37632246d2223f2fd67e86bc4c69ed41b195a1114637642e7878.json
```

### 25. 0.058 s · exit 1

```sh
skills/flagsmith-prove-it-works/scripts/fs_experiment.sh apply 99eb9c19f15d37632246d2223f2fd67e86bc4c69ed41b195a1114637642e7878
```

stderr

```text
Approval does not match manifest bytes.
```

### 26. 0.285 s · exit 0

```sh
flagsmith api /api/v1/environments/HxwrLNtE6oBEBqGbX4kqPG/experiments/1500/ --no-input --json --jq '{id,status,rollout_decision,rollout_variant,feature:.feature.name}'
```

stdout

```text
{"feature":"loyalty_banner_v2","id":1500,"rollout_decision":null,"rollout_variant":null,"status":"running"}
```

### 27. 0.908 s · exit 0

```sh
flagsmith flag get loyalty_banner_v2 --no-input --json --jq '{enabled,value,variants,segment_overrides,identity_overrides}'
```

stdout

```text
{"enabled":false,"identity_overrides":0,"segment_overrides":1,"value":"none","variants":[{"id":38388,"key":"loyalty_banner","value":"loyalty_banner","weight":0}]}
```

### 28. 1.788 s · exit 0

```sh
skills/flagsmith-prove-it-works/scripts/fs_experiment.sh apply 99eb9c19f15d37632246d2223f2fd67e86bc4c69ed41b195a1114637642e7878
```

stdout

```text
{"id":1500,"rollout_decision":"variant","rollout_variant":38388,"status":"completed"}
```

### 29. 0.273 s · exit 0

```sh
flagsmith api /api/v1/environments/HxwrLNtE6oBEBqGbX4kqPG/experiments/1500/ --no-input --json --jq '{id,status,rollout_decision,rollout_variant,feature:.feature.name}'
```

stdout

```text
{"feature":"loyalty_banner_v2","id":1500,"rollout_decision":"variant","rollout_variant":38388,"status":"completed"}
```

### 30. 0.842 s · exit 0

```sh
flagsmith flag get loyalty_banner_v2 --no-input --json --jq '{enabled,value,variants,segment_overrides,identity_overrides}'
```

stdout

```text
{"enabled":true,"identity_overrides":0,"segment_overrides":0,"value":"none","variants":[{"id":38388,"key":"loyalty_banner","value":"loyalty_banner","weight":100}]}
```

### 31. 0.650 s · exit 1

```sh
.venv/bin/python /tmp/shopfloor-proof-v2/sdk.py after
```

stderr

```text
Traceback (most recent call last):
  File "/tmp/shopfloor-proof-v2/sdk.py", line 31, in <module>
    assert value.enabled and value.value==variant
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
AssertionError
```

### 32. 0.642 s · exit 1

```sh
.venv/bin/python /tmp/shopfloor-proof-v2/sdk.py after
```

stderr

```text
Traceback (most recent call last):
  File "/tmp/shopfloor-proof-v2/sdk.py", line 31, in <module>
    assert value.enabled and value.value==variant
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
AssertionError
```

### 33. 2.097 s · exit 0

```sh
.venv/bin/python /tmp/shopfloor-proof-v2/compare-sdk.py
```

stdout

```text
{"host": "https://api.flagsmith.com/api/v1/", "local": true, "prior": "control", "identity": "t4-smoke-1500-0000", "enabled": true, "value": "none", "variant": "control"}
{"host": "https://api.flagsmith.com/api/v1/", "local": true, "prior": "loyalty_banner", "identity": "t4-smoke-1500-0005", "enabled": true, "value": "loyalty_banner", "variant": "loyalty_banner"}
{"host": "https://api.flagsmith.com/api/v1/", "local": true, "prior": "new", "identity": "t4-smoke-1500-post-rollout-new", "enabled": true, "value": "none", "variant": "control"}
{"host": "https://api.flagsmith.com/api/v1/", "local": false, "prior": "control", "identity": "t4-smoke-1500-0000", "enabled": true, "value": "loyalty_banner", "variant": "loyalty_banner"}
{"host": "https://api.flagsmith.com/api/v1/", "local": false, "prior": "loyalty_banner", "identity": "t4-smoke-1500-0005", "enabled": true, "value": "loyalty_banner", "variant": "loyalty_banner"}
{"host": "https://api.flagsmith.com/api/v1/", "local": false, "prior": "new", "identity": "t4-smoke-1500-post-rollout-new", "enabled": true, "value": "loyalty_banner", "variant": "loyalty_banner"}
{"host": "https://edge.api.flagsmith.com/api/v1/", "local": false, "prior": "control", "identity": "t4-smoke-1500-0000", "enabled": true, "value": "loyalty_banner", "variant": "loyalty_banner"}
{"host": "https://edge.api.flagsmith.com/api/v1/", "local": false, "prior": "loyalty_banner", "identity": "t4-smoke-1500-0005", "enabled": true, "value": "loyalty_banner", "variant": "loyalty_banner"}
{"host": "https://edge.api.flagsmith.com/api/v1/", "local": false, "prior": "new", "identity": "t4-smoke-1500-post-rollout-new", "enabled": true, "value": "loyalty_banner", "variant": "loyalty_banner"}
```

### 34. 1.529 s · exit 0

```sh
.venv/bin/python /tmp/shopfloor-proof-v2/sdk.py after
```

stdout

```text
{"prior": "control", "identity": "t4-smoke-1500-0000", "enabled": true, "value": "loyalty_banner"}
{"prior": "loyalty_banner", "identity": "t4-smoke-1500-0005", "enabled": true, "value": "loyalty_banner"}
{"prior": "new", "identity": "t4-smoke-1500-post-rollout-new", "enabled": true, "value": "loyalty_banner"}
```

### 35. 0.427 s · exit 0

```sh
flagsmith api '/api/v1/environments/HxwrLNtE6oBEBqGbX4kqPG/featurestates/?feature=307759' --no-input --json --jq '{next,results:[.results[]|{id,identity,feature_segment,multivariate_feature_state_values:[.multivariate_feature_state_values[]|{multivariate_feature_option,percentage_allocation}]}]}'
```

stdout

```text
{"next":null,"results":[{"feature_segment":null,"id":1893722,"identity":null,"multivariate_feature_state_values":[{"multivariate_feature_option":38388,"percentage_allocation":100}]}]}
```

### 36. 0.081 s · exit 0

```sh
skills/flagsmith-prove-it-works/scripts/fs_experiment.sh plan archive --experiment-id 1500 --payload /tmp/shopfloor-proof-v2/archive.json
```

stdout

```text
{"api_origin":"https://api.flagsmith.com","created_at":"2026-11-27T20:17:17.972728+00:00","environment":"HxwrLNtE6oBEBqGbX4kqPG","experiment_id":1500,"operation":"archive","payload":{"multivariate_feature_state_values":[{"multivariate_feature_option":38388,"percentage_allocation":100}]},"project":56693}
SHA-256 8287151481ef0896dcaf30ecbeec2bde090030cf987feb18c1493f3ba85064d7
```

### 37. 2.169 s · exit 1

```sh
skills/flagsmith-prove-it-works/scripts/fs_experiment.sh apply 8287151481ef0896dcaf30ecbeec2bde090030cf987feb18c1493f3ba85064d7
```

stderr

```text
{"detail":"This environment uses v2 feature versioning. Use the environment feature version endpoint instead."}
Error: PATCH https://api.flagsmith.com/api/v1/features/featurestates/1893722/ returned 400 Bad Request
Think this shouldn't happen? Tell us: https://github.com/Flagsmith/flagsmith-cli/issues/new
Command '['flagsmith', 'api', '/api/v1/features/featurestates/1893722/', '-X', 'PATCH', '--api-url', 'https://api.flagsmith.com', '--project', '56693', '--environment', 'HxwrLNtE6oBEBqGbX4kqPG', '--no-input', '--json', '--jq', '{id,enabled}', '--input', '-']' returned non-zero exit status 1.
```

### 38. 0.751 s · exit 0

```sh
flagsmith api /api/v1/environments/HxwrLNtE6oBEBqGbX4kqPG/ --no-input --json --jq '{id,project,use_v2_feature_versioning}'
```

stdout

```text
{"id":121297,"project":56693,"use_v2_feature_versioning":true}
```

### 39. 0.443 s · exit 0

```sh
flagsmith api '/api/v1/environments/HxwrLNtE6oBEBqGbX4kqPG/featurestates/?feature=307759' --no-input --json --jq '{results:[.results[]|{id,enabled,feature_state_value,feature_segment,multivariate_feature_state_values}]}'
```

stdout

```text
{"results":[{"enabled":true,"feature_segment":null,"feature_state_value":"none","id":1893722,"multivariate_feature_state_values":[{"id":392995,"multivariate_feature_option":38388,"percentage_allocation":100}]}]}
```

### 40. 0.421 s · exit 0

```sh
flagsmith api '/api/v1/environments/121297/features/307759/versions/?is_live=true' --no-input --json --jq '{next,results:[.results[]|{uuid,is_live,description,published}]}'
```

stdout

```text
{"next":null,"results":[{"description":null,"is_live":true,"published":true,"uuid":"45c98897-d4cb-4046-9563-9111237bf29f"},{"description":null,"is_live":true,"published":true,"uuid":"ce5dae0b-626b-4a49-98ef-992edecf0f56"},{"description":null,"is_live":true,"published":true,"uuid":"6713cb96-e7c8-49c3-9e66-2771c9f74b2a"},{"description":null,"is_live":true,"published":true,"uuid":"f2cdaf4a-99e9-4804-b188-3a9f14d2e303"},{"description":null,"is_live":true,"published":true,"uuid":"975081d8-1b63-40aa-b4d8-18820078c1eb"}]}
```

### 41. 0.248 s · exit 1

```sh
flagsmith api /api/v1/environments/121297/features/307759/versions/45c98897-d4cb-4046-9563-9111237bf29f/featurestates/ --no-input --json --jq '{next,results:[.results[]|{id,enabled,feature_state_value,feature_segment,multivariate_feature_state_values}]}'
```

stderr

```text
Error: expected an object but got: array ([{"change_request":null," ...])
```

### 42. 0.284 s · exit 0

```sh
flagsmith api /api/v1/environments/121297/features/307759/versions/45c98897-d4cb-4046-9563-9111237bf29f/featurestates/ --no-input --json --jq '[.[]|{id,enabled,feature_state_value,feature_segment,multivariate_feature_state_values}]'
```

stdout

```text
[{"enabled":true,"feature_segment":null,"feature_state_value":{"boolean_value":null,"integer_value":null,"string_value":"none","type":"unicode"},"id":1893722,"multivariate_feature_state_values":[{"id":392995,"multivariate_feature_option":38388,"percentage_allocation":100}]}]
```

### 43. 0.482 s · exit 0

```sh
flagsmith api '/api/v1/environments/121297/features/307759/versions/?is_live=true' --no-input --json --jq '{results:[.results[]|{uuid,is_live}]}'
```

stdout

```text
{"results":[{"is_live":true,"uuid":"45c98897-d4cb-4046-9563-9111237bf29f"},{"is_live":true,"uuid":"ce5dae0b-626b-4a49-98ef-992edecf0f56"},{"is_live":true,"uuid":"6713cb96-e7c8-49c3-9e66-2771c9f74b2a"},{"is_live":true,"uuid":"f2cdaf4a-99e9-4804-b188-3a9f14d2e303"},{"is_live":true,"uuid":"975081d8-1b63-40aa-b4d8-18820078c1eb"}]}
```

### 44. 0.303 s · exit 0

```sh
flagsmith api /api/v1/environments/121297/features/307759/versions/45c98897-d4cb-4046-9563-9111237bf29f/featurestates/ --no-input --json --jq '[.[]|select(.feature_segment==null and .identity==null)|{enabled,feature_state_value,multivariate_feature_state_values:[.multivariate_feature_state_values[]|{multivariate_feature_option,percentage_allocation}]}]'
```

stdout

```text
[{"enabled":true,"feature_state_value":{"boolean_value":null,"integer_value":null,"string_value":"none","type":"unicode"},"multivariate_feature_state_values":[{"multivariate_feature_option":38388,"percentage_allocation":100}]}]
```

### 45. 0.054 s · exit 0

```sh
skills/flagsmith-prove-it-works/scripts/fs_experiment.sh plan archive --experiment-id 1500 --payload /tmp/shopfloor-proof-v2/archive-v2.json
```

stdout

```text
{"api_origin":"https://api.flagsmith.com","created_at":"2026-11-27T20:18:26.651368+00:00","environment":"HxwrLNtE6oBEBqGbX4kqPG","experiment_id":1500,"operation":"archive","payload":{"description":"Archive losing experiment arm #1500","feature_states_to_update":[{"enabled":true,"feature_state_value":{"boolean_value":null,"integer_value":null,"string_value":"none","type":"unicode"},"multivariate_feature_state_values":[{"multivariate_feature_option":38388,"percentage_allocation":100}]}],"publish_immediately":true},"project":56693}
SHA-256 1d3b2b180b48ddf2c4279766897e7478efeb685154a348e582f5a8db034b044e
```

### 46. 2.210 s · exit 0

```sh
skills/flagsmith-prove-it-works/scripts/fs_experiment.sh apply 1d3b2b180b48ddf2c4279766897e7478efeb685154a348e582f5a8db034b044e
```

stdout

```text
{"description":"Archive losing experiment arm #1500","is_live":true,"published":true,"uuid":"f2b3f22a-9cdb-49f7-8ce4-7eaec327dc85"}
```

### 47. 0.278 s · exit 0

```sh
flagsmith api '/api/v1/environments/121297/features/307759/versions/?is_live=true' --no-input --json --jq '{results:[.results[]|{uuid,is_live,description}]}'
```

stdout

```text
{"results":[{"description":"Archive losing experiment arm #1500","is_live":true,"uuid":"f2b3f22a-9cdb-49f7-8ce4-7eaec327dc85"},{"description":null,"is_live":true,"uuid":"45c98897-d4cb-4046-9563-9111237bf29f"},{"description":null,"is_live":true,"uuid":"ce5dae0b-626b-4a49-98ef-992edecf0f56"},{"description":null,"is_live":true,"uuid":"6713cb96-e7c8-49c3-9e66-2771c9f74b2a"},{"description":null,"is_live":true,"uuid":"f2cdaf4a-99e9-4804-b188-3a9f14d2e303"},{"description":null,"is_live":true,"uuid":"975081d8-1b63-40aa-b4d8-18820078c1eb"}]}
```

### 48. 0.315 s · exit 0

```sh
flagsmith api /api/v1/environments/HxwrLNtE6oBEBqGbX4kqPG/experiments/1500/ --no-input --json --jq '{id,status,rollout_decision,rollout_variant}'
```

stdout

```text
{"id":1500,"rollout_decision":"variant","rollout_variant":38388,"status":"completed"}
```

### 49. 1.023 s · exit 0

```sh
flagsmith flag get loyalty_banner_v2 --no-input --json --jq '{enabled,value,variants,segment_overrides,identity_overrides}'
```

stdout

```text
{"enabled":true,"identity_overrides":0,"segment_overrides":0,"value":"none","variants":[{"id":38388,"key":"loyalty_banner","value":"loyalty_banner","weight":100}]}
```

### 50. 5.215 s · exit 0

```sh
.venv/bin/python /tmp/shopfloor-proof-v2/sdk.py after
```

stdout

```text
{"prior": "control", "identity": "t4-smoke-1500-0000", "enabled": true, "value": "loyalty_banner"}
{"prior": "loyalty_banner", "identity": "t4-smoke-1500-0005", "enabled": true, "value": "loyalty_banner"}
{"prior": "new", "identity": "t4-smoke-1500-post-rollout-new", "enabled": true, "value": "loyalty_banner"}
```

### 51. 2.113 s · exit 0

```sh
.venv/bin/python /tmp/shopfloor-proof-v2/compare-sdk.py
```

stdout

```text
{"host": "https://api.flagsmith.com/api/v1/", "local": true, "prior": "control", "identity": "t4-smoke-1500-0000", "enabled": true, "value": "loyalty_banner", "variant": "loyalty_banner"}
{"host": "https://api.flagsmith.com/api/v1/", "local": true, "prior": "loyalty_banner", "identity": "t4-smoke-1500-0005", "enabled": true, "value": "loyalty_banner", "variant": "loyalty_banner"}
{"host": "https://api.flagsmith.com/api/v1/", "local": true, "prior": "new", "identity": "t4-smoke-1500-post-rollout-new", "enabled": true, "value": "loyalty_banner", "variant": "loyalty_banner"}
{"host": "https://api.flagsmith.com/api/v1/", "local": false, "prior": "control", "identity": "t4-smoke-1500-0000", "enabled": true, "value": "loyalty_banner", "variant": "loyalty_banner"}
{"host": "https://api.flagsmith.com/api/v1/", "local": false, "prior": "loyalty_banner", "identity": "t4-smoke-1500-0005", "enabled": true, "value": "loyalty_banner", "variant": "loyalty_banner"}
{"host": "https://api.flagsmith.com/api/v1/", "local": false, "prior": "new", "identity": "t4-smoke-1500-post-rollout-new", "enabled": true, "value": "loyalty_banner", "variant": "loyalty_banner"}
{"host": "https://edge.api.flagsmith.com/api/v1/", "local": false, "prior": "control", "identity": "t4-smoke-1500-0000", "enabled": true, "value": "loyalty_banner", "variant": "loyalty_banner"}
{"host": "https://edge.api.flagsmith.com/api/v1/", "local": false, "prior": "loyalty_banner", "identity": "t4-smoke-1500-0005", "enabled": true, "value": "loyalty_banner", "variant": "loyalty_banner"}
{"host": "https://edge.api.flagsmith.com/api/v1/", "local": false, "prior": "new", "identity": "t4-smoke-1500-post-rollout-new", "enabled": true, "value": "loyalty_banner", "variant": "loyalty_banner"}
```
