#!/usr/bin/env bash
set -euo pipefail
freecad="$1"
worker="$2"
out="$3"
skp="${4:?Pass a local .skp file as the fourth argument}"
mkdir -p "$out"
sandbox='(version 1) (allow default) (deny network*)'
export FORMAMILL_RUNTIME="$freecad/Contents/Resources"
unset ZOTERO_API_KEY
/usr/bin/sandbox-exec -p "$sandbox" "$worker" -m formamill.job \
  artifacts/native/synthetic/SYN_BOX/project.json "$out/SYN_BOX-job.zip" \
  --native artifacts/native/synthetic/SYN_BOX/project.FCStd
/usr/bin/sandbox-exec -p "$sandbox" "$worker" -m formamill.skp_preview \
  "$skp" "$out/source.preview.jsonl.gz"
/usr/bin/sandbox-exec -p "$sandbox" "$worker" -m formamill.render \
  artifacts/native/synthetic/SYN_BOX/bom.json "$out/render" --views overview > "$out/render.log" 2>&1
printf '%s\n' 'Reference job, local SKP conversion and Mitsuba render completed with network access denied.' > "$out/result.txt"
