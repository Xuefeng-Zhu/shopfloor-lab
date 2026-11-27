# Local and Flagsmith reconciliation

Means are per exposed shopper, with zero for no qualifying event. Visit occurrence is a proportion. Lift and interval endpoint differences are in percentage points (pp). Local intervals are two-sided 95% Welch intervals on the mean difference scaled by the absolute control mean. Flagsmith intervals are the API's reported endpoints. Pearson SRM uses the exposure counts on each side independently and alpha 0.05.

Reproduce from the stored snapshots with `python -m scripts.reconcile --weekly-snapshot runs/rehearsal-live-956/flagsmith.json`.

## Experiment 956

Arm order is control, bogo_half. Flagsmith snapshot as of 2026-11-27T06:25:34.566396Z (final=true).

| Quantity | Local | Flagsmith | Flagsmith − local |
| --- | ---: | ---: | ---: |
| Exposures | 13,440 / 13,425 | 13,440 / 13,425 | +0 / +0 |
| 50/50 SRM p (Pearson) | 0.927082 | 0.927082 | 0.000000 |
| SRM p (API field) | — | — | — |
| purchase metric n | 13,440 / 13,425 | 13,440 / 13,425 | +0 / +0 |
| purchase mean | 41.127770 / 38.390033 | 41.127770 / 38.390033 | 0.000000 / 0.000000 |
| purchase lift and CI | -6.657% [-10.883, -2.430] | -6.657% [-10.732, -2.581] | +0.000pp [+0.151, -0.151] |
| gross_margin metric n | 13,440 / 13,425 | 13,440 / 13,425 | +0 / +0 |
| gross_margin mean | 12.048661 / 8.614538 | 12.048661 / 8.614538 | 0.000000 / 0.000000 |
| gross_margin lift and CI | -28.502% [-32.244, -24.760] | -28.502% [-31.550, -25.454] | +0.000pp [+0.694, -0.694] |
| store_visit metric n | 13,440 / 13,425 | 13,440 / 13,425 | +0 / +0 |
| store_visit mean | 0.614360 / 0.622719 | 0.614360 / 0.622719 | 0.000000 / 0.000000 |
| store_visit lift and CI | +1.361% [-0.530, +3.252] | +1.361% [-0.543, +3.264] | +0.000pp [-0.013, +0.013] |

The Development A/A used the Flagsmith rehearsal backend with 30,000 generated shoppers, 14 simulated days and seed 11. The 50/50 flag served the same `spend50_save10` offer in both arms. Local instrumentation passed, and the experiment completed with control. The first enrollment attempt saw no active rollout in the SDK and sent zero events. A rollout readiness check preceded the recorded cohort. The pre-completion snapshot undercounted outcome sums despite matching exposure counts. The final snapshot below matches the local means and point lifts.

## Experiment 1026

Arm order is a (Flagsmith control), b. Flagsmith snapshot as of 2026-11-27T06:52:45.461724Z (final=true).

| Quantity | Local | Flagsmith | Flagsmith − local |
| --- | ---: | ---: | ---: |
| Exposures | 13,566 / 13,334 | 13,566 / 13,334 | +0 / +0 |
| 50/50 SRM p (Pearson) | 0.157207 | 0.157207 | 0.000000 |
| SRM p (API field) | — | — | — |
| purchase metric n | 13,566 / 13,334 | 13,566 / 13,334 | +0 / +0 |
| purchase mean | 44.360327 / 43.783972 | 44.360327 / 43.783972 | 0.000000 / 0.000000 |
| purchase lift and CI | -1.299% [-5.553, +2.954] | -1.299% [-5.525, +2.926] | +0.000pp [+0.028, -0.028] |
| gross_margin metric n | 13,566 / 13,334 | 13,566 / 13,334 | +0 / +0 |
| gross_margin mean | 12.976459 / 12.788062 | 12.976459 / 12.788062 | 0.000000 / 0.000000 |
| gross_margin lift and CI | -1.452% [-5.696, +2.793] | -1.452% [-5.665, +2.762] | +0.000pp [+0.031, -0.031] |
| store_visit metric n | 13,566 / 13,334 | 13,566 / 13,334 | +0 / +0 |
| store_visit mean | 0.635928 / 0.633193 | 0.635928 / 0.633193 | 0.000000 / 0.000000 |
| store_visit lift and CI | -0.430% [-2.240, +1.380] | -0.430% [-2.236, +1.376] | +0.000pp [+0.004, -0.004] |

Experiment 956's original instrumentation check failed because its process lacked the required Admin API environment or token setting. The reconciliation compares the stored local report with the API readout and preserves that original instrumentation result.
