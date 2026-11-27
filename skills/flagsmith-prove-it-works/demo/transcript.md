# Smoke demo transcript

| Measured with `o200k_base` | Tokens |
| --- | ---: |
| Current `SKILL.md` | 788 |
| Recorded output blocks in the T4 transcript | 1,363 |
| Five Smoke reads with `--jq` | 197 |
| Same five Smoke reads with full `--json` | 2,025 |

## Read-only token benchmark

Measured stdout from paired Flagsmith CLI GETs in Smoke on 2026-11-27 with
`tiktoken` 0.14.0 and `o200k_base`. Shaping reduced output by **90.3%**.
Each pair used the same endpoint and context. The historical transcript count
covers 38 visible stdout/stderr blocks, dedented and tokenized one block at a time.
Steps 8, 22, 23, and 36 have byte counts but no saved output text. The counts
exclude those outputs, command text, and agent or tool-envelope overhead.

| Smoke GET | Shaped | Full |
| --- | ---: | ---: |
| Environment | 16 | 159 |
| Experiment list | 37 | 853 |
| Experiment 1233 | 24 | 418 |
| Metric list | 79 | 398 |
| Allocation | 41 | 197 |

Run the following, then repeat each command with its `--jq` option and filter
removed. Pass each stdout string to `tiktoken.get_encoding("o200k_base").encode_ordinary`
and count the token IDs. For the skill, count the UTF-8 file contents directly.

```sh
export FLAGSMITH_API_KEY=dummy.injected FLAGSMITH_PROJECT=56693 FLAGSMITH_ENVIRONMENT=HxwrLNtE6oBEBqGbX4kqPG
flagsmith api "/api/v1/environments/$FLAGSMITH_ENVIRONMENT/" --no-input --json --jq '{id,name,project}'
flagsmith api "/api/v1/environments/$FLAGSMITH_ENVIRONMENT/experiments/" --no-input --json --jq '{next,results:[.results[]|{id,status,feature:.feature.name}]}'
flagsmith api "/api/v1/environments/$FLAGSMITH_ENVIRONMENT/experiments/1233/" --no-input --json --jq '{id,status,rollout_decision,rollout_variant}'
flagsmith api "/api/v1/environments/$FLAGSMITH_ENVIRONMENT/experiment-metrics/" --no-input --json --jq '{next,results:[.results[]|{id,name,event:.definition.event,aggregation,direction}]}'
flagsmith api "/api/v1/environments/$FLAGSMITH_ENVIRONMENT/featurestates/?feature=306856" --no-input --json --jq '{next,results:[.results[]|{id,enabled,multivariate_feature_state_values:[.multivariate_feature_state_values[]|{multivariate_feature_option,percentage_allocation}]}]}'
```

## Recorded #1233 lifecycle

The command log below records the original Smoke canary, including the
pre-manifest helper syntax and post-start key repair. The current skill
uses manifest approvals and sets the variant key during flag creation.

- **Experiment** 1233, project 56693, Smoke test environment 121297, warehouse 13281.
- **Decision** Ship the variant after 2,000 synthetic exposures (1,000 per arm), +5% revenue, unchanged margin and visits, and SRM p = 1.
- **Rollout** Completed with option 38025 at 100%. Verified allocation and SDK reads. Preserve the implicit control fallback for rollback.

The model emits one visit, one purchase and one margin event per identity. The variant receives
$105 of revenue and control $100. Both receive $30 of margin. This is an integration smoke test
with a known treatment effect. The optional Shopfloor rehearsal was skipped because its retail
promotion model does not represent this fixed banner cohort.

The feature definition is project-scoped and was created disabled with zero default variant
allocation. Experiment, traffic and rollout operations targeted only Smoke. The demo supplies
the two printed hashes explicitly. In normal use a human reviews each plan and types
`approve <hash>` before the agent issues the matching write.

The losing arm is the implicit control value. Record it as retired from exposure at 100% variant
allocation and keep it for rollback. Any later archival change requires its own approval.

## Commands

