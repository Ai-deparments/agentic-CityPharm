"""Publishing a file of the company on Instagram (publish_post, tools.py): a photo or a video a person sent in a chat, one
the studio made, or one put on the server — named, never a path (docs/marketing.md → Posting a file sent in a chat).

A video goes straight from this server to Meta: the resumable upload of the Instagram API (upload_type=resumable, then
rupload.facebook.com) for a reel, a story and a carousel's video. It needs a Facebook token (EAA…: Facebook Login for
Business); a brand with an Instagram-login token (IG…) gives a link instead.
A picture has no such upload: Meta fetches it from a public address only, as JPEG of at most 8 MB, between 4:5 and 1.91:1 on
the profile. So it is made that JPEG here (turned as the phone held it, nothing cut off: what does not fit the frame is
filled with the picture itself, blurred) and put on the company's own Higgsfield storage, which gives a lasting public link:
the subscription's (higgsfield-mcp) or the API keys' (the video studio's). Only once a person approved the post.
https://developers.facebook.com/docs/instagram-platform/content-publishing/resumable-uploads/ (read 2026-11-30)
"""

from __future__ import annotations

import importlib
import importlib.util
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

FOLDERS = ("video/inbox", "videos", "video/out", "ads", "media")     # where a file to publish may be, in the company's folder
VIDEOS = (".mp4", ".mov", ".m4v")
IMAGES = (".jpg", ".jpeg", ".png", ".webp")
MB = 1024 * 1024
LIMITS = {"reel": (3, 900, 300), "story": (3, 60, 100), "carousel": (0, 0, 300)}   # (seconds from, to, MB) of a video
IMAGE_MB = 25                                          # what is taken to make the JPEG of; the JPEG itself is at most 8 MB
JPEG_MB = 8
FEED = (4 / 5, 1.91)                                   # a photo's width ÷ height on the profile and in a carousel
STORY = 9 / 16
WIDTH = 1440                                           # Instagram scales down anything wider
CHUNK = 4 * MB


class FileError(Exception):
    """Why this file cannot be published, in words the agent passes on."""


def is_link(item: str) -> bool:
    return item.lower().startswith(("http://", "https://"))


def is_video(item: str) -> bool:
    return Path(item.split("?", 1)[0]).suffix.lower() in VIDEOS


# ------------------------------------------------------------------ the file

def find(name: str) -> Path:
    """The company's file by that name: nothing else on this disk, no link out of its folder."""
    bare = Path(str(name or "").strip().replace("\\", "/")).name
    suffix = Path(bare).suffix.lower()
    if not bare or bare.startswith(".") or suffix not in VIDEOS + IMAGES:
        raise FileError(f"«{str(name)[:80]}» is neither a public https link nor a photo or video of the company by its file name "
                        f"({', '.join(VIDEOS + IMAGES)})")
    base = Path(os.environ.get("COMPANY_DIR") or ".").resolve()
    for place in FOLDERS:
        folder = base / place
        path = folder / bare
        if path.is_file() and not path.is_symlink() and path.resolve().parent == folder.resolve():
            return path
    raise FileError(f"there is no {bare} in the company's {', '.join(FOLDERS)} folders: ask the person to send it again")


def _probe(path: Path) -> Dict[str, float]:
    """A video's seconds, width and height (ffprobe); what cannot be told is left out (Meta decides then)."""
    try:
        done = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                               "stream=width,height:format=duration", "-of", "default=nw=1", str(path)],
                              capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return {}
    out: Dict[str, float] = {}
    for line in (done.stdout or "").splitlines():
        key, _, value = line.partition("=")
        try:
            out[key.strip()] = float(value)
        except ValueError:
            continue
    return out


def _head(path: Path) -> bytes:
    with path.open("rb") as f:
        return f.read(12)


