"""A talking video: a presenter's photo and a script → an MP4 with subtitles, in the shape of the place it goes (formats.py).

1. The voice (OpenRouter's speech API): a ready-made voice, or the presenter's own clone from a sample (Fish Audio; the
   sample goes with each request, nothing is kept there). Answered as 16-bit mono PCM. It is cheap and made first: the person
   hears it before any money goes on the video, and the same voice is used for the video.
2. The plan: silence cut from both ends; a voice longer than VIDEO_CLIP_SECONDS (15) split at pauses, because the video
   model fails on long clips.
3. Each piece, the photo speaking its voice. VIDEO_MODEL: wan (Wan 3.0 on Higgsfield, the default; told not to make its own
   sound, or it says the words again itself and the lips follow that), seedance, or heygen (HeyGen Avatar IV through
   OpenRouter). They fetch the photo and the voice from public links: Higgsfield's CDN, with the company's own keys.
4. Assembled: the clips' own sound is dropped and the whole voice laid over from 0, because it came back a fraction of a
   second late; subtitles (libass) of 2-4 words at about 70% of the frame's height, off Instagram's buttons.
"""

from __future__ import annotations

import array
import base64
import math
import os
import re
import shutil
import struct
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx

from .cards import FILES, FONTS
from .common import (StudioError, ass_clean, ass_time, env_number, has_libass, higgsfield_video, openrouter, run_ffmpeg, said, upload_public,
                     video_job)
from .formats import VERTICAL, Frame

RATE = 24000
WINDOW = RATE // 50                    # 20 ms
SILENT_RMS = 330                       # about −40 dBFS
USD_PER_VOICE_MINUTE = 0.02
WORDS_PER_SECOND = 2.7                 # how fast the voice reads
DEFAULT_TTS = "google/gemini-3.8-flash-tts"
CLONE_TTS = "fish-audio/s2.1-pro"
VOICES = {"google": "Puck", "elevenlabs": "adam"}
RESOLUTIONS = ("480p", "720p", "1080p")
SCENE = ("The person from the reference photo is speaking directly to the camera, natural lip-synced speech, expressive face, small natural "
         "hand gestures, static medium close-up, soft flattering light, framing that fills the whole frame. Keep the person's face, "
         "hairstyle and clothing exactly as in the reference photo. Photorealistic, high detail, no text on screen.")
MODELS = {"wan": {"id": "alibaba/wan-3.0/reference-to-video", "name": "Wan 3.0", "min": 2, "max": 30,
                  "usd": {"480p": 0.05, "720p": 0.1, "1080p": 0.2}},
          "seedance": {"id": "bytedance/seedance-2.5/reference-to-video", "name": "Seedance 2.5", "min": 4, "max": 30,
                       "usd": {"480p": 0.2056, "720p": 0.4622, "1080p": 1.1372}},
          "heygen": {"id": "heygen/avatar-iv", "name": "HeyGen Avatar IV", "min": 1, "max": 30,
                     "usd": {"480p": 0.05, "720p": 0.05, "1080p": 0.05}}}        # the same price: always 1080p


def model() -> Dict[str, Any]:
    wanted = (os.environ.get("VIDEO_MODEL") or "wan").strip().lower()
    if wanted not in MODELS:
        raise StudioError(f"VIDEO_MODEL in .env is {wanted!r}: it is one of {', '.join(MODELS)}")
    return {**MODELS[wanted], "key": wanted}


def resolution_of(wanted: Optional[str]) -> str:
    """The quality asked for, else VIDEO_RESOLUTION, else the cheapest; HeyGen is always 1080p."""
    if model()["key"] == "heygen":
        return "1080p"
    value = str(wanted or os.environ.get("VIDEO_RESOLUTION") or "480p").strip().lower()
    return value if value in RESOLUTIONS else "480p"


def clip_seconds(start: float, end: float) -> int:
    """What is asked of the model for a piece: whole seconds, a little longer than its voice."""
    m = model()
    return min(m["max"], max(m["min"], math.ceil(end - start + 0.2)))


def price(seconds: float, resolution: str) -> float:
    return round(seconds * model()["usd"][resolution], 2)


def estimate(seconds: float, resolution: Optional[str] = None) -> float:
    return round(price(seconds, resolution_of(resolution)) + seconds / 60 * USD_PER_VOICE_MINUTE, 2)


