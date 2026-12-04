"""A finished video as Instagram takes it, from the public link it fetches: MP4 with moov first, no edit list, AAC at 48 kHz (Reels
3 s to 15 minutes; Story 3 to 60 s, no caption). The picture is copied, so nothing is lost. A long video's Story is a teaser: its
start, where the hook is, cut at the end of a sentence.
"""

from __future__ import annotations

from pathlib import Path
from typing import Tuple

from .common import probe, run_ffmpeg, silences

STORY_MAX_SECONDS = 59
STORY_MIN_SECONDS = 35


def prepare_video(video: Path, target: Path) -> None:
    run_ffmpeg(["-i", str(video), "-map", "0:v:0", "-map", "0:a:0?", "-c:v", "copy", "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2",
                "-use_editlist", "0", "-movflags", "+faststart", str(target)])


def story_teaser(video: Path, target: Path) -> float:
    """The video as a Story; returns its length. Short enough: the whole of it. Longer: up to the last pause between 35 and 59 s."""
    total = probe(str(video))["seconds"]
    if total <= STORY_MAX_SECONDS:
        prepare_video(video, target)
        return total
    pauses = [start for start, _ in silences(str(video), -35, 0.25) if STORY_MIN_SECONDS <= start <= STORY_MAX_SECONDS - 0.3]
    cut = min(pauses[-1] + 0.2, STORY_MAX_SECONDS) if pauses else float(STORY_MAX_SECONDS)
    run_ffmpeg(["-i", str(video), "-t", f"{cut:.2f}", "-map", "0:v:0", "-map", "0:a:0?", "-c:v", "libx264", "-preset", "medium", "-crf", "19",
                "-pix_fmt", "yuv420p", "-af", f"afade=t=out:st={max(0.0, cut - 0.4):.2f}:d=0.4", "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2",
                "-use_editlist", "0", "-movflags", "+faststart", str(target)])
    return cut
