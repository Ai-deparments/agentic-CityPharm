"""A finished talking video, checked before anyone is told it is done.

Two measurements, the playbook's `quality-check` topic in code:

1. The voice. The short-term loudness of the video's sound against the recording it was made from, allowing for a shift
   of up to half a second either way. Above +0.70 it is our recording, below +0.45 it is another voice, between them a
   person listens. Measured on two real clips (2026-11-30): +0.80 and +0.46. It compares rhythm, not timbre: it cannot
   tell a good imitation from the real thing. Standard library and ffmpeg only; nothing leaves this server.
2. The face. Three frames (early, middle, late), with the person's photos when there are any, are looked at by Google's
   Gemini through OpenRouter (agentco/openrouter.py), on the company's OPENROUTER_API_KEY: is it the same person, how
   much of the frame's height the face fills, what looks broken. No key: the answer says the face was not looked at.
   HIGGSFIELD_MCP_CHECK_MODEL picks another model that takes pictures (google/gemini-3.8-flash).
"""

from __future__ import annotations

import array
import base64
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import wave
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

STEP_MS = 20          # one envelope point per 20 ms
SHIFT_MS = 500        # the models re-time speech a little
OURS, UNCLEAR = 0.70, 0.45
VIDEO_MAX = 200 * 1024 * 1024
MODEL = "google/gemini-3.8-flash"
PHOTOS_SHOWN = 4      # reference photos that go with the frames (the sheet has 6; four are enough to recognise someone)
FACE_MIN, FACE_GOOD = 20, (25, 30)      # percent of the frame's height (the playbook's character-sheet)


class CheckError(RuntimeError):
    pass


def _program(name: str) -> str:
    from agentco.audio import ffmpeg
    if name == "ffmpeg":
        exe = ffmpeg()
    else:                                                # ffprobe comes with ffmpeg, beside it
        near = ffmpeg()
        beside = Path(near).with_name(name + Path(near).suffix) if near else None
        exe = str(beside) if beside and beside.is_file() else shutil.which(name)
    if not exe:
        raise CheckError("ffmpeg is not installed on this server (Ubuntu: sudo apt-get install -y ffmpeg)")
    return exe


def _run(args: Sequence[str]) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(list(args), capture_output=True, timeout=180)
    except (OSError, subprocess.SubprocessError) as exc:
        raise CheckError(f"ffmpeg could not run: {type(exc).__name__}") from None


# ------------------------------------------------------------------ sound

