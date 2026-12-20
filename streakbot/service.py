import calendar
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import logic
from .storage import HABITS

DEFAULT_TZ = "Europe/Moscow"

MONTH_NAMES_RU = (
    "",
    "Январь",
    "Февраль",
    "Март",
    "Апрель",
    "Май",
    "Июнь",
    "Июль",
    "Август",
    "Сентябрь",
    "Октябрь",
    "Ноябрь",
    "Декабрь",
)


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
        wins = self.store.duel_wins(user_id)
        raw_title = self.store.user_title(user_id)
        titles = logic.unlocked_titles(
            habits["pp"]["best"], habits["mat"]["best"], duel_wins=wins, selected=raw_title
        )
        active_title = next((t for t in titles if t["selected"]), None)
        since_week = logic.day_str(logic.to_date(day) - timedelta(days=6))
        return {
            "user_id": user_id,
            "name": label,
            "username": user["username"] if user else "",
            "dm": bool(user and user["dm"]),
            "active_habits": active,
            "habits_set": self.store.habits_chosen(user_id),
            "habits": habits,
            "total": total,
            "title_key": active_title["key"] if active_title else "",
            "title": active_title["badge"] if active_title else "",
            "titles": titles,
            "duel_wins": wins,
            "mat_stats": self.store.mat_stats_for_user(user_id),
            "mat_week": self.store.mat_stats_for_user(user_id, since_day=since_week),
        }

    def chat_team_streak(self, chat_id, day=None, min_members=2):
        chat = self.store.chat(chat_id)
        day = day or self.day_for(chat)
        daily = self.store.chat_daily_completers(chat_id)
        return logic.team_streak(daily, logic.to_date(day), min_members=min_members)

    def month_heatmap(self, user_id, day):
        """Теплокарта за текущий календарный месяц для профиля в мини-аппе."""
        today_d = logic.to_date(day)
        first_day = today_d.replace(day=1)
        total_days = calendar.monthrange(today_d.year, today_d.month)[1]
        last_day = today_d.replace(day=total_days)
        active = self.store.user_habits(user_id)
        entries = self.store.user_entries_range(
            user_id, logic.day_str(first_day), logic.day_str(last_day)
        )
        cells = []
        ideal = 0
        elapsed = 0
        for num in range(1, total_days + 1):
            cur = today_d.replace(day=num)
            cur_s = logic.day_str(cur)
            if cur > today_d:
                state = "future"
            else:
                elapsed += 1
                done = sum(
                    1 for h in active if (entries.get((cur_s, h)) or {}).get("status") == 1
                )
                mat_blocked = (entries.get((cur_s, "mat")) or {}).get("source") == "auto"
                if done == len(active) and active:
                    state = "all"
                    ideal += 1
                elif mat_blocked:
                    state = "mat_fail"
                elif done > 0:
                    state = "part"
                else:
                    state = "miss"
            cells.append(
                {
                    "date": cur_s,
                    "num": num,
                    "state": state,
                    "is_today": cur == today_d,
                }
            )
        pct = round(ideal / elapsed * 100) if elapsed else 0
        return {
            "label": f"{MONTH_NAMES_RU[today_d.month]} {today_d.year}",
            "first_weekday": first_day.weekday(),  # 0=Пн .. 6=Вс
            "days": cells,
            "ideal_days": ideal,
            "elapsed_days": elapsed,
            "pct": pct,
        }

    def weekly_recap(self, chat_id, day=None):
        """Статистика чата за последние 7 дней (для воскресных итогов)."""
        chat = self.store.chat(chat_id)
        day = day or self.day_for(chat)
        end_d = logic.to_date(day)
        start_d = end_d - timedelta(days=6)
        start_s = logic.day_str(start_d)
        members = self.store.members(chat_id)
        mat_by_user = self.store.mat_stats_for_chat(chat_id, since_day=start_s)

        mvp = None
        top_streak = None
        total_done = 0
        total_possible = 0
        for m in members:
            uid = m["user_id"]
            prof = self.profile(uid, day, m["name"])
            active = prof["active_habits"]
            entries = self.store.user_entries_range(uid, start_s, day)
            done = 0
            for offset in range(7):
                d_s = logic.day_str(start_d + timedelta(days=offset))
                for h in active:
                    if (entries.get((d_s, h)) or {}).get("status") == 1:
                        done += 1
            possible = 7 * len(active)
            total_done += done
            total_possible += possible
            if mvp is None or done > mvp["score"]:
                mvp = {"user_id": uid, "name": prof["name"], "title": prof["title"], "score": done, "max": possible}
            if top_streak is None or prof["total"] > top_streak["streak"]:
                top_streak = {"user_id": uid, "name": prof["name"], "title": prof["title"], "streak": prof["total"]}

        top_mat = None
        if mat_by_user:
            worst_uid, worst = max(
                mat_by_user.items(), key=lambda kv: (kv[1]["burns"], kv[1]["total"])
            )
            if worst["total"] > 0:
                u = self.store.user(worst_uid)
                top_mat = {
                    "user_id": worst_uid,
                    "name": u["name"] if u else str(worst_uid),
                    **worst,
                }

        pct = round(total_done / total_possible * 100) if total_possible else 0
        return {
            "chat_title": chat["title"] if chat else str(chat_id),
            "period": f"{start_d.strftime('%d.%m')}–{end_d.strftime('%d.%m')}",
            "members_count": len(members),
            "mvp": mvp if (mvp and mvp["score"] > 0) else None,
            "top_streak": top_streak if (top_streak and top_streak["streak"] > 0) else None,
            "top_mat": top_mat,
            "discipline_pct": pct,
            "team_streak": self.chat_team_streak(chat_id, day),
        }

    # ---------- дуэли 1 на 1 ----------
    def duel_summary(self, duel_row, day):
        if not duel_row:
            return None
        habit = duel_row["habit"]
        tracked = HABITS if habit == "both" else (habit,)
        start_d = logic.to_date(duel_row["start_day"])
        end_d = logic.to_date(duel_row["end_day"])
        today_d = logic.to_date(day)
        eval_end = min(today_d, end_d)

        def score_of(uid):
            if eval_end < start_d:
                return 0
            entries = self.store.user_entries_range(
                uid, duel_row["start_day"], logic.day_str(eval_end)
            )
            pts = 0
            days_span = (eval_end - start_d).days + 1
            for offset in range(days_span):
                d_s = logic.day_str(start_d + timedelta(days=offset))
                for h in tracked:
                    if (entries.get((d_s, h)) or {}).get("status") == 1:
                        pts += 1
            return pts

        c_user = self.store.user(duel_row["challenger_id"])
        o_user = self.store.user(duel_row["opponent_id"])
        c_score = score_of(duel_row["challenger_id"])
        o_score = score_of(duel_row["opponent_id"])
        days_total = (end_d - start_d).days + 1
        days_left = max(0, (end_d - today_d).days + 1) if duel_row["status"] == "active" else 0
        winner_id = duel_row["winner_id"]
        if duel_row["status"] == "active" and today_d > end_d:
            if c_score > o_score:
                winner_id = duel_row["challenger_id"]
            elif o_score > c_score:
                winner_id = duel_row["opponent_id"]
            else:
                winner_id = None
        return {
            "id": duel_row["id"],
            "chat_id": duel_row["chat_id"],
            "challenger_id": duel_row["challenger_id"],
            "challenger_name": c_user["name"] if c_user else str(duel_row["challenger_id"]),
            "opponent_id": duel_row["opponent_id"],
            "opponent_name": o_user["name"] if o_user else str(duel_row["opponent_id"]),
            "habit": habit,
            "start_day": duel_row["start_day"],
            "end_day": duel_row["end_day"],
            "status": duel_row["status"],
            "challenger_score": c_score,
            "opponent_score": o_score,
            "max_score": days_total * len(tracked),
            "days_left": days_left,
            "winner_id": winner_id,
            "expired": duel_row["status"] == "active" and today_d > end_d,
        }

    def settle_duels(self, chat_id, day):
        """Завершает дуэли, срок которых истёк, и возвращает список завершённых."""
        settled = []
        for row in self.store.duels_for_chat(chat_id, statuses=("active",)):
            summary = self.duel_summary(row, day)
            if summary["expired"]:
                self.store.update_duel(row["id"], status="finished", winner_id=summary["winner_id"])
                summary["status"] = "finished"
                settled.append(summary)
        return settled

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
