"""A clip's graphics, as PNG frames ffmpeg lays over it (Pillow; render.py). They cut in hard and their parts arrive out of a blur:

- title: warm paper with a soft streak of light, a tall condensed headline at the top fading downwards, and 1-3 black
  tiles (an AI picture, a thin red line, a label, a number in red italics) arriving one after another;
- recap: the title card's tiles, small, in a corner over the speaker for a moment after it;
- list: flat light grey, an orange cursor alone for a moment, then the headline word by word, its line in a lighter orange, white
  rows sliding in from the right a little out of line, and a peach circle growing behind the headline;
- stat: the same grey and circle, a huge orange number counting up with its label;
- pill: a terracotta tag over the speaker (a question or a phrase);
- brand: a dark chip with a thin glowing edge (logo in a ring, name, account) sliding in; end: the last card;
  watermark: the account's name, small, in a corner.

Each card has frames_for(card) frames of arriving; ffmpeg holds the last one until the card ends, so every arrival finishes
within them. A company without a brand (VIDEO_BRAND_NAME, VIDEO_BRAND_HANDLE) gets no brand chip, end card or watermark. Everything is
laid out for the video's Frame (formats.py): the same cards in 9:16, 4:5 and 16:9.
"""

from __future__ import annotations

import io
import os
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageStat

from .formats import VERTICAL, Frame

FONTS = Path(__file__).resolve().parent.parent / "fonts"
FILES = {"League Gothic": "LeagueGothic.ttf", "Oswald": "Oswald.ttf", "Inter Medium": "Inter-Medium.ttf", "Inter SemiBold": "Inter-SemiBold.ttf",
         "Inter Bold": "Inter-Bold.ttf", "Instrument Serif": "InstrumentSerif-Italic.ttf"}
DISPLAY = "League Gothic"
ORANGE = (196, 96, 56)                 # the headline and the cursor
TERRACOTTA = (176, 104, 74)            # a tag, a word's background
SOFT_ORANGE = (222, 150, 112)           # on dark
SUBLINE = (176, 92, 58)                # on light
PEACH = (238, 206, 188)
RED = (214, 58, 42)
INK = (95, 90, 84)
DARK = (17, 18, 22)
WHITE = (255, 255, 255)
LIST_BACK = (238, 235, 236)
SS = 3                                 # shapes are drawn this much larger and scaled down: Pillow's edges are not smoothed
RGB = Tuple[int, int, int]


def fullscreen(card: Dict[str, Any]) -> bool:
    return card["kind"] not in ("pill", "brand", "recap")


def frames_for(card: Dict[str, Any]) -> int:
    """How many frames a card takes to arrive, at 30 fps."""
    kind = card["kind"]
    if kind == "title":
        return 12 + 10 * max(1, len(card.get("tiles") or []))
    if kind == "list":
        said = 12 + 5 * len(str(card.get("headline") or "").split()) + 3 * len(str(card.get("subline") or "").split()) + 4
        return max(36, said, 18 + 4 * len(card.get("items") or []) + 7)
    if kind == "recap":
        return 7 + 2 * len(card.get("tiles") or [])
    return {"stat": 21, "pill": 10, "brand": 12, "end": 24}.get(kind, 21)


def latin_only(text: str) -> bool:
    return all(ord(c) < 0x250 for c in text)


def family_for(family: str, text: str) -> str:
    """League Gothic and Instrument Serif have no Cyrillic: tall text falls back to Oswald, the rest to Inter, which has every Uzbek letter."""
    if family.startswith("Inter") or family == "Oswald" or latin_only(text):
        return family
    return "Oswald" if family == DISPLAY else "Inter SemiBold"


def plain(text: str) -> str:
    """League Gothic and Instrument Serif have only the plain apostrophe."""
    return str(text).replace("ʻ", "'").replace("ʼ", "'").replace("’", "'").replace("‘", "'")


@lru_cache(maxsize=256)
def _font(family: str, size: int) -> Any:
    return ImageFont.truetype(str(FONTS / FILES[family]), max(1, int(size)))


def _clamp(p: float) -> float:
    return max(0.0, min(1.0, p))


def _ease(p: float) -> float:
    return 1 - (1 - _clamp(p)) ** 3


def _put(base: Any, layer: Any, x: float, y: float) -> None:
    """Over `base`, whatever part of it falls on the canvas."""
    x, y = round(x), round(y)
    sx, sy = max(0, -x), max(0, -y)
    if sx >= layer.width or sy >= layer.height or x >= base.width or y >= base.height:
        return
    base.alpha_composite(layer, (max(0, x), max(0, y)), (sx, sy))


