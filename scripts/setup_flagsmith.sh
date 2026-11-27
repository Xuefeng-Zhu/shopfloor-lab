#!/usr/bin/env bash
# Flagsmith CLI v2 setup reference. All remote commands are commented out.
# Use an isolated Flagsmith environment for the simulated cohort.
#
# Set FLAGSMITH_ENVIRONMENT_KEY to the environment's server-side SDK key.
# Set FLAGSMITH_ENVIRONMENT_ID to the environment identifier used in API routes.
# Authenticate the CLI separately with a Flagsmith admin token with write access.
#
# : "${FLAGSMITH_ENVIRONMENT_KEY:?Set the server-side SDK key}"
# : "${FLAGSMITH_ENVIRONMENT_ID:?Set the Flagsmith environment ID}"
# env_id="$FLAGSMITH_ENVIRONMENT_ID"
#
# Create an enabled multivariate flag in the target environment. Use the
# baseline value as the flag default and keep the alternative at 0% outside
# the experiment. Record the flag's environment feature-state ID for setup.
# flagsmith flag create weekly_promo --environment "$FLAGSMITH_ENVIRONMENT_KEY" --type multivariate --value spend50_save10 --enabled
# flagsmith flag variant create weekly_promo --environment "$FLAGSMITH_ENVIRONMENT_KEY" --value bogo_half --key bogo_half --weight 0
#
# Create these three experiment metrics. Record the IDs returned for attachment
# to the experiment. Sum values at the exposure identity level.
# flagsmith api "api/v1/environments/$env_id/experiment-metrics/" --method POST --data '{"name":"Revenue per exposed shopper","event_name":"purchase","aggregation":"sum","direction":"increase"}'
# flagsmith api "api/v1/environments/$env_id/experiment-metrics/" --method POST --data '{"name":"Store visit","event_name":"store_visit","aggregation":"occurrence","direction":"increase"}'
# flagsmith api "api/v1/environments/$env_id/experiment-metrics/" --method POST --data '{"name":"Gross margin per exposed shopper","event_name":"gross_margin","aggregation":"sum","direction":"increase"}'
#
# Populate the IDs from the preceding commands. Enroll the entire eligible
# audience, split it evenly, and attach primary, secondary, and guardrail metrics.
# : "${FLAGSMITH_FEATURE_STATE_ID:?Set the weekly_promo environment feature-state ID}"
# : "${REVENUE_METRIC_ID:?Set the purchase metric ID}"
# : "${VISIT_METRIC_ID:?Set the store_visit metric ID}"
# : "${MARGIN_METRIC_ID:?Set the gross_margin metric ID}"
# flagsmith api "api/v1/environments/$env_id/experiments/" --method POST --data "{\"name\":\"Weekly promotion\",\"feature_state\":$FLAGSMITH_FEATURE_STATE_ID,\"traffic_percentage\":100,\"variants\":[{\"key\":\"spend50_save10\",\"weight\":50},{\"key\":\"bogo_half\",\"weight\":50}],\"metrics\":[{\"id\":$REVENUE_METRIC_ID,\"role\":\"primary\"},{\"id\":$VISIT_METRIC_ID,\"role\":\"secondary\"},{\"id\":$MARGIN_METRIC_ID,\"role\":\"guardrail\"}]}"
# : "${FLAGSMITH_EXPERIMENT_ID:?Set the ID returned by experiment creation}"
# flagsmith api "api/v1/environments/$env_id/experiments/$FLAGSMITH_EXPERIMENT_ID/start/" --method POST
#
# Confirm the v2 CLI arguments and API payload fields against your instance's
# CLI help and API schema before using these offline command templates.
