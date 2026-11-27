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
