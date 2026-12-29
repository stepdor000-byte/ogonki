import json
import mimetypes
import re
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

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
        data = json.dumps(params or {}).encode()
        attempts = 1 if method == "getUpdates" else 2
        for attempt in range(attempts):
            request = urllib.request.Request(
                f"{self.base}/{method}",
                data=data,
                headers={"Content-Type": "application/json", "Connection": "close"},
            )
            try:
                with urllib.request.urlopen(request, timeout=timeout or self.timeout) as response:
                    payload = json.loads(response.read().decode())
                break
            except urllib.error.HTTPError as error:
                try:
                    payload = json.loads(error.read().decode())
                except Exception:
                    payload = {}
                raise ApiError(method, payload.get("description", f"HTTP {error.code}"), error.code)
            except OSError:
                if attempt + 1 < attempts:
                    time.sleep(0.25)
                    continue
                raise
        if not payload.get("ok"):
            raise ApiError(
                method, payload.get("description", "unknown error"), payload.get("error_code")
            )
        return payload["result"]

    def get_me(self):
        return self.call("getMe")

    def get_updates(self, offset=None, timeout=15):
        params = {"timeout": timeout, "allowed_updates": ["message", "callback_query"]}
        if offset is not None:
            params["offset"] = offset
        return self.call("getUpdates", params, timeout=timeout + 10)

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

    def _call_multipart(self, method, fields, file_field, filename, file_bytes, timeout=None):
        boundary = f"----StreakBot{uuid.uuid4().hex}"
        chunks = []
        for key, value in fields.items():
            if value is None:
                continue
            val_str = json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else str(value)
            chunks.append(
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="{key}"\r\n\r\n'
                f"{val_str}\r\n".encode("utf-8")
            )
        ctype = mimetypes.guess_type(filename)[0] or "image/jpeg"
        chunks.append(
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{file_field}"; filename="{filename}"\r\n'
            f"Content-Type: {ctype}\r\n\r\n".encode("utf-8")
        )
        chunks.append(file_bytes)
        chunks.append(f"\r\n--{boundary}--\r\n".encode("utf-8"))
        body = b"".join(chunks)

        request = urllib.request.Request(
            f"{self.base}/{method}",
            data=body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout or max(self.timeout, 45)) as response:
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

    def send_photo(self, chat_id, photo, caption="", keyboard=None, filename="photo.jpg", effect_id=None):
        """Отправляет фото: photo может быть file_id/URL (str), Path или bytes."""
        is_bytes = isinstance(photo, (bytes, bytearray))
        if isinstance(photo, Path):
            filename = photo.name
            photo = photo.read_bytes()
            is_bytes = True

        def _send(cap, kb, eff):
            if is_bytes:
                fields = {"chat_id": chat_id, "parse_mode": "HTML"}
                if cap:
                    fields["caption"] = cap
                if kb:
                    fields["reply_markup"] = kb
                if eff:
                    fields["message_effect_id"] = eff
                return self._call_multipart("sendPhoto", fields, "photo", filename, bytes(photo))
            params = {"chat_id": chat_id, "photo": photo, "parse_mode": "HTML"}
            if cap:
                params["caption"] = cap
            if kb:
                params["reply_markup"] = kb
            if eff:
                params["message_effect_id"] = eff
            return self.call("sendPhoto", params)

        try:
            return _send(caption, keyboard, effect_id)
        except ApiError as error:
            if not _is_optional_feature_error(error):
                raise
            return _send(strip_custom_markup(caption), strip_button_icons(keyboard), None)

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

    def send_document(self, chat_id, data, filename="streaks.db", caption="", keyboard=None):
        """Отправляет файл (bytes или Path) документом."""
        if isinstance(data, Path):
            filename = data.name
            data = data.read_bytes()
        fields = {"chat_id": chat_id, "parse_mode": "HTML"}
        if caption:
            fields["caption"] = caption
        if keyboard:
            fields["reply_markup"] = keyboard
        try:
            return self._call_multipart("sendDocument", fields, "document", filename, bytes(data))
        except ApiError as error:
            if not _is_optional_feature_error(error):
                raise
            fields["caption"] = strip_custom_markup(caption)
            if keyboard:
                fields["reply_markup"] = strip_button_icons(keyboard)
            return self._call_multipart("sendDocument", fields, "document", filename, bytes(data))

    def download_file(self, file_id):
        """Скачивает файл из Telegram по file_id и возвращает bytes."""
        info = self.call("getFile", {"file_id": file_id})
        path = info.get("file_path")
        if not path:
            raise ApiError("getFile", "file_path отсутствует")
        with urllib.request.urlopen(f"{self.file_base}/{path}", timeout=max(self.timeout, 45)) as response:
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
