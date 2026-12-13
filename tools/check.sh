#!/usr/bin/env bash
set -euo pipefail
uv sync --frozen --extra mcp
uv run --frozen --extra mcp pytest -q
shasum -a 256 -c fixtures/synthetic/ai-suite.sha256
if [ -f fixtures/private/zone_manifest.json ] && [ -f fixtures/zone_manifest.sha256 ]; then
    shasum -a 256 -c fixtures/zone_manifest.sha256
    if [ -f fixtures/private/source/source-manifest.json ]; then
        uv run --frozen python -m tools.verify_sources raw fixtures/private/source fixtures/private/zone_manifest.json
    fi
fi
if [ -f acceptance.yaml ] && [ -f acceptance-results.json ]; then
    uv run --frozen python tools/acceptance.py
fi
