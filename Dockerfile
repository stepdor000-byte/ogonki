FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    BOT_TZ=Europe/Moscow \
    PORT=3000

WORKDIR /app
COPY streakbot ./streakbot

EXPOSE 3000
CMD if [ -d /data ] && [ -z "$STREAKS_DB" ]; then export STREAKS_DB=/data/streaks.db; fi; python3 -u -m streakbot & exec python3 -u -m streakbot.webapp_server
