"""Audio for voice messages (docs/voice.md): converting between formats, and turning an agent's answer into what a
voice answer says.

Telegram records voice messages as Opus in OGG and plays as voice messages only Opus in OGG (or MP3, M4A). Speech
services take their own lists of formats, and Gemini's speech comes as raw 24 kHz PCM. ffmpeg converts between them:
a program on the server (install.sh installs it; `agentco doctor` says when it is missing). It runs on bytes through
pipes, never through a shell, and stops after a timeout.
"""

from __future__ import annotations

import io
import os
import re
import shutil
import subprocess
import wave
from typing import Dict, Optional, Tuple

TIMEOUT = 60                                     # seconds for one conversion: a 5-minute voice message takes about one
_encoders: Dict[str, str] = {}                   # ffmpeg path → its list of encoders (asked once)


class AudioError(Exception):
    """A conversion that could not be done: no ffmpeg, an encoder it lacks, or audio it could not read."""


def ffmpeg() -> Optional[str]:
    """The ffmpeg program: AGENTCO_FFMPEG when set, else the one on the PATH; None when there is none."""
    path = os.environ.get("AGENTCO_FFMPEG") or shutil.which("ffmpeg")
    return path if path and os.path.isfile(path) and os.access(path, os.X_OK) else None


def voice_format(exe: str) -> Optional[Tuple[str, str, str]]:
    """(encoder, container, file suffix) of a file Telegram shows as a voice message: Opus in OGG, else MP3; None when
    this ffmpeg has neither encoder."""
    if exe not in _encoders:
        try:
            _encoders[exe] = subprocess.run([exe, "-hide_banner", "-encoders"], capture_output=True, text=True,
                                            timeout=20).stdout
        except (OSError, subprocess.SubprocessError):
            _encoders[exe] = ""
    listed = _encoders[exe]
    if re.search(r"\blibopus\b", listed):
        return "libopus", "ogg", ".ogg"
    if re.search(r"\blibmp3lame\b", listed):
        return "libmp3lame", "mp3", ".mp3"
    return None


