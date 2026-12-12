#!/usr/bin/env bash
# Launch the alpha bot. Default is the 1.5% target breakout profile.
# Pass another settings file, e.g.: ./run_alpha.sh settings_safe.json
set -e
cd "$(dirname "$0")"
termux-wake-lock 2>/dev/null || true
exec python -u trader.py --loop --settings "${1:-settings.json}"
