import sqlite3

from streakbot.storage import LockedCheck, Storage

LEGACY = """
CREATE TABLE chats (
    chat_id INTEGER PRIMARY KEY, title TEXT NOT NULL DEFAULT '',
    is_group INTEGER NOT NULL DEFAULT 0, report_hour INTEGER,
    mat_watch INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE members (
    chat_id INTEGER NOT NULL, user_id INTEGER NOT NULL, name TEXT NOT NULL,
    PRIMARY KEY (chat_id, user_id)
);
CREATE TABLE checks (
    chat_id INTEGER NOT NULL, user_id INTEGER NOT NULL, habit TEXT NOT NULL,
    day TEXT NOT NULL, done INTEGER NOT NULL, source TEXT NOT NULL DEFAULT 'self',
    PRIMARY KEY (chat_id, user_id, habit, day)
);
CREATE TABLE boards (
    chat_id INTEGER NOT NULL, day TEXT NOT NULL, PRIMARY KEY (chat_id, day)
);
"""


def legacy_db(path):
    conn = sqlite3.connect(path)
    conn.executescript(LEGACY)
    conn.execute("INSERT INTO chats VALUES(-1002,'Друзья',1,20,1)")
    conn.execute("INSERT INTO members VALUES(-1002,7,'Миша')")
    conn.execute("INSERT INTO checks VALUES(-1002,7,'mat','2026-11-27',1,'self')")
    conn.commit()
    conn.close()


def test_legacy_database_is_migrated(tmp_path):
    path = tmp_path / "old.db"
    legacy_db(path)
    store = Storage(str(path))

    assert store.user(7)["name"] == "Миша"
    assert store.is_member(-1002, 7)
    assert store.streak_days(7, "mat") == {"2026-11-27"}
    assert store.chat(-1002)["timezone"] == "Europe/Moscow"
    assert store.chat(-1002)["ask_hour"] == 20


def test_legacy_members_become_global_users(tmp_path):
    path = tmp_path / "old.db"
    legacy_db(path)
    store = Storage(str(path))

    store.upsert_user(7, "Миша Новый")
    assert store.user(7)["name"] == "Миша Новый"
    store.upsert_user(9, "Аня")
    assert store.user(9)["name"] == "Аня"
    assert store.join(-1002, 7) is False
    assert store.join(-1002, 9) is True
    assert [row["name"] for row in store.members(-1002)] == ["Аня", "Миша Новый"]


def test_join_leave_and_members(tmp_path):
    store = Storage(str(tmp_path / "new.db"))
    store.ensure_chat(-1003, "Класс", is_group=True)
    assert store.join(-1003, 5, "Аня") is True
    assert store.join(-1003, 5, "Аня") is False
    assert [row["name"] for row in store.members(-1003)] == ["Аня"]
    assert store.leave(-1003, 5) is True
    assert store.members(-1003) == []
    assert store.user(5)["name"] == "Аня"


def test_mark_toggles_and_keeps_streak_set(tmp_path):
    store = Storage(str(tmp_path / "new.db"))
    store.upsert_user(5, "Аня")
    assert store.mark(5, "mat", "2026-11-27", 1) == "done"
    assert store.streak_days(5, "mat") == {"2026-11-27"}
    assert store.mark(5, "mat", "2026-11-27", 1) == "undone"
    assert store.streak_days(5, "mat") == set()


def test_auto_block_locks_the_day(tmp_path):
    store = Storage(str(tmp_path / "new.db"))
    store.upsert_user(5, "Аня")
    store.block(5, "mat", "2026-11-27")
    assert store.is_blocked(5, "mat", "2026-11-27")
    try:
        store.set_status(5, "mat", "2026-11-27", 1, "dm")
    except LockedCheck:
        pass
    else:
        raise AssertionError("отметка должна быть заблокирована")
