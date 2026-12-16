#!/usr/bin/env bash
# CI entry point. Run from any directory and propagate the first failure.
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ $# -ne 1 || $1 == -h || $1 == --help ]]; then
    echo "Usage: tools/accept-pdk.sh PDK"
    [[ $# -eq 1 ]] && exit 0
    exit 2
fi
exec python3 -m pdksdk gate "$1"
