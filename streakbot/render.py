import html

from .logic import HABITS

BRAND = "ЖирмаксDiscipline"

# Свежие эмодзи по умолчанию (все — валидные Unicode-эмодзи для <tg-emoji> фоллбэка)
EMOJI_SLOTS = {
    "spark": ("✨", "Логотип / заголовок"),
    "fire": ("🔥", "Огонёк стрика"),
    "pp": ("🥑", "Правильное питание"),
    "mat": ("🫧", "Без мата"),
    "crown": ("👑", "Лидер раздела"),
    "check": ("✅", "Выполнено / успех"),
    "cross": ("❌", "Не выполнено / сброс"),
    "app": ("📱", "Открыть приложение"),
    "chat": ("💬", "Чаты / добавить в чат"),
    "gear": ("🔧", "Мои привычки / настройки"),
    "shield": ("🔒", "Админ-панель"),
    "chart": ("📊", "Статистика / стрик"),
    "cmd": ("📖", "Кнопка «Команды»"),
    "admcmd": ("🔑", "Кнопка «Админ-команды»"),
    "warn": ("🚨", "Предупреждение за мат (1/2)"),
    "burn": ("💥", "Сгорание огонька за мат (2/2)"),
}

HABIT_EMOJI = {"mat": EMOJI_SLOTS["mat"][0], "pp": EMOJI_SLOTS["pp"][0]}
HABIT_NAME = {"mat": "маты", "pp": "пп"}
HABIT_TITLE = {"mat": "Без мата", "pp": "Правильное питание"}
HABIT_SHORT = {"mat": "без мата", "pp": "ПП"}

# Только валидные стандартные реакции Telegram Bot API
REACTIONS = ("🔥", "❤️", "👍", "💯", "⚡", "🎉", "🤩")

MILESTONES = (3, 7, 14, 30, 60, 100)
ACHIEVEMENTS = (
    (3, "🔥", "3 дня подряд"),
    (7, "✨", "неделя"),
    (14, "💥", "две недели"),
    (30, "⚡", "месяц"),
    (60, "💎", "два месяца"),
    (100, "👑", "сто дней"),
)

# Порядок отображения разделов в лидерборде (как на референсе: сначала ПП, потом Маты)
BOARD_ORDER = ("pp", "mat")


def esc(value):
    return html.escape(str(value), quote=False)


def em(slot, custom=None):
    """Возвращает премиум-эмодзи <tg-emoji>, если ID задан, иначе стандартный эмодзи."""
    fallback = EMOJI_SLOTS[slot][0]
    cid = (custom or {}).get(slot)
    if cid:
        return f'<tg-emoji emoji-id="{esc(cid)}">{fallback}</tg-emoji>'
    return fallback


def btn(label, style=None, icon=None, custom=None, **extra):
    """Собирает InlineKeyboardButton с поддержкой style и icon_custom_emoji_id."""
    cid = (custom or {}).get(icon) if icon else None
    if cid:
        button = {"text": label, "icon_custom_emoji_id": str(cid), **extra}
    elif icon and icon in EMOJI_SLOTS:
        button = {"text": f"{EMOJI_SLOTS[icon][0]} {label}", **extra}
    else:
        button = {"text": label, **extra}
    if style:
        button["style"] = style
    return button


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


def tiktok_fire(streak, custom=None):
    """Огонёк в стиле TikTok: если 0 — прочерк, если 1+ — 🔥 и число дней."""
    if not streak:
        return "<i>—</i>"
    return f"{em('fire', custom)} <b>{streak}</b>"


def fire_line(streak):
    if not streak:
        return "—"
    return f"🔥 {streak}"


def state_badge(state, custom=None):
    if state.get("blocked"):
        return "🚫 <i>мат в чате</i>"
    if state.get("status"):
        return f"{em('check', custom)} <i>выполнено</i>"
    return "<i>не отмечено</i>"


def next_milestone(streak):
    for mark in MILESTONES:
        if streak < mark:
            return mark
    return streak + 30


def progress_bar(streak):
    target = next_milestone(streak)
    filled = min(10, round(streak / target * 10)) if target else 0
    return "●" * filled + "○" * (10 - filled)


def active_habits_of(profile):
    raw = profile.get("active_habits")
    if raw:
        return tuple(h for h in HABITS if h in raw) or HABITS
    return HABITS


def habits_summary(active, custom=None):
    parts = [f"{em(h, custom)} <b>{HABIT_TITLE[h]}</b>" for h in active]
    return "  ·  ".join(parts)


# ==================== ЛИДЕРБОРД (ОДИН НА ВСЕ ДНИ, 2 РАЗДЕЛА) ====================

def leaderboard_text(
    profiles, day=None, title="", updated_at="", ask_hour=None, custom=None, team_streak=None
):
    """Полноценный общий лидерборд на все дни с раздельными блоками ПП и Маты + огонёк чата и титулы."""
    head = f"{em('spark', custom)} <b>{BRAND}</b>"
    sub_parts = []
    if title:
        sub_parts.append(esc(title))
    sub_parts.append("общий лидерборд")
    lines = [head, f"<i>{' · '.join(sub_parts)}</i>"]

    if team_streak:
        t_num = team_streak.get("streak", 0)
        t_done = team_streak.get("today_done", 0)
        t_need = team_streak.get("needed", 2)
        if t_num > 0:
            lines.append(
                f"{em('fire', custom)} <b>Огонёк чата: {t_num} дн.</b> "
                f"<i>(сегодня закрылись {t_done}, нужно {t_need}+)</i>"
            )
        else:
            lines.append(
                f"{em('fire', custom)} <i>Огонёк чата: сегодня {t_done} из {t_need} до старта</i>"
            )

    if not profiles:
        lines += [
            "",
            "<blockquote><i>Пока никого нет в игре.</i>\n"
            "Напиши <code>/join</code> в чат, выбери привычки и начинай свой огонёк.</blockquote>",
        ]
        return "\n".join(lines)

    for habit in BOARD_ORDER:
        participants = [p for p in profiles if habit in active_habits_of(p)]
        if not participants:
            continue
        ordered = sorted(
            participants,
            key=lambda item: (-item["habits"][habit]["streak"], item["name"].lower()),
        )
        top_streak = ordered[0]["habits"][habit]["streak"]
        block = [f"{em(habit, custom)} <b>{HABIT_TITLE[habit]}</b>"]
        for idx, item in enumerate(ordered):
            state = item["habits"][habit]
            streak = state["streak"]
            if idx == 0 and streak > 0 and streak == top_streak:
                prefix = em("crown", custom)
            else:
                prefix = "·"
            badge = f" · <i>{esc(item['title'])}</i>" if item.get("title") else ""
            if state.get("blocked"):
                line = f"{prefix} <b>{esc(item['name'])}</b>{badge} — 🚫 <i>мат</i>"
            elif streak > 0:
                line = f"{prefix} <b>{esc(item['name'])}</b>{badge} — {tiktok_fire(streak, custom)}"
            else:
                line = f"{prefix} <b>{esc(item['name'])}</b>{badge}  <i>—</i>"
            block.append(line)
        lines += ["", "<blockquote>" + "\n\n".join(block) + "</blockquote>"]

    footer = []
    if ask_hour is not None:
        footer.append(f"опрос в {int(ask_hour):02d}:00")
    if updated_at:
        footer.append(f"обновлено {updated_at}")
    if footer:
        lines += ["", "<i>" + " · ".join(footer) + "</i>"]
    return "\n".join(lines)


