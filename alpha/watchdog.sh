#!/usr/bin/env bash
# Alpha watchdog: keeps both paper bots running (1.5% and 2.5% profiles).
# Runs detached via setsid; checks every 30s and relaunches specific profiles.
cd "$(dirname "$0")" || exit 1
PIDFILE="$PWD/watchdog.pid"

if [ -f "$PIDFILE" ]; then
    old=$(cat "$PIDFILE" 2>/dev/null)
    if [ -n "$old" ] && kill -0 "$old" 2>/dev/null; then
        exit 0
    fi
fi
echo $$ > "$PIDFILE"

log() { echo "$(date -u '+%Y-%m-%d %H:%M:%S') $*" >> "$PWD/watchdog.log"; }
cleanup() { rm -f "$PIDFILE"; exit 0; }
trap cleanup INT TERM

termux-wake-lock 2>/dev/null || true

check_bot() {
    local settings="$1" logfile="$2"
    if ! ps -eo args 2>/dev/null | grep -F "trader.py --loop --settings ${settings}" | grep -v -F "grep" | grep -q .; then
        log "relaunching ${settings}"
        setsid nohup "$PWD/run_alpha.sh" "$settings" >> "$PWD/$logfile" 2>&1 < /dev/null &
    fi
}

log "watchdog started pid=$$"
while true; do
    check_bot settings.json run_alpha.log
    check_bot settings_target25.json run_alpha25.log
    sleep 30
done
