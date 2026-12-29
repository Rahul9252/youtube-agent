"""Assembles the final video with FFmpeg: footage per scene, narration, music, Hindi captions."""
import re
import subprocess
from pathlib import Path

from .common import ROOT, duration, find_font, log, run


def _ass_time(t: float) -> str:
    h, rem = divmod(max(t, 0), 3600)
    m, s = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def _clean(text: str) -> str:
    return text.replace("{", "(").replace("}", ")").replace("\n", " ").strip()


def _chunks(text: str, max_chars: int) -> list[str]:
    """Splits narration into short subtitle lines at punctuation, then by words."""
    parts = [p.strip() for p in re.split(r"(?<=[।॥.!?,;])\s+", _clean(text)) if p.strip()]
    out = []
    for part in parts:
        line = ""
        for word in part.split():
            if line and len(line) + 1 + len(word) > max_chars:
                out.append(line)
                line = word
            else:
                line = f"{line} {word}".strip()
        if line:
            out.append(line)
    return out or [_clean(text)]


def build_ass(scenes: list[dict], fmt: str, w: int, h: int, pad: float, font_name: str) -> str:
    short = fmt in ("short", "kids")
    kids = fmt == "kids"
    cap_size, sub_size = (92, 70) if short else (76, 52)
    cap_col, cap_out = ("&H0000F0FF", "&H00802010") if kids else ("&H0040C8FF", "&H00101010")
    sub_out = "&H00701060" if kids else "&H00000000"   # kids: yellow captions, purple outline
    cap_margin, sub_margin = (300, 430) if short else (90, 80)
    max_chars = 26 if short else 48
    lines = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {w}", f"PlayResY: {h}",
        "WrapStyle: 0", "ScaledBorderAndShadow: yes", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Caption,{font_name},{cap_size},{cap_col},&H000000FF,{cap_out},&H80000000,"
        f"-1,0,0,0,100,100,0,0,1,5,2,8,80,80,{cap_margin},1",
        f"Style: Sub,{font_name},{sub_size},&H00FFFFFF,&H000000FF,{sub_out},&H80000000,"
        f"-1,0,0,0,100,100,0,0,1,4,1,2,80,80,{sub_margin},1",
        "", "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    t = 0.0
    for s in scenes:
        d = s["duration"]
        if s.get("caption"):
            lines.append(f"Dialogue: 0,{_ass_time(t)},{_ass_time(t + d)},Caption,,0,0,0,,"
                         f"{{\\fad(250,250)}}{_clean(s['caption'])}")
        speech = max(d - pad, 0.5)
        chunks = _chunks(s["narration"], max_chars)
        total_len = sum(len(c) for c in chunks)
        ct = t
        for c in chunks:
            cd = speech * len(c) / total_len
            lines.append(f"Dialogue: 0,{_ass_time(ct)},{_ass_time(ct + cd)},Sub,,0,0,0,,{c}")
            ct += cd
        t += d
    return "\n".join(lines) + "\n"


def _segment(src: Path, d: float, w: int, h: int, out: Path) -> None:
    if src.suffix == ".png":  # still image: slow pan so it doesn't feel frozen
        sw, sh = int(w * 1.12) // 2 * 2, int(h * 1.12) // 2 * 2
        vf = (f"scale={sw}:{sh}:force_original_aspect_ratio=increase,"
              f"crop={w}:{h}:x='(iw-ow)*t/{d:.2f}':y='(ih-oh)/2',fps=30,setsar=1")
        inp = ["-loop", "1", "-framerate", "30", "-i", str(src)]
    else:
        vf = (f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},fps=30,"
              f"eq=brightness=-0.07:saturation=1.1,setsar=1")
        inp = ["-stream_loop", "-1", "-i", str(src)]
    run(["ffmpeg", "-y", *inp, "-t", f"{d:.3f}", "-vf", vf, "-an",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p", str(out)])


def render(scenes, visuals, audio_files, fmt, spec, cfg, work: Path, out: Path) -> Path:
    w, h = spec["w"], spec["h"]
    font = find_font(cfg)
    pad = float(cfg.get("pause_after_scene", 0.35))

    seg_list = work / "segments.txt"
    with open(seg_list, "w") as f:
        for i, (s, src) in enumerate(zip(scenes, visuals)):
            seg = work / f"seg_{i:02d}.mp4"
            _segment(src, s["duration"], w, h, seg)
            f.write(f"file '{seg.name}'\n")
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(seg_list), "-c", "copy",
         str(work / "video.mp4")])

    aud_list = work / "audio.txt"
    aud_list.write_text("".join(f"file '{a.name}'\n" for a in audio_files))
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(aud_list), "-c", "pcm_s16le",
         str(work / "narration.wav")])

    (work / "subs.ass").write_text(
        build_ass(scenes, fmt, w, h, pad, "Noto Sans Devanagari"), encoding="utf-8")

    music = ROOT / cfg.get("background_music", "")
    cmd = ["ffmpeg", "-y", "-i", "video.mp4", "-i", "narration.wav"]
    if cfg.get("background_music") and music.is_file():
        vol = cfg.get("music_volume", 0.08)
        cmd += ["-stream_loop", "-1", "-i", str(music), "-filter_complex",
                f"[2:a]volume={vol}[m];[1:a][m]amix=inputs=2:duration=first:normalize=0[a];"
                f"[0:v]ass=subs.ass:fontsdir='{font.parent}':shaping=complex[v]",
                "-map", "[v]", "-map", "[a]"]
    else:
        cmd += ["-vf", f"ass=subs.ass:fontsdir='{font.parent}':shaping=complex", "-map", "0:v", "-map", "1:a"]
    cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", "-shortest", str(out.resolve())]
    res = subprocess.run(cmd, cwd=work, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"Final render failed:\n{res.stderr[-2000:]}")
    log(f"Video ready: {out.name} ({duration(out):.0f}s, {out.stat().st_size / 1e6:.1f} MB)")
    return out


def small_copy(src: Path, out: Path, target_mb: float = 45) -> Path:
    """Makes a copy under Telegram's 50 MB bot limit (720p, bitrate fitted to length)."""
    if src.stat().st_size <= target_mb * 1e6:
        return src
    secs = duration(src)
    kbps = max(int(target_mb * 8000 / secs) - 128, 300)
    run(["ffmpeg", "-y", "-i", str(src), "-vf", "scale='if(gt(iw,ih),1280,720)':-2",
         "-c:v", "libx264", "-preset", "veryfast", "-b:v", f"{kbps}k", "-maxrate", f"{kbps}k",
         "-bufsize", f"{kbps * 2}k", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart",
         str(out)])
    return out
