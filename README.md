# Shopfloor Lab

Rehearse Flagsmith promotions on calibrated synthetic shoppers before committing customer traffic.

| Track | What it proves | Proof link |
| --- | --- | --- |
| T1 · Experiment rehearsal | Experiment #956 kept control after the challenger reduced revenue and margin across 26,865 synthetic exposures. | [Results card](docs/demo/experiment-956-results.png) · [Reconciliation](docs/RECONCILIATION.md#experiment-956) |
| T2 · Shopfloor Agent | The agent rehearsed and ranked offers, then used a GitHub-approved plan to start Smoke experiment #1508. The margin guardrail cleared and revenue remained inconclusive. The owner completed the experiment with control at 1:37 PM PST. | [Live Smoke evidence](docs/evidence/t2-live-1508.md) |
| T3 · Flagsmith Retail Edition | A self-hosted retail workspace and console for promo assignments, scheduling, and emergency pause. GCP experiment #2 counted 2,259 control and 2,248 challenger synthetic exposures. Challenger lifts (95% intervals) were −3.07% revenue [−12.62%, +6.47%], −25.06% gross margin [−32.28%, −17.84%], and −1.23% visit rate [−5.76%, +3.30%]. A live Admin API pause suppressed the effective promo for all three staging probes and verified restoration. | [Live dashboard](http://136.87.173.89:8000/) · [Public console demo](http://136.87.173.89:8080/?demo=1) · [GCP results](retail/DEPLOY_GCP.md#experiment-2-results) · [Live kill-switch proof](retail/evidence/kill-switch-live.md) · [Setup](retail/README.md) · [Console screenshot](retail/console/shots/retail-console.png) |
| T4 · Flagsmith CLI skill | Smoke experiment #1500 rehearsed offline, refused a mutated approval payload, and completed the manifest-gated rollout and archive after 2,000 synthetic exposures. SDK reads verified the 100% winner allocation. | [Live manifest transcript and token totals](skills/flagsmith-prove-it-works/demo/transcript-v2.md) · [Prior token benchmark](skills/flagsmith-prove-it-works/demo/transcript.md) |

## Watch the demo

[Watch on YouTube](https://youtu.be/HmjLU9zRpmc) · [Play the 1.5× demo](docs/demo/shopfloor-demo.mp4) · [Play the 1× version](docs/demo/shopfloor-demo-1x.mp4) · [Chapter index](docs/demo/chapters.txt) · [Setup and offline replay](docs/SETUP.md)

**Story chapters**

- [00:00.000](docs/demo/shopfloor-demo.mp4#t=0.000) The weekly promo
- [00:16.422](docs/demo/shopfloor-demo.mp4#t=16.422) Rehearse the offer
- [00:50.622](docs/demo/shopfloor-demo.mp4#t=50.622) Find the next offer
- [01:38.333](docs/demo/shopfloor-demo.mp4#t=98.333) Hand off the workflow
- [02:06.600](docs/demo/shopfloor-demo.mp4#t=126.600) Run it in your own stores
- [02:28.200](docs/demo/shopfloor-demo.mp4#t=148.200) The next idea

**Jump to track**

- [00:16.422](docs/demo/shopfloor-demo.mp4#t=16.422) T1 · Experiment rehearsal
- [00:50.622](docs/demo/shopfloor-demo.mp4#t=50.622) T2 · Shopfloor Agent
- [02:06.600](docs/demo/shopfloor-demo.mp4#t=126.600) T3 · Flagsmith Retail Edition
- [01:38.333](docs/demo/shopfloor-demo.mp4#t=98.333) T4 · Agent Skill


![Flagsmith Results API for experiment 956. Control 13,440 and challenger 13,425 synthetic shoppers. Revenue fell 6.66%, margin fell 28.50%, and visits rose 1.36% with an interval spanning zero.](docs/demo/experiment-956-results.png)

The bundled browser replay uses local assignment. Its effect estimates are for
a separate offline cohort. The results card above shows the recorded Flagsmith run.

## What happened in #956

Flagsmith split synthetic shoppers between **Spend $50, save $10** and
**Second item half price**. The challenger missed a +3% revenue target and
breached the −1% margin guardrail. Completion returned challenger allocation
to 0% on the same `weekly_promo` flag. [Saved Flagsmith Results API response](runs/rehearsal-live-956/flagsmith.json)

The in-run Admin instrumentation check failed on configuration. Final
reconciliation matched the stored simulator exposure counts, means, and point
lifts to the Flagsmith warehouse. The synthetic A/A check #1026 had intervals
spanning zero on all three metrics. [Reconciliation](docs/RECONCILIATION.md)

The preregistration write-up is retrospective. The thresholds and 14-day horizon date to the first simulator commit. [Preregistration](docs/PREREGISTRATION.md)

## Agent and skill

The Shopfloor Agent ranks candidate offers, sizes qualified experiments, and
can propose a kill switch when margin breaches its guardrail. The CLI asks
the operator to enter the reviewed plan hash. Approvals expire after 30 minutes
and are single-use. [Agent operations](docs/AGENT.md)

The CLI skill binds draft creation, start, completion, and archival to an exact
manifest with the API origin, project, environment, experiment ID, and payload.
It creates flag options with their arm keys and checks SDK evaluation after
rollout. [Skill instructions](skills/flagsmith-prove-it-works/SKILL.md)

| Measured with `o200k_base` | Tokens |
| --- | ---: |
| Current `SKILL.md` | 788 |
| Recorded output blocks in the T4 transcript | 1,363 |
| Five Smoke reads with `--jq` | 197 |
| Same five Smoke reads with full `--json` | 2,025 |

The paired read-only Smoke GETs used **90.3% fewer output tokens** with
projection. Counts cover the named inputs and outputs. [Benchmark and commands](skills/flagsmith-prove-it-works/demo/transcript.md#read-only-token-benchmark)

## Simulator scope

- [Calibration](docs/CALIBRATION.md) uses historical basket, category, visit, and promotion aggregates. The [holdout](docs/HOLDOUT.md) basket p90 remains about 21% low.
- Cached [behaviour-model](docs/BEHAVIOUR.md) probabilities enter as relative shifts. The calibrated scenario zeroes modeled promotional visit shift.
- All 20 synthetic [robustness runs](docs/ROBUSTNESS.md) withheld a live recommendation. Customer response remains unmeasured.

## Data & licensing

- **dunnhumby The Complete Journey.** dunnhumby provides the dataset for research and education. The Kaggle mirror `frtgnn/dunnhumby-the-complete-journey` lists Open Database / Database Contents licensing. The repo ships only derived aggregates from this dataset. To reproduce calibration, download the raw data yourself into `data/raw/` and run `DUNNHUMBY_DIR=data/raw python calibrate/dunnhumby.py`. [dunnhumby Source Files](https://www.dunnhumby.com/source-files/) · [Kaggle mirror](https://www.kaggle.com/datasets/frtgnn/dunnhumby-the-complete-journey) · [Calibration instructions](docs/CALIBRATION.md)
- **Decision models.** Cloudflare Clef-flash outputs are cached in [`data/behaviour/`](data/behaviour/). Jev-Style 2B Decision v4 weights are published under Apache-2.0. [Jev-Style model card](https://huggingface.co/chaoliangUNSW/Jev-Style-2B-Decision-v4)
- **Shopfloor Lab code.** [MIT License](LICENSE).
