FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    BOT_TZ=Europe/Moscow \
    STREAKS_DB=/data/streaks.db \
    PORT=3000

WORKDIR /app
COPY streakbot ./streakbot
COPY docker-entrypoint.sh ./docker-entrypoint.sh
RUN chmod +x docker-entrypoint.sh && mkdir -p /data

EXPOSE 3000
CMD ["./docker-entrypoint.sh"]
