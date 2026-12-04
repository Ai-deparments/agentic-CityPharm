"""Who speaks in a talking video: a photo as it is, the best frame of a video someone sent, and their clothes or background
changed without touching the face, so videos are not always in the same clothes. Through OpenRouter, asked not to keep them.
"""

from __future__ import annotations

import base64
import os
import re
import tempfile
from pathlib import Path
from typing import List, Optional, Tuple

import httpx

from .common import StudioError, chat_text, edit_image, probe, run_ffmpeg

IMAGE_MODEL = "google/gemini-3.1-flash-image"
PICK_MODEL = "google/gemini-3.8-flash"
USD_EDIT = 0.04
PICK = ("These frames are from a video of a person talking to the camera, mixed with B-roll. Pick the single best frame to use as a "
        "reference photo of that person: the main speaker alone, face clearly visible and facing the camera, sharp, mouth closed or "
        "neutral, no B-roll, no collage, minimal text overlays. Answer with the frame number, then the word TEXT if that frame has any "
        'on-screen text, captions or logos overlaid, otherwise CLEAN. Example: "3 TEXT".')
REMOVE = "remove every on-screen text, caption, subtitle and logo overlay and restore what is behind them; change nothing else"


def frame_from_video(video: Path) -> Tuple[bytes, bool, float]:
    """(a frame as JPEG, whether it has text on it, what choosing cost). Eight frames, and a model chooses: the sharpest
    frame is not the one with a face. If it cannot choose, the first."""
    seconds = probe(str(video))["seconds"] or 1.0
    frames: List[bytes] = []
    previews: List[bytes] = []
    with tempfile.TemporaryDirectory(prefix="agentco-video-") as folder:
        for i in range(8):
            full, small = os.path.join(folder, f"f{i}.jpg"), os.path.join(folder, f"s{i}.jpg")
            try:
                run_ffmpeg(["-ss", f"{seconds * (0.08 + 0.12 * i):.2f}", "-i", str(video), "-frames:v", "1", "-q:v", "2", full])
                run_ffmpeg(["-i", full, "-vf", "scale=320:-2", "-q:v", "5", small])
                frames.append(Path(full).read_bytes())
                previews.append(Path(small).read_bytes())
            except (StudioError, OSError):
                continue
    if not frames:
        raise StudioError("no frame could be taken from this video")
    content: List[dict] = []
    for i, preview in enumerate(previews):
        content.append({"type": "text", "text": f"Frame {i}:"})
        content.append({"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(preview).decode("ascii")}})
    content.append({"type": "text", "text": PICK})
    try:
        answer, usd = chat_text(os.environ.get("VIDEO_VISION_MODEL") or PICK_MODEL, [{"role": "user", "content": content}])
    except (StudioError, httpx.HTTPError, ValueError):
        return frames[0], False, 0.0
    found = re.search(r"\d+", answer)
    index = int(found.group(0)) if found else 0
    return frames[index if 0 <= index < len(frames) else 0], bool(re.search(r"TEXT", answer, re.I)), usd


def change(image: bytes, content_type: str, instruction: str) -> Tuple[bytes, float]:
    """Clothes, background or place changed: the face, age and body stay. (a PNG, what it cost)"""
    words = (f'Edit this photo as requested: "{instruction[:300]}". Keep the person\'s face, identity, age, skin, hairstyle, facial hair and '
             "body shape exactly the same. Keep a natural front-facing pose suitable for a talking video, mouth closed. Photorealistic, "
             "vertical 9:16, no text.")
    return edit_image(os.environ.get("VIDEO_EDIT_MODEL") or IMAGE_MODEL, image, content_type, words)


def clean(image: bytes, content_type: str) -> Tuple[bytes, float]:
    """Captions and logos off a frame: a video model would draw them again."""
    return change(image, content_type, REMOVE)


def tidy_name(name: Optional[str]) -> str:
    """A presenter's name as a file's: letters, digits, spaces, dashes; never a path."""
    return re.sub(r"\s+", " ", re.sub(r"[^\w '-]", "", str(name or ""), flags=re.UNICODE)).strip(" .'-")[:40]
