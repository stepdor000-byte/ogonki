import os
import sys
import time

from .handlers import BotApp, resolve_webapp_url
from .service import Service
from .storage import Storage
from .telegram import ApiError, Bot


def main():
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token and len(sys.argv) > 1:
        token = sys.argv[1].strip()
    if not token:
        print("Нужен токен: TELEGRAM_BOT_TOKEN=... python -m streakbot")
        print("Токен выдаёт @BotFather в Telegram: /newbot")
        return 1

    store = Storage(os.environ.get("STREAKS_DB", "streaks.db"))
    bot = Bot(token, api=os.environ.get("TELEGRAM_API", "https://api.telegram.org"))
    service = Service(store, timezone=os.environ.get("BOT_TZ", "Europe/Moscow"))
    app = BotApp(
        store, bot, service=service, webapp_url=resolve_webapp_url(), async_io=True
    )

    me = bot.get_me()
    tail = f" · приложение {app.webapp_url}" if app.webapp_url else ""
    print(f"@{me.get('username')} запущен · {service.default_tz}{tail}", flush=True)

    if os.environ.get("POLLING_PAUSED", "").strip() in ("1", "true", "yes"):
        print("Опрос Telegram на паузе (POLLING_PAUSED=1).", flush=True)
        while True:
            time.sleep(60)

    backoff = 0.5
    while True:
        try:
            app.run_once(timeout=15)
            backoff = 0.5
        except (ApiError, OSError) as error:
            msg = str(error)
            if "Connection reset" in msg or "timed out" in msg:
                # Обычный сброс long-poll сокета на NAT — мгновенный тихий переподключ
                time.sleep(backoff)
            else:
                print(f"Ошибка опроса: {error}. Повтор через {backoff:.1f} с.", flush=True)
                time.sleep(backoff)
            backoff = min(backoff * 2, 5.0)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nОстановлен.")
