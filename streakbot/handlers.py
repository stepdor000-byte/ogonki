import math
import os
import re
import threading
from datetime import timedelta

from . import logic, mat, motivation, render
from .logic import HABITS
from .render import esc
from .service import Service, local_now
from .storage import LockedCheck
from .telegram import ApiError, EFFECT_DISLIKE, EFFECT_FIRE, EFFECT_HEART, EFFECT_LIKE, EFFECT_PARTY

COMMAND_REACTIONS = {
    "/start": "🔥",
    "/help": "❤️",
    "/помощь": "❤️",
    "/join": "🎉",
    "/я": "🎉",
    "/habits": "👌",
    "/режим": "👌",
    "/привычки": "👌",
    "/status": "🏆",
    "/me": "🏆",
    "/стрик": "🏆",
    "/ask": "⚡",
    "/ответить": "⚡",
    "/pin": "👍",
    "/закрепить": "👍",
    "/checkin": "👀",
    "/доска": "👀",
    "/admin": "🫡",
    "/админ": "🫡",
    "/commands": "👀",
    "/команды": "👀",
    "/reset": "😢",
    "/сброс": "😢",
    "/обнулить": "😢",
    "/motivate": "🔥",
    "/мотивация": "🔥",
    "/dbbackup": "💾",
    "/dbrestore": "📥",
    "/leave": "😢",
    "/выйти": "😢",
    "/stop": "😴",
    "/стоп": "😴",
    "/asktime": "👌",
    "/опрос": "👌",
    "/settime": "👌",
    "/время": "👌",
    "/matwatch": "👌",
    "/мат": "👌",
}

MAT_REACTIONS = ("😱", "🤯", "🤬")
CASUAL_REACTIONS = ("👍", "🔥", "👀", "⚡", "🤩", "👏")


def pick_text_reaction(text):
    """Подбирает подходящую реакцию в зависимости от смысла сообщения."""
    low = (text or "").strip().lower()
    if not low:
        return "👀"
    if any(w in low for w in ("спасибо", "спс", "благодар", "люблю", "обожаю")):
        return "🥰"
    if any(w in low for w in ("круто", "класс", "супер", "кайф", "топ", "огонь", "отлично", "гуд")):
        return "❤️"
    if any(w in low for w in ("привет", "прив", "хай", "здаров", "ку ", "доброе", "добрый")) or low == "ку":
        return "🤗"
    if any(w in low for w in ("хах", "ахах", "лол", "ржу", ")))")):
        return "😁"
    if low.isdigit():
        return "💯"
    if any(w in low for w in ("блин", "жесть", "ужас", "сорвал", "сгорел", "груст", "печал")):
        return "😢"
    if "?" in low:
        return "🤔"
    return CASUAL_REACTIONS[sum(ord(ch) for ch in low) % len(CASUAL_REACTIONS)]


def resolve_webapp_url(env=None):
    source = os.environ if env is None else env
    direct = (source.get("WEBAPP_URL") or "").strip()
    if direct:
        return direct
    domain = (source.get("RAILWAY_PUBLIC_DOMAIN") or "").strip()
    if not domain:
        return ""
    if domain.startswith(("http://", "https://")):
        return domain
    return f"https://{domain}"


def parse_admin_ids(raw):
    ids = set()
    for part in str(raw or "").split(","):
        cleaned = part.strip()
        if cleaned.lstrip("-").isdigit():
            ids.add(int(cleaned))
    return ids


def parse_admin_usernames(raw):
    names = set()
    for part in str(raw or "").split(","):
        cleaned = part.strip().lstrip("@").lower()
        if cleaned:
            names.add(cleaned)
    return names


