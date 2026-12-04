"""A product advert: a person's photo and product photos become a person with the product in hand speaking, the product coming alive between.

- product_shot: a product's photo as a clean advertising picture. The product stays as it is, its label and words too: an image model may otherwise redraw them.
- with_products: the person and the products in one picture, the face untouched. This picture is what the video model animates.
- make: the person speaks the voice they heard (talking.py), each product's picture comes alive, and the whole is edited like any clip (presented.py): words, cards, AI videos and music.
"""

from __future__ import annotations

import math
import os
import shutil
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import advert, presented, talking
from .cards import FILES, FONTS
from .common import StudioError, edit_image, has_libass, run_ffmpeg, upload_public
from .formats import Frame
from .presenter import IMAGE_MODEL

USD_SHOT = 0.07
PRODUCT_SECONDS = 3
MOST_OF_THE_TIME = 0.30                 # the person is what is sold: the product takes at most this much of the video
MUSIC_VOLUME = 0.14                     # under a voice, about 17 dB down
DEFAULT_MUSIC = "Warm, modern, upbeat advertising music, light percussion and soft keys, steady tempo."
SHOT = ("Turn this product photo into a beautiful advertising picture. Keep the product exactly as it is: the same shape, proportions, colours, label, logo and every word on "
        "it. Only the background, the light and the composition change: {wish}, soft flattering light, a soft shadow, sharp focus on the product, which fills most of the frame. "
        "Photorealistic. No people, no hands, and no text, price or logo that is not already on the product.")
WITH = ("The first image is a person. The other images are products. Make one photorealistic picture of this person holding or showing the products naturally at chest height, "
        "looking at the camera in a natural front-facing pose for a talking video, mouth closed, with the products clearly visible and not covering the face or mouth. Keep the "
        "person's face, identity, age, skin, hairstyle, facial hair and body shape exactly the same. Keep each product exactly as it is: the same shape, proportions, colours, label, "
        "logo and every word on it. Take only the products themselves from their images, not what stands around them, and nothing else is in the person's hands. {wish} Framing that fills the whole frame, soft flattering light. No other people, and no text that is not already on the products.")
MOTION = ("A slow, smooth cinematic camera move around this product with soft light gliding across it. Keep the product exactly as it is: the same shape, colours, label and every "
          "word on it. Photorealistic, sharp focus. No people, no hands, no text added.")


def product_shot(image: bytes, content_type: str, wish: str, ratio: str = "9:16") -> Tuple[bytes, float]:
    """A product's photo as an advertising picture: (a PNG, what it cost)."""
    words = SHOT.format(wish=wish[:300] or "a clean, premium setting that suits the product")
    return edit_image(os.environ.get("VIDEO_EDIT_MODEL") or IMAGE_MODEL, image, content_type, words, ratio)


def with_products(person: bytes, content_type: str, products: List[Tuple[bytes, str]], wish: str, ratio: str = "9:16") -> Tuple[bytes, float]:
    """The person with the products in hand: (a PNG, what it cost)."""
    words = WITH.format(wish=f"Also: {wish[:300]}." if wish else "")
    return edit_image(os.environ.get("VIDEO_EDIT_MODEL") or IMAGE_MODEL, person, content_type, words, ratio, products)


def cut_times(seconds: float, count: int) -> List[float]:
    """When each product is shown: spread over the video, never in its first seconds or last, and only as many as leave the person most of the time."""
    fits = min(count, math.floor(seconds * MOST_OF_THE_TIME / PRODUCT_SECONDS))
    times = [max(2.0, seconds * (i + 1) / (fits + 1) - PRODUCT_SECONDS / 2) for i in range(fits)]
    return [round(t, 2) for t in times if t + PRODUCT_SECONDS <= seconds - 1.5]


