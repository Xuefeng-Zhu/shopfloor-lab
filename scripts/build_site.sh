#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

rm -rf -- dist
mkdir -p dist
cp -R web dist/replay
cp -R retail/console dist/console
cp -R site/. dist/
