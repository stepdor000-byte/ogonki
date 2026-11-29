import hashlib
import hmac
import json
import mimetypes
import os
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import logic
from . import render
from .logic import HABITS
from .storage import LockedCheck

WEB_DIR = Path(__file__).parent / "webapp"


def verify_init_data(raw, token):
    """Проверяет подпись initData от Telegram WebApp. Возвращает поля или None."""
    if not raw or not token:
        return None
    try:
        pairs = urllib.parse.parse_qsl(raw, keep_blank_values=True)
    except ValueError:
        return None
    data = dict(pairs)
    received = data.pop("hash", "")
    if not received:
        return None
    check = "\n".join(f"{key}={value}" for key, value in sorted(data.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    expected = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return data if hmac.compare_digest(expected, received) else None


class MiniApp:
    def __init__(self, storage, service, token="", dev=False, pinner=None, bot=None):
        self.store = storage
        self.service = service
        self.token = token
        self.dev = dev
        self.pinner = pinner
        self.bot = bot
        self.lock = threading.Lock()
        self.photo_lock = threading.Lock()
        self.photos = {}
        self.photo_ttl = 6 * 3600

    # ---------- аутентификация ----------
    def user_from_headers(self, headers, query_user=None):
        data = verify_init_data(headers.get("X-Init-Data", ""), self.token)
        if data is not None:
            try:
                return int(json.loads(data["user"])["id"])
            except (KeyError, ValueError, json.JSONDecodeError):
                return None
        if self.dev and query_user and str(query_user).isdigit():
            return int(query_user)
        return None

    def tg_user_from_headers(self, headers):
        """Поля профиля из initData: username, имя, фото на стороне Telegram."""
        data = verify_init_data(headers.get("X-Init-Data", ""), self.token)
        if not data:
            return {}
        try:
            return json.loads(data.get("user") or "{}")
        except json.JSONDecodeError:
            return {}

    # ---------- данные ----------
    def state(self, user_id, chat_id=None, tg_user=None):
        user = self.store.user(user_id)
        chats = self.store.chats_of(user_id)
        tg_user = tg_user or {}
        if not chats:
            return {
                "user": {
                    "id": user_id,
                    "name": user["name"] if user else (tg_user.get("first_name") or ""),
                    "username": tg_user.get("username", ""),
                    "photo": bool(self.bot),
                },
                "profile": self.profile_payload(None, 0, 0, 0),
                "date": None,
                "total": 0,
                "active_habits": list(self.store.user_habits(user_id)),
                "habits": {},
                "chats": [],
                "active": None,
                "in_game": False,
            }
        active = next((chat for chat in chats if chat["chat_id"] == chat_id), chats[0])
        day = self.service.day_for(active)
        profile = self.service.profile(user_id, day)
        members = self.service.chat_profiles(active["chat_id"], day)[0]
        ordered = sorted(members, key=lambda item: -item["total"])
        place = next(
            (index for index, item in enumerate(ordered, start=1) if item["user_id"] == user_id), 0
        )
        active_h = profile["active_habits"]
        best = max((profile["habits"][h]["best"] for h in active_h), default=0)
        days = sum(profile["habits"][h]["days"] for h in active_h)
        return {
            "user": {
                "id": user_id,
                "name": profile["name"],
                "username": tg_user.get("username", ""),
                "photo": bool(self.bot),
            },
            "profile": self.profile_payload(profile, best, days, place, len(ordered)),
            "date": day,
            "total": profile["total"],
            "active_habits": list(active_h),
            "habits": self.habit_payload(profile),
            "chats": [
                {
                    "chat_id": chat["chat_id"],
                    "title": chat["title"] or f"Чат {chat['chat_id']}",
                    "members": [
                        {
                            "user_id": item["user_id"],
                            "name": item["name"],
                            "total": item["total"],
                            "active_habits": list(item["active_habits"]),
                            "habits": self.habit_payload(item),
                            "me": item["user_id"] == user_id,
                        }
                        for item in self.service.chat_profiles(chat["chat_id"], day)[0]
                    ],
                }
                for chat in chats
            ],
            "active": active["chat_id"],
            "in_game": True,
            "chats_count": len(chats),
        }

    def profile_payload(self, profile, best, days, place, members=0):
        habits = profile["habits"] if profile else {}
        best_habit = ""
        if habits:
            best_habit = max(habits, key=lambda key: habits[key]["best"])
        return {
            "best": best,
            "best_habit": best_habit,
            "days": days,
            "place": place,
            "members": members,
            "achievements": render.achievements(best),
            "records": {
                key: {"best": state["best"], "days": state["days"]}
                for key, state in habits.items()
            },
        }

    def photo(self, user_id):
        """Аватар пользователя с кешем: байты или None."""
        if not self.bot:
            return None
        with self.photo_lock:
            cached = self.photos.get(user_id)
            now = time.time()
            if cached and now - cached[0] < self.photo_ttl:
                return cached[1]
        try:
            body = self.bot.user_photo(user_id)
        except Exception as error:
            print(f"фото {user_id}: {error!r}")
            return None
        with self.photo_lock:
            if len(self.photos) > 300:
                self.photos.clear()
            self.photos[user_id] = (time.time(), body)
        return body

    def habit_payload(self, profile):
        return {
            habit: {
                "streak": state["streak"],
                "best": state["best"],
                "days": state["days"],
                "status": state["status"],
                "blocked": state["blocked"],
            }
            for habit, state in profile["habits"].items()
        }

    def mark(self, user_id, habit, status, chat_id=None, day=None):
        if habit not in HABITS:
            raise ValueError("unknown habit")
        chats = self.store.chats_of(user_id)
        if not chats:
            raise PermissionError("not in game")
        active = next((chat for chat in chats if chat["chat_id"] == chat_id), chats[0])
        today = self.service.day_for(active)
        if day and day != today:
            raise ValueError("only today can be marked")
        self.store.set_status(user_id, habit, today, 1 if status else 0, "web", active["chat_id"])
        if self.pinner:
            self.pinner([chat["chat_id"] for chat in chats])
        return self.state(user_id, active["chat_id"])

    def set_mode(self, user_id, habits, chat_id=None):
        self.store.set_user_habits(user_id, habits or [])
        chats = self.store.chats_of(user_id)
        if self.pinner and chats:
            self.pinner([chat["chat_id"] for chat in chats])
        return self.state(user_id, chat_id)


def make_handler(miniapp):
    class Handler(BaseHTTPRequestHandler):
        server_version = "StreakMini/1.0"

        def log_message(self, *args):
            return

        def send_json(self, payload, code=200):
            body = json.dumps(payload, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def send_file(self, path):
            if not path.is_file():
                self.send_json({"error": "not found"}, 404)
                return
            body = path.read_bytes()
            kind = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            if kind.startswith("text/") or kind.endswith("javascript"):
                kind += "; charset=utf-8"
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def user_id(self, query):
            debug_user = (query.get("user") or [None])[0] if query else None
            local = self.client_address[0] in ("127.0.0.1", "::1")
            if miniapp.dev and local:
                return miniapp.user_from_headers(self.headers, debug_user)
            return miniapp.user_from_headers(self.headers)

        def do_GET(self):
            parsed = urllib.parse.urlparse(self.path)
            query = urllib.parse.parse_qs(parsed.query)
            if parsed.path == "/health":
                self.send_json({"ok": True, "app": "огоньки"})
                return
            if parsed.path == "/api/state":
                user_id = self.user_id(query)
                if user_id is None:
                    self.send_json({"error": "unauthorized"}, 401)
                    return
                chat_id = (query.get("chat") or [None])[0]
                try:
                    chat_id = int(chat_id) if chat_id else None
                except ValueError:
                    chat_id = None
                tg_user = miniapp.tg_user_from_headers(self.headers)
                with miniapp.lock:
                    payload = miniapp.state(user_id, chat_id, tg_user)
                self.send_json(payload)
                return
            if parsed.path == "/api/photo":
                user_id = self.user_id(query)
                if user_id is None:
                    self.send_json({"error": "unauthorized"}, 401)
                    return
                body = miniapp.photo(user_id)
                if not body:
                    if miniapp.bot:
                        self.send_response(204)
                        self.send_header("Cache-Control", "private, max-age=300")
                        self.end_headers()
                        return
                    self.send_json({"error": "no photo"}, 404)
                    return
                self.send_response(200)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "private, max-age=3600")
                self.end_headers()
                self.wfile.write(body)
                return
            if parsed.path in ("/", "/index.html"):
                self.send_file(WEB_DIR / "index.html")
                return
            name = parsed.path.lstrip("/")
            if "/" in name or name.startswith("."):
                self.send_json({"error": "not found"}, 404)
                return
            self.send_file(WEB_DIR / name)

        def do_POST(self):
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path not in ("/api/mark", "/api/mode"):
                self.send_json({"error": "not found"}, 404)
                return
            user_id = self.user_id(urllib.parse.parse_qs(parsed.query))
            if user_id is None:
                self.send_json({"error": "unauthorized"}, 401)
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(length) or b"{}")
            except (ValueError, json.JSONDecodeError):
                self.send_json({"error": "bad request"}, 400)
                return
            try:
                with miniapp.lock:
                    if parsed.path == "/api/mode":
                        state = miniapp.set_mode(
                            user_id,
                            payload.get("habits"),
                            payload.get("chat_id"),
                        )
                    else:
                        state = miniapp.mark(
                            user_id,
                            payload.get("habit"),
                            payload.get("status"),
                            payload.get("chat_id"),
                            payload.get("day"),
                        )
            except LockedCheck:
                self.send_json({"error": "locked", "message": "Сегодня был мат — огонёк закрыт"}, 409)
                return
            except PermissionError:
                self.send_json({"error": "not in game"}, 403)
                return
            except ValueError as error:
                self.send_json({"error": str(error)}, 400)
                return
            self.send_json(state)

    return Handler


def serve(miniapp, port=None):
    port = port or int(os.environ.get("PORT", "3000"))
    server = ThreadingHTTPServer(("0.0.0.0", port), make_handler(miniapp))
    return server