# ==================== ПРИВЕТСТВИЕ И ВЫБОР ПРИВЫЧЕК ====================

def help_text(active_habits=None, in_game=True, custom=None):
    lines = [
        f"{em('spark', custom)} <b>{BRAND}</b>",
        "<i>Трекер дисциплины и огоньков для вашего чата.</i>",
        "",
        "<blockquote>"
        f"{em('pp', custom)} <b>Правильное питание</b> — держишь рацион каждый день\n"
        f"{em('mat', custom)} <b>Без мата</b> — чисто в речи и в чате\n"
        f"{em('fire', custom)} <b>Огоньки</b> — растут каждый день, как в TikTok"
        "</blockquote>",
        "",
        f"1. Добавь бота в чат и напиши <code>/join</code>\n"
        f"2. Выбери, какие привычки тебе считать\n"
        f"3. Каждый вечер в <code>20:00</code> отмечаешь день в личке — лидерборд в чате обновляется сам",
    ]
    if active_habits:
        lines += ["", f"<i>Сейчас отслеживаешь:</i> {habits_summary(active_habits, custom)}"]
    if not in_game:
        lines += ["", "<i>Пока ты не в игре — добавь бота в чат и напиши там</i> <code>/join</code>"]
    lines += ["", "↓ <b>Выбирай действие ниже</b>"]
    return "\n".join(lines)


def commands_text(custom=None):
    return (
        f"{em('cmd', custom)} <b>Команды · {BRAND}</b>\n"
        "<i>Нажми на любую команду — она скопируется одним касанием.</i>\n\n"
        "<blockquote><b>В групповом чате:</b>\n"
        "<code>/join</code> — <i>вступить в игру и появиться в лидерборде</i>\n"
        "<code>/pin</code> — <i>создать и закрепить единый лидерборд</i>\n"
        "<code>/checkin</code> — <i>показать текущий лидерборд в чате</i>\n"
        "<code>/duel</code> — <i>вызвать на дуэль 1 на 1 (ответом на сообщение)</i>\n"
        "<code>/nudge</code> — <i>пнуть подруг, которые ещё не отметились</i>\n"
        "<code>/motivate</code> — <i>прислать мотивацию в чат</i>\n"
        "<code>/leave</code> — <i>выйти из игры в этом чате</i>\n"
        "<code>/asktime 20</code> — <i>время вечернего опроса (или off)</i>\n"
        "<code>/matwatch on</code> — <i>вкл/выкл авто-контроль мата (on / off)</i></blockquote>\n\n"
        "<blockquote><b>В личке с ботом:</b>\n"
        "<code>/start</code> — <i>главное меню и кнопка приложения</i>\n"
        "<code>/ask</code> — <i>отметить сегодняшний день прямо сейчас</i>\n"
        "<code>/habits</code> — <i>выбрать привычки (ПП и маты / только одно)</i>\n"
        "<code>/title</code> — <i>выбрать красивый титул рядом с ником</i>\n"
        "<code>/status</code> — <i>посмотреть свои стрики и рекорды</i>\n"
        "<code>/reset</code> — <i>обнулить свой стрик до 0 (с подтверждением)</i>\n"
        "<code>/stop</code> — <i>приостановить вечерние опросы в личке</i></blockquote>\n\n"
        "<i>Все настройки, теплокарта месяца, дуэли и титулы также доступны в приложении.</i>"
    )


def reset_choose_text(profile, custom=None):
    active = active_habits_of(profile)
    rows = []
    for habit in active:
        st = profile["habits"][habit]
        rows.append(f"{em(habit, custom)} <b>{HABIT_TITLE[habit]}</b> — {tiktok_fire(st['streak'], custom)}")
    return (
        f"{em('cross', custom)} <b>Обнулить стрик</b>\n"
        "<i>Выбери, какой огонёк сбросить до 0. Перед сбросом бот попросит подтверждение.</i>\n\n"
        "<blockquote>" + "\n".join(rows) + "</blockquote>\n\n"
        "↓ <b>Выбери раздел</b>"
    )


def reset_choose_keyboard(profile, custom=None):
    active = active_habits_of(profile)
    rows = []
    for habit in active:
        streak = profile["habits"][habit]["streak"]
        rows.append(
            [
                btn(
                    f"Обнулить {HABIT_TITLE[habit]} (сейчас {streak})",
                    style="danger",
                    icon=habit,
                    custom=custom,
                    callback_data=f"reset:ask:{habit}",
                )
            ]
        )
    if len(active) > 1:
        rows.append(
            [
                btn(
                    "Обнулить оба огонька",
                    style="danger",
                    icon="cross",
                    custom=custom,
                    callback_data="reset:ask:all",
                )
            ]
        )
    rows.append([btn("Отмена", style="success", callback_data="reset:cancel")])
    return {"inline_keyboard": rows}


def reset_confirm_text(which, profile, custom=None):
    if which == "all":
        label = "все свои огоньки"
    else:
        streak = profile["habits"][which]["streak"]
        label = f"огонёк «{HABIT_TITLE[which]}» (сейчас {streak} дн.)"
    return (
        f"⚠️ <b>Подтверди обнуление</b>\n\n"
        f"<blockquote>Ты точно хочешь сбросить <b>{esc(label)}</b> до <b>0</b>?\n"
        "<i>Восстановить серию самостоятельно не получится.</i></blockquote>\n\n"
        "↓ <b>Защита от случайного нажатия</b>"
    )


def reset_confirm_keyboard(which, custom=None):
    return {
        "inline_keyboard": [
            [
                btn(
                    "Нет, оставить стрик",
                    style="success",
                    icon="check",
                    custom=custom,
                    callback_data="reset:cancel",
                )
            ],
            [
                btn(
                    "Да, точно обнулить до 0",
                    style="danger",
                    icon="cross",
                    custom=custom,
                    callback_data=f"reset:confirm:{which}",
                )
            ],
        ]
    }


