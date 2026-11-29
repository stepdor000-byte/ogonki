from datetime import date, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import logic
from .storage import HABITS

DEFAULT_TZ = "Europe/Moscow"


def zone(name):
    try:
        return ZoneInfo(name or DEFAULT_TZ)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo(DEFAULT_TZ)


def local_now(name):
    return datetime.now(zone(name))


class Service:
    def __init__(self, storage, timezone=None, clock=None):
        self.store = storage
        self.default_tz = timezone or DEFAULT_TZ
        self.clock = clock or local_now

    # ---------- время и день ----------
    def day_for(self, chat=None):
        tz = chat["timezone"] if chat is not None else self.default_tz
        return logic.day_str(self.clock(tz).date())

    def today(self, chat=None):
        return logic.to_date(self.day_for(chat))

    # ---------- профили ----------
    def habit_state(self, user_id, habit, day):
        days = self.store.streak_days(user_id, habit)
        row = self.store.entry(user_id, habit, day)
        return {
            "streak": logic.streak(days, logic.to_date(day)),
            "best": logic.best_streak(days),
            "days": len(days),
            "status": 1 if (row is not None and row["status"]) else 0,
            "blocked": bool(row is not None and row["source"] == "auto"),
        }

    def profile(self, user_id, day, name=None):
        user = self.store.user(user_id)
        active = self.store.user_habits(user_id)
        habits = {habit: self.habit_state(user_id, habit, day) for habit in HABITS}
        total = max((habits[habit]["streak"] for habit in active), default=0)
        label = name or (user["name"] if user else str(user_id))
        return {
            "user_id": user_id,
            "name": label,
            "username": user["username"] if user else "",
            "dm": bool(user and user["dm"]),
            "active_habits": active,
            "habits_set": self.store.habits_chosen(user_id),
            "habits": habits,
            "total": total,
        }

    def chat_profiles(self, chat_id, day=None):
        chat = self.store.chat(chat_id)
        day = day or self.day_for(chat)
        profiles = [
            self.profile(member["user_id"], day, member["name"])
            for member in self.store.members(chat_id)
        ]
        return self.rank(profiles), day

    def rank(self, profiles):
        return sorted(profiles, key=lambda item: (-item["total"], item["name"].lower()))

    def user_profiles(self, user_id, day, chats=None):
        chats = chats if chats is not None else self.store.chats_of(user_id)
        return [self.profile(user_id, day, chat["title"] or str(chat["chat_id"])) for chat in chats]

    # ---------- отметки ----------
    def mark(self, user_id, habit, day, source="chat", chat_id=None, status=1):
        result = self.store.mark(user_id, habit, day, status, source, chat_id)
        state = self.habit_state(user_id, habit, day)
        return result, state