def _text_mask(text: str, font: Any, anchor: str = "lt") -> Tuple[Any, int, int]:
    left, top, right, bottom = font.getbbox(text, anchor=anchor)
    mask = Image.new("L", (right - left + 2, bottom - top + 2), 0)
    ImageDraw.Draw(mask).text((1 - left, 1 - top), text, font=font, fill=255, anchor=anchor)
    return mask, left - 1, top - 1


def _sprite_text(text: str, family: str, size: int, color: RGB, anchor: str = "lt") -> Tuple[Any, int, int]:
    """Text as a mask laid over: drawn straight onto a transparent layer, its edges would come out dark."""
    text = plain(text)
    mask, dx, dy = _text_mask(text, _font(family_for(family, text), size), anchor)
    layer = Image.new("RGBA", mask.size, (*color, 0))
    layer.putalpha(mask)
    return layer, dx, dy


def _with_alpha(layer: Any, alpha: float) -> Any:
    if alpha >= 1:
        return layer
    out = layer.copy()
    out.putalpha(out.getchannel("A").point(lambda v: int(v * alpha)))
    return out


def _blurred(layer: Any, radius: float, pad: int = 0) -> Any:
    """Soft, with room for the softness to spread."""
    if radius < 0.3:
        return layer
    pad = pad or int(radius * 3) + 2
    room = Image.new("RGBA", (layer.width + pad * 2, layer.height + pad * 2), (*layer.getpixel((0, 0))[:3], 0))
    room.paste(layer, (pad, pad))
    return room.filter(ImageFilter.GaussianBlur(radius))


def _text(base: Any, x: float, y: float, text: str, family: str, size: int, color: RGB, alpha: float = 1.0, anchor: str = "lt", blur: float = 0.0) -> None:
    if alpha <= 0 or not text:
        return
    layer, dx, dy = _sprite_text(text, family, size, color, anchor)
    if blur >= 0.3:
        pad = int(blur * 3) + 2
        layer, dx, dy = _blurred(layer, blur, pad), dx - pad, dy - pad
    _put(base, _with_alpha(layer, alpha), x + dx, y + dy)


def _width(text: str, family: str, size: int) -> float:
    text = plain(text)
    return _font(family_for(family, text), size).getlength(text)


def _fit(text: str, family: str, most: int, width: float) -> int:
    size = most
    while size > 40 and _width(text, family, size) > width:
        size -= 4
    return size


def _lines(text: str, family: str, most: int, width: float) -> Tuple[List[str], int]:
    """One line, or two when one would shrink too far."""
    single = _fit(text, family, most, width)
    words = text.split()
    if single >= most * 0.6 or len(words) < 2:
        return [text], single
    best = ([text], single)
    for cut in range(1, len(words)):
        lines = [" ".join(words[:cut]), " ".join(words[cut:])]
        size = min(_fit(line, family, most, width) for line in lines)
        if size > best[1]:
            best = (lines, size)
    return best


def _ellipsis(text: str, family: str, size: int, width: float) -> str:
    if _width(text, family, size) <= width:
        return text
    cut = text
    while len(cut) > 1 and _width(f"{cut}…", family, size) > width:
        cut = cut[:-1]
    return f"{cut.rstrip()}…"


@lru_cache(maxsize=64)
def _round_mask(w: int, h: int, r: int) -> Any:
    big = Image.new("L", (w * SS, h * SS), 0)
    ImageDraw.Draw(big).rounded_rectangle((0, 0, w * SS - 1, h * SS - 1), r * SS, fill=255)
    return big.resize((w, h), Image.LANCZOS)


def _gradient(w: int, h: int, top: RGB, low: RGB) -> Any:
    ramp = Image.linear_gradient("L").resize((w, h))
    return Image.composite(Image.new("RGB", (w, h), low), Image.new("RGB", (w, h), top), ramp).convert("RGBA")


def _box(base: Any, x: float, y: float, w: int, h: int, r: int, fill: Any, alpha: float = 1.0) -> None:
    """A rounded box: one colour, or a (top, low) gradient."""
    layer = _gradient(w, h, fill[0], fill[1]) if isinstance(fill[0], tuple) else Image.new("RGBA", (w, h), (*fill, 255))
    mask = _round_mask(w, h, r)
    layer.putalpha(mask if alpha >= 1 else mask.point(lambda v: int(v * alpha)))
    _put(base, layer, x, y)


