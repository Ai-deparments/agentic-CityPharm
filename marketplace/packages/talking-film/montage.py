"""The finished shots cut together into one film, with ffmpeg on this server: our recordings are the only voices, a quiet
room under them, a sound effect on its shot, word-by-word captions, −14 LUFS, and a file a phone plays (H.264 High 4.1,
CRF 18, at most 8 Mbit/s, small enough for a chat). Nothing is sent anywhere.

The model's own sound is never used: it speaks the line again in its own imitation of the voice, so the voice in the
file is the recording itself."""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

VOICE_LEAD = 0.12                 # a line starts this long after its shot's first frame, as a cut on a breath does
FPS = 25
CHAT_MB = 44                      # a bot sends files up to 50 MB
MBIT = 8.0
VIDEO_MAX = 300 * 1024 * 1024
FONTS = Path(__file__).resolve().parents[2] / "connectors" / "video-studio" / "fonts"
FONT = "Inter-Bold.ttf"
# the word being said lights up: yellow for the person, cyan for anyone else (ASS colours are &HBBGGRR)
LIT = {"person": "&H0000E1FF&", "other": "&H00FFFF00&"}
Word = Tuple[str, float, float]


class MontageError(RuntimeError):
    pass


def ffmpeg() -> str:
    from agentco.audio import ffmpeg as found
    exe = found()
    if not exe:
        raise MontageError("ffmpeg is not installed on this server")
    return exe


def _run(args: Sequence[str], cwd: Optional[Path] = None, timeout: int = 900) -> None:
    try:
        done = subprocess.run(list(args), capture_output=True, timeout=timeout, cwd=str(cwd) if cwd else None)
    except (OSError, subprocess.SubprocessError) as exc:
        raise MontageError(f"ffmpeg could not run: {type(exc).__name__}") from None
    if done.returncode != 0:
        raise MontageError(f"ffmpeg: {done.stderr.decode('utf-8', 'replace').strip()[-300:]}")


def seconds(path: Path) -> float:
    try:
        shown = subprocess.run([ffmpeg(), "-hide_banner", "-i", str(path)], capture_output=True, timeout=60).stderr.decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError) as exc:
        raise MontageError(f"ffmpeg could not run: {type(exc).__name__}") from None
    m = re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", shown)
    if not m:
        raise MontageError(f"{path.name} could not be measured")
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))


def fetch(url: str, target: Path) -> Path:
    """A finished shot from the link the account gave, kept on this server so a new cut needs no second download."""
    if target.is_file() and target.stat().st_size > 10_000:
        return target
    if not str(url).startswith("https://"):
        raise MontageError("the shot's link is not https")
    import httpx
    part, size = target.with_suffix(".part"), 0
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        with httpx.stream("GET", url, timeout=120, follow_redirects=False) as r:
            if r.status_code != 200:
                raise MontageError(f"the shot could not be downloaded: HTTP {r.status_code}")
            with open(part, "wb") as f:
                for chunk in r.iter_bytes():
                    size += len(chunk)
                    if size > VIDEO_MAX:
                        raise MontageError("the shot is larger than 300 MB")
                    f.write(chunk)
        part.replace(target)
    except httpx.HTTPError as exc:
        raise MontageError(f"the shot could not be downloaded: {type(exc).__name__}") from None
    finally:
        part.unlink(missing_ok=True)
    return target


# ------------------------------------------------------------------ captions

def groups(words: List[Word], most: int = 4, width: int = 24) -> List[List[Word]]:
    """Words as captions are read: at most `most` words and `width` letters at once, a new group at a pause or after the
    end of a sentence."""
    out: List[List[Word]] = []
    cur: List[Word] = []
    for w in words:
        wide = sum(len(x[0]) + 1 for x in cur) + len(w[0])
        if cur and (len(cur) >= most or wide > width or w[1] - cur[-1][2] > 0.35):
            out.append(cur)
            cur = []
        cur.append(w)
        if w[0][-1:] in ".?!…":
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    return out


def stamp(t: float) -> str:
    t = max(0.0, t)
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"