def assemble(clips: List[bytes], reel: Dict[str, Any], text: str, target: Path, frame: Frame, shots: List[Tuple[float, bytes]], music: Optional[bytes]) -> None:
    """The person's clips, the products over them with the voice going on, the subtitles, the voice with the music under it."""
    with tempfile.TemporaryDirectory(prefix="agentco-reel-") as folder:
        names: List[str] = []
        for i, data in enumerate(clips):
            names.append(f"clip{i}.mp4")
            Path(folder, names[i]).write_bytes(data)
        Path(folder, "voice.wav").write_bytes(talking._wav(reel["pcm"]))
        fill = f"scale={frame.w}:{frame.h}:force_original_aspect_ratio=increase:flags=lanczos,crop={frame.w}:{frame.h},fps=30,setsar=1"
        inputs = [x for name in names for x in ("-i", name)]
        graph = [f"[{i}:v]trim=duration={end - start:.3f},setpts=PTS-STARTPTS,{fill}[v{i}]" for i, (start, end) in enumerate(reel["clips"])]
        graph.append("".join(f"[v{i}]" for i in range(len(names))) + f"concat=n={len(names)}:v=1:a=0[s0]")
        last = "s0"
        for i, (at, data) in enumerate(shots):
            k = inputs.count("-i")
            Path(folder, f"shot{i}.mp4").write_bytes(data)
            inputs += ["-i", f"shot{i}.mp4"]
            graph.append(f"[{k}:v]trim=duration={PRODUCT_SECONDS},setpts=PTS-STARTPTS+{at:.3f}/TB,{fill}[p{i}]")
            graph.append(f"[{last}][p{i}]overlay=0:0:eof_action=pass[o{i}]")
            last = f"o{i}"
        if has_libass():
            os.mkdir(os.path.join(folder, "fonts"))
            shutil.copy(FONTS / FILES["Inter Bold"], os.path.join(folder, "fonts", FILES["Inter Bold"]))
            Path(folder, "captions.ass").write_text(talking.captions_ass(talking.caption_times(reel["pcm"], reel["seconds"], text), frame), encoding="utf-8")
            graph.append(f"[{last}]subtitles=filename=captions.ass:fontsdir=fonts[words]")
            last = "words"
        voice = inputs.count("-i")
        inputs += ["-i", "voice.wav"]
        level = "loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000,aformat=sample_rates=48000:channel_layouts=stereo"
        if music:
            k = inputs.count("-i")
            Path(folder, "music.mp3").write_bytes(music)
            inputs += ["-stream_loop", "-1", "-i", "music.mp3"]
            graph.append(f"[{k}:a]atrim=duration={reel['seconds']:.3f},afade=t=in:d=0.3,afade=t=out:st={max(0.0, reel['seconds'] - 1.2):.3f}:d=1.2,volume={MUSIC_VOLUME}[under]")
            graph.append(f"[{voice}:a][under]amix=inputs=2:normalize=0:duration=first,{level}[a]")
        else:
            graph.append(f"[{voice}:a]{level}[a]")
        run_ffmpeg([*inputs, "-filter_complex", ";".join(graph), "-map", f"[{last}]", "-map", "[a]", "-t", f"{reel['seconds']:.3f}", "-c:v", "libx264", "-preset", "medium", "-crf", "20",
                    "-maxrate", "5M", "-bufsize", "10M", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", "reel.mp4"], cwd=folder, timeout=900)
        shutil.move(os.path.join(folder, "reel.mp4"), target)


def make(reel: Dict[str, Any], script: str, photo: Path, scene: Optional[str], resolution: str, target: Path, frame: Frame, products: List[Path], music_prompt: str, usd_second: float,
         step: Any = None, paid: Any = None, language: str = "uz", notes: str = "", ai: int = 0, what: str = "one advert", brand: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """{seconds, no_clip, no_music, problems}. `paid(usd)` is told each price as it is paid. The person speaking must come out; anything else may fail, and is told."""
    say, pay = step or (lambda words: None), paid or (lambda usd: None)
    say("uploading")
    kinds = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
    photo_url = upload_public(photo.read_bytes(), kinds.get(photo.suffix.lower(), "image/jpeg"))
    pieces = [(reel["pcm"][round(a * talking.RATE) * 2:round(b * talking.RATE) * 2], talking.clip_seconds(a, b)) for a, b in reel["clips"]]
    say("the person speaking")
    def one(piece: Tuple[bytes, int]) -> bytes:
        video, usd = talking._clip(photo_url, upload_public(talking._wav(piece[0]), "audio/wav"), scene or talking.SCENE, piece[1], resolution, frame.model_ratio)
        pay(usd or talking.price(piece[1], resolution))
        return video
    with ThreadPoolExecutor(3) as pool:
        videos = list(pool.map(one, pieces))
    say("the product's pictures")
    times = cut_times(reel["seconds"], len(products))
    no_clip: List[str] = []
    shots: List[Tuple[float, bytes]] = []
    with tempfile.TemporaryDirectory(prefix="agentco-reel-") as folder:
        def shot(item: Tuple[int, float]) -> Optional[Tuple[float, bytes]]:
            i, at = item
            out = Path(folder, f"p{i}.mp4")
            try:
                talking.photo_clip(products[i], MOTION, PRODUCT_SECONDS, resolution, frame, out)
            except StudioError as exc:
                no_clip.append(str(exc))
                return None
            pay(PRODUCT_SECONDS * usd_second)
            return at, out.read_bytes()
        with ThreadPoolExecutor(3) as pool:
            shots = [s for s in pool.map(shot, enumerate(times)) if s]
    say("assembling")
    with tempfile.TemporaryDirectory(prefix="agentco-reel-") as folder:
        base = Path(folder, "base.mp4")
        talking.assemble(videos, reel, script, base, frame, words=False)
        try:                                            # the person speaking is paid for: if the full edit fails, it still comes
            problems = presented.finish(base, script, language, notes, ai, what, frame, brand, music_prompt or DEFAULT_MUSIC, target, say, pay, [clip for _, clip in shots])
            return {"seconds": round(reel["seconds"], 1), "no_clip": list(dict.fromkeys(no_clip)), "no_music": problems.get("music"), "problems": [p for p in (problems.get("pictures"), problems.get("videos")) if p]}
        except (StudioError, KeyError, TypeError, ValueError, AttributeError) as exc:
            plain = str(exc)[:160]
    music: Optional[bytes] = None
    no_music: Optional[str] = None
    try:
        music, usd = advert.make_music(music_prompt or DEFAULT_MUSIC, reel["seconds"])
        pay(usd)
    except StudioError as exc:
        no_music = str(exc)
    assemble(videos, reel, script, target, frame, shots, music)
    return {"seconds": round(reel["seconds"], 1), "no_clip": list(dict.fromkeys(no_clip)), "no_music": no_music, "problems": [f"the full edit could not be made, so it has plain subtitles: {plain}"]}
