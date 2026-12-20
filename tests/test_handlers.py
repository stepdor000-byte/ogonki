from datetime import datetime

import pytest

from streakbot.handlers import BotApp, resolve_webapp_url
from streakbot.service import Service
from streakbot.storage import Storage
from streakbot.telegram import Bot

CHAT = {"id": -1001, "type": "supergroup", "title": "Друзья"}
OTHER = {"id": -1002, "type": "supergroup", "title": "Класс"}
DAY = "2026-11-27"


class Clock:
    def __init__(self, hour=9, minute=0):
        self.hour = hour
        self.minute = minute

    def __call__(self, tz):
        return datetime(2026, 11, 27, self.hour, self.minute)


class FakeBot:
    def __init__(self):
        self.sent = []
        self.edits = []
        self.answers = []
        self.pins = []
        self.dices = []

    def send_dice(self, chat_id, emoji="🎯"):
        self.dices.append({"chat_id": chat_id, "emoji": emoji})
        return {"message_id": 900 + len(self.dices)}

    def set_reaction(self, chat_id, message_id, emoji="🔥"):
        self.reactions = getattr(self, "reactions", [])
        self.reactions.append({"chat_id": chat_id, "message_id": message_id, "emoji": emoji})
        return {"ok": True}

    def get_me(self):
        return {"username": "test_bot", "id": 1}

    def send_message(self, chat_id, text, keyboard=None, effect_id=None):
        self.sent.append({"chat_id": chat_id, "text": text, "keyboard": keyboard, "effect_id": effect_id})
        return {"message_id": 500 + len(self.sent)}

    def send_photo(self, chat_id, photo, caption="", keyboard=None, filename="photo.jpg", effect_id=None):
        self.photos = getattr(self, "photos", [])
        self.photos.append(
            {
                "chat_id": chat_id,
                "photo": photo,
                "caption": caption,
                "filename": filename,
                "effect_id": effect_id,
            }
        )
        return {"message_id": 700 + len(self.photos)}

    def edit_message(self, chat_id, message_id, text, keyboard=None):
        self.edits.append(
            {"chat_id": chat_id, "message_id": message_id, "text": text, "keyboard": keyboard}
        )
        return {}

    def pin_chat_message(self, chat_id, message_id, notify=False):
        self.pins.append((chat_id, message_id))
        return True

    def answer_callback_query(self, callback_id, text=None, show_alert=False):
        self.answers.append({"id": callback_id, "text": text, "alert": show_alert})
        return {}


@pytest.fixture
def env():
    store = Storage(":memory:")
    bot = FakeBot()
    clock = Clock()
    service = Service(store, clock=clock)
    app = BotApp(store, bot, service=service, webapp_url="https://app.example/", clock=clock)
    return store, bot, app, clock


def message(user_id, text, name="Миша", chat=CHAT):
    return {
        "update_id": 1,
        "message": {
            "message_id": 10,
            "chat": chat,
            "from": {"id": user_id, "first_name": name},
            "text": text,
        },
    }


def private(user_id, text, name="Миша"):
    return message(user_id, text, name, {"id": user_id, "type": "private"})


def press(user_id, data, chat=CHAT, start=77):
    return {
        "update_id": 2,
        "callback_query": {
            "id": f"cb-{user_id}-{data}",
            "from": {"id": user_id, "first_name": "Аня"},
            "data": data,
            "message": {"message_id": start, "chat": chat},
        },
    }


def dm_press(user_id, data, start=91):
    return press(user_id, data, {"id": user_id, "type": "private"}, start)


def test_join_announces_and_posts_leaderboard(env):
    store, bot, app, _ = env
    app.handle(message(7, "/join"))
    assert store.is_member(CHAT["id"], 7)
    texts = " ".join(item["text"] for item in bot.sent)
    assert "в игре" in texts
    board = bot.sent[-1]
    assert "общий лидерборд" in board["text"]
    assert "Правильное питание" in board["text"]
    assert "Без мата" in board["text"]
    assert "27.11" not in board["text"]
    assert "всего" not in board["text"]
    buttons = [btn for row in board["keyboard"]["inline_keyboard"] for btn in row]
    assert buttons[0]["url"] == "https://t.me/test_bot?start=app"
    assert not any("web_app" in btn for btn in buttons)
    assert not any(btn.get("callback_data", "").startswith("t:") for btn in buttons)


def test_chat_buttons_never_mark_anyone(env):
    store, bot, app, _ = env
    app.handle(message(7, "/join"))
    app.handle(message(8, "/join", "Аня"))
    app.handle(press(7, "t:mat:7"))
    app.handle(press(8, "t:mat:7"))

    assert store.streak_days(7, "mat") == set()
    assert bot.answers[-1]["alert"] is True
    assert "в личке" in bot.answers[-1]["text"]


def test_stranger_press_asks_to_join(env):
    store, bot, app, _ = env
    app.handle(message(7, "/join"))
    app.handle(dm_press(9, f"d:all:{DAY}", start=70))
    assert bot.answers[-1]["alert"] is True
    assert "join" in bot.answers[-1]["text"]


