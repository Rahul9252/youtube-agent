"""Shared helpers: config, paths, ffmpeg wrappers, logging."""
import json
import os
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "output"
CACHE = ROOT / ".cache"

FORMATS = {
    "short": {"w": 1080, "h": 1920, "orientation": "portrait"},
    "long": {"w": 1920, "h": 1080, "orientation": "landscape"},
    "kids": {"w": 1080, "h": 1920, "orientation": "portrait"},
}

SYSTEM_FONT_DIRS = [
    "/usr/share/fonts/truetype/noto",
    "/usr/share/fonts/opentype/noto",
    "/usr/share/fonts/noto",
    "/Library/Fonts",
    "C:/Windows/Fonts",
]


def log(msg: str) -> None:
    print(f"[agent] {msg}", flush=True)


def load_config() -> dict:
    with open(ROOT / "config.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


def env(name: str, required: bool = True) -> str | None:
    val = os.environ.get(name)
    if required and not val:
        raise SystemExit(f"Missing environment variable {name}. See README > Setup.")
    return val


def find_font(cfg: dict) -> Path:
    name = cfg.get("font_file", "NotoSansDevanagari-Bold.ttf")
    for d in [ROOT / "assets" / "fonts", *map(Path, SYSTEM_FONT_DIRS)]:
        p = d / name
        if p.exists():
            return p
    raise SystemExit(
        f"Hindi font {name} not found. Put it in assets/fonts/ "
        "(download Noto Sans Devanagari from fonts.google.com)."
    )


def run(cmd: list[str]) -> None:
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"Command failed: {' '.join(cmd[:6])}...\n{res.stderr[-2000:]}")


def duration(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(path)],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    return float(out)


def save_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