1. **0 bytes stdout**, 0 bytes stderr.

   ```sh
   export PATH=/workspace/tools/fsh/.local/bin:$PATH FLAGSMITH_API_KEY=dummy.injected FLAGSMITH_PROJECT=56693 FLAGSMITH_ENVIRONMENT=HxwrLNtE6oBEBqGbX4kqPG
   ```

2. **107 bytes stdout**, 0 bytes stderr.

   ```sh
   flagsmith config --no-input --json --jq '{project,environment}'
   ```

   ```text
   {"environment":{"source":"env","value":"HxwrLNtE6oBEBqGbX4kqPG"},"project":{"source":"env","value":56693}}
   ```

3. **142 bytes stdout**, 0 bytes stderr.

   ```sh
   flagsmith api /api/v1/environments/HxwrLNtE6oBEBqGbX4kqPG/experiments/ --no-input --json --jq '.results[:4]|map({id,name,status,warehouse,feature:.feature.name})'
   ```

   ```text
   [{"feature":"weekly_promo","id":911,"name":"Weekly promo: spend $50 save $10 vs second item half price","status":"running","warehouse":null}]
   ```

4. **2 bytes stdout**, 0 bytes stderr.

   ```sh
   flagsmith feature list --no-input --json --jq 'map(select(.name=="checkout_banner"))|length'
   ```

   ```text
   0
   ```

5. **89 bytes stdout**, 45 bytes stderr.

   ```sh
   flagsmith feature create checkout_banner --value none --variants '[{"key":"free_shipping_banner","value":"free_shipping_banner","weight":0}]' --no-input --json --jq '{id,name,type,multivariate_options}'
   ```

   ```text
   {"id":306856,"multivariate_options":null,"name":"checkout_banner","type":"multivariate"}
   ```

   ```text
   ✓ Created feature checkout_banner (306856)
   ```

6. **270 bytes stdout**, 0 bytes stderr.

   ```sh
   flagsmith api /api/v1/projects/56693/features/306856/mv-options/ --no-input --json --jq '.'
   ```

   CLI produced a null experiment arm key.

   ```text
   {"count":1,"next":null,"previous":null,"results":[{"boolean_value":null,"default_percentage_allocation":0,"feature":306856,"id":38025,"integer_value":null,"key":null,"string_value":"free_shipping_banner","type":"unicode","uuid":"0bb008cd-8795-4793-8eb1-b535c1e66c23"}]}
   ```

7. **171 bytes stdout**, 0 bytes stderr.

   ```sh
   flagsmith api /api/v1/environments/HxwrLNtE6oBEBqGbX4kqPG/warehouse-connections/13281/ --no-input --json --jq '{id,fields:keys}'
   ```

   ```text
   {"fields":["config","created_at","id","last_event_received_at","name","status","status_detail","total_events_received","unique_events_count","warehouse_type"],"id":13281}
   ```

8. **1,177 bytes stdout**, 0 bytes stderr.

   ```sh
   flagsmith api /api/v1/environments/HxwrLNtE6oBEBqGbX4kqPG/experiment-metrics/ --no-input --json --jq '.results[]|select(.id>=957 and .id<=959)'
   ```

   All three Smoke metrics reused.

9. **0 bytes stdout**, 0 bytes stderr.

   ```sh
   cat >/tmp/t4-create.json <<'EOF'
   {"feature":306856,"name":"Checkout banner Smoke","hypothesis":"Free shipping banner raises per-shopper revenue by at least 2% on fixed synthetic traffic. Require 2000 exposures, margin and visit lower CI bounds >= -1%, and SRM p >= 0.01.","metrics":[{"metric":957,"expected_direction":"increase"},{"metric":958,"expected_direction":"not_decrease"},{"metric":959,"expected_direction":"not_decrease"}],"experiment_rollout":{"enabled":true,"rollout_percentage":100,"feature_state_value":{"type":"string","value":"none"},"multivariate_feature_state_values":[{"multivariate_feature_option":38025,"percentage_allocation":50}]}}
   EOF
   ```