def test_streak_is_shared_between_chats(env):
    store, bot, app, _ = env
    app.handle(message(7, "/join"))
    app.handle(message(7, "/join", chat=OTHER))
    app.handle(dm_press(7, f"d:mat+:{DAY}"))
    app.handle(message(7, "/checkin", chat=OTHER))

    assert "🔥 <b>1</b>" in bot.sent[-1]["text"]


def test_dm_mark_shows_card_in_chat_and_toggles(env):
    store, bot, app, _ = env
    app.handle(message(7, "/join"))
    before = len(bot.sent)
    app.handle(dm_press(7, f"d:mat+:{DAY}"))

    assert store.streak_days(7, "mat") == {DAY}
    assert "🔥 <b>1</b>" in bot.edits[-1]["text"]
    card = bot.sent[-1]
    assert len(bot.sent) == before + 1
    assert card["chat_id"] == CHAT["id"]
    assert "продлила огонёк" in card["text"]
    assert "<b>Миша</b>" in card["text"]
    assert "🔥 <b>1</b>" in card["text"]

    app.handle(dm_press(7, f"d:mat-:{DAY}"))
    assert store.streak_days(7, "mat") == set()
    dm_edits = [e for e in bot.edits if e["chat_id"] == 7]
    assert "не отмечено" in dm_edits[-1]["text"]
    assert bot.edits[-1]["chat_id"] == CHAT["id"]


def test_dm_answer_goes_only_to_private_chat(env):
    store, bot, app, _ = env
    app.handle(message(7, "/join"))
    app.handle(private(7, "/ask"))
    app.handle(press(7, f"d:mat+:{DAY}", {"id": 7, "type": "private"}, start=91))

    assert bot.sent[-1]["chat_id"] == CHAT["id"]
    assert "продлила огонёк" in bot.sent[-1]["text"]
    assert all("callback_data\": \"t:" not in str(item.get("keyboard")) for item in bot.sent)


def test_pin_command_pins_leaderboard_and_keeps_it_fresh(env):
    store, bot, app, _ = env
    app.handle(message(7, "/join"))
    app.handle(message(7, "/pin"))

    assert any("общий лидерборд" in item["text"] for item in bot.sent)
    pinned_id = store.chat(CHAT["id"])["pin_message_id"]
    assert bot.pins and bot.pins[-1][1] == pinned_id

    app.handle(dm_press(7, f"d:pp+:{DAY}"))
    assert bot.edits[-1]["message_id"] == pinned_id
    assert "🥑" in bot.edits[-1]["text"]


def test_mat_watch_warns_first_then_burns_on_second(env):
    store, bot, app, _ = env
    app.handle(message(7, "/join"))

    # Обычные слова с похожими слогами НЕ должны считаться матом
    before_safe = len(bot.sent)
    for safe in (
        "пойду раслабляться вечером",
        "надо расслабляться и не оскорблять никого",
        "употреблять воду полезно, купил за 100 рубля корабля",
        "ребёнок хочет хлебать суп, тебе и себе тоже",
        "страхуй жизнь, художник любит вебинар и команду",
    ):
        app.handle(message(7, safe))
    assert len(bot.sent) == before_safe
    assert store.mat_warning_count(7, DAY) == 0
    assert not store.is_blocked(7, "mat", DAY)

    # 1-й мат за день -> только предупреждение с тегом, огонёк ещё цел!
    app.handle(message(7, "ну бля опять"))
    assert store.mat_warning_count(7, DAY) == 1
    assert not store.is_blocked(7, "mat", DAY)
    assert "Предупреждение · 1/2" in bot.sent[-1]["text"]
    assert 'tg://user?id=7' in bot.sent[-1]["text"]

    # 2-й мат за этот же день -> огонёк сгорает и день блокируется!
    app.handle(message(7, "да п*здец просто"))
    assert store.mat_warning_count(7, DAY) == 2
    assert store.is_blocked(7, "mat", DAY)
    assert "Огонёк сгорел · 2/2" in bot.sent[-1]["text"]
    assert 'tg://user?id=7' in bot.sent[-1]["text"]

    app.handle(dm_press(7, f"d:mat+:{DAY}"))
    assert bot.answers[-1]["alert"] is True
    assert "закрыт" in bot.answers[-1]["text"]
    assert store.streak_days(7, "mat") == set()


def test_mat_dictionary_is_seeded_in_db_and_emoji_slots_exist():
    from streakbot import mat
    from streakbot.miniapp import MiniApp

    store = Storage(":memory:")
    words = store.mat_words()
    assert len(words) >= 80
    assert mat.has_mat("бляяяять", words)
    assert mat.has_mat("б.л.я", words)
    assert mat.has_mat("нахуй", words)
    assert mat.has_mat("заебала", words)
    assert not mat.has_mat("раслабляться", words)
    assert not mat.has_mat("расслабляться", words)
    assert not mat.has_mat("употреблять", words)
    assert not mat.has_mat("блин", words)

    mini = MiniApp(store, Service(store), admin_ids={100})
    slots = {item["slot"] for item in mini.admin_overview()["emojis"]}
    assert {"warn", "burn"} <= slots


