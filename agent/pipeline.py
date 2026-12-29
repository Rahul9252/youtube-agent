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
KIDS_TOPICS = ROOT / "kids_topics.csv"
JOBS = ROOT / "state" / "jobs"


def next_topic(path: Path = TOPICS) -> str | None:
    with open(path, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row["status"].strip() == "pending":
                return row["topic"]
    return None


def set_status(topic: str, status: str, path: Path = TOPICS) -> None:
    if not path.exists():
        return
    with open(path, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        if r["topic"] == topic:
            r["status"] = status
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["topic", "status"])
        w.writeheader()
        w.writerows(rows)


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:50] or "video"


def done_topics(path: Path) -> list[str]:
    with open(path, encoding="utf-8") as f:
        return [r["topic"] for r in csv.DictReader(f) if r["status"] != "pending"]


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
    elif fmt == "kids":
        from .script_writer import write_kids_script
        auto = topic.startswith("auto-kids")
        script = write_kids_script(None if auto else topic, cfg, done_topics(KIDS_TOPICS))
        if auto:  # remember the story Gemini picked, so it isn't repeated
            with open(KIDS_TOPICS, "a", encoding="utf-8", newline="") as f:
                csv.writer(f).writerow([script["title"].replace("#Shorts", "").strip(), "review"])
        cfg = {**cfg, **{k: v for k, v in cfg.get("kids", {}).items() if k.startswith("voice")}}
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


def send_for_review(tg, job: dict, topic: str, from_list: bool,
                    topics_file: Path = TOPICS) -> None:
    """Sends preview + thumbnail + Approve/Reject buttons, and saves the job for the bot."""
    from .editor import small_copy

    run_id = os.environ.get("GITHUB_RUN_ID", "local")
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    jid = f"{run_id}-{job['fmt']}"
    preview = small_copy(job["video"], job["video"].with_name(job["video"].stem + "_preview.mp4"))
    kids = job["fmt"] == "kids"
    label = "🧒 KIDS SHORT → same channel, set Made for kids = Yes" if kids else f"{job['fmt'].upper()} preview"
    vmsg = tg.video(preview, f"{label}\n{job['script']['title']}")
    tg.photo(job["thumb"], "Thumbnail")
    tg.buttons(jid, f"Approve this {'kids Short' if kids else job['fmt'] + ' video'}?\n\n"
                    f"{job['text'][:3000]}")

    JOBS.mkdir(parents=True, exist_ok=True)
    save_json(JOBS / f"{jid}.json", {
        "id": jid, "fmt": job["fmt"], "topic": topic, "from_list": from_list,
        "topics_file": topics_file.name, "kids": kids,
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
    ap.add_argument("--formats", help="short,long,kids")
    ap.add_argument("--story-file", help="make the video from your own story (text file)")
    ap.add_argument("--script", help="use a ready script JSON instead of Gemini")
    ap.add_argument("--no-approval", action="store_true")
    args = ap.parse_args()

    cfg = load_config()
    kids_on = cfg.get("kids", {}).get("enabled", False)
    story = None
    if args.story_file:
        story = (ROOT / args.story_file).read_text(encoding="utf-8")
        default_formats = ["long"]
    else:
        default_formats = list(cfg.get("formats", ["short"]))
        if kids_on and not args.topic:
            default_formats.append("kids")  # the daily run also makes a kids Short
    formats = [f.strip() for f in args.formats.split(",")] if args.formats else default_formats
    main_formats = [f for f in formats if f != "kids"]

    # ----- which topic each video uses -----
    plan = []  # (fmt, topic, from_list, topics_file)
    if main_formats:
        if story:
            topic, from_list = f"story {Path(args.story_file).stem}", False
        else:
            topic, from_list = args.topic or next_topic(), not args.topic
        if not topic:
            log("No pending topics left in topics.csv — add more.")
        else:
            if from_list:
                set_status(topic, "review")  # so the next run doesn't pick it again
            plan += [(f, topic, from_list, TOPICS) for f in main_formats]
    if "kids" in formats:
        if args.topic and formats == ["kids"]:
            ktopic, kfrom = args.topic, False
        else:
            ktopic = next_topic(KIDS_TOPICS)
            kfrom = bool(ktopic)
            ktopic = ktopic or f"auto-kids-{dt.date.today()}"  # list finished: Gemini picks
        if kfrom:
            set_status(ktopic, "review", KIDS_TOPICS)
        plan.append(("kids", ktopic, kfrom, KIDS_TOPICS))
    log("Plan: " + " | ".join(f"{f}: {t}" for f, t, _, _ in plan))

    tg = None
    if not args.no_approval:
        from .telegram_bot import Telegram
        tg = Telegram()

    failed = []
    for fmt, topic, from_list, tfile in plan:
        base = OUTPUT / f"{dt.date.today()}_{slug(topic)}"
        try:
            job = make_video(topic, fmt, cfg, base, args.script, story if fmt != "kids" else None)
            if tg:
                send_for_review(tg, job, topic, from_list, tfile)
        except Exception:
            failed.append((fmt, topic, from_list, tfile))
            err = traceback.format_exc()
            log(err)
            if tg:
                tg.message(f"⚠️ {fmt} video failed for '{topic}':\n{err[-1500:]}")
    for fmt, topic, from_list, tfile in failed:  # put the topic back if nothing was made for it
        if from_list and all(t != topic or (f, t, fl, tf) in failed for f, t, fl, tf in plan):
            set_status(topic, "pending", tfile)
    log(f"Finished: {len(plan) - len(failed)} made, {len(failed)} failed")


if __name__ == "__main__":
    main()