def plan_price(reel: Dict[str, Any], resolution: str) -> float:
    return round(sum(price(clip_seconds(a, b), resolution) for a, b in reel["clips"]), 2)


def _wav(pcm: bytes) -> bytes:
    return (b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, RATE, RATE * 2, 2, 16)
            + b"data" + struct.pack("<I", len(pcm)) + pcm)


# ------------------------------------------------------------------ the voice

def synthesize(text: str, sample: Optional[Path], sample_text: Optional[Path], style: Optional[str], voice: Optional[str] = None,
               instructions: Optional[str] = None, model: Optional[str] = None) -> bytes:
    """The script as 24 kHz mono PCM. With a sample: that person's clone, told nothing about tone, because the sample
    gives it and telling it came out less like them. `voice`, `instructions` and `model`: a caller's own ready-made voice
    (an advert's voice-over), in place of the presenter's settings."""
    model = model or ((os.environ.get("VIDEO_CLONE_MODEL") or CLONE_TTS) if sample else (os.environ.get("VIDEO_TTS_MODEL") or DEFAULT_TTS))
    body: Dict[str, Any] = {"model": model, "input": text, "response_format": "pcm", "provider": {"data_collection": "deny"}}
    if sample:
        body["input_references"] = [{"type": "input_audio", "input_audio": {"data": base64.b64encode(sample.read_bytes()).decode("ascii"),
                                                                            "format": "mp3" if sample.suffix.lower() == ".mp3" else "wav"}}]
        if sample_text:
            body["input_references"].append({"type": "text", "text": sample_text.read_text(encoding="utf-8").strip()})
    else:
        voice = voice or os.environ.get("VIDEO_TTS_VOICE") or VOICES.get(model.split("/")[0])
        if not voice:
            raise StudioError(f"VIDEO_TTS_VOICE is needed in .env for the voice model {model}")
        body["voice"] = voice
        if instructions:
            body["instructions"] = instructions
        elif style:
            body["instructions"] = (f"Speak natural, fluent language like a {str(style)[:80]} person talking to the camera in a short "
                                    "video: lively intonation, emphasis on key words, short natural pauses between sentences.")
    response, audio = None, None
    for attempt in range(1, 4):
        try:
            response = openrouter("POST", "audio/speech", body, 90)
            if response.status_code < 400:
                audio = response.content
                break
            if response.status_code not in (429, 500, 502, 503, 504):
                break
        except httpx.HTTPError as exc:
            if attempt == 3:
                raise StudioError(f"the voice did not come ({type(exc).__name__})") from None
        if attempt < 3:
            time.sleep(2 * attempt)
    if audio is None:
        raise StudioError(f"the voice did not come ({response.status_code if response is not None else '?'}: {said(response) if response is not None else ''})")
    kind = response.headers.get("content-type") or ""
    rate = int((re.search(r"rate=(\d+)", kind) or [0, RATE])[1])
    channels = int((re.search(r"channels=(\d+)", kind) or [0, 1])[1])
    if rate != RATE or channels != 1:
        audio = _resample(audio, rate, channels)
    if len(audio) < RATE:
        raise StudioError("the voice came back too short or empty")
    return audio


def _resample(pcm: bytes, rate: int, channels: int) -> bytes:
    with tempfile.TemporaryDirectory(prefix="agentco-video-") as folder:
        Path(folder, "in.pcm").write_bytes(pcm)
        run_ffmpeg(["-f", "s16le", "-ar", str(rate), "-ac", str(channels), "-i", os.path.join(folder, "in.pcm"),
                    "-f", "s16le", "-ar", str(RATE), "-ac", "1", os.path.join(folder, "out.pcm")])
        return Path(folder, "out.pcm").read_bytes()


# ------------------------------------------------------------------ the plan