def test_matwatch_off_ignores_swearing(env):
    store, bot, app, _ = env
    app.handle(message(7, "/join"))
    app.handle(message(7, "/matwatch off"))
    before = len(bot.sent)
    app.handle(message(7, "блин бля"))
    assert len(bot.sent) == before
    assert not store.is_blocked(7, "mat", DAY)


def test_private_ask_creates_question_with_buttons(env):
    store, bot, app, _ = env
    app.handle(message(7, "/join"))
    app.handle(private(7, "/ask"))

    question = bot.sent[-1]
    assert question["chat_id"] == 7
    actions = [
        b["callback_data"]
        for row in question["keyboard"]["inline_keyboard"]
        for b in row
        if "callback_data" in b
    ]
    assert f"d:all:{DAY}" not in actions
    assert f"d:mat+:{DAY}" in actions
    assert f"d:pp+:{DAY}" in actions
    assert f"d:none:{DAY}" in actions
    assert any("web_app" in b for row in question["keyboard"]["inline_keyboard"] for b in row)


def test_private_answer_marks_both_habits(env):
    store, bot, app, _ = env
    app.handle(message(7, "/join"))
    app.handle(private(7, "/ask"))
    app.handle(press(7, f"d:mat+:{DAY}", {"id": 7, "type": "private"}, start=91))
    app.handle(press(7, f"d:pp+:{DAY}", {"id": 7, "type": "private"}, start=91))

    assert store.streak_days(7, "mat") == {DAY}
    assert store.streak_days(7, "pp") == {DAY}
    assert "🔥 <b>1</b>" in bot.edits[-1]["text"]


def test_private_partial_answer(env):
    store, bot, app, _ = env
    app.handle(message(7, "/join"))
    app.handle(private(7, "/ask"))
    app.handle(press(7, f"d:mat+:{DAY}", {"id": 7, "type": "private"}, start=91))

    assert store.streak_days(7, "mat") == {DAY}
    assert store.streak_days(7, "pp") == set()


def test_answer_for_another_day_is_rejected(env):
    store, bot, app, _ = env
    app.handle(message(7, "/join"))
    app.handle(private(7, "/ask"))
    app.handle(press(7, "d:all:2026-01-01", {"id": 7, "type": "private"}, start=91))
    assert store.streak_days(7, "mat") == set()


def test_daily_board_refreshes_single_pin_without_new_messages(env):
    store, bot, app, clock = env
    app.handle(message(7, "/join"))
    pinned_id = store.chat(CHAT["id"])["pin_message_id"]
    assert pinned_id is not None

    # Второй участник вступает — новый лидерборд не шлётся, обновляется закреп
    sent_before_second = len(bot.sent)
    app.handle(message(8, "/join", "Аня"))
    boards_after = [m for m in bot.sent[sent_before_second:] if "общий лидерборд" in m["text"]]
    assert boards_after == []
    assert any(e["message_id"] == pinned_id and "Аня" in e["text"] for e in bot.edits)

    # В 20:00 tick_board тоже не шлёт новое сообщение, только обновляет закреп 1 раз
    store.update_chat(CHAT["id"], board_day=None)
    sent_before_tick = len(bot.sent)
    edits_before_tick = len(bot.edits)
    clock.hour = 19
    app.tick()
    assert len(bot.edits) == edits_before_tick
    clock.hour = 20
    app.tick()
    app.tick()
    assert len(bot.sent) == sent_before_tick
    assert len(bot.edits) == edits_before_tick + 1


def test_daily_question_sent_once_per_day(env):
    store, bot, app, clock = env
    app.handle(message(7, "/join"))
    app.handle(private(7, "/start"))
    clock.hour = 20
    before = len(bot.sent)
    app.tick()
    app.tick()
    assert len(bot.sent) == before + 1
    assert bot.sent[-1]["chat_id"] == 7


def test_settime_and_asktime(env):
    store, bot, app, _ = env
    app.handle(message(7, "/join"))
    app.handle(message(7, "/settime 21"))
    assert "Лидерборд теперь один" in bot.sent[-1]["text"]
    app.handle(message(7, "/asktime off"))
    chat = store.chat(CHAT["id"])
    assert chat["ask_hour"] is None


def test_stop_disables_questions(env):
    store, bot, app, clock = env
    app.handle(message(7, "/join"))
    app.handle(private(7, "/start"))
    app.handle(private(7, "/stop"))
    assert store.user(7)["dm"] == 0


def test_command_aliases_map_to_same_action(env):
    store, bot, app, _ = env
    app.handle(message(7, "/я"))
    assert store.is_member(CHAT["id"], 7)
    app.handle(dm_press(7, f"d:mat+:{DAY}"))
    app.handle(message(7, "/стрик"))
    assert "Без мата" in bot.sent[-1]["text"]


def test_unknown_command_is_ignored(env):
    store, bot, app, _ = env
    app.handle(message(7, "/join"))
    before = len(bot.sent)
    app.handle(message(7, "/нетакой"))
    assert len(bot.sent) == before


def test_group_ask_points_to_private(env):
    store, bot, app, _ = env
    app.handle(message(7, "/join"))
    app.handle(message(7, "/ask"))
    assert "в личку" in bot.sent[-1]["text"]
    assert not any(item["chat_id"] == 7 for item in bot.sent)


