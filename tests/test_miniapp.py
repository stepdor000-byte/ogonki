import hashlib
import hmac
import json
import threading
import urllib.parse
import urllib.request

import pytest

from streakbot.miniapp import MiniApp, make_handler, verify_init_data
from streakbot.service import Service
from streakbot.storage import Storage

TOKEN = "123456:test-token"
CHAT = -1001


def sign(fields, token=TOKEN):
    check = "\n".join(f"{key}={value}" for key, value in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    digest = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urllib.parse.urlencode({**fields, "hash": digest})


def init_data(user_id=7):
    return sign(
        {
            "query_id": "AAH",
            "user": json.dumps({"id": user_id, "first_name": "Миша"}, separators=(",", ":")),
            "auth_date": "1795000000",
        }
    )


@pytest.fixture
def app():
    store = Storage(":memory:")
    store.ensure_chat(CHAT, "Друзья", is_group=True)
    store.join(CHAT, 7, "Миша")
    store.join(CHAT, 8, "Аня")
    service = Service(store)
    return MiniApp(store, service, token=TOKEN)


def test_verify_init_data_accepts_signed_payload():
    data = verify_init_data(init_data(7), TOKEN)
    assert data is not None
    assert json.loads(data["user"])["id"] == 7


def test_verify_init_data_rejects_tampering():
    assert verify_init_data(init_data(7), "other-token") is None
    assert verify_init_data("", TOKEN) is None
    assert verify_init_data("hash=deadbeef&user=%7B%7D", TOKEN) is None


def test_state_contains_habits_chats_and_board(app):
    payload = app.state(7)
    assert payload["in_game"] is True
    assert set(payload["habits"]) == {"mat", "pp"}
    assert payload["active"] == CHAT
    chat = payload["chats"][0]
    assert chat["title"] == "Друзья"
    names = {member["name"] for member in chat["members"]}
    assert names == {"Миша", "Аня"}
    assert any(member["me"] for member in chat["members"])


def test_mark_from_miniapp_updates_streak(app):
    payload = app.mark(7, "mat", 1, CHAT)
    assert payload["habits"]["mat"]["status"] == 1
    assert payload["habits"]["mat"]["streak"] == 1
    payload = app.mark(7, "mat", 0, CHAT)
    assert payload["habits"]["mat"]["status"] == 0


def test_mark_from_miniapp_refreshes_all_user_chats():
    store = Storage(":memory:")
    store.ensure_chat(-1001, "Чат 1", is_group=True)
    store.ensure_chat(-1002, "Чат 2", is_group=True)
    store.join(-1001, 7, "Аня")
    store.join(-1002, 7, "Аня")
    refreshed = []
    miniapp = MiniApp(store, Service(store), token=TOKEN, pinner=refreshed.append)
    miniapp.mark(7, "pp", 1, -1001)
    assert refreshed and set(refreshed[-1]) == {-1001, -1002}


def test_mode_from_miniapp_updates_active_habits(app):
    payload = app.set_mode(7, ["mat"], CHAT)
    assert payload["active_habits"] == ["mat"]
    me = next(m for m in payload["chats"][0]["members"] if m["me"])
    assert me["active_habits"] == ["mat"]


def test_mark_rejects_other_day(app):
    with pytest.raises(ValueError):
        app.mark(7, "mat", 1, CHAT, "2020-01-01")


def test_mark_rejects_stranger():
    store = Storage(":memory:")
    store.ensure_chat(CHAT, "Друзья", is_group=True)
    miniapp = MiniApp(store, Service(store))
    with pytest.raises(PermissionError):
        miniapp.mark(99, "mat", 1, CHAT)


def test_http_endpoints(app):
    server = __import__("http.server", fromlist=["ThreadingHTTPServer"]).ThreadingHTTPServer(
        ("127.0.0.1", 0), make_handler(app)
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        request = urllib.request.Request(host + "/api/state", headers={"X-Init-Data": init_data(7)})
        with urllib.request.urlopen(request, timeout=5) as response:
            assert response.status == 200
            payload = json.loads(response.read().decode())
        assert payload["user"]["name"] == "Миша"

        body = json.dumps({"habit": "pp", "status": 1, "chat_id": CHAT}).encode()
        request = urllib.request.Request(
            host + "/api/mark",
            data=body,
            headers={"X-Init-Data": init_data(7), "Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=5) as response:
            assert response.status == 200
            assert json.loads(response.read().decode())["habits"]["pp"]["status"] == 1

        request = urllib.request.Request(host + "/")
        with urllib.request.urlopen(request, timeout=5) as response:
            page = response.read().decode()
        assert "ЖирмаксDiscipline" in page

        with urllib.request.urlopen(host + "/health", timeout=5) as response:
            assert json.loads(response.read().decode())["ok"] is True

        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(urllib.request.Request(host + "/api/state"), timeout=5)
    finally:
        server.shutdown()


def test_state_exposes_profile_and_achievements(app):
    payload = app.state(7)
    profile = payload["profile"]
    assert profile["best"] >= 0
    assert profile["place"] in (1, 2)
    assert profile["members"] == 2
    assert set(profile["records"]) == {"mat", "pp"}
    assert len(profile["achievements"]) == 6
    assert all("done" in item for item in profile["achievements"])
    assert payload["user"]["photo"] is False


def test_photo_endpoint_without_avatar_returns_204(app):
    class NoPhotoBot:
        def user_photo(self, user_id):
            return None

    app.bot = NoPhotoBot()
    server = __import__("http.server", fromlist=["ThreadingHTTPServer"]).ThreadingHTTPServer(
        ("127.0.0.1", 0), make_handler(app)
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        request = urllib.request.Request(host + "/api/photo", headers={"X-Init-Data": init_data(7)})
        with urllib.request.urlopen(request, timeout=5) as response:
            assert response.status == 204
            assert response.read() == b""
    finally:
        server.shutdown()


def test_photo_endpoint_without_bot_returns_404(app):
    server = __import__("http.server", fromlist=["ThreadingHTTPServer"]).ThreadingHTTPServer(
        ("127.0.0.1", 0), make_handler(app)
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        request = urllib.request.Request(host + "/api/photo", headers={"X-Init-Data": init_data(7)})
        with pytest.raises(urllib.error.HTTPError) as error:
            urllib.request.urlopen(request, timeout=5)
        assert error.value.code == 404
    finally:
        server.shutdown()