def captions(cues: List[Dict[str, Any]], size: Tuple[int, int], font: str = "Inter") -> Tuple[str, int]:
    """The captions as an ASS file's text, and how many lines: each group of words stays while it is spoken, the word
    being said is lit, never two lines at once. cues: [{speaker, offset, words: [(word, from, to)]}]."""
    w, h = size
    big = round(min(w, h) * 0.065)
    bottom = round(h * (0.29 if h > w else 0.1))          # above a Reel's own buttons and text
    style = (f"{font},{big},&H00FFFFFF,&H00FFFFFF,&H00000000,&H78000000,-1,0,0,0,100,100,0,0,1,{max(2, round(big / 14))},2,2,"
             f"{round(w * 0.065)},{round(w * 0.065)},{bottom},1")
    head = ["[Script Info]", "ScriptType: v4.00+", f"PlayResX: {w}", f"PlayResY: {h}", "WrapStyle: 2", "ScaledBorderAndShadow: yes", "",
            "[V4+ Styles]",
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
            "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
            f"Style: person,{style}", f"Style: other,{style.replace('&H00FFFFFF', '&H00FFE9B8', 1)}", "",
            "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]
    events: List[Tuple[float, float, str, str]] = []
    for cue in cues:
        who = "other" if cue.get("speaker") == "other" else "person"
        for group in groups([(re.sub(r"[{}\\\n]", "", x), s, e) for x, s, e in cue.get("words") or [] if re.sub(r"[{}\\\n]", "", x)]):
            for i, (_, s, e) in enumerate(group):
                end = group[i + 1][1] if i + 1 < len(group) else e + 0.3
                text = " ".join(f"{{\\c{LIT[who]}}}{x}{{\\r}}" if j == i else x for j, (x, _, _) in enumerate(group))
                events.append((cue["offset"] + s, cue["offset"] + end, who, text))
    events.sort(key=lambda ev: ev[0])
    lines = []
    for k, (start, end, who, text) in enumerate(events):
        if k + 1 < len(events):
            end = min(end, events[k + 1][0])
        lines.append(f"Dialogue: 0,{stamp(start)},{stamp(max(end, start + 0.05))},{who},,0,0,0,,{text}")
    return "\n".join([*head, *lines, ""]), len(lines)


# ------------------------------------------------------------------ the cut

def assemble(segments: List[Dict[str, Any]], out: Path, work: Path, size: Tuple[int, int], room: Optional[Path] = None,
             extras: Sequence[Tuple[Path, int, float]] = (), subtitles: bool = True) -> Dict[str, Any]:
    """segments: [{video: file, length: seconds kept, voice: recording or None, offset: where it starts in the shot, speaker,
    words}]; extras: (sound file, index of the shot it starts on, volume)."""
    exe, (w, h) = ffmpeg(), size
    work.mkdir(parents=True, exist_ok=True)
    parts: List[Path] = []
    starts: List[float] = []
    cues: List[Dict[str, Any]] = []
    voices: List[Tuple[Path, float]] = []
    total = 0.0
    for i, seg in enumerate(segments):
        part = work / f"part{i + 1:02d}.mp4"
        _run([exe, "-y", "-loglevel", "error", "-i", str(seg["video"]), "-t", f"{float(seg['length']):.2f}", "-an", "-vf",
              f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},fps={FPS},setsar=1",
              "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-pix_fmt", "yuv420p", str(part)])
        starts.append(total)
        if seg.get("voice"):
            at = total + float(seg.get("offset", VOICE_LEAD))
            voices.append((Path(seg["voice"]), at))
            cues.append({"speaker": seg.get("speaker") or "person", "offset": at, "words": seg.get("words") or []})
        parts.append(part)
        total += seconds(part)
    (work / "parts.txt").write_text("".join(f"file '{p.name}'\n" for p in parts), encoding="utf-8")
    _run([exe, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", "parts.txt", "-c", "copy", "video.mp4"], cwd=work)

    inputs: List[str] = []
    chains: List[str] = []
    mono = "aresample=48000,aformat=channel_layouts=mono"
    for path, at in voices:
        chains.append(f"[{len(chains)}:a]{mono},adelay={int(at * 1000)}:all=1[a{len(chains)}]")
        inputs += ["-i", str(path)]
    if room is not None and room.is_file():
        chains.append(f"[{len(chains)}:a]{mono},atrim=0:{total:.2f},volume=0.22[a{len(chains)}]")
        inputs += ["-stream_loop", "-1", "-i", str(room)]
    for path, index, volume in extras:
        if path.is_file() and 0 <= index < len(starts):
            chains.append(f"[{len(chains)}:a]{mono},volume={volume:.2f},adelay={int(starts[index] * 1000)}:all=1[a{len(chains)}]")
            inputs += ["-i", str(path)]
    if not chains:
        chains, inputs = ["[0:a]anull[a0]"], ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono"]
    n = len(chains)
    chains.append("".join(f"[a{k}]" for k in range(n)) + f"amix=inputs={n}:normalize=0:duration=longest,atrim=0:{total:.2f},"
                  f"apad=whole_dur={total:.2f},afade=t=out:st={max(0.0, total - 0.5):.2f}:d=0.5,loudnorm=I=-14:TP=-1.5:LRA=11[mix]")
    _run([exe, "-y", "-loglevel", "error", *inputs, "-filter_complex", ";".join(chains), "-map", "[mix]", "-ac", "1", "-ar", "48000",
          "-t", f"{total:.2f}", str(work / "sound.wav")])

    shown, picture = 0, "null"
    if subtitles and any(c["words"] for c in cues):
        fonts = work / "fonts"
        fonts.mkdir(exist_ok=True)
        if (FONTS / FONT).is_file():
            shutil.copyfile(FONTS / FONT, fonts / FONT)
        text, shown = captions(cues, size, "Inter" if (fonts / FONT).is_file() else "DejaVu Sans")
        (work / "captions.ass").write_text(text, encoding="utf-8")
        picture = "subtitles=filename=captions.ass:fontsdir=fonts"     # relative names: nothing to escape in a filter
    rate = min(MBIT, CHAT_MB * 8 / max(1.0, total) - 0.2)
    out.parent.mkdir(parents=True, exist_ok=True)
    _run([exe, "-y", "-loglevel", "error", "-i", "video.mp4", "-i", "sound.wav", "-map", "0:v:0", "-map", "1:a:0", "-vf", picture,
          "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-maxrate", f"{rate:.2f}M", "-bufsize", f"{rate * 2:.2f}M",
          "-profile:v", "high", "-level", "4.1", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
          "-t", f"{total:.2f}", "-movflags", "+faststart", "film.mp4"], cwd=work)
    (work / "film.mp4").replace(out)                       # whole, or not there at all
    for p in parts + [work / "video.mp4", work / "sound.wav"]:
        p.unlink(missing_ok=True)
    return {"file": str(out), "seconds": round(total, 2), "shots": len(parts), "captions": shown, "starts": [round(s, 2) for s in starts]}
