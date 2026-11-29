import json
import re
import urllib.error
import urllib.request

TG_EMOJI_RE = re.compile(r'<tg-emoji\b[^>]*>(.*?)</tg-emoji>', re.DOTALL)

# Стандартные message_effect_id в Telegram Bot API (работают в личке)
EFFECT_FIRE = "5104841245755180586"
EFFECT_PARTY = "5046509860389126442"
EFFECT_HEART = "5159385139981059251"
EFFECT_LIKE = "5107584321108051014"
EFFECT_DISLIKE = "5104858069142078462"


def strip_custom_markup(text):
    return TG_EMOJI_RE.sub(r"\1", text or "")


def strip_button_icons(keyboard):
    if not keyboard or "inline_keyboard" not in keyboard:
        return keyboard
    return {
        **keyboard,
        "inline_keyboard": [
            [{k: v for k, v in btn.items() if k != "icon_custom_emoji_id"} for btn in row]
            for row in keyboard["inline_keyboard"]
        ],
    }


def _is_optional_feature_error(error):
    desc = (error.description or "").upper()
    return any(
        token in desc
        for token in (
            "CUSTOM_EMOJI",
            "DOCUMENT_INVALID",
            "ENTITY_TEXT_INVALID",
            "BUTTON_ICON",
            "ICON_CUSTOM_EMOJI",
            "EFFECT",
            "MESSAGE_EFFECT",
            "PREMIUM",
        )
    )


class ApiError(Exception):
    def __init__(self, method, description, code=None):
        super().__init__(f"{method}: {description}")
        self.method = method
        self.description = description
        self.code = code


class Bot:
    def __init__(self, token, api="https://api.telegram.org", timeout=30):
        self.base = f"{api.rstrip('/')}/bot{token}"
        self.file_base = f"{api.rstrip('/')}/file/bot{token}"
        self.timeout = timeout

    def call(self, method, params=None, timeout=None):
        request = urllib.request.Request(
            f"{self.base}/{method}",
            data=json.dumps(params or {}).encode(),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout or self.timeout) as response:
                payload = json.loads(response.read().decode())
        except urllib.error.HTTPError as error:
            try:
                payload = json.loads(error.read().decode())
            except Exception:
                payload = {}
            raise ApiError(method, payload.get("description", f"HTTP {error.code}"), error.code)
        if not payload.get("ok"):
            raise ApiError(
                method, payload.get("description", "unknown error"), payload.get("error_code")
            )
        return payload["result"]

    def get_me(self):
        return self.call("getMe")

    def get_updates(self, offset=None, timeout=20):
        params = {"timeout": timeout, "allowed_updates": ["message", "callback_query"]}
        if offset is not None:
            params["offset"] = offset
        return self.call("getUpdates", params, timeout=timeout + 20)

    def send_message(self, chat_id, text, keyboard=None, effect_id=None):
        params = {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "HTML",
            "link_preview_options": {"is_disabled": True},
        }
        if keyboard:
            params["reply_markup"] = keyboard
        if effect_id:
            params["message_effect_id"] = effect_id
        try:
            return self.call("sendMessage", params)
        except ApiError as error:
            if not _is_optional_feature_error(error):
                raise
            fallback = {
                "chat_id": chat_id,
                "text": strip_custom_markup(text),
                "parse_mode": "HTML",
                "link_preview_options": {"is_disabled": True},
            }
            if keyboard:
                fallback["reply_markup"] = strip_button_icons(keyboard)
            return self.call("sendMessage", fallback)

    def edit_message(self, chat_id, message_id, text, keyboard=None):
        params = {
            "chat_id": chat_id,
            "message_id": message_id,
            "text": text,
            "parse_mode": "HTML",
            "link_preview_options": {"is_disabled": True},
        }
        if keyboard is not None:
            params["reply_markup"] = keyboard
        try:
            return self.call("editMessageText", params)
        except ApiError as error:
            if not _is_optional_feature_error(error):
                raise
            fallback = {
                "chat_id": chat_id,
                "message_id": message_id,
                "text": strip_custom_markup(text),
                "parse_mode": "HTML",
                "link_preview_options": {"is_disabled": True},
            }
            if keyboard is not None:
                fallback["reply_markup"] = strip_button_icons(keyboard)
            return self.call("editMessageText", fallback)

    def answer_callback_query(self, callback_id, text=None, show_alert=False):
        params = {"callback_query_id": callback_id}
        if text:
            params["text"] = text
            params["show_alert"] = show_alert
        return self.call("answerCallbackQuery", params)

    def send_dice(self, chat_id, emoji="🎯"):
        return self.call("sendDice", {"chat_id": chat_id, "emoji": emoji})

    def set_reaction(self, chat_id, message_id, emoji="🔥", big=True):
        return self.call(
            "setMessageReaction",
            {
                "chat_id": chat_id,
                "message_id": message_id,
                "reaction": [{"type": "emoji", "emoji": emoji}],
                "is_big": bool(big),
            },
        )

    def user_photo(self, user_id):
        """Аватар из профиля Telegram: байты картинки или None."""
        photos = self.call("getUserProfilePhotos", {"user_id": user_id, "limit": 1})
        if not photos.get("total_count"):
            return None
        sizes = photos["photos"][0]
        info = self.call("getFile", {"file_id": sizes[-1]["file_id"]})
        path = info.get("file_path")
        if not path:
            return None
        with urllib.request.urlopen(f"{self.file_base}/{path}", timeout=self.timeout) as response:
            return response.read()

    def pin_chat_message(self, chat_id, message_id, notify=False):
        return self.call(
            "pinChatMessage",
            {
                "chat_id": chat_id,
                "message_id": message_id,
                "disable_notification": not notify,
            },
        )
