"""Hindi narration with edge-tts (free). One audio file per scene, so captions line up exactly."""
import asyncio
from pathlib import Path

import edge_tts

from .common import duration, log, run


async def _speak(text: str, voice: str, rate: str, out: Path, pitch: str = "+0Hz") -> None:
    await edge_tts.Communicate(text, voice, rate=rate, pitch=pitch).save(str(out))


def make_voice(scenes: list[dict], cfg: dict, work: Path) -> list[Path]:
    """Writes scene_XX.wav (speech + short pause) and stores each duration in the scene."""
    pad = float(cfg.get("pause_after_scene", 0.35))
    files = []
    for i, scene in enumerate(scenes):
        mp3 = work / f"scene_{i:02d}.mp3"
        wav = work / f"scene_{i:02d}.wav"
        for attempt in range(3):
            try:
                asyncio.run(_speak(scene["narration"], cfg["voice"], cfg["voice_rate"], mp3,
                                   cfg.get("voice_pitch", "+0Hz")))
                break
            except Exception as e:  # network hiccups
                if attempt == 2:
                    raise
                log(f"Voice retry for scene {i + 1}: {e}")
        run(["ffmpeg", "-y", "-i", str(mp3), "-af", f"apad=pad_dur={pad}",
             "-ar", "44100", "-ac", "2", str(wav)])
        scene["duration"] = duration(wav)
        files.append(wav)
    total = sum(s["duration"] for s in scenes)
    log(f"Voice ready: {total:.0f}s across {len(scenes)} scenes")
    return files
