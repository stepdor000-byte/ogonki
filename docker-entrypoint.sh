#!/bin/sh
set -e

# Railway: база должна лежать на постоянном диске (volume смонтирован в /data).
if [ -d /data ] && [ -z "${STREAKS_DB:-}" ]; then
  STREAKS_DB=/data/streaks.db
  export STREAKS_DB
fi

python3 -u -m streakbot &
bot_pid=$!

python3 -u -m streakbot.webapp_server &
web_pid=$!

trap 'kill $bot_pid $web_pid 2>/dev/null' INT TERM EXIT

wait $web_pid
