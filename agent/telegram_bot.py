"""Small Telegram Bot API client used by the video maker and by the command bot."""
import json
import time
from pathlib import Path

import requests

from .common import env


class Telegram:
    def __init__(self):
        self.token = env("TELEGRAM_BOT_TOKEN")
        self.chat_id = str(env("TELEGRAM_CHAT_ID"))
        self.api = f"https://api.telegram.org/bot{self.token}"

    def _call(self, method: str, files=None, http_timeout=120, **data):
        for attempt in range(3):  # Telegram sometimes drops the connection
            try:
                if files:
                    for f in files.values():
                        f.seek(0)
                r = requests.post(f"{self.api}/{method}", data=data, files=files,
                                  timeout=http_timeout)
                break
            except (requests.ConnectionError, requests.Timeout):
                if attempt == 2:
                    raise
                time.sleep(5 * (attempt + 1))
        r.raise_for_status()
        return r.json()["result"]

    def message(self, text: str, **extra):
        res = None
        for i in range(0, max(len(text), 1), 4000):  # Telegram limit is 4096 characters
            res = self._call("sendMessage", chat_id=self.chat_id, text=text[i:i + 4000], **extra)
        return res

    def video(self, path: Path, caption: str = ""):
        with open(path, "rb") as f:
            return self._call("sendVideo", files={"video": f}, http_timeout=600,
                              chat_id=self.chat_id, caption=caption[:1000],
                              supports_streaming="true")

    def photo(self, path: Path, caption: str = ""):
        with open(path, "rb") as f:
            return self._call("sendPhoto", files={"photo": f}, chat_id=self.chat_id,
                              caption=caption[:1000])

    def buttons(self, job_id: str, text: str):
        keyboard = {"inline_keyboard": [[
            {"text": "✅ Approve", "callback_data": f"approve:{job_id}"},
            {"text": "❌ Reject", "callback_data": f"reject:{job_id}"},
        ]]}
        return self._call("sendMessage", chat_id=self.chat_id, text=text[:4000],
                          reply_markup=json.dumps(keyboard))

    def updates(self, offset: int | None = None):
        data = {"timeout": 0, "allowed_updates": '["message","callback_query"]'}
        if offset is not None:
            data["offset"] = offset
        return self._call("getUpdates", **data)

    def quiet(self, method: str, **data):
        """For calls that may fail harmlessly (old button taps, edits)."""
        try:
            return self._call(method, **data)
        except requests.RequestException:
            return None
