import os
import sys

from .handlers import BotApp, resolve_webapp_url
from .miniapp import MiniApp, serve
from .service import Service
from .storage import Storage
from .telegram import Bot


def main():
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    store = Storage(os.environ.get("STREAKS_DB", "streaks.db"))
    service = Service(store, timezone=os.environ.get("BOT_TZ", "Europe/Moscow"))
    bot = Bot(token) if token else None
    app = BotApp(store, bot, service=service, webapp_url=resolve_webapp_url(), async_io=True)
    miniapp = MiniApp(
        store,
        service,
        token=token,
        dev=os.environ.get("MINIAPP_DEV") == "1",
        pinner=app.refresh_pins,
        bot=bot,
        bot_app=app,
        async_refresh=True,
    )
    port = int(os.environ.get("PORT", "3000"))
    server = serve(miniapp, port)
    print(f"приложение на http://0.0.0.0:{port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("стоп")


if __name__ == "__main__":
    sys.exit(main())