def check(path: Path, kind: str) -> str:
    """The file is one Instagram takes as this kind of post: what it is, in a few words for the approval. Else FileError."""
    size = path.stat().st_size
    if path.suffix.lower() in VIDEOS:
        if _head(path)[4:8] != b"ftyp":
            raise FileError(f"{path.name} is not an MP4 or MOV video inside, whatever its name says")
        low, high, mb = LIMITS[kind]
        if size > mb * MB:
            raise FileError(f"{path.name} is {size / MB:.0f} MB; Instagram takes a {kind} video of up to {mb} MB")
        seen = _probe(path)
        seconds = seen.get("duration")
        if seconds and high and not low <= seconds <= high + 0.5:
            raise FileError(f"{path.name} is {seconds:.0f} s; a {kind} is {low} to {high} s" +
                            (": cut it first (the video studio), or post it as a reel" if kind == "story" else ""))
        shape = f"{int(seen['width'])}×{int(seen['height'])}, " if seen.get("width") and seen.get("height") else ""
        return f"{shape}{f'{seconds:.0f} s, ' if seconds else ''}{size / MB:.1f} MB"
    if size > IMAGE_MB * MB:
        raise FileError(f"{path.name} is {size / MB:.0f} MB; a picture may be up to {IMAGE_MB} MB")
    with _open(path) as im:
        return f"{im.width}×{im.height}"


# ------------------------------------------------------------------ a picture

def _open(path: Path) -> Any:
    try:
        from PIL import Image, ImageOps
    except ImportError:
        raise FileError("pictures cannot be prepared here: Pillow is not installed (./install.sh --no-setup puts it in)") from None
    try:
        im = Image.open(path)
        im.load()
        return ImageOps.exif_transpose(im) or im
    except Exception:  # noqa: BLE001 — Pillow's own errors for a file that is not a picture
        raise FileError(f"{path.name} is not a picture that can be read") from None


def ratio_for(kind: str, width: float, height: float, first: Optional[float] = None) -> Optional[float]:
    """The frame (width ÷ height) a picture is put into, or None when it goes as it is. A story is 9:16; on the profile
    it is kept within Instagram's 4:5–1.91:1; a carousel's later pictures get the first one's frame (Instagram would cut
    them to it)."""
    have = width / height
    if kind == "story":
        want = STORY
    elif first:
        want = first
    else:
        want = min(max(have, FEED[0]), FEED[1])
    return None if abs(have - want) / want < 0.015 else want


