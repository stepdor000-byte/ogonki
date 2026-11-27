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


def test_board_text_has_sections_and_marks():
    text = render.board_text([profile("вера", 4, 0)], "2026-11-27", "Друзья")
    assert "СТРАЙК ДИСЦИПЛИНЫ" in text and "27.11" in text
    assert "🥗 <b>пп</b>" in text
    assert "🤬 <b>маты</b>" in text
    assert "🥇 <b>вера</b> — 🔥 4 <i>✅</i>" in text


def test_board_text_for_empty_chat():
    assert "/join" in render.board_text([], "2026-11-27")


def test_board_keyboard_colour_dots_and_app_button():
    profiles = [profile("вера", 4, 0, user_id=7)]
    keyboard = render.board_keyboard(profiles, "2026-11-27", "https://app.example/")
    rows = keyboard["inline_keyboard"]
    assert rows[0][0]["callback_data"] == "t:mat:7"
    assert rows[0][0]["text"].startswith("🟢")
    assert rows[0][1]["text"].startswith("⚪")
    assert rows[1][0]["web_app"]["url"] == "https://app.example/"


def test_leaderboard_shows_totals_and_records():
    profiles = [profile("Аня", 1, 1, 1), profile("вера", 5, 5, 2)]
    text = render.leaderboard_text(profiles, "2026-11-27", "Друзья", "20:00", 8)
    assert "ЛИДЕРБОРД" in text
    assert text.index("вера") < text.index("Аня")
    assert "🔥 10 всего" in text
    assert "опрос в личке в 08:00" in text


def test_habits_are_mat_and_pp():
    assert logic.HABITS == ("mat", "pp")
    assert render.HABIT_EMOJI == {"mat": "🤬", "pp": "🥗"}


def test_dm_keyboard_actions():
    keyboard = render.dm_keyboard("2026-11-27")["inline_keyboard"]
    actions = [button["callback_data"] for row in keyboard for button in row]
    assert "d:all:2026-11-27" in actions
    assert "d:pp+:2026-11-27" in actions
    assert "d:pp-:2026-11-27" in actions


def test_dm_answer_text_marks_days():
    text = render.dm_answer_text(profile("вера", 3, 0), "2026-11-27")
    assert "🤬 маты — 🔥 3" in text
    assert "🥗 пп — ⬜" in text


def test_status_text_has_records_and_progress():
    text = render.status_text(profile("вера", 3, 2, best=9), "2026-11-27")
    assert "рекорд 9" in text
    assert "▰" in text


def test_progress_bar_grows():
    assert render.progress_bar(0).count("▰") == 0
    assert render.progress_bar(3).count("▰") > render.progress_bar(1).count("▰")
