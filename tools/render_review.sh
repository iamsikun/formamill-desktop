#!/usr/bin/env bash
set -euo pipefail
engine="$1"
root="$2"
mkdir -p "$root"
for zone in F01 F05 F06; do
    "$engine" -m formamill.render "fixtures/private/projects/$zone/bom.json" "$root/$zone" \
        > "$root/$zone.log" 2>&1
done
