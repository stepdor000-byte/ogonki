import sqlite3
import tempfile
from datetime import date, timedelta
from pathlib import Path

from .mat import DEFAULT_MAT_WORDS

HABITS = ("mat", "pp")

SCHEMA = """
CREATE TABLE IF NOT EXISTS chats (
    chat_id        INTEGER PRIMARY KEY,
    title          TEXT    NOT NULL DEFAULT '',
    is_group       INTEGER NOT NULL DEFAULT 0,
    report_hour    INTEGER,
    mat_watch      INTEGER NOT NULL DEFAULT 1,
    timezone       TEXT    NOT NULL DEFAULT 'Europe/Moscow',
    pin_message_id INTEGER,
    board_day      TEXT,
    ask_hour       INTEGER,
    motiv_hour     INTEGER,
    dm_enabled     INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS members (
    user_id    INTEGER PRIMARY KEY,
    name       TEXT    NOT NULL DEFAULT '',
    username   TEXT    NOT NULL DEFAULT '',
    dm         INTEGER NOT NULL DEFAULT 0,
    habits     TEXT    NOT NULL DEFAULT 'mat,pp',
    habits_set INTEGER NOT NULL DEFAULT 0,
    title      TEXT    NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS chat_members (
    chat_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    PRIMARY KEY (chat_id, user_id)
);
CREATE TABLE IF NOT EXISTS entries (
    user_id INTEGER NOT NULL,
    habit   TEXT    NOT NULL,
    day     TEXT    NOT NULL,
    status  INTEGER NOT NULL,
    source  TEXT    NOT NULL DEFAULT 'chat',
    chat_id INTEGER,
    PRIMARY KEY (user_id, habit, day)
);
CREATE TABLE IF NOT EXISTS boards (
    chat_id INTEGER NOT NULL,
    day     TEXT    NOT NULL,
    PRIMARY KEY (chat_id, day)
);
CREATE TABLE IF NOT EXISTS asks (
    user_id INTEGER NOT NULL,
    day     TEXT    NOT NULL,
    PRIMARY KEY (user_id, day)
);
CREATE TABLE IF NOT EXISTS dm_answers (
    user_id INTEGER NOT NULL,
    day     TEXT    NOT NULL,
    PRIMARY KEY (user_id, day)
);
CREATE TABLE IF NOT EXISTS reminders (
    user_id INTEGER NOT NULL,
    day     TEXT    NOT NULL,
    stage   TEXT    NOT NULL,
    PRIMARY KEY (user_id, day, stage)
);
CREATE TABLE IF NOT EXISTS losses (
    user_id INTEGER NOT NULL,
    day     TEXT    NOT NULL,
    PRIMARY KEY (user_id, day)
);
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS mat_words (
    word TEXT PRIMARY KEY
);
CREATE TABLE IF NOT EXISTS mat_warnings (
    user_id INTEGER NOT NULL,
    day     TEXT    NOT NULL,
    count   INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, day)
);
CREATE TABLE IF NOT EXISTS motivations (
    chat_id INTEGER NOT NULL,
    day     TEXT    NOT NULL,
    PRIMARY KEY (chat_id, day)
);
CREATE TABLE IF NOT EXISTS nudges (
    from_user_id INTEGER NOT NULL,
    to_user_id   INTEGER NOT NULL,
    day          TEXT    NOT NULL,
    PRIMARY KEY (from_user_id, to_user_id, day)
);
CREATE TABLE IF NOT EXISTS mat_events (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    day     TEXT    NOT NULL,
    kind    TEXT    NOT NULL
);
CREATE TABLE IF NOT EXISTS recaps (
    chat_id  INTEGER NOT NULL,
    week_key TEXT    NOT NULL,
    PRIMARY KEY (chat_id, week_key)
);
CREATE TABLE IF NOT EXISTS duels (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id       INTEGER NOT NULL,
    challenger_id INTEGER NOT NULL,
    opponent_id   INTEGER NOT NULL,
    habit         TEXT    NOT NULL DEFAULT 'both',
    start_day     TEXT    NOT NULL,
    end_day       TEXT    NOT NULL,
    status        TEXT    NOT NULL DEFAULT 'pending',
    winner_id     INTEGER,
    message_id    INTEGER
);
"""

