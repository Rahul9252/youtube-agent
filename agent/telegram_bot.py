"""Telegram bot: sends you previews with Approve / Reject buttons and waits for your tap."""
import time
from pathlib import Path

import requests

from .common import env, log


class Telegram:
    def __init__(self):
        self.token = env("TELEGRAM_BOT_TOKEN")
        self.chat_id = str(env("TELEGRAM_CHAT_ID"))
        self.api = f"https://api.telegram.org/bot{self.token}"

    def _call(self, method: str, files=None, http_timeout=120, **data):
        r = requests.post(f"{self.api}/{method}", data=data, files=files, timeout=http_timeout)
        r.raise_for_status()
        return r.json()["result"]

    def message(self, text: str, **extra):
        for i in range(0, len(text), 4000):  # Telegram limit is 4096 characters
            self._call("sendMessage", chat_id=self.chat_id, text=text[i:i + 4000], **extra)

    def video(self, path: Path, caption: str = ""):
        with open(path, "rb") as f:
            self._call("sendVideo", files={"video": f}, http_timeout=600, chat_id=self.chat_id,
                       caption=caption[:1000], supports_streaming="true")

    def document(self, path: Path, caption: str = ""):
        with open(path, "rb") as f:
            self._call("sendDocument", files={"document": f}, http_timeout=600,
                       chat_id=self.chat_id, caption=caption[:1000])

    def photo(self, path: Path, caption: str = ""):
        with open(path, "rb") as f:
            self._call("sendPhoto", files={"photo": f}, chat_id=self.chat_id, caption=caption[:1000])

    def ask_approval(self, job_id: str, question: str, timeout_hours: float) -> str:
        """Returns 'approve', 'reject' or 'timeout'."""
        import json
        keyboard = {"inline_keyboard": [[
            {"text": "✅ Approve", "callback_data": f"approve:{job_id}"},
            {"text": "❌ Reject", "callback_data": f"reject:{job_id}"},
        ]]}
        # skip any old button presses
        old = self._call("getUpdates", offset=-1, timeout=0)
        offset = old[-1]["update_id"] + 1 if old else 0
        self.message(question, reply_markup=json.dumps(keyboard))

        deadline = time.time() + timeout_hours * 3600
        while time.time() < deadline:
            try:
                updates = self._call("getUpdates", offset=offset, timeout=50, http_timeout=80,
                                     allowed_updates='["callback_query"]')
            except requests.RequestException:
                time.sleep(10)
                continue
            for u in updates:
                offset = u["update_id"] + 1
                cq = u.get("callback_query")
                if not cq or str(cq["message"]["chat"]["id"]) != self.chat_id:
                    continue  # ignore anyone except you
                action, _, jid = cq.get("data", "").partition(":")
                if jid != job_id:
                    continue
                self._call("answerCallbackQuery", callback_query_id=cq["id"],
                           text="Approved ✅" if action == "approve" else "Rejected ❌")
                log(f"Telegram: {action} for {job_id}")
                return action
        return "timeout"
