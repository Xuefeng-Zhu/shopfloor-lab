#!/bin/sh
set -eu
command -v flagsmith >/dev/null
: "${FLAGSMITH_ENVIRONMENT:?Set the client-side environment key}"
case "$FLAGSMITH_ENVIRONMENT" in *[!a-zA-Z0-9_-]*) exit 2;; esac
case "${1:-}" in ''|*[!0-9]*) echo 'Supply a warehouse connection ID' >&2; exit 2;; esac
base="/api/v1/environments/$FLAGSMITH_ENVIRONMENT"
flagsmith config --no-input --json --jq '{apiUrl,project,environment}'
flagsmith api "$base/" --no-input --json --jq '{id,name,project}'
flagsmith api "$base/warehouse-connections/$1/" --no-input --json --jq '{id,status,last_event_received_at,total_events_received}'