def admin_commands_text(custom=None):
    return (
        f"{em('admcmd', custom)} <b>Админ-команды · {BRAND}</b>\n"
        "<i>Нажми на команду, чтобы скопировать. Доступно только администратору.</i>\n\n"
        "<blockquote><b>Команды:</b>\n"
        "<code>/admin</code> — <i>открыть админ-панель (в боте и в приложении)</i>\n"
        "<code>/updatepost</code> — <i>прислать пост об обновлении в ЛС на проверку</i>\n"
        "<code>/motivlist</code> — <i>прислать всю базу мотиваций (40 шт.) тебе в личку</i>\n"
        "<code>/dbbackup</code> — <i>скачать резервную копию базы streaks.db в ЛС</i>\n"
        "<code>/dbrestore</code> — <i>восстановить базу (отправь файл .db с подписью /dbrestore)</i>\n"
        "<code>/recap</code> — <i>отправить итоги недели в чат</i>\n"
        "<code>/pin</code> — <i>создать или перезакрепить единый лидерборд в группе</i>\n"
        "<code>/asktime 20</code> — <i>изменить час вечернего опроса для чата</i>\n"
        "<code>/matwatch off</code> — <i>выключить или включить ловлю мата в чате</i>\n"
        "<code>/cancel</code> — <i>отменить текущий ввод в админке бота</i></blockquote>\n\n"
        "<blockquote><b>Админ-панель в мини-аппе (вкладка «Админ»):</b>\n"
        "• <b>Обзор:</b> <i>обновление закрепов, ручная рассылка опроса и объявления в группы</i>\n"
        "• <b>Люди:</b> <i>база игроков, поиск, любое число дней, удаление огоньков, блок за мат, режим, кик</i>\n"
        "• <b>Группы:</b> <i>база всех чатов, участники, авто-мат, время опроса и закреп лидерборда</i>\n"
        "• <b>Эмодзи:</b> <i>привязка Telegram Premium emoji ID на текст и кнопки (или отправь эмодзи боту в</i> <code>/admin</code><i>)</i></blockquote>"
    )


def mode_text(active_habits, name="", first_time=False, custom=None):
    hello = f"{esc(name)}, " if name else ""
    intro = (
        f"{hello}выбери, какие огоньки тебе считать:"
        if first_time
        else f"{hello}настрой, какие привычки отслеживать:"
    )
    return (
        f"{em('gear', custom)} <b>Настройка привычек</b>\n"
        f"<i>{intro}</i>\n\n"
        "<blockquote>"
        f"{em('mat', custom)} <b>Без мата</b> — огонёк за чистую речь + авто-контроль в чате\n"
        f"{em('pp', custom)} <b>Правильное питание</b> — огонёк за каждый день на ПП"
        "</blockquote>\n\n"
        f"<i>Сейчас выбрано:</i> {habits_summary(active_habits, custom)}\n"
        "<i>В опросе и лидерборде будут показываться только выбранные разделы.</i>\n\n"
        "↓ <b>Нажми нужный режим</b>"
    )


def mode_keyboard(active_habits, include_back=False, custom=None):
    cur = set(active_habits)
    rows = [
        [
            btn(
                "Маты и ПП" + (" ✓" if cur == {"mat", "pp"} else ""),
                style="success" if cur == {"mat", "pp"} else "primary",
                icon="spark",
                custom=custom,
                callback_data="mode:mat,pp",
            )
        ],
        [
            btn(
                "Только без мата" + (" ✓" if cur == {"mat"} else ""),
                style="success" if cur == {"mat"} else "primary",
                icon="mat",
                custom=custom,
                callback_data="mode:mat",
            )
        ],
        [
            btn(
                "Только ПП" + (" ✓" if cur == {"pp"} else ""),
                style="success" if cur == {"pp"} else "primary",
                icon="pp",
                custom=custom,
                callback_data="mode:pp",
            )
        ],
    ]
    if include_back:
        rows.append([btn("Готово", callback_data="mode:done", icon="check", custom=custom)])
    return {"inline_keyboard": rows}


# ==================== ВЕЧЕРНИЙ ОПРОС В ЛИЧКЕ ====================

def dm_question(day, name="", active_habits=HABITS, states=None, custom=None):
    hello = f"{esc(name)}, " if name else ""
    active = tuple(h for h in HABITS if h in (active_habits or HABITS)) or HABITS
    states = states or {}
    card_lines = []
    for habit in active:
        st = states.get(habit) or {}
        streak_str = tiktok_fire(st.get("streak", 0), custom) if st.get("streak") else "<i>старт</i>"
        card_lines.append(f"{em(habit, custom)} <b>{HABIT_TITLE[habit]}</b> · {streak_str}")
    return (
        f"{em('fire', custom)} <b>{BRAND}</b> · <code>{short_day(day)}</code>\n"
        f"<i>{hello}время отметить сегодняшний день.</i>\n\n"
        "<blockquote>" + "\n".join(card_lines) + "</blockquote>\n\n"
        "<i>Ответ сразу обновит общий лидерборд в чате.</i>\n"
        "↓ <b>Нажми на выполненные привычки</b>"
    )


def dm_keyboard(day, webapp_url=None, states=None, active_habits=HABITS, custom=None):
    """Клавиатура вечернего опроса: БЕЗ кнопки «Всё закрыли», только выбранные привычки."""
    states = states or {}
    active = tuple(h for h in HABITS if h in (active_habits or HABITS)) or HABITS

    def habit_button(habit):
        state = states.get(habit) or {}
        title = HABIT_TITLE[habit]
        if state.get("blocked"):
            return btn(
                f"{title} — мат в чате",
                style="danger",
                icon=habit,
                custom=custom,
                callback_data=f"d:{habit}-:{day}",
            )
        marked = bool(state.get("status"))
        return btn(
            f"{title} — {'выполнено ✓' if marked else 'отметить'}",
            style="success" if marked else "primary",
            icon=habit,
            custom=custom,
            callback_data=f"d:{habit}{'-' if marked else '+'}:{day}",
        )

    rows = [[habit_button(habit)] for habit in active]
    rows.append(
        [
            btn(
                "Не выполнено сегодня",
                style="danger",
                icon="cross",
                custom=custom,
                callback_data=f"d:none:{day}",
            )
        ]
    )
    if webapp_url:
        rows.append(
            [
                btn(
                    "Открыть приложение",
                    style="primary",
                    icon="app",
                    custom=custom,
                    web_app={"url": webapp_url},
                )
            ]
        )
    rows.append(
        [
            btn("Мои привычки", icon="gear", custom=custom, callback_data="mode:open"),
            btn("Мой стрик", icon="chart", custom=custom, callback_data="me:status"),
        ]
    )
    return {"inline_keyboard": rows}


