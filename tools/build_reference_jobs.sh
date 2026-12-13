#!/usr/bin/env bash
set -euo pipefail
python="$1"
out="$2"
mkdir -p "$out"
for example in SYN_BOX SYN_EDGE SYN_OPS; do
    "$python" -m formamill.job "artifacts/native/synthetic/$example/project.json" "$out/$example-job.zip" \
        --native "artifacts/native/synthetic/$example/project.FCStd" --rates fixtures/synthetic/ref-price-list.json
    "$python" -m tools.verify_job "$out/$example-job.zip" --qa "$out/$example-qa"
done
for zone in F01 F02; do
    "$python" -m formamill.job "fixtures/private/projects/$zone/project.json" "fixtures/private/projects/$zone/$zone-job.zip" \
        --native "fixtures/private/projects/$zone/$zone.FCStd"
    "$python" -m tools.verify_job "fixtures/private/projects/$zone/$zone-job.zip" \
        --qa "fixtures/private/projects/$zone/qa"
done
