"""Background footage: free Pexels stock videos, with a generated saffron background as fallback."""
import hashlib
import random
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFilter

from .common import CACHE, env, log

PALETTES = [  # (top, bottom) colours for fallback backgrounds
    ((60, 20, 5), (200, 90, 10)),
    ((15, 10, 40), (120, 50, 20)),
    ((40, 5, 15), (170, 60, 20)),
    ((5, 25, 35), (150, 90, 20)),
]


def _fallback_image(w: int, h: int, seed: str) -> Path:
    out = CACHE / f"bg_{w}x{h}_{hashlib.md5(seed.encode()).hexdigest()[:8]}.png"
    if out.exists():
        return out
    rnd = random.Random(seed)
    top, bottom = rnd.choice(PALETTES)
    img = Image.new("RGB", (w, h))
    draw = ImageDraw.Draw(img)
    for y in range(h):
        t = y / h
        draw.line([(0, y), (w, y)], fill=tuple(int(a + (b - a) * t) for a, b in zip(top, bottom)))
    glow = Image.new("L", (w, h), 0)
    gd = ImageDraw.Draw(glow)
    r = min(w, h) // 3
    cx, cy = w // 2, int(h * rnd.uniform(0.3, 0.45))
    gd.ellipse([cx - r, cy - r, cx + r, cy + r], fill=110)
    glow = glow.filter(ImageFilter.GaussianBlur(r // 2))
    img = Image.composite(Image.new("RGB", (w, h), (255, 190, 90)), img, glow)
    img.save(out)
    return out


def _pexels(query: str, orientation: str, w: int, key: str) -> Path | None:
    out = CACHE / f"px_{orientation}_{hashlib.md5(query.encode()).hexdigest()[:10]}.mp4"
    if out.exists():
        return out
    r = requests.get(
        "https://api.pexels.com/videos/search",
        params={"query": query, "orientation": orientation, "per_page": 8, "size": "medium"},
        headers={"Authorization": key}, timeout=30,
    )
    if r.status_code != 200:
        return None
    videos = r.json().get("videos", [])
    random.shuffle(videos)
    for v in videos:
        if v.get("duration", 0) < 4:
            continue
        files = [f for f in v["video_files"] if f.get("file_type") == "video/mp4" and f.get("width")]
        if not files:
            continue
        best = min(files, key=lambda f: abs(f["width"] - w))
        data = requests.get(best["link"], timeout=120)
        if data.ok and len(data.content) > 50_000:
            out.write_bytes(data.content)
            return out
    return None


def get_visuals(scenes: list[dict], fmt_spec: dict) -> list[Path]:
    CACHE.mkdir(exist_ok=True)
    key = env("PEXELS_API_KEY", required=False)
    w, h, orient = fmt_spec["w"], fmt_spec["h"], fmt_spec["orientation"]
    used, paths = set(), []
    for i, scene in enumerate(scenes):
        q = scene.get("visual_query", "temple diya")
        path = None
        if key:
            try:
                path = _pexels(q, orient, w, key)
                if path in used:  # avoid the same clip twice in a row
                    path = _pexels(q + " spiritual", orient, w, key) or path
            except requests.RequestException as e:
                log(f"Pexels failed for '{q}': {e}")
        paths.append(path or _fallback_image(w, h, f"{q}-{i}"))
        used.add(path)
    log(f"Visuals ready: {sum(p.suffix == '.mp4' for p in paths)} stock clips, "
        f"{sum(p.suffix == '.png' for p in paths)} generated backgrounds")
    return paths
