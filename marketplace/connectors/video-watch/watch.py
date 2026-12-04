"""Watching a video on this server, so the agent's own model sees it (ported from the owner's marketolog team's
video_watch, docs/marketing.md → Watching videos): frames across the video — dense on the first 3 seconds, the hook —
laid out as contact sheets with each frame's number and time, the speech as a transcript ([H:MM:SS] marks on long
videos), and the deep breakdown measured here (deep.py, sound.py) for a video or a part up to 5 minutes, a light map
for a longer one. The sheets go back with the tool's answer as pictures (Engine: `_images`); nothing is kept.

Only ffmpeg, Pillow and numpy are used here; the transcript goes through the company's speech service when one has a
key (tools.py `_transcriber`), and costs what it says."""

from __future__ import annotations

import json
import math
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
MAX_FRAMES = 96                  # 8 sheets of 12: the most pictures one answer carries
SLIDE_VIDEO_FRAMES = 8
TRANSCRIPT_CHUNK = 600           # long audio is transcribed in 10-minute pieces, each marked with its start
INLINE_TRANSCRIPT = 12_000       # characters of transcript in the answer; the rest is said to be cut
OVERVIEW = {"width": 360, "cols": 4, "per_sheet": 12}
CLOSEUP = {"width": 640, "cols": 3, "per_sheet": 6}

deep: Any = None                 # deep.py, set by tools.py (the connector's modules are loaded by path)


def _run(cmd: List[str], timeout: int) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def hms(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}"


def parse_time(value: Any) -> float:
    """'1:14:00' / '74:00' / '4440' / 4440 → seconds."""
    if isinstance(value, (int, float)):
        return float(value)
    total = 0.0
    for part in str(value).strip().split(":"):
        total = total * 60 + float(part)
    return total


def probe(video: Path) -> Tuple[float, bool]:
    """(duration in seconds, whether it has sound)."""
    proc = _run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type", "-of", "json",
                 str(video)], timeout=60)
    data = json.loads(proc.stdout or "{}")
    duration = float((data.get("format") or {}).get("duration") or 0)
    return duration, any(s.get("codec_type") == "audio" for s in data.get("streams", []))


# ------------------------------------------------------------------ frames

def _timestamps(duration: float, n: int) -> List[float]:
    """Dense on the first 3 seconds (the hook), then evenly to the end."""
    if duration <= 0:
        return [0.0]
    hook = [t for t in (0.3, 1.0, 2.0, 3.0) if t < duration - 0.2]
    rest_n = max(n - len(hook), 1)
    start = 4.0 if duration > 6 else duration / 2
    end = max(duration - 0.4, start)
    step = (end - start) / max(rest_n - 1, 1)
    rest = [start + i * step for i in range(rest_n)] if duration > 4 else []
    times: List[float] = []
    for t in sorted(round(t, 1) for t in hook + rest if t < duration):
        if not times or t - times[-1] >= 0.3:
            times.append(t)
    return times[:n] or [0.0]


def _span_times(a: float, b: float, n: int) -> List[float]:
    step = (b - a) / n
    return [round(a + step * (k + 0.5), 1) for k in range(n)]


def _default_frames(duration: float) -> int:
    """12 for a clip; about one a minute for a long video."""
    return 12 if duration <= 12 * 60 else min(MAX_FRAMES, math.ceil(duration / 60))


def extract_frames(video: Path, times: List[float], work: Path, width: int, prefix: str = "") -> List[Dict[str, Any]]:
    def grab(item: Tuple[int, float]) -> Optional[Dict[str, Any]]:
        i, t = item
        out = work / f"{prefix}frame_{i:03d}.jpg"
        _run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1", "-vf", f"scale={width}:-2",
              "-q:v", "4", "-y", str(out)], timeout=60)
        if not out.is_file():
            return None
        return {"time": hms(t) if t >= 3600 else f"{int(t // 60)}:{t % 60:04.1f}", "path": out}
    with ThreadPoolExecutor(8) as pool:
        return [f for f in pool.map(grab, enumerate(times)) if f]


