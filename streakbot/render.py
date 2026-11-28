import html

from .logic import HABITS

HABIT_EMOJI = {"mat": "🤐", "pp": "🥦"}
HABIT_NAME = {"mat": "маты", "pp": "пп"}
HABIT_TITLE = {"mat": "без мата", "pp": "правильное питание"}

BRAND = "ЖирмаксDiscipline"
REACTIONS = ("🔥", "❤️", "👍", "💯", "⚡", "🎉", "🌟")

MEDALS = {1: "🥇", 2: "🥈", 3: "🥉"}
DOT = "•"
FIRE = "🔥"
ANIM = "✨"
BAR = "▰" * 14
MILESTONES = (3, 7, 14, 30, 60, 100)
ACHIEVEMENTS = (
    (3, "🔥", "3 дня подряд"),
    (7, "🔥", "неделя"),
    (14, "💥", "две недели"),
    (30, "⚡", "месяц"),
    (60, "💎", "два месяца"),
    (100, "👑", "сто дней"),
)


def esc(value):
    return html.escape(str(value), quote=False)


def reaction(streak, salt=0):
    """Разные реакции на отметки: не только огонёк."""
    return REACTIONS[(streak + salt) % len(REACTIONS)]


def short_day(day):
    return f"{day[8:10]}.{day[5:7]}"


def flame(streak):
    if streak >= 100:
        return "👑"
    if streak >= 60:
        return "💎"
    if streak >= 30:
        return "⚡"
    if streak >= 14:
        return "🔥🔥🔥"
    if streak >= 7:
        return "🔥🔥"
    if streak >= 3:
        return "🔥"
    return ""


def fire_line(streak):
    """Как в чате у ребят: огонёк и число подряд идущих дней."""
    if not streak:
        return "⬜"
    return f"{FIRE} {streak}"


def state_mark(state):
    if state["blocked"]:
        return "🚫"
    return "✅" if state["status"] else "⬜"


def next_milestone(streak):
    for mark in MILESTONES:
        if streak < mark:
            return mark
    return streak + 30


def progress_bar(streak):
    target = next_milestone(streak)
    filled = min(14, round(streak / target * 14)) if target else 0
    return "▰" * filled + "▱" * (14 - filled)


def person_line(profile, habit, place, with_mark=True):
    state = profile["habits"][habit]
    medal = MEDALS.get(place, DOT)
    mark = f" <i>{state_mark(state)}</i>" if with_mark else ""
    return f"{medal} <b>{esc(profile['name'])}</b> — {fire_line(state['streak'])}{mark}"


def ranked(profiles, habit):
    return sorted(
        profiles,
        key=lambda profile: (
            -profile["habits"][habit]["streak"],
            profile["name"].lower(),
        ),
    )


def board_text(profiles, day, chat_title=""):
    head = f"🔥 <b>СТРАЙК ДИСЦИПЛИНЫ</b> · {short_day(day)}"
    if chat_title:
        head += f"\n<i>{esc(chat_title)}</i>"
    if not profiles:
        return head + f"\n{BAR}\n\nПока пусто. Каждый пишет /join — появится своя пара кнопок."
    lines = [head, BAR]
    for habit in HABITS:
        lines.append(f"\n{HABIT_EMOJI[habit]} <b>{HABIT_NAME[habit]}</b>")
        for place, profile in enumerate(ranked(profiles, habit), 1):
            lines.append("  " + person_line(profile, habit, place))
    lines.append(BAR)
    lines.append("<i>Нажми свою кнопку — пропустил день, огонёк сгорел</i>")
    return "\n".join(lines)


def board_keyboard(profiles, day, webapp_url=None):
    rows = []
    for profile in profiles:
        row = []
        for habit in HABITS:
            state = profile["habits"][habit]
            dot = "🔴" if state["blocked"] else ("🟢" if state["status"] else "⚪️")
            button = {
                "text": f"{dot} {HABIT_EMOJI[habit]} {profile['name'][:12]}",
                "callback_data": f"t:{habit}:{profile['user_id']}",
            }
            if state["blocked"]:
                button["style"] = "danger"
            elif state["status"]:
                button["style"] = "success"
            row.append(button)
        rows.append(row)
    if webapp_url:
        rows.append(
            [
                {
                    "text": "📊 Открыть приложение",
                    "web_app": {"url": webapp_url},
                    "style": "primary",
                }
            ]
        )
    return {"inline_keyboard": rows}


def leaderboard_text(profiles, day, title="", updated_at="", ask_hour=None):
    head = f"📌 <b>ЛИДЕРБОРД</b> · {short_day(day)}"
    if title:
        head += f"\n<i>{esc(title)}</i>"
    if not profiles:
        return head + f"\n{BAR}\n\nПока никого. /join — и место в таблице."
    ordered = sorted(profiles, key=lambda item: (-item["total"], item["name"].lower()))
    lines = [head, BAR]
    for place, profile in enumerate(ordered, 1):
        medal = MEDALS.get(place, f"{place}.")
        parts = []
        for habit in HABITS:
            state = profile["habits"][habit]
            parts.append(f"{HABIT_EMOJI[habit]} {fire_line(state['streak'])}")
        lines.append(f"{medal} <b>{esc(profile['name'])}</b> — {FIRE} {profile['total']} всего")
        lines.append("      " + " · ".join(parts))
    lines.append(BAR)
    footer = []
    if ask_hour is not None:
        footer.append(f"опрос в личке в {int(ask_hour):02d}:00")
    if updated_at:
        footer.append(f"обновлено {updated_at}")
    if footer:
        lines.append("<i>" + " · ".join(footer) + "</i>")
    return "\n".join(lines)