def levels(pcm: bytes) -> List[float]:
    """How loud each 20 ms is."""
    samples = array.array("h")
    samples.frombytes(pcm[:len(pcm) // 2 * 2])
    out: List[float] = []
    for start in range(0, len(samples), WINDOW):
        part = samples[start:start + WINDOW]
        out.append(math.sqrt(sum(v * v for v in part) / max(1, len(part))))
    return out


def quiet_spans(level: List[float], least: float) -> List[Tuple[float, float]]:
    """Silences of at least `least` seconds."""
    found: List[Tuple[float, float]] = []
    begun = -1
    for i in range(len(level) + 1):
        silent = i < len(level) and level[i] < SILENT_RMS
        if silent and begun < 0:
            begun = i
        if not silent and begun >= 0:
            if (i - begun) * 0.02 >= least:
                found.append((begun * 0.02, i * 0.02))
            begun = -1
    return found


def plan(speech: bytes, most: Optional[float] = None) -> Dict[str, Any]:
    """{pcm (silence cut), seconds, clips: [(start, end)]}: every clip at most `most` seconds, cut at a pause when one is near."""
    most = most or min(29.0, env_number("VIDEO_CLIP_SECONDS", 15))
    level = levels(speech)
    heard = [i for i, v in enumerate(level) if v >= SILENT_RMS]
    if not heard:
        raise StudioError("there is no speech in the voice that came back")
    total = len(speech) / 2 / RATE
    begin, finish = max(0.0, heard[0] * 0.02 - 0.1), min(total, (heard[-1] + 1) * 0.02 + 0.35)   # no word is cut
    pcm = speech[round(begin * RATE) * 2:round(finish * RATE) * 2]
    seconds = len(pcm) / 2 / RATE
    count = math.ceil(seconds / most)
    pauses = [(a + b) / 2 for a, b in quiet_spans(levels(pcm), 0.15)]
    cuts: List[float] = []
    for k in range(1, count):
        wanted = k * seconds / count
        previous = cuts[-1] if cuts else 0.0
        near = [at for at in pauses if previous < at and at - previous <= most and at >= seconds - (count - k) * most]
        cuts.append(min(near, key=lambda at: abs(at - wanted)) if near else wanted)
    edges = [0.0, *cuts, seconds]
    return {"pcm": pcm, "seconds": seconds, "clips": list(zip(edges, edges[1:]))}


# ------------------------------------------------------------------ the subtitles

def chunk(sentence: str) -> List[str]:
    """A sentence in phrases of 2-4 words (about 20 letters)."""
    out: List[str] = []
    current: List[str] = []
    for word in sentence.split():
        if current and (len(" ".join(current)) + len(word) > 20 or len(current) >= 4):
            out.append(" ".join(current))
            current = []
        current.append(word)
    if current:
        if len(current) == 1 and out and len(out[-1]) + len(current[0]) < 26:   # no short word left alone at the end
            out[-1] += f" {current[0]}"
        else:
            out.append(" ".join(current))
    return out


def _weight(text: str) -> int:
    return len(re.sub(r"[^\w]", "", text)) + 2


def caption_times(pcm: bytes, seconds: float, text: str) -> List[Dict[str, Any]]:
    """When each phrase shows. A pause between sentences is longer than one inside them: the longest are the borders, and
    inside a sentence time goes by its letters."""
    sentences = [s.strip() for s in re.split(r"(?<=[.!?…])\s+", text) if s.strip()]
    level = levels(pcm)
    heard = [i for i, v in enumerate(level) if v >= SILENT_RMS]
    begin, finish = (heard[0] * 0.02, (heard[-1] + 1) * 0.02) if heard else (0.0, seconds)
    pauses = [p for p in quiet_spans(level, 0.12) if p[0] > begin and p[1] < finish]
    if len(sentences) > 1 and len(pauses) >= len(sentences) - 1:
        borders = sorted(sorted(pauses, key=lambda p: p[0] - p[1])[:len(sentences) - 1])
        spans = [(begin if i == 0 else borders[i - 1][1], finish if i == len(sentences) - 1 else borders[i][0]) for i in range(len(sentences))]
    else:
        total = sum(_weight(s) for s in sentences) or 1
        spans, at = [], begin
        for s in sentences:
            spans.append((at, at + (finish - begin) * _weight(s) / total))
            at = spans[-1][1]
    captions: List[Dict[str, Any]] = []
    for i, sentence in enumerate(sentences):
        parts = chunk(sentence)
        total = sum(_weight(p) for p in parts) or 1
        at = spans[i][0]
        for part in parts:
            end = at + (spans[i][1] - spans[i][0]) * _weight(part) / total
            captions.append({"text": part, "start": at, "end": end})
            at = end
        following = spans[i + 1][0] if i + 1 < len(spans) else seconds
        captions[-1]["end"] = min(following, spans[i][1] + 0.4)    # the last words stay through the pause
    return captions


def captions_ass(captions: List[Dict[str, Any]], frame: Frame = VERTICAL) -> str:
    events = [f"Dialogue: 0,{ass_time(c['start'])},{ass_time(c['end'])},Reel,,0,0,0,,{{\\pos({frame.w // 2},{frame.caption_y})}}{ass_clean(c['text'])}" for c in captions]
    return "\n".join(["[Script Info]", "ScriptType: v4.00+", f"PlayResX: {frame.w}", f"PlayResY: {frame.h}", "WrapStyle: 0", "ScaledBorderAndShadow: yes", "",
                      "[V4+ Styles]",
                      "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
                      "Style: Reel,Inter,78,&H00FFFFFF,&H00FFFFFF,&H00000000,&H99000000,-1,0,0,0,100,100,0,0,1,6,3,5,70,70,0,1",
                      "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text", *events, ""])


# ------------------------------------------------------------------ the video

def _clip(photo_url: str, audio_url: str, prompt: str, seconds: int, resolution: str, ratio: str = "9:16") -> Tuple[bytes, float]:
    """One piece: (the video, what it cost; 0 when the model does not say)."""
    m = model()
    if m["key"] == "heygen":
        body: Dict[str, Any] = {"model": os.environ.get("VIDEO_AVATAR_MODEL") or m["id"], "prompt": prompt, "aspect_ratio": ratio if ratio in ("9:16", "16:9") else "9:16", "resolution": "1080p",
                                "input_references": [{"type": "image_url", "image_url": {"url": photo_url}}, {"type": "audio_url", "audio_url": {"url": audio_url}}]}
        send = lambda: video_job(body, 8, 20 * 60)          # noqa: E731
    else:
        body = {"prompt": prompt, "image_urls": [photo_url], "audio_urls": [audio_url], "generate_audio": False, "duration": seconds,
                "resolution": resolution, "aspect_ratio": ratio}
        send = lambda: (higgsfield_video(m["id"], body)[0], 0.0)   # noqa: E731
    for attempt in (1, 2):                                  # one that was taken and then failed gets one more try
        try:
            return send()
        except StudioError as exc:
            if attempt == 2 or "failed" not in str(exc):
                raise
    raise StudioError("the video model did not make the clip")


def photo_clip(photo: Path, prompt: str, seconds: int, resolution: str, frame: Frame, target: Path, sound: bool = False) -> int:
    """A photo set moving as the prompt says, nobody's voice laid on it. Returns the seconds asked for."""
    m = MODELS["wan"] if model()["key"] == "heygen" else model()   # HeyGen only speaks
    seconds = min(m["max"], max(m["min"], int(seconds)))
    kinds = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
    url = upload_public(photo.read_bytes(), kinds.get(photo.suffix.lower(), "image/jpeg"))
    body = {"prompt": prompt, "image_urls": [url], "generate_audio": bool(sound), "duration": seconds, "resolution": resolution, "aspect_ratio": frame.model_ratio}
    for attempt in (1, 2):
        try:
            video, _ = higgsfield_video(m["id"], body)
            break
        except StudioError as exc:
            if attempt == 2 or "failed" not in str(exc):
                raise
    with tempfile.TemporaryDirectory(prefix="agentco-reel-") as folder:
        raw = os.path.join(folder, "raw.mp4")
        Path(raw).write_bytes(video)
        if frame.shape == frame.model_ratio:
            run_ffmpeg(["-i", raw, "-c", "copy", "-movflags", "+faststart", os.path.join(folder, "out.mp4")])
        else:                                               # no model makes this shape: cut from the nearest
            run_ffmpeg(["-i", raw, "-vf", f"crop=iw:trunc(iw*{frame.h}/{frame.w}/2)*2,setsar=1", "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
                        "-c:a", "copy", "-movflags", "+faststart", os.path.join(folder, "out.mp4")])
        shutil.move(os.path.join(folder, "out.mp4"), target)
    return seconds


def voice_message(pcm: bytes, target: Path) -> Path:
    """The voice to hear before paying for the video: what Telegram plays as a voice message."""
    with tempfile.TemporaryDirectory(prefix="agentco-video-") as folder:
        wav = os.path.join(folder, "voice.wav")
        Path(wav).write_bytes(_wav(pcm))
        try:
            run_ffmpeg(["-i", wav, "-c:a", "libopus", "-b:a", "48k", str(target)])
        except StudioError:                                 # an ffmpeg without Opus
            target = target.with_suffix(".mp3")
            run_ffmpeg(["-i", wav, "-c:a", "libmp3lame", "-b:a", "96k", str(target)])
    return target


def assemble(clips: List[bytes], reel: Dict[str, Any], text: str, target: Path, frame: Frame = VERTICAL, words: bool = True) -> bool:
    """The clips, the whole voice, the subtitles unless `words` is false: writes `target`; True when the subtitles are in it."""
    with tempfile.TemporaryDirectory(prefix="agentco-reel-") as folder:
        names = []
        for i, data in enumerate(clips):
            names.append(f"clip{i}.mp4")
            Path(folder, names[i]).write_bytes(data)
        Path(folder, "voice.wav").write_bytes(_wav(reel["pcm"]))
        inputs = [x for name in names for x in ("-i", name)] + ["-i", "voice.wav"]
        graph = [f"[{i}:v]trim=duration={end - start:.3f},setpts=PTS-STARTPTS,scale={frame.w}:{frame.h}:force_original_aspect_ratio=increase:flags=lanczos,"
                 f"crop={frame.w}:{frame.h},fps=30,setsar=1[v{i}]" for i, (start, end) in enumerate(reel["clips"])]
        graph.append("".join(f"[v{i}]" for i in range(len(names))) + f"concat=n={len(names)}:v=1:a=0[s0]")
        last = "s0"
        captions = words and has_libass()
        if captions:
            os.mkdir(os.path.join(folder, "fonts"))
            shutil.copy(FONTS / FILES["Inter Bold"], os.path.join(folder, "fonts", FILES["Inter Bold"]))
            Path(folder, "captions.ass").write_text(captions_ass(caption_times(reel["pcm"], reel["seconds"], text), frame), encoding="utf-8")
            graph.append("[s0]subtitles=filename=captions.ass:fontsdir=fonts[s1]")
            last = "s1"
        run_ffmpeg([*inputs, "-filter_complex", ";".join(graph), "-map", f"[{last}]", "-map", f"{len(names)}:a", "-t", f"{reel['seconds']:.3f}",
                    "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-maxrate", "5M", "-bufsize", "10M", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-movflags", "+faststart", "reel.mp4"], cwd=folder, timeout=900)
        shutil.move(os.path.join(folder, "reel.mp4"), target)
    return captions


def make(reel: Dict[str, Any], script: str, photo: Path, scene: Optional[str], resolution: str, target: Path, step: Any = None, paid: Any = None,
         frame: Frame = VERTICAL, finish: Any = None) -> Dict[str, Any]:
    """{seconds, notes}. `step(words)` says what it is doing, and `paid(usd)` is told each price as it is paid, so what
    was spent is known even when a later piece fails."""
    say, pay = step or (lambda words: None), paid or (lambda usd: None)
    say("uploading")
    kinds = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
    photo_url = upload_public(photo.read_bytes(), kinds.get(photo.suffix.lower(), "image/jpeg"))
    pieces = [(reel["pcm"][round(a * RATE) * 2:round(b * RATE) * 2], clip_seconds(a, b)) for a, b in reel["clips"]]
    say("video")
    def one(piece: Tuple[bytes, int]) -> bytes:
        video, usd = _clip(photo_url, upload_public(_wav(piece[0]), "audio/wav"), scene or SCENE, piece[1], resolution, frame.model_ratio)
        pay(usd or price(piece[1], resolution))            # the model's own figure when it gives one
        return video
    with ThreadPoolExecutor(3) as pool:
        videos = list(pool.map(one, pieces))
    say("assembling")
    if finish:                                          # the person speaking is paid for: if the edit fails, it still comes, with plain subtitles
        with tempfile.TemporaryDirectory(prefix="agentco-reel-") as folder:
            base = Path(folder, "base.mp4")
            assemble(videos, reel, script, base, frame, words=False)
            try:
                return {"seconds": round(reel["seconds"], 1), "notes": finish(base, target)}
            except (StudioError, KeyError, TypeError, ValueError, AttributeError) as exc:
                notes = [f"the full edit could not be made, so it has plain subtitles: {str(exc)[:160]}"]
    else:
        notes = []
    captions = assemble(videos, reel, script, target, frame)
    return {"seconds": round(reel["seconds"], 1), "notes": notes if captions else [*notes, "this ffmpeg cannot draw subtitles, so the video has none"]}
