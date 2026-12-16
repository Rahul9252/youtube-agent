"""Thumbnail: a frame from the video, darkened, with big gold Hindi text."""
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFont

from .common import find_font, run


def make_thumbnail(video: Path, text: str, cfg: dict, out: Path) -> Path:
    frame = out.with_suffix(".frame.jpg")
    run(["ffmpeg", "-y", "-ss", "1.5", "-i", str(video), "-frames:v", "1",
         "-vf", "scale=1280:720:force_original_aspect_ratio=increase,crop=1280:720", str(frame)])
    img = ImageEnhance.Brightness(Image.open(frame).convert("RGB")).enhance(0.55)
    draw = ImageDraw.Draw(img)
    font_path = str(find_font(cfg))

    words, size = text.split(), 150
    while size > 60:  # shrink until it fits in two lines
        font = ImageFont.truetype(font_path, size, layout_engine=ImageFont.Layout.RAQM)
        lines, line = [], ""
        for wd in words:
            test = f"{line} {wd}".strip()
            if draw.textlength(test, font=font) > 1160 and line:
                lines.append(line)
                line = wd
            else:
                line = test
        lines.append(line)
        if len(lines) <= 2:
            break
        size -= 10

    line_h = int(size * 1.35)
    y = (720 - line_h * len(lines)) // 2
    for ln in lines:
        x = (1280 - draw.textlength(ln, font=font)) // 2
        draw.text((x, y), ln, font=font, fill=(255, 200, 64),
                  stroke_width=max(size // 18, 4), stroke_fill=(20, 8, 0))
        y += line_h
    draw.rectangle([0, 700, 1280, 720], fill=(230, 110, 20))
    img.save(out, quality=92)
    frame.unlink(missing_ok=True)
    return out
