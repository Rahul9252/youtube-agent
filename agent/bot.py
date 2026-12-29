"""Telegram command bot. GitHub runs it every 5 minutes (.github/workflows/bot.yml).

Commands (only from your TELEGRAM_CHAT_ID):
  /short [topic]   make a Short        (no topic = next pending topic)
  /long [topic]    make a long video
  /both [topic]    make both
  /story <text>    make a long video from your story   (/storyshort for a Short)
  /kids [story]    make a kids Short  (no story = next in the kids list)
  /kidstopics      show the next kids stories
  /add <topic>     add a topic to the daily list
  /topics          show the next pending topics
  /status          show videos waiting for your approval
  /help            show this list
Plus the ✅ Approve / ❌ Reject buttons under each preview.
"""
import csv
import datetime as dt
import io
import json
import os
import re
import subprocess
import tempfile
import zipfile
from pathlib import Path

import requests

from .common import ROOT, load_config, log, save_json
from .pipeline import JOBS, KIDS_TOPICS, ROOT as _R, TOPICS, set_status
from .telegram_bot import Telegram

STORIES = ROOT / "state" / "stories"
REPO = os.environ.get("GITHUB_REPOSITORY", "")
HELP = __doc__.split("Commands", 1)[1].split("\n", 1)[1].replace("\n  ", "\n")
FORMATS = {"short": "short", "long": "long", "both": "short,long"}


def gh(method: str, path: str, **kw) -> requests.Response:
    r = requests.request(
        method, f"https://api.github.com/repos/{REPO}{path}", timeout=60,
        headers={"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
                 "Accept": "application/vnd.github+json"}, **kw)
    r.raise_for_status()
    return r


def read_topics(path: Path = TOPICS) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


