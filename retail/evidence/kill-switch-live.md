# Live retail kill switch · 2026-11-27 UTC

Performed on GCP VM `flagsmith-retail` against **store-staging**. The existing admin authenticated over VM loopback using `POST /api/v1/auth/login/`. Admin credentials and the SDK environment key stayed on the VM. The target was the base `promo_kill_switch` feature state, ID 3.

The run followed the console's authenticated request to `PUT /api/v1/environments/<staging-key>/featurestates/3/` with `{"enabled":true}`, then `{"enabled":false}`. Each write was bracketed by Admin GETs to check the prior value and verify the saved value. Restore ran in a cleanup block.

For every phase the run read `GET /api/v1/identities/?identifier=<probe>` over VM loopback using the SDK environment header. The client applies the retail rule that an enabled `promo_kill_switch` yields effective promo `none`. `weekly_promo` stayed enabled and retained its raw assignments during the pause, so the original assignments resumed once the switch was disengaged.

| VM step | UTC completion | Wall time |
| --- | --- | ---: |
| Admin login and staging target lookup | 2026-11-27T20:16:00.423+00:00 | 1.710 s |
| Baseline SDK assignments | 2026-11-27T20:16:12.398+00:00 | 11.974 s |
| Admin PUT and GET readback · engage | 2026-11-27T20:16:12.588+00:00 | 0.190 s |
| Paused SDK assignments | 2026-11-27T20:16:18.267+00:00 | 5.679 s |
| Admin PUT and GET readback · disengage | 2026-11-27T20:16:18.555+00:00 | 0.219 s |
| Restored SDK assignments | 2026-11-27T20:16:18.908+00:00 | 0.353 s |
| Total | 2026-11-27T20:16:18.909+00:00 | 20.195 s |

| Staging identity | Baseline effective promo | Paused effective promo | Restored effective promo |
| --- | --- | --- | --- |
| `retail-probe-west-supercenter-gold` | `control` | `none` | `control` |
| `retail-probe-east-neighborhood-none` | `control` | `none` | `control` |
| `retail-probe-central-express-gold` | `bogo_half` | `none` | `bogo_half` |

## VM transcript

```jsonl
{"utc": "2026-11-27T20:16:00.423+00:00", "step": "Admin login and staging target lookup", "seconds": 1.71, "environment": "store-staging", "state_id": 3, "enabled": false}
{"utc": "2026-11-27T20:16:12.398+00:00", "step": "Baseline SDK assignments", "seconds": 11.974, "attempt": 1, "identities": [{"identity": "retail-probe-west-supercenter-gold", "http": 200, "paused": false, "assignment": "control", "weekly_enabled": true, "effective": "control", "sdk_seconds": 6.76}, {"identity": "retail-probe-east-neighborhood-none", "http": 200, "paused": false, "assignment": "control", "weekly_enabled": true, "effective": "control", "sdk_seconds": 5.166}, {"identity": "retail-probe-central-express-gold", "http": 200, "paused": false, "assignment": "bogo_half", "weekly_enabled": true, "effective": "bogo_half", "sdk_seconds": 0.049}]}
{"utc": "2026-11-27T20:16:12.588+00:00", "step": "Admin PUT and GET readback", "seconds": 0.19, "http": 200, "enabled": true}
{"utc": "2026-11-27T20:16:18.267+00:00", "step": "Paused SDK assignments", "seconds": 5.679, "attempt": 1, "identities": [{"identity": "retail-probe-west-supercenter-gold", "http": 200, "paused": true, "assignment": "control", "weekly_enabled": true, "effective": "none", "sdk_seconds": 0.076}, {"identity": "retail-probe-east-neighborhood-none", "http": 200, "paused": true, "assignment": "control", "weekly_enabled": true, "effective": "none", "sdk_seconds": 0.066}, {"identity": "retail-probe-central-express-gold", "http": 200, "paused": true, "assignment": "bogo_half", "weekly_enabled": true, "effective": "none", "sdk_seconds": 5.537}]}
{"utc": "2026-11-27T20:16:18.555+00:00", "step": "Admin PUT and GET readback", "seconds": 0.219, "http": 200, "enabled": false}
{"utc": "2026-11-27T20:16:18.908+00:00", "step": "Restored SDK assignments", "seconds": 0.353, "attempt": 1, "identities": [{"identity": "retail-probe-west-supercenter-gold", "http": 200, "paused": false, "assignment": "control", "weekly_enabled": true, "effective": "control", "sdk_seconds": 0.068}, {"identity": "retail-probe-east-neighborhood-none", "http": 200, "paused": false, "assignment": "control", "weekly_enabled": true, "effective": "control", "sdk_seconds": 0.217}, {"identity": "retail-probe-central-express-gold", "http": 200, "paused": false, "assignment": "bogo_half", "weekly_enabled": true, "effective": "bogo_half", "sdk_seconds": 0.068}]}
{"utc": "2026-11-27T20:16:18.909+00:00", "step": "Total", "seconds": 20.195}
```
