#!/bin/bash
set -eu
src=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
echo "Results in $work"
cd "$work"
echo "DEFINE mini $work/mini" > cds.lib
mkdir mini
cp "$src/mini.tf" .
cp "$src/"*.inc .
timeout 100 virtuoso -nocdsinit -nograph -replay "$src/build.il" -log oa.log >console.log 2>&1
if grep -Fq "*Error*" oa.log; then tail -30 oa.log; exit 1; fi
test -s shapes.txt
python3 "$src/check.py"