def _run(args, data: bytes) -> bytes:
    try:
        done = subprocess.run(args, input=data, capture_output=True, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        raise AudioError(f"ffmpeg took longer than {TIMEOUT} seconds") from None
    except OSError as exc:
        raise AudioError(f"ffmpeg could not start: {exc}") from None
    if done.returncode != 0:
        last = (done.stderr.decode("utf-8", "replace").strip().splitlines() or ["failed"])[-1]
        raise AudioError(f"ffmpeg: {last[:200]}")
    return done.stdout


def _need() -> str:
    exe = ffmpeg()
    if exe is None:
        raise AudioError("ffmpeg is not installed on this server (Ubuntu: sudo apt-get install -y ffmpeg; "
                         "macOS: brew install ffmpeg)")
    return exe


def pcm_to_voice(pcm: bytes, rate: int, out_base: str) -> Tuple[str, float]:
    """16-bit little-endian mono PCM at `rate` Hz → a voice-message file at `out_base` + the suffix chosen here
    (.ogg, or .mp3 from an ffmpeg without Opus). Returns (path, seconds)."""
    exe = _need()
    fmt = voice_format(exe)
    if fmt is None:
        raise AudioError("this ffmpeg can make neither Opus nor MP3")
    if not pcm:
        raise AudioError("no audio to convert")
    codec, container, suffix = fmt
    path = out_base + suffix
    quality = ["-b:a", "32k", "-application", "voip"] if codec == "libopus" else ["-b:a", "64k"]
    _run([exe, "-hide_banner", "-loglevel", "error", "-y", "-f", "s16le", "-ar", str(int(rate)), "-ac", "1",
          "-i", "pipe:0", "-c:a", codec, *quality, "-f", container, path], pcm)
    return path, len(pcm) / (2.0 * rate)


LOUD = "loudnorm=I=-16:TP=-2:LRA=11"    # EBU R128 to -16 LUFS: a voice note recorded far from the phone is heard


def to_mp3(data: bytes, loud: bool = False) -> bytes:
    """Any audio ffmpeg reads → MP3, 16 kHz mono (enough for speech): for a service or a browser that may not read the
    original. `loud`: brought to one loudness (LOUD), for a person to listen to (a quiet Instagram voice note was
    silence on the page, 2026-11-21). An MP4 whose index is at its end cannot be read from a pipe: it is read from a
    private temporary file then."""
    exe = _need()
    out = ["-vn", *(["-af", LOUD] if loud else []),
           "-ac", "1", "-ar", "16000", "-c:a", "libmp3lame", "-b:a", "32k", "-f", "mp3", "pipe:1"]
    try:
        return _run([exe, "-hide_banner", "-loglevel", "error", "-i", "pipe:0", *out], data)
    except AudioError:
        if data[4:8] != b"ftyp":
            raise
    import tempfile
    with tempfile.TemporaryDirectory(prefix="agentco-audio-") as folder:
        src = os.path.join(folder, "in.mp4")
        with open(src, "wb") as f:
            f.write(data)
        return _run([exe, "-hide_banner", "-loglevel", "error", "-i", src, *out], b"")


def wav_pcm(data: bytes) -> Tuple[bytes, int]:
    """(16-bit mono PCM samples, rate) of a WAV file such as a speech service sends."""
    try:
        with wave.open(io.BytesIO(data)) as w:
            if w.getsampwidth() != 2 or w.getnchannels() != 1:
                raise AudioError(f"WAV with {w.getnchannels()} channels of {8 * w.getsampwidth()} bits: expected 16-bit mono")
            return w.readframes(w.getnframes()), w.getframerate()
    except (wave.Error, EOFError) as exc:
        raise AudioError(f"not a WAV file: {exc}") from None


# ------------------------------------------------------------------ what a voice answer says

MORE = {"uz": "Davomi matnda.", "ru": "Продолжение в тексте.", "en": "The rest is in the text."}
SOURCES = re.compile(r"^\W*(sources?|manbalar|manba|источники|источник)\W*:", re.I)    # "Sources:", "**Manbalar:**"
EMOJI = re.compile("[\U0001F000-\U0001FAFF☀-➿⬀-⯿️‍⃣]")
TAG = re.compile(r"</?[a-zA-Z][^>]*>")


def speech_text(text: str, limit: int = 1200, lang: str = "uz") -> str:
    """What a voice answer says: the answer without what only reads well — links, markup, code, tables' lines, emoji
    and the sources list (they stay in the text) — at most `limit` characters, ended at a sentence, then a short
    "the rest is in the text". Empty when nothing is left to say."""
    text = re.sub(r"```.*?(```|$)", " ", text or "", flags=re.S)                  # code blocks are read, not heard
    text = re.sub(r"\[([^\]]+)\]\((?:[^()\s]+)\)", r"\1", text)                     # [label](link) → label
    text = re.sub(r"<a\b[^>]*>(.*?)</a>", r"\1", text, flags=re.S | re.I)
    text = TAG.sub("", text)
    out = []
    for line in text.splitlines():
        if SOURCES.match(line):
            break                                                                   # the sources end the spoken part
        if re.fullmatch(r"[\s|:+-]*-{3,}[\s|:+-]*", line):
            continue                                                                # a table's rule
        linked = bool(re.search(r"https?://|www\.", line))
        line = re.sub(r"https?://\S+|www\.\S+", "", line)
        line = re.sub(r"\s*\|\s*", ", ", line).replace("`", "")                          # a table row: its cells in a row
        line = re.sub(r"(\*\*|__|~~)", "", line)
        line = re.sub(r"(?<![\w*])[*_](?=\S)|(?<=\S)[*_](?![\w*])", "", line)
        line = re.sub(r"^\s*(?:#{1,6}\s*|>+\s*|[-•·*▪◦]+\s+)", "", line)              # headings, quotes, bullets (not "-5%")
        line = EMOJI.sub("", line)
        line = re.sub(r"\s+", " ", line).strip(" ,;")
        if linked and line.endswith(":"):
            line = line[:-1] + "."                                                  # "Details: <link>" → "Details."
        if line:
            out.append(line if re.search(r"[.!?…:;]$", line) else line + ".")
    said = " ".join(out).strip()
    if len(said) <= limit:
        return said
    cut = said[:limit]
    ends = [m.end() for m in re.finditer(r"[.!?…](\s|$)", cut)]
    cut = cut[:ends[-1]] if ends and ends[-1] >= limit // 2 else cut.rsplit(" ", 1)[0] + "…"
    return f"{cut.strip()} {MORE.get(lang, MORE['en'])}"
