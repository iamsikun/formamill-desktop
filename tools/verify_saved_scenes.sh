#!/usr/bin/env bash
set -euo pipefail
engine="$1"
root="$2"
for zone in F01 F05 F06; do
    "$engine" -b "$root/$zone/scene.blend" -noaudio --python-exit-code 1 \
        --python tools/verify_scene_blender.py -- "fixtures/private/projects/$zone/bom.json" \
        > "$root/$zone/scene-readback.log" 2>&1
done