def status_text(profile, day):
    lines = [f"🎯 <b>{esc(profile['name'])}</b> · {short_day(day)}", BAR]
    for habit in HABITS:
        state = profile["habits"][habit]
        lines.append(
            f"{HABIT_EMOJI[habit]} <b>{HABIT_TITLE[habit]}</b> — {fire_line(state['streak'])}"
        )
        lines.append(f"      {progress_bar(state['streak'])}  <i>до {next_milestone(state['streak'])}</i>")
        lines.append(
            f"      сегодня {state_mark(state)} · рекорд {state['best']} · дней {state['days']}"
        )
    lines.append(BAR)
    lines.append(f"всего огоньков: <b>{profile['total']}</b>")
    return "\n".join(lines)


def dm_question(day, name=""):
    hello = f"{esc(name)}, " if name else ""
    return (
        f"🔥 <b>{BRAND} · {short_day(day)}</b>\n\n"
        f"{hello}отметь, что выполнено сегодня:\n"
        f"🤬 маты — без мата\n"
        f"🥗 пп — правильное питание"
    )


def dm_keyboard(day, webapp_url=None):
    rows = [
        [
            {
                "text": "✅ Всё выполнено",
                "callback_data": f"d:all:{day}",
                "style": "success",
            }
        ],
        [
            {
                "text": "❌ Ничего не выполнено",
                "callback_data": f"d:none:{day}",
                "style": "danger",
            }
        ],
        [
            {"text": "🤐 Матов не было", "callback_data": f"d:mat+:{day}", "style": "success"},
            {"text": "🤐 Был мат", "callback_data": f"d:mat-:{day}", "style": "danger"},
        ],
        [
            {"text": "🥦 ПП — да", "callback_data": f"d:pp+:{day}", "style": "success"},
            {"text": "🥦 ПП — нет", "callback_data": f"d:pp-:{day}", "style": "danger"},
        ],
    ]
    if webapp_url:
        rows.append(
            [
                {
                    "text": "📊 Открыть приложение",
                    "web_app": {"url": webapp_url},
                    "style": "primary",
                }
            ]
        )
    return {"inline_keyboard": rows}


def dm_answer_text(profile, day, note=""):
    lines = [f"🔥 <b>{BRAND} · {short_day(day)}</b>", ""]
    lines.append("Ответ записан, лидерборд обновлён.")
    for habit in HABITS:
        state = profile["habits"][habit]
        if state["blocked"]:
            lines.append(f"{HABIT_EMOJI[habit]} <b>{HABIT_NAME[habit]}</b> — 🚫 мат в чате")
        else:
            lines.append(
                f"{HABIT_EMOJI[habit]} {HABIT_NAME[habit]} — {fire_line(state['streak'])} "
                f"<i>{state_mark(state)}</i>"
            )
    if note:
        lines += ["", f"<i>{note}</i>"]
    lines += ["", "<i>Поменять ответ — нажми кнопку ещё раз</i>"]
    return "\n".join(lines)


def remind_text(stage, day, name=""):
    hello = f"{esc(name)}, " if name else ""
    if stage == "first":
        return (
            f"⏰ <b>{BRAND} · {short_day(day)}</b>\n\n"
            f"{hello}ты ещё не отметилась сегодня. Огонёк ждёт 🔥\n"
            "Отметь, что выполнено — займёт пару секунд."
        )
    if stage == "second":
        return (
            f"🌙 <b>Вечер · {short_day(day)}</b>\n\n"
            f"{hello}до полуночи два часа, а ответа нет. Огонёк пока не продлён.\n"
            "Одна кнопка — и он снова горит."
        )
    return (
        f"🌚 <b>Последний шанс · {short_day(day)}</b>\n\n"
        f"{hello}осталось 30 минут. Не ответишь — день сгорит.\n"
        "Успей отметить."
    )


def streak_lost_text(name, best_streak, day):
    return (
        f"💀 <b>{esc(name)}</b>, вчерашний день пропущен — огонёк сгорел.\n"
        f"Лучший стрик был {fire_line(best_streak)}.\n\n"
        f"<i>Сегодня {short_day(day)} — можно начать заново 🔥</i>"
    )


HELP = (
    f"🔥 <b>{BRAND}</b>\n"
    f"{BAR}\n"
    "Дисциплина: 🤐 без мата и 🥦 правильное питание.\n\n"
    "Как играть:\n"
    "1. Добавь меня в чат с подругами.\n"
    "2. Каждая пишет /join — появляются свои кнопки.\n"
    "3. В 20:00 отмечаетесь: выполнено или нет.\n"
    "4. Лидерборд в закрепе обновляется сам.\n\n"
    "Пропустила день — огонёк сгорает, стрик начинается заново. "
    "Мат в чате гасит огонёк сразу.\n\n"
    "<i>Отмечать стрик будешь в боте — он засчитается в чате.</i>"
)


def announce_text(profile, habits, day):
    """Карточка в чат: кто продлил огонёк и сколько у него сейчас."""
    parts = []
    for habit in habits:
        state = profile["habits"][habit]
        parts.append(f"{HABIT_EMOJI[habit]} {fire_line(state['streak'])}")
    return (
        f"🔥 <b>{esc(profile['name'])}</b> — огонёк продлён · {short_day(day)}\n"
        + " · ".join(parts)
        + "\n<i>лидерборд обновлён</i>"
    )


def achievements(best):
    """Вехи вместо подарков из профиля: Bot API подарки не отдаёт."""
    return [
        {"days": days, "emoji": emoji, "title": title, "done": best >= days}
        for days, emoji, title in ACHIEVEMENTS
    ]
