import base64
import hashlib
import hmac
import json
import mimetypes
import os
import threading
import time
import urllib.parse
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import logic, motivation, render
from .handlers import parse_admin_ids, parse_admin_usernames
from .logic import HABITS
from .storage import LockedCheck
from .telegram import ApiError

WEB_DIR = Path(__file__).parent / "webapp"
WEEKDAY_RU = ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")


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
    def __init__(
        self,
        storage,
        service,
        token="",
        dev=False,
        pinner=None,
        bot=None,
        bot_app=None,
        admin_ids=None,
        admin_usernames=None,
        async_refresh=False,
    ):
        self.store = storage
        self.service = service
        self.token = token
        self.dev = dev
        self.pinner = pinner
        self.bot = bot
        self.bot_app = bot_app
        self.async_refresh = bool(async_refresh)
        self.admin_ids = (
            set(admin_ids)
            if admin_ids is not None
            else parse_admin_ids(os.environ.get("ADMIN_IDS", ""))
        )
        self.admin_usernames = (
            {u.lstrip("@").lower() for u in admin_usernames}
            if admin_usernames is not None
            else parse_admin_usernames(os.environ.get("ADMIN_USERNAMES", "fishingsol"))
        )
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

    def is_admin(self, user_id, tg_user=None):
        if user_id in self.admin_ids:
            return True
        uname = ""
        if tg_user and tg_user.get("username"):
            uname = str(tg_user["username"]).lstrip("@").lower()
        else:
            row = self.store.user(user_id)
            if row and row["username"]:
                uname = str(row["username"]).lstrip("@").lower()
        if uname and uname in self.admin_usernames:
            self.admin_ids.add(user_id)
            return True
        return False

    def _refresh_chats(self, chat_ids=None):
        if self.bot_app:
            if chat_ids is None:
                return self.bot_app.refresh_all_pins()
            return self.bot_app.refresh_pins(chat_ids)
        if self.pinner:
            ids = chat_ids if chat_ids is not None else [c["chat_id"] for c in self.store.chats() if c["is_group"]]
            self.pinner(ids)
            return len(ids)
        return 0

    def _refresh_chats_async(self, chat_ids=None):
        if not self.async_refresh:
            return self._refresh_chats(chat_ids)

        def _bg():
            try:
                self._refresh_chats(chat_ids)
            except Exception as error:
                print(f"фоновый рефреш закрепов: {error!r}")

        threading.Thread(target=_bg, daemon=True).start()
        return 0

    # ---------- данные ----------
    def week_payload(self, user_id, today_str):
        """Последние 7 дней активности для мини-календаря огоньков в профиле."""
        today = logic.to_date(today_str)
        mat_days = self.store.streak_days(user_id, "mat")
        pp_days = self.store.streak_days(user_id, "pp")
        items = []
        for offset in range(6, -1, -1):
            d = today - timedelta(days=offset)
            iso = logic.day_str(d)
            items.append(
                {
                    "day": iso,
                    "label": WEEKDAY_RU[d.weekday()],
                    "num": d.day,
                    "today": offset == 0,
                    "mat": iso in mat_days,
                    "pp": iso in pp_days,
                    "blocked_mat": self.store.is_blocked(user_id, "mat", iso),
                }
            )
        return items

    def state(self, user_id, chat_id=None, tg_user=None):
        user = self.store.user(user_id)
        chats = self.store.chats_of(user_id)
        tg_user = tg_user or {}
        admin = self.is_admin(user_id, tg_user)
        if not chats:
            today_str = self.service.day_for()
            empty_prof = self.service.profile(user_id, today_str, tg_user.get("first_name") or "")
            return {
                "user": {
                    "id": user_id,
                    "name": user["name"] if user else (tg_user.get("first_name") or ""),
                    "username": tg_user.get("username") or (user["username"] if user else ""),
                    "photo": bool(self.bot),
                    "dm": bool(user["dm"]) if user else True,
                    "title": empty_prof["title"],
                    "title_key": empty_prof["title_key"],
                    "titles": empty_prof["titles"],
                    "duel_wins": empty_prof["duel_wins"],
                },
                "is_admin": admin,
                "profile": self.profile_payload(None, 0, 0, 0),
                "date": today_str,
                "total": 0,
                "active_habits": list(self.store.user_habits(user_id)),
                "habits": {},
                "week": self.week_payload(user_id, today_str),
                "month": self.service.month_heatmap(user_id, today_str),
                "chats": [],
                "active": None,
                "in_game": False,
                "chats_count": 0,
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
        unique_days = set()
        for h in active_h:
            unique_days.update(self.store.streak_days(user_id, h))
        days = len(unique_days)
        nudged = self.store.nudged_targets(user_id, day)
        return {
            "user": {
                "id": user_id,
                "name": profile["name"],
                "username": tg_user.get("username") or profile["username"],
                "photo": bool(self.bot),
                "dm": profile["dm"],
                "title": profile["title"],
                "title_key": profile["title_key"],
                "titles": profile["titles"],
                "duel_wins": profile["duel_wins"],
            },
            "is_admin": admin,
            "profile": self.profile_payload(profile, best, days, place, len(ordered)),
            "date": day,
            "total": profile["total"],
            "active_habits": list(active_h),
            "habits": self.habit_payload(profile),
            "week": self.week_payload(user_id, day),
            "month": self.service.month_heatmap(user_id, day),
            "chats": [
                {
                    "chat_id": chat["chat_id"],
                    "title": chat["title"] or f"Чат {chat['chat_id']}",
                    "ask_hour": chat["ask_hour"],
                    "motiv_hour": chat["motiv_hour"] if "motiv_hour" in chat.keys() else 12,
                    "mat_watch": bool(chat["mat_watch"]),
                    "timezone": chat["timezone"],
                    "has_pin": bool(chat["pin_message_id"]),
                    "team_streak": self.service.chat_team_streak(chat["chat_id"], day),
                    "duels": [
                        self.service.duel_summary(d, day)
                        for d in self.store.duels_for_chat(chat["chat_id"], statuses=("pending", "active", "finished"))[:8]
                    ],
                    "members": [
                        {
                            "user_id": item["user_id"],
                            "name": item["name"],
                            "title": item["title"],
                            "total": item["total"],
                            "active_habits": list(item["active_habits"]),
                            "habits": self.habit_payload(item),
                            "me": item["user_id"] == user_id,
                            "answered_today": self.store.last_answer(item["user_id"]) == day
                            or any(item["habits"][h]["status"] for h in item["active_habits"]),
                            "nudged_today": item["user_id"] in nudged,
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

    # ---------- действия пользователя ----------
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
        self.store.mark_dm_answered(user_id, today)
        self._refresh_chats_async([chat["chat_id"] for chat in chats])
        return self.state(user_id, active["chat_id"])

    def set_mode(self, user_id, habits, chat_id=None):
        self.store.set_user_habits(user_id, habits or [])
        chats = self.store.chats_of(user_id)
        if chats:
            self._refresh_chats_async([chat["chat_id"] for chat in chats])
        return self.state(user_id, chat_id)

    def set_title(self, user_id, title_key, chat_id=None, tg_user=None):
        day = self.service.day_for()
        prof = self.service.profile(user_id, day)
        key = (title_key or "").strip()
        if key:
            unlocked = {t["key"] for t in prof["titles"] if t["unlocked"]}
            if key not in unlocked:
                raise ValueError("Этот титул ещё закрыт 🔒")
        self.store.set_user_title(user_id, key)
        chats = self.store.chats_of(user_id)
        if chats:
            self._refresh_chats_async([c["chat_id"] for c in chats])
        return self.state(user_id, chat_id, tg_user)

    def nudge_friend(self, user_id, target_user_id, chat_id=None, tg_user=None):
        if not self.bot_app:
            raise ValueError("bot is not connected")
        user = self.store.user(user_id)
        from_name = (user["name"] if user else "") or (tg_user or {}).get("first_name") or "Подруга"
        name = self.bot_app.nudge_user(user_id, from_name, int(target_user_id), chat_id=chat_id)
        st = self.state(user_id, chat_id, tg_user)
        st["toast"] = f"Пинг отправлен {name} 👋"
        return st

    def duel_action(self, user_id, payload, tg_user=None):
        action = payload.get("action") or "create"
        chat_id = payload.get("chat_id")
        if action == "create":
            if not self.bot_app:
                raise ValueError("bot is not connected")
            cid = int(chat_id)
            opp_id = int(payload["opponent_id"])
            habit = payload.get("habit") or "both"
            if not self.store.is_member(cid, user_id):
                raise PermissionError("not in chat")
            self.bot_app.create_duel_challenge(cid, user_id, opp_id, habit=habit)
            st = self.state(user_id, cid, tg_user)
            st["toast"] = "Вызов на дуэль отправлен в чат ⚔️"
            return st
        duel_id = int(payload["duel_id"])
        row = self.store.duel(duel_id)
        if not row or row["status"] != "pending":
            raise ValueError("вызов уже неактуален")
        if row["opponent_id"] != user_id:
            raise PermissionError("ответить может только вызванный игрок")
        chat = self.store.chat(row["chat_id"])
        day = self.service.day_for(chat)
        if action == "accept":
            end_day = logic.day_str(logic.to_date(day) + timedelta(days=6))
            self.store.update_duel(duel_id, status="active", start_day=day, end_day=end_day)
            if self.bot and row["message_id"]:
                summary = self.service.duel_summary(self.store.duel(duel_id), day)
                try:
                    self.bot.edit_message(
                        row["chat_id"],
                        row["message_id"],
                        render.duel_active_text(summary, custom=self.store.custom_emojis()),
                    )
                except ApiError:
                    pass
            st = self.state(user_id, row["chat_id"], tg_user)
            st["toast"] = "Дуэль принята! ⚔️"
            return st
        if action == "decline":
            self.store.update_duel(duel_id, status="declined")
            st = self.state(user_id, row["chat_id"], tg_user)
            st["toast"] = "Вызов отклонён"
            return st
        raise ValueError("unknown duel action")

    def update_settings(self, user_id, payload, tg_user=None):
        chat_id = payload.get("chat_id")
        if "habits" in payload and payload["habits"] is not None:
            self.store.set_user_habits(user_id, payload["habits"])
        if "dm" in payload and payload["dm"] is not None:
            self.store.upsert_user(user_id)
            self.store.set_dm(user_id, bool(payload["dm"]))
        if chat_id is not None:
            cid = int(chat_id)
            if self.store.is_member(cid, user_id) or self.is_admin(user_id, tg_user):
                updates = {}
                for field in ("ask_hour", "motiv_hour"):
                    if field in payload:
                        val = payload[field]
                        if val is None or val == "" or val == "off":
                            updates[field] = None
                        else:
                            h = int(val)
                            if not 0 <= h <= 23:
                                raise ValueError("hour must be 0..23")
                            updates[field] = h
                if "mat_watch" in payload:
                    updates["mat_watch"] = int(bool(payload["mat_watch"]))
                if "timezone" in payload and payload["timezone"]:
                    updates["timezone"] = str(payload["timezone"]).strip()[:40]
                if updates:
                    self.store.update_chat(cid, **updates)
                    self._refresh_chats([cid])
        else:
            chats = self.store.chats_of(user_id)
            if chats:
                self._refresh_chats([c["chat_id"] for c in chats])
        return self.state(user_id, int(chat_id) if chat_id is not None else None, tg_user)

    def leave_chat(self, user_id, chat_id, tg_user=None):
        cid = int(chat_id)
        self.store.leave(cid, user_id)
        self._refresh_chats([cid])
        return self.state(user_id, None, tg_user)

    # ---------- админ-панель ----------
    def admin_overview(self):
        day = self.service.day_for()
        all_users = self.store.all_users()
        group_chats = [c for c in self.store.chats() if c["is_group"]]
        ce = self.store.custom_emojis()

        users_out = []
        active_streaks = 0
        for row in all_users:
            uid = row["user_id"]
            prof = self.service.profile(uid, day, row["name"])
            uchats = self.store.chats_of(uid)
            for h in prof["active_habits"]:
                if prof["habits"][h]["streak"] > 0:
                    active_streaks += 1
            users_out.append(
                {
                    "user_id": uid,
                    "name": prof["name"],
                    "username": prof["username"],
                    "title": prof["title"],
                    "dm": prof["dm"],
                    "active_habits": list(prof["active_habits"]),
                    "habits": self.habit_payload(prof),
                    "mat_stats": prof["mat_stats"],
                    "mat_week": prof["mat_week"],
                    "duel_wins": prof["duel_wins"],
                    "chats": [
                        {"chat_id": c["chat_id"], "title": c["title"] or f"Чат {c['chat_id']}"}
                        for c in uchats
                    ],
                }
            )

        chats_out = []
        for chat in group_chats:
            members = self.store.members(chat["chat_id"])
            chats_out.append(
                {
                    "chat_id": chat["chat_id"],
                    "title": chat["title"] or f"Чат {chat['chat_id']}",
                    "ask_hour": chat["ask_hour"],
                    "motiv_hour": chat["motiv_hour"] if "motiv_hour" in chat.keys() else 12,
                    "mat_watch": bool(chat["mat_watch"]),
                    "timezone": chat["timezone"],
                    "has_pin": bool(chat["pin_message_id"]),
                    "members_count": len(members),
                    "members": [
                        {
                            "user_id": m["user_id"],
                            "name": m["name"],
                            "username": m["username"],
                        }
                        for m in members
                    ],
                }
            )

        emojis_out = [
            {
                "slot": slot,
                "fallback": fallback,
                "label": label,
                "custom_id": ce.get(slot, ""),
            }
            for slot, (fallback, label) in render.EMOJI_SLOTS.items()
        ]

        return {
            "date": day,
            "auto_motivation": motivation.AUTO_MOTIVATION_ENABLED,
            "stats": {
                "users": len(users_out),
                "chats": len(chats_out),
                "active_streaks": active_streaks,
                "custom_emojis": len(ce),
            },
            "users": users_out,
            "chats": chats_out,
            "emojis": emojis_out,
        }

    def admin_action(self, payload, admin_user_id=None):
        action = payload.get("action")
        day = self.service.day_for()
        msg = "Готово ✅"

        if action == "set_streak":
            uid = int(payload["user_id"])
            habit = payload["habit"]
            days = int(payload["days"])
            if not 0 <= days <= 3650:
                raise ValueError("days must be 0..3650")
            self.store.set_streak(uid, habit, days, day)
            self._refresh_chats()
            msg = f"Огонёк «{render.HABIT_TITLE[habit]}» установлен: {days} дн."

        elif action == "clear_streak":
            uid = int(payload["user_id"])
            habit = payload.get("habit", "all")
            self.store.clear_streak(uid, None if habit == "all" else habit)
            self._refresh_chats()
            msg = "Все огоньки сброшены" if habit == "all" else f"Огонёк «{render.HABIT_TITLE[habit]}» удалён"

        elif action == "set_block":
            uid = int(payload["user_id"])
            blocked = bool(payload.get("blocked"))
            if blocked:
                self.store.block(uid, "mat", day)
                msg = "Блок за мат поставлен на сегодня"
            else:
                self.store.unblock(uid, "mat", day)
                msg = "Блок за мат снят"
            self._refresh_chats()

        elif action == "set_mode":
            uid = int(payload["user_id"])
            self.store.set_user_habits(uid, payload.get("habits") or [])
            self._refresh_chats()
            msg = "Режим привычек игрока обновлён"

        elif action == "kick":
            uid = int(payload["user_id"])
            cid = int(payload["chat_id"])
            self.store.leave(cid, uid)
            self._refresh_chats([cid])
            msg = "Участник удалён из чата"

        elif action == "update_chat":
            cid = int(payload["chat_id"])
            updates = {}
            for field in ("ask_hour", "motiv_hour"):
                if field in payload:
                    val = payload[field]
                    if val is None or val == "" or val == "off":
                        updates[field] = None
                    else:
                        h = int(val)
                        if not 0 <= h <= 23:
                            raise ValueError("hour must be 0..23")
                        updates[field] = h
            if "mat_watch" in payload:
                updates["mat_watch"] = int(bool(payload["mat_watch"]))
            if "timezone" in payload and payload["timezone"]:
                updates["timezone"] = str(payload["timezone"]).strip()[:40]
            if updates:
                self.store.update_chat(cid, **updates)
                self._refresh_chats([cid])
            msg = "Настройки чата сохранены"

        elif action == "refresh_pins":
            cid = payload.get("chat_id")
            count = self._refresh_chats([int(cid)] if cid is not None else None)
            msg = f"Обновлено закрепов: {count}"

        elif action == "pin_board":
            if not self.bot_app:
                raise ValueError("bot is not connected")
            cid = int(payload["chat_id"])
            _, pin_err = self.bot_app.create_pinned_board(cid)
            msg = (
                "Лидерборд отправлен (сделай бота админом чата, чтобы закрепить)"
                if pin_err
                else "Единый лидерборд создан и закреплён 📌"
            )

        elif action == "ask_all":
            if not self.bot_app:
                raise ValueError("bot is not connected")
            sent = 0
            seen = set()
            for group in self.store.chats():
                if not group["is_group"]:
                    continue
                for member in self.store.members(group["chat_id"]):
                    uid = member["user_id"]
                    if uid in seen or not member["dm"]:
                        continue
                    seen.add(uid)
                    try:
                        self.bot_app.send_question(uid, force=True)
                        sent += 1
                    except ApiError:
                        pass
            msg = f"Опрос отправлен: {sent} чел."

        elif action == "send_motivation":
            if not self.bot_app:
                raise ValueError("bot is not connected")
            cid = payload.get("chat_id")
            legendary = True if payload.get("legendary") else None
            prefix = "🏆 Легендарная мотивация" if legendary else "Мотивация"
            if cid == "me":
                if not admin_user_id:
                    raise ValueError("unknown admin")
                self.bot_app.send_motivation(int(admin_user_id), legendary=legendary)
                msg = f"{prefix} отправлена тебе в личку 🔥"
            elif cid is not None and str(cid) != "":
                self.bot_app.send_motivation(int(cid), legendary=legendary)
                chat = self.store.chat(int(cid))
                title = chat["title"] if chat and chat["title"] else str(cid)
                msg = f"{prefix} отправлена в «{title}» 🔥"
            else:
                sent = self.bot_app.send_motivation_to_all(legendary=legendary)
                msg = f"{prefix} отправлена во все чаты ({sent}) 🔥"

        elif action == "send_motiv_catalog":
            if not self.bot_app or not admin_user_id:
                raise ValueError("bot is not connected")
            count = self.bot_app.send_motivation_catalog(int(admin_user_id))
            msg = f"Отправил всю базу мотиваций ({count} шт.) тебе в личку 📩"

        elif action == "send_update_post":
            if not self.bot_app or not admin_user_id:
                raise ValueError("bot is not connected")
            self.bot_app.send_update_preview(int(admin_user_id))
            msg = "Скинул пост об обновлении тебе в личку на проверку 📩"

        elif action == "send_recap":
            if not self.bot_app:
                raise ValueError("bot is not connected")
            cid = payload.get("chat_id")
            if cid is not None and str(cid) != "":
                self.bot_app.send_weekly_recap(int(cid))
                msg = "Итоги недели отправлены в чат 📊"
            else:
                groups = [c for c in self.store.chats() if c["is_group"]]
                for g in groups:
                    try:
                        self.bot_app.send_weekly_recap(g["chat_id"])
                    except ApiError:
                        pass
                msg = f"Итоги недели отправлены во все чаты ({len(groups)}) 📊"

        elif action == "broadcast":
            if not self.bot:
                raise ValueError("bot is not connected")
            text = (payload.get("text") or "").strip()
            raw_b64 = (payload.get("photo_b64") or "").strip()
            photo_bytes = None
            photo_name = (payload.get("photo_name") or "photo.jpg").strip() or "photo.jpg"
            if raw_b64:
                if "," in raw_b64 and raw_b64.startswith("data:"):
                    raw_b64 = raw_b64.split(",", 1)[1]
                try:
                    photo_bytes = base64.b64decode(raw_b64, validate=True)
                except Exception:
                    raise ValueError("invalid photo data")
                if len(photo_bytes) > 10 * 1024 * 1024:
                    raise ValueError("Фото слишком большое (макс. 10 МБ)")
            if not text and not photo_bytes:
                raise ValueError("Напиши текст или прикрепи фото")
            cid = payload.get("chat_id")
            targets = (
                [int(cid)]
                if cid is not None and str(cid) != ""
                else [c["chat_id"] for c in self.store.chats() if c["is_group"]]
            )
            ce = self.store.custom_emojis()
            formatted = render.broadcast_text(text, custom=ce) if text else ""
            sent = 0
            for target_chat in targets:
                try:
                    if photo_bytes:
                        self.bot.send_photo(
                            target_chat, photo_bytes, caption=formatted, filename=photo_name
                        )
                    else:
                        self.bot.send_message(target_chat, formatted)
                    sent += 1
                except ApiError as error:
                    print(f"рассылка {target_chat}: {error.description}")
            msg = f"Отправлено в {sent} из {len(targets)} чатов"

        elif action == "set_emoji":
            slot = payload.get("slot")
            if slot not in render.EMOJI_SLOTS:
                raise ValueError("unknown slot")
            eid = (payload.get("emoji_id") or "").strip()
            if eid:
                if not eid.isdigit() or len(eid) < 10:
                    raise ValueError("ID эмодзи должен состоять из цифр (от 10 знаков)")
                self.store.set_custom_emoji(slot, eid)
                msg = f"Премиум-эмодзи для «{render.EMOJI_SLOTS[slot][1]}» сохранён"
            else:
                self.store.clear_custom_emojis(slot)
                msg = f"Слот «{render.EMOJI_SLOTS[slot][1]}» сброшен на обычный"
            self._refresh_chats()

        elif action == "reset_emojis":
            self.store.clear_custom_emojis()
            self._refresh_chats()
            msg = "Все эмодзи сброшены на обычные"

        else:
            raise ValueError("unknown admin action")

        return {"ok": True, "message": msg, "overview": self.admin_overview()}


def make_handler(miniapp):
    class Handler(BaseHTTPRequestHandler):
        server_version = "StreakMini/2.0"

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
            if parsed.path == "/api/admin/overview":
                user_id = self.user_id(query)
                if user_id is None:
                    self.send_json({"error": "unauthorized"}, 401)
                    return
                tg_user = miniapp.tg_user_from_headers(self.headers)
                if not miniapp.is_admin(user_id, tg_user):
                    self.send_json({"error": "forbidden", "message": "Доступ только для администратора"}, 403)
                    return
                with miniapp.lock:
                    payload = miniapp.admin_overview()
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
            allowed = (
                "/api/mark",
                "/api/mode",
                "/api/title",
                "/api/nudge",
                "/api/duel",
                "/api/settings",
                "/api/leave",
                "/api/admin/action",
            )
            if parsed.path not in allowed:
                self.send_json({"error": "not found"}, 404)
                return
            user_id = self.user_id(urllib.parse.parse_qs(parsed.query))
            if user_id is None:
                self.send_json({"error": "unauthorized"}, 401)
                return
            tg_user = miniapp.tg_user_from_headers(self.headers)
            try:
                length = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(length) or b"{}")
            except (ValueError, json.JSONDecodeError):
                self.send_json({"error": "bad request"}, 400)
                return
            try:
                with miniapp.lock:
                    if parsed.path == "/api/admin/action":
                        if not miniapp.is_admin(user_id, tg_user):
                            self.send_json(
                                {"error": "forbidden", "message": "Доступ только для администратора"}, 403
                            )
                            return
                        result = miniapp.admin_action(payload, admin_user_id=user_id)
                        self.send_json(result)
                        return
                    if parsed.path == "/api/mode":
                        state = miniapp.set_mode(user_id, payload.get("habits"), payload.get("chat_id"))
                    elif parsed.path == "/api/title":
                        state = miniapp.set_title(
                            user_id, payload.get("title_key"), payload.get("chat_id"), tg_user
                        )
                    elif parsed.path == "/api/nudge":
                        state = miniapp.nudge_friend(
                            user_id, payload.get("target_user_id"), payload.get("chat_id"), tg_user
                        )
                    elif parsed.path == "/api/duel":
                        state = miniapp.duel_action(user_id, payload, tg_user)
                    elif parsed.path == "/api/settings":
                        state = miniapp.update_settings(user_id, payload, tg_user)
                    elif parsed.path == "/api/leave":
                        state = miniapp.leave_chat(user_id, payload.get("chat_id"), tg_user)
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
            except (ValueError, KeyError) as error:
                self.send_json({"error": str(error), "message": str(error)}, 400)
                return
            self.send_json(state)

    return Handler


def serve(miniapp, port=None):
    port = port or int(os.environ.get("PORT", "3000"))
    server = ThreadingHTTPServer(("0.0.0.0", port), make_handler(miniapp))
    return server