def dm_answer_text(profile, day, note="", custom=None):
    active = active_habits_of(profile)
    card_lines = []
    for habit in active:
        state = profile["habits"][habit]
        if state["blocked"]:
            card_lines.append(f"{em(habit, custom)} <b>{HABIT_TITLE[habit]}</b> — 🚫 <i>мат в чате</i>")
        else:
            card_lines.append(
                f"{em(habit, custom)} <b>{HABIT_TITLE[habit]}</b> — {tiktok_fire(state['streak'], custom)} "
                f"· {state_badge(state, custom)}"
            )
    lines = [
        f"{em('check', custom)} <b>Ответ записан</b> · <code>{short_day(day)}</code>",
        "<i>Общий лидерборд в чате уже обновлён.</i>",
        "",
        "<blockquote>" + "\n".join(card_lines) + "</blockquote>",
    ]
    if note:
        lines += ["", f"<i>{note}</i>"]
    lines += ["", "<i>Если нужно изменить ответ — просто нажми кнопку ещё раз.</i>"]
    return "\n".join(lines)


# ==================== СТАТУС, АНОНС, НАПОМИНАНИЯ ====================

def status_text(profile, day, custom=None):
    active = active_habits_of(profile)
    blocks = []
    for habit in active:
        state = profile["habits"][habit]
        blocks.append(
            f"{em(habit, custom)} <b>{HABIT_TITLE[habit]}</b> — {tiktok_fire(state['streak'], custom)}\n"
            f"   <code>{progress_bar(state['streak'])}</code> <i>до {next_milestone(state['streak'])}</i>\n"
            f"   <i>сегодня:</i> {state_badge(state, custom)} · <i>рекорд:</i> <b>{state['best']}</b> · <i>дней:</i> <b>{state['days']}</b>"
        )
    return (
        f"{em('chart', custom)} <b>{esc(profile['name'])}</b> · <i>твои огоньки</i>\n\n"
        "<blockquote>" + "\n\n".join(blocks) + "</blockquote>\n\n"
        f"<i>Сменить отслеживаемые привычки:</i> <code>/habits</code>"
    )


def announce_text(profile, habits, day, custom=None):
    """Красивая компактная карточка в чат о продлении огонька."""
    active = active_habits_of(profile)
    shown = [h for h in habits if h in active] or list(active)
    parts = []
    for habit in shown:
        state = profile["habits"][habit]
        parts.append(f"{em(habit, custom)} <b>{HABIT_SHORT[habit]}</b> {tiktok_fire(state['streak'], custom)}")
    return (
        f"{em('fire', custom)} <b>{esc(profile['name'])}</b> <i>продлила огонёк</i>\n"
        "<blockquote>" + "  ·  ".join(parts) + "</blockquote>\n"
        "<i>Лидерборд обновлён</i>"
    )


def remind_text(stage, day, name="", custom=None):
    hello = f"{esc(name)}, " if name else ""
    if stage == "first":
        return (
            f"{em('fire', custom)} <b>Напоминание · {BRAND}</b>\n\n"
            f"<blockquote><i>{hello}ты ещё не отметилась сегодня.</i>\n"
            "Огонёк ждёт — пара секунд, и день засчитан.</blockquote>\n\n"
            "↓ <b>Отметь ниже</b>"
        )
    if stage == "second":
        return (
            f"🌙 <b>До полуночи два часа</b>\n\n"
            f"<blockquote><i>{hello}ответа пока нет — огонёк ещё не продлён.</i>\n"
            "Одно нажатие, и серия сохранится.</blockquote>\n\n"
            "↓ <b>Отметь ниже</b>"
        )
    return (
        f"⏳ <b>Последний шанс сегодня</b>\n\n"
        f"<blockquote><i>{hello}осталось 30 минут до конца дня.</i>\n"
        "Если не отметить сейчас — огонёк сгорит.</blockquote>\n\n"
        "↓ <b>Успей отметить</b>"
    )


def streak_lost_text(name, best_streak, day, custom=None):
    return (
        f"💨 <b>{esc(name)}</b>, <i>вчерашний день пропущен — огонёк сгорел.</i>\n\n"
        f"<blockquote>Лучший стрик был {tiktok_fire(best_streak, custom)}.\n"
        f"<i>Сегодня {short_day(day)} — отличный момент начать новую серию.</i></blockquote>\n\n"
        "↓ <b>Отметь сегодняшний день</b>"
    )


def user_mention(user_id, name, username=""):
    uname = (username or "").strip().lstrip("@")
    if uname:
        return f"@{esc(uname)}"
    return f'<a href="tg://user?id={user_id}"><b>{esc(name)}</b></a>'


def mat_warning_text(user_id, name, username="", custom=None):
    tag = user_mention(user_id, name, username)
    return (
        f"{em('warn', custom)} <b>Предупреждение · 1/2</b>\n"
        f"{tag}, <i>аккуратнее со словами!</i>\n\n"
        f"<blockquote>{em('mat', custom)} Первый мат за сегодня — огонёк <b>«Без мата»</b> пока цел.\n"
        "<i>Ещё один мат до конца дня — и серия сгорит.</i></blockquote>"
    )


def mat_burned_text(user_id, name, username="", custom=None):
    tag = user_mention(user_id, name, username)
    return (
        f"{em('burn', custom)} <b>Огонёк сгорел · 2/2</b>\n"
        f"{tag}, <i>второй мат за сегодня!</i>\n\n"
        f"<blockquote>{em('mat', custom)} Огонёк <b>«Без мата»</b> сгорел и закрыт до завтра.\n"
        "<i>Новая серия начнётся со следующего дня — лидерборд обновлён.</i></blockquote>"
    )


def motivation_text(item, custom=None):
    ico = item.get("emoji") or em("fire", custom)
    tag = item.get("tag") or "#дисциплина"
    rarity = item.get("rarity") or ("legendary" if item.get("legendary") else "common")
    if rarity == "legendary":
        return (
            f"🟡{em('crown', custom)} <b>ЛЕГЕНДАРНАЯ МОТИВАЦИЯ</b> {em('spark', custom)}\n"
            f"{ico} <b>{esc(item['title'])}</b>  ·  <code>{esc(tag)}</code>\n\n"
            f"<blockquote>{ico} {item['body']}</blockquote>\n\n"
            f"<i>🏆 Легендарный дроп (10%) · {em('fire', custom)} {BRAND}</i>"
        )
    if rarity == "epic":
        return (
            f"🟣 <b>ЭПИЧЕСКАЯ МОТИВАЦИЯ</b> {em('spark', custom)}\n"
            f"{ico} <b>{esc(item['title'])}</b>  ·  <code>{esc(tag)}</code>\n\n"
            f"<blockquote>{ico} {item['body']}</blockquote>\n\n"
            f"<i>🟣 Эпический дроп (15%) · {em('fire', custom)} {BRAND}</i>"
        )
    if rarity == "rare":
        return (
            f"🔵 <b>РЕДКАЯ МОТИВАЦИЯ</b>\n"
            f"{ico} <b>{esc(item['title'])}</b>  ·  <code>{esc(tag)}</code>\n\n"
            f"<blockquote>{ico} {item['body']}</blockquote>\n\n"
            f"<i>🔵 Редкий дроп (25%) · {em('fire', custom)} {BRAND}</i>"
        )
    return (
        f"⚪ <b>Обычная мотивация</b>\n"
        f"{ico} <b>{esc(item['title'])}</b>  ·  <code>{esc(tag)}</code>\n\n"
        f"<blockquote>{ico} {item['body']}</blockquote>\n\n"
        f"<i>{em('fire', custom)} {BRAND} · держим серию</i>"
    )