def test_milestone_streak_sends_dice(env):
    store, bot, app, _ = env
    app.handle(message(7, "/join"))
    store.mark(7, "mat", "2026-11-25", 1, "chat", CHAT["id"])
    store.mark(7, "mat", "2026-11-26", 1, "chat", CHAT["id"])
    app.handle(dm_press(7, f"d:mat+:{DAY}"))
    assert bot.dices and bot.dices[-1]["emoji"] == "🎯"


def test_dm_answer_announces_in_chat_and_dices_on_milestone(env):
    store, bot, app, clock = env
    app.handle(message(7, "/join"))
    store.mark(7, "mat", "2026-11-25", 1, "dm")
    store.mark(7, "mat", "2026-11-26", 1, "dm")
    clock.hour = 20
    app.handle(private(7, "/start"))
    app.tick()
    question = bot.sent[-1]
    assert question["chat_id"] == 7

    app.handle(press(7, f"d:mat+:{DAY}", chat={"id": 7, "type": "private"}, start=1))

    chat_texts = [item["text"] for item in bot.sent if item["chat_id"] == CHAT["id"]]
    assert any("продлила огонёк" in text for text in chat_texts)
    assert any("🔥 <b>3</b>" in text for text in chat_texts)
    assert bot.dices and bot.dices[-1]["chat_id"] == 7

def test_reminder_at_2045_sent_once(env):
    store, bot, app, clock = env
    app.handle(message(7, "/join"))
    app.handle(private(7, "/start"))
    app.handle(message(7, "/asktime 20"))
    chat = store.chats()[0]
    clock.hour = 20
    clock.minute = 45
    app.tick_reminders(chat)
    reminders = [item for item in bot.sent if item["chat_id"] == 7 and "не отметилась" in item["text"]]
    assert len(reminders) == 1
    app.tick_reminders(chat)
    assert len([item for item in bot.sent if item["chat_id"] == 7 and "не отметилась" in item["text"]]) == 1


def test_reminder_skips_who_answered(env):
    store, bot, app, clock = env
    app.handle(message(7, "/join"))
    app.handle(private(7, "/start"))
    app.handle(message(7, "/asktime 20"))
    chat = store.chats()[0]
    store.mark(7, "mat", DAY, 1, "dm")
    clock.hour = 22
    clock.minute = 0
    app.tick_reminders(chat)
    assert not any(item["chat_id"] == 7 and "два часа" in item["text"] for item in bot.sent)


def test_reminder_stages_have_different_texts(env):
    store, bot, app, clock = env
    app.handle(message(7, "/join"))
    app.handle(private(7, "/start"))
    app.handle(message(7, "/asktime 20"))
    chat = store.chats()[0]
    texts = []
    for hour, minute in ((20, 45), (22, 0), (23, 30)):
        clock.hour, clock.minute = hour, minute
        app.tick_reminders(chat)
        texts.append(bot.sent[-1]["text"])
    assert len(set(texts)) == 3


def test_streak_lost_message_once(env):
    store, bot, app, clock = env
    app.handle(message(7, "/join"))
    store.mark(7, "mat", "2026-11-24", 1, "chat", CHAT["id"])
    store.mark(7, "mat", "2026-11-25", 1, "chat", CHAT["id"])
    app.handle(private(7, "/start"))
    app.handle(message(7, "/settime 20"))
    chat = store.chats()[0]
    clock.hour = 20
    app.tick_losses(chat)
    lost = [item for item in bot.sent if item["chat_id"] == 7 and "огонёк сгорел" in item["text"]]
    assert len(lost) == 1
    app.tick_losses(chat)
    assert len([item for item in bot.sent if item["chat_id"] == 7 and "огонёк сгорел" in item["text"]]) == 1


def test_reminder_fires_when_poll_misses_exact_minute(env):
    store, bot, app, clock = env
    app.handle(message(7, "/join"))
    app.handle(private(7, "/start"))
    app.handle(message(7, "/asktime 20"))
    chat = store.chats()[0]
    clock.hour, clock.minute = 20, 47
    app.tick_reminders(chat)
    reminders = [item for item in bot.sent if item["chat_id"] == 7 and "не отметилась" in item["text"]]
    assert len(reminders) == 1
    clock.minute = 48
    app.tick_reminders(chat)
    assert len([item for item in bot.sent if item["chat_id"] == 7 and "не отметилась" in item["text"]]) == 1


def test_help_button_uses_web_app_in_dm_and_url_in_group(env):
    store, bot, app, _ = env
    app.handle(private(7, "/start"))
    dm_buttons = [btn for row in bot.sent[-1]["keyboard"]["inline_keyboard"] for btn in row]
    assert any(btn.get("web_app", {}).get("url", "").startswith("https://app.example/") for btn in dm_buttons)

    app.handle(message(7, "/help"))
    group_buttons = [btn for row in bot.sent[-1]["keyboard"]["inline_keyboard"] for btn in row]
    assert not any("web_app" in btn for btn in group_buttons)
    assert any(btn.get("url") == "https://t.me/test_bot?start=app" for btn in group_buttons)