def seconds(path: Union[str, Path]) -> float:
    """How long a recording is, in seconds."""
    p = Path(path)
    if p.suffix.lower() == ".wav":
        try:
            with wave.open(str(p), "rb") as w:
                return w.getnframes() / float(w.getframerate())
        except (wave.Error, EOFError):
            pass                                         # a WAV Python does not read: ffprobe does
    done = _run([_program("ffprobe"), "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)])
    try:
        return float(done.stdout.decode("ascii", "replace").strip())
    except ValueError:
        raise CheckError(f"{p.name} is not a recording that can be measured") from None


def padded(recording: Path, length: float, folder: Path) -> Path:
    """The recording followed by silence up to `length` seconds, as an mp3 of its own (made once): the models take no
    recording under 2 seconds. The recording itself, and the film made of it, stay as they are."""
    out = folder / f"{recording.stem}-{recording.stat().st_mtime_ns}.mp3"
    if out.is_file() and out.stat().st_size > 1000:
        return out
    folder.mkdir(parents=True, exist_ok=True)
    done = _run([_program("ffmpeg"), "-v", "error", "-y", "-i", str(recording), "-af", f"apad=whole_dur={length:g}",
                 "-c:a", "libmp3lame", "-b:a", "128k", str(out)])
    if done.returncode != 0 or not out.is_file():
        raise CheckError(f"{recording.name} is too short for the model and could not be followed by silence")
    return out


def envelope(path: Union[str, Path], step_ms: int = STEP_MS) -> List[float]:
    """Root-mean-square loudness per step of a 16-bit mono WAV: the shape of the speech rather than its sound."""
    with wave.open(str(path), "rb") as w:
        if w.getsampwidth() != 2 or w.getnchannels() != 1:
            raise CheckError("needs 16-bit mono")
        rate = w.getframerate()
        raw = array.array("h", w.readframes(w.getnframes()))
    n = max(1, int(rate * step_ms / 1000))
    return [math.sqrt(sum(s * s for s in raw[i:i + n]) / n) for i in range(0, len(raw) - n, n)]


def correlation(x: Sequence[float], y: Sequence[float]) -> float:
    if len(x) < 2:
        return 0.0
    mx, my = sum(x) / len(x), sum(y) / len(y)
    num = sum((p - mx) * (q - my) for p, q in zip(x, y))
    den = math.sqrt(sum((p - mx) ** 2 for p in x) * sum((q - my) ** 2 for q in y))
    return num / den if den else 0.0


def best_match(a: Sequence[float], b: Sequence[float], shift_ms: int = SHIFT_MS) -> Tuple[float, int]:
    """The best correlation over a window of shifts, and the shift that gave it, in milliseconds."""
    m = min(len(a), len(b))
    a, b = a[:m], b[:m]
    best = (correlation(a, b), 0)
    for s in range(-(shift_ms // STEP_MS), shift_ms // STEP_MS + 1):
        left, right = (a[s:], b[:len(b) - s]) if s > 0 else (a[:len(a) + s], b[-s:])
        if len(left) < max(2, m // 2):
            continue
        score = correlation(left, right)
        if score > best[0]:
            best = (score, s * STEP_MS)
    return best


def verdict(score: float) -> str:
    return "ours" if score > OURS else "unclear" if score >= UNCLEAR else "another_voice"


def _wav(source: Path, out: Path) -> bool:
    """The sound of a file as 16 kHz mono WAV; False when it has none."""
    done = _run([_program("ffmpeg"), "-v", "error", "-y", "-i", str(source), "-vn", "-ac", "1", "-ar", "16000", "-c:a",
                 "pcm_s16le", str(out)])
    return done.returncode == 0 and out.is_file() and out.stat().st_size > 1000


def voice(video: Path, recording: Path, folder: Path) -> Dict[str, Any]:
    """Is the video's voice the recording it was made from?"""
    if not _wav(video, folder / "video.wav"):
        return {"sound": False, "match": None, "verdict": "no_sound"}
    if not _wav(recording, folder / "source.wav"):
        raise CheckError("the recording could not be read")
    score, shift = best_match(envelope(folder / "video.wav"), envelope(folder / "source.wav"))
    return {"sound": True, "match": round(score, 3), "shift_ms": shift, "verdict": verdict(score)}


# ------------------------------------------------------------------ the picture

def facts(video: Path) -> Dict[str, Any]:
    """The video's length, size and loudness."""
    done = _run([_program("ffprobe"), "-v", "error", "-select_streams", "v:0", "-show_entries",
                 "stream=width,height:format=duration", "-of", "json", str(video)])
    try:
        info = json.loads(done.stdout or b"{}")
    except ValueError:
        info = {}
    stream = (info.get("streams") or [{}])[0]
    length = (info.get("format") or {}).get("duration")
    loud = _run([_program("ffmpeg"), "-hide_banner", "-nostats", "-i", str(video), "-vn", "-af", "volumedetect", "-f", "null", "-"])
    mean = re.search(r"mean_volume:\s*(-?[\d.]+) dB", loud.stderr.decode("utf-8", "replace"))
    return {"seconds": round(float(length), 2) if length else None, "width": stream.get("width"), "height": stream.get("height"),
            "mean_volume_db": float(mean.group(1)) if mean else None}


def frames(video: Path, length: float, folder: Path) -> List[bytes]:
    """Three frames, early, middle and late, as small JPEGs."""
    out = []
    for i, at in enumerate((0.1, 0.5, 0.9)):
        target = folder / f"frame-{i}.jpg"
        _run([_program("ffmpeg"), "-v", "error", "-y", "-ss", f"{max(0.0, length * at):.2f}", "-i", str(video), "-frames:v", "1",
              "-vf", "scale=-2:960", "-q:v", "4", str(target)])
        if target.is_file():
            out.append(target.read_bytes())
    return out


FACE_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["same_person_in_frames", "matches_photos", "face_height_percent", "problems"],
    "properties": {
        "same_person_in_frames": {"type": "boolean"},
        "matches_photos": {"type": "string", "enum": ["yes", "no", "unsure", "no_photos"]},
        "face_height_percent": {"type": "array", "items": {"type": "number"}},
        "problems": {"type": "array", "items": {"type": "string"}}}}
FACE_ASK = (
    "You check frames of a generated video of one person who agreed to it, before it is delivered. The frames come first, in "
    "order; after them, reference photos of that person, if any. Judge only likeness between these pictures; never say who "
    "the person is. face_height_percent: for each frame, the height of the face (hairline to chin) as a percent of the "
    "frame's height. matches_photos: whether the frames show the person of the photos (no_photos without photos). problems: "
    "short notes on what looks broken (a warped mouth, changing clothes, text on screen), empty when nothing does.")


def _picture(data: bytes, kind: str = "image/jpeg") -> Dict[str, Any]:
    return {"type": "image_url", "image_url": {"url": f"data:{kind};base64,{base64.b64encode(data).decode('ascii')}"}}


def _small(photo: Path, folder: Path, i: int) -> Optional[bytes]:
    """A reference photo as a small JPEG without its metadata (a phone's photo carries its place)."""
    out = folder / f"photo-{i}.jpg"
    _run([_program("ffmpeg"), "-v", "error", "-y", "-i", str(photo), "-frames:v", "1", "-vf", "scale=-2:'min(768,ih)'",
          "-map_metadata", "-1", "-q:v", "4", str(out)])
    return out.read_bytes() if out.is_file() else None


def face(shots: List[bytes], photos: Sequence[Union[str, Path]], folder: Path) -> Dict[str, Any]:
    """The frames and the person's photos, looked at by Gemini through OpenRouter."""
    from agentco import openrouter
    if not openrouter.api_key():
        return {"checked": False, "why": "OPENROUTER_API_KEY is not set: look at the frames yourself"}
    if not shots:
        return {"checked": False, "why": "no frame could be taken from the video"}
    parts: List[Dict[str, Any]] = [{"type": "text", "text": f"{FACE_ASK}\nFrames: {len(shots)}."}] + [_picture(s) for s in shots]
    shown = 0
    for i, p in enumerate(list(photos)[:PHOTOS_SHOWN]):
        if isinstance(p, Path):
            small = _small(p, folder, i)
            if small:
                parts.append(_picture(small))
                shown += 1
        else:
            parts.append({"type": "image_url", "image_url": {"url": str(p)}})
            shown += 1
    parts.append({"type": "text", "text": f"Reference photos: {shown}."})
    model = openrouter.model_id(os.environ.get("HIGGSFIELD_MCP_CHECK_MODEL") or MODEL)
    try:
        out = openrouter.complete(parts, models=[model], schema=FACE_SCHEMA, name="face_check")
    except openrouter.Error as exc:
        return {"checked": False, "why": f"Gemini could not look at the frames: {exc}"}
    said = out["answer"] if isinstance(out["answer"], dict) else {}
    sizes = [float(x) for x in said.get("face_height_percent") or [] if isinstance(x, (int, float))]
    smallest = min(sizes) if sizes else None
    return {"checked": True, "model": out["model"], "same_person_in_frames": said.get("same_person_in_frames"),
            "matches_photos": said.get("matches_photos"), "face_height_percent": sizes,
            "big_enough": None if smallest is None else smallest >= FACE_MIN,
            "problems": [str(p)[:200] for p in said.get("problems") or []][:8], "photos": shown, "cost_usd": out["cost_usd"]}


# ------------------------------------------------------------------ all of it

def fetch(url: str, target: Path) -> None:
    """The finished video, from the link Higgsfield gave, to a private temporary file."""
    if not url.startswith("https://"):
        raise CheckError("the video's link is not https")
    import httpx
    size = 0
    try:
        with httpx.stream("GET", url, timeout=120, follow_redirects=False) as r:
            if r.status_code != 200:
                raise CheckError(f"the video could not be downloaded: HTTP {r.status_code}")
            with open(target, "wb") as f:
                for chunk in r.iter_bytes():
                    size += len(chunk)
                    if size > VIDEO_MAX:
                        raise CheckError("the video is larger than 200 MB")
                    f.write(chunk)
    except httpx.HTTPError as exc:
        raise CheckError(f"the video could not be downloaded: {type(exc).__name__}") from None


def check(url: str, recording: Path, photos: Sequence[Union[str, Path]], look: bool = True) -> Dict[str, Any]:
    """Everything at once. `deliver`: yes, ask (a person listens or looks first), no. `look` false: the voice alone."""
    with tempfile.TemporaryDirectory(prefix="agentco-talk-") as tmp:
        folder = Path(tmp)
        video = folder / "video.mp4"
        try:
            fetch(url, video)
            heard = voice(video, Path(recording), folder)
            seen = facts(video)
            looked = face(frames(video, seen["seconds"] or 0.0, folder), photos, folder) if look else \
                {"checked": False, "why": "only the voice was asked for"}
        except CheckError as exc:
            return {"error": str(exc)}
    bad_face = looked.get("checked") and (looked.get("same_person_in_frames") is False or looked.get("matches_photos") == "no"
                                          or looked.get("big_enough") is False)
    if heard["verdict"] in ("another_voice", "no_sound") or bad_face:
        deliver = "no"
    elif heard["verdict"] == "unclear" or (look and not looked.get("checked")) or looked.get("matches_photos") == "unsure":
        deliver = "ask"
    else:
        deliver = "yes"
    return {"deliver": deliver, "voice": heard, "video": seen, "face": looked}