class Bot:
    def __init__(self):
        self.tg = Telegram()
        self.cfg = load_config()
        self.dispatches: list[dict] = []
        self.changed = False

    # ---------- commands ----------
    def on_message(self, msg: dict) -> None:
        if str(msg.get("chat", {}).get("id")) != self.tg.chat_id:
            return  # ignore everyone except you
        text = (msg.get("text") or "").strip()
        m = re.match(r"^/(\w+)(?:@\w+)?\s*(.*)$", text, re.S)
        if not m:
            self.tg.message("Send /help to see what I can do.")
            return
        cmd, arg = m.group(1).lower(), m.group(2).strip()

        if cmd in FORMATS:
            self.dispatches.append({"topic": arg, "formats": FORMATS[cmd]})
            what = arg or "the next topic in your list"
            self.tg.message(f"⏳ Making {cmd} video(s) for: {what}\n"
                            "Preview arrives in about 5–15 minutes.")
        elif cmd == "kids":
            self.dispatches.append({"topic": arg, "formats": "kids"})
            self.tg.message(f"🧒 Making a kids Short: {arg or 'next story in the kids list'}\n"
                            "Preview arrives in about 5–15 minutes.")
        elif cmd == "kidstopics":
            pending = [r["topic"] for r in read_topics(KIDS_TOPICS) if r["status"] == "pending"]
            lines = "\n".join(f"{i + 1}. {t}" for i, t in enumerate(pending[:15]))
            self.tg.message(f"Next kids stories ({len(pending)} pending):\n"
                            f"{lines or '— list finished, Gemini will pick new stories'}")
        elif cmd in ("story", "storyshort"):
            if len(arg) < 40:
                self.tg.message("Send it like this:\n/story <your full story in one message>")
                return
            STORIES.mkdir(parents=True, exist_ok=True)
            path = STORIES / f"{dt.datetime.now():%Y%m%d-%H%M%S}.txt"
            path.write_text(arg, encoding="utf-8")
            self.changed = True
            fmt = "short" if cmd == "storyshort" else "long"
            self.dispatches.append({"story_file": str(path.relative_to(ROOT)), "formats": fmt})
            self.tg.message(f"📖 Got your story ({len(arg.split())} words). Making a {fmt} video — "
                            "preview in about 10–20 minutes.")
        elif cmd == "add":
            if not arg:
                self.tg.message("Send it like this:\n/add Shiv Tandav Stotram ka arth")
                return
            with open(TOPICS, "a", encoding="utf-8", newline="") as f:
                csv.writer(f).writerow([arg.replace("\n", " "), "pending"])
            self.changed = True
            self.tg.message(f"➕ Added: {arg}")
        elif cmd == "topics":
            pending = [r["topic"] for r in read_topics() if r["status"] == "pending"]
            lines = "\n".join(f"{i + 1}. {t}" for i, t in enumerate(pending[:15]))
            self.tg.message(f"Next topics ({len(pending)} pending):\n{lines or '— none, use /add'}")
        elif cmd == "status":
            jobs = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(JOBS.glob("*.json"))]
            waiting = [j for j in jobs if j["status"] == "pending"]
            lines = "\n".join(f"• {j['fmt']}: {j['meta']['title']}" for j in waiting)
            self.tg.message(f"Waiting for your approval: {len(waiting)}\n{lines}".strip())
        else:
            self.tg.message(HELP)

    # ---------- approve / reject ----------
    def on_callback(self, cq: dict) -> None:
        msg = cq.get("message", {})
        if str(msg.get("chat", {}).get("id")) != self.tg.chat_id:
            return
        action, _, jid = cq.get("data", "").partition(":")
        path = JOBS / f"{jid}.json"
        if not path.exists():  # keep the buttons so you can tap again later
            self.tg.quiet("answerCallbackQuery", callback_query_id=cq["id"],
                          text="Not ready yet — tap again in a few minutes.", show_alert="true")
            self.tg.message("⏳ That video isn't saved yet (or its run was cancelled). "
                            "Tap the button again in a few minutes.",
                            reply_to_message_id=msg.get("message_id"))
            return
        self.tg.quiet("answerCallbackQuery", callback_query_id=cq["id"],
                      text="Working on it…")
        self.tg.quiet("editMessageReplyMarkup", chat_id=self.tg.chat_id,
                      message_id=msg.get("message_id"), reply_markup='{"inline_keyboard":[]}')
        job = json.loads(path.read_text(encoding="utf-8"))
        if job["status"] != "pending":
            self.tg.message(f"Already {job['status']}: {job['meta']['title']}")
            return

        tfile = _R / job.get("topics_file", "topics.csv")
        if action == "approve":
            self.publish(job)
            job["status"] = "approved"
            if job.get("from_list"):
                set_status(job["topic"], "done", tfile)
        else:
            job["status"] = "rejected"
            if job.get("from_list"):
                rows = {r["topic"]: r["status"] for r in read_topics(tfile)}
                if rows.get(job["topic"]) == "review":
                    set_status(job["topic"], "rejected", tfile)
            self.tg.message(f"❌ Rejected: {job['meta']['title']}\n"
                            "Send /short or /long with a topic to make a new one.")
        save_json(path, job)
        self.changed = True

    def publish(self, job: dict) -> None:
        if self.cfg.get("upload_mode") == "api":
            from .uploader import upload
            with tempfile.TemporaryDirectory() as tmp:
                video, thumb = self.download_artifact(job, Path(tmp))
                vid = upload(video, job["meta"], self.cfg, thumb if job["fmt"] == "long" else None,
                             kids=job.get("kids", False))
            self.tg.message(f"🎉 Published: https://youtu.be/{vid}")
            return
        quality = ("" if job.get("full_quality") else
                   f"\nFull 1080p file (7 days): {job.get('run_url')} → Artifacts")
        self.tg.message(f"✅ Approved! Save the video above ⬆️ and upload it in YouTube Studio.{quality}",
                        reply_to_message_id=job["video_msg_id"])
        kids_note = ("\n🧒 Upload to your KIDS channel and set Audience = 'Yes, it's made for kids'."
                     if job.get("kids") else "")
        self.tg.message(job["text"] + "\n⚠️ In YouTube Studio set 'Altered or synthetic content' = Yes."
                        + kids_note)

    def download_artifact(self, job: dict, folder: Path) -> tuple[Path, Path | None]:
        arts = gh("GET", f"/actions/artifacts?name={job['artifact']}").json()["artifacts"]
        if not arts:
            raise RuntimeError("Video files expired (kept 7 days). Make it again.")
        data = gh("GET", f"/actions/artifacts/{arts[0]['id']}/zip").content
        zipfile.ZipFile(io.BytesIO(data)).extractall(folder)
        video = next(folder.rglob(job["video_name"]))
        thumb = next(folder.rglob(job["thumb_name"]), None)
        return video, thumb

    # ---------- main loop ----------
    def run(self) -> None:
        updates = self.tg.updates()
        if not updates:
            log("No new messages.")
            return
        for u in updates:
            try:
                if "callback_query" in u:
                    self.on_callback(u["callback_query"])
                elif "message" in u:
                    self.on_message(u["message"])
            except Exception as e:  # keep going, tell you what broke
                log(f"Error: {e!r}")
                self.tg.message(f"⚠️ Something went wrong: {e}")
        self.tg.updates(offset=updates[-1]["update_id"] + 1)  # mark as handled

        if self.changed:
            subprocess.run(["bash", "scripts/save_state.sh", "Bot update"], cwd=ROOT, check=True)
        for inputs in self.dispatches:
            gh("POST", "/actions/workflows/daily.yml/dispatches",
               json={"ref": "main", "inputs": inputs})
            log(f"Started video run: {inputs}")


if __name__ == "__main__":
    Bot().run()
