"""A presenter's video edited as well as any clip: what the person says is on screen word by word, with the same hook, accents, cards and brand as a clip from a long video,
AI videos of what is being talked about cut in over the voice, and quiet music under it. The studio's plan and render.py do the work; only the words and music are made here.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import advert, montage, render, source
from .common import StudioError, probe, run_ffmpeg
from .formats import Frame

MUSIC_VOLUME = 0.14                     # under a voice, about 17 dB down
DEFAULT_MUSIC = "Warm, modern, confident background music for a short video, light percussion and soft keys, steady tempo."


def timed_words(script: str, heard: List[Dict[str, Any]], seconds: float) -> List[Dict[str, Any]]:
    """The script's own words, spelled as written, at the times the speech model heard them: a model mishears what was written, never what it was told to say."""
    tokens = script.split()
    if not tokens:
        return []
    if not heard:
        each = max(0.05, seconds / len(tokens))
        return [{"text": t, "start": round(i * each, 3), "end": round((i + 1) * each, 3)} for i, t in enumerate(tokens)]
    out = []
    for i, token in enumerate(tokens):
        first = heard[min(len(heard) - 1, i * len(heard) // len(tokens))]
        last = heard[min(len(heard) - 1, max(i * len(heard) // len(tokens), (i + 1) * len(heard) // len(tokens) - 1))]
        out.append({"text": token, "start": first["start"], "end": max(first["start"] + 0.05, last["end"])})
    return out


def with_music(base: Path, music: Optional[bytes], seconds: float, folder: str) -> Path:
    """The voice with the music under it; the picture is copied."""
    if not music:
        return base
    song, out = os.path.join(folder, "music.mp3"), Path(folder, "under.mp4")
    Path(song).write_bytes(music)
    run_ffmpeg(["-i", str(base), "-stream_loop", "-1", "-i", song, "-filter_complex",
                f"[1:a]atrim=duration={seconds:.3f},afade=t=in:d=0.3,afade=t=out:st={max(0.0, seconds - 1.2):.3f}:d=1.2,volume={MUSIC_VOLUME}[under];[0:a][under]amix=inputs=2:normalize=0:duration=first[a]",
                "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(out)])
    return out


def finish(base: Path, script: str, language: str, notes: str, ai: int, what: str, frame: Frame, brand: Optional[Dict[str, Any]], music_prompt: str, target: Path,
           step: Callable[[str], None], paid: Callable[[float], None], extras: Optional[List[bytes]] = None) -> Dict[str, Optional[str]]:
    """Writes the finished video. `extras` are clips made already (a product coming alive), cut in like the AI videos. Returns what could not be done: {"pictures", "videos", "music"}."""
    seconds = probe(str(base))["seconds"]
    step("planning the edit")
    heard = source.transcribe(str(base), language)
    paid(heard["usd"])
    sentences = source.sentences_of(timed_words(script, heard["words"], seconds))
    if not sentences:
        raise StudioError("the voice has no words to edit by")
    plan, usd = montage.edit_plan(sentences, language, notes, ai > 0, what)
    paid(usd)
    cards: List[Dict[str, Any]] = []
    for card in plan["cards"]:                          # no more AI videos than were offered and paid for
        if card["kind"] != "broll" or sum(c["kind"] == "broll" for c in cards) < ai:
            cards.append(card)
    videos: Dict[str, Optional[bytes]] = {}
    free = [s["index"] for s in sentences[1:-1] if s["index"] not in {c["at"] for c in cards}]
    for i, clip in enumerate(extras or []):
        if not free:
            break
        at = free.pop(len(free) // 2)
        key = f"product-{i}"
        videos[key] = clip
        cards.append({"at": at, "kind": "broll", "video": key})
    plan = {**plan, "cards": sorted(cards, key=lambda c: c["at"])}
    step("the AI videos and pictures")
    art, art_usd, art_problem = montage.illustrate([t["image"] for c in plan["cards"] if c["kind"] == "title" for t in c["tiles"] if t.get("image")])
    paid(art_usd)
    made, video_usd, video_problem = montage.broll_videos([c["video"] for c in plan["cards"] if c["kind"] == "broll" and c["video"] not in videos], "16:9" if frame.landscape else "9:16")
    paid(video_usd)
    videos.update(made)
    shots, faces_usd = montage.locate_shots(str(base), 0.0, seconds)
    paid(faces_usd)
    step("music")
    music, no_music = None, None
    try:
        music, music_usd = advert.make_music(music_prompt or DEFAULT_MUSIC, seconds)
        paid(music_usd)
    except StudioError as exc:
        no_music = str(exc)
    step("rendering")
    with tempfile.TemporaryDirectory(prefix="agentco-reel-") as folder:
        mixed = with_music(base, music, seconds, folder)
        render.render_clip(str(mixed), {"from_second": 0.0, "to_second": seconds}, sentences, plan, shots, target, brand, art, videos, frame)
    return {"pictures": art_problem, "videos": video_problem, "music": no_music}
