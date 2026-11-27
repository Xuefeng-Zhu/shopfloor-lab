#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
.venv/bin/python -m shopfloor.export_replay --out web/replay.json --sample 240 --seed 7 "$@"
exec .venv/bin/python -m http.server "${PORT:-8000}" --bind 127.0.0.1 --directory web
