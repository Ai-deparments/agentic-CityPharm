"""Files the platform makes itself, and the ones a front may send from this server's disk: the placeholder a demo
image generation hands back, so the whole way of a generated picture (approval, the agent's answer, the file in
Telegram) can be tried before an image service is paid for; the files a connector made for a person (keep_file: a
picture an image service sent back as bytes, not as a link); and the video studio's finished files (studio_kind:
<company>/video/out, docs/video.md). A front sends a local file only from DEMO_DIR, FILES_DIR (is_sendable) or the
studio's folder: no answer can make it send another file. The client apps' API hands a made file out only by its
reference (file_ref / made_file), behind the front's key. What a file is, is read from its first bytes (sniff), never
from its name.

Plain PNG writing (zlib + struct), no imaging library.
"""

from __future__ import annotations

import os
import re
import secrets
import shutil
import struct
import tempfile
import time
import zlib
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

DEMO_DIR = Path(tempfile.gettempdir()) / "agentco-demo-media"
FILES_DIR = Path(tempfile.gettempdir()) / "agentco-files"
FILE_DAYS = 2                                   # a made file is kept this long: making the next one removes older ones
FILE_NAME = re.compile(r"[^\w.\- ()]+")       # what a made file's name may hold (letters of any alphabet)
FILE_REF = re.compile(r"[A-Za-z0-9_-]{20,40}/[\w.\- ()]{1,120}")   # <folder>/<name>, as file_ref gives it

FONT: Dict[str, Tuple[str, ...]] = {        # 5×7 capitals for the labels used here
    "D": ("11110", "10001", "10001", "10001", "10001", "10001", "11110"),
    "E": ("11111", "10000", "10000", "11110", "10000", "10000", "11111"),
    "M": ("10001", "11011", "10101", "10101", "10001", "10001", "10001"),
    "O": ("01110", "10001", "10001", "10001", "10001", "10001", "01110"),
    "I": ("11111", "00100", "00100", "00100", "00100", "00100", "11111"),
    "A": ("01110", "10001", "10001", "11111", "10001", "10001", "10001"),
    "G": ("01110", "10001", "10000", "10111", "10001", "10001", "01111"),
    "R": ("11110", "10001", "10001", "11110", "10100", "10010", "10001"),
    "S": ("01111", "10000", "10000", "01110", "00001", "00001", "11110"),
    "N": ("10001", "11001", "10101", "10011", "10001", "10001", "10001"),
    "V": ("10001", "10001", "10001", "10001", "10001", "01010", "00100"),
    " ": ("00000",) * 7,
}


def _spans(text: str, scale: int, left: int) -> List[List[Tuple[int, int]]]:
    """For each of the 7·scale pixel rows of `text`: the x ranges to paint."""
    rows: List[List[Tuple[int, int]]] = []
    for line in range(7):
        spans, x = [], left
        for ch in text:
            for col, bit in enumerate(FONT.get(ch, FONT[" "])[line]):
                if bit == "1":
                    spans.append((x + col * scale, x + (col + 1) * scale))
            x += 6 * scale
        rows += [spans] * scale
    return rows


