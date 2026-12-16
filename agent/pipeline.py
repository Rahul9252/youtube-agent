"""The agent: topic -> script -> voice -> visuals -> video -> thumbnail -> your approval -> publish.

Usage:
    python -m agent.pipeline                         # next pending topic, formats from config
    python -m agent.pipeline --topic "Om ka arth"    # a specific topic
    python -m agent.pipeline --formats short         # only a Short
    python -m agent.pipeline --script samples/gayatri_short.json --formats short   # no Gemini
    python -m agent.pipeline --no-approval           # just make the files, no Telegram
"""
import argparse
import csv
import datetime as dt
import json
import re
import traceback
from pathlib import Path

from .common import FORMATS, OUTPUT, ROOT, load_config, log, save_json

TOPICS = ROOT / "topics.csv"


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


def make_video(topic: str, fmt: str, cfg: dict, base: Path, script_file: str | None) -> dict:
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
        script = write_script(topic, fmt, cfg)

    spec = FORMATS[fmt]
    audio = make_voice(script["scenes"], cfg, work)
    visuals = get_visuals(script["scenes"], spec)
    video = render(script["scenes"], visuals, audio, fmt, spec, cfg, work,
                   base / f"{fmt}_{slug(topic)}.mp4")
    thumb = make_thumbnail(work / "video.mp4", script["thumbnail_text"], cfg, base / f"{fmt}_thumbnail.jpg")

    save_json(base / f"{fmt}_script.json", script)
    text = (f"TITLE:\n{script['title']}\n\nDESCRIPTION:\n{script['description']}\n\n"
            f"TAGS:\n{', '.join(script['tags'])}\n")
    (base / f"{fmt}_upload_text.txt").write_text(text, encoding="utf-8")
    return {"fmt": fmt, "video": video, "thumb": thumb, "script": script, "text": text}


def publish(job: dict, cfg: dict, tg) -> None:
    from .editor import small_copy

    if cfg.get("upload_mode") == "api":
        from .uploader import upload
        vid = upload(job["video"], job["script"], cfg,
                     job["thumb"] if job["fmt"] == "long" else None)
        tg and tg.message(f"🎉 Published: https://youtu.be/{vid}")
        return
    if not tg:
        return
    final = small_copy(job["video"], job["video"].with_name(job["video"].stem + "_tg.mp4"))
    note = "" if final == job["video"] else " (720p copy to fit Telegram; full 1080p in GitHub artifacts)"
    tg.document(final, f"Upload this in YouTube Studio{note}")
    tg.photo(job["thumb"], "Thumbnail")
    tg.message(job["text"] + "\n⚠️ In YouTube Studio, set 'Altered or synthetic content' = Yes.")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--topic")
    ap.add_argument("--formats", help="short,long")
    ap.add_argument("--script", help="use a ready script JSON instead of Gemini")
    ap.add_argument("--no-approval", action="store_true")
    args = ap.parse_args()

    cfg = load_config()
    topic = args.topic or next_topic()
    if not topic:
        log("No pending topics left in topics.csv — add more.")
        return
    formats = args.formats.split(",") if args.formats else cfg.get("formats", ["short"])
    base = OUTPUT / f"{dt.date.today()}_{slug(topic)}"
    log(f"Topic: {topic} | formats: {formats}")

    tg = None
    if not args.no_approval:
        from .telegram_bot import Telegram
        tg = Telegram()

    results = []
    for fmt in formats:
        try:
            job = make_video(topic, fmt, cfg, base, args.script)
        except Exception:
            err = traceback.format_exc()
            log(err)
            tg and tg.message(f"⚠️ {fmt} video failed for '{topic}':\n{err[-1500:]}")
            results.append("failed")
            continue

        if not tg:
            results.append("made")
            continue
        from .editor import small_copy
        preview = small_copy(job["video"], job["video"].with_name(job["video"].stem + "_preview.mp4"))
        tg.video(preview, f"{fmt.upper()} preview\n{job['script']['title']}")
        decision = tg.ask_approval(
            f"{base.name}-{fmt}"[-60:],
            f"Approve this {fmt} video?\n\n{job['text'][:3000]}",
            cfg.get("approval_timeout_hours", 5),
        )
        if decision == "approve":
            publish(job, cfg, tg)
        elif decision == "timeout":
            tg.message(f"⏰ No answer for the {fmt} video — kept it in the files, not published.")
        results.append(decision)

    if results and all(r in ("approve", "made") for r in results):
        set_status(topic, "done")
    elif "reject" in results:
        set_status(topic, "rejected")
    log(f"Finished: {dict(zip(formats, results))}")


if __name__ == "__main__":
    main()
