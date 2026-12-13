#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
CONFIG=${ASSISTANT_CONFIG:-"$HOME/.phone-assistant/config.json"}
PYTHON=${ASSISTANT_PYTHON:-python3}
export PYTHONPATH="$ROOT${PYTHONPATH:+:$PYTHONPATH}"
exec "$PYTHON" -m assistant.control --config "$CONFIG" "${1:-start}"