PM_HINT = "Это команда для чата с друзьями. Добавь меня в чат и напиши там /join."
ADMIN_PAGE_SIZE = 8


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
    def __init__(
        self,
        storage,
        bot,
        service=None,
        webapp_url="",
        clock=None,
        admin_ids=None,
        admin_usernames=None,
        async_io=False,
    ):
        self.store = storage
        self.bot = bot
        self.service = service or Service(storage)
        self.webapp_url = webapp_url
        self.clock = clock or local_now
        self.offset = None
        self.async_io = bool(async_io)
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
        self.admin_pending = {}
        self._last_message = None

    def _spawn(self, fn, *args, **kwargs):
        if not self.async_io:
            fn(*args, **kwargs)
            return

        def _runner():
            try:
                fn(*args, **kwargs)
            except Exception as error:
                print(f"фоновая задача {getattr(fn, '__name__', fn)}: {error!r}")

        threading.Thread(target=_runner, daemon=True).start()

    def custom_emojis(self):
        return self.store.custom_emojis()

    def is_admin(self, sender):
        if not sender:
            return False
        uid = sender.get("id")
        uname = (sender.get("username") or "").lstrip("@").lower()
        if uid in self.admin_ids:
            return True
        if uname and uname in self.admin_usernames:
            if uid:
                self.admin_ids.add(uid)
            return True
        return False

    def try_react(self, chat_id, message_id, emoji):
        if not message_id or not self.bot:
            return
        try:
            self.bot.set_reaction(chat_id, message_id, emoji)
        except ApiError as error:
            print(f"реакция {chat_id}: {error.description}")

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
        caption_cmd = (message.get("caption") or "").strip()
        if not text and caption_cmd.startswith("/"):
            text = caption_cmd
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

        # Ожидание ввода в админ-панели (число дней, премиум-эмодзи, объявление с фото или текстом)
        if is_private and user_id in self.admin_pending and self.is_admin(sender):
            if text.lower() in ("/cancel", "отмена"):
                self.try_react(chat_id, message.get("message_id"), "👌")
                self.admin_pending.pop(user_id, None)
                self.send_admin_home(chat_id)
                return
            if message.get("photo") or not text.startswith("/"):
                self.try_react(chat_id, message.get("message_id"), pick_text_reaction(text or message.get("caption") or "фото"))
                self.handle_admin_input(user_id, chat_id, message)
                return

        if not text.startswith("/"):
            if is_private:
                self.try_react(chat_id, message.get("message_id"), pick_text_reaction(text))
            else:
                self.watch_mat(chat, sender, text, message.get("message_id"))
            return

        head, _, arg = text.partition(" ")
        command = head.split("@")[0].lower()
        arg = arg.strip()
        self._last_message = message

        self.dispatch(chat, sender, command, arg, is_private, message.get("message_id"))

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
        "/habits": "habits",
        "/режим": "habits",
        "/привычки": "habits",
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
        "/admin": "admin",
        "/админ": "admin",
        "/commands": "commands",
        "/команды": "commands",
        "/reset": "reset",
        "/сброс": "reset",
        "/обнулить": "reset",
        "/motivate": "motivate",
        "/мотивация": "motivate",
        "/motivlist": "motivlist",
        "/updatepost": "updatepost",
        "/title": "title",
        "/титул": "title",
        "/nudge": "nudge",
        "/пнуть": "nudge",
        "/duel": "duel",
        "/дуэль": "duel",
        "/recap": "recap",
        "/итоги": "recap",
        "/dbbackup": "dbbackup",
        "/dbrestore": "dbrestore",
    }

    def dispatch(self, chat, sender, command, arg, is_private, message_id=None):
        action = self.COMMANDS.get(command)
        if action is None:
            if is_private:
                self.try_react(chat["chat_id"], message_id, "🤔")
            return False
        self._last_message_id = message_id
        react = COMMAND_REACTIONS.get(command)
        if react:
            self.try_react(chat["chat_id"], message_id, react)
        getattr(self, f"cmd_{action}")(chat, sender, arg, is_private)
        return True

    def cmd_help(self, chat, sender, arg, is_private):
        if is_private and arg.lower() == "mode":
            self.cmd_habits(chat, sender, "", is_private)
            return
        self.send_help(chat, is_private, sender=sender)

    def send_help(self, chat, is_private, sender=None):
        ce = self.custom_emojis()
        user_id = sender.get("id") if sender else (chat["chat_id"] if is_private else None)
        active = self.store.user_habits(user_id) if user_id and is_private else None
        in_game = bool(self.store.chats_of(user_id)) if user_id and is_private else True

        rows = []
        app_btn = self.app_button(
            chat_field(chat, "chat_id"), is_private, "Открыть приложение", custom=ce
        )
        if app_btn:
            rows.append([app_btn])
        invite = self.invite_url()
        if invite:
            rows.append(
                [render.btn("Добавить в чат", style="success", icon="chat", custom=ce, url=invite)]
            )
        if is_private:
            rows.append(
                [
                    render.btn("Мои привычки", icon="gear", custom=ce, callback_data="mode:open"),
                    render.btn("Мой стрик", icon="chart", custom=ce, callback_data="me:status"),
                ]
            )
            cmd_row = [render.btn("Команды", icon="cmd", custom=ce, callback_data="me:commands")]
            if self.is_admin(sender):
                cmd_row.append(
                    render.btn("Админ-команды", icon="admcmd", custom=ce, callback_data="adm:commands")
                )
            rows.append(cmd_row)
            if self.is_admin(sender):
                admin_url = self.app_url(chat_field(chat, "chat_id"), view="admin")
                if admin_url:
                    rows.append(
                        [
                            render.btn(
                                "Админ-панель",
                                style="primary",
                                icon="shield",
                                custom=ce,
                                web_app={"url": admin_url},
                            )
                        ]
                    )
                else:
                    rows.append(
                        [
                            render.btn(
                                "Админ-панель",
                                style="primary",
                                icon="shield",
                                custom=ce,
                                callback_data="adm:home",
                            )
                        ]
                    )
        keyboard = {"inline_keyboard": rows} if rows else None
        text = render.help_text(active_habits=active, in_game=in_game, custom=ce)
        self.bot.send_message(
            chat["chat_id"], text, keyboard=keyboard, effect_id=EFFECT_FIRE if is_private else None
        )

    def cmd_habits(self, chat, sender, arg, is_private):
        ce = self.custom_emojis()
        user_id = sender.get("id")
        if not user_id:
            return
        if not is_private:
            username = self.bot_username()
            kb = None
            if username:
                kb = {
                    "inline_keyboard": [
                        [
                            render.btn(
                                "Выбрать привычки в личке",
                                style="primary",
                                icon="gear",
                                custom=ce,
                                url=f"https://t.me/{username}?start=mode",
                            )
                        ]
                    ]
                }
            self.bot.send_message(
                chat["chat_id"],
                f"{render.em('gear', ce)} <b>Настройка привычек</b> — <i>выбери режим в личке с ботом, чтобы у каждой участницы были свои кнопки.</i>",
                keyboard=kb,
            )
            return
        active = self.store.user_habits(user_id)
        first = not self.store.habits_chosen(user_id)
        self.bot.send_message(
            chat["chat_id"],
            render.mode_text(active, display_name(sender), first_time=first, custom=ce),
            keyboard=render.mode_keyboard(active, include_back=True, custom=ce),
            effect_id=EFFECT_LIKE,
        )

    def bot_username(self):
        if getattr(self, "_username", None) is None:
            try:
                me = self.bot.get_me() if self.bot else {}
                self._username = (me.get("username") or "").strip()
            except ApiError:
                self._username = ""
        return self._username

    def invite_url(self):
        username = self.bot_username()
        return f"https://t.me/{username}?startgroup=true" if username else ""

    def app_button(self, chat_id, is_private, text="Открыть приложение", custom=None):
        if is_private:
            if not self.webapp_url:
                return None
            return render.btn(
                text,
                style="primary",
                icon="app",
                custom=custom,
                web_app={"url": self.app_url(chat_id)},
            )
        username = self.bot_username()
        if not username:
            return None
        return render.btn(
            text,
            style="primary",
            icon="app",
            custom=custom,
            url=f"https://t.me/{username}?start=app",
        )

    def cmd_join(self, chat, sender, arg, is_private):
        if is_private:
            self.bot.send_message(chat["chat_id"], PM_HINT)
            return
        if not sender.get("id"):
            return
        ce = self.custom_emojis()
        created = self.store.join(
            chat["chat_id"], sender["id"], display_name(sender), sender.get("username") or ""
        )
        name = esc(display_name(sender))
        if created:
            self.try_react(chat["chat_id"], getattr(self, "_last_message_id", None), "🎉")
            username = self.bot_username()
            kb = None
            if username:
                kb = {
                    "inline_keyboard": [
                        [
                            render.btn(
                                "Выбрать привычки (ПП / Маты)",
                                style="primary",
                                icon="gear",
                                custom=ce,
                                url=f"https://t.me/{username}?start=mode",
                            )
                        ]
                    ]
                }
            self.bot.send_message(
                chat["chat_id"],
                f"{render.em('fire', ce)} <b>{name}</b> <i>в игре!</i>\n\n"
                "<blockquote>Открой бота в личке и выбери, что тебе считать: <b>ПП и маты</b>, только <b>маты</b> или только <b>ПП</b>.\n"
                "<i>Вечерний опрос будет приходить в личку, а закреплённый лидерборд обновится сам.</i></blockquote>",
                keyboard=kb,
            )
            if not self.store.chat(chat["chat_id"])["pin_message_id"]:
                self.create_pinned_board(chat["chat_id"])
            else:
                self.refresh_pins([chat["chat_id"]])
        else:
            self.bot.send_message(
                chat["chat_id"],
                f"{render.em('check', ce)} <b>{name}</b> <i>уже в игре</i> — лидерборд обновляется в закрепе.",
            )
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
            self.bot.send_message(
                chat["chat_id"], f"<b>{esc(display_name(sender))}</b> <i>вышла из игры.</i>"
            )
            self.refresh_pins([chat["chat_id"]])
        else:
            self.bot.send_message(chat["chat_id"], "Тебя и не было в игре — напиши <code>/join</code>.")

    def cmd_status(self, chat, sender, arg, is_private):
        user_id = sender.get("id")
        if not user_id:
            return
        ce = self.custom_emojis()
        day = self.service.day_for(chat if chat_field(chat, "is_group") else None)
        profile = self.service.profile(user_id, day, display_name(sender))
        kb = None
        if is_private:
            kb = {
                "inline_keyboard": [
                    [
                        render.btn("Мои привычки", style="primary", icon="gear", custom=ce, callback_data="mode:open"),
                        render.btn("Отметить сегодня", style="success", icon="fire", custom=ce, callback_data="me:ask"),
                    ],
                    [
                        render.btn("Обнулить стрик", style="danger", icon="cross", custom=ce, callback_data="reset:open"),
                    ],
                ]
            }
        self.bot.send_message(
            chat["chat_id"],
            render.status_text(profile, day, custom=ce),
            keyboard=kb,
            effect_id=(EFFECT_HEART if profile["total"] > 0 else EFFECT_LIKE) if is_private else None,
        )

    def create_pinned_board(self, chat_id, notify_error=False):
        """Создаёт единственный лидерборд для чата, сохраняет его ID и закрепляет."""
        chat = self.store.chat(chat_id)
        if not chat:
            return None, None
        text, keyboard = self.leaderboard_payload(chat)
        message = self.bot.send_message(chat_id, text, keyboard=keyboard)
        msg_id = message["message_id"]
        self.store.update_chat(chat_id, pin_message_id=msg_id)
        pin_err = None
        try:
            self.bot.pin_chat_message(chat_id, msg_id, notify=False)
        except ApiError as error:
            pin_err = error.description
            if notify_error:
                self.bot.send_message(
                    chat_id,
                    f"Не смог закрепить: {esc(error.description)}. Сделай меня админом чата и повтори <code>/pin</code>.",
                )
        return msg_id, pin_err

    def cmd_pin(self, chat, sender, arg, is_private):
        chat_id = chat["chat_id"]
        if is_private:
            self.bot.send_message(chat_id, PM_HINT)
            return
        if not self.store.members(chat_id):
            self.bot.send_message(chat_id, "Пока некого показывать — пусть все напишут <code>/join</code>.")
            return
        _, pin_err = self.create_pinned_board(chat_id, notify_error=True)
        if not pin_err:
            self.bot.send_message(chat_id, "<i>Единый лидерборд закреплён и теперь будет обновляться сам.</i>")

    def cmd_board_hour(self, chat, sender, arg, is_private):
        self.bot.send_message(
            chat["chat_id"],
            "Лидерборд теперь один — закрепи его командой <code>/pin</code> (или в админ-панели), и он будет обновляться сам.\n"
            "<i>Настроить время вечернего опроса в личке:</i> <code>/asktime 20</code>",
        )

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
            what = "дневной лидерборд" if field == "report_hour" else "опрос в личке"
            self.bot.send_message(chat_id, f"{what} выключен.")
            return
        if not lowered:
            what = "Лидерборд" if field == "report_hour" else "Опрос в личке"
            if current is None:
                self.bot.send_message(chat_id, f"{what} выключен.")
            else:
                self.bot.send_message(chat_id, f"{what}: каждый день в <code>{int(current):02d}:00</code>.")
            return
        try:
            hour = int(lowered)
        except ValueError:
            hour = -1
        if not 0 <= hour <= 23:
            self.bot.send_message(chat_id, "Часы от 0 до 23. Например: <code>/settime 20</code>")
            return
        self.store.update_chat(chat_id, **{field: hour})
        what = "лидерборд" if field == "report_hour" else "опрос в личку"
        self.bot.send_message(chat_id, f"Ок, каждый день в <code>{hour:02d}:00</code> пришлю {what}.")
        self.refresh_pins([chat_id])

    def cmd_matwatch(self, chat, sender, arg, is_private):
        chat_id = chat["chat_id"]
        if is_private:
            self.bot.send_message(chat_id, "Это настройка чата: напиши её в чате с друзьями.")
            return
        lowered = arg.lower()
        if lowered in ("on", "вкл", "1"):
            self.store.update_chat(chat_id, mat_watch=1)
            self.bot.send_message(chat_id, "Ловлю мат в чате: огонёк «Без мата» сгорает у тех, кто его отслеживает.")
            return
        if lowered in ("off", "выкл", "0"):
            self.store.update_chat(chat_id, mat_watch=0)
            self.bot.send_message(chat_id, "Мат больше не отслеживаю — только отметки в личке.")
            return
        state = "включено" if self.store.chat(chat_id)["mat_watch"] else "выключено"
        self.bot.send_message(chat_id, f"Отслеживание мата {state}. Переключить: <code>/matwatch on|off</code>")

    def cmd_ask(self, chat, sender, arg, is_private):
        if not is_private:
            self.bot.send_message(chat["chat_id"], "Опрос приходит в личку — напиши мне туда <code>/ask</code>.")
            return
        self.send_question(sender.get("id"), force=True)

    def cmd_stop(self, chat, sender, arg, is_private):
        user_id = sender.get("id")
        if not user_id:
            return
        self.store.set_dm(user_id, False)
        self.bot.send_message(
            chat["chat_id"],
            "Ок, опрос в личку больше не присылаю. Вернуть — <code>/ask</code>.",
            effect_id=EFFECT_LIKE if is_private else None,
        )

    def cmd_commands(self, chat, sender, arg, is_private):
        ce = self.custom_emojis()
        self.bot.send_message(
            chat["chat_id"],
            render.commands_text(custom=ce),
            effect_id=EFFECT_LIKE if is_private else None,
        )

    def cmd_reset(self, chat, sender, arg, is_private):
        user_id = sender.get("id")
        if not user_id:
            return
        if not is_private:
            self.bot.send_message(
                chat["chat_id"],
                "Обнулить свой стрик можно только в личке с ботом — напиши туда <code>/reset</code>.",
            )
            return
        self.send_reset_menu(chat["chat_id"], user_id, display_name(sender))

    def send_reset_menu(self, chat_id, user_id, name=None, message_id=None):
        ce = self.custom_emojis()
        day = self.service.day_for()
        profile = self.service.profile(user_id, day, name)
        text = render.reset_choose_text(profile, custom=ce)
        kb = render.reset_choose_keyboard(profile, custom=ce)
        if message_id:
            try:
                self.bot.edit_message(chat_id, message_id, text, keyboard=kb)
                return
            except ApiError:
                pass
        self.bot.send_message(chat_id, text, keyboard=kb, effect_id=EFFECT_DISLIKE)

    def cmd_motivate(self, chat, sender, arg, is_private):
        if is_private:
            if not self.is_admin(sender):
                self.send_motivation(chat["chat_id"])
                return
            sent = self.send_motivation_to_all()
            self.bot.send_message(
                chat["chat_id"],
                f"{render.em('check', self.custom_emojis())} Мотивация отправлена в <b>{sent}</b> чатов.",
                effect_id=EFFECT_LIKE,
            )
            return
        self.send_motivation(chat["chat_id"])

    def send_motivation(self, chat_id, seed=None, legendary=None, rarity=None):
        ce = self.custom_emojis()
        item = motivation.pick_motivation(seed=seed, legendary=legendary, rarity=rarity)
        text = render.motivation_text(item, custom=ce)
        is_private = int(chat_id) > 0
        item_rarity = item.get("rarity") or ("legendary" if item.get("legendary") else "common")
        img = item.get("image_path")
        if item_rarity == "legendary":
            try:
                self.bot.send_dice(chat_id, emoji="🎰")
            except ApiError as error:
                print(f"мотивация анимация {chat_id}: {error.description}")
            msg = None
            if img and hasattr(self.bot, "send_photo"):
                try:
                    msg = self.bot.send_photo(
                        chat_id,
                        img,
                        caption=text,
                        effect_id=EFFECT_PARTY if is_private else None,
                    )
                except ApiError as error:
                    print(f"мотивация фото {chat_id}: {error.description}")
            if msg is None:
                msg = self.bot.send_message(
                    chat_id, text, effect_id=EFFECT_PARTY if is_private else None
                )
            if isinstance(msg, dict) and msg.get("message_id"):
                self.try_react(chat_id, msg["message_id"], "🏆")
            return item

        effect = None
        if is_private:
            effect = EFFECT_HEART if item_rarity == "epic" else EFFECT_FIRE
        msg = None
        if img and hasattr(self.bot, "send_photo"):
            try:
                msg = self.bot.send_photo(chat_id, img, caption=text, effect_id=effect)
            except ApiError as error:
                print(f"мотивация фото {chat_id}: {error.description}")
        if msg is None:
            msg = self.bot.send_message(chat_id, text, effect_id=effect)
        react_emoji = (item.get("rarity_meta") or {}).get("reaction")
        if react_emoji and isinstance(msg, dict) and msg.get("message_id"):
            self.try_react(chat_id, msg["message_id"], react_emoji)
        return item

    def send_motivation_catalog(self, chat_id):
        ce = self.custom_emojis()
        items = motivation.all_motivations()
        chunks = render.motivation_catalog_chunks(items, custom=ce)
        for chunk in chunks:
            self.bot.send_message(chat_id, chunk)
        return len(items)

    def send_update_preview(self, admin_chat_id):
        ce = self.custom_emojis()
        self.bot.send_message(
            admin_chat_id,
            render.update_announcement_text(custom=ce),
            keyboard=render.update_preview_keyboard(custom=ce),
            effect_id=EFFECT_PARTY,
        )

    def publish_update_post(self):
        ce = self.custom_emojis()
        text = render.update_announcement_text(custom=ce)
        groups = [c for c in self.store.chats() if c["is_group"]]
        sent = 0
        for g in groups:
            btn = self.app_button(g["chat_id"], is_private=False, text="Открыть Liquid Glass мини-апп", custom=ce)
            kb = {"inline_keyboard": [[btn]]} if btn else None
            try:
                self.bot.send_message(g["chat_id"], text, keyboard=kb)
                sent += 1
            except ApiError as error:
                print(f"пост обновления {g['chat_id']}: {error.description}")
        return sent

    def cmd_updatepost(self, chat, sender, arg, is_private):
        if not self.is_admin(sender):
            self.bot.send_message(chat["chat_id"], "Доступ только для администратора.")
            return
        target = sender.get("id") if not is_private else chat["chat_id"]
        self.send_update_preview(target)
        if not is_private:
            self.bot.send_message(chat["chat_id"], "Скинул превью поста об обновлении тебе в личку 📩")

    def cmd_motivlist(self, chat, sender, arg, is_private):
        if not self.is_admin(sender):
            self.bot.send_message(chat["chat_id"], "Доступ только для администратора.")
            return
        target = sender.get("id") if not is_private else chat["chat_id"]
        self.send_motivation_catalog(target)
        if not is_private:
            self.bot.send_message(chat["chat_id"], "Отправил всю базу мотиваций (40 шт.) тебе в личку 📩")

    def send_db_backup(self, admin_chat_id):
        ce = self.custom_emojis()
        raw = self.store.backup_to_bytes()
        stats = self.store.stats_summary()
        day = self.service.day_for()
        fname = f"streaks-{day}.db"
        caption = (
            f"💾 <b>Резервная копия базы Огоньков</b> (<code>{day}</code>)\n\n"
            f"<blockquote>👥 Участников: <b>{stats['members']}</b>\n"
            f"💬 Групп: <b>{stats['chats']}</b>\n"
            f"🔥 Отметок в истории: <b>{stats['entries']}</b>\n"
            f"✨ Премиум-эмодзи: <b>{stats['emojis']}</b></blockquote>\n\n"
            "<i>Чтобы перенести на другой сервер — отправь этот файл новому боту в ЛС с подписью</i> "
            "<code>/dbrestore</code> <i>(или ответь на него командой</i> <code>/dbrestore</code><i>).</i>"
        )
        self.bot.send_document(admin_chat_id, raw, filename=fname, caption=caption)
        return stats

    def cmd_dbbackup(self, chat, sender, arg, is_private):
        if not self.is_admin(sender):
            self.bot.send_message(chat["chat_id"], "Доступ только для администратора.")
            return
        target = sender.get("id") if not is_private else chat["chat_id"]
        self.send_db_backup(target)
        if not is_private:
            self.bot.send_message(chat["chat_id"], "Скинул файл базы <code>streaks.db</code> тебе в личку 💾")

    def cmd_dbrestore(self, chat, sender, arg, is_private):
        if not self.is_admin(sender):
            self.bot.send_message(chat["chat_id"], "Доступ только для администратора.")
            return
        if not is_private:
            self.bot.send_message(chat["chat_id"], "Восстановление базы работает только в личке с ботом.")
            return
        msg = self._last_message or {}
        doc = msg.get("document")
        if not doc and isinstance(msg.get("reply_to_message"), dict):
            doc = msg["reply_to_message"].get("document")
        if not doc or not doc.get("file_id"):
            self.bot.send_message(
                chat["chat_id"],
                "📥 <b>Как восстановить базу:</b>\n"
                "Отправь мне файл <code>streaks.db</code> с подписью <code>/dbrestore</code> "
                "<i>или ответь командой</i> <code>/dbrestore</code> <i>на сообщение с файлом базы.</i>",
            )
            return
        try:
            raw = self.bot.download_file(doc["file_id"])
            stats = self.store.restore_from_bytes(raw)
        except (ApiError, ValueError, OSError) as error:
            self.bot.send_message(chat["chat_id"], f"❌ Не удалось восстановить базу: <code>{esc(str(error))}</code>")
            return
        self._spawn(self.refresh_all_pins)
        ce = self.custom_emojis()
        self.bot.send_message(
            chat["chat_id"],
            f"{render.em('check', ce)} <b>База данных полностью восстановлена!</b>\n\n"
            f"<blockquote>👥 Участников: <b>{stats['members']}</b>\n"
            f"💬 Групп: <b>{stats['chats']}</b>\n"
            f"🔥 Отметок в истории: <b>{stats['entries']}</b>\n"
            f"✨ Премиум-эмодзи: <b>{stats['emojis']}</b></blockquote>\n\n"
            "<i>Все огоньки, титулы, чаты и премиум-эмодзи на месте. Закреплённые лидерборды обновляются.</i>",
            effect_id=EFFECT_PARTY,
        )

    def cmd_title(self, chat, sender, arg, is_private):
        user_id = sender.get("id")
        if not user_id:
            return
        if not is_private:
            self.bot.send_message(
                chat["chat_id"],
                "Выбрать красивый титул можно в личке с ботом (<code>/title</code>) или в приложении во вкладке «Профиль».",
            )
            return
        ce = self.custom_emojis()
        day = self.service.day_for()
        profile = self.service.profile(user_id, day, display_name(sender))
        self.bot.send_message(
            chat["chat_id"],
            render.title_choose_text(profile, custom=ce),
            keyboard=render.title_choose_keyboard(profile, custom=ce),
            effect_id=EFFECT_LIKE,
        )

    def nudge_user(self, from_user_id, from_name, target_user_id, chat_id=None):
        if int(from_user_id) == int(target_user_id):
            raise ValueError("себя пинать не нужно")
        chats = self.store.chats_of(target_user_id)
        chat = next((c for c in chats if c["chat_id"] == chat_id), chats[0] if chats else None)
        day = self.service.day_for(chat)
        if self.store.last_answer(target_user_id) == day:
            raise ValueError("уже отметилась сегодня")
        if self.store.was_nudged(from_user_id, target_user_id, day):
            raise ValueError("ты уже пинал(а) её сегодня")
        target = self.store.user(target_user_id)
        if not target or not target["dm"]:
            raise ValueError("у игрока не открыта личка с ботом")
        ce = self.custom_emojis()
        self.bot.send_message(
            target_user_id,
            render.nudge_dm_text(from_name, target["name"], day, custom=ce),
            keyboard=self.dm_keyboard_for(target_user_id, day),
            effect_id=EFFECT_FIRE,
        )
        self.store.mark_nudged(from_user_id, target_user_id, day)
        return target["name"]

    def cmd_nudge(self, chat, sender, arg, is_private):
        if is_private:
            self.bot.send_message(chat["chat_id"], "Команда <code>/nudge</code> работает в групповом чате или через приложение.")
            return
        chat_id = chat["chat_id"]
        day = self.service.day_for(chat)
        ce = self.custom_emojis()
        members = self.store.members(chat_id)
        pending = [
            m for m in members
            if m["user_id"] != sender.get("id") and self.store.last_answer(m["user_id"]) != day
        ]
        self.bot.send_message(
            chat_id,
            render.nudge_menu_text(pending, custom=ce),
            keyboard=render.nudge_menu_keyboard(pending, custom=ce),
        )

    def create_duel_challenge(self, chat_id, challenger_id, opponent_id, habit="both"):
        if int(challenger_id) == int(opponent_id):
            raise ValueError("нельзя вызвать на дуэль самого себя")
        if habit not in ("both", "pp", "mat"):
            habit = "both"
        chat = self.store.chat(chat_id)
        day = self.service.day_for(chat)
        end_day = logic.day_str(logic.to_date(day) + timedelta(days=6))
        existing = self.store.duels_for_chat(chat_id, statuses=("pending", "active"))
        pair = {int(challenger_id), int(opponent_id)}
        for d in existing:
            if {d["challenger_id"], d["opponent_id"]} == pair:
                raise ValueError("между вами уже идёт дуэль или висит вызов")
        row = self.store.create_duel(chat_id, int(challenger_id), int(opponent_id), habit, day, end_day)
        summary = self.service.duel_summary(row, day)
        ce = self.custom_emojis()
        msg = self.bot.send_message(
            chat_id,
            render.duel_invite_text(summary, custom=ce),
            keyboard=render.duel_invite_keyboard(row["id"], custom=ce),
        )
        if isinstance(msg, dict) and msg.get("message_id"):
            self.store.update_duel(row["id"], message_id=msg["message_id"])
        return summary

    def cmd_duel(self, chat, sender, arg, is_private):
        if is_private:
            self.bot.send_message(
                chat["chat_id"],
                "Вызвать на дуэль можно в групповом чате (ответом на сообщение подруги: <code>/duel</code>) или прямо в приложении во вкладке «Чаты».",
            )
            return
        chat_id = chat["chat_id"]
        reply = (self._last_message or {}).get("reply_to_message") or {}
        target = reply.get("from") or {}
        opp_id = target.get("id")
        if not opp_id or target.get("is_bot"):
            self.bot.send_message(
                chat_id,
                "⚔️ Чтобы вызвать подругу на дуэль на 7 дней, ответь на её сообщение командой <code>/duel</code> "
                "(или <code>/duel pp</code> / <code>/duel mat</code>). Также дуэли можно кидать в приложении!",
            )
            return
        self.store.join(chat_id, sender["id"], display_name(sender), sender.get("username") or "")
        self.store.join(chat_id, opp_id, display_name(target), target.get("username") or "")
        low = arg.lower()
        habit = "pp" if low in ("pp", "пп") else ("mat" if low in ("mat", "мат", "маты") else "both")
        try:
            self.create_duel_challenge(chat_id, sender["id"], opp_id, habit=habit)
        except ValueError as err:
            self.bot.send_message(chat_id, f"⚔️ {esc(str(err).capitalize())}.")

    def send_weekly_recap(self, chat_id, day=None):
        ce = self.custom_emojis()
        recap = self.service.weekly_recap(chat_id, day)
        self.bot.send_message(chat_id, render.weekly_recap_text(recap, custom=ce))
        return recap

    def cmd_recap(self, chat, sender, arg, is_private):
        if is_private:
            if not self.is_admin(sender):
                self.bot.send_message(chat["chat_id"], "Итоги недели приходят в групповой чат по воскресеньям.")
                return
            groups = [c for c in self.store.chats() if c["is_group"]]
            for g in groups:
                try:
                    self.send_weekly_recap(g["chat_id"])
                except ApiError as error:
                    print(f"итоги {g['chat_id']}: {error.description}")
            self.bot.send_message(
                chat["chat_id"],
                f"{render.em('check', self.custom_emojis())} Итоги недели отправлены в <b>{len(groups)}</b> чатов.",
                effect_id=EFFECT_LIKE,
            )
            return
        self.send_weekly_recap(chat["chat_id"])

    def send_motivation_to_all(self, chat_id=None, legendary=None):
        if chat_id is not None:
            self.send_motivation(int(chat_id), legendary=legendary)
            return 1
        groups = [c for c in self.store.chats() if c["is_group"]]
        sent = 0
        for group in groups:
            try:
                self.send_motivation(group["chat_id"], legendary=legendary)
                sent += 1
            except ApiError as error:
                print(f"мотивация {group['chat_id']}: {error.description}")
        return sent

    def cmd_admin(self, chat, sender, arg, is_private):
        if not is_private:
            self.bot.send_message(chat["chat_id"], "Админ-панель работает только в личке с ботом.")
            return
        if not self.is_admin(sender):
            self.bot.send_message(chat["chat_id"], "Доступ только для администратора.")
            return
        self.admin_pending.pop(sender.get("id"), None)
        self.send_admin_home(chat["chat_id"])

    # ---------- лидерборд и клавиатуры ----------
    def dm_keyboard_for(self, user_id, day):
        profile = self.service.profile(user_id, day)
        return render.dm_keyboard(
            day,
            self.app_url(user_id),
            states=profile["habits"],
            active_habits=profile["active_habits"],
            custom=self.custom_emojis(),
        )

    def app_url(self, chat_id=None, view=None):
        if not self.webapp_url:
            return None
        url = self.webapp_url
        params = []
        if chat_id is not None:
            params.append(f"chat={chat_id}")
        if view:
            params.append(f"view={view}")
        if not params:
            return url
        separator = "&" if "?" in url else "?"
        return f"{url}{separator}{'&'.join(params)}"

    def leaderboard_payload(self, chat):
        chat_id = chat["chat_id"]
        profiles, day = self.service.chat_profiles(chat_id)
        updated = self.clock(chat["timezone"]).strftime("%H:%M")
        ce = self.custom_emojis()
        team = self.service.chat_team_streak(chat_id, day)
        text = render.leaderboard_text(
            profiles,
            day,
            chat["title"],
            updated_at=updated,
            ask_hour=chat["ask_hour"],
            custom=ce,
            team_streak=team,
        )
        btn = self.app_button(chat_id, is_private=False, text="Открыть бота и приложение", custom=ce)
        keyboard = {"inline_keyboard": [[btn]]} if btn else None
        return text, keyboard

    def post_board(self, chat_id, day=None):
        chat = self.store.chat(chat_id)
        _, day = self.service.chat_profiles(chat_id, day)
        text, keyboard = self.leaderboard_payload(chat)
        self.bot.send_message(chat_id, text, keyboard=keyboard)
        self.store.mark_board(chat_id, day)

    def refresh_pins(self, chat_ids):
        refreshed = 0
        for chat_id in chat_ids:
            chat = self.store.chat(chat_id)
            if not chat or not chat["pin_message_id"]:
                continue
            if not self.store.members(chat_id):
                continue
            text, keyboard = self.leaderboard_payload(chat)
            try:
                self.bot.edit_message(chat_id, chat["pin_message_id"], text, keyboard=keyboard)
                refreshed += 1
            except ApiError as error:
                if "message is not modified" not in (error.description or ""):
                    print(f"пин {chat_id}: {error.description}")
        return refreshed

    def refresh_all_pins(self):
        group_ids = [c["chat_id"] for c in self.store.chats() if c["is_group"]]
        return self.refresh_pins(group_ids)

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
            self.bot.answer_callback_query(
                callback_id,
                "Отмечай в личке — опрос приходит каждый вечер в 20:00.",
                show_alert=True,
            )
        elif data.startswith("d:"):
            self.on_dm_answer(query, data, message, chat_id, sender)
        elif data.startswith("mode:"):
            self.on_mode_callback(query, data, message, chat_id, sender)
        elif data.startswith("me:"):
            self.on_me_callback(query, data, message, chat_id, sender)
        elif data.startswith("reset:"):
            self.on_reset_callback(query, data, message, chat_id, sender)
        elif data.startswith("title:"):
            self.on_title_callback(query, data, message, chat_id, sender)
        elif data.startswith("nudge:"):
            self.on_nudge_callback(query, data, message, chat_id, sender)
        elif data.startswith("duel:"):
            self.on_duel_callback(query, data, message, chat_id, sender)
        elif data.startswith("adm:"):
            self.on_admin_callback(query, data, message, chat_id, sender)
        else:
            self.bot.answer_callback_query(callback_id)

    def on_me_callback(self, query, data, message, chat_id, sender):
        callback_id = query["id"]
        user_id = sender.get("id")
        action = data.split(":", 1)[1]
        if not user_id or chat_id != user_id:
            self.bot.answer_callback_query(callback_id)
            return
        self.bot.answer_callback_query(callback_id)
        if action == "status":
            day = self.service.day_for()
            profile = self.service.profile(user_id, day, display_name(sender))
            ce = self.custom_emojis()
            kb = {
                "inline_keyboard": [
                    [
                        render.btn("Мои привычки", style="primary", icon="gear", custom=ce, callback_data="mode:open"),
                        render.btn("Отметить сегодня", style="success", icon="fire", custom=ce, callback_data="me:ask"),
                    ],
                    [
                        render.btn("Обнулить стрик", style="danger", icon="cross", custom=ce, callback_data="reset:open"),
                    ],
                ]
            }
            self.bot.send_message(
                chat_id,
                render.status_text(profile, day, custom=ce),
                keyboard=kb,
                effect_id=EFFECT_HEART if profile["total"] > 0 else EFFECT_LIKE,
            )
        elif action == "ask":
            self.send_question(user_id, force=True)
        elif action == "commands":
            ce = self.custom_emojis()
            self.bot.send_message(
                chat_id,
                render.commands_text(custom=ce),
                effect_id=EFFECT_LIKE,
            )

    def on_reset_callback(self, query, data, message, chat_id, sender):
        callback_id = query["id"]
        user_id = sender.get("id")
        if not user_id or chat_id != user_id:
            self.bot.answer_callback_query(callback_id, "Обнулить свой стрик можно только в личке.", show_alert=True)
            return
        parts = data.split(":")
        action = parts[1] if len(parts) > 1 else ""
        which = parts[2] if len(parts) > 2 else ""
        message_id = message.get("message_id")
        ce = self.custom_emojis()
        day = self.service.day_for()

        if action == "open":
            self.bot.answer_callback_query(callback_id)
            self.send_reset_menu(chat_id, user_id, display_name(sender))
            return

        if action == "cancel":
            self.bot.answer_callback_query(callback_id, "Отменено 👍")
            if message_id:
                try:
                    self.bot.edit_message(
                        chat_id,
                        message_id,
                        f"{render.em('check', ce)} <b>Отменено</b> — <i>твои огоньки на месте.</i>",
                    )
                except ApiError:
                    pass
                self.try_react(chat_id, message_id, "👍")
            return

        if action == "ask" and which in ("mat", "pp", "all"):
            profile = self.service.profile(user_id, day, display_name(sender))
            self.bot.answer_callback_query(callback_id)
            if message_id:
                self.bot.edit_message(
                    chat_id,
                    message_id,
                    render.reset_confirm_text(which, profile, custom=ce),
                    keyboard=render.reset_confirm_keyboard(which, custom=ce),
                )
            return

        if action == "confirm" and which in ("mat", "pp", "all"):
            self.store.clear_streak(user_id, None if which == "all" else which)
            self.refresh_pins([c["chat_id"] for c in self.store.chats_of(user_id)])
            what = "все огоньки" if which == "all" else f"огонёк «{render.HABIT_TITLE[which]}»"
            self.bot.answer_callback_query(callback_id, "Обнулено до 0")
            if message_id:
                try:
                    self.bot.edit_message(
                        chat_id,
                        message_id,
                        f"{render.em('cross', ce)} <b>Стрик обнулён до 0</b>\n"
                        f"<blockquote>Сброшены {what}. <i>Лидерборд обновлён — можно начать новую серию в любой день.</i></blockquote>",
                    )
                except ApiError:
                    pass
                self.try_react(chat_id, message_id, "😢")
            return

        self.bot.answer_callback_query(callback_id)

    def on_mode_callback(self, query, data, message, chat_id, sender):
        callback_id = query["id"]
        user_id = sender.get("id")
        if not user_id or chat_id != user_id:
            self.bot.answer_callback_query(callback_id, "Настрой привычки в личке с ботом.", show_alert=True)
            return
        self.store.upsert_user(user_id, display_name(sender), sender.get("username") or "")
        choice = data.split(":", 1)[1]
        ce = self.custom_emojis()
        message_id = message.get("message_id")

        if choice == "open":
            active = self.store.user_habits(user_id)
            self.bot.answer_callback_query(callback_id)
            self.bot.send_message(
                chat_id,
                render.mode_text(active, display_name(sender), custom=ce),
                keyboard=render.mode_keyboard(active, include_back=True, custom=ce),
                effect_id=EFFECT_LIKE,
            )
            return

        if choice == "done":
            self.bot.answer_callback_query(callback_id, "Готово ✅")
            self.send_help({"chat_id": chat_id, "is_group": 0}, True, sender=sender)
            return

        chosen = [h for h in choice.split(",") if h in HABITS]
        if not chosen:
            self.bot.answer_callback_query(callback_id)
            return
        active = self.store.set_user_habits(user_id, chosen)
        self.refresh_pins([c["chat_id"] for c in self.store.chats_of(user_id)])
        if message_id:
            try:
                self.bot.edit_message(
                    chat_id,
                    message_id,
                    render.mode_text(active, display_name(sender), custom=ce),
                    keyboard=render.mode_keyboard(active, include_back=True, custom=ce),
                )
            except ApiError as error:
                if "message is not modified" not in (error.description or ""):
                    print(f"mode {chat_id}: {error.description}")
        self.try_react(chat_id, message_id, "👍")
        self.bot.answer_callback_query(callback_id, "Привычки сохранены ✅")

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
        active = self.store.user_habits(user_id)
        changed = []
        try:
            if action in ("all", "none"):
                for habit in active:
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
                callback_id, "Сегодня был мат в чате — огонёк закрыт до завтра.", show_alert=True
            )
            return
        self.store.mark_asked(user_id, day)
        self.store.mark_dm_answered(user_id, day)
        # Мгновенно отвечаем на нажатие (без лага на стороне Telegram!)
        self.bot.answer_callback_query(callback_id, "Записал ✅")
        ce = self.custom_emojis()
        profile = self.service.profile(user_id, day)
        text = render.dm_answer_text(profile, day, custom=ce)
        message_id = message.get("message_id")
        if message_id:
            try:
                self.bot.edit_message(
                    chat_id, message_id, text, keyboard=self.dm_keyboard_for(user_id, day)
                )
            except ApiError as error:
                if "message is not modified" not in (error.description or ""):
                    print(f"ответ в личке: {error.description}")

        chat_ids = [chat["chat_id"] for chat in self.store.chats_of(user_id)]

        def _after_checkin():
            if message_id:
                if action == "none":
                    self.try_react(chat_id, message_id, "😢")
                else:
                    best = max((profile["habits"][habit]["streak"] for habit in active), default=0)
                    self.try_react(chat_id, message_id, render.reaction(best))
            self.refresh_pins(chat_ids)
            if changed:
                self.announce(user_id, changed, day)

        self._spawn(_after_checkin)

    def on_title_callback(self, query, data, message, chat_id, sender):
        callback_id = query["id"]
        user_id = sender.get("id")
        if not user_id or chat_id != user_id:
            self.bot.answer_callback_query(callback_id)
            return
        parts = data.split(":")
        action = parts[1] if len(parts) > 1 else ""
        key = parts[2] if len(parts) > 2 else ""
        day = self.service.day_for()
        profile = self.service.profile(user_id, day, display_name(sender))
        if action == "clear":
            self.store.set_user_title(user_id, "")
            self.bot.answer_callback_query(callback_id, "Титул снят")
        elif action == "set":
            unlocked = {t["key"] for t in profile["titles"] if t["unlocked"]}
            if key not in unlocked:
                self.bot.answer_callback_query(callback_id, "Этот титул ещё закрыт 🔒", show_alert=True)
                return
            self.store.set_user_title(user_id, key)
            self.bot.answer_callback_query(callback_id, f"Надет титул {logic.title_badge(key)} ✨")
        else:
            self.bot.answer_callback_query(callback_id)
            return
        updated = self.service.profile(user_id, day, display_name(sender))
        ce = self.custom_emojis()
        message_id = message.get("message_id")
        if message_id:
            try:
                self.bot.edit_message(
                    chat_id,
                    message_id,
                    render.title_choose_text(updated, custom=ce),
                    keyboard=render.title_choose_keyboard(updated, custom=ce),
                )
            except ApiError:
                pass
        self._spawn(self.refresh_pins, [c["chat_id"] for c in self.store.chats_of(user_id)])

    def on_nudge_callback(self, query, data, message, chat_id, sender):
        callback_id = query["id"]
        from_id = sender.get("id")
        try:
            target_id = int(data.split(":", 1)[1])
        except (ValueError, IndexError):
            self.bot.answer_callback_query(callback_id)
            return
        try:
            name = self.nudge_user(from_id, display_name(sender), target_id, chat_id=chat_id)
            self.bot.answer_callback_query(callback_id, f"Пинг отправлен {name} в личку 👋", show_alert=True)
        except ValueError as err:
            self.bot.answer_callback_query(callback_id, str(err).capitalize(), show_alert=True)
        except ApiError:
            self.bot.answer_callback_query(callback_id, "Не удалось написать игроку в личку.", show_alert=True)

    def on_duel_callback(self, query, data, message, chat_id, sender):
        callback_id = query["id"]
        user_id = sender.get("id")
        parts = data.split(":")
        action = parts[1] if len(parts) > 1 else ""
        try:
            duel_id = int(parts[2])
        except (ValueError, IndexError):
            self.bot.answer_callback_query(callback_id)
            return
        row = self.store.duel(duel_id)
        if not row or row["status"] != "pending":
            self.bot.answer_callback_query(callback_id, "Этот вызов уже неактуален.", show_alert=True)
            return
        if user_id != row["opponent_id"]:
            self.bot.answer_callback_query(callback_id, "Ответить на вызов может только тот, кого вызвали!", show_alert=True)
            return
        ce = self.custom_emojis()
        chat = self.store.chat(row["chat_id"])
        day = self.service.day_for(chat)
        message_id = message.get("message_id")
        if action == "accept":
            end_day = logic.day_str(logic.to_date(day) + timedelta(days=6))
            self.store.update_duel(duel_id, status="active", start_day=day, end_day=end_day)
            summary = self.service.duel_summary(self.store.duel(duel_id), day)
            self.bot.answer_callback_query(callback_id, "Дуэль началась! ⚔️")
            if message_id:
                try:
                    self.bot.edit_message(chat_id, message_id, render.duel_active_text(summary, custom=ce))
                except ApiError:
                    pass
                self.try_react(chat_id, message_id, "🔥")
        elif action == "decline":
            self.store.update_duel(duel_id, status="declined")
            self.bot.answer_callback_query(callback_id, "Вызов отклонён")
            if message_id:
                try:
                    self.bot.edit_message(
                        chat_id,
                        message_id,
                        f"⚔️ <b>{esc(display_name(sender))}</b> <i>отклонила вызов на дуэль.</i>",
                    )
                except ApiError:
                    pass
        else:
            self.bot.answer_callback_query(callback_id)

    def announce(self, user_id, habits, day):
        """Сообщение в чаты: кто продлил огонёк, плюс эффект и кубик на вехе."""
        ce = self.custom_emojis()
        profile = self.service.profile(user_id, day)
        text = render.announce_text(profile, habits, day, custom=ce)
        for chat in self.store.chats_of(user_id):
            try:
                self.bot.send_message(chat["chat_id"], text)
            except ApiError as error:
                print(f"анонс {chat['chat_id']}: {error.description}")
        for habit in habits:
            streak = profile["habits"][habit]["streak"]
            if streak in render.MILESTONES:
                try:
                    self.bot.send_message(
                        user_id,
                        f"{render.em('crown', ce)} <b>Новая веха!</b>\n"
                        f"<blockquote>{render.em(habit, ce)} <b>{render.HABIT_TITLE[habit]}</b> — "
                        f"уже {render.tiktok_fire(streak, ce)} подряд! Так держать!</blockquote>",
                        effect_id=EFFECT_PARTY if streak >= 7 else EFFECT_FIRE,
                    )
                except ApiError as error:
                    print(f"веха {user_id}: {error.description}")
                try:
                    self.bot.send_dice(user_id)
                except ApiError as error:
                    print(f"кубик {user_id}: {error.description}")
                break

    # ---------- админ-панель ----------
    def send_admin_home(self, chat_id, message_id=None):
        ce = self.custom_emojis()
        users_count = len(self.store.all_users())
        chats_count = sum(1 for c in self.store.chats() if c["is_group"])
        text = render.admin_home_text(users_count, chats_count, len(ce), custom=ce)
        admin_app_url = self.app_url(chat_id, view="admin")
        kb = render.admin_home_keyboard(custom=ce, admin_app_url=admin_app_url)
        if message_id:
            try:
                self.bot.edit_message(chat_id, message_id, text, keyboard=kb)
                return
            except ApiError:
                pass
        self.bot.send_message(chat_id, text, keyboard=kb, effect_id=EFFECT_LIKE)

    def send_admin_users(self, chat_id, page=0, message_id=None):
        ce = self.custom_emojis()
        day = self.service.day_for()
        all_rows = self.store.all_users()
        total = len(all_rows)
        pages = max(1, math.ceil(total / ADMIN_PAGE_SIZE))
        page = max(0, min(page, pages - 1))
        chunk = all_rows[page * ADMIN_PAGE_SIZE : (page + 1) * ADMIN_PAGE_SIZE]
        profiles = [self.service.profile(row["user_id"], day, row["name"]) for row in chunk]
        text = render.admin_users_text(total, page, pages, custom=ce)
        kb = render.admin_users_keyboard(profiles, page, pages, custom=ce)
        if message_id:
            try:
                self.bot.edit_message(chat_id, message_id, text, keyboard=kb)
                return
            except ApiError:
                pass
        self.bot.send_message(chat_id, text, keyboard=kb, effect_id=EFFECT_LIKE)

    def send_admin_user(self, chat_id, target_id, message_id=None, notice=""):
        ce = self.custom_emojis()
        day = self.service.day_for()
        profile = self.service.profile(target_id, day)
        chats = self.store.chats_of(target_id)
        text = render.admin_user_text(profile, chats, custom=ce)
        if notice:
            text = notice + "\n\n" + text
        kb = render.admin_user_keyboard(
            target_id, blocked_mat=profile["habits"]["mat"]["blocked"], custom=ce
        )
        if message_id:
            try:
                self.bot.edit_message(chat_id, message_id, text, keyboard=kb)
                return
            except ApiError:
                pass
        self.bot.send_message(chat_id, text, keyboard=kb, effect_id=EFFECT_LIKE)

    def on_admin_callback(self, query, data, message, chat_id, sender):
        callback_id = query["id"]
        if not self.is_admin(sender):
            self.bot.answer_callback_query(callback_id, "Доступ только для администратора.", show_alert=True)
            return
        admin_id = sender["id"]
        message_id = message.get("message_id")
        parts = data.split(":")
        action = parts[1] if len(parts) > 1 else "home"
        ce = self.custom_emojis()
        day = self.service.day_for()

        if action == "home":
            self.admin_pending.pop(admin_id, None)
            self.bot.answer_callback_query(callback_id)
            self.send_admin_home(chat_id, message_id)
            return

        if action == "commands":
            self.bot.answer_callback_query(callback_id)
            admin_url = self.app_url(chat_id, view="admin")
            kb = None
            if admin_url:
                kb = {
                    "inline_keyboard": [
                        [
                            render.btn(
                                "Открыть админку в приложении",
                                style="primary",
                                icon="shield",
                                custom=ce,
                                web_app={"url": admin_url},
                            )
                        ]
                    ]
                }
            self.bot.send_message(
                chat_id,
                render.admin_commands_text(custom=ce),
                keyboard=kb,
                effect_id=EFFECT_LIKE,
            )
            return

        if action == "users":
            page = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else 0
            self.bot.answer_callback_query(callback_id)
            self.send_admin_users(chat_id, page, message_id)
            return

        if action == "u" and len(parts) > 2:
            target_id = int(parts[2])
            self.admin_pending.pop(admin_id, None)
            self.bot.answer_callback_query(callback_id)
            self.send_admin_user(chat_id, target_id, message_id)
            return

        if action == "pick" and len(parts) > 3:
            target_id, habit = int(parts[2]), parts[3]
            if habit not in HABITS:
                self.bot.answer_callback_query(callback_id)
                return
            profile = self.service.profile(target_id, day)
            self.bot.answer_callback_query(callback_id)
            self.bot.edit_message(
                chat_id,
                message_id,
                render.admin_pick_streak_text(profile, habit, custom=ce),
                keyboard=render.admin_pick_streak_keyboard(target_id, habit, custom=ce),
            )
            return

        if action == "set" and len(parts) > 4:
            target_id, habit, days_count = int(parts[2]), parts[3], int(parts[4])
            if habit not in HABITS:
                self.bot.answer_callback_query(callback_id)
                return
            self.store.set_streak(target_id, habit, days_count, day)
            self.refresh_all_pins()
            user = self.store.user(target_id)
            name = esc(user["name"] if user else str(target_id))
            notice = (
                f"{render.em('check', ce)} Игроку <b>{name}</b> (<code>{target_id}</code>) "
                f"установлен огонёк <b>{render.HABIT_TITLE[habit]}</b>: {render.tiktok_fire(days_count, ce)}."
            )
            self.bot.answer_callback_query(callback_id, f"Установлено: {days_count} дн. ✅")
            self.try_react(chat_id, message_id, "✅")
            self.send_admin_user(chat_id, target_id, message_id, notice=notice)
            return

        if action == "input" and len(parts) > 3:
            target_id, habit = int(parts[2]), parts[3]
            self.admin_pending[admin_id] = {"kind": "streak", "target_id": target_id, "habit": habit}
            self.bot.answer_callback_query(callback_id)
            self.bot.send_message(
                chat_id,
                f"{render.em('gear', ce)} Отправь число дней для <b>{render.HABIT_TITLE.get(habit, habit)}</b> "
                f"(игрок <code>{target_id}</code>), например <code>5</code> или <code>0</code>.\n"
                "<i>Для отмены напиши</i> <code>/cancel</code>.",
            )
            return

        if action == "del" and len(parts) > 3:
            target_id, which = int(parts[2]), parts[3]
            if which == "all":
                self.store.clear_streak(target_id)
                what = "все огоньки"
            elif which in HABITS:
                self.store.clear_streak(target_id, which)
                what = f"огонёк «{render.HABIT_TITLE[which]}»"
            else:
                self.bot.answer_callback_query(callback_id)
                return
            self.refresh_all_pins()
            user = self.store.user(target_id)
            name = esc(user["name"] if user else str(target_id))
            notice = (
                f"{render.em('check', ce)} У игрока <b>{name}</b> (<code>{target_id}</code>) "
                f"удалены {what}. <i>Лидерборды обновлены.</i>"
            )
            self.bot.answer_callback_query(callback_id, "Удалено ✅")
            self.send_admin_user(chat_id, target_id, message_id, notice=notice)
            return

        if action == "block" and len(parts) > 3:
            target_id, flag = int(parts[2]), parts[3] == "1"
            if flag:
                self.store.block(target_id, "mat", day)
                notice = f"🚫 Игроку <code>{target_id}</code> выставлен блок за мат на сегодня."
            else:
                self.store.unblock(target_id, "mat", day)
                notice = f"{render.em('check', ce)} С игрока <code>{target_id}</code> снят блок за мат."
            self.refresh_all_pins()
            self.bot.answer_callback_query(callback_id, "Обновлено ✅")
            self.send_admin_user(chat_id, target_id, message_id, notice=notice)
            return

        if action == "mode" and len(parts) > 3:
            target_id = int(parts[2])
            chosen = [h for h in parts[3].split(",") if h in HABITS]
            if chosen:
                active = self.store.set_user_habits(target_id, chosen)
                self.refresh_all_pins()
                notice = (
                    f"{render.em('check', ce)} Игроку <code>{target_id}</code> изменён режим: "
                    f"{render.habits_summary(active, ce)}."
                )
                self.bot.answer_callback_query(callback_id, "Режим обновлён ✅")
                self.send_admin_user(chat_id, target_id, message_id, notice=notice)
            else:
                self.bot.answer_callback_query(callback_id)
            return

        if action == "refresh":
            count = self.refresh_all_pins()
            self.bot.answer_callback_query(callback_id, f"Обновлено закрепов: {count} ✅", show_alert=True)
            return

        if action == "askall":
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
                        self.send_question(uid, force=True)
                        sent += 1
                    except ApiError:
                        pass
            self.bot.answer_callback_query(callback_id, f"Опрос отправлен: {sent} чел. ✅", show_alert=True)
            return

        if action == "chats":
            groups = [c for c in self.store.chats() if c["is_group"]]
            self.bot.answer_callback_query(callback_id)
            self.bot.edit_message(
                chat_id,
                message_id,
                render.admin_chats_text(groups, self.store, custom=ce),
                keyboard={"inline_keyboard": [[render.btn("В меню админа", callback_data="adm:home")]]},
            )
            return

        if action == "broadcast":
            self.admin_pending[admin_id] = {"kind": "broadcast"}
            self.bot.answer_callback_query(callback_id)
            self.bot.send_message(
                chat_id,
                f"{render.em('spark', ce)} <b>Объявление во все чаты</b>\n"
                "<i>Отправь текст или фото с подписью следующим сообщением — бот разошлёт его во все подключённые группы.</i>\n"
                "<i>Для отмены:</i> <code>/cancel</code>",
            )
            return

        if action == "motivate":
            groups = [c for c in self.store.chats() if c["is_group"]]
            self.bot.answer_callback_query(callback_id)
            self.bot.edit_message(
                chat_id,
                message_id,
                render.admin_motivate_text(
                    groups, auto_enabled=motivation.AUTO_MOTIVATION_ENABLED, custom=ce
                ),
                keyboard=render.admin_motivate_keyboard(groups, custom=ce),
            )
            return

        if action == "motivlist":
            self.bot.answer_callback_query(callback_id, "Отправляю все 40 карточек 📋")
            self.send_motivation_catalog(admin_id)
            return

        if action == "updatepost":
            self.bot.answer_callback_query(callback_id, "Скинул пост тебе в ЛС на проверку 📩")
            self.send_update_preview(admin_id)
            return

        if action == "dbbackup":
            self.bot.answer_callback_query(callback_id, "Готовлю файл базы streaks.db 💾")
            self.send_db_backup(admin_id)
            return

        if action == "pubupdate":
            sent = self.publish_update_post()
            self.bot.answer_callback_query(callback_id, f"Пост отправлен в {sent} чатов 🚀", show_alert=True)
            return

        if action == "recap":
            groups = [c for c in self.store.chats() if c["is_group"]]
            sent = 0
            for g in groups:
                try:
                    self.send_weekly_recap(g["chat_id"])
                    sent += 1
                except ApiError:
                    pass
            self.bot.answer_callback_query(callback_id, f"Итоги недели отправлены: {sent} чатов 📊", show_alert=True)
            return

        if action == "motchat" and len(parts) > 2:
            if parts[2] == "leg" and len(parts) > 3:
                target = parts[3]
                if target == "me":
                    self.send_motivation(admin_id, legendary=True)
                    self.bot.answer_callback_query(callback_id, "🏆 Легендарная (Мак) отправлена в личку!")
                else:
                    self.send_motivation(int(target), legendary=True)
                    self.bot.answer_callback_query(
                        callback_id, "🏆 Легендарная (Мак) отправлена в чат!", show_alert=True
                    )
                return
            target = parts[2]
            if target == "me":
                self.send_motivation(admin_id)
                self.bot.answer_callback_query(callback_id, "Тест отправлен тебе в личку 🔥")
            elif target == "all":
                sent = self.send_motivation_to_all()
                self.bot.answer_callback_query(
                    callback_id, f"Мотивация отправлена во все чаты ({sent}) 🔥", show_alert=True
                )
            else:
                self.send_motivation(int(target))
                self.bot.answer_callback_query(callback_id, "Мотивация отправлена в выбранный чат 🔥", show_alert=True)
            return

        if action == "emojis":
            self.admin_pending.pop(admin_id, None)
            self.bot.answer_callback_query(callback_id)
            self.bot.edit_message(
                chat_id,
                message_id,
                render.admin_emojis_text(ce),
                keyboard=render.admin_emojis_keyboard(ce),
            )
            return

        if action == "em" and len(parts) > 2:
            slot = parts[2]
            if slot not in render.EMOJI_SLOTS:
                self.bot.answer_callback_query(callback_id)
                return
            self.admin_pending[admin_id] = {"kind": "emoji", "slot": slot}
            self.bot.answer_callback_query(callback_id)
            _, desc = render.EMOJI_SLOTS[slot]
            self.bot.send_message(
                chat_id,
                f"{render.em('spark', ce)} <b>Премиум-эмодзи · {desc}</b>\n\n"
                "<blockquote>Отправь в ответ <b>один премиум-эмодзи</b> из любого своего пака (или его числовой <code>custom_emoji_id</code>).\n"
                "<i>Чтобы вернуть обычный эмодзи — напиши</i> <code>сброс</code>. <i>Отмена:</i> <code>/cancel</code>.</blockquote>",
            )
            return

        if action == "emreset":
            self.store.clear_custom_emojis()
            self.refresh_all_pins()
            ce = self.custom_emojis()
            self.bot.answer_callback_query(callback_id, "Эмодзи сброшены на обычные ✅")
            self.bot.edit_message(
                chat_id,
                message_id,
                render.admin_emojis_text(ce),
                keyboard=render.admin_emojis_keyboard(ce),
            )
            return

        self.bot.answer_callback_query(callback_id)

    def handle_admin_input(self, admin_id, chat_id, message):
        task = self.admin_pending.get(admin_id)
        if not task:
            return
        text = (message.get("text") or "").strip()
        ce = self.custom_emojis()
        kind = task["kind"]

        if kind == "streak":
            if not text.isdigit() or int(text) > 3650:
                self.bot.send_message(
                    chat_id, "Введи целое число от <code>0</code> до <code>3650</code> (или <code>/cancel</code>)."
                )
                return
            days_count = int(text)
            target_id = task["target_id"]
            habit = task["habit"]
            day = self.service.day_for()
            self.store.set_streak(target_id, habit, days_count, day)
            self.admin_pending.pop(admin_id, None)
            self.refresh_all_pins()
            user = self.store.user(target_id)
            name = esc(user["name"] if user else str(target_id))
            notice = (
                f"{render.em('check', ce)} Игроку <b>{name}</b> (<code>{target_id}</code>) "
                f"установлен огонёк <b>{render.HABIT_TITLE[habit]}</b>: {render.tiktok_fire(days_count, ce)}."
            )
            self.send_admin_user(chat_id, target_id, notice=notice)
            return

        if kind == "broadcast":
            self.admin_pending.pop(admin_id, None)
            groups = [c for c in self.store.chats() if c["is_group"]]
            photos = message.get("photo") or []
            photo_id = photos[-1]["file_id"] if photos else None
            caption_raw = (message.get("caption") or "").strip() if photo_id else text
            formatted = render.broadcast_text(caption_raw, custom=ce) if caption_raw else ""
            sent = 0
            for group in groups:
                try:
                    if photo_id and hasattr(self.bot, "send_photo"):
                        self.bot.send_photo(group["chat_id"], photo_id, caption=formatted)
                    else:
                        self.bot.send_message(group["chat_id"], formatted)
                    sent += 1
                except ApiError as error:
                    print(f"рассылка {group['chat_id']}: {error.description}")
            self.bot.send_message(
                chat_id,
                f"{render.em('check', ce)} Объявление отправлено в <b>{sent}</b> из {len(groups)} чатов.",
                keyboard={"inline_keyboard": [[render.btn("В меню админа", callback_data="adm:home")]]},
            )
            return

        if kind == "emoji":
            slot = task["slot"]
            if text.lower() in ("сброс", "reset", "0", "-"):
                self.store.clear_custom_emojis(slot)
                self.admin_pending.pop(admin_id, None)
                self.refresh_all_pins()
                ce = self.custom_emojis()
                self.bot.send_message(
                    chat_id,
                    f"{render.em('check', ce)} Слот <code>{slot}</code> сброшен на обычный эмодзи.",
                    keyboard=render.admin_emojis_keyboard(ce),
                )
                return
            entities = message.get("entities") or []
            emoji_id = next(
                (ent.get("custom_emoji_id") for ent in entities if ent.get("type") == "custom_emoji" and ent.get("custom_emoji_id")),
                None,
            )
            if not emoji_id and text.isdigit() and len(text) >= 10:
                emoji_id = text
            if not emoji_id:
                self.bot.send_message(
                    chat_id,
                    "Не нашёл премиум-эмодзи в сообщении. Отправь именно анимированный/премиум эмодзи из пака или его числовой ID (или <code>/cancel</code>).",
                )
                return
            self.store.set_custom_emoji(slot, emoji_id)
            self.admin_pending.pop(admin_id, None)
            self.refresh_all_pins()
            ce = self.custom_emojis()
            self.bot.send_message(
                chat_id,
                f"{render.em('check', ce)} Премиум-эмодзи для <b>{render.EMOJI_SLOTS[slot][1]}</b> сохранён: "
                f"{render.em(slot, ce)} (<code>{esc(emoji_id)}</code>).",
                keyboard=render.admin_emojis_keyboard(ce),
            )
            return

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
                user_id, "Ты пока не в игре: добавь меня в чат друзей и напиши там <code>/join</code>."
            )
            return
        tz = chats[0]["timezone"]
        day = logic.day_str(self.clock(tz).date())
        if self.store.was_asked(user_id, day) and not force:
            return
        if self.store.last_answer(user_id) == day and not force:
            return
        ce = self.custom_emojis()
        profile = self.service.profile(user_id, day, user["name"])
        keyboard = self.dm_keyboard_for(user_id, day)
        self.bot.send_message(
            user_id,
            render.dm_question(
                day,
                user["name"],
                active_habits=profile["active_habits"],
                states=profile["habits"],
                custom=ce,
            ),
            keyboard=keyboard,
            effect_id=EFFECT_FIRE,
        )
        self.store.mark_asked(user_id, day)

    # ---------- мат ----------
    def watch_mat(self, chat, sender, text, message_id=None):
        chat_id = chat["chat_id"]
        user_id = sender.get("id")
        if not text or not user_id or not chat["mat_watch"]:
            return
        if not self.store.is_member(chat_id, user_id):
            return
        if "mat" not in self.store.user_habits(user_id):
            return
        day = self.service.day_for(chat)
        if self.store.is_blocked(user_id, "mat", day):
            return
        if not mat.has_mat(text, self.store.mat_words()):
            return
        ce = self.custom_emojis()
        name = display_name(sender)
        username = sender.get("username") or ""
        strikes = self.store.add_mat_warning(user_id, day)
        if strikes == 1:
            self.store.log_mat_event(chat_id, user_id, day, "warn")
            self.try_react(chat_id, message_id, "🤯")
            self.bot.send_message(
                chat_id,
                render.mat_warning_text(user_id, name, username, custom=ce),
            )
            return
        self.store.log_mat_event(chat_id, user_id, day, "burn")
        self.store.block(user_id, "mat", day, chat_id)
        self.try_react(chat_id, message_id, MAT_REACTIONS[user_id % len(MAT_REACTIONS)])
        self.bot.send_message(
            chat_id,
            render.mat_burned_text(user_id, name, username, custom=ce),
        )
        self._spawn(self.refresh_pins, [c["chat_id"] for c in self.store.chats_of(user_id)])

    # ---------- ежедневные рассылки ----------
    def tick(self):
        for chat in self.store.chats():
            if not chat["is_group"]:
                continue
            self.tick_board(chat)
            self.tick_motivation(chat)
            self.tick_ask(chat)
            self.tick_reminders(chat)
            self.tick_losses(chat)
            self.tick_duels(chat)
            self.tick_recap(chat)

    def tick_duels(self, chat):
        day = self.service.day_for(chat)
        finished = self.service.settle_duels(chat["chat_id"], day)
        ce = self.custom_emojis()
        for duel in finished:
            try:
                self.bot.send_message(chat["chat_id"], render.duel_finished_text(duel, custom=ce))
            except ApiError as error:
                print(f"дуэль итог {chat['chat_id']}: {error.description}")

    def tick_recap(self, chat):
        """Воскресные итоги недели в 20:30–20:59 локального времени чата."""
        if not self.store.members(chat["chat_id"]):
            return
        local = self.clock(chat["timezone"])
        if local.weekday() != 6 or local.hour != 20 or local.minute < 30:
            return
        iso_year, iso_week, _ = local.date().isocalendar()
        week_key = f"{iso_year}-W{iso_week:02d}"
        if self.store.was_recapped(chat["chat_id"], week_key):
            return
        try:
            self.send_weekly_recap(chat["chat_id"], day=logic.day_str(local.date()))
            self.store.mark_recapped(chat["chat_id"], week_key)
        except ApiError as error:
            print(f"итоги недели {chat['chat_id']}: {error.description}")

    def tick_motivation(self, chat):
        if not motivation.AUTO_MOTIVATION_ENABLED:
            return
        if chat_field(chat, "motiv_hour") is None or not self.store.members(chat["chat_id"]):
            return
        local = self.clock(chat["timezone"])
        day = logic.day_str(local.date())
        if motivation.AUTO_MOTIVATION_START_DATE and day < motivation.AUTO_MOTIVATION_START_DATE:
            return
        now_minutes = local.hour * 60 + local.minute
        slot = motivation.due_slot(chat["chat_id"], day, now_minutes)
        if slot is None:
            return
        if self.store.was_motivated(chat["chat_id"], day, slot=slot):
            return
        try:
            self.send_motivation(chat["chat_id"], seed=f"{chat['chat_id']}:{day}:{slot}")
            self.store.mark_motivated(chat["chat_id"], day, slot=slot)
        except ApiError as error:
            print(f"мотивация {chat['chat_id']}: {error.description}")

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
        stage = next((name for name, at in stages if 0 <= (minutes - at % 1440) % 1440 < 15), None)
        if stage is None:
            return
        day = logic.day_str(local.date())
        ce = self.custom_emojis()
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
                    render.remind_text(stage, day, member["name"], custom=ce),
                    keyboard=self.dm_keyboard_for(user_id, day),
                    effect_id=EFFECT_HEART if stage == "first" else EFFECT_FIRE,
                )
                self.store.mark_reminded(user_id, day, stage)
            except ApiError as error:
                print(f"напоминание {user_id}: {error.description}")

    def tick_losses(self, chat):
        hour = chat["ask_hour"] if chat["ask_hour"] is not None else chat["report_hour"]
        if hour is None:
            return
        local = self.clock(chat["timezone"])
        if local.hour != int(hour):
            return
        today = logic.day_str(local.date())
        yesterday = logic.day_str(local.date() - timedelta(days=1))
        ce = self.custom_emojis()
        for member in self.store.members(chat["chat_id"]):
            user_id = member["user_id"]
            if self.store.was_loss(user_id, today):
                continue
            if self.store.marked_any(user_id, yesterday):
                continue
            profile = self.service.profile(user_id, today, member["name"])
            active = profile["active_habits"]
            best = max((profile["habits"][habit]["best"] for habit in active), default=0)
            if best < 1:
                continue
            try:
                self.bot.send_message(
                    user_id,
                    render.streak_lost_text(member["name"], best, today, custom=ce),
                    keyboard=self.dm_keyboard_for(user_id, today),
                    effect_id=EFFECT_DISLIKE,
                )
                self.store.mark_loss(user_id, today)
            except ApiError as error:
                print(f"потеря стрика {user_id}: {error.description}")

    def tick_board(self, chat):
        """Не шлёт новых лидербордов каждый день — только обновляет единственный закреплённый."""
        if not chat["pin_message_id"] or not self.store.members(chat["chat_id"]):
            return
        hour = chat["ask_hour"] if chat["ask_hour"] is not None else 20
        local = self.clock(chat["timezone"])
        if local.hour != int(hour):
            return
        day = logic.day_str(local.date())
        if self.store.board_posted(chat["chat_id"], day):
            return
        self.refresh_pins([chat["chat_id"]])
        self.store.mark_board(chat["chat_id"], day)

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