def _shadow(base: Any, x: float, y: float, w: int, h: int, r: int, alpha: float, blur: int, down: int, color: RGB = (0, 0, 0)) -> None:
    pad = blur * 2
    mask = Image.new("L", (w + pad * 2, h + pad * 2), 0)
    mask.paste(_round_mask(w, h, r), (pad, pad))
    mask = mask.filter(ImageFilter.GaussianBlur(blur / 2)).point(lambda v: int(v * alpha))
    layer = Image.new("RGBA", mask.size, (*color, 0))
    layer.putalpha(mask)
    _put(base, layer, x - pad, y - pad + down)


def _disc(base: Any, cx: float, cy: float, r: float, color: RGB, alpha: float = 1.0) -> None:
    size = int(r * 2) + 2
    big = Image.new("L", (size * SS, size * SS), 0)
    ImageDraw.Draw(big).ellipse((0, 0, size * SS - 1, size * SS - 1), fill=int(255 * alpha))
    layer = Image.new("RGBA", (size, size), (*color, 0))
    layer.putalpha(big.resize((size, size), Image.LANCZOS))
    _put(base, layer, cx - size / 2, cy - size / 2)


def _place(base: Any, sprite: Any, cx: float, cy: float, alpha: float = 1.0, blur: float = 0.0) -> None:
    """A finished piece, faded and out of focus, centred on (cx, cy)."""
    if alpha <= 0:
        return
    if blur >= 0.3:
        sprite = _blurred(sprite, blur)
    sprite = _with_alpha(sprite, alpha)
    _put(base, sprite, cx - sprite.width / 2, cy - sprite.height / 2)


def _paper(frame: Frame) -> Any:
    """Warm paper: lighter across the middle, darker at two corners, and one soft streak of light."""
    W, H = frame.w, frame.h
    side = int(max(W, H) * 1.5)
    ramp = Image.linear_gradient("L").resize((side, side)).rotate(38, resample=Image.BICUBIC)
    inset = (side - W) // 2, (side - H) // 2
    ramp = ramp.crop((inset[0], inset[1], inset[0] + W, inset[1] + H))
    stops = ((211, 201, 190), (240, 228, 213), (196, 181, 167))
    def channel(i: int) -> Any:
        lut = [round(stops[0][i] + (stops[1][i] - stops[0][i]) * v / 127.5) if v < 128 else round(stops[1][i] + (stops[2][i] - stops[1][i]) * (v - 127.5) / 127.5) for v in range(256)]
        return ramp.point(lut)
    image = Image.merge("RGB", [channel(i) for i in range(3)]).convert("RGBA")
    streak = Image.new("L", (W, H), 0)
    ImageDraw.Draw(streak).polygon([(-200, H * 0.86), (W + 200, H * 0.34), (W + 200, H * 0.46), (-200, H * 0.98)], fill=70)
    streak = streak.filter(ImageFilter.GaussianBlur(90))
    light = Image.new("RGBA", (W, H), (255, 250, 243, 0))
    light.putalpha(streak)
    image.alpha_composite(light)
    return image


def _faded(base: Any, lines: List[str], size: int, family: str, x: float, y: float, alpha: float = 1.0, top: float = 0.95) -> float:
    """A big grey headline fading towards the bottom of each line. Returns where its letters end."""
    bottom = y
    for i, line in enumerate(lines):
        line = plain(line)
        mask, dx, dy = _text_mask(line, _font(family_for(family, line), size))
        ramp = Image.new("L", (1, mask.height))
        ramp.putdata([int(255 * alpha * (top - (top - 0.12) * _clamp(row / max(1, mask.height)))) for row in range(mask.height)])
        mask = ImageChops.multiply(mask, ramp.resize(mask.size))
        layer = Image.new("RGBA", mask.size, (*INK, 0))
        layer.putalpha(mask)
        place = y + i * size * 0.84
        _put(base, layer, x + dx, place + dy)
        bottom = place + dy + mask.height
    return bottom


