---
name: flagsmith-prove-it-works
description: Draft and run a Flagsmith A/B experiment, optionally rehearse it in Shopfloor, check instrumentation and thresholds, and roll out a winner with human approval.
---

Use Flagsmith CLI v2, Python 3, management credentials, and a connected warehouse.
Run helper paths from this skill directory. Run the optional rehearsal from
the Shopfloor Lab checkout with its Python environment active.
Use `--no-input --json --jq FILTER` for direct CLI calls. Follow pagination and
keep credentials and full responses out of the conversation. See the
[API reference](references/REFERENCE.md) for payloads, filters, and thresholds.
The [Smoke #1500 transcript](demo/transcript-v2.md) records the workflow and SDK checks.

1. **Preflight.** Set `FLAGSMITH_API_URL`, `FLAGSMITH_PROJECT` (numeric project ID),
   and `FLAGSMITH_ENVIRONMENT` (client key). Run `scripts/fs_preflight.sh WAREHOUSE_ID`.
   Verify the host, project, environment, and warehouse readiness. Treat an unknown
   target as production. Project-scoped setup can affect production even from staging.
2. **Inventory and setup.** Inspect flag values, option IDs and keys, overrides,
   metrics, and existing experiments. Resume an exact match and stop if another
   experiment owns the flag. For a new flag, approve `create-feature` and then
   `create-variant` with its key in the option creation payload. Verify the
   disabled default, zero variant weight, and saved key before creating the draft. Reuse exact metric
   matches and review any production setup or metric write separately.
3. **Draft.** Record the hypothesis, primary MDE, guardrail tolerances, SRM cutoff,
   exposure target, decision time, and audience before exposure. Use 50/50 arm
   allocation inside the chosen audience. Approve a `create` manifest, then read
   the draft back and verify its configuration.
4. **Rehearse optionally.** Run `python -m shopfloor rehearse --backend offline
   --config PLAN.yaml --out REPORT.md` for compatible experiments. Stop on “Don't
   bother” unless the human overrides it. Record any skip and its reason.
5. **Start and verify instrumentation.** Approve a separate `start` manifest.
   Verify status and SDK arm key/value, then verify exposures and metrics in both
   arms. Compare with independent event delivery counts when available.
6. **Read and decide.** Request one `scripts/fs_experiment.sh results ID refresh`
   per cycle and poll `results ID get` with bounded backoff. Gate production refreshes.
   At the planned analysis point, feed fresh results to `scripts/decide.py` with
   the preregistered arguments. Hold on insufficient sample, missing/stale results,
   SRM failure, or a missed threshold.
7. **Roll out and verify.** Approve a separate `complete` manifest for the winner.
   Verify completed status, SDK values, overrides, and allocation (100% winning
   variant or zero variant allocation when control wins). Use a separate `archive`
   approval to retire the losing arm from allocation while preserving history.
   Keep the original state for a separately approved and verified rollback.

## Write approvals

Run `scripts/fs_experiment.sh plan OPERATION [--experiment-id ID] [--payload BODY.json]`.
Review the printed canonical JSON and SHA-256 with the human, explaining the change,
evidence, and rollback. Recheck current state and wait for a human `approve HASH`
before running `scripts/fs_experiment.sh apply HASH`. The helper reads the exact
manifest from `plans/` (or `FLAGSMITH_PLANS_DIR`), checks its hash and target, and
sends its canonical payload bytes. Approvals expire after 30 minutes and are
consumed before the write, including writes whose responses fail. Review state
before planning a retry.