def broadcast_text(text, custom=None):
    cleaned = (text or "").strip()
    if not cleaned:
        return ""
    return f"{em('spark', custom)} <b>{BRAND}</b>\n\n<blockquote>{esc(cleaned)}</blockquote>"


def achievements(best):
    return [
        {"days": days, "emoji": emoji, "title": title, "done": best >= days}
        for days, emoji, title in ACHIEVEMENTS
    ]


# ==================== АДМИН-ПАНЕЛЬ ====================

def admin_home_text(users_count, chats_count, emoji_count, custom=None):
    return (
        f"{em('shield', custom)} <b>Админ-панель · {BRAND}</b>\n"
        "<i>Управление огоньками, участниками, чатами и премиум-эмодзи.</i>\n\n"
        "<blockquote>"
        f"👥 Участников: <b>{users_count}</b>\n"
        f"💬 Групповых чатов: <b>{chats_count}</b>\n"
        f"✨ Премиум-эмодзи задано: <b>{emoji_count}</b> / {len(EMOJI_SLOTS)}"
        "</blockquote>\n\n"
        "↓ <b>Выбери раздел</b>"
    )


def admin_home_keyboard(custom=None, admin_app_url=None):
    rows = []
    if admin_app_url:
        rows.append(
            [
                btn(
                    "Открыть админку в приложении",
                    style="primary",
                    icon="shield",
                    custom=custom,
                    web_app={"url": admin_app_url},
                )
            ]
        )
    rows += [
        [
            btn(
                "Участники и огоньки",
                style="primary",
                icon="fire",
                custom=custom,
                callback_data="adm:users:0",
            )
        ],
        [
            btn(
                "Премиум-эмодзи",
                style="primary",
                icon="spark",
                custom=custom,
                callback_data="adm:emojis",
            )
        ],
        [
            btn(
                "Обновить лидерборды",
                style="success",
                icon="chart",
                custom=custom,
                callback_data="adm:refresh",
            ),
            btn(
                "Разослать опрос",
                style="primary",
                icon="chat",
                custom=custom,
                callback_data="adm:askall",
            ),
        ],
        [
            btn("Чаты", icon="chat", custom=custom, callback_data="adm:chats"),
            btn("Объявление (фото/текст)", icon="spark", custom=custom, callback_data="adm:broadcast"),
        ],
        [
            btn("Отправить мотивацию", style="primary", icon="fire", custom=custom, callback_data="adm:motivate"),
            btn("Итоги недели", icon="chart", custom=custom, callback_data="adm:recap"),
        ],
        [
            btn("Вся база мотиваций", icon="cmd", custom=custom, callback_data="adm:motivlist"),
            btn("Пост об обновлении (ЛС)", icon="spark", custom=custom, callback_data="adm:updatepost"),
        ],
        [
            btn("💾 Бэкап базы (ЛС)", icon="gear", custom=custom, callback_data="adm:dbbackup"),
            btn("Админ-команды", icon="admcmd", custom=custom, callback_data="adm:commands"),
        ],
    ]
    return {"inline_keyboard": rows}


def admin_users_text(total, page, pages, custom=None):
    return (
        f"{em('shield', custom)} <b>Участники</b> <i>(всего {total})</i>\n"
        f"<i>Страница {page + 1} из {max(1, pages)}. Выбери игрока для редактирования огоньков:</i>"
    )


def admin_users_keyboard(users_slice, page, total_pages, custom=None):
    rows = []
    for item in users_slice:
        active = active_habits_of(item)
        parts = []
        if "pp" in active:
            parts.append(f"{EMOJI_SLOTS['pp'][0]}{item['habits']['pp']['streak']}")
        if "mat" in active:
            parts.append(f"{EMOJI_SLOTS['mat'][0]}{item['habits']['mat']['streak']}")
        label = f"{item['name']} · {' '.join(parts)}"
        rows.append([btn(label, style="primary", callback_data=f"adm:u:{item['user_id']}")])
    nav = []
    if page > 0:
        nav.append(btn("◀️ Назад", callback_data=f"adm:users:{page - 1}"))
    if page + 1 < total_pages:
        nav.append(btn("Вперёд ▶️", callback_data=f"adm:users:{page + 1}"))
    if nav:
        rows.append(nav)
    rows.append([btn("В меню админа", callback_data="adm:home")])
    return {"inline_keyboard": rows}


def admin_user_text(profile, chats, custom=None):
    active = active_habits_of(profile)
    uname = f"@{esc(profile['username'])}" if profile.get("username") else "<i>без username</i>"
    chat_names = ", ".join(esc(c["title"] or str(c["chat_id"])) for c in chats) or "<i>нет чатов</i>"
    lines = [
        f"{em('shield', custom)} <b>Игрок: {esc(profile['name'])}</b>",
        f"ID: <code>{profile['user_id']}</code> · {uname}",
        "",
        "<blockquote>"
        f"{em('pp', custom)} <b>ПП:</b> {tiktok_fire(profile['habits']['pp']['streak'], custom)} "
        f"(рекорд {profile['habits']['pp']['best']})\n"
        f"{em('mat', custom)} <b>Без мата:</b> {tiktok_fire(profile['habits']['mat']['streak'], custom)} "
        f"(рекорд {profile['habits']['mat']['best']})"
        f"{' · 🚫 блок за мат' if profile['habits']['mat']['blocked'] else ''}\n"
        f"<i>Режим:</i> {habits_summary(active, custom)}\n"
        f"<i>Чаты:</i> {chat_names}\n"
        f"<i>Опрос в личку:</i> {'вкл' if profile.get('dm') else 'выкл'}"
        "</blockquote>",
        "",
        "↓ <b>Выбери действие с огоньками игрока</b>",
    ]
    return "\n".join(lines)