def _logo(base: Any, x: float, y: float, size: int, brand: Dict[str, Any]) -> None:
    """The company's logo (video/logo.png), or the first letter of its name, in a round frame."""
    mask = Image.new("L", (size * SS, size * SS), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size * SS - 1, size * SS - 1), fill=255)
    mask = mask.resize((size, size), Image.LANCZOS)
    path = brand.get("logo")
    if path:
        try:
            with Image.open(path) as image:
                picture = image.convert("RGBA").resize((size, size), Image.LANCZOS)
            picture.putalpha(ImageChops.multiply(picture.getchannel("A"), mask))
            _put(base, picture, x, y)
            return
        except OSError:
            pass
    disc = _gradient(size, size, (38, 40, 46), (20, 21, 25))
    disc.putalpha(mask)
    _put(base, disc, x, y)
    letter = (brand.get("name") or brand.get("handle") or "?").lstrip("@")[:1].upper()
    _text(base, x + size / 2, y + size / 2, letter, "Inter Bold", int(size * 0.46), WHITE, anchor="mm")


def _ring(base: Any, cx: float, cy: float, r: int, width: int) -> None:
    """A warm ring around the logo."""
    size = r * 2
    ramp = Image.linear_gradient("L").resize((size, size)).rotate(45, resample=Image.BICUBIC)
    ring = Image.composite(Image.new("RGB", (size, size), (168, 60, 150)), Image.new("RGB", (size, size), (242, 170, 70)), ramp).convert("RGBA")
    big = Image.new("L", (size * SS, size * SS), 0)
    draw = ImageDraw.Draw(big)
    draw.ellipse((0, 0, size * SS - 1, size * SS - 1), fill=255)
    draw.ellipse((width * SS, width * SS, (size - width) * SS - 1, (size - width) * SS - 1), fill=0)
    ring.putalpha(big.resize((size, size), Image.LANCZOS))
    _put(base, ring, cx - r, cy - r)


# ------------------------------------------------------------------ the cards

