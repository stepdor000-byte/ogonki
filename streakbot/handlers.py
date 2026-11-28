import re
from datetime import datetime, timedelta

from . import logic, render
from .logic import HABITS
from .render import esc
from .service import Service, local_now
from .storage import LockedCheck
from .telegram import ApiError

MAT_RE = re.compile(
    r"(бля|хуй|хуя|хуё|хуе|пизд|ебат|ебал|ебан|ебёт|ебет|ёбат|ёбал|ёбан|заеб|заёб|"
    r"наеб|наёб|охуе|ахуе|сука|суки|долбоёб|долбоеб|мудак|мудил|гандон)",
    re.IGNORECASE,
)

PM_HINT = "Это команда для чата с друзьями. Добавь меня в чат и там /join."


def display_name(user):
    name = " ".join(part for part in (user.get("first_name"), user.get("last_name")) if part).strip()
    name = name or user.get("username") or str(user.get("id", "?"))
    return name[:32]


def chat_field(chat, name, default=None):
    try:
        value = chat[name]
    except (KeyError, IndexError):
        return default
    return default if value is None else value


class BotApp:
    def __init__(self, storage, bot, service=None, webapp_url="", clock=None):
        self.store = storage
        self.bot = bot
        self.service = service or Service(storage)
        self.webapp_url = webapp_url
        self.clock = clock or local_now
        self.offset = None

    # ---------- запуск ----------
    def run_once(self, timeout=20):
        updates = self.bot.get_updates(self.offset, timeout=timeout)
        for update in updates:
            self.offset = update["update_id"] + 1
            try:
                self.handle(update)
            except Exception as error:
                print(f"сбой на апдейте {update.get('update_id')}: {error!r}")
        self.tick()
        return len(updates)

    def handle(self, update):
        if "message" in update:
            self.on_message(update["message"])
        elif "callback_query" in update:
            self.on_callback(update["callback_query"])

    # ---------- входящие сообщения ----------
    def on_message(self, message):
        raw_chat = message.get("chat") or {}
        chat_id = raw_chat.get("id")
        kind = raw_chat.get("type")
        if chat_id is None or kind not in ("group", "supergroup", "private"):
            return
        sender = message.get("from") or {}
        user_id = sender.get("id")
        text = (message.get("text") or "").strip()
        is_private = kind == "private"

        if is_private:
            chat = {
                "chat_id": chat_id,
                "title": "",
                "is_group": 0,
                "timezone": self.service.default_tz,
                "report_hour": None,
                "ask_hour": None,
                "pin_message_id": None,
                "mat_watch": 0,
                "dm_enabled": 1,
            }
            if user_id:
                self.store.upsert_user(user_id, display_name(sender), sender.get("username") or "")
                self.store.set_dm(user_id, True)
        else:
            chat = self.store.ensure_chat(chat_id, raw_chat.get("title") or "", is_group=True)
            if user_id:
                self.store.upsert_user(user_id, display_name(sender), sender.get("username") or "")

        if not text.startswith("/"):
            if not is_private:
                self.watch_mat(chat, sender, text)
            return

        head, _, arg = text.partition(" ")
        command = head.split("@")[0].lower()
        arg = arg.strip()

        self.dispatch(chat, sender, command, arg, is_private)

    # ---------- команды ----------
    COMMANDS = {
        "/start": "help",
        "/help": "help",
        "/помощь": "help",
        "/join": "join",
        "/я": "join",
        "/checkin": "checkin",
        "/доска": "checkin",
        "/status": "status",
        "/me": "status",
        "/стрик": "status",
        "/pin": "pin",
        "/закрепить": "pin",
        "/settime": "board_hour",
        "/время": "board_hour",
        "/asktime": "ask_hour",
        "/опрос": "ask_hour",
        "/matwatch": "matwatch",
        "/мат": "matwatch",
        "/leave": "leave",
        "/выйти": "leave",
        "/ask": "ask",
        "/ответить": "ask",
        "/stop": "stop",
        "/стоп": "stop",
    }

    def dispatch(self, chat, sender, command, arg, is_private):
        action = self.COMMANDS.get(command)
        if action is None:
            return False
        getattr(self, f"cmd_{action}")(chat, sender, arg, is_private)
        return True

    def cmd_help(self, chat, sender, arg, is_private):
        self.send_help(chat, is_private)

    def send_help(self, chat, is_private):
        rows = []
        if self.webapp_url:
            rows.append(
                [
                    {
                        "text": "📊 Открыть приложение",
                        "web_app": {"url": self.app_url(chat_field(chat, "chat_id"))},
                        "style": "primary",
                    }
                ]
            )
        invite = self.invite_url()
        if invite:
            rows.append([{"text": "👥 Добавить в чат", "url": invite, "style": "success"}])
        keyboard = {"inline_keyboard": rows} if rows else None
        text = render.HELP
        if is_private and not self.store.chats_of(chat["chat_id"]):
            text += "\n\n<i>Пока ты не в игре: добавь бота в чат друзей и напиши там /join.</i>"
        self.bot.send_message(chat["chat_id"], text, keyboard=keyboard)

    def invite_url(self):
        if getattr(self, "_invite", None) is None:
            try:
                me = self.bot.get_me()
                self._invite = f"https://t.me/{me.get('username')}?startgroup=true"
            except ApiError:
                self._invite = ""
        return self._invite

    def cmd_join(self, chat, sender, arg, is_private):
        if is_private:
            self.bot.send_message(chat["chat_id"], PM_HINT)
            return
        if not sender.get("id"):
            return
        created = self.store.join(chat["chat_id"], sender["id"], display_name(sender), sender.get("username") or "")
        name = esc(display_name(sender))
        if created:
            self.bot.send_message(
                chat["chat_id"],
                f"🔥 {name} в игре.\n{render.BAR}\n"
                "Дальше: /checkin — доска с кнопками, или отвечай в личке на мой опрос.",
            )
            self.post_board(chat["chat_id"])
        else:
            self.bot.send_message(chat["chat_id"], f"{name} уже в игре — /checkin")
        self.refresh_pins([chat["chat_id"]])

    def cmd_checkin(self, chat, sender, arg, is_private):
        if is_private:
            self.cmd_status(chat, sender, arg, is_private)
            return
        self.post_board(chat["chat_id"])

    def cmd_leave(self, chat, sender, arg, is_private):
        if is_private:
            self.bot.send_message(chat["chat_id"], PM_HINT)
            return
        if sender.get("id") and self.store.leave(chat["chat_id"], sender["id"]):
            self.bot.send_message(chat["chat_id"], f"{esc(display_name(sender))} вышел из игры.")
            self.refresh_pins([chat["chat_id"]])
        else:
            self.bot.send_message(chat["chat_id"], "Тебя и не было в игре — /join.")

    def cmd_status(self, chat, sender, arg, is_private):
        user_id = sender.get("id")
        if not user_id:
            return
        day = self.service.day_for(chat if chat_field(chat, "is_group") else None)
        profile = self.service.profile(user_id, day, display_name(sender))
        self.bot.send_message(chat["chat_id"], render.status_text(profile, day))

    def cmd_pin(self, chat, sender, arg, is_private):
        chat_id = chat["chat_id"]
        if is_private:
            self.bot.send_message(chat_id, PM_HINT)
            return
        if not self.store.members(chat_id):
            self.bot.send_message(chat_id, "Пока некого показывать — пусть все напишут /join.")
            return
        text, keyboard = self.leaderboard_payload(chat)
        message = self.bot.send_message(chat_id, text, keyboard=keyboard)
        self.store.update_chat(chat_id, pin_message_id=message["message_id"])
        try:
            self.bot.pin_chat_message(chat_id, message["message_id"], notify=False)
            self.bot.send_message(chat_id, "📌 Лидерборд закреплён и будет обновляться сам.")
        except ApiError as error:
            self.bot.send_message(
                chat_id,
                f"Не смог закрепить: {esc(error.description)}. Сделай меня админом чата и повтори /pin.",
            )

    def cmd_board_hour(self, chat, sender, arg, is_private):
        self.set_hour(chat, arg, "report_hour", is_private)

    def cmd_ask_hour(self, chat, sender, arg, is_private):
        self.set_hour(chat, arg, "ask_hour", is_private)

    def set_hour(self, chat, arg, field, is_private):
        chat_id = chat["chat_id"]
        if is_private:
            self.bot.send_message(chat_id, "Это настройка чата: напиши её в чате с друзьями.")
            return
        current = self.store.chat(chat_id)[field]
        lowered = arg.lower()
        if lowered in ("off", "выкл", "выключить", "стоп"):
            self.store.update_chat(chat_id, **{field: None})
            what = "дневная доска" if field == "report_hour" else "опрос в личке"
            self.bot.send_message(chat_id, f"{what} выключена.")
            return
        if not lowered:
            what = "Доска" if field == "report_hour" else "Опрос в личке"
            if current is None:
                self.bot.send_message(chat_id, f"{what} выключен(а).")
            else:
                self.bot.send_message(chat_id, f"{what}: каждый день в {int(current):02d}:00.")
            return
        try:
            hour = int(lowered)
        except ValueError:
            hour = -1
        if not 0 <= hour <= 23:
            self.bot.send_message(chat_id, "Часы от 0 до 23. Например: /settime 20")
            return
        self.store.update_chat(chat_id, **{field: hour})
        what = "доску" if field == "report_hour" else "опрос в личку"
        self.bot.send_message(chat_id, f"Ок, каждый день в {hour:02d}:00 пришлю {what}.")
        self.refresh_pins([chat_id])

    def cmd_matwatch(self, chat, sender, arg, is_private):
        chat_id = chat["chat_id"]
        if is_private:
            self.bot.send_message(chat_id, "Это настройка чата: напиши её в чате с друзьями.")
            return
        lowered = arg.lower()
        if lowered in ("on", "вкл", "1"):
            self.store.update_chat(chat_id, mat_watch=1)
            self.bot.send_message(chat_id, "Ловлю мат в чате: 🤐 сгорает у того, кто матерится.")
            return
        if lowered in ("off", "выкл", "0"):
            self.store.update_chat(chat_id, mat_watch=0)
            self.bot.send_message(chat_id, "Мат больше не отслеживаю — только кнопки.")
            return
        state = "включено" if self.store.chat(chat_id)["mat_watch"] else "выключено"
        self.bot.send_message(chat_id, f"Отслеживание мата {state}. Переключить: /matwatch on|off")

    def cmd_ask(self, chat, sender, arg, is_private):
        if not is_private:
            self.bot.send_message(chat["chat_id"], "Опрос приходит в личку — напиши мне туда /ask.")
            return
        self.send_question(sender.get("id"), force=True)

    def cmd_stop(self, chat, sender, arg, is_private):
        user_id = sender.get("id")
        if not user_id:
            return
        self.store.set_dm(user_id, False)
        self.bot.send_message(
            chat["chat_id"], "Ок, опрос в личку больше не присылаю. Вернуть — /ask."
        )

    # ---------- доска ----------
    def app_url(self, chat_id=None):
        if not self.webapp_url:
            return None
        if chat_id is None:
            return self.webapp_url
        separator = "&" if "?" in self.webapp_url else "?"
        return f"{self.webapp_url}{separator}chat={chat_id}"

    def leaderboard_payload(self, chat):
        chat_id = chat["chat_id"]
        profiles, day = self.service.chat_profiles(chat_id)
        updated = self.clock(chat["timezone"]).strftime("%H:%M")
        text = render.leaderboard_text(
            profiles, day, chat["title"], updated_at=updated, ask_hour=chat["ask_hour"]
        )
        keyboard = None
        if self.webapp_url:
            keyboard = {
                "inline_keyboard": [
                    [{"text": "📊 Мои стрики и лидерборд", "web_app": {"url": self.app_url(chat_id)}}]
                ]
            }
        return text, keyboard

    def post_board(self, chat_id, day=None):
        chat = self.store.chat(chat_id)
        profiles, day = self.service.chat_profiles(chat_id, day)
        keyboard = (
            render.board_keyboard(profiles, day, self.app_url(chat_id)) if profiles else None
        )
        self.bot.send_message(chat_id, render.board_text(profiles, day, chat["title"]), keyboard=keyboard)
        self.store.mark_board(chat_id, day)

    def refresh_pins(self, chat_ids):
        for chat_id in chat_ids:
            chat = self.store.chat(chat_id)
            if not chat or not chat["pin_message_id"]:
                continue
            if not self.store.members(chat_id):
                continue
            text, keyboard = self.leaderboard_payload(chat)
            try:
                self.bot.edit_message(chat_id, chat["pin_message_id"], text, keyboard=keyboard)
            except ApiError as error:
                if "message is not modified" not in (error.description or ""):
                    print(f"пин {chat_id}: {error.description}")

    # ---------- кнопки ----------
    def on_callback(self, query):
        callback_id = query.get("id")
        data = query.get("data") or ""
        message = query.get("message") or {}
        chat_id = (message.get("chat") or {}).get("id")
        sender = query.get("from") or {}
        if chat_id is None or ":" not in data:
            self.bot.answer_callback_query(callback_id)
            return
        if data.startswith("t:"):
            self.on_board_toggle(query, data, message, chat_id, sender)
        elif data.startswith("d:"):
            self.on_dm_answer(query, data, message, chat_id, sender)
        else:
            self.bot.answer_callback_query(callback_id)

    def on_board_toggle(self, query, data, message, chat_id, sender):
        callback_id = query["id"]
        habit, _, raw_owner = data[len("t:"):].partition(":")
        if habit not in HABITS:
            self.bot.answer_callback_query(callback_id)
            return
        try:
            owner = int(raw_owner)
        except ValueError:
            self.bot.answer_callback_query(callback_id)
            return
        if sender.get("id") != owner:
            member = self.store.user(owner)
            name = esc(member["name"]) if member else "?"
            self.bot.answer_callback_query(
                callback_id, f"Это кнопки {name} — отмечается только он.", show_alert=True
            )
            return
        if not self.store.is_member(chat_id, owner):
            self.bot.answer_callback_query(callback_id, "Сначала /join в чате.", show_alert=True)
            return
        chat = self.store.chat(chat_id)
        day = self.service.day_for(chat)
        try:
            result, state = self.service.mark(owner, habit, day, "chat", chat_id)
        except LockedCheck:
            self.bot.answer_callback_query(
                callback_id, "Сегодня был мат — 🤐 закрыт. Огонёк пойдёт с завтрашнего дня.", show_alert=True
            )
            self.refresh_board(chat_id, message, day)
            return
        name = esc(self.store.user(owner)["name"])
        label = render.HABIT_NAME[habit]
        toast = (
            f"✅ {name}: {label} — {render.fire_line(state['streak'])}"
            if result == "done"
            else f"⬜ {name}: {label} снято"
        )
        self.bot.answer_callback_query(callback_id, toast)
        if result == "done" and message.get("message_id"):
            try:
                self.bot.set_reaction(
                    chat_id, message["message_id"], render.reaction(state["streak"], salt=1)
                )
            except ApiError as error:
                print(f"реакция {chat_id}: {error.description}")
        if result == "done" and state["streak"] in render.MILESTONES:
            self.celebrate(chat_id, name, state["streak"])
        self.refresh_board(chat_id, message, day)
        self.refresh_pins([chat_id])

    def celebrate(self, chat_id, name, streak):
        try:
            self.bot.send_dice(chat_id, "🎯")
            self.bot.send_message(
                chat_id,
                f"🎉✨ <b>{name}</b> — {streak} подряд! {render.FIRE * min(3, streak // 7 + 1)}",
            )
        except ApiError as error:
            print(f"праздник {chat_id}: {error.description}")

    def refresh_board(self, chat_id, message, day):
        message_id = message.get("message_id")
        if not message_id:
            return
        chat = self.store.chat(chat_id)
        profiles, day = self.service.chat_profiles(chat_id, day)
        try:
            self.bot.edit_message(
                chat_id,
                message_id,
                render.board_text(profiles, day, chat["title"]),
                keyboard=render.board_keyboard(profiles, day, self.app_url(chat_id)) if profiles else None,
            )
        except ApiError as error:
            if "message is not modified" not in (error.description or ""):
                print(f"доска {chat_id}: {error.description}")

    def on_dm_answer(self, query, data, message, chat_id, sender):
        callback_id = query["id"]
        user_id = sender.get("id")
        _, _, payload = data.partition(":")
        action, _, asked_day = payload.partition(":")
        if not user_id:
            self.bot.answer_callback_query(callback_id)
            return
        if chat_id != user_id:
            self.bot.answer_callback_query(callback_id, "Отвечай на свои кнопки в личке.", show_alert=True)
            return
        chats = self.store.chats_of(user_id)
        if not chats:
            self.bot.answer_callback_query(
                callback_id, "Сначала /join в чате с друзьями.", show_alert=True
            )
            return
        day = self.service.day_for(chats[0])
        if asked_day and asked_day != day:
            self.bot.answer_callback_query(
                callback_id, "Это вчерашний опрос — свежий придёт по расписанию.", show_alert=True
            )
            return
        changed = []
        try:
            if action in ("all", "none"):
                for habit in HABITS:
                    self.store.set_status(user_id, habit, day, 1 if action == "all" else 0, "dm")
                    if action == "all":
                        changed.append(habit)
            else:
                habit, sign = action[:-1], action[-1]
                if habit not in HABITS or sign not in "+-":
                    self.bot.answer_callback_query(callback_id)
                    return
                self.store.set_status(user_id, habit, day, 1 if sign == "+" else 0, "dm")
                if sign == "+":
                    changed.append(habit)
        except LockedCheck:
            self.bot.answer_callback_query(
                callback_id, "Сегодня был мат в чате — 🤐 закрыт до завтра.", show_alert=True
            )
            return
        self.store.mark_asked(user_id, day)
        profile = self.service.profile(user_id, day)
        text = render.dm_answer_text(profile, day)
        message_id = message.get("message_id")
        if message_id:
            try:
                self.bot.edit_message(chat_id, message_id, text, keyboard=render.dm_keyboard(day))
            except ApiError as error:
                if "message is not modified" not in (error.description or ""):
                    print(f"ответ в личке: {error.description}")
        self.bot.answer_callback_query(callback_id, "Записал ✅")
        if message_id:
            best = max(profile["habits"][habit]["streak"] for habit in HABITS)
            try:
                self.bot.set_reaction(chat_id, message_id, render.reaction(best))
            except ApiError as error:
                print(f"реакция {chat_id}: {error.description}")
        self.refresh_pins([chat["chat_id"] for chat in self.store.chats_of(user_id)])
        if changed:
            self.announce(user_id, changed, day)

    def announce(self, user_id, habits, day):
        """Сообщение в чаты: кто продлил огонёк, плюс кубик на вехе."""
        profile = self.service.profile(user_id, day)
        text = render.announce_text(profile, habits, day)
        for chat in self.store.chats_of(user_id):
            try:
                self.bot.send_message(chat["chat_id"], text)
            except ApiError as error:
                print(f"анонс {chat['chat_id']}: {error.description}")
        for habit in habits:
            if profile["habits"][habit]["streak"] in render.MILESTONES:
                try:
                    self.bot.send_dice(user_id)
                except ApiError as error:
                    print(f"кубик {user_id}: {error.description}")
                break

    # ---------- личка ----------
    def send_question(self, user_id, force=False):
        if not user_id:
            return
        user = self.store.user(user_id)
        if user is None:
            return
        chats = self.store.chats_of(user_id)
        if not chats:
            self.bot.send_message(
                user_id, "Ты пока не в игре: добавь меня в чат друзей и напиши там /join."
            )
            return
        tz = chats[0]["timezone"]
        day = logic.day_str(self.clock(tz).date())
        if self.store.was_asked(user_id, day) and not force:
            return
        if self.store.last_answer(user_id) == day and not force:
            return
        keyboard = render.dm_keyboard(day, self.app_url(user_id))
        self.bot.send_message(
            user_id,
            render.dm_question(day, user["name"]),
            keyboard=keyboard,
        )
        self.store.mark_asked(user_id, day)

    # ---------- мат ----------
    def watch_mat(self, chat, sender, text):
        chat_id = chat["chat_id"]
        user_id = sender.get("id")
        if not text or not user_id or not chat["mat_watch"]:
            return
        if not self.store.is_member(chat_id, user_id):
            return
        day = self.service.day_for(chat)
        if self.store.is_blocked(user_id, "mat", day):
            return
        if not MAT_RE.search(text):
            return
        self.store.block(user_id, "mat", day, chat_id)
        name = esc(display_name(sender))
        self.bot.send_message(
            chat_id,
            f"🚫🔥 {name}, мат в чате — огонёк «без мата» сгорел, счёт с завтрашнего дня.\n"
            f"<i>Отключить: /matwatch off</i>",
        )
        self.refresh_pins([chat_id])

    # ---------- ежедневные рассылки ----------
    def tick(self):
        for chat in self.store.chats():
            if not chat["is_group"]:
                continue
            self.tick_board(chat)
            self.tick_ask(chat)
            self.tick_reminders(chat)
            self.tick_losses(chat)

    def tick_reminders(self, chat):
        hour = chat["ask_hour"]
        if hour is None or not chat["dm_enabled"]:
            return
        local = self.clock(chat["timezone"])
        minutes = local.hour * 60 + local.minute
        base = int(hour) * 60
        stages = (
            ("first", base + 45),
            ("second", base + 120),
            ("last", base + 210),
        )
        stage = next((name for name, at in stages if minutes == at % 1440), None)
        if stage is None:
            return
        day = logic.day_str(local.date())
        for member in self.store.members(chat["chat_id"]):
            if not member["dm"]:
                continue
            user_id = member["user_id"]
            if self.store.last_answer(user_id) == day:
                continue
            if self.store.was_reminded(user_id, day, stage):
                continue
            try:
                self.bot.send_message(
                    user_id,
                    render.remind_text(stage, day, member["name"]),
                    keyboard=render.dm_keyboard(day, self.app_url(user_id)),
                )
                self.store.mark_reminded(user_id, day, stage)
            except ApiError as error:
                print(f"напоминание {user_id}: {error.description}")

    def tick_losses(self, chat):
        hour = chat["report_hour"]
        if hour is None:
            return
        local = self.clock(chat["timezone"])
        if local.hour != int(hour):
            return
        today = logic.day_str(local.date())
        yesterday = logic.day_str(local.date() - timedelta(days=1))
        for member in self.store.members(chat["chat_id"]):
            user_id = member["user_id"]
            if self.store.was_loss(user_id, today):
                continue
            if self.store.marked_any(user_id, yesterday):
                continue
            profile = self.service.profile(user_id, today, member["name"])
            best = max(profile["habits"][habit]["best"] for habit in HABITS)
            if best < 1:
                continue
            try:
                self.bot.send_message(
                    user_id,
                    render.streak_lost_text(member["name"], best, today),
                    keyboard=render.dm_keyboard(today, self.app_url(user_id)),
                )
                self.store.mark_loss(user_id, today)
            except ApiError as error:
                print(f"потеря стрика {user_id}: {error.description}")

    def tick_board(self, chat):
        hour = chat["report_hour"]
        if hour is None or not self.store.members(chat["chat_id"]):
            return
        local = self.clock(chat["timezone"])
        if local.hour != int(hour):
            return
        day = logic.day_str(local.date())
        if self.store.board_posted(chat["chat_id"], day):
            return
        try:
            self.post_board(chat["chat_id"], day)
        except ApiError as error:
            print(f"доска в {chat['chat_id']}: {error.description}")

    def tick_ask(self, chat):
        hour = chat["ask_hour"]
        if hour is None or not chat["dm_enabled"]:
            return
        local = self.clock(chat["timezone"])
        if local.hour != int(hour):
            return
        for member in self.store.members(chat["chat_id"]):
            if not member["dm"]:
                continue
            try:
                self.send_question(member["user_id"])
            except ApiError as error:
                print(f"опрос {member['user_id']}: {error.description}")