def admin_user_keyboard(user_id, blocked_mat=False, custom=None):
    rows = [
        [
            btn(
                "Задать дни · ПП",
                style="primary",
                icon="pp",
                custom=custom,
                callback_data=f"adm:pick:{user_id}:pp",
            ),
            btn(
                "Задать дни · Маты",
                style="primary",
                icon="mat",
                custom=custom,
                callback_data=f"adm:pick:{user_id}:mat",
            ),
        ],
        [
            btn(
                "Удалить огонёк ПП",
                style="danger",
                icon="cross",
                custom=custom,
                callback_data=f"adm:del:{user_id}:pp",
            ),
            btn(
                "Удалить огонёк Маты",
                style="danger",
                icon="cross",
                custom=custom,
                callback_data=f"adm:del:{user_id}:mat",
            ),
        ],
        [
            btn(
                "Сбросить ВСЕ огоньки",
                style="danger",
                icon="cross",
                custom=custom,
                callback_data=f"adm:del:{user_id}:all",
            )
        ],
        [
            btn(
                "Снять блок за мат" if blocked_mat else "Поставить блок за мат",
                style="success" if blocked_mat else "danger",
                callback_data=f"adm:block:{user_id}:{'0' if blocked_mat else '1'}",
            )
        ],
        [
            btn("Режим: оба", callback_data=f"adm:mode:{user_id}:mat,pp"),
            btn("Только маты", callback_data=f"adm:mode:{user_id}:mat"),
            btn("Только ПП", callback_data=f"adm:mode:{user_id}:pp"),
        ],
        [
            btn("К списку игроков", callback_data="adm:users:0"),
            btn("В меню", callback_data="adm:home"),
        ],
    ]
    return {"inline_keyboard": rows}


def admin_pick_streak_text(profile, habit, custom=None):
    current = profile["habits"][habit]["streak"]
    return (
        f"{em('fire', custom)} <b>Задать огонёк · {HABIT_TITLE[habit]}</b>\n"
        f"Игрок: <b>{esc(profile['name'])}</b> (<code>{profile['user_id']}</code>)\n"
        f"<i>Сейчас:</i> {tiktok_fire(current, custom)}\n\n"
        "<blockquote>Выбери готовое число дней ниже или нажми <b>«Ввести своё число»</b> и отправь любую цифру (например, <code>5</code> или <code>21</code>).</blockquote>"
    )


def admin_pick_streak_keyboard(user_id, habit, custom=None):
    return {
        "inline_keyboard": [
            [
                btn("0", style="danger", callback_data=f"adm:set:{user_id}:{habit}:0"),
                btn("1", style="primary", callback_data=f"adm:set:{user_id}:{habit}:1"),
                btn("3", style="primary", callback_data=f"adm:set:{user_id}:{habit}:3"),
                btn("5", style="primary", callback_data=f"adm:set:{user_id}:{habit}:5"),
            ],
            [
                btn("7", style="primary", callback_data=f"adm:set:{user_id}:{habit}:7"),
                btn("14", style="primary", callback_data=f"adm:set:{user_id}:{habit}:14"),
                btn("30", style="success", callback_data=f"adm:set:{user_id}:{habit}:30"),
                btn("60", style="success", callback_data=f"adm:set:{user_id}:{habit}:60"),
            ],
            [
                btn(
                    "Ввести своё число",
                    style="primary",
                    icon="gear",
                    custom=custom,
                    callback_data=f"adm:input:{user_id}:{habit}",
                )
            ],
            [btn("Назад к игроку", callback_data=f"adm:u:{user_id}")],
        ]
    }


def admin_emojis_text(custom=None):
    custom = custom or {}
    rows = []
    for slot, (fallback, desc) in EMOJI_SLOTS.items():
        cid = custom.get(slot)
        mark = f"{em(slot, custom)} <code>{esc(cid)}</code>" if cid else f"{fallback} <i>обычный</i>"
        rows.append(f"• <b>{desc}</b> — {mark}")
    return (
        f"{em('spark', custom)} <b>Премиум-эмодзи бота</b>\n"
        "<i>Работают в тексте и на цветных кнопках (нужен Telegram Premium на аккаунте владельца бота).</i>\n\n"
        "<blockquote>" + "\n".join(rows) + "</blockquote>\n\n"
        "<i>Нажми на слот ниже и просто отправь в ответ один премиум-эмодзи из любого пака — бот сам заберёт его ID.</i>"
    )


def admin_emojis_keyboard(custom=None):
    rows = []
    slots = list(EMOJI_SLOTS.items())
    for idx in range(0, len(slots), 2):
        pair = slots[idx : idx + 2]
        rows.append(
            [
                btn(
                    desc.split("/")[0].strip(),
                    style="success" if (custom or {}).get(slot) else "primary",
                    icon=slot,
                    custom=custom,
                    callback_data=f"adm:em:{slot}",
                )
                for slot, (_, desc) in pair
            ]
        )
    rows.append(
        [
            btn("Сбросить все на обычные", style="danger", callback_data="adm:emreset"),
            btn("В меню", callback_data="adm:home"),
        ]
    )
    return {"inline_keyboard": rows}


def admin_motivate_text(chats, auto_enabled=False, custom=None):
    status = "включена (2 раза в день: 11:30–14:00 и 17:30–19:20)" if auto_enabled else "на паузе — ждёт твоей отмашки (окна 11:30–14:00 и 17:30–19:20)"
    return (
        f"{em('fire', custom)} <b>Отправка мотивации</b>\n"
        f"<i>Авто-отправка по времени: {status}</i>\n\n"
        f"<blockquote>Выбери чат ниже для рандомной карточки (⚪ 50% · 🔵 25% · 🟣 15% · 🟡 10%) или нажми <b>🏆 Легенд.</b>, чтобы сразу кинуть легендарную карточку с фото и анимацией 🎰.</blockquote>"
    )


def admin_motivate_keyboard(chats, custom=None):
    rows = [
        [
            btn(
                "Тест мне в личку",
                style="primary",
                icon="spark",
                custom=custom,
                callback_data="adm:motchat:me",
            ),
            btn(
                "🏆 Легенд. в личку",
                style="primary",
                callback_data="adm:motchat:leg:me",
            ),
        ]
    ]
    for chat in chats:
        title = chat["title"] or f"Чат {chat['chat_id']}"
        rows.append(
            [
                btn(
                    f"В чат: {title}",
                    style="success",
                    icon="chat",
                    custom=custom,
                    callback_data=f"adm:motchat:{chat['chat_id']}",
                ),
                btn(
                    "🏆 Легенд.",
                    style="primary",
                    callback_data=f"adm:motchat:leg:{chat['chat_id']}",
                ),
            ]
        )
    if chats:
        rows.append(
            [
                btn(
                    "Отправить во все чаты сразу",
                    style="danger",
                    icon="fire",
                    custom=custom,
                    callback_data="adm:motchat:all",
                )
            ]
        )
    rows.append(
        [
            btn(
                "📋 Вся база мотиваций мне (40 шт.)",
                style="primary",
                callback_data="adm:motivlist",
            )
        ]
    )
    rows.append([btn("В меню админа", callback_data="adm:home")])
    return {"inline_keyboard": rows}