def jpeg(path: Path, kind: str, target: Path, first: Optional[float] = None) -> Tuple[Path, bool]:
    """The picture as Instagram takes it; whether it had to be put into another frame (nothing is cut off)."""
    from PIL import Image, ImageFilter, ImageOps
    im = _open(path)
    if im.mode in ("RGBA", "LA", "P"):                  # transparent: on white
        im = im.convert("RGBA")
        white = Image.new("RGB", im.size, (255, 255, 255))
        white.paste(im, mask=im.split()[-1])
        im = white
    im = im.convert("RGB")
    if im.width > WIDTH:
        im = im.resize((WIDTH, max(1, round(im.height * WIDTH / im.width))), Image.LANCZOS)
    want = ratio_for(kind, im.width, im.height, first)
    if want:
        w, h = (im.width, round(im.width / want)) if im.width / im.height > want else (round(im.height * want), im.height)
        frame = ImageOps.fit(im, (w, h)).filter(ImageFilter.GaussianBlur(max(w, h) / 40))
        frame.paste(im, ((w - im.width) // 2, (h - im.height) // 2))
        im = frame
        if im.width > WIDTH:
            im = im.resize((WIDTH, max(1, round(im.height * WIDTH / im.width))), Image.LANCZOS)
    for quality in (92, 85, 75, 60):
        im.save(target, "JPEG", quality=quality, optimize=True)
        if target.stat().st_size <= JPEG_MB * MB:
            return target, bool(want)
    raise FileError(f"{path.name} does not fit into {JPEG_MB} MB as a JPEG")


# ------------------------------------------------------------------ a public link (a picture's, only once approved)

def _connector(name: str, file: str) -> Any:
    """Another of the platform's connectors, loaded by its path (connectors are not packages)."""
    path = Path(__file__).resolve().parent.parent / name / file
    spec = importlib.util.spec_from_file_location(f"instagram_files_{name.replace('-', '_')}", path)
    module = importlib.util.module_from_spec(spec)          # type: ignore[arg-type]
    sys.modules[spec.name] = module                         # type: ignore[union-attr]
    spec.loader.exec_module(module)                         # type: ignore[union-attr]
    return module


def _studio_common() -> Any:
    """The video studio's shared part (its own package, under the name the studio itself gives it)."""
    name = "agentco_connector_video_studio"
    if name not in sys.modules:
        folder = Path(__file__).resolve().parent.parent / "video-studio" / "studio"
        spec = importlib.util.spec_from_file_location(name, folder / "__init__.py", submodule_search_locations=[str(folder)])
        module = importlib.util.module_from_spec(spec)      # type: ignore[arg-type]
        sys.modules[name] = module
        spec.loader.exec_module(module)                     # type: ignore[union-attr]
    return importlib.import_module(f"{name}.common")


def _api_keys() -> bool:
    return bool((os.environ.get("HIGGSFIELD_KEY_ID") and os.environ.get("HIGGSFIELD_KEY_SECRET"))
                or ":" in (os.environ.get("HF_CREDENTIALS") or ""))


def can_link() -> bool:
    return bool(os.environ.get("HIGGSFIELD_MCP_REFRESH_TOKEN")) or _api_keys()


NO_LINK = ("Instagram takes a picture only from a public link, and nothing here makes one: on the web pages, Connections → "
           "Higgsfield account → sign in (its storage keeps the picture), or give a public https link. A video needs none: it "
           "goes straight from the file")


def public_link(path: Path, content_type: str) -> str:
    """The file on the company's own Higgsfield storage: the subscription's, else the API keys' (the video studio's way)."""
    said = ""
    if os.environ.get("HIGGSFIELD_MCP_REFRESH_TOKEN"):
        hf = _connector("higgsfield-mcp", "tools.py")
        try:
            return hf.public_link(path, content_type)
        except hf.SignInError as exc:
            said = exc.detail or exc.code
            if not _api_keys():
                raise FileError("the picture's public link was not made: " + (
                    "Higgsfield is not signed in (Connections → Higgsfield account)" if exc.code == "signin.need" else said)) from None
    if not _api_keys():
        raise FileError(NO_LINK)
    common = _studio_common()
    try:
        return common.upload_public(path.read_bytes(), content_type)
    except common.StudioError as exc:
        raise FileError(f"the picture's public link was not made: {exc}") from None


# ------------------------------------------------------------------ a video, straight to Meta

def _pieces(path: Path) -> Iterator[bytes]:
    with path.open("rb") as f:
        while True:
            piece = f.read(CHUNK)
            if not piece:
                return
            yield piece


def send_video(uri: str, token: str, path: Path) -> None:
    """The file's bytes to the address Meta gave for its container. Raises FileError; the token is never in its words."""
    import httpx
    size = path.stat().st_size
    if not uri.startswith("https://rupload.facebook.com/"):
        raise FileError("Meta gave an upload address that is not its own: nothing was sent")
    try:
        r = httpx.post(uri, headers={"Authorization": f"OAuth {token}", "offset": "0", "file_size": str(size),
                                     "Content-Length": str(size)}, content=_pieces(path), timeout=900)
        body = r.json() if r.content else {}
    except (httpx.HTTPError, ValueError) as exc:
        raise FileError(f"the video could not be sent to Meta ({type(exc).__name__})") from None
    error = (body.get("debug_info") or body.get("error") or {}) if isinstance(body, dict) else {}
    if r.status_code >= 400 or (isinstance(body, dict) and body.get("success") is False) or (isinstance(body, dict) and body.get("error")):
        message = str(error.get("message") or error.get("error_user_msg") or f"HTTP {r.status_code}") if isinstance(error, dict) else str(error)
        raise FileError(f"Meta did not take the video: {message.replace(token, '***')[:200]}")


def described(items: List[Tuple[str, str]]) -> str:
    """«name (1080×1920, 23 s, 12.4 MB)» for each file, a link as it is."""
    return ", ".join(f"{name} ({what})" if what else name for name, what in items)
