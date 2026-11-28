from datetime import date, timedelta

from streakbot import logic, render

TODAY = date(2026, 11, 27)


def days(*offsets):
    return {logic.day_str(TODAY - timedelta(days=offset)) for offset in offsets}


def profile(name, mat, pp, user_id=1, best=None):
    def state(streak, done):
        return {
            "streak": streak,
            "best": best if best is not None else streak,
            "days": streak,
            "status": 1 if done else 0,
            "blocked": False,
        }

    return {
        "user_id": user_id,
        "name": name,
        "username": "",
        "dm": True,
        "total": mat + pp,
        "habits": {"mat": state(mat, mat > 0), "pp": state(pp, pp > 0)},
    }


def test_streak_counts_back_from_today():
    assert logic.streak(days(0, 1, 2), TODAY) == 3


def test_streak_survives_missing_today():
    assert logic.streak(days(1, 2, 3), TODAY) == 3


def test_streak_broken_by_gap():
    assert logic.streak(days(2, 3), TODAY) == 0
    assert logic.streak(days(0, 2, 3), TODAY) == 1


def test_best_streak_finds_longest_run():
    assert logic.best_streak(days(0, 1, 4, 5, 6)) == 3
    assert logic.best_streak(set()) == 0


def test_is_day_accepts_only_iso_dates():
    assert logic.is_day("2026-11-27")
    assert not logic.is_day("2026-11-27;drop")
    assert not logic.is_day("вчера")


def test_flame_levels():
    assert render.flame(0) == ""
    assert render.flame(2) == ""
    assert render.flame(5) == "🔥"
    assert render.flame(10) == "🔥🔥"
    assert render.flame(20) == "🔥🔥🔥"
    assert render.flame(45) == "⚡"
    assert render.flame(70) == "💎"
    assert render.flame(120) == "👑"


def test_fire_line_like_the_chat():
    assert render.fire_line(0) == "⬜"
    assert render.fire_line(3) == "🔥 3"


def test_announce_text_says_marked():
    text = render.announce_text(profile("вера", 4, 0), ["mat", "pp"], "2026-11-27")
    assert "вера" in text and "стрик отмечен" in text
    assert "🤐" in text and "🥦" in text
    assert "лидерборд обновлён" in text


def test_chat_has_no_marking_board():
    assert not hasattr(render, "board_text")
    assert not hasattr(render, "board_keyboard")


def test_leaderboard_shows_medals_and_both_habits():
    profiles = [profile("вера", 4, 0, user_id=7), profile("Аня", 1, 1, user_id=8)]
    text = render.leaderboard_text(profiles, "2026-11-27", "Друзья")
    assert "ЛИДЕРБОРД" in text and "27.11" in text
    assert "<i>Друзья</i>" in text
    assert "🥇 <b>вера</b> — 🔥 4 всего" in text
    assert "🤐 🔥 4 · 🥦 ⬜" in text
    assert "🥈 <b>Аня</b> — 🔥 2 всего" in text
    assert "🤐 🔥 1 · 🥦 🔥 1" in text
    assert "каждая кнопка" not in text


def test_leaderboard_for_empty_chat_asks_to_join():
    text = render.leaderboard_text([], "2026-11-27")
    assert "/join" in text


def test_leaderboard_shows_totals_and_records():
    profiles = [profile("Аня", 1, 1, 1), profile("вера", 5, 5, 2)]
    text = render.leaderboard_text(profiles, "2026-11-27", "Друзья", "20:00", 8)
    assert "ЛИДЕРБОРД" in text
    assert text.index("вера") < text.index("Аня")
    assert "🔥 10 всего" in text
    assert "опрос в личке в 08:00" in text


def test_habits_are_mat_and_pp():
    assert logic.HABITS == ("mat", "pp")
    assert render.HABIT_EMOJI == {"mat": "🤐", "pp": "🥦"}


def test_dm_keyboard_actions():
    keyboard = render.dm_keyboard("2026-11-27")["inline_keyboard"]
    actions = [button["callback_data"] for row in keyboard for button in row]
    assert "d:all:2026-11-27" in actions
    assert "d:none:2026-11-27" in actions
    assert "d:mat+:2026-11-27" in actions
    assert "d:pp+:2026-11-27" in actions


def test_dm_keyboard_one_full_width_button_per_row_with_state():
    states = {
        "mat": {"status": 1, "blocked": False},
        "pp": {"status": 0, "blocked": True},
    }
    rows = render.dm_keyboard("2026-11-27", "https://app.example/", states=states)["inline_keyboard"]

    assert all(len(row) == 1 for row in rows)
    assert len(rows) == 5
    assert rows[0][0]["callback_data"] == "d:all:2026-11-27"
    assert rows[0][0]["style"] == "success"
    assert rows[1][0]["text"] == "🤐 Без мата — ✅"
    assert rows[1][0]["callback_data"] == "d:mat-:2026-11-27"
    assert rows[1][0]["style"] == "success"
    assert rows[2][0]["text"] == "🥦 Правильное питание — 🚫 мат в чате"
    assert rows[2][0]["callback_data"] == "d:pp-:2026-11-27"
    assert rows[2][0]["style"] == "danger"
    assert rows[3][0]["style"] == "danger"
    assert rows[4][0]["web_app"]["url"] == "https://app.example/"


def test_dm_answer_text_marks_days():
    text = render.dm_answer_text(profile("вера", 3, 0), "2026-11-27")
    assert "🤐 маты — 🔥 3" in text
    assert "🥦 пп — ⬜" in text


def test_status_text_has_records_and_progress():
    text = render.status_text(profile("вера", 3, 2, best=9), "2026-11-27")
    assert "рекорд 9" in text
    assert "▰" in text


def test_progress_bar_grows():
    assert render.progress_bar(0).count("▰") == 0
    assert render.progress_bar(3).count("▰") > render.progress_bar(1).count("▰")