# ==================== ТИТУЛЫ, ПИНКИ, ИТОГИ НЕДЕЛИ, ДУЭЛИ, КАТАЛОГ ====================

DUEL_HABIT_LABEL = {
    "both": "ПП + Без мата",
    "pp": "Правильное питание",
    "mat": "Без мата",
}


def title_choose_text(profile, custom=None):
    cur = profile.get("title") or "не выбран"
    rows = []
    for item in profile.get("titles") or []:
        mark = "✅" if item["selected"] else ("🔓" if item["unlocked"] else "🔒")
        rows.append(f"{mark} <b>{esc(item['badge'])}</b> — <i>{esc(item['desc'])}</i>")
    return (
        f"{em('crown', custom)} <b>Титулы · {BRAND}</b>\n"
        f"<i>Сейчас рядом с ником:</i> <b>{esc(cur)}</b>\n\n"
        "<blockquote>" + "\n".join(rows) + "</blockquote>\n\n"
        "↓ <b>Нажми на открытый титул, чтобы надеть</b>"
    )


def title_choose_keyboard(profile, custom=None):
    rows = []
    unlocked = [t for t in (profile.get("titles") or []) if t["unlocked"]]
    for idx in range(0, len(unlocked), 2):
        pair = unlocked[idx : idx + 2]
        rows.append(
            [
                btn(
                    t["badge"] + (" ✓" if t["selected"] else ""),
                    style="success" if t["selected"] else "primary",
                    callback_data=f"title:set:{t['key']}",
                )
                for t in pair
            ]
        )
    if profile.get("title_key"):
        rows.append([btn("Снять титул", style="danger", callback_data="title:clear")])
    return {"inline_keyboard": rows}


def nudge_dm_text(from_name, target_name, day, custom=None):
    return (
        f"👋 <b>Пинг от {esc(from_name)}!</b>\n\n"
        f"<blockquote><i>{esc(target_name)}, подруги ждут тебя в лидерборде!</i>\n"
        f"Отметь сегодняшний день (<code>{short_day(day)}</code>), пока огонёк не сгорел 🔥</blockquote>\n\n"
        "↓ <b>Отметь в один клик</b>"
    )


def nudge_menu_text(pending_members, custom=None):
    if not pending_members:
        return (
            f"{em('check', custom)} <b>Все уже отметились сегодня!</b>\n"
            "<i>Пинать некого — чат держит режим красиво 🔥</i>"
        )
    names = ", ".join(f"<b>{esc(m['name'])}</b>" for m in pending_members)
    return (
        f"👋 <b>Пнуть подруг</b>\n"
        f"<i>Сегодня ещё не отметились:</i> {names}\n\n"
        "<blockquote>Нажми на кнопку ниже — бот отправит дружелюбный пинг в личку (1 раз в день).</blockquote>"
    )


def nudge_menu_keyboard(pending_members, custom=None):
    rows = [
        [btn(f"👋 Пнуть {m['name']}", style="primary", callback_data=f"nudge:{m['user_id']}")]
        for m in pending_members[:12]
    ]
    return {"inline_keyboard": rows} if rows else None


def weekly_recap_text(recap, custom=None):
    lines = [
        f"{em('crown', custom)} <b>Итоги недели · {BRAND}</b>",
        f"<i>{esc(recap['chat_title'])} · {esc(recap['period'])}</i>",
        "",
    ]
    block = []
    if recap.get("mvp"):
        m = recap["mvp"]
        badge = f" ({esc(m['title'])})" if m.get("title") else ""
        block.append(f"👑 <b>MVP недели:</b> {esc(m['name'])}{badge} — <b>{m['score']}</b> из {m['max']} отметок")
    if recap.get("top_streak"):
        s = recap["top_streak"]
        block.append(f"{em('fire', custom)} <b>Самый длинный стрик:</b> {esc(s['name'])} — {tiktok_fire(s['streak'], custom)}")
    if recap.get("top_mat"):
        mt = recap["top_mat"]
        block.append(
            f"🤬 <b>Главный матершинник:</b> {esc(mt['name'])} "
            f"(<i>предупреждений: {mt['warns']}, сгораний: {mt['burns']}</i>)"
        )
    else:
        block.append(f"{em('mat', custom)} <b>Чистота речи:</b> ноль матов за неделю — вы легенды! ✨")
    ts = recap.get("team_streak") or {}
    block.append(f"📊 <b>Общая дисциплина чата:</b> <b>{recap.get('discipline_pct', 0)}%</b>")
    if ts.get("streak", 0) > 0:
        block.append(f"🤝 <b>Огонёк чата:</b> {tiktok_fire(ts['streak'], custom)} подряд")
    lines.append("<blockquote>" + "\n".join(block) + "</blockquote>")
    lines += ["", "<i>Новая неделя — новые рекорды! Держим прайм ✨</i>"]
    return "\n".join(lines)


def duel_invite_text(duel, custom=None):
    hlabel = DUEL_HABIT_LABEL.get(duel["habit"], duel["habit"])
    return (
        f"⚔️ <b>Вызов на дуэль · 7 дней!</b>\n\n"
        f"<blockquote><b>{esc(duel['challenger_name'])}</b> вызывает <b>{esc(duel['opponent_name'])}</b>\n"
        f"<i>Дисциплина:</i> <b>{esc(hlabel)}</b>\n"
        f"<i>Период:</i> <code>{short_day(duel['start_day'])}</code> – <code>{short_day(duel['end_day'])}</code>\n"
        f"<i>Победитель получает титул</i> <b>⚔️ Дуэлянт</b>!</blockquote>\n\n"
        f"↓ <b>{esc(duel['opponent_name'])}, принимаешь вызов?</b>"
    )


def duel_invite_keyboard(duel_id, custom=None):
    return {
        "inline_keyboard": [
            [
                btn("Принять вызов", style="success", icon="check", custom=custom, callback_data=f"duel:accept:{duel_id}"),
                btn("Отказаться", style="danger", icon="cross", custom=custom, callback_data=f"duel:decline:{duel_id}"),
            ]
        ]
    }


