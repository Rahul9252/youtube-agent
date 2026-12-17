"""Video maker: topic or story -> script -> voice -> visuals -> video -> thumbnail -> Telegram preview.

It stops after sending the preview. Your ✅/❌ tap is handled by the command bot (agent/bot.py).

Usage:
    python -m agent.pipeline                         # next pending topic, formats from config
    python -m agent.pipeline --topic "Om ka arth"    # a specific topic
    python -m agent.pipeline --formats short         # only a Short
    python -m agent.pipeline --story-file story.txt --formats long   # from your own story
    python -m agent.pipeline --script samples/gayatri_short.json --formats short   # no Gemini
    python -m agent.pipeline --no-approval           # just make the files, no Telegram
"""
import argparse
import csv
import datetime as dt
import json
import os
import re
import traceback
from pathlib import Path

from .common import FORMATS, OUTPUT, ROOT, load_config, log, save_json

TOPICS = ROOT / "topics.csv"
JOBS = ROOT / "state" / "jobs"


def next_topic() -> str | None:
    with open(TOPICS, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row["status"].strip() == "pending":
                return row["topic"]
    return None


def set_status(topic: str, status: str) -> None:
    with open(TOPICS, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        if r["topic"] == topic:
            r["status"] = status
    with open(TOPICS, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["topic", "status"])
        w.writeheader()
        w.writerows(rows)


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:50] or "video"


def make_video(topic: str, fmt: str, cfg: dict, base: Path, script_file: str | None,
               story: str | None = None) -> dict:
    from .editor import render
    from .thumbnail import make_thumbnail
    from .visuals import get_visuals
    from .voice import make_voice

    work = base / fmt
    work.mkdir(parents=True, exist_ok=True)
    if script_file:
        script = json.loads(Path(script_file).read_text(encoding="utf-8"))
    else:
        from .script_writer import write_script
        script = write_script(topic, fmt, cfg, story)

    spec = FORMATS[fmt]
    audio = make_voice(script["scenes"], cfg, work)
    visuals = get_visuals(script["scenes"], spec)
    video = render(script["scenes"], visuals, audio, fmt, spec, cfg, work,
                   base / f"{fmt}_{slug(topic)}.mp4")
    thumb = make_thumbnail(work / "video.mp4", script["thumbnail_text"], cfg,
                           base / f"{fmt}_thumbnail.jpg")

    save_json(base / f"{fmt}_script.json", script)
    text = (f"TITLE:\n{script['title']}\n\nDESCRIPTION:\n{script['description']}\n\n"
            f"TAGS:\n{', '.join(script['tags'])}\n")
    (base / f"{fmt}_upload_text.txt").write_text(text, encoding="utf-8")
    return {"fmt": fmt, "video": video, "thumb": thumb, "script": script, "text": text}


def send_for_review(tg, job: dict, topic: str, from_list: bool) -> None:
    """Sends preview + thumbnail + Approve/Reject buttons, and saves the job for the bot."""
    from .editor import small_copy

    run_id = os.environ.get("GITHUB_RUN_ID", "local")
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    jid = f"{run_id}-{job['fmt']}"
    preview = small_copy(job["video"], job["video"].with_name(job["video"].stem + "_preview.mp4"))
    vmsg = tg.video(preview, f"{job['fmt'].upper()} preview\n{job['script']['title']}")
    tg.photo(job["thumb"], "Thumbnail")
    tg.buttons(jid, f"Approve this {job['fmt']} video?\n\n{job['text'][:3000]}")

    JOBS.mkdir(parents=True, exist_ok=True)
    save_json(JOBS / f"{jid}.json", {
        "id": jid, "fmt": job["fmt"], "topic": topic, "from_list": from_list,
        "status": "pending", "created": dt.datetime.now().isoformat(timespec="minutes"),
        "meta": {k: job["script"][k] for k in ("title", "description", "tags")},
        "text": job["text"], "video_msg_id": vmsg["message_id"],
        "full_quality": preview == job["video"],
        "run_url": f"https://github.com/{repo}/actions/runs/{run_id}" if repo else "",
        "artifact": f"videos-{run_id}",
        "video_name": job["video"].name, "thumb_name": job["thumb"].name,
    })
    if os.environ.get("GITHUB_ACTIONS"):  # save now, so the buttons work right away
        import subprocess
        subprocess.run(["bash", "scripts/save_state.sh", f"Preview {jid}"], cwd=ROOT, check=False)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--topic")
    ap.add_argument("--formats", help="short,long")
    ap.add_argument("--story-file", help="make the video from your own story (text file)")
    ap.add_argument("--script", help="use a ready script JSON instead of Gemini")
    ap.add_argument("--no-approval", action="store_true")
    args = ap.parse_args()

    cfg = load_config()
    story = None
    if args.story_file:
        story = (ROOT / args.story_file).read_text(encoding="utf-8")
        topic = f"story {Path(args.story_file).stem}"
        default_formats = ["long"]
    else:
        topic = args.topic or next_topic()
        default_formats = cfg.get("formats", ["short"])
    if not topic:
        log("No pending topics left in topics.csv — add more.")
        return
    from_list = not args.topic and not story
    formats = [f.strip() for f in args.formats.split(",")] if args.formats else default_formats
    base = OUTPUT / f"{dt.date.today()}_{slug(topic)}"
    log(f"Topic: {topic} | formats: {formats}")
    if from_list:
        set_status(topic, "review")  # so the next run doesn't pick it again

    tg = None
    if not args.no_approval:
        from .telegram_bot import Telegram
        tg = Telegram()

    failed = 0
    for fmt in formats:
        try:
            job = make_video(topic, fmt, cfg, base, args.script, story)
            if tg:
                send_for_review(tg, job, topic, from_list)
        except Exception:
            failed += 1
            err = traceback.format_exc()
            log(err)
            if tg:
                tg.message(f"⚠️ {fmt} video failed for '{topic}':\n{err[-1500:]}")
    if failed and from_list and failed == len(formats):
        set_status(topic, "pending")
    log(f"Finished: {len(formats) - failed} made, {failed} failed")


if __name__ == "__main__":
    main()
