"""Files the platform makes itself: the placeholder a demo image generation hands back, so the whole way of a
generated picture (approval, the agent's answer, the file in Telegram) can be tried before an image service is paid
for; and the files a package makes for a person to open (keep_file: a spreadsheet of a list too long for a chat, to
look through, sort and count in Excel). A front sends a local file only from DEMO_DIR or FILES_DIR (is_sendable): no
answer can make it send another file from this server's disk.

Plain PNG writing (zlib + struct), no imaging library.
"""

from __future__ import annotations

import re
import shutil
import struct
import tempfile
import time
import zlib
from pathlib import Path
from typing import Any, Dict, List, Tuple

DEMO_DIR = Path(tempfile.gettempdir()) / "hrapp-demo-media"
FILES_DIR = Path(tempfile.gettempdir()) / "hrapp-files"
FILE_DAYS = 2                                   # a made file is kept this long: making the next one removes older ones
FILE_NAME = re.compile(r"[^\w.\- ()]+")       # what a made file's name may hold (letters of any alphabet)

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
    """A file a package made for a person (an .xlsx of a whole list), kept in a folder of its own in FILES_DIR (only
    this user may open it) for the front to send with the answer: the engine takes a tool's `document` only from here.
    Its name keeps letters of any alphabet; folders older than FILE_DAYS go first. Returns its path."""
    FILES_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    cutoff = time.time() - FILE_DAYS * 86400
    for old in FILES_DIR.iterdir():
        try:
            if old.is_dir() and old.stat().st_mtime < cutoff:
                shutil.rmtree(old, ignore_errors=True)
        except OSError:
            continue
    safe = FILE_NAME.sub("_", Path(str(name or "")).name).strip(" ._")[:120] or "file"
    path = Path(tempfile.mkdtemp(dir=FILES_DIR)) / safe
    path.write_bytes(data)
    return str(path)


def is_made_file(path: Any) -> bool:
    """A file keep_file made (and that is still there)."""
    try:
        p = Path(str(path)).resolve()
        return p.is_file() and FILES_DIR.resolve() in p.parents
    except (OSError, ValueError):
        return False


def is_sendable(path: Any) -> bool:
    """The only files a front may send from this server's disk: the platform's placeholders and the files it made."""
    return is_demo_file(str(path)) or is_made_file(path)
