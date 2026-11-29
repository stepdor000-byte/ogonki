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
    assert render.fire_line(0) == "—"
    assert render.fire_line(3) == "🔥 3"


def test_announce_text_says_marked():
    text = render.announce_text(profile("вера", 4, 0), ["mat", "pp"], "2026-11-27")
    assert "вера" in text and "продлила огонёк" in text
    assert "🫧" in text and "🥑" in text
    assert "Лидерборд обновлён" in text


def test_chat_has_no_marking_board():
    assert not hasattr(render, "board_text")
    assert not hasattr(render, "board_keyboard")


def test_leaderboard_splits_pp_and_mat_without_totals_or_date():
    profiles = [profile("вера", 4, 0, user_id=7), profile("Аня", 1, 3, user_id=8)]
    text = render.leaderboard_text(profiles, "2026-11-27", "Друзья")
    assert "общий лидерборд" in text
    assert "27.11" not in text
    assert "всего" not in text
    assert "<i>Друзья" in text
    assert "🥑 <b>Правильное питание</b>" in text
    assert "🫧 <b>Без мата</b>" in text
    assert "👑 <b>Аня</b> — 🔥 <b>3</b>" in text
    assert "👑 <b>вера</b> — 🔥 <b>4</b>" in text
    assert "\n\n· <b>вера</b>" in text
    assert "— <i>—</i>" not in text
    assert "каждая кнопка" not in text


def test_leaderboard_for_empty_chat_asks_to_join():
    text = render.leaderboard_text([], "2026-11-27")
    assert "/join" in text


def test_leaderboard_respects_user_active_habits():
    p_mat_only = {**profile("ульяна", 3, 0, 1), "active_habits": ("mat",)}
    p_both = {**profile("соня", 1, 2, 2), "active_habits": ("mat", "pp")}
    text = render.leaderboard_text([p_mat_only, p_both], "2026-11-27", "Друзья", "20:00", 20)
    pp_block, mat_block = text.split("🫧 <b>Без мата</b>")
    assert "соня" in pp_block
    assert "ульяна" not in pp_block
    assert "ульяна" in mat_block
    assert mat_block.index("ульяна") < mat_block.index("соня")
    assert "опрос в 20:00" in text


def test_habits_are_mat_and_pp():
    assert logic.HABITS == ("mat", "pp")
    assert render.HABIT_EMOJI == {"mat": "🫧", "pp": "🥑"}


def test_dm_keyboard_has_no_all_button_and_filters_habits():
    keyboard = render.dm_keyboard("2026-11-27")["inline_keyboard"]
    actions = [button["callback_data"] for row in keyboard for button in row if "callback_data" in button]
    assert "d:all:2026-11-27" not in actions
    assert "d:none:2026-11-27" in actions
    assert "d:mat+:2026-11-27" in actions
    assert "d:pp+:2026-11-27" in actions

    only_mat = render.dm_keyboard("2026-11-27", active_habits=("mat",))["inline_keyboard"]
    mat_actions = [b["callback_data"] for row in only_mat for b in row if "callback_data" in b]
    assert "d:mat+:2026-11-27" in mat_actions
    assert "d:pp+:2026-11-27" not in mat_actions


def test_dm_keyboard_states_and_button_styles():
    states = {
        "mat": {"status": 1, "blocked": False},
        "pp": {"status": 0, "blocked": True},
    }
    rows = render.dm_keyboard("2026-11-27", "https://app.example/", states=states)["inline_keyboard"]

    assert rows[0][0]["callback_data"] == "d:mat-:2026-11-27"
    assert rows[0][0]["style"] == "success"
    assert rows[1][0]["callback_data"] == "d:pp-:2026-11-27"
    assert rows[1][0]["style"] == "danger"
    assert rows[2][0]["callback_data"] == "d:none:2026-11-27"
    assert rows[2][0]["style"] == "danger"
    assert rows[3][0]["web_app"]["url"] == "https://app.example/"
    assert rows[3][0]["style"] == "primary"
    assert len(rows[4]) == 2


def test_dm_answer_text_marks_days():
    text = render.dm_answer_text(profile("вера", 3, 0), "2026-11-27")
    assert "🫧 <b>Без мата</b> — 🔥 <b>3</b>" in text
    assert "🥑 <b>Правильное питание</b> — <i>—</i>" in text


def test_status_text_has_records_and_progress():
    text = render.status_text(profile("вера", 3, 2, best=9), "2026-11-27")
    assert "рекорд:</i> <b>9</b>" in text
    assert "●" in text


def test_progress_bar_grows():
    assert render.progress_bar(0).count("●") == 0
    assert render.progress_bar(3).count("●") > render.progress_bar(1).count("●")


def test_custom_emoji_rendering_in_text_and_buttons():
    ce = {"fire": "5368324170671202286", "app": "5368324170671202299"}
    assert render.em("fire", ce) == '<tg-emoji emoji-id="5368324170671202286">🔥</tg-emoji>'
    button = render.btn("Открыть", style="primary", icon="app", custom=ce, callback_data="x")
    assert button["text"] == "Открыть"
    assert button["icon_custom_emoji_id"] == "5368324170671202299"
    assert button["style"] == "primary"
