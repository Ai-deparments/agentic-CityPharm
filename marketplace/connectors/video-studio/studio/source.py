"""A long video: from a link (YouTube, Instagram, Google Drive and whatever else yt-dlp knows, or a public https link to the
file itself), or a file on the server, or several of these joined into one. Written down word by word with each word's time.

Links through yt-dlp are the owner's decision (2026-11-02): a person's link to a video they named, nothing logged in to,
no cookies. A link comes through an agent, so it is checked in code: https, a public address, yt-dlp's catch-all extractor
off (it would fetch any address), and a fetched file's first bytes must be a video's (an HLS list named .mp4 could make
ffmpeg read this server's files). A part named exactly ("14 to 17 minutes") is all that is fetched.

Words: ElevenLabs Scribe through OpenRouter, about $0.22 an hour; each word's time is what puts a subtitle on screen the
moment it is said. Long audio goes in pieces of about 8 minutes, cut at a pause.
"""

from __future__ import annotations

import base64
import importlib.util
import ipaddress
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urljoin, urlsplit

import httpx

from agentco.audio import ffmpeg as ffmpeg_program

from .common import StudioError, env_number, openrouter, cost_of, probe, run_ffmpeg, said, silences

MAX_SECONDS = 3 * 3600                 # longer costs too much disk and writing down
USD_PER_HOUR = 0.22
CHUNK_SECONDS = 480
PARALLEL = 3
SITES = re.compile(r"(^|\.)(youtube\.com|youtube-nocookie\.com|youtu\.be|instagram\.com|tiktok\.com|facebook\.com|fb\.watch|vimeo\.com|"
                   r"drive\.google\.com|docs\.google\.com|x\.com|twitter\.com|t\.me|rutube\.ru|vk\.com|dzen\.ru)$", re.I)
# Up to 1920 on the long side: a tall video's 1080p is 1920 high, and 720p would come out soft. H.264 over https first: a named
# part of YouTube's VP9 over HLS came with no picture.
FORMAT = ("bv*[height<=?1920][width<=?1920][ext=mp4][vcodec^=avc1][protocol^=http]+ba[ext=m4a]/"
          "bv*[height<=?1920][width<=?1920][ext=mp4]+ba[ext=m4a]/b[height<=?1920][width<=?1920]/b")
SECTION_PAD = 8                        # around a part: so a sentence at its edge is taken whole


def check_link(url: str) -> None:
    """Refuses what is not a public https link: said in words the agent can pass on."""
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname:
        raise StudioError("the link must be https://")
    if parts.username or parts.password:
        raise StudioError("the link must not carry a user name or password")
    try:
        found = socket.getaddrinfo(parts.hostname, parts.port or 443, type=socket.SOCK_STREAM)
    except OSError:
        raise StudioError(f"{parts.hostname} was not found") from None
    for entry in found:
        address = ipaddress.ip_address(str(entry[4][0]).split("%")[0])
        if not address.is_global:
            raise StudioError("the link leads to a private address: only public addresses are fetched")


def is_site(url: str) -> bool:
    return bool(SITES.search(urlsplit(url).hostname or ""))


def is_video(path: Path) -> bool:
    """MP4 and MOV, or WebM and MKV: by the file's first bytes, whatever it is called."""
    with path.open("rb") as f:
        head = f.read(12)
    return head[4:8] == b"ftyp" or head[:4] == b"\x1a\x45\xdf\xa3"


def fetch(url: str, target: Path) -> None:
    """A public https link to the file itself."""
    limit = int(env_number("VIDEO_MAX_SOURCE_MB", 4096)) * 1024 * 1024
    for _ in range(6):
        check_link(url)
        try:
            with httpx.stream("GET", url, timeout=120, follow_redirects=False) as r:
                if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
                    url = urljoin(url, r.headers["location"])
                    continue
                if r.status_code >= 400:
                    raise StudioError(f"the file could not be fetched ({r.status_code})")
                size = 0
                with target.open("wb") as f:
                    for chunk in r.iter_bytes():
                        size += len(chunk)
                        if size > limit:
                            raise StudioError(f"the file is larger than {limit // (1024 * 1024)} MB (VIDEO_MAX_SOURCE_MB)")
                        f.write(chunk)
        except httpx.HTTPError as exc:
            raise StudioError(f"the file could not be fetched ({type(exc).__name__})") from None
        if not is_video(target):
            target.unlink(missing_ok=True)
            raise StudioError("this link does not give a video file (it may be a web page)")
        return
    raise StudioError("the link redirects too many times")


