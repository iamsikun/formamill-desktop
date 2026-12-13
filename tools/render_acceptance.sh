#!/usr/bin/env bash
set -euo pipefail
engine="$1"
root="$2"
bash tools/render_review.sh "$engine" "$root"
for variant in visual door; do
    "$engine" -m formamill.render "$root/$variant-bom.json" "$root/F01-$variant" \
        --views overview > "$root/F01-$variant.log" 2>&1
done
