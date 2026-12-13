#!/usr/bin/env bash
set -euo pipefail
app="$1"
shift
resource="$app/Contents/Resources"
exec env -u ZOTERO_API_KEY \
  PYTHONHOME="$resource" PYTHONPATH="$resource/lib" \
  "$resource/bin/freecad" "$@"
