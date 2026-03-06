#!/usr/bin/env bash
set -euo pipefail

ZOOM="${1:-central_nc}"
FORMAT="${2:-gif}"
DATA_DIR="${3:-.}"

exec python main.py -d "$DATA_DIR" -z "$ZOOM" preview-loop --format "$FORMAT"