10. **31 bytes stdout**, 0 bytes stderr.

   ```sh
   skills/flagsmith-prove-it-works/scripts/fs_experiment.sh create /tmp/t4-create.json
   ```

   ```text
   {"id":1233,"status":"created"}
   ```

11. **0 bytes stdout**, 0 bytes stderr.

   ```sh
   cat >/tmp/t4-start.plan <<'EOF'
   Start experiment 1233 on https://api.flagsmith.com project 56693 Smoke HxwrLNtE6oBEBqGbX4kqPG
   checkout_banner: none vs free_shipping_banner (option 38025)
   Enroll 100% of Smoke traffic, 50/50 split, 2000 unique synthetic exposures
   Metrics: 957 revenue lower CI >= +2%, 958 margin and 959 visits lower CI >= -1%, SRM p >= 0.01
   Offline rehearsal skipped; complete only after a separate approval, rollback by disabling the flag
   EOF
   ```

12. **424 bytes stdout**, 0 bytes stderr.

   ```sh
   cat /tmp/t4-start.plan
   ```

   ```text
   Start experiment 1233 on https://api.flagsmith.com project 56693 Smoke HxwrLNtE6oBEBqGbX4kqPG
   checkout_banner: none vs free_shipping_banner (option 38025)
   Enroll 100% of Smoke traffic, 50/50 split, 2000 unique synthetic exposures
   Metrics: 957 revenue lower CI >= +2%, 958 margin and 959 visits lower CI >= -1%, SRM p >= 0.01
   Offline rehearsal skipped; complete only after a separate approval, rollback by disabling the flag
   ```

13. **0 bytes stdout**, 0 bytes stderr.

   ```sh
   hash=$(skills/flagsmith-prove-it-works/scripts/plan_hash.sh </tmp/t4-start.plan)
   ```

14. **65 bytes stdout**, 0 bytes stderr.

   ```sh
   printf '%s\n' "$hash"
   ```

   ```text
   0371bb7025d89a04da85345c53b91c7b74557bfdead21a048734ae218e860973
   ```

15. **31 bytes stdout**, 0 bytes stderr.

   ```sh
   skills/flagsmith-prove-it-works/scripts/fs_experiment.sh start 1233 /tmp/t4-start.plan "approve $hash"
   ```

   Demo only. A human normally types the exact approval string.

   ```text
   {"id":1233,"status":"running"}
   ```

16. **0 bytes stdout**, 111 bytes stderr.

   ```sh
   FLAGSMITH_ENVIRONMENT=HxwrLNtE6oBEBqGbX4kqPG .venv/bin/python skills/flagsmith-prove-it-works/demo/traffic.py 1233
   ```

   SDK precheck saw a missing arm key and stopped before sending events.

   ```text
   usage: traffic.py [-h] experiment
   traffic.py: error: SDK assignment did not match the running Smoke experiment
   ```

17. **42 bytes stdout**, 0 bytes stderr.

   ```sh
   flagsmith api /api/v1/projects/56693/features/306856/mv-options/38025/ -X PUT -F feature=306856 -f type=unicode -f key=free_shipping_banner -f string_value=free_shipping_banner -F default_percentage_allocation=0 --no-input --json --jq '{id,key}'
   ```

   PATCH returned 500. Full PUT set the zero-weight option key.

   ```text
   {"id":38025,"key":"free_shipping_banner"}
   ```

18. **0 bytes stdout**, 111 bytes stderr.

   ```sh
   FLAGSMITH_ENVIRONMENT=HxwrLNtE6oBEBqGbX4kqPG .venv/bin/python skills/flagsmith-prove-it-works/demo/traffic.py 1233
   ```

   Edge SDK cache still served the old key. Switched to the primary SDK host after a read-only comparison.

   ```text
   usage: traffic.py [-h] experiment
   traffic.py: error: SDK assignment did not match the running Smoke experiment
   ```

