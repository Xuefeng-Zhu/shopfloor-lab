---
name: flagsmith-prove-it-works
description: Set up a Flagsmith A/B experiment, optionally rehearse it offline in Shopfloor, check live instrumentation and preregistered thresholds, and roll out a winner with human approval. Use when asked to prove a feature flag change works before shipping it to everyone.
---

## Prove it works

Requires Flagsmith CLI v2, Python 3, management credentials, and an experiment
warehouse. Offline rehearsal requires Shopfloor. Resolve script paths relative to this skill. Read [the API reference](references/REFERENCE.md)
when building payloads or interpreting results. Use `--no-input --json --jq FILTER` on
every Flagsmith invocation. Ask for a filter-specific projection, including on retries.
Prefer reads, and keep credentials and raw response bodies out of the conversation.

0. **Preflight.** Set `FLAGSMITH_PROJECT` and `FLAGSMITH_ENVIRONMENT` to the project ID
   and client-side key. Use `scripts/fs_preflight.sh WAREHOUSE_ID`. Verify the host,
   project, environment name and warehouse connection against the intended target.
   Confirm recent ingestion or independently verify warehouse readiness before start.
   Treat an unknown target as production. Gate every production write, including
   setup, warehouse refresh, archive and rollback. A project-wide feature or
   variant mutation can affect production even when the CLI targets staging.

1. **Inventory.** Inspect the flag, default state, variant IDs and keys, overrides,
   and experiments using the reference filters. Follow pagination. Check for a
   running or paused experiment on the feature. Resume a matching workflow from
   its known state or stop if another experiment owns the flag.

2. **Set up the flag.** Reuse an exact match. Otherwise use `flagsmith feature create`
   with a control value and zero-weight variant. Verify the variant's experiment key.
   Keep the experiment flag disabled by default. Record the existing environment
   state and any segment or identity overrides for rollout verification and rollback.

3. **Set up metrics.** Reuse exact matches by event, aggregation and direction.
   Create missing metrics with the API. Verify the app emits comparable events
   for both arms. Choose a primary, guardrails and any secondary metrics.

4. **Draft the experiment.** Specify a hypothesis, primary MDE, guardrail
   tolerances, SRM cutoff, exposure target, decision time and audience. Record
   these before exposure. Use a 50/50 split inside the chosen rollout percentage.
   Create or reuse a matching unstarted experiment with `fs_experiment.sh create BODY`.
   Verify the returned ID and read the experiment back before requesting approval.

5. **Optionally rehearse.** If Shopfloor is available and the experiment can be
   represented by its model, create a matching YAML and run
   `python -m shopfloor rehearse --backend offline --config PLAN.yaml --out REPORT.md`.
   Read the verdict. On “Don't bother”, stop before starting unless the human
   explicitly overrides that finding. Record a skip and its reason.

6. **Get human approval to start.** Print a five-line plan covering the action and
   target (host, project, environment, experiment), flag and arms, audience and
   traffic split, metrics and thresholds, and rehearsal outcome and rollback.
   Hash the exact printed bytes with `plan_hash.sh < PLAN` and print the SHA-256.
   Wait for the human to type `approve HASH`. A changed plan needs a new approval.
   Recheck current state before writing. For other gated actions use a fresh
   five-line plan identifying the exact change and payload.

7. **Start and check instrumentation.** Run
   `fs_experiment.sh start ID PLAN "approve HASH"`. Read the status. Verify an
   enrolled identity receives the expected arm key and value, then inspect the
   results for exposures in both arms and expected metric observations. Compare
   warehouse aggregates against independent event delivery counts where available.

8. **Read results and decide.** Request `fs_experiment.sh results ID refresh` once
   per refresh cycle and poll `fs_experiment.sh results ID get` with bounded
   backoff (for example six reads, 5–60 seconds between reads). Check freshness,
   ingestion and the planned analysis time. Stop with a pending status when the
   budget expires. Pipe the projected result to `decide.py` with the preregistered
   arguments. Hold if the sample or intervals are incomplete, SRM fails, or any
   threshold misses. Make the efficacy decision at the planned analysis point.

9. **Get separate human approval for rollout.** Print and hash a fresh five-line
   plan including the exact winner payload (or its digest), the evidence and the
   rollback action. Wait for `approve HASH`. Recheck the running experiment and
   flag state, and renew approval if the plan or evidence changes.

10. **Complete and verify.** Use
    `fs_experiment.sh complete ID BODY PLAN "approve HASH"`. Verify completed
    status and intended arm, then read back enabled state, control value and
    weights. A variant win requires 100% allocation to its option. A control
    rollout requires zero variant allocation. Check overrides and SDK evaluation
    before claiming everyone gets the winner. Propose archiving the losing
    variant separately and require a fresh gate.

11. **Rollback and report.** Prepare a gated kill switch, for example `flagsmith flag disable FLAG
    --no-input --json --jq '{enabled}'` if disabled means safe fallback. Otherwise
    restore the recorded control value, weights and enabled state. Re-complete to control only if supported by the API for the
    current state. Verify rollback by reading allocation and evaluating the SDK.
    Summarize in three lines: experiment and target, outcome and evidence, verified
    allocation and next action.