def check_video(path: Path) -> Dict[str, Any]:
    """The file's length and picture; refused when it is not a video or longer than the limit."""
    if not is_video(path):
        raise StudioError(f"{path.name} is not a video file (MP4, MOV, WebM or MKV)")
    seen = probe(str(path))
    if not seen["width"] or not seen["seconds"]:
        raise StudioError(f"{path.name} has no video in it")
    if seen["seconds"] > MAX_SECONDS:
        raise StudioError(f"{path.name} is longer than 3 hours")
    return seen


# ------------------------------------------------------------------ yt-dlp

YTDLP_OFF = ("downloading videos from YouTube, Instagram, TikTok and other sites is off for this company: VIDEO_YTDLP=on in .env "
             "switches it on (those sites' terms forbid automated downloading: the company's own choice). Until then: send the video "
             "as a file, give a link to the file itself, or put it in video/sources on the server")


def ytdlp_on() -> bool:
    """The company's own switch (VIDEO_YTDLP=on), the same as watch_video's: off by default."""
    return str(os.environ.get("VIDEO_YTDLP") or "").strip().lower() in ("1", "on", "true", "yes")


def _ytdlp() -> List[str]:
    if not ytdlp_on():
        raise StudioError(YTDLP_OFF)
    wanted = os.environ.get("VIDEO_YTDLP_PROGRAM")
    if wanted:
        return [wanted]
    if importlib.util.find_spec("yt_dlp") is not None:           # the platform's own (pyproject): an old one breaks on YouTube
        return [sys.executable, "-m", "yt_dlp"]
    found = shutil.which("yt-dlp")
    if not found:
        raise StudioError("yt-dlp is not installed on this server: ./install.sh --no-setup puts it in")
    return [found]


def _ytdlp_common() -> List[str]:
    args = [*_ytdlp(), "--no-config", "--no-playlist", "--no-progress", "--no-warnings", "--no-cache-dir", "--ies", "default,-generic",
            "--socket-timeout", "30", "--retries", "3"]
    for name in ("deno", "node", "bun"):                          # YouTube's checks need a JavaScript program to answer
        program = shutil.which(name)
        if program:
            args += ["--js-runtimes", f"{name}:{program}"]
            break
    exe = ffmpeg_program()
    return args + (["--ffmpeg-location", exe] if exe else []) + _cookies()


def _cookies() -> List[str]:
    """The company's own cookies file (VIDEO_YTDLP_COOKIES, a name inside its folder), as watch_video takes it. Nothing here signs in."""
    name = str(os.environ.get("VIDEO_YTDLP_COOKIES") or "").strip()
    if not name:
        return []
    folder = Path(os.environ.get("COMPANY_DIR") or ".").resolve()
    path = (folder / name).resolve()
    if folder not in path.parents or not path.is_file():
        raise StudioError("VIDEO_YTDLP_COOKIES must name a cookies file inside the company's folder")
    return ["--cookies", str(path)]


def _ytdlp_error(stderr: Any) -> str:
    lines = str(stderr or "").splitlines()
    return next((line.replace("ERROR:", "").strip() for line in lines if "ERROR" in line), "yt-dlp failed")[:300]


def _info(data: Dict[str, Any], url: str) -> Dict[str, Any]:
    day = str(data.get("upload_date") or "")
    return {"url": str(data.get("webpage_url") or url), "title": str(data.get("title") or "video"),
            "channel": str(data.get("channel") or data.get("uploader") or ""),
            "uploaded": f"{day[:4]}-{day[4:6]}-{day[6:]}" if re.fullmatch(r"\d{8}", day) else "", "total": float(data.get("duration") or 0)}


def probe_link(url: str) -> Dict[str, Any]:
    """Without fetching it: its name, channel, date and length, to check a part and tell the price."""
    check_link(url)
    try:
        done = subprocess.run([*_ytdlp_common(), "--skip-download", "--dump-single-json", "--", url], capture_output=True, text=True, timeout=180)
    except subprocess.TimeoutExpired:
        raise StudioError("the link could not be opened in 3 minutes") from None
    if done.returncode != 0:
        raise StudioError(f"the link could not be opened: {_ytdlp_error(done.stderr)}")
    try:
        return _info(json.loads(done.stdout), url)
    except ValueError:
        raise StudioError("the link could not be opened: its answer could not be read") from None