def duel_active_text(duel, custom=None):
    hlabel = DUEL_HABIT_LABEL.get(duel["habit"], duel["habit"])
    return (
        f"⚔️ <b>Дуэль принята!</b>\n\n"
        f"<blockquote><b>{esc(duel['challenger_name'])}</b> vs <b>{esc(duel['opponent_name'])}</b>\n"
        f"<i>Дисциплина:</i> <b>{esc(hlabel)}</b>\n"
        f"<i>Счёт:</i> <b>{duel['challenger_score']} : {duel['opponent_score']}</b> (до {duel['max_score']})\n"
        f"<i>Осталось дней:</i> <b>{duel['days_left']}</b></blockquote>\n\n"
        "<i>Следить за счётом можно в приложении во вкладке «Чаты».</i>"
    )


def duel_finished_text(duel, custom=None):
    hlabel = DUEL_HABIT_LABEL.get(duel["habit"], duel["habit"])
    if duel["winner_id"] == duel["challenger_id"]:
        verdict = f"🏆 Победила <b>{esc(duel['challenger_name'])}</b>!"
    elif duel["winner_id"] == duel["opponent_id"]:
        verdict = f"🏆 Победила <b>{esc(duel['opponent_name'])}</b>!"
    else:
        verdict = "🤝 <b>Ничья!</b> Обе держались достойно!"
    return (
        f"⚔️ <b>Итог дуэли · {esc(hlabel)}</b>\n\n"
        f"<blockquote><b>{esc(duel['challenger_name'])}</b> ({duel['challenger_score']})  vs  "
        f"<b>{esc(duel['opponent_name'])}</b> ({duel['opponent_score']})\n\n"
        f"{verdict}</blockquote>"
    )


def motivation_catalog_chunks(items, custom=None):
    """Разбивает всю базу мотиваций на читаемые сообщения по редкостям для отправки в Telegram."""
    order = (
        ("legendary", "🟡 ЛЕГЕНДАРНЫЕ (10% · фото + 🎰 + 🏆)"),
        ("epic", "🟣 ЭПИЧЕСКИЕ (15% · фото + 🤩)"),
        ("rare", "🔵 РЕДКИЕ (25% · реакция ⚡)"),
        ("common", "⚪ ОБЫЧНЫЕ (50% · текст)"),
    )
    chunks = []
    idx = 1
    for rarity_key, header in order:
        group = [it for it in items if it.get("rarity") == rarity_key]
        if not group:
            continue
        lines = [f"<b>{header} — {len(group)} шт.</b>", ""]
        for it in group:
            pic = " 🖼" if it.get("image_path") else ""
            entry = (
                f"<b>{idx}. {it['emoji']} {esc(it['title'])}</b> <code>{esc(it['tag'])}</code>{pic}\n"
                f"<blockquote>{it['body']}</blockquote>"
            )
            # Не превышаем лимит Telegram (4096 символов)
            if sum(len(x) + 1 for x in lines) + len(entry) > 3600:
                chunks.append("\n".join(lines))
                lines = [f"<b>{header} (продолжение)</b>", ""]
            lines.append(entry)
            idx += 1
        chunks.append("\n".join(lines))
    return chunks


def update_announcement_text(custom=None):
    return (
        f"{em('spark', custom)} <b>Большое обновление · {BRAND}</b>\n"
        "<i>Мы полностью пересобрали мини-апп и прокачали бота!</i>\n\n"
        "<blockquote>"
        "🧊 <b>Новый дизайн Liquid Glass</b>\n"
        "Мини-апп в стиле чистого прозрачного жидкого стекла с парящей нижней панелью и салютом из искр при отметке.\n\n"
        "⚡ <b>Мгновенный отклик без лагов</b>\n"
        "Починили задержки — отметки в боте и приложении теперь срабатывают моментально.\n\n"
        "🤝 <b>Общий огонёк чата</b>\n"
        "Растёт каждый день, когда закрылись 2 и более участников — виден прямо в закрепе и в приложении.\n\n"
        "⚔️ <b>Дуэли 1 на 1 на неделю</b>\n"
        "Вызови подругу командой <code>/duel</code> (ответом на сообщение) или прямо во вкладке «Чаты» в мини-аппе.\n\n"
        "👋 <b>Кнопка «Пнуть друга»</b>\n"
        "Если кто-то забыл отметиться — нажми 👋 в приложении или <code>/nudge</code> в чате, бот пришлёт дружелюбный пинг в личку.\n\n"
        "👑 <b>Титулы рядом с ником</b>\n"
        "Открывай значки за серии и дуэли (<code>💅 Дива ПП</code>, <code>💎 Прайм-эра</code>, <code>⚡ Машина</code>) через <code>/title</code> или в профиле.\n\n"
        "📅 <b>Теплокарта за весь месяц</b>\n"
        "Полный календарь твоей дисциплины и % идеальных дней в профиле мини-аппа.\n\n"
        "🎭 <b>40 новых мотиваций + 4 редкости</b>\n"
        "Свежие мемы из TikTok без матов и 4 уровня редкости — вплоть до 🟡 <b>Легендарных</b> с анимацией 🎰.\n\n"
        "📊 <b>Воскресные итоги недели</b>\n"
        "Каждое воскресенье в 20:30 бот подводит итоги: MVP, лучший стрик и главный матершинник недели."
        "</blockquote>\n\n"
        "<i>Открывай обновлённое приложение ниже и зацени новый стиль ✨</i>"
    )


def update_preview_keyboard(custom=None):
    return {
        "inline_keyboard": [
            [
                btn(
                    "🚀 Отправить этот пост во все чаты",
                    style="success",
                    icon="spark",
                    custom=custom,
                    callback_data="adm:pubupdate",
                )
            ],
            [btn("В меню админа", callback_data="adm:home")],
        ]
    }


def admin_chats_text(chats, store, custom=None):
    if not chats:
        return f"{em('chat', custom)} <b>Чаты</b>\n\n<blockquote><i>Бот пока не добавлен ни в один групповой чат.</i></blockquote>"
    lines = [f"{em('chat', custom)} <b>Подключённые чаты ({len(chats)})</b>", ""]
    blocks = []
    for chat in chats:
        count = len(store.members(chat["chat_id"]))
        mat_s = "вкл" if chat["mat_watch"] else "выкл"
        ask_s = f"{int(chat['ask_hour']):02d}:00" if chat["ask_hour"] is not None else "выкл"
        pin_s = "есть" if chat["pin_message_id"] else "нет"
        blocks.append(
            f"<b>{esc(chat['title'] or str(chat['chat_id']))}</b> (<code>{chat['chat_id']}</code>)\n"
            f"   <i>участников:</i> <b>{count}</b> · <i>опрос:</i> <code>{ask_s}</code> · "
            f"<i>авто-мат:</i> {mat_s} · <i>закреп:</i> {pin_s}"
        )
    lines.append("<blockquote>" + "\n\n".join(blocks) + "</blockquote>")
    return "\n".join(lines)