# колонки, которых не было в первой версии базы
LEGACY_COLUMNS = {
    "chats": {
        "timezone": "TEXT NOT NULL DEFAULT 'Europe/Moscow'",
        "pin_message_id": "INTEGER",
        "board_day": "TEXT",
        "ask_hour": "INTEGER",
        "motiv_hour": "INTEGER",
        "dm_enabled": "INTEGER NOT NULL DEFAULT 1",
    },
    "members": {
        "username": "TEXT NOT NULL DEFAULT ''",
        "dm": "INTEGER NOT NULL DEFAULT 0",
        "habits": "TEXT NOT NULL DEFAULT 'mat,pp'",
        "habits_set": "INTEGER NOT NULL DEFAULT 0",
        "title": "TEXT NOT NULL DEFAULT ''",
    },
}


class LockedCheck(Exception):
    """День уже закрыт автоматически: менять отметку нельзя."""


class Storage:
    def __init__(self, path="streaks.db"):
        self.conn = sqlite3.connect(path, timeout=15, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA busy_timeout=10000")
        if path != ":memory:":
            try:
                self.conn.execute("PRAGMA journal_mode=WAL")
                self.conn.execute("PRAGMA synchronous=NORMAL")
            except sqlite3.DatabaseError:
                pass
        self._mat_cache = None
        self.conn.executescript(SCHEMA)
        self._migrate()
        self.conn.commit()

    def close(self):
        self.conn.close()

    # ---------- миграция первой версии ----------
    def _columns(self, table):
        return {row["name"] for row in self.conn.execute(f"PRAGMA table_info({table})")}

    def _migrate(self):
        tables = {
            row["name"]
            for row in self.conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        added = set()
        for table, columns in LEGACY_COLUMNS.items():
            if table not in tables:
                continue
            present = self._columns(table)
            for name, ddl in columns.items():
                if name not in present:
                    self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")
                    added.add((table, name))

        if ("chats", "ask_hour") in added:
            self.conn.execute("UPDATE chats SET ask_hour=20 WHERE is_group=1 AND ask_hour IS NULL")
        if ("chats", "motiv_hour") in added:
            self.conn.execute("UPDATE chats SET motiv_hour=12 WHERE is_group=1 AND motiv_hour IS NULL")

        version = self.conn.execute("PRAGMA user_version").fetchone()[0]
        if version < 1:
            self.conn.execute("UPDATE chats SET ask_hour=20 WHERE is_group=1 AND ask_hour=8")
            self.conn.execute("PRAGMA user_version=1")
        if version < 2:
            self.conn.executemany(
                "INSERT OR IGNORE INTO mat_words(word) VALUES(?)",
                [(w,) for w in DEFAULT_MAT_WORDS],
            )
            self.conn.execute("PRAGMA user_version=2")
        else:
            existing = self.conn.execute("SELECT COUNT(*) FROM mat_words").fetchone()[0]
            if existing == 0:
                self.conn.executemany(
                    "INSERT OR IGNORE INTO mat_words(word) VALUES(?)",
                    [(w,) for w in DEFAULT_MAT_WORDS],
                )

        if "members" in tables and "chat_id" in self._columns("members"):
            self.conn.executescript(
                """
                CREATE TABLE members_next (
                    user_id  INTEGER PRIMARY KEY,
                    name     TEXT    NOT NULL DEFAULT '',
                    username TEXT    NOT NULL DEFAULT '',
                    dm       INTEGER NOT NULL DEFAULT 0
                );
                INSERT OR IGNORE INTO members_next(user_id, name, username, dm)
                    SELECT user_id, name, username, dm FROM members;
                INSERT OR IGNORE INTO chat_members(chat_id, user_id)
                    SELECT chat_id, user_id FROM members;
                DROP TABLE members;
                ALTER TABLE members_next RENAME TO members;
                """
            )

        if "checks" in tables and "habit" in self._columns("checks"):
            self.conn.execute(
                "INSERT OR IGNORE INTO entries(user_id, habit, day, status, source, chat_id) "
                "SELECT user_id, habit, day, done, source, chat_id FROM checks"
            )
            self.conn.execute("DROP TABLE checks")

        rows = self.conn.execute(
            "SELECT user_id, day, status, source, chat_id FROM entries WHERE habit='school'"
        ).fetchall()
        for row in rows:
            self.conn.execute(
                "INSERT INTO entries(user_id, habit, day, status, source, chat_id) "
                "VALUES(?, 'pp', ?, ?, ?, ?) "
                "ON CONFLICT(user_id, habit, day) DO UPDATE SET "
                "status=excluded.status, source=excluded.source",
                (row["user_id"], row["day"], row["status"], row["source"], row["chat_id"]),
            )
        self.conn.execute("DELETE FROM entries WHERE habit='school'")

    # ---------- чаты ----------
    def ensure_chat(self, chat_id, title="", is_group=False, timezone=None):
        chat = self.chat(chat_id)
        if chat is None:
            self.conn.execute(
                "INSERT INTO chats(chat_id, title, is_group, report_hour, timezone, ask_hour, motiv_hour) "
                "VALUES(?,?,?,?,?,?,?)",
                (
                    chat_id,
                    title or "",
                    int(bool(is_group)),
                    20 if is_group else None,
                    timezone or "Europe/Moscow",
                    20 if is_group else None,
                    12 if is_group else None,
                ),
            )
            self.conn.commit()
            return self.chat(chat_id)
        if title and chat["title"] != title:
            self.conn.execute("UPDATE chats SET title=? WHERE chat_id=?", (title, chat_id))
            self.conn.commit()
        return self.chat(chat_id)

    def chat(self, chat_id):
        return self.conn.execute("SELECT * FROM chats WHERE chat_id=?", (chat_id,)).fetchone()

    def chats(self):
        return self.conn.execute("SELECT * FROM chats ORDER BY chat_id").fetchall()

    def chats_of(self, user_id):
        return self.conn.execute(
            "SELECT c.* FROM chats c JOIN chat_members m ON m.chat_id = c.chat_id "
            "WHERE m.user_id=? ORDER BY lower(c.title)",
            (user_id,),
        ).fetchall()

    def update_chat(self, chat_id, **fields):
        allowed = {
            "report_hour",
            "mat_watch",
            "timezone",
            "pin_message_id",
            "board_day",
            "ask_hour",
            "motiv_hour",
            "dm_enabled",
            "title",
        }
        pairs = {key: value for key, value in fields.items() if key in allowed}
        if not pairs:
            return
        assignments = ", ".join(f"{key}=?" for key in pairs)
        self.conn.execute(
            f"UPDATE chats SET {assignments} WHERE chat_id=?", (*pairs.values(), chat_id)
        )
        self.conn.commit()

    # ---------- люди ----------
    def upsert_user(self, user_id, name="", username=""):
        self.conn.execute(
            "INSERT INTO members(user_id, name, username) VALUES(?,?,?) "
            "ON CONFLICT(user_id) DO UPDATE SET "
            "name=CASE WHEN excluded.name <> '' THEN excluded.name ELSE members.name END, "
            "username=CASE WHEN excluded.username <> '' THEN excluded.username ELSE members.username END",
            (user_id, name or "", username or ""),
        )
        self.conn.commit()

    def user(self, user_id):
        return self.conn.execute("SELECT * FROM members WHERE user_id=?", (user_id,)).fetchone()

    def all_users(self):
        return self.conn.execute("SELECT * FROM members ORDER BY lower(name), user_id").fetchall()

    def user_habits(self, user_id):
        row = self.user(user_id)
        if not row:
            return HABITS
        raw = row["habits"] if "habits" in row.keys() else "mat,pp"
        chosen = tuple(habit for habit in HABITS if habit in (raw or "").split(","))
        return chosen or HABITS

    def habits_chosen(self, user_id):
        row = self.user(user_id)
        if not row or "habits_set" not in row.keys():
            return False
        return bool(row["habits_set"])

    def set_user_habits(self, user_id, habits):
        cleaned = tuple(habit for habit in HABITS if habit in habits)
        if not cleaned:
            raise ValueError("at least one habit required")
        self.upsert_user(user_id)
        self.conn.execute(
            "UPDATE members SET habits=?, habits_set=1 WHERE user_id=?",
            (",".join(cleaned), user_id),
        )
        self.conn.commit()
        return cleaned

    def set_dm(self, user_id, on):
        self.conn.execute("UPDATE members SET dm=? WHERE user_id=?", (int(bool(on)), user_id))
        self.conn.commit()

    def dm_users(self):
        return self.conn.execute("SELECT * FROM members WHERE dm=1").fetchall()

    def join(self, chat_id, user_id, name="", username=""):
        self.upsert_user(user_id, name, username)
        existed = self.is_member(chat_id, user_id)
        self.conn.execute(
            "INSERT OR IGNORE INTO chat_members(chat_id, user_id) VALUES(?,?)", (chat_id, user_id)
        )
        self.conn.commit()
        return not existed

    def leave(self, chat_id, user_id):
        cursor = self.conn.execute(
            "DELETE FROM chat_members WHERE chat_id=? AND user_id=?", (chat_id, user_id)
        )
        self.conn.commit()
        return cursor.rowcount > 0

    def is_member(self, chat_id, user_id):
        return (
            self.conn.execute(
                "SELECT 1 FROM chat_members WHERE chat_id=? AND user_id=?", (chat_id, user_id)
            ).fetchone()
            is not None
        )

    def members(self, chat_id):
        return self.conn.execute(
            "SELECT m.user_id, m.name, m.username, m.dm FROM chat_members cm "
            "JOIN members m ON m.user_id = cm.user_id "
            "WHERE cm.chat_id=? ORDER BY lower(m.name)",
            (chat_id,),
        ).fetchall()

    def member_ids(self, chat_id):
        rows = self.conn.execute(
            "SELECT user_id FROM chat_members WHERE chat_id=?", (chat_id,)
        ).fetchall()
        return [row["user_id"] for row in rows]

    # ---------- отметки ----------
    def entry(self, user_id, habit, day):
        return self.conn.execute(
            "SELECT * FROM entries WHERE user_id=? AND habit=? AND day=?", (user_id, habit, day)
        ).fetchone()

    def streak_days(self, user_id, habit):
        rows = self.conn.execute(
            "SELECT day FROM entries WHERE user_id=? AND habit=? AND status=1", (user_id, habit)
        ).fetchall()
        return {row["day"] for row in rows}

    def marked_any(self, user_id, day):
        return (
            self.conn.execute(
                "SELECT 1 FROM entries WHERE user_id=? AND day=? LIMIT 1", (user_id, day)
            ).fetchone()
            is not None
        )

    def is_blocked(self, user_id, habit, day):
        row = self.entry(user_id, habit, day)
        return bool(row is not None and row["source"] == "auto")

    def mark(self, user_id, habit, day, status, source="chat", chat_id=None):
        row = self.entry(user_id, habit, day)
        if row is not None and row["source"] == "auto":
            raise LockedCheck(f"{habit}:{day}")
        final = 0 if (row is not None and row["status"] == status and source != "auto") else status
        if final == 0 and source != "auto":
            self.conn.execute(
                "DELETE FROM entries WHERE user_id=? AND habit=? AND day=?", (user_id, habit, day)
            )
        else:
            self.conn.execute(
                "INSERT INTO entries(user_id, habit, day, status, source, chat_id) VALUES(?,?,?,?,?,?) "
                "ON CONFLICT(user_id, habit, day) DO UPDATE SET "
                "status=excluded.status, source=excluded.source, chat_id=excluded.chat_id",
                (user_id, habit, day, final, source, chat_id),
            )
        self.conn.commit()
        return "done" if final else "undone"

    def set_status(self, user_id, habit, day, status, source="dm", chat_id=None):
        row = self.entry(user_id, habit, day)
        if row is not None and row["source"] == "auto":
            raise LockedCheck(f"{habit}:{day}")
        if status:
            self.conn.execute(
                "INSERT INTO entries(user_id, habit, day, status, source, chat_id) VALUES(?,?,?,1,?,?) "
                "ON CONFLICT(user_id, habit, day) DO UPDATE SET status=1, source=excluded.source",
                (user_id, habit, day, source, chat_id),
            )
        else:
            self.conn.execute(
                "DELETE FROM entries WHERE user_id=? AND habit=? AND day=? AND source <> 'auto'",
                (user_id, habit, day),
            )
        self.conn.commit()

    def block(self, user_id, habit, day, chat_id=None):
        self.conn.execute(
            "INSERT INTO entries(user_id, habit, day, status, source, chat_id) VALUES(?,?,?,0,'auto',?) "
            "ON CONFLICT(user_id, habit, day) DO UPDATE SET status=0, source='auto'",
            (user_id, habit, day, chat_id),
        )
        self.conn.commit()

    def unblock(self, user_id, habit, day):
        self.conn.execute(
            "DELETE FROM entries WHERE user_id=? AND habit=? AND day=? AND source='auto'",
            (user_id, habit, day),
        )
        if habit == "mat":
            self.conn.execute(
                "DELETE FROM mat_warnings WHERE user_id=? AND day=?", (user_id, day)
            )
        self.conn.commit()

    # ---------- словарь мата и предупреждения ----------
    def mat_words(self):
        if self._mat_cache is None:
            rows = self.conn.execute("SELECT word FROM mat_words ORDER BY word").fetchall()
            self._mat_cache = tuple(row["word"] for row in rows)
        return self._mat_cache

    def add_mat_word(self, word):
        cleaned = (word or "").strip().lower().replace("ё", "е")
        if not cleaned:
            return
        self.conn.execute("INSERT OR IGNORE INTO mat_words(word) VALUES(?)", (cleaned,))
        self.conn.commit()
        self._mat_cache = None

    def remove_mat_word(self, word):
        cleaned = (word or "").strip().lower().replace("ё", "е")
        self.conn.execute("DELETE FROM mat_words WHERE word=?", (cleaned,))
        self.conn.commit()
        self._mat_cache = None

    def mat_warning_count(self, user_id, day):
        row = self.conn.execute(
            "SELECT count FROM mat_warnings WHERE user_id=? AND day=?", (user_id, day)
        ).fetchone()
        return int(row["count"]) if row else 0

    def add_mat_warning(self, user_id, day):
        self.conn.execute(
            "INSERT INTO mat_warnings(user_id, day, count) VALUES(?,?,1) "
            "ON CONFLICT(user_id, day) DO UPDATE SET count = count + 1",
            (user_id, day),
        )
        self.conn.commit()
        return self.mat_warning_count(user_id, day)

    def clear_mat_warnings(self, user_id, day=None):
        if day is None:
            self.conn.execute("DELETE FROM mat_warnings WHERE user_id=?", (user_id,))
        else:
            self.conn.execute(
                "DELETE FROM mat_warnings WHERE user_id=? AND day=?", (user_id, day)
            )
        self.conn.commit()

    def set_streak(self, user_id, habit, days_count, today):
        if habit not in HABITS:
            raise ValueError("unknown habit")
        count = max(0, int(days_count))
        if isinstance(today, str):
            today_date = date.fromisoformat(today)
        else:
            today_date = today
        self.conn.execute("DELETE FROM entries WHERE user_id=? AND habit=?", (user_id, habit))
        for offset in range(count):
            day = (today_date - timedelta(days=offset)).isoformat()
            self.conn.execute(
                "INSERT INTO entries(user_id, habit, day, status, source, chat_id) "
                "VALUES(?,?,?,1,'admin',NULL)",
                (user_id, habit, day),
            )
        self.conn.commit()
        return count

    def clear_streak(self, user_id, habit=None):
        if habit is None:
            self.conn.execute("DELETE FROM entries WHERE user_id=?", (user_id,))
        else:
            if habit not in HABITS:
                raise ValueError("unknown habit")
            self.conn.execute("DELETE FROM entries WHERE user_id=? AND habit=?", (user_id, habit))
        self.conn.commit()

    def mark_dm_answered(self, user_id, day):
        self.conn.execute(
            "INSERT OR IGNORE INTO dm_answers(user_id, day) VALUES(?,?)", (user_id, day)
        )
        self.conn.commit()

    def last_answer(self, user_id):
        row = self.conn.execute(
            "SELECT max(day) AS day FROM ("
            "  SELECT day FROM entries WHERE user_id=? AND source NOT IN ('auto', 'admin')"
            "  UNION ALL "
            "  SELECT day FROM dm_answers WHERE user_id=?"
            ")",
            (user_id, user_id),
        ).fetchone()
        return row["day"] if row else None

    # ---------- настройки и премиум-эмодзи ----------
    def get_setting(self, key, default=""):
        row = self.conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    def set_setting(self, key, value):
        self.conn.execute(
            "INSERT INTO settings(key, value) VALUES(?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, str(value)),
        )
        self.conn.commit()

    def delete_setting(self, key):
        self.conn.execute("DELETE FROM settings WHERE key=?", (key,))
        self.conn.commit()

    def custom_emojis(self):
        rows = self.conn.execute("SELECT key, value FROM settings WHERE key LIKE 'emoji:%'").fetchall()
        return {row["key"][6:]: row["value"] for row in rows if row["value"]}

    def set_custom_emoji(self, slot, emoji_id):
        self.set_setting(f"emoji:{slot}", str(emoji_id).strip())

    def clear_custom_emojis(self, slot=None):
        if slot is None:
            self.conn.execute("DELETE FROM settings WHERE key LIKE 'emoji:%'")
            self.conn.commit()
        else:
            self.delete_setting(f"emoji:{slot}")

    # ---------- служебное ----------
    def mark_board(self, chat_id, day):
        self.conn.execute("INSERT OR IGNORE INTO boards(chat_id, day) VALUES(?,?)", (chat_id, day))
        self.conn.execute("UPDATE chats SET board_day=? WHERE chat_id=?", (day, chat_id))
        self.conn.commit()

    def board_posted(self, chat_id, day):
        return self.chat(chat_id)["board_day"] == day

    def mark_asked(self, user_id, day):
        self.conn.execute("INSERT OR IGNORE INTO asks(user_id, day) VALUES(?,?)", (user_id, day))
        self.conn.commit()

    def was_reminded(self, user_id, day, stage):
        return (
            self.conn.execute(
                "SELECT 1 FROM reminders WHERE user_id=? AND day=? AND stage=?",
                (user_id, day, stage),
            ).fetchone()
            is not None
        )

    def mark_reminded(self, user_id, day, stage):
        self.conn.execute(
            "INSERT OR IGNORE INTO reminders(user_id, day, stage) VALUES(?,?,?)",
            (user_id, day, stage),
        )
        self.conn.commit()

    def was_loss(self, user_id, day):
        return (
            self.conn.execute(
                "SELECT 1 FROM losses WHERE user_id=? AND day=?", (user_id, day)
            ).fetchone()
            is not None
        )

    def mark_loss(self, user_id, day):
        self.conn.execute("INSERT OR IGNORE INTO losses(user_id, day) VALUES(?,?)", (user_id, day))
        self.conn.commit()

    def was_asked(self, user_id, day):
        return (
            self.conn.execute(
                "SELECT 1 FROM asks WHERE user_id=? AND day=?", (user_id, day)
            ).fetchone()
            is not None
        )

    def was_motivated(self, chat_id, day, slot="day"):
        key = f"{day}:{slot}" if slot else day
        return (
            self.conn.execute(
                "SELECT 1 FROM motivations WHERE chat_id=? AND day=?", (chat_id, key)
            ).fetchone()
            is not None
        )

    def mark_motivated(self, chat_id, day, slot="day"):
        key = f"{day}:{slot}" if slot else day
        self.conn.execute(
            "INSERT OR IGNORE INTO motivations(chat_id, day) VALUES(?,?)", (chat_id, key)
        )
        self.conn.commit()

    # ---------- титулы ----------
    def user_title(self, user_id):
        row = self.user(user_id)
        if not row or "title" not in row.keys():
            return ""
        return row["title"] or ""

    def set_user_title(self, user_id, title_key):
        self.upsert_user(user_id)
        self.conn.execute(
            "UPDATE members SET title=? WHERE user_id=?", ((title_key or "").strip(), user_id)
        )
        self.conn.commit()

    # ---------- пинки друзей (Nudge) ----------
    def was_nudged(self, from_user_id, to_user_id, day):
        return (
            self.conn.execute(
                "SELECT 1 FROM nudges WHERE from_user_id=? AND to_user_id=? AND day=?",
                (from_user_id, to_user_id, day),
            ).fetchone()
            is not None
        )

    def mark_nudged(self, from_user_id, to_user_id, day):
        self.conn.execute(
            "INSERT OR IGNORE INTO nudges(from_user_id, to_user_id, day) VALUES(?,?,?)",
            (from_user_id, to_user_id, day),
        )
        self.conn.commit()

    def nudged_targets(self, from_user_id, day):
        rows = self.conn.execute(
            "SELECT to_user_id FROM nudges WHERE from_user_id=? AND day=?", (from_user_id, day)
        ).fetchall()
        return {row["to_user_id"] for row in rows}

    # ---------- счётчик матов ----------
    def log_mat_event(self, chat_id, user_id, day, kind):
        self.conn.execute(
            "INSERT INTO mat_events(chat_id, user_id, day, kind) VALUES(?,?,?,?)",
            (chat_id, user_id, day, kind),
        )
        self.conn.commit()

    def mat_stats_for_user(self, user_id, since_day=None):
        if since_day:
            rows = self.conn.execute(
                "SELECT kind, COUNT(*) AS cnt FROM mat_events WHERE user_id=? AND day>=? GROUP BY kind",
                (user_id, since_day),
            ).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT kind, COUNT(*) AS cnt FROM mat_events WHERE user_id=? GROUP BY kind",
                (user_id,),
            ).fetchall()
        counts = {row["kind"]: row["cnt"] for row in rows}
        warns = counts.get("warn", 0)
        burns = counts.get("burn", 0)
        return {"warns": warns, "burns": burns, "total": warns + burns}

    def mat_stats_for_chat(self, chat_id, since_day=None):
        if since_day:
            rows = self.conn.execute(
                "SELECT user_id, kind, COUNT(*) AS cnt FROM mat_events "
                "WHERE chat_id=? AND day>=? GROUP BY user_id, kind",
                (chat_id, since_day),
            ).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT user_id, kind, COUNT(*) AS cnt FROM mat_events "
                "WHERE chat_id=? GROUP BY user_id, kind",
                (chat_id,),
            ).fetchall()
        out = {}
        for row in rows:
            uid = row["user_id"]
            bucket = out.setdefault(uid, {"warns": 0, "burns": 0, "total": 0})
            if row["kind"] == "warn":
                bucket["warns"] += row["cnt"]
            elif row["kind"] == "burn":
                bucket["burns"] += row["cnt"]
            bucket["total"] = bucket["warns"] + bucket["burns"]
        return out

    # ---------- воскресные итоги ----------
    def was_recapped(self, chat_id, week_key):
        return (
            self.conn.execute(
                "SELECT 1 FROM recaps WHERE chat_id=? AND week_key=?", (chat_id, week_key)
            ).fetchone()
            is not None
        )

    def mark_recapped(self, chat_id, week_key):
        self.conn.execute(
            "INSERT OR IGNORE INTO recaps(chat_id, week_key) VALUES(?,?)", (chat_id, week_key)
        )
        self.conn.commit()

    # ---------- дуэли 1 на 1 ----------
    def create_duel(self, chat_id, challenger_id, opponent_id, habit, start_day, end_day, message_id=None):
        cursor = self.conn.execute(
            "INSERT INTO duels(chat_id, challenger_id, opponent_id, habit, start_day, end_day, status, message_id) "
            "VALUES(?,?,?,?,?,?, 'pending', ?)",
            (chat_id, challenger_id, opponent_id, habit, start_day, end_day, message_id),
        )
        self.conn.commit()
        return self.duel(cursor.lastrowid)

    def duel(self, duel_id):
        return self.conn.execute("SELECT * FROM duels WHERE id=?", (duel_id,)).fetchone()

    def update_duel(self, duel_id, **fields):
        allowed = {"status", "winner_id", "start_day", "end_day", "message_id"}
        pairs = {key: value for key, value in fields.items() if key in allowed}
        if not pairs:
            return
        assignments = ", ".join(f"{key}=?" for key in pairs)
        self.conn.execute(f"UPDATE duels SET {assignments} WHERE id=?", (*pairs.values(), duel_id))
        self.conn.commit()

    def duels_for_chat(self, chat_id, statuses=("pending", "active")):
        marks = ",".join("?" for _ in statuses)
        return self.conn.execute(
            f"SELECT * FROM duels WHERE chat_id=? AND status IN ({marks}) ORDER BY id DESC",
            (chat_id, *statuses),
        ).fetchall()

    def duels_for_user(self, user_id, statuses=("pending", "active", "finished")):
        marks = ",".join("?" for _ in statuses)
        return self.conn.execute(
            f"SELECT * FROM duels WHERE (challenger_id=? OR opponent_id=?) AND status IN ({marks}) ORDER BY id DESC",
            (user_id, user_id, *statuses),
        ).fetchall()

    def duel_wins(self, user_id):
        row = self.conn.execute(
            "SELECT COUNT(*) AS cnt FROM duels WHERE status='finished' AND winner_id=?", (user_id,)
        ).fetchone()
        return row["cnt"] if row else 0

    # ---------- агрегаты для командного стрика и календаря ----------
    def chat_daily_completers(self, chat_id):
        rows = self.conn.execute(
            "SELECT e.day, COUNT(DISTINCT e.user_id) AS cnt "
            "FROM entries e JOIN chat_members cm ON cm.user_id = e.user_id "
            "WHERE cm.chat_id=? AND e.status=1 GROUP BY e.day",
            (chat_id,),
        ).fetchall()
        return {row["day"]: row["cnt"] for row in rows}

    def user_entries_range(self, user_id, start_day, end_day):
        rows = self.conn.execute(
            "SELECT day, habit, status, source FROM entries "
            "WHERE user_id=? AND day>=? AND day<=?",
            (user_id, start_day, end_day),
        ).fetchall()
        return {
            (row["day"], row["habit"]): {"status": row["status"], "source": row["source"]}
            for row in rows
        }

    # ---------- бэкап и перенос базы ----------
    def stats_summary(self):
        members = self.conn.execute("SELECT COUNT(*) FROM members").fetchone()[0]
        chats = self.conn.execute("SELECT COUNT(*) FROM chats WHERE is_group=1").fetchone()[0]
        entries = self.conn.execute("SELECT COUNT(*) FROM entries").fetchone()[0]
        emojis = len(self.custom_emojis())
        return {
            "members": members,
            "chats": chats,
            "entries": entries,
            "emojis": emojis,
        }

    def backup_to_bytes(self):
        """Создаёт чистый консистентный снимок базы SQLite в виде bytes (с учётом WAL)."""
        with tempfile.TemporaryDirectory() as tmpdir:
            dst_path = Path(tmpdir) / "streaks.db"
            dst = sqlite3.connect(str(dst_path))
            try:
                self.conn.backup(dst)
                dst.commit()
            finally:
                dst.close()
            return dst_path.read_bytes()

    def restore_from_bytes(self, data):
        """Проверяет и восстанавливает базу SQLite на месте через native sqlite3.backup."""
        if not isinstance(data, (bytes, bytearray)) or len(data) < 100:
            raise ValueError("Файл пустой или слишком маленький для SQLite-базы.")
        if not bytes(data[:16]).startswith(b"SQLite format 3"):
            raise ValueError("Это не файл базы данных SQLite (.db).")
        with tempfile.TemporaryDirectory() as tmpdir:
            src_path = Path(tmpdir) / "upload.db"
            src_path.write_bytes(bytes(data))
            src = sqlite3.connect(str(src_path))
            try:
                check = src.execute("PRAGMA quick_check").fetchone()
                if not check or str(check[0]).lower() != "ok":
                    raise ValueError("Файл базы повреждён (PRAGMA quick_check не пройден).")
                tables = {
                    row[0]
                    for row in src.execute("SELECT name FROM sqlite_master WHERE type='table'")
                }
                required = {"members", "chats", "entries"}
                if not required.issubset(tables):
                    raise ValueError(
                        "В файле нет нужных таблиц Огоньков (members, chats, entries)."
                    )
                src.backup(self.conn)
            finally:
                src.close()
        self._mat_cache = None
        self.conn.executescript(SCHEMA)
        self._migrate()
        self.conn.commit()
        return self.stats_summary()