19. **240 bytes stdout**, 0 bytes stderr.

   ```sh
   FLAGSMITH_ENVIRONMENT=HxwrLNtE6oBEBqGbX4kqPG .venv/bin/python skills/flagsmith-prove-it-works/demo/traffic.py 1233
   ```

   Cohort was fully verified before its first event.

   ```text
   {"identities": 2000, "exposures": {"none": 1000, "free_shipping_banner": 1000}, "warehouse_arms": {"none": "control", "free_shipping_banner": "free_shipping_banner"}, "events": {"purchase": 2000, "gross_margin": 2000, "store_visit": 2000}}
   ```

20. **364 bytes stdout**, 0 bytes stderr.

   ```sh
   skills/flagsmith-prove-it-works/scripts/fs_preflight.sh 13281
   ```

   ```text
   {"apiUrl":{"source":"default","value":"https://api.flagsmith.com"},"environment":{"name":"Smoke test","source":"env","value":"HxwrLNtE6oBEBqGbX4kqPG"},"project":{"source":"env","value":56693}}
   {"id":121297,"name":"Smoke test","project":56693}
   {"id":13281,"last_event_received_at":"2026-11-27T09:25:12.090000+00:00","status":"created","total_events_received":6624}
   ```

21. **0 bytes stdout**, 77 bytes stderr.

   ```sh
   skills/flagsmith-prove-it-works/scripts/fs_experiment.sh results 1233 refresh
   ```

   POST accepted with an empty response. The helper now handles this CLI response.

   ```text
   Error: response is not JSON, cannot apply --jq: unexpected end of JSON input
   ```

22. **754 bytes stdout**, 0 bytes stderr.

   ```sh
   skills/flagsmith-prove-it-works/scripts/fs_experiment.sh results 1233 get
   ```

   First read captured a partial cohort during delivery.

23. **0 bytes stdout**, 337 bytes stderr.

   ```sh
   skills/flagsmith-prove-it-works/scripts/fs_experiment.sh results 1233 refresh
   ```

24. **0 bytes stdout**, 0 bytes stderr.

   ```sh
   skills/flagsmith-prove-it-works/scripts/fs_experiment.sh results 1233 get > /tmp/t4-result.json
   ```

25. **107 bytes stdout**, 0 bytes stderr.

   ```sh
   python3 skills/flagsmith-prove-it-works/scripts/decide.py --variant free_shipping_banner --primary 957 --mde .02 --guardrail 958:increase:.01 --guardrail 959:increase:.01 --min-exposures 2000 --srm-alpha .01 </tmp/t4-result.json
   ```

   ```text
   {"verdict":"hold","exposures":{"control":553,"free_shipping_banner":547},"reason":"insufficient exposure"}
   ```

26. **175 bytes stdout**, 0 bytes stderr.

   ```sh
   flagsmith flag get checkout_banner --no-input --json --jq '{enabled,value,variants,segment_overrides,identity_overrides}'
   ```

   ```text
   {"enabled":false,"identity_overrides":0,"segment_overrides":1,"value":"none","variants":[{"id":38025,"key":"free_shipping_banner","value":"free_shipping_banner","weight":0}]}
   ```

27. **89 bytes stdout**, 0 bytes stderr.

   ```sh
   flagsmith api '/api/v1/environments/HxwrLNtE6oBEBqGbX4kqPG/featurestates/?feature=306856' --no-input --json --jq '.results|map({id,feature,enabled,feature_segment,identity})'
   ```

   ```text
   [{"enabled":false,"feature":306856,"feature_segment":null,"id":1887234,"identity":null}]
   ```

28. **0 bytes stdout**, 0 bytes stderr.

   ```sh
   skills/flagsmith-prove-it-works/scripts/fs_experiment.sh results 1233 get > /tmp/t4-next.json
   ```

29. **107 bytes stdout**, 0 bytes stderr.

   ```sh
   python3 skills/flagsmith-prove-it-works/scripts/decide.py --variant free_shipping_banner --primary 957 --mde .02 --guardrail 958:increase:.01 --guardrail 959:increase:.01 --min-exposures 2000 --srm-alpha .01 </tmp/t4-next.json
   ```

   ```text
   {"verdict":"hold","exposures":{"control":553,"free_shipping_banner":547},"reason":"insufficient exposure"}
   ```

