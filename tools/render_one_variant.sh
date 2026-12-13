#!/usr/bin/env bash
set -euo pipefail
engine="$1"
root="$2"
variant="$3"
"$engine" -m formamill.render "$root/$variant-bom.json" "$root/F01-$variant" \
    --views overview > "$root/F01-$variant.log" 2>&1