def _tile_sprite(tile: Dict[str, Any], number: int, w: int, h: int) -> Any:
    """One tile with its shadow, finished once."""
    pad = 60
    sprite = Image.new("RGBA", (w + pad * 2, h + pad * 2), (0, 0, 0, 0))
    _shadow(sprite, pad, pad, w, h, 28, 0.32, 40, 20)
    panel = Image.new("RGBA", (w, h), (15, 15, 17, 255))
    foot = max(84, int(h * 0.16))                           # the label's band
    picture = tile.get("picture")
    if picture is not None:
        area = h - foot
        scale = max(w / picture.width, area / picture.height)
        shown = picture.resize((round(picture.width * scale), round(picture.height * scale)), Image.LANCZOS).convert("RGBA")
        panel.paste(shown, (round((w - shown.width) / 2), round((area - shown.height) / 2)))
    else:
        glow = ImageChops.invert(Image.radial_gradient("L")).resize((int(w * 1.3), int(w * 1.3))).point(lambda v: int(v * 0.3))
        light = Image.new("RGBA", glow.size, (*WHITE, 0))
        light.putalpha(glow)
        _put(panel, light, (w - glow.width) / 2, h * 0.34 - glow.height / 2)
    shade = Image.new("L", (1, h))
    begin = (h - foot) * 0.66
    shade.putdata([int(255 * _clamp((row - begin) / max(1, h - foot - begin))) for row in range(h)])
    dark = Image.new("RGBA", (w, h), (15, 15, 17, 0))
    dark.putalpha(shade.resize((w, h)))
    panel.alpha_composite(dark)
    margin = max(18, w // 16)
    ImageDraw.Draw(panel).rectangle((margin, h - foot, w - margin, h - foot + 1), fill=(*RED, 150))
    panel.putalpha(_round_mask(w, h, 28))
    sprite.alpha_composite(panel, (pad, pad))
    size = int(max(26, min(40, w / 10)))
    middle = pad + h - foot / 2
    number_text = f"{number:02d}"
    room = w - margin * 2 - _width(number_text, "Instrument Serif", size + 14) - 12
    _text(sprite, pad + margin, middle, _ellipsis(tile.get("label") or "", "Inter Bold", size, room), "Inter Bold", size, WHITE, anchor="lm")
    _text(sprite, pad + w - margin, middle, number_text, "Instrument Serif", size + 14, RED, anchor="rm")
    return sprite


def _title(image: Any, card: Dict[str, Any], f: int, cache: Dict[str, Any], frame: Frame) -> None:
    m = frame.margin
    lines, size = _lines(card["headline"], DISPLAY, frame.headline_em, frame.w - m * 2)
    if len(lines) > 1:
        size = min(size, frame.two_lines_em)
    tiles = card.get("tiles") or []
    n = len(tiles)
    bottom = _faded(image, lines, size, DISPLAY, m, frame.top)
    if card.get("subline"):
        _text(image, m + 4, bottom + 24, _ellipsis(card["subline"], "Inter Medium", 46, frame.w - m * 2), "Inter Medium", 46, INK, 0.9 * _ease((f - 4) / 8))
        bottom += 86
    if not n:
        return
    top = bottom + 48
    w, wanted = frame.tiles[min(n, 3) - 1]
    h = max(300, min(wanted, int(frame.bottom - top)))
    gap = 28
    for i, tile in enumerate(tiles):
        p = _clamp((f - 10 - i * 10) / 7)
        if p <= 0:
            continue
        sprite = cache.setdefault(f"tile{i}", _tile_sprite(tile, i + 1, w, h))
        _place(image, sprite, m + i * (w + gap) + w / 2, top + (1 - _ease(p)) * 26 + h / 2, _ease(p * 1.5), 20 * (1 - _ease(p)))


def _recap(image: Any, card: Dict[str, Any], f: int, cache: Dict[str, Any], frame: Frame) -> None:
    for i, tile in enumerate(card.get("tiles") or []):
        p = _clamp((f - i * 2) / 6)
        if p <= 0:
            continue
        if f"small{i}" not in cache:
            full = _tile_sprite(tile, i + 1, 306, 420)
            cache[f"small{i}"] = _with_alpha(full.resize((full.width * 2 // 5, full.height * 2 // 5), Image.LANCZOS), 0.92)
        sprite = cache[f"small{i}"]
        _place(image, sprite, frame.margin + 61 + i * 136, frame.recap_y - (1 - _ease(p)) * 16, _ease(p * 1.4), 8 * (1 - _ease(p)))


def _row_sprite(i: int, item: str, w: int, h: int) -> Any:
    k, pad = h / 150, 40
    sprite = Image.new("RGBA", (w + pad * 2, h + pad * 2), (0, 0, 0, 0))
    _shadow(sprite, pad, pad, w, h, 28, 0.13, 34, 12)
    _box(sprite, pad, pad, w, h, 28, WHITE)
    tag = round(102 * k)
    _box(sprite, pad + round(24 * k), pad + (h - tag) // 2, tag, tag, 22, (0xF6, 0xE1, 0xD3))
    _text(sprite, pad + round(75 * k), pad + h / 2 + 1, str(i + 1), DISPLAY, round(70 * k), ORANGE, anchor="mm")
    size = round(44 * k)
    _text(sprite, pad + round(152 * k), pad + h / 2, _ellipsis(item, "Inter SemiBold", size, w - round(186 * k)), "Inter SemiBold", size, (0x1F, 0x1F, 0x1F), anchor="lm")
    return sprite


def _list(image: Any, card: Dict[str, Any], f: int, cache: Dict[str, Any], frame: Frame) -> None:
    """The headline above its rows, or on a wide frame beside them."""
    m = frame.margin
    beside = frame.landscape
    width = frame.w * 0.5 - m - 34 if beside else frame.w - m - 110
    headline = card.get("headline") or ""
    lines, size = _lines(headline, DISPLAY, frame.list_em, width) if headline else ([], 200)
    items = card.get("items") or []
    pitch = size * 0.9
    block = pitch * len(lines)
    under = 70 if card.get("subline") else 0
    rows = frame.row_pitch * len(items)
    middle = (frame.top + frame.bottom) / 2                 # in the middle of what the app leaves free
    top = max(frame.top + 26, middle - (block + under) / 2 if beside else middle - (block + under + 70 + rows) / 2 - 30)
    circle = _ease((f - 22) / 12)
    if circle > 0:
        r = 300 * (0.72 + 0.28 * circle)
        _disc(image, (m + width * 0.45) if beside else frame.w * 0.42, top + block * 0.6, r, PEACH, circle)
    family = family_for(DISPLAY, headline)
    baseline = -_font(family, size).getbbox("H", anchor="ls")[1]    # word by word on one baseline: "t" would be each word's own top
    bar = _ease(f / 3)
    if lines:
        _box(image, m, top + 2, 7, max(9, int(block - 6)), 3, ORANGE, bar)
    shown = 0
    for i, line in enumerate(lines):
        x = m + 34
        for word in line.split():
            p = _clamp((f - 12 - shown * 5) / 4)
            if p > 0:
                _text(image, x, top + i * pitch + baseline, word, family, size, ORANGE, _ease(p * 1.4), anchor="ls", blur=9 * (1 - _ease(p)))
            x += _width(word + " ", family, size)
            shown += 1
    y = top + block + 14
    if lines:
        y = max(y, top + pitch * (len(lines) - 1) + _font(family, size).getbbox(plain(lines[-1]), anchor="lt")[3] + 18)
    if card.get("subline"):
        x = m + 38
        for k, word in enumerate(_ellipsis(card["subline"], "Inter Medium", 46, width).split()):
            p = _clamp((f - 12 - shown * 5 - k * 3) / 4)
            if p > 0:
                _text(image, x, y + 36, word, "Inter Medium", 46, SUBLINE, _ease(p * 1.4), anchor="ls", blur=5 * (1 - _ease(p)))
            x += _width(word + " ", "Inter Medium", 46)
        y += 70
    first = middle - rows / 2 if beside else y + 70
    left = frame.w - frame.row_w - 120 if beside else m
    jitter = (0, 34, -6, 24, 8)
    for i, item in enumerate(items):
        p = _clamp((f - 18 - i * 4) / 7)
        if p <= 0:
            continue
        sprite = cache.setdefault(f"row{i}", _row_sprite(i, item, frame.row_w, frame.row_h))
        _place(image, sprite, left + sprite.width / 2 - 40 + jitter[i % len(jitter)] + (1 - _ease(p)) * 170, first + i * frame.row_pitch + frame.row_h / 2, _ease(p * 1.4), 8 * (1 - _ease(p)))


def _stat(image: Any, card: Dict[str, Any], f: int, frame: Frame) -> None:
    m = frame.margin
    number = str(card.get("number") or "")
    digits = len(number) - len(number.lstrip("0123456789"))
    shown = f"{round(int(number[:digits]) * _ease(f / 14))}{number[digits:]}" if digits else number
    size = _fit(number, DISPLAY, frame.stat_em, frame.w - m * 2)
    top = frame.stat_top
    circle = _ease((f - 4) / 12)
    if circle > 0:
        _disc(image, m + _width(number, DISPLAY, size) * 0.62, top + size * 0.42, size * 0.38 * (0.72 + 0.28 * circle), PEACH, circle)
    _text(image, m, top, shown, DISPLAY, size, ORANGE)
    bottom = top + size * 0.82
    label = str(card.get("label") or "").upper()
    p = _ease((f - 6) / 8)
    if label:
        label_size = _fit(label, DISPLAY, 190, frame.w - m * 2)
        _text(image, m + 4, bottom + (1 - p) * 18, label, DISPLAY, label_size, (58, 54, 50), p, blur=7 * (1 - p))
        bottom += label_size * 0.86
    if card.get("subline"):
        _text(image, m + 6, bottom + 24, _ellipsis(card["subline"], "Inter Medium", 46, frame.w - m * 2), "Inter Medium", 46, INK, 0.9 * _ease((f - 8) / 8))


def _pill(image: Any, card: Dict[str, Any], f: int, cache: Dict[str, Any], frame: Frame) -> None:
    p = _clamp(f / 7)
    if p <= 0:
        return
    if "pill" not in cache:
        text = _ellipsis(card.get("text") or "", "Inter SemiBold", 44, frame.text_right - frame.text_left)
        w, h, pad = int(_width(text, "Inter SemiBold", 44)) + 68, 96, 40
        sprite = Image.new("RGBA", (w + pad * 2, h + pad * 2), (0, 0, 0, 0))
        _shadow(sprite, pad, pad, w, h, 22, 0.32, 30, 10)
        _box(sprite, pad, pad, w, h, 22, TERRACOTTA)
        _text(sprite, pad + w / 2, pad + h / 2 + 1, text, "Inter SemiBold", 44, WHITE, anchor="mm")
        cache["pill"] = sprite
    sprite = cache["pill"]
    _place(image, sprite, frame.tag_x + sprite.width / 2 - 40 + (1 - _ease(p)) * 90, frame.tag_y, _ease(p * 1.4), 8 * (1 - _ease(p)))


def _brand(image: Any, f: int, brand: Dict[str, Any], cache: Dict[str, Any], frame: Frame) -> None:
    p = _clamp(f / 7)
    if p <= 0:
        return
    if "brand" not in cache:
        name, handle, cta = brand.get("name") or brand.get("handle") or "", brand.get("handle") or "", brand.get("cta") or ""
        room = 640
        name = _ellipsis(name, "Inter Bold", 44, room)
        handle = "" if handle == name else _ellipsis(handle, "Inter Medium", 32, room)
        cta = _ellipsis(cta, "Inter Medium", 28, room)
        widest = max(_width(name, "Inter Bold", 44), _width(handle, "Inter Medium", 32), _width(cta, "Inter Medium", 28))
        w, h, pad = int(186 + widest + 52), 176, 60
        sprite = Image.new("RGBA", (w + pad * 2, h + pad * 2), (0, 0, 0, 0))
        _shadow(sprite, pad, pad, w, h, 40, 0.42, 26, 0, WHITE)
        _box(sprite, pad, pad, w, h, 40, WHITE, 0.82)
        _box(sprite, pad + 2, pad + 2, w - 4, h - 4, 38, DARK)
        _ring(sprite, pad + 92, pad + h / 2, 66, 5)
        _logo(sprite, pad + 92 - 54, pad + h / 2 - 54, 108, brand)
        rows = [(name, "Inter Bold", 44, WHITE), (handle, "Inter Medium", 32, (168, 168, 174)), (cta, "Inter Medium", 28, SOFT_ORANGE)]
        rows = [r for r in rows if r[0]]
        heights = sum(r[2] for r in rows) + 12 * (len(rows) - 1)
        y = pad + (h - heights) / 2
        for text, family, size, color in rows:
            _text(sprite, pad + 186, y + size * 0.86, text, family, size, color, anchor="ls")
            y += size + 12
        cache["brand"] = sprite
    sprite = cache["brand"]
    _place(image, sprite, frame.tag_x + sprite.width / 2 - 60 - (1 - _ease(p)) * 130, frame.tag_y - 46, _ease(p * 1.4), 10 * (1 - _ease(p)))


def _end(image: Any, f: int, brand: Dict[str, Any], cache: Dict[str, Any], frame: Frame) -> None:
    W = frame.w
    name = (brand.get("name") or "").upper()
    cta = (brand.get("cta") or "").upper()
    handle = brand.get("handle") or ""
    lines, size = _lines(cta, DISPLAY, frame.end_em, W - frame.margin * 2) if cta else ([], 0)
    name_size = _fit(name, DISPLAY, 120, W - 140) if name else 0
    room = frame.end_mark + 24 + name_size * 0.9 + 36 + size * 0.84 * len(lines) + 20 + (140 if handle else 0) + (70 if brand.get("pitch") else 0)
    y = frame.top + max(0.0, (frame.bottom - frame.top - room) / 2)
    mark = _ease(f / 8)
    if mark > 0:
        if "logo" not in cache:
            side = frame.end_mark
            logo = Image.new("RGBA", (side, side), (0, 0, 0, 0))
            _ring(logo, side / 2, side / 2, side // 2 - 5, 7)
            _logo(logo, 25, 25, side - 50, brand)
            cache["logo"] = logo
        _place(image, cache["logo"], W / 2, y + frame.end_mark / 2, mark, 10 * (1 - mark))
    y += frame.end_mark + 24
    if name:
        p = _ease((f - 3) / 8)
        _text(image, W / 2, y, name, DISPLAY, name_size, (58, 54, 50), p, anchor="mt", blur=6 * (1 - p))
        y += name_size * 0.9 + 36
    if lines:
        widest = max(_width(line, DISPLAY, size) for line in lines)
        y = _faded(image, lines, size, DISPLAY, (W - widest) / 2, y) + 20
    p = _ease((f - 8) / 8)
    if handle:
        if p > 0:
            if "handle" not in cache:
                w, h, pad = int(_width(handle, "Inter SemiBold", 52)) + 96, 112, 50
                sprite = Image.new("RGBA", (w + pad * 2, h + pad * 2), (0, 0, 0, 0))
                _shadow(sprite, pad, pad, w, h, 26, 0.28, 30, 10)
                _box(sprite, pad, pad, w, h, 26, TERRACOTTA)
                _text(sprite, pad + w / 2, pad + h / 2 + 1, handle, "Inter SemiBold", 52, WHITE, anchor="mm")
                cache["handle"] = sprite
            _place(image, cache["handle"], W / 2, y + 70 + (1 - p) * 16, p, 8 * (1 - p))
        y += 140
    if brand.get("pitch"):
        _text(image, W / 2, y, _ellipsis(brand["pitch"], "Inter Medium", 40, W - 140), "Inter Medium", 40, INK, 0.9 * _ease((f - 12) / 8), anchor="mt")


def lightness(frames: List[str]) -> float:
    """How light these frames are, from 0 to 1, in their lower half, where the words go. Frames that cannot be read count as light."""
    seen = []
    for path in frames:
        try:
            with Image.open(path) as image:
                grey = image.convert("L")
                seen.append(ImageStat.Stat(grey.crop((0, grey.height // 2, grey.width, grey.height))).mean[0] / 255)
        except OSError:
            seen.append(1.0)
    return sum(seen) / len(seen) if seen else 1.0


def draw_scrim(folder: str, light: float = 1.0, frame: Frame = VERTICAL) -> str:
    """Dark behind the words, so white text with no outline can be read on any picture: from their band down, or on a wide frame from their
    side across; on the phone's full screen a little at the very top too. As much as the clip needs: dark footage keeps its own picture. One PNG."""
    W, H = frame.w, frame.h
    most = min(0.66, max(0.1, (light - 0.06) * 1.7))
    if frame.landscape:
        reach = (frame.text_right if frame.words_on_left else W - frame.text_left) + 160
        ramp = Image.new("L", (W, 1))
        ramp.putdata([int(255 * most * _clamp(1 - (col if frame.words_on_left else W - col) / reach) ** 1.2) for col in range(W)])
    else:
        start = frame.text_top - 210
        def strength(row: int) -> int:
            low = _clamp((row - start) / 480) ** 1.4 * most
            high = _clamp((300 - row) / 300) ** 2 * most * 0.5 if frame.top > 100 else 0.0
            return int(255 * max(low, high))
        ramp = Image.new("L", (1, H))
        ramp.putdata([strength(row) for row in range(H)])
    layer = Image.new("RGBA", (W, H), (8, 9, 12, 0))
    layer.putalpha(ramp.resize((W, H)))
    layer.save(os.path.join(folder, "scrim.png"), compress_level=1)
    return "scrim.png"


def draw_watermark(folder: str, brand: Dict[str, Any], frame: Frame = VERTICAL) -> str:
    """The account's name, small, in a corner under the app's own bar: one PNG. Returns its name."""
    canvas = Image.new("RGBA", (frame.w, frame.h), (0, 0, 0, 0))
    handle = brand.get("handle") or brand.get("name") or ""
    shadow, dx, dy = _sprite_text(handle, "Inter Medium", 30, (0, 0, 0))
    _put(canvas, _with_alpha(_blurred(shadow, 4, 12), 0.6), frame.margin + dx - 12, frame.mark_y + dy - 12)
    _text(canvas, frame.margin, frame.mark_y, handle, "Inter Medium", 30, WHITE, 0.82)
    canvas.save(os.path.join(folder, "watermark.png"), compress_level=1)
    return "watermark.png"


def draw_card(card: Dict[str, Any], folder: str, name: str, brand: Optional[Dict[str, Any]] = None, frame: Frame = VERTICAL) -> str:
    """The card's frames, <name>_00.png…: returns ffmpeg's pattern for them, relative to the folder."""
    card = dict(card)
    if card["kind"] in ("title", "recap"):
        card["tiles"] = [{**t, "picture": _picture(t.get("image"))} for t in card.get("tiles") or []]
    background = None
    if card["kind"] in ("title", "end"):
        background = _paper(frame)
    elif card["kind"] in ("list", "stat"):
        background = Image.new("RGBA", (frame.w, frame.h), (*LIST_BACK, 255))
    cache: Dict[str, Any] = {}
    for f in range(frames_for(card)):
        image = background.copy() if background is not None else Image.new("RGBA", (frame.w, frame.h), (0, 0, 0, 0))
        if card["kind"] == "title":
            _title(image, card, f, cache, frame)
        elif card["kind"] == "recap":
            _recap(image, card, f, cache, frame)
        elif card["kind"] == "list":
            _list(image, card, f, cache, frame)
        elif card["kind"] == "stat":
            _stat(image, card, f, frame)
        elif card["kind"] == "pill":
            _pill(image, card, f, cache, frame)
        elif card["kind"] == "brand":
            _brand(image, f, brand or {}, cache, frame)
        elif card["kind"] == "end":
            _end(image, f, brand or {}, cache, frame)
        (image.convert("RGB") if background is not None else image).save(os.path.join(folder, f"{name}_{f:02d}.png"), compress_level=1)
    return f"{name}_%02d.png"


def _picture(data: Optional[bytes]) -> Any:
    if not data:
        return None
    try:
        with Image.open(io.BytesIO(data)) as image:
            return image.convert("RGB")
    except OSError:                                         # a picture that cannot be read: the tile without it
        return None