30. **45 bytes stdout**, 0 bytes stderr.

   ```sh
   npx --yes skills-ref validate skills/flagsmith-prove-it-works
   ```

   ```text
   Valid skill: skills/flagsmith-prove-it-works
   ```

31. **16 bytes stdout**, 0 bytes stderr.

   ```sh
   .venv/bin/python /workspace/tools/codex-home/skills/.system/skill-creator/scripts/quick_validate.py skills/flagsmith-prove-it-works
   ```

   ```text
   Skill is valid!
   ```

32. **48 bytes stdout**, 0 bytes stderr.

   ```sh
   flagsmith evaluate checkout_banner --identity t4-smoke-1233-0001 --no-input --json --jq '{enabled,value}'
   ```

   ```text
   {"enabled":true,"value":"free_shipping_banner"}
   ```

33. **0 bytes stdout**, 0 bytes stderr.

   ```sh
   sleep 15
   ```

34. **43 bytes stdout**, 0 bytes stderr.

   ```sh
   skills/flagsmith-prove-it-works/scripts/fs_experiment.sh results 1233 refresh
   ```

   ```text
   {"refresh":"empty response; poll results"}
   ```

35. **267 bytes stdout**, 0 bytes stderr.

   ```sh
   skills/flagsmith-prove-it-works/scripts/fs_experiment.sh results 1233 get > /tmp/t4-final.json && python3 skills/flagsmith-prove-it-works/scripts/decide.py --variant free_shipping_banner --primary 957 --mde .02 --guardrail 958:increase:.01 --guardrail 959:increase:.01 --min-exposures 2000 --srm-alpha .01 </tmp/t4-final.json
   ```

   ```text
   {"verdict":"ship_variant","exposures":{"control":1000,"free_shipping_banner":1000},"srm_p":1.0,"metrics":{"957":{"lift":0.05,"directional_bound":0.05,"pass":true},"958":{"lift":0,"directional_bound":0,"pass":true},"959":{"lift":0,"directional_bound":0,"pass":true}}}
   ```

36. **766 bytes stdout**, 0 bytes stderr.

   ```sh
   cat /tmp/t4-final.json
   ```

37. **267 bytes stdout**, 0 bytes stderr.

   ```sh
   python3 skills/flagsmith-prove-it-works/scripts/decide.py --variant free_shipping_banner --primary 957 --mde .02 --guardrail 958:increase:.01 --guardrail 959:increase:.01 --min-exposures 2000 --srm-alpha .01 </tmp/t4-final.json
   ```

   ```text
   {"verdict":"ship_variant","exposures":{"control":1000,"free_shipping_banner":1000},"srm_p":1.0,"metrics":{"957":{"lift":0.05,"directional_bound":0.05,"pass":true},"958":{"lift":0,"directional_bound":0,"pass":true},"959":{"lift":0,"directional_bound":0,"pass":true}}}
   ```

38. **0 bytes stdout**, 0 bytes stderr.

   ```sh
   cat >/tmp/t4-complete.json <<'EOF'
   {"rollout_decision":"variant","rollout_variant":38025}
   EOF
   ```

39. **0 bytes stdout**, 0 bytes stderr.

   ```sh
   cat >/tmp/t4-rollout.plan <<'EOF'
   Complete experiment 1233 on https://api.flagsmith.com project 56693 Smoke HxwrLNtE6oBEBqGbX4kqPG
   Ship checkout_banner free_shipping_banner (option 38025) to 100%; none becomes fallback
   +5% revenue, 0% margin and visits, 1000 exposures each, SRM p=1
   POST complete with {"rollout_decision":"variant","rollout_variant":38025}
   If rollback is needed, obtain a new approval to disable checkout_banner; retain the fallback
   EOF
   ```