def download_link(url: str, folder: Path, section: Optional[Tuple[float, float]] = None) -> Dict[str, Any]:
    """Up to 1080p into `folder` as source.mp4: the whole video, or only `section` (seconds of the original video). The
    file's time plus `offset` is the original's. {path, seconds, offset, url, title, channel, uploaded, total}"""
    check_link(url)
    limit = int(env_number("VIDEO_MAX_SOURCE_MB", 4096))
    args = [*_ytdlp_common(), "-f", FORMAT, "--merge-output-format", "mp4", "--match-filter", f"duration <? {MAX_SECONDS}",
            "--max-filesize", f"{limit}M", "--write-info-json", "-o", str(folder / "source.%(ext)s")]
    if section:
        args += ["--download-sections", f"*{section[0]:.2f}-{section[1]:.2f}"]
    try:
        done = subprocess.run([*args, "--", url], capture_output=True, text=True, timeout=3600)
    except subprocess.TimeoutExpired:
        raise StudioError("the video could not be fetched in an hour") from None
    if done.returncode != 0:
        raise StudioError(f"the video could not be fetched: {_ytdlp_error(done.stderr)}")
    video = next((p for p in sorted(folder.glob("source.*")) if p.suffix != ".part" and p.is_file() and is_video(p)), None)    # not always mp4: a site may have only one format
    if video is None:
        raise StudioError("the video could not be fetched (longer than 3 hours, too large, or no format here)")
    about: Dict[str, Any] = {}
    for found in folder.glob("*.info.json"):
        try:
            about = json.loads(found.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            about = {}
        found.unlink(missing_ok=True)
    seen = check_video(video)
    info = _info(about, url)
    return {**info, "total": info["total"] or seen["seconds"], "path": str(video), "seconds": seen["seconds"], "offset": section[0] if section else 0.0}


# ------------------------------------------------------------------ several parts into one

def _canvas(seen: List[Dict[str, Any]]) -> Tuple[int, int]:
    """The joined picture: the widest part's shape, as tall as the tallest, at most 1920 on its long side."""
    widest = max(seen, key=lambda part: part["width"] / part["height"])
    height = max(part["height"] for part in seen)
    width = round(height * widest["width"] / widest["height"])
    if max(width, height) > 1920:
        width, height = round(width * 1920 / max(width, height)), round(height * 1920 / max(width, height))
    return max(2, width // 2 * 2), max(2, height // 2 * 2)


def part_areas(paths: List[Path]) -> List[Dict[str, float]]:
    """Where each part's real picture is in the joined video, and when: what is around a narrower one is only its blurred self, and a crop stays out of it."""
    seen = [check_video(p) for p in paths]
    width, height = _canvas(seen)
    out: List[Dict[str, float]] = []
    at = 0.0
    for part in seen:
        scale = min(width / part["width"], height / part["height"])
        w, h = max(2, int(part["width"] * scale) // 2 * 2), max(2, int(part["height"] * scale) // 2 * 2)
        out.append({"from": round(at, 3), "to": round(at + part["seconds"], 3), "x": (width - w) // 2, "y": (height - h) // 2, "w": w, "h": h})
        at += part["seconds"]
    return out


def join_parts(paths: List[Path], target: Path) -> float:
    """Parts sent one by one become one video, 30 fps, its sound level untouched. The picture has the shape of the widest part, as tall as the
    tallest (at most 1920 on its long side): a crop to a tall format then fills the frame with a wide part and with a tall one alike. A narrower
    part shows whole on itself blurred dark; a part with no sound gets silence, so the rest stays in time. Returns its length."""
    if len(paths) < 2:
        raise StudioError("joining takes at least two parts")
    seen = [check_video(p) for p in paths]
    if sum(s["seconds"] for s in seen) > MAX_SECONDS:
        raise StudioError("together these are longer than 3 hours")
    width, height = _canvas(seen)
    inputs: List[str] = []
    graph: List[str] = []
    labels: List[str] = []
    for i, path in enumerate(paths):
        inputs += ["-i", str(path.resolve())]
        if abs(seen[i]["width"] * height - seen[i]["height"] * width) <= 0.02 * seen[i]["height"] * width:     # the same shape
            graph.append(f"[{i}:v]scale={width}:{height},fps=30,setsar=1,format=yuv420p[v{i}]")
        else:
            graph.append(f"[{i}:v]split[b{i}][f{i}];[b{i}]scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},boxblur=30:2,eq=brightness=-0.32:saturation=0.7[g{i}];"
                         f"[f{i}]scale={width}:{height}:force_original_aspect_ratio=decrease:force_divisible_by=2[c{i}];[g{i}][c{i}]overlay=(W-w)/2:(H-h)/2,fps=30,setsar=1,format=yuv420p[v{i}]")
        if has_sound(path):
            graph.append(f"[{i}:a]aresample=48000,aformat=sample_rates=48000:channel_layouts=stereo[a{i}]")
        else:
            graph.append(f"anullsrc=r=48000:cl=stereo,atrim=duration={seen[i]['seconds']:.3f}[a{i}]")
        labels.append(f"[v{i}][a{i}]")
    graph.append(f"{''.join(labels)}concat=n={len(paths)}:v=1:a=1[v][a]")
    run_ffmpeg([*inputs, "-filter_complex", ";".join(graph), "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(target)], timeout=3 * 3600)
    return probe(str(target))["seconds"]


def mixed_shapes(paths: List[Path]) -> bool:
    """Whether parts have different shapes: a narrower one is then only a part of the joined picture."""
    shapes = [check_video(p) for p in paths]
    return len({round(part["width"] / part["height"], 1) for part in shapes}) > 1


def has_sound(path: Path) -> bool:
    from .common import streams_of
    return "audio" in streams_of(str(path))


def _spoken(words: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """What is said, without what the speech model only heard: "[background noise]", "(music)". They are never words on a screen."""
    out: List[Dict[str, Any]] = []
    inside = False
    for word in words:
        text = word["text"]
        if inside or text[:1] in "[(":
            inside = text[-1:] not in "])" and not text.rstrip(".,!?").endswith(("]", ")"))
            continue
        out.append(word)
    return out


def _words_of(path: str, offset: float, language: str) -> Tuple[List[Dict[str, Any]], float]:
    with open(path, "rb") as f:
        audio = base64.b64encode(f.read()).decode("ascii")
    body = {"model": os.environ.get("VIDEO_STT_MODEL") or "elevenlabs/scribe-v2", "response_format": "verbose_json",
            "timestamp_granularities": ["word"], "language": language, "input_audio": {"data": audio, "format": "mp3"},
            "provider": {"data_collection": "deny"}}
    last = ""
    for attempt in range(1, 4):
        try:
            r = openrouter("POST", "audio/transcriptions", body, 300)
            if r.status_code < 400:
                answer = r.json()
                words = [{"text": str(w["word"]).strip(), "start": float(w["start"]) + offset, "end": float(w["end"]) + offset}
                         for w in answer.get("words") or [] if str(w.get("word") or "").strip()]
                return _spoken(words), cost_of(answer)
            last = f"{r.status_code} {said(r)}"
        except StudioError:
            raise
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            last = type(exc).__name__
        if attempt < 3:
            time.sleep(3 * attempt)
    raise StudioError(f"the video could not be written down ({last})")


def sentences_of(words: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Words into sentences: at punctuation, at a pause of 0.9 s or more, and at 40 words at the longest."""
    out: List[Dict[str, Any]] = []
    current: List[Dict[str, Any]] = []
    for i, word in enumerate(words):
        current.append(word)
        following = words[i + 1] if i + 1 < len(words) else None
        if re.search(r"[.!?…]$", word["text"]) or (following and following["start"] - word["end"] >= 0.9) or len(current) >= 40:
            out.append({"index": len(out), "text": " ".join(w["text"] for w in current), "start": current[0]["start"],
                        "end": current[-1]["end"], "words": current})
            current = []
    if current:
        out.append({"index": len(out), "text": " ".join(w["text"] for w in current), "start": current[0]["start"],
                    "end": current[-1]["end"], "words": current})
    return out


def transcribe(video: str, language: str) -> Dict[str, Any]:
    """{words, sentences, usd, seconds}. A video where nobody speaks has no words and no sentences: it can still be made into an advert."""
    from .common import streams_of
    if "audio" not in streams_of(video):
        return {"words": [], "sentences": [], "usd": 0.0, "seconds": probe(video)["seconds"]}
    with tempfile.TemporaryDirectory(prefix="agentco-video-") as folder:
        audio = os.path.join(folder, "audio.mp3")
        run_ffmpeg(["-i", video, "-vn", "-ac", "1", "-ar", "16000", "-b:a", "48k", audio])
        seconds = probe(audio)["seconds"]
        pauses = [(a + b) / 2 for a, b in silences(audio, -35, 0.4)]
        from .gemini import chosen, piece_seconds
        on_gemini = chosen()                    # a Gemini key takes so many tokens a minute: shorter pieces, one at a time
        chunk, workers = (piece_seconds(), 1) if on_gemini else (CHUNK_SECONDS, PARALLEL)
        cuts = [0.0]
        while seconds - cuts[-1] > chunk * 1.25:
            target = cuts[-1] + chunk
            near = [p for p in pauses if abs(p - target) < 60]
            cuts.append(min(near, key=lambda p: abs(p - target)) if near else target)
        cuts.append(seconds)
        chunks = [(cuts[i], cuts[i + 1], os.path.join(folder, f"c{i}.mp3")) for i in range(len(cuts) - 1)]
        for start, end, path in chunks:
            run_ffmpeg(["-ss", f"{start:.3f}", "-to", f"{end:.3f}", "-i", audio, "-c", "copy", path])
        with ThreadPoolExecutor(workers) as pool:
            results = list(pool.map(lambda c: _words_of(c[2], c[0], language), chunks))
    words = [w for found, _ in results for w in found]
    return {"words": words, "sentences": sentences_of(words), "usd": sum(usd for _, usd in results), "seconds": seconds}