def test_resolve_webapp_url_falls_back_to_railway_domain():
    assert resolve_webapp_url({"WEBAPP_URL": "https://custom.example"}) == "https://custom.example"
    assert resolve_webapp_url({"RAILWAY_PUBLIC_DOMAIN": "ogonki-production.up.railway.app"}) == (
        "https://ogonki-production.up.railway.app"
    )
    assert resolve_webapp_url({}) == ""


def test_set_reaction_sends_valid_telegram_payload():
    calls = []
    bot = Bot("123:token")
    bot.call = lambda method, params=None, timeout=None: calls.append((method, params))
    bot.set_reaction(7, 42, "🔥")
    assert calls == [
        (
            "setMessageReaction",
            {
                "chat_id": 7,
                "message_id": 42,
                "reaction": [{"type": "emoji", "emoji": "🔥"}],
                "is_big": True,
            },
        )
    ]


def test_send_message_falls_back_when_custom_emoji_rejected():
    from streakbot.telegram import ApiError

    for err_text in (
        "Bad Request: BUTTON_ICON_CUSTOM_EMOJI_INVALID",
        "Bad Request: ENTITY_TEXT_INVALID",
    ):
        calls = []
        bot = Bot("123:token")

        def fake_call(method, params=None, timeout=None, _err=err_text, _calls=calls):
            _calls.append((method, params))
            if len(_calls) == 1:
                raise ApiError("sendMessage", _err, 400)
            return {"message_id": 1}

        bot.call = fake_call
        bot.send_message(
            7,
            '<tg-emoji emoji-id="123">🔥</tg-emoji> Привет',
            keyboard={"inline_keyboard": [[{"text": "Go", "icon_custom_emoji_id": "123", "callback_data": "x"}]]},
            effect_id="5104841245755180586",
        )
        assert len(calls) == 2
        assert calls[1][1]["text"] == "🔥 Привет"
        assert "icon_custom_emoji_id" not in calls[1][1]["reply_markup"]["inline_keyboard"][0][0]
        assert "message_effect_id" not in calls[1][1]


def test_habit_mode_filters_dm_questions_and_mat_watch(env):
    store, bot, app, _ = env
    app.handle(message(7, "/join", "Ульяна"))
    app.handle(dm_press(7, "mode:pp"))
    assert store.user_habits(7) == ("pp",)

    app.handle(private(7, "/ask", "Ульяна"))
    actions = [
        b["callback_data"]
        for row in bot.sent[-1]["keyboard"]["inline_keyboard"]
        for b in row
        if "callback_data" in b
    ]
    assert f"d:pp+:{DAY}" in actions
    assert f"d:mat+:{DAY}" not in actions

    # Поскольку у игрока только ПП, мат в чате не должен блокировать
    before = len(bot.sent)
    app.handle(message(7, "ну бля", "Ульяна"))
    assert len(bot.sent) == before
    assert not store.is_blocked(7, "mat", DAY)


def test_none_answer_stops_reminders(env):
    store, bot, app, clock = env
    app.handle(message(7, "/join"))
    app.handle(private(7, "/start"))
    app.handle(dm_press(7, f"d:none:{DAY}"))
    chat = store.chats()[0]
    clock.hour, clock.minute = 20, 45
    before = len(bot.sent)
    app.tick_reminders(chat)
    assert len(bot.sent) == before


def test_admin_panel_set_streak_delete_and_emojis():
    store = Storage(":memory:")
    bot = FakeBot()
    clock = Clock()
    service = Service(store, clock=clock)
    app = BotApp(
        store,
        bot,
        service=service,
        webapp_url="https://app.example/",
        clock=clock,
        admin_ids={100},
        admin_usernames={"boss"},
    )
    app.handle(message(7, "/join", "Вера"))
    app.handle(message(7, "/pin", "Вера"))

    # Обычный пользователь не проходит в админку
    app.handle(private(7, "/admin", "Вера"))
    assert "только для администратора" in bot.sent[-1]["text"]

    # Админ открывает панель и ставит Вере 5 дней ПП
    app.handle(private(100, "/admin", "Админ"))
    assert "Админ-панель" in bot.sent[-1]["text"]
    app.handle(press(100, "adm:set:7:pp:5", {"id": 100, "type": "private"}, start=50))
    assert service.habit_state(7, "pp", DAY)["streak"] == 5

    # Админ вводит произвольное число (12 дней) по Матам
    app.handle(press(100, "adm:input:7:mat", {"id": 100, "type": "private"}, start=50))
    app.handle(private(100, "12", "Админ"))
    assert service.habit_state(7, "mat", DAY)["streak"] == 12

    # Админ удаляет огонёк ПП
    app.handle(press(100, "adm:del:7:pp", {"id": 100, "type": "private"}, start=50))
    assert service.habit_state(7, "pp", DAY)["streak"] == 0
    assert service.habit_state(7, "mat", DAY)["streak"] == 12

    # Админ сохраняет премиум-эмодзи из entities
    app.handle(press(100, "adm:em:fire", {"id": 100, "type": "private"}, start=50))
    app.handle(
        {
            "update_id": 99,
            "message": {
                "message_id": 88,
                "chat": {"id": 100, "type": "private"},
                "from": {"id": 100, "first_name": "Админ"},
                "text": "🔥",
                "entities": [{"type": "custom_emoji", "offset": 0, "length": 2, "custom_emoji_id": "5368324170671202286"}],
            },
        }
    )
    assert store.custom_emojis()["fire"] == "5368324170671202286"


