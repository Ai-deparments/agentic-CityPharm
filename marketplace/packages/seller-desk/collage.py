"""Several pictures as one, side by side with a number on each (the owner, 2026-11-21: «4 ta rasm bitta rasmni ichida
bo'lsin»): the seller's sign designs reach the customer as one picture they answer with a number. ffmpeg does it
(agentco.audio finds it): every picture fitted on a white square of SIDE pixels, a dark badge with its number in the
top-left corner, two in a row; a JPEG."""

from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path
from typing import List

SIDE = 768
FONTS = ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
         "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
         "C:/Windows/Fonts/arialbd.ttf")


class CollageError(RuntimeError):
    pass


def _font() -> str:
    found = next((f for f in FONTS if os.path.isfile(f)), "")
    return found.replace("\\", "/").replace(":", "\\:")


def grid(pictures: List[bytes], numbers: bool = True) -> bytes:
    """The pictures (1–4) as one JPEG: one row of two, or two rows; a number on each when `numbers`."""
    from agentco.audio import AudioError, _need
    if not 1 <= len(pictures) <= 4:
        raise CollageError("one to four pictures")
    try:
        exe = _need()
    except AudioError as exc:
        raise CollageError(str(exc)) from None
    font = _font()
    with tempfile.TemporaryDirectory(prefix="agentco-collage-") as folder:
        inputs: List[str] = []
        for i, data in enumerate(pictures):
            path = Path(folder) / f"in{i}"
            path.write_bytes(data)
            inputs += ["-i", str(path)]
        parts = []
        for i in range(len(pictures)):
            chain = (f"[{i}:v]scale={SIDE}:{SIDE}:force_original_aspect_ratio=decrease,"
                     f"pad={SIDE}:{SIDE}:(ow-iw)/2:(oh-ih)/2:color=white,setsar=1")
            if numbers:
                chain += (f",drawtext=text='{i + 1}':x=22:y=18:fontsize=64:fontcolor=white:box=1:boxcolor=black@0.72:"
                          f"boxborderw=16" + (f":fontfile='{font}'" if font else ""))
            parts.append(chain + f"[v{i}]")
        n = len(pictures)
        if n == 1:
            parts.append("[v0]null[out]")
        elif n == 2:
            parts.append("[v0][v1]hstack=inputs=2[out]")
        else:
            if n == 3:                                         # the fourth place stays white
                parts.append(f"color=white:s={SIDE}x{SIDE}:d=1[v3]")
            parts.append("[v0][v1][v2][v3]xstack=inputs=4:layout=0_0|w0_0|0_h0|w0_h0[out]")
        out = Path(folder) / "out.jpg"
        cmd = [exe, "-hide_banner", "-loglevel", "error", "-y", *inputs, "-filter_complex", ";".join(parts),
               "-map", "[out]", "-frames:v", "1", "-q:v", "3", str(out)]
        try:
            done = subprocess.run(cmd, capture_output=True, timeout=60)
        except subprocess.TimeoutExpired:
            raise CollageError("ffmpeg took too long") from None
        if done.returncode != 0 or not out.is_file():
            raise CollageError((done.stderr or b"").decode("utf-8", "replace").strip()[-300:] or "ffmpeg failed")
        return out.read_bytes()