40. **416 bytes stdout**, 0 bytes stderr.

   ```sh
   cat /tmp/t4-rollout.plan
   ```

   ```text
   Complete experiment 1233 on https://api.flagsmith.com project 56693 Smoke HxwrLNtE6oBEBqGbX4kqPG
   Ship checkout_banner free_shipping_banner (option 38025) to 100%; none becomes fallback
   +5% revenue, 0% margin and visits, 1000 exposures each, SRM p=1
   POST complete with {"rollout_decision":"variant","rollout_variant":38025}
   If rollback is needed, obtain a new approval to disable checkout_banner; retain the fallback
   ```

41. **65 bytes stdout**, 0 bytes stderr.

   ```sh
   skills/flagsmith-prove-it-works/scripts/plan_hash.sh </tmp/t4-rollout.plan
   ```

   ```text
   5bda1866dde875677e995ea4b283b3f7fd70cece6c11f6c9aca4b27f9366a4dd
   ```

42. **0 bytes stdout**, 29 bytes stderr.

   ```sh
   skills/flagsmith-prove-it-works/scripts/fs_experiment.sh complete 1233 /tmp/t4-complete.json /tmp/t4-rollout.plan "approve mismatched"
   ```

   Negative gate check. No API call.

   ```text
   Approval does not match plan
   ```

43. **59 bytes stdout**, 0 bytes stderr.

   ```sh
   flagsmith api /api/v1/environments/HxwrLNtE6oBEBqGbX4kqPG/experiments/1233/ --no-input --json --jq '{id,status,feature:.feature.name}'
   ```

   ```text
   {"feature":"checkout_banner","id":1233,"status":"running"}
   ```

44. **175 bytes stdout**, 0 bytes stderr.

   ```sh
   flagsmith flag get checkout_banner --no-input --json --jq '{enabled,value,variants,segment_overrides,identity_overrides}'
   ```

   ```text
   {"enabled":false,"identity_overrides":0,"segment_overrides":1,"value":"none","variants":[{"id":38025,"key":"free_shipping_banner","value":"free_shipping_banner","weight":0}]}
   ```

45. **86 bytes stdout**, 0 bytes stderr.

   ```sh
   skills/flagsmith-prove-it-works/scripts/fs_experiment.sh complete 1233 /tmp/t4-complete.json /tmp/t4-rollout.plan "approve 5bda1866dde875677e995ea4b283b3f7fd70cece6c11f6c9aca4b27f9366a4dd"
   ```

   Demo only. Normal use pauses for a human to type the separate rollout approval.

   ```text
   {"id":1233,"rollout_decision":"variant","rollout_variant":38025,"status":"completed"}
   ```

46. **176 bytes stdout**, 0 bytes stderr.

   ```sh
   flagsmith flag get checkout_banner --no-input --json --jq '{enabled,value,variants,segment_overrides,identity_overrides}'
   ```

   ```text
   {"enabled":true,"identity_overrides":0,"segment_overrides":0,"value":"none","variants":[{"id":38025,"key":"free_shipping_banner","value":"free_shipping_banner","weight":100}]}
   ```

47. **48 bytes stdout**, 0 bytes stderr.

   ```sh
   flagsmith evaluate checkout_banner --identity t4-smoke-1233-0000 --no-input --json --jq '{enabled,value}'
   ```

   ```text
   {"enabled":true,"value":"free_shipping_banner"}
   ```

48. **48 bytes stdout**, 0 bytes stderr.

   ```sh
   flagsmith evaluate checkout_banner --identity t4-smoke-1233-0001 --no-input --json --jq '{enabled,value}'
   ```

   ```text
   {"enabled":true,"value":"free_shipping_banner"}
   ```

49. **48 bytes stdout**, 0 bytes stderr.

   ```sh
   flagsmith evaluate checkout_banner --identity t4-post-rollout-new --no-input --json --jq '{enabled,value}'
   ```

   ```text
   {"enabled":true,"value":"free_shipping_banner"}
   ```

50. **121 bytes stdout**, 0 bytes stderr.

   ```sh
   .venv/bin/python -m pytest -q
   ```

   Regression suite passed.

   ```text
   ..............................................s.....                     [100%]
   51 passed, 1 skipped in 94.08s (0:01:34)
   ```