def test_contextual_reactions_and_dm_message_effects(env):
    from streakbot.telegram import EFFECT_FIRE, EFFECT_HEART, EFFECT_LIKE

    store, bot, app, _ = env
    app.handle(message(7, "/join", "Вера"))
    app.handle(private(7, "/start", "Вера"))
    app.handle(private(7, "/habits", "Вера"))
    app.handle(private(7, "спасибо большое!", "Вера"))
    app.handle(private(7, "привет", "Вера"))
    app.handle(private(7, "а как это работает?", "Вера"))

    emojis = [r["emoji"] for r in bot.reactions]
    assert "🎉" in emojis  # /join
    assert "🔥" in emojis  # /start
    assert "👌" in emojis  # /habits
    assert "🥰" in emojis  # спасибо
    assert "🤗" in emojis  # привет
    assert "🤔" in emojis  # вопрос

    dm_effects = [m["effect_id"] for m in bot.sent if m["chat_id"] == 7 and m["effect_id"]]
    assert EFFECT_FIRE in dm_effects
    assert EFFECT_LIKE in dm_effects

    # Со стриком /status приходит с эффектом ❤️
    store.set_streak(7, "pp", 3, DAY)
    app.handle(private(7, "/status", "Вера"))
    assert bot.sent[-1]["effect_id"] == EFFECT_HEART


def test_commands_and_admin_commands_buttons_and_custom_emojis():
    from streakbot.miniapp import MiniApp

    store = Storage(":memory:")
    bot = FakeBot()
    clock = Clock()
    service = Service(store, clock=clock)
    app = BotApp(
        store,
        bot,
        service=service,
        webapp_url="https://app.example/",
        clock=clock,
        admin_ids={100},
        admin_usernames={"boss"},
    )
    store.set_custom_emoji("cmd", "5368324170671202111")
    store.set_custom_emoji("admcmd", "5368324170671202222")

    # Обычный пользователь видит «Команды» (с премиум-иконкой), но не «Админ-команды»
    app.handle(private(7, "/start", "Вера"))
    btns_user = [b for row in bot.sent[-1]["keyboard"]["inline_keyboard"] for b in row]
    cmd_btn = next(b for b in btns_user if b.get("callback_data") == "me:commands")
    assert cmd_btn["icon_custom_emoji_id"] == "5368324170671202111"
    assert not any(b.get("callback_data") == "adm:commands" for b in btns_user)

    app.handle(dm_press(7, "me:commands"))
    assert "<code>/join</code>" in bot.sent[-1]["text"]
    assert "<code>/habits</code>" in bot.sent[-1]["text"]

    # Обычному пользователю админ-команды закрыты
    app.handle(dm_press(7, "adm:commands"))
    assert bot.answers[-1]["alert"] is True

    # Админ видит обе кнопки и открывает админ-команды
    app.handle(private(100, "/start", "Админ"))
    btns_adm = [b for row in bot.sent[-1]["keyboard"]["inline_keyboard"] for b in row]
    admcmd_btn = next(b for b in btns_adm if b.get("callback_data") == "adm:commands")
    assert admcmd_btn["icon_custom_emoji_id"] == "5368324170671202222"

    app.handle(press(100, "adm:commands", {"id": 100, "type": "private"}, start=50))
    assert "<code>/admin</code>" in bot.sent[-1]["text"]

    # В мини-аппе админ видит оба новых слота в разделе «Эмодзи»
    mini = MiniApp(store, service, admin_ids={100})
    slots = {item["slot"] for item in mini.admin_overview()["emojis"]}
    assert {"cmd", "admcmd"} <= slots


def test_self_reset_requires_confirmation_and_updates_pin(env):
    store, bot, app, _ = env
    app.handle(message(7, "/join", "Вера"))
    store.set_streak(7, "pp", 4, DAY)
    store.set_streak(7, "mat", 3, DAY)

    # В группе /reset направляет в личку
    app.handle(message(7, "/reset", "Вера"))
    assert "в личке" in bot.sent[-1]["text"]

    # Шаг 1: открываем меню сброса в личке — стрики ещё не тронуты
    app.handle(private(7, "/reset", "Вера"))
    assert "Обнулить стрик" in bot.sent[-1]["text"]
    assert app.service.habit_state(7, "pp", DAY)["streak"] == 4

    # Шаг 2: жмём сбросить ПП -> просит подтверждение (защита от мискликов!)
    app.handle(dm_press(7, "reset:ask:pp"))
    assert "Подтверди обнуление" in bot.edits[-1]["text"]
    assert app.service.habit_state(7, "pp", DAY)["streak"] == 4

    # Отмена оставляет всё на месте
    app.handle(dm_press(7, "reset:cancel"))
    assert app.service.habit_state(7, "pp", DAY)["streak"] == 4

    # Подтверждение сбрасывает ПП до 0, Маты не трогает, закреп обновляет
    app.handle(dm_press(7, "reset:confirm:pp"))
    assert app.service.habit_state(7, "pp", DAY)["streak"] == 0
    assert app.service.habit_state(7, "mat", DAY)["streak"] == 3
    assert any(e["chat_id"] == CHAT["id"] for e in bot.edits)


