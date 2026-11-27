#!/bin/sh
set -eu
: "${FLAGSMITH_ENVIRONMENT:?Set the client-side environment key}"
case "$FLAGSMITH_ENVIRONMENT" in *[!a-zA-Z0-9_-]*) exit 2;; esac
base="/api/v1/environments/$FLAGSMITH_ENVIRONMENT/experiments/"
api() { flagsmith api "$@" --no-input --json; }
approved() {
    expected=$("$(dirname "$0")/plan_hash.sh" < "$1")
    [ "$2" = "approve $expected" ] || { echo 'Approval does not match plan' >&2; exit 2; }
}
refresh() {
    # The CLI applies jq even to a successful empty response.
    if output=$(api "$1" -X POST --jq '{status}' 2>&1); then
        printf '%s\n' "$output"
    elif [ "$output" = 'Error: response is not JSON, cannot apply --jq: unexpected end of JSON input' ]; then
        printf '%s\n' '{"refresh":"empty response; poll results"}'
    else
        printf '%s\n' "$output" >&2
        return 1
    fi
}
case "${1:-}" in
    create) api "$base" -X POST --input "$2" --jq '{id,status}' ;;
    start|complete|results)
        case "${2:-}" in ''|*[!0-9]*) exit 2;; esac
        endpoint="$base$2/"
        case "$1" in
            start) approved "$3" "$4"; api "${endpoint}start/" -X POST --jq '{id,status}' ;;
            complete) approved "$4" "$5"; api "${endpoint}complete/" -X POST --input "$3" --jq '{id,status,rollout_decision,rollout_variant}' ;;
            results)
                case "${3:-get}" in
                    refresh) refresh "${endpoint}results/refresh/" ;;
                    get) api "${endpoint}results/" --jq '
                        {results: (.results | if . == null then null else {
                            as_of, last_error_at, is_final,
                            payload: (.payload | if . == null then null else {
                                exposures_timeseries: {points: [.exposures_timeseries.points[]? |
                                    {new_identities}]},
                                metrics: [.metrics[]? | {
                                    metric_id, variants: (.variants | map_values({n,sum})),
                                    inference: (.inference | map_values({lift,ci_low,ci_high}))
                                }]
                            } end)
                        } end)}' ;;
                    *) exit 2 ;;
                esac ;;
        esac ;;
    *) echo 'Usage: fs_experiment.sh create BODY | start ID PLAN APPROVAL | results ID [refresh|get] | complete ID BODY PLAN APPROVAL' >&2; exit 2 ;;
esac
