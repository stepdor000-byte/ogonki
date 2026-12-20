from datetime import date, timedelta

HABITS = ("mat", "pp")


def day_str(day):
    return day.isoformat()


def is_day(value):
    try:
        return len(value) == 10 and date.fromisoformat(value) is not None
    except (TypeError, ValueError):
        return False


def to_date(value):
    return date.fromisoformat(value)


def streak(days, today):
    """Длина серии. Если сегодня ещё не отмечено, серия считается до вчера."""
    cursor = today
    if day_str(cursor) not in days:
        cursor = today - timedelta(days=1)
    count = 0
    while day_str(cursor) in days:
        count += 1
        cursor -= timedelta(days=1)
    return count


def best_streak(days):
    ordered = sorted(to_date(value) for value in days)
    best = run = 0
    previous = None
    for current in ordered:
        run = run + 1 if previous is not None and (current - previous).days == 1 else 1
        best = max(best, run)
        previous = current
    return best


TITLES = (
    {"key": "spark", "badge": "✨ Новичок", "desc": "В игре с первых дней"},
    {"key": "diva", "badge": "💅 Дива ПП", "desc": "Рекорд ПП от 3 дней"},
    {"key": "monk", "badge": "🫧 Монах речи", "desc": "Рекорд «Без мата» от 3 дней"},
    {"key": "fire", "badge": "🔥 Огненная", "desc": "Серия от 7 дней подряд"},
    {"key": "prime", "badge": "💎 Прайм-эра", "desc": "Серия от 14 дней подряд"},
    {"key": "machine", "badge": "⚡ Машина", "desc": "Серия от 30 дней подряд"},
    {"key": "duelist", "badge": "⚔️ Дуэлянт", "desc": "Победа в дуэли 1 на 1"},
    {"key": "legend", "badge": "👑 Легенда", "desc": "Серия от 60 дней или 3 победы в дуэлях"},
)

TITLE_MAP = {item["key"]: item for item in TITLES}


def unlocked_titles(best_pp, best_mat, duel_wins=0, selected=""):
    best_any = max(best_pp, best_mat)
    checks = {
        "spark": True,
        "diva": best_pp >= 3,
        "monk": best_mat >= 3,
        "fire": best_any >= 7,
        "prime": best_any >= 14,
        "machine": best_any >= 30,
        "duelist": duel_wins >= 1,
        "legend": best_any >= 60 or duel_wins >= 3,
    }
    return [
        {
            **item,
            "unlocked": bool(checks.get(item["key"], False)),
            "selected": item["key"] == selected and bool(checks.get(item["key"], False)),
        }
        for item in TITLES
    ]


def title_badge(key):
    item = TITLE_MAP.get(key or "")
    return item["badge"] if item else ""


def team_streak(daily_counts, today, min_members=2):
    """Общий огонёк чата: растёт, если в день закрылись min_members и более участников."""
    today_s = day_str(today)
    today_done = daily_counts.get(today_s, 0)
    lit_today = today_done >= min_members
    cursor = today if lit_today else today - timedelta(days=1)
    count = 0
    while daily_counts.get(day_str(cursor), 0) >= min_members:
        count += 1
        cursor -= timedelta(days=1)
    return {
        "streak": count,
        "today_done": today_done,
        "needed": min_members,
        "lit_today": lit_today,
    }