def contact_sheets(frames: List[Dict[str, Any]], work: Path, layout: Dict[str, int], prefix: str = "") -> List[str]:
    """Grids of frames, left to right and top to bottom, each with its number and time drawn on it."""
    from PIL import Image, ImageDraw, ImageFont
    try:
        font = ImageFont.truetype(FONT, 22)
    except OSError:
        font = ImageFont.load_default()
    sheets, per = [], layout["per_sheet"]
    for s in range(0, len(frames), per):
        chunk = frames[s:s + per]
        images = [Image.open(f["path"]).convert("RGB") for f in chunk]
        w, h = images[0].size
        cols = min(layout["cols"], len(images))
        rows = math.ceil(len(images) / cols)
        sheet = Image.new("RGB", (cols * w, rows * h), "black")
        draw = ImageDraw.Draw(sheet)
        for i, (img, f) in enumerate(zip(images, chunk)):
            x, y = (i % cols) * w, (i // cols) * h
            sheet.paste(img.resize((w, h)), (x, y))
            label = f"#{s + i + 1}  {f['time']}"
            box = draw.textbbox((x + 6, y + 6), label, font=font)
            draw.rectangle((box[0] - 4, box[1] - 3, box[2] + 4, box[3] + 3), fill="black")
            draw.text((x + 6, y + 6), label, fill="yellow", font=font)
        path = work / f"{prefix}contact_sheet_{s // per + 1}.jpg"
        sheet.save(path, quality=82)
        sheets.append(str(path))
    return sheets


def slide_sheets(slides: List[Dict[str, Any]], work: Path, per: int = 6, cols: int = 3,
                 width: int = 480) -> List[Tuple[str, List[int]]]:
    """A carousel's pictures six to a sheet, each scaled to `width` and labelled with its slide number: (path, slides)."""
    from PIL import Image, ImageDraw, ImageFont
    try:
        font = ImageFont.truetype(FONT, 26)
    except OSError:
        font = ImageFont.load_default()
    out = []
    for s in range(0, len(slides), per):
        chunk = []
        for item in slides[s:s + per]:
            img = Image.open(item["path"]).convert("RGB")
            chunk.append((item["n"], img.resize((width, max(1, round(img.height * width / img.width))))))
        c = min(cols, len(chunk))
        h = max(img.height for _, img in chunk)
        sheet = Image.new("RGB", (c * width, math.ceil(len(chunk) / c) * h), "black")
        draw = ImageDraw.Draw(sheet)
        for i, (n, img) in enumerate(chunk):
            x, y = (i % c) * width, (i // c) * h
            sheet.paste(img, (x, y))
            label = f"slide {n}"
            box = draw.textbbox((x + 8, y + 8), label, font=font)
            draw.rectangle((box[0] - 5, box[1] - 4, box[2] + 5, box[3] + 4), fill="black")
            draw.text((x + 8, y + 8), label, fill="yellow", font=font)
        path = work / f"slides_{s // per + 1}.jpg"
        sheet.save(path, quality=82)
        out.append((str(path), [n for n, _ in chunk]))
    return out


def _fps_times(span: Tuple[float, float], fps: Any) -> Tuple[List[float], str]:
    """A frame every 1/fps seconds across the span (fps 0.2–5), at most MAX_FRAMES; the note says what was taken."""
    a, b = span
    try:
        fps = max(0.2, min(float(fps), 5.0))
    except (TypeError, ValueError):
        fps = 1.0
    step = 1 / fps
    if (b - a) / step > MAX_FRAMES:
        step = (b - a) / MAX_FRAMES
        note = (f"{fps:g} frames a second would exceed {MAX_FRAMES} frames for {b - a:.0f} s: one every {step:.2f} s "
                f"taken; for {fps:g} a second give a shorter part with start/end")
    else:
        note = f"{fps:g} frames a second: one every {step:.2f} s, {math.floor((b - a) / step) + 1} frames"
    times, t = [], a
    while t < b - 0.05 and len(times) < MAX_FRAMES:
        times.append(round(t, 2))
        t += step
    return times or [a], note


def _frames_arg(args: Dict[str, Any], default: int) -> int:
    try:
        return max(4, min(int(args.get("frames") or default), MAX_FRAMES))
    except (TypeError, ValueError):
        return default


# ------------------------------------------------------------------ the transcript

def _frange(a: float, b: float, step: float) -> List[float]:
    out, x = [], a
    while x < b - 1:
        out.append(x)
        x += step
    return out or [a]


def transcribe(video: Path, work: Path, a: float, b: float, transcriber: Optional[Callable[..., Dict[str, Any]]],
               language: Optional[str] = None) -> Dict[str, Any]:
    """The speech in [a, b] through the company's speech service; pieces of a long video marked with their start."""
    if transcriber is None:
        return {"transcript": "", "note": "no speech service has a key (OPENROUTER_API_KEY, GROQ_API_KEY or "
                                          "ELEVENLABS_API_KEY): the words are not transcribed, the pictures and the "
                                          "measured sound still are"}
    pieces = [(x, min(x + TRANSCRIPT_CHUNK, b)) for x in _frange(a, b, TRANSCRIPT_CHUNK)]

    def one(piece: Tuple[float, float]) -> Dict[str, Any]:
        out = work / f"audio_{int(piece[0])}.mp3"
        _run(["ffmpeg", "-v", "error", "-ss", f"{piece[0]:.2f}", "-to", f"{piece[1]:.2f}", "-i", str(video), "-vn",
              "-ac", "1", "-ar", "16000", "-b:a", "64k", "-y", str(out)], timeout=300)
        if not out.is_file():
            return {"error": "the sound could not be taken out of the video"}
        try:
            return transcriber(path=str(out), language=language) or {}
        except Exception as exc:  # noqa: BLE001 — the service's failure is said, the pictures still go
            return {"error": f"{type(exc).__name__}: {str(exc)[:160]}"}
        finally:
            out.unlink(missing_ok=True)
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(one, pieces))
    marked = len(pieces) > 1 or a > 0
    texts = [(f"[{hms(x)}] " if marked else "") + str(r.get("text") or "").strip()
             for (x, _), r in zip(pieces, results) if str(r.get("text") or "").strip()]
    errors = [str(r["error"]) for r in results if r.get("error")]
    out: Dict[str, Any] = {"transcript": "\n\n".join(texts),
                           "cost": round(sum(float(r.get("cost_usd") or 0) for r in results), 4)}
    if errors:
        out["error"] = errors[0] if not texts else f"{len(errors)} piece(s) were not transcribed: {errors[0]}"
    elif not texts:
        out["note"] = "no speech (music only, or silent)"
    if any(r.get("demo") for r in results):
        out["demo"] = True
    return out


def _put_transcript(result: Dict[str, Any], speech: Dict[str, Any]) -> None:
    text = speech.get("transcript", "")
    if len(text) > INLINE_TRANSCRIPT:
        result["transcript"] = text[:INLINE_TRANSCRIPT] + "…"
        result["transcript_note"] = (f"the transcript is long ({len(text)} characters): the first {INLINE_TRANSCRIPT} "
                                     "are here; watch a part with start/end for the rest")
    else:
        result["transcript"] = text
    for key in ("error", "note"):
        if speech.get(key):
            result[f"transcript_{key}"] = speech[key]
    result["_cost"] = result.get("_cost", 0.0) + float(speech.get("cost") or 0)


# ------------------------------------------------------------------ watching

def _analysis(video: Path, work: Path, args: Dict[str, Any], span: Tuple[float, float], has_audio: bool,
              prefix: str) -> Dict[str, Any]:
    """auto: deep for a part up to 5 minutes, a light map for a longer one; basic: frames and transcript only."""
    mode = str(args.get("analysis") or "auto").lower()
    a, b = span
    if mode == "basic":
        return {}
    if mode not in ("map", "deep"):
        mode = "deep" if b - a <= deep.DEEP_MAX else "map"
    try:
        if mode == "deep" and b - a <= deep.DEEP_MAX:
            return {"analysis": deep.deep(video, a, b, work, has_audio, args.get("bucket_seconds"), extract_frames,
                                          contact_sheets, prefix)}
        result = deep.light_map(video, a, b, args.get("bucket_seconds"), has_audio)
        if mode == "deep":
            result["deep_note"] = (f"the deep breakdown is for parts up to {deep.DEEP_MAX // 60} minutes: find the part "
                                   "in the map and call again with start/end")
        return {"analysis": result}
    except subprocess.TimeoutExpired:
        return {"analysis_error": "the analysis took too long"}
    except Exception as exc:  # noqa: BLE001 — the frames and the transcript still go
        return {"analysis_error": f"{type(exc).__name__}: {str(exc)[:200]}"}


def watch(video: Path, work: Path, args: Dict[str, Any], transcriber: Optional[Callable[..., Dict[str, Any]]],
          language: Optional[str] = None, prefix: str = "", frames_default: Optional[int] = None,
          do_transcribe: bool = True) -> Dict[str, Any]:
    """One video: duration, the contact sheets (paths), the frames' times, the transcript, the analysis."""
    duration, has_audio = probe(video)
    start, end = args.get("start"), args.get("end")
    if start not in (None, "") or end not in (None, ""):
        a = max(parse_time(start or 0), 0.0)
        b = min(parse_time(end), duration) if end not in (None, "") else duration
        if a >= duration:
            raise ValueError(f"{start} is after the end of the video ({hms(duration)})")
        if b <= a:
            raise ValueError(f"not a part of the video: {start}–{end}")
        n = _frames_arg(args, 12)
        times, layout, span = _span_times(a, b, n), CLOSEUP, (a, b)
    else:
        n = _frames_arg(args, frames_default or _default_frames(duration))
        times, layout, span = _timestamps(duration, n), OVERVIEW, (0.0, duration)
    fps_note = None
    if args.get("fps"):                                  # frame by frame: fps frames every second of the span
        times, fps_note = _fps_times(span, args["fps"])
        layout = CLOSEUP if span[1] - span[0] <= 30 else OVERVIEW
    frames = extract_frames(video, times, work, layout["width"], prefix)
    if not frames:
        raise ValueError("no frame could be taken from the video")
    out: Dict[str, Any] = {"duration_s": round(duration, 1), "contact_sheets": contact_sheets(frames, work, layout, prefix),
                           "_per_sheet": layout["per_sheet"],
                           "frames": [{"n": i + 1, "time": f["time"]} for i, f in enumerate(frames)]}
    if span != (0.0, duration):
        out["span"] = f"{hms(span[0])}–{hms(span[1])}"
    if fps_note:
        out["frames_note"] = fps_note
    if not has_audio:
        speech: Dict[str, Any] = {"transcript": "", "note": "the video has no sound"}
    elif not do_transcribe:
        speech = {"transcript": "", "note": "not transcribed (transcribe: false)"}
    else:
        speech = transcribe(video, work, span[0], span[1], transcriber, language)
    _put_transcript(out, speech)
    out.update(_analysis(video, work, args, span, has_audio, prefix))
    return out
