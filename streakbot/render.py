import html

from .logic import HABITS

HABIT_EMOJI = {"mat": "🤬", "pp": "🥗"}
HABIT_NAME = {"mat": "маты", "pp": "пп"}
HABIT_TITLE = {"mat": "без мата", "pp": "правильное питание"}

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
    lines.append("✨ <i>Жми свою кнопку — пропустил день, огонёк сгорел</i>")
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
        f"🔥 <b>ОГОНЬКИ</b> · {short_day(day)}\n"
        f"<blockquote>{hello}вечерняя отметка. Как прошёл день?</blockquote>\n"
        f"🤬 <b>Маты</b> — держал язык за зубами?\n"
        f"🥗 <b>ПП</b> — питался правильно?\n\n"
        f"<i>Одна кнопка — и огонёк в чате продлён ✨</i>"
    )


def dm_keyboard(day):
    return {
        "inline_keyboard": [
            [
                {
                    "text": "🔥 Всё закрыл — огоньки горят",
                    "callback_data": f"d:all:{day}",
                    "style": "success",
                }
            ],
            [
                {
                    "text": "💤 Сегодня мимо",
                    "callback_data": f"d:none:{day}",
                    "style": "danger",
                }
            ],
            [
                {"text": "🤬 Маты — держал", "callback_data": f"d:mat+:{day}", "style": "success"},
                {"text": "🤬 Сорвался", "callback_data": f"d:mat-:{day}", "style": "danger"},
            ],
            [
                {"text": "🥗 ПП — держал", "callback_data": f"d:pp+:{day}", "style": "success"},
                {"text": "🥗 Сорвался", "callback_data": f"d:pp-:{day}", "style": "danger"},
            ],
        ]
    }


def dm_answer_text(profile, day, note=""):
    lines = [f"🔥 <b>ОГОНЬКИ</b> · {short_day(day)}"]
    lines.append("<blockquote>Ответ записан — лидерборд обновлён 📌</blockquote>")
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
    lines += ["", "<i>Поменять ответ — жми кнопку ещё раз ✨</i>"]
    return "\n".join(lines)


HELP = (
    "🔥 <b>Огоньки</b>\n"
    f"{BAR}\n"
    "Стрик за дисциплину: 🤬 маты и 🥗 пп (правильное питание).\n\n"
    "<b>В чате</b>\n"
    "/checkin — доска на сегодня с кнопками\n"
    "/join — вступить в игру\n"
    "/status — мои огоньки\n"
    "/pin — закрепить лидерборд\n"
    "/settime 20 — доска каждый день в 20:00 (off — выключить)\n"
    "/asktime 20 — опрос в личке в 20:00 (off — выключить)\n"
    "/matwatch on|off — гасить огонёк за мат в чате\n"
    "/leave — выйти из игры\n\n"
    "<b>В личке</b>\n"
    "/ask — ответить на опрос сейчас\n"
    "/stop — не присылать опрос\n\n"
    "<i>Стрик общий на человека: ответил в личке — засчиталось везде.</i>"
)


def announce_text(profile, habits, day):
    """Карточка в чат: кто продлил огонёк и сколько у него сейчас."""
    parts = []
    for habit in habits:
        state = profile["habits"][habit]
        parts.append(f"{HABIT_EMOJI[habit]} {fire_line(state['streak'])}")
    return (
        f"✨🔥 <b>{esc(profile['name'])}</b> — огонёк продлён · {short_day(day)}\n"
        + f"<blockquote>" + " · ".join(parts) + "</blockquote>"
        + "<i>лидерборд в закрепе обновлён 📌</i>"
    )


def achievements(best):
    """Вехи вместо подарков из профиля: Bot API подарки не отдаёт."""
    return [
        {"days": days, "emoji": emoji, "title": title, "done": best >= days}
        for days, emoji, title in ACHIEVEMENTS
    ]
