import pytest

from streakbot.handlers import BotApp
from streakbot.storage import Storage


class DummyBot:
    def __init__(self):
        self.messages = []
        self.documents = []
        self.files = {}

    def send_message(self, chat_id, text, keyboard=None, effect_id=None):
        self.messages.append((chat_id, text))
        return {"message_id": len(self.messages)}

    def send_document(self, chat_id, data, filename="streaks.db", caption="", keyboard=None):
        fid = f"doc-{len(self.documents) + 1}"
        self.files[fid] = bytes(data)
        self.documents.append((chat_id, filename, bytes(data), caption, fid))
        return {"message_id": 100 + len(self.documents), "document": {"file_id": fid}}

    def download_file(self, file_id):
        return self.files[file_id]

    def set_reaction(self, chat_id, message_id, emoji="🔥", big=True):
        return True

    def edit_message(self, chat_id, message_id, text, keyboard=None):
        return {"message_id": message_id}

    def get_me(self):
        return {"username": "testbot"}


def test_storage_backup_and_restore_roundtrip(tmp_path):
    src_db = Storage(str(tmp_path / "src.db"))
    src_db.ensure_chat(-1001, "Дивы 10б", is_group=True)
    src_db.upsert_user(10, "Алина", "alina")
    src_db.join(-1001, 10)
    src_db.set_streak(10, "pp", 12, "2026-12-29")
    src_db.set_custom_emoji("fire", "543210987654321")

    blob = src_db.backup_to_bytes()
    assert blob[:15] == b"SQLite format 3"

    dst_db = Storage(str(tmp_path / "dst.db"))
    assert dst_db.stats_summary()["members"] == 0

    stats = dst_db.restore_from_bytes(blob)
    assert stats["members"] == 1
    assert stats["chats"] == 1
    assert stats["entries"] == 12
    assert stats["emojis"] == 1
    assert dst_db.custom_emojis()["fire"] == "543210987654321"
    assert dst_db.user(10)["name"] == "Алина"

    src_db.close()
    dst_db.close()


def test_storage_restore_rejects_invalid_bytes(tmp_path):
    db = Storage(str(tmp_path / "dst.db"))
    with pytest.raises(ValueError):
        db.restore_from_bytes(b"not a sqlite file at all")
    db.close()


def test_bot_dbbackup_and_dbrestore_via_telegram(tmp_path):
    src_store = Storage(str(tmp_path / "old.db"))
    src_store.ensure_chat(-10055, "Тест-чат", is_group=True)
    src_store.upsert_user(77, "Вера", "vera")
    src_store.join(-10055, 77)
    src_store.set_streak(77, "mat", 9, "2026-12-29")

    bot = DummyBot()
    old_app = BotApp(src_store, bot, admin_usernames={"adminuser"})
    old_app.on_message(
        {
            "message_id": 1,
            "chat": {"id": 500, "type": "private"},
            "from": {"id": 500, "first_name": "Admin", "username": "adminuser"},
            "text": "/dbbackup",
        }
    )
    assert len(bot.documents) == 1
    _, fname, _, caption, fid = bot.documents[0]
    assert fname.endswith(".db")
    assert "Резервная копия" in caption

    # Теперь восстанавливаем в чистый новый бот через документ с подписью /dbrestore
    new_store = Storage(str(tmp_path / "new.db"))
    new_app = BotApp(new_store, bot, admin_usernames={"adminuser"})
    new_app.on_message(
        {
            "message_id": 2,
            "chat": {"id": 500, "type": "private"},
            "from": {"id": 500, "first_name": "Admin", "username": "adminuser"},
            "caption": "/dbrestore",
            "document": {"file_id": fid, "file_name": fname},
        }
    )
    assert new_store.user(77)["name"] == "Вера"
    assert len(new_store.chats()) == 1
    assert any("полностью восстановлена" in text for _, text in bot.messages)

    src_store.close()
    new_store.close()