def _png(width: int, height: int, rows: List[bytes]) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + r for r in rows)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def placeholder(label: str = "DEMO IMAGE", width: int = 1080, height: int = 1080) -> bytes:
    """A warm gradient with DEMO and a smaller label in white, as PNG bytes."""
    top, bottom = (245, 158, 11), (124, 45, 18)
    big, small = 24, 8
    big_w, small_w = (len("DEMO") * 6 - 1) * big, (len(label) * 6 - 1) * small
    big_top = (height - 7 * big - 40 - 7 * small) // 2
    small_top = big_top + 7 * big + 40
    paint = {big_top + i: s for i, s in enumerate(_spans("DEMO", big, (width - big_w) // 2))}
    paint.update({small_top + i: s for i, s in enumerate(_spans(label, small, (width - small_w) // 2))})
    rows = []
    for y in range(height):
        t = y / max(1, height - 1)
        color = bytes(int(a + (b - a) * t) for a, b in zip(top, bottom))
        row = bytearray(color * width)
        for x0, x1 in paint.get(y, ()):
            row[3 * x0:3 * x1] = b"\xff" * (3 * (x1 - x0))
        rows.append(bytes(row))
    return _png(width, height, rows)


def demo_image(label: str = "DEMO IMAGE") -> str:
    """The path of the placeholder picture (made once and kept in DEMO_DIR)."""
    DEMO_DIR.mkdir(parents=True, exist_ok=True)
    path = DEMO_DIR / f"{label.lower().replace(' ', '-')}.png"
    if not path.exists():
        part = path.with_suffix(".part")
        part.write_bytes(placeholder(label))
        part.replace(path)
    return str(path)


def is_demo_file(path: str) -> bool:
    """Only placeholders the platform made itself may be sent from this server's disk."""
    try:
        p = Path(path).resolve()
        return p.is_file() and DEMO_DIR.resolve() in p.parents
    except (OSError, ValueError):
        return False


def keep_file(name: str, data: bytes) -> str:
    """A file a connector made for a person (a picture an image service sent back as bytes), kept in a folder of its
    own in FILES_DIR (only this user may open it; the folder's name is random and long, so it is its reference) for the
    front to send with the answer: the engine takes a tool's `file` only from here. Its name keeps letters of any
    alphabet; folders older than FILE_DAYS go first. Returns its path."""
    FILES_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    cutoff = time.time() - FILE_DAYS * 86400
    for old in FILES_DIR.iterdir():
        try:
            if old.is_dir() and old.stat().st_mtime < cutoff:
                shutil.rmtree(old, ignore_errors=True)
        except OSError:
            continue
    safe = FILE_NAME.sub("_", Path(str(name or "")).name).strip(" ._")[:120] or "file"
    folder = FILES_DIR / secrets.token_urlsafe(24)
    folder.mkdir(mode=0o700)
    path = folder / safe
    part = folder / (safe + ".part")
    part.write_bytes(data)
    part.replace(path)
    return str(path)


def is_made_file(path: Any) -> bool:
    """A file keep_file made (and that is still there): a real file straight inside one of FILES_DIR's folders."""
    try:
        given = Path(str(path))
        if given.is_symlink() or not given.is_file():
            return False
        return given.resolve().parent.parent == FILES_DIR.resolve()
    except (OSError, ValueError):
        return False


def is_sendable(path: Any) -> bool:
    """The only files a front may send from this server's disk: the platform's placeholders and the files it made."""
    return is_demo_file(str(path)) or is_made_file(path)


def file_ref(path: Any) -> Optional[str]:
    """How the client apps' API names a file a front may send (never by the server's path): "<folder>/<name>" for a
    made file, "demo/<name>" for the platform's placeholder. None for any other path."""
    try:
        p = Path(str(path)).resolve()
    except (OSError, ValueError):
        return None
    if is_made_file(path):
        ref = f"{p.parent.name}/{p.name}"
        return ref if FILE_REF.fullmatch(ref) else None
    if is_demo_file(str(path)) and p.parent == DEMO_DIR.resolve() and FILE_NAME.sub("", p.name) == p.name:
        return f"demo/{p.name}"
    return None


def made_file(ref: Any) -> Optional[Path]:
    """The file a reference (file_ref) names, or None: a wrong shape, `..`, another folder, gone, not one the platform
    made."""
    if not isinstance(ref, str) or ".." in ref or "\\" in ref:
        return None
    if ref.startswith("demo/"):
        path = DEMO_DIR / ref[5:]
    elif FILE_REF.fullmatch(ref):
        path = FILES_DIR / ref
    else:
        return None
    return path if file_ref(path) == ref else None


# The video studio's finished files (docs/video.md): only these, only straight inside the company's video/out folder.
STUDIO_KINDS = {".mp4": "video", ".mov": "video", ".m4v": "video", ".webm": "video",
                ".ogg": "voice", ".oga": "voice", ".mp3": "voice",
                ".jpg": "photo", ".jpeg": "photo", ".png": "photo", ".webp": "photo"}


def studio_kind(path: object, company_dir: Optional[object]) -> Optional[str]:
    """"video", "voice" or "photo" when `path` is a file the video studio made for this company: a real file (not a
    link) straight inside <company>/video/out, of a kind a chat can show. None for anything else, whatever an answer
    names: another folder, a link out of it, a sub-folder, the company's .env, another company's videos."""
    if not isinstance(path, str) or not path or company_dir is None:
        return None
    try:
        out = (Path(str(company_dir)) / "video" / "out").resolve()
        given = Path(path)
        if given.is_symlink() or not given.is_file():
            return None
        real = given.resolve()
        if real.parent != out or given.absolute().parent.resolve() != out:
            return None
        return STUDIO_KINDS.get(real.suffix.lower())
    except (OSError, ValueError):
        return None


def sniff(data: bytes) -> Optional[Tuple[str, str]]:
    """(kind, suffix) of a file from its first bytes: ("video", ".mp4" | ".mov" | ".webm") or ("photo", ".jpg" |
    ".png" | ".webp"); None for anything else (a page, a document, a program)."""
    head = bytes(data[:16])
    if len(head) >= 12 and head[4:8] == b"ftyp":
        return ("video", ".mov") if head[8:10] == b"qt" else ("video", ".mp4")
    if head[:4] == b"\x1a\x45\xdf\xa3":
        return "video", ".webm"
    if head[:3] == b"\xff\xd8\xff":
        return "photo", ".jpg"
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return "photo", ".png"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "photo", ".webp"
    return None


MIME = {".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".mp4": "video/mp4", ".mov": "video/quicktime",
        ".webm": "video/webm"}


def video_shape(path: str) -> Optional[Dict[str, object]]:
    """{width, height, seconds, thumb}: what a chat shows of a video before it is downloaded (its shape, length and a
    small JPEG frame, at most 320 px a side), measured here with ffprobe and ffmpeg; None when they cannot read it.
    `thumb` may be None."""
    import json
    import subprocess
    from ..audio import ffmpeg
    exe = ffmpeg()
    if not exe:
        return None
    folder, name = os.path.split(exe)
    probe = os.path.join(folder, name.replace("ffmpeg", "ffprobe")) if folder else name.replace("ffmpeg", "ffprobe")
    try:
        done = subprocess.run([probe, "-v", "error", "-select_streams", "v:0", "-show_entries",
                               "stream=width,height:format=duration", "-of", "json", path],
                              capture_output=True, text=True, timeout=60)
        data = json.loads(done.stdout or "{}")
        stream = (data.get("streams") or [{}])[0]
        width, height = int(stream.get("width") or 0), int(stream.get("height") or 0)
        seconds = float((data.get("format") or {}).get("duration") or 0)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    if not width or not height:
        return None
    thumb: Optional[bytes] = None
    try:
        frame = subprocess.run([exe, "-v", "error", "-ss", f"{min(1.0, seconds / 2):.2f}", "-i", path, "-frames:v", "1",
                                "-vf", "scale=320:320:force_original_aspect_ratio=decrease", "-q:v", "5",
                                "-f", "image2", "-c:v", "mjpeg", "-"], capture_output=True, timeout=60)
        if frame.returncode == 0 and frame.stdout[:2] == b"\xff\xd8" and len(frame.stdout) < 200 * 1024:
            thumb = frame.stdout
    except (OSError, subprocess.SubprocessError):
        thumb = None
    return {"width": width, "height": height, "seconds": seconds, "thumb": thumb}