def test_daily_motivation_and_admin_photo_broadcast(monkeypatch):
    from streakbot import motivation

    store = Storage(":memory:")
    bot = FakeBot()
    clock = Clock(hour=12, minute=0)
    service = Service(store, clock=clock)
    app = BotApp(store, bot, service=service, clock=clock, admin_ids={100})
    app.handle(message(7, "/join", "Вера"))

    # Авто-отправка включена, но старт с завтрашнего дня (2026-12-02) — раньше этой даты не шлёт
    assert motivation.AUTO_MOTIVATION_ENABLED is True
    assert motivation.AUTO_MOTIVATION_START_DATE == "2026-12-02"
    target_before = motivation.random_minute_for_window(CHAT["id"], DAY, "day", 11 * 60 + 30, 14 * 60)
    clock.hour, clock.minute = divmod(target_before, 60)
    sent_paused = len(bot.sent) + len(getattr(bot, "photos", []))
    app.tick()
    assert len(bot.sent) + len(getattr(bot, "photos", [])) == sent_paused

    # Когда наступает дата старта, срабатывает 2 раза в день — по 1 разу в каждое рандомное окно (day и eve)
    monkeypatch.setattr(motivation, "AUTO_MOTIVATION_START_DATE", DAY)
    sent_before = len(bot.sent) + len(getattr(bot, "photos", []))
    app.tick()
    app.tick()
    assert len(bot.sent) + len(getattr(bot, "photos", [])) == sent_before + 1

    target_eve = motivation.random_minute_for_window(CHAT["id"], DAY, "eve", 17 * 60 + 30, 19 * 60 + 20)
    clock.hour, clock.minute = divmod(target_eve, 60)
    app.tick()
    app.tick()
    assert len(bot.sent) + len(getattr(bot, "photos", [])) == sent_before + 2

    # Ручная отправка в конкретный чат через админку (adm:motchat:<chat_id>)
    before_manual = len(bot.sent) + len(getattr(bot, "photos", []))
    app.handle(press(100, f"adm:motchat:{CHAT['id']}", {"id": 100, "type": "private"}, start=50))
    assert len(bot.sent) + len(getattr(bot, "photos", [])) == before_manual + 1

    # Всего 40 чистых карточек БЕЗ МАТОВ с 4 редкостями и 12 уникальными фотками
    from streakbot import mat as mat_mod

    assert len(motivation.MOTIVATIONS) == 40
    for item in motivation.all_motivations():
        assert not mat_mod.has_mat(item["title"])
        assert not mat_mod.has_mat(item["body"])
        if item["image_name"]:
            assert item["image_path"] is not None and item["image_path"].is_file()
    assert len(motivation.BY_RARITY["legendary"]) == 8
    assert len(motivation.BY_RARITY["epic"]) == 10
    assert len(motivation.BY_RARITY["rare"]) == 10
    assert len(motivation.BY_RARITY["common"]) == 12
    assert (motivation.ASSETS_DIR / "lion_girls.jpg").is_file()
    assert (motivation.ASSETS_DIR / "podruga_ray.jpg").is_file()
    assert (motivation.ASSETS_DIR / "petrik_kapusta.jpg").is_file()
    assert (motivation.ASSETS_DIR / "zayka_neobychno.jpg").is_file()

    # Эпическая (с фото) и редкая карточки приходят со своими бейджами и большими реакциями
    app.send_motivation(CHAT["id"], rarity="epic")
    assert "ЭПИЧЕСКАЯ МОТИВАЦИЯ" in bot.photos[-1]["caption"]
    assert bot.reactions[-1]["emoji"] == "🤩"
    app.send_motivation(CHAT["id"], rarity="rare")
    assert bot.reactions[-1]["emoji"] == "⚡"

    # Каталог всех 40 мотиваций отправляется админу в Telegram командой /motivlist
    sent_cat = len(bot.sent)
    app.handle(private(100, "/motivlist", "Админ"))
    assert len(bot.sent) > sent_cat
    joined = "\n".join(m["text"] for m in bot.sent[sent_cat:])
    assert "Лев на связи, девочки" in joined
    assert "Моя подруга — мой рай, иншаллах" in joined

    # Легендарная мотивация (Мак) в чат шлёт слот-анимацию 🎰 + фото + большую реакцию 🏆
    dices_before = len(bot.dices)
    photos_before = len(getattr(bot, "photos", []))
    app.handle(press(100, f"adm:motchat:leg:{CHAT['id']}", {"id": 100, "type": "private"}, start=50))
    assert len(bot.dices) == dices_before + 1
    assert bot.dices[-1]["emoji"] == "🎰"
    assert len(bot.photos) == photos_before + 1
    assert "ЛЕГЕНДАРНАЯ МОТИВАЦИЯ" in bot.photos[-1]["caption"]
    assert bot.reactions[-1]["emoji"] == "🏆"

    # А в личку легендарная (Мак) дополнительно летит с эффектом конфетти EFFECT_PARTY
    from streakbot.telegram import EFFECT_PARTY

    app.handle(press(100, "adm:motchat:leg:me", {"id": 100, "type": "private"}, start=50))
    assert bot.photos[-1]["chat_id"] == 100
    assert bot.photos[-1]["effect_id"] == EFFECT_PARTY

    # Админ отправляет фото с подписью через /admin -> рассылка
    app.handle(press(100, "adm:broadcast", {"id": 100, "type": "private"}, start=50))
    app.handle(
        {
            "update_id": 120,
            "message": {
                "message_id": 99,
                "chat": {"id": 100, "type": "private"},
                "from": {"id": 100, "first_name": "Админ"},
                "photo": [{"file_id": "small_1"}, {"file_id": "big_photo_id"}],
                "caption": "Девочки, держим огонёк!",
            },
        }
    )
    assert any(
        p["chat_id"] == CHAT["id"]
        and p["photo"] == "big_photo_id"
        and "Девочки, держим огонёк!" in p["caption"]
        for p in getattr(bot, "photos", [])
    )


