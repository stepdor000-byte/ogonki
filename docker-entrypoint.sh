#!/bin/sh
set -e

python3 -u -m streakbot &
bot_pid=$!

python3 -u -m streakbot.webapp_server &
web_pid=$!

trap 'kill $bot_pid $web_pid 2>/dev/null' INT TERM EXIT

wait $web_pid