def test_team_streak_titles_nudge_duels_recap_heatmap_and_mat_counter():
    from streakbot.miniapp import MiniApp

    store = Storage(":memory:")
    bot = FakeBot()
    clock = Clock(hour=20, minute=40)
    service = Service(store, clock=clock)
    app = BotApp(store, bot, service=service, clock=clock, admin_ids={100})
    mini = MiniApp(store, service, bot=bot, bot_app=app, admin_ids={100})

    # Два игрока вступают и открывают личку
    app.handle(message(7, "/join", "Вера"))
    app.handle(message(8, "/join", "Аня"))
    app.handle(private(7, "/start", "Вера"))
    app.handle(private(8, "/start", "Аня"))

    # Общий огонёк чата НЕ растёт при 1 закрывшемся, но растёт при >= 2!
    store.mark(7, "pp", DAY, 1, "dm", CHAT["id"])
    ts1 = service.chat_team_streak(CHAT["id"], DAY)
    assert ts1["streak"] == 0 and ts1["today_done"] == 1
    store.mark(8, "pp", DAY, 1, "dm", CHAT["id"])
    ts2 = service.chat_team_streak(CHAT["id"], DAY)
    assert ts2["streak"] == 1 and ts2["lit_today"] is True

    # Титулы: открыт "spark" по умолчанию, "diva" открывается при 3 днях ПП
    store.set_streak(7, "pp", 3, DAY)
    mini.set_title(7, "diva", CHAT["id"])
    assert service.profile(7, DAY)["title"] == "💅 Дива ПП"
    text, _ = app.leaderboard_payload(store.chat(CHAT["id"]))
    assert "💅 Дива ПП" in text
    assert "Огонёк чата: 1 дн." in text

    # Пинк друга (Nudge): добавим 3-го игрока без отметки
    app.handle(message(9, "/join", "Даша"))
    app.handle(private(9, "/start", "Даша"))
    mini.nudge_friend(7, 9, CHAT["id"])
    assert any(m["chat_id"] == 9 and "Пинг от Вера" in m["text"] for m in bot.sent)
    with pytest.raises(ValueError):
        mini.nudge_friend(7, 9, CHAT["id"])  # второй раз за день нельзя

    # Счётчик матов (1/2 warn + 2/2 burn) и воскресные итоги недели
    app.handle(message(9, "ну блять", "Даша"))
    app.handle(message(9, "сука пиздец", "Даша"))
    stats = store.mat_stats_for_user(9)
    assert stats["warns"] == 1 and stats["burns"] == 1 and stats["total"] == 2
    recap = app.send_weekly_recap(CHAT["id"], DAY)
    assert recap["top_mat"]["user_id"] == 9
    assert "Итоги недели" in bot.sent[-1]["text"]
    assert "Главный матершинник" in bot.sent[-1]["text"]

    # Дуэль 1 на 1: создание -> принятие -> отображение в MiniApp state
    mini.duel_action(7, {"action": "create", "chat_id": CHAT["id"], "opponent_id": 8, "habit": "pp"})
    duels = store.duels_for_chat(CHAT["id"])
    assert len(duels) == 1 and duels[0]["status"] == "pending"
    mini.duel_action(8, {"action": "accept", "duel_id": duels[0]["id"]})
    assert store.duel(duels[0]["id"])["status"] == "active"

    # Превью поста об обновлении отправляется админу в ЛС, а по подтверждению — в группы
    app.handle(private(100, "/updatepost", "Админ"))
    assert "Liquid Glass" in bot.sent[-1]["text"]
    assert bot.sent[-1]["chat_id"] == 100
    app.handle(press(100, "adm:pubupdate", {"id": 100, "type": "private"}, start=50))
    assert any(m["chat_id"] == CHAT["id"] and "Liquid Glass" in m["text"] for m in bot.sent)

    # Теплокарта за месяц в MiniApp state (закроем обе привычки — идеальный день -> pct > 0)
    store.mark(7, "mat", DAY, 1, "dm", CHAT["id"])
    st = mini.state(7, CHAT["id"])
    assert st["month"]["pct"] > 0
    assert len(st["month"]["days"]) >= 28
    assert st["chats"][0]["team_streak"]["streak"] == 1
    assert len(st["chats"][0]["duels"]) == 1
