"""One clip of a long video → a finished video in the shape of the place it goes (formats.py), cut like a top podcast editor's.

- The picture: a crop on the speaker's face, cut hard by sentence between close-up, medium and now and then the whole wide shot
  (in a tall frame, on a dark blurred ground, like a shot that is mainly a title or a slide, which a crop would cut); a new face where the
  camera cuts; a gentle grade (cool shadows, warm highlights), and dark behind the words.
- The words (libass, the `subtitles` filter): a block hanging from the left edge, no outline; on a wide frame beside the speaker. Small white text, each word arriving out
  of a blur the moment it is said, and in its flow the sentence's accent: a tall condensed word (big), bold capitals (bold), a
  terracotta background behind a word (pill), or a phrase in serif italics (serif). The block leaves in a blur when the next begins.
- Cards (cards.py) cut in hard over it for about 3 s while the voice goes on, with a soft whoosh; AI videos full screen, under the words.
- The brand, when the company has one: the account's name small in a corner, a chip sliding in, and a last card of 2.6 s (the video
  runs that much longer, silent).
- The sound: the long video's own, levelled to Instagram's loudness (−14 LUFS).
"""

from __future__ import annotations

import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .cards import DISPLAY, FILES, FONTS, _font, draw_card, draw_scrim, draw_watermark, family_for, frames_for, fullscreen, lightness, plain
from .common import StudioError, ass_clean, ass_time, probe, run_ffmpeg
from .formats import VERTICAL, Frame

FPS = 30
AUDIO_KBPS = 160
MAX_BYTES = 45 * 1024 * 1024           # Telegram takes at most 50 MB from a bot: a long clip's bit rate is held to fit
CARD_SECONDS = {"title": 3.2, "list": 3.8, "stat": 2.6, "pill": 2.6, "broll": 3.6, "recap": 2.6}
BRAND_SECONDS = 3.2
END_SECONDS = 2.6
CENTER = {"x": 0.5, "y": 0.35, "h": 0.25}
TERRACOTTA_ASS = "&H4A68B0&"           # cards.TERRACOTTA in ASS's blue-green-red order
WORD_MS, LEAVE_MS = 110, 170
ACCENTS = ("big", "bold", "pill", "serif")
LEAST_EM = {"big": 140, "bold": 40, "serif": 44}       # smaller than this, an accent is no accent: it takes another row
FACES = {"Inter Medium": "Inter Medium", "Inter Bold": "Inter", "Inter SemiBold": "Inter SemiBold"}   # how libass names each


def video_kbps(seconds: float) -> int:
    """Up to 6000 kbit/s on a short clip; on a long one what fits in MAX_BYTES."""
    budget = MAX_BYTES * 8 / 1000 / max(1.0, seconds) - AUDIO_KBPS
    return max(800, min(6000, int(budget * 0.95)))


def time_cards(plan: Dict[str, Any], sentences: List[Dict[str, Any]], t0: float, length: float, brand: Optional[Dict[str, Any]],
               art: Dict[str, Optional[bytes]], videos: Dict[str, Optional[bytes]]) -> List[Dict[str, Any]]:
    """When each card shows: at its sentence's start, never over the hook or the last seconds, never over another."""
    out: List[Dict[str, Any]] = []
    for planned in plan["cards"]:
        sentence = next((s for s in sentences if s["index"] == planned["at"]), None)
        if sentence is None:
            continue
        previous = out[-1]["end"] + 0.8 if out else 0.0
        start = max(max(0.0, sentence["start"] - t0) + 0.05, previous)
        end = min(start + CARD_SECONDS[planned["kind"]], length - 0.4)
        if start < 2.8 or end - start < 1.5 or start > sentence["end"] - t0 - 0.3:
            continue
        if planned["kind"] == "broll":
            video = videos.get(planned["video"])
            if video:
                out.append({"start": start, "end": end, "broll": video})
            continue
        card = dict(planned)
        if card["kind"] == "title":
            card["tiles"] = [{"label": t["label"], "image": art.get(t["image"]) if t.get("image") else None} for t in planned["tiles"]]
        out.append({"start": start, "end": end, "card": card})
    for timed in list(out):                                 # a title's pictures stay a moment, small, when nothing follows at once
        tiles = (timed.get("card") or {}).get("tiles") or []
        start, end = timed["end"], min(timed["end"] + CARD_SECONDS["recap"], length - 0.4)
        if (timed.get("card") or {}).get("kind") == "title" and any(t.get("image") for t in tiles) and end - start >= 1.5 \
                and all(c["end"] <= start or c["start"] >= end + 0.2 for c in out):
            out.append({"start": start, "end": end, "card": {"kind": "recap", "tiles": tiles}})
    if brand:                                               # the block: the free place nearest the middle
        free = lambda t: all(t + BRAND_SECONDS + 0.5 <= c["start"] or t >= c["end"] + 0.5 for c in out)   # noqa: E731
        middle = length * 0.45
        step = 0.0
        while step < length:
            slot = next((t for t in (middle + step, middle - step) if t >= 3 and t + BRAND_SECONDS <= length - 0.5 and free(t)), None)
            if slot is not None:
                out.append({"start": slot, "end": slot + BRAND_SECONDS, "card": {"kind": "brand"}})
                break
            step += 0.5
    return sorted(out, key=lambda c: c["start"])


def _word(text: str) -> str:
    return re.sub(r"[^\w']", "", re.sub(r"[‘’ʻʼ`]", "'", text.lower()))


def find_emphasis(words: List[Dict[str, Any]], emphasis: str) -> int:
    """Where the key words are in the sentence, by its words in order; −1 when they are not there."""
    target = [t for t in (_word(x) for x in emphasis.split()) if t]
    if not target:
        return -1
    for i in range(len(words) - len(target) + 1):
        if all(_word(words[i + k]["text"]) == t for k, t in enumerate(target)):
            return i
    return -1


def _metrics(family: str, em: float) -> Dict[str, float]:
    """A font at this em: its size as ASS counts it (the height of the whole line, not the em), and where its parts sit."""
    font = _font(family, 200)
    ascent, descent = font.getmetrics()
    cap = -font.getbbox("H", anchor="ls")[1]
    return {"fs": em * (ascent + descent) / 200, "ascent": em * ascent / 200, "descent": em * descent / 200, "cap": em * cap / 200}


def _measure(text: str, family: str, em: float) -> float:
    return _font(family, 200).getlength(text) * em / 200


def _rounded_path(w: float, h: float, r: float) -> str:
    """A rounded box as an ASS drawing, from (0, 0)."""
    w, h, r = round(w), round(h), round(r)
    k = round(r * 0.45)
    return (f"m {r} 0 l {w - r} 0 b {w - k} 0 {w} {k} {w} {r} l {w} {h - r} b {w} {h - k} {w - k} {h} {w - r} {h} "
            f"l {r} {h} b {k} {h} 0 {h - k} 0 {h - r} l 0 {r} b 0 {k} {k} 0 {r} 0")


def _wrapped(run: List[Dict[str, Any]], frame: Frame = VERTICAL) -> List[List[Dict[str, Any]]]:
    """Small text in short lines, with no word left alone on the last."""
    rows: List[List[Dict[str, Any]]] = [[]]
    for w in run:
        if rows[-1] and _measure(plain(" ".join(x["text"] for x in rows[-1] + [w])), "Inter Medium", frame.small_em) > frame.wrap:
            rows.append([])
        rows[-1].append(w)
    if len(rows) > 1 and len(rows[-1]) == 1 and len(rows[-2]) > 2:
        rows[-1].insert(0, rows[-2].pop())
    return rows


def _accent_rows(words: List[Dict[str, Any]], accent: str, frame: Frame) -> List[List[Dict[str, Any]]]:
    """An accent in as few rows as keep it readable: Uzbek words are long, and three of them on one line would shrink to nothing."""
    total = sum(len(w["text"]) for w in words)
    for count in range(1, len(words) + 1):
        rows: List[List[Dict[str, Any]]] = [[]]
        used = 0
        for i, w in enumerate(words):
            if rows[-1] and len(rows) < count and (used + len(w["text"]) / 2 > total * len(rows) / count or len(words) - i <= count - len(rows)):
                rows.append([])
            rows[-1].append(w)
            used += len(w["text"])
        if count == len(words) or min(_prepare({"kind": accent, "words": row}, frame)["em"] for row in rows) >= LEAST_EM[accent]:
            break
    return rows


def _lines_of(words: List[Dict[str, Any]], at: int, count: int, accent: str, frame: Frame) -> List[Dict[str, Any]]:
    """A sentence as lines in the order they are said: small text wrapped, the accent on its own line unless it is a pill, which
    flows with the small text."""
    lines: List[Dict[str, Any]] = []
    run: List[Dict[str, Any]] = []
    def flush() -> None:
        lines.extend({"kind": "small", "words": row} for row in _wrapped(run, frame) if row)
        run.clear()
    i = 0
    while i < len(words):
        if i == at and accent != "pill":
            flush()
            lines.extend({"kind": accent, "words": row, "more": k > 0} for k, row in enumerate(_accent_rows(words[i:i + count], accent, frame)))
            i += count
            continue
        piece = words[i:i + count] if i == at else [words[i]]
        run.extend({**w, "pill": i == at} for w in piece)
        i += len(piece)
    flush()
    return lines


def _height_of(line: Dict[str, Any], frame: Frame) -> Tuple[float, float]:
    """(room above the line's baseline, room below it)."""
    if line["kind"] == "big":
        return line["cap"] + 8, 18
    if line["kind"] == "bold":
        return _metrics("Inter Bold", line["em"])["cap"] + 8, 18
    if line["kind"] == "serif":
        return _metrics(line["family"], line["em"])["cap"] + 12, 20
    cap = _metrics("Inter Medium", frame.small_em)["cap"]
    room = 12 if any(w.get("pill") for w in line["words"]) else 0   # a word on a background needs more air than the line gives
    return cap + 8 + room, frame.small_em * 1.26 - cap - 8 + room


def _prepare(line: Dict[str, Any], frame: Frame, upper: bool = True) -> Dict[str, Any]:
    """An accent's size: as big as its width allows, so it never runs off the frame."""
    width = frame.text_right - frame.text_left
    def fitted(text: str, family: str, em: int) -> int:
        while em > 30 and _measure(text, family, em) > width:
            em -= 2
        return em
    if line["kind"] == "big":
        text = plain(" ".join(w["text"] for w in line["words"])).rstrip(",;:")
        text = text.upper() if upper else text
        family = family_for(DISPLAY, text)
        em = fitted(text, family, frame.big_em)
        line.update(text=text, family=family, em=em, cap=_metrics(family, em)["cap"])
    elif line["kind"] == "bold":
        text = plain(" ".join(w["text"] for w in line["words"])).upper().rstrip(",;:")
        line.update(text=text, em=fitted(text, "Inter Bold", frame.bold_em))
    elif line["kind"] == "serif":
        text = plain(" ".join(w["text"] for w in line["words"]))
        family = family_for("Instrument Serif", text)
        line.update(family=family, em=fitted(text, family, frame.serif_em if family == "Instrument Serif" else frame.small_em + 6))
    return line


def _blocks_of(lines: List[Dict[str, Any]], frame: Frame) -> List[List[Dict[str, Any]]]:
    """Lines into blocks that read at a glance: one accent each, at most three lines of small text together (two after the accent), and
    never more than fits the band."""
    blocks: List[List[Dict[str, Any]]] = []
    current: List[Dict[str, Any]] = []
    used = 0.0
    def trailing_small() -> int:
        count = 0
        for x in reversed(current):
            if x["kind"] != "small":
                break
            count += 1
        return count
    for line in lines:
        above, below = _height_of(line, frame)
        has_accent = any(x["kind"] != "small" for x in current)
        full = used + above + below > frame.text_bottom - frame.text_top
        if line["kind"] == "small":
            full = full or trailing_small() >= (2 if has_accent else 3)
        else:
            full = full or (has_accent and not line.get("more"))
        if current and full:
            blocks.append(current)
            current, used = [], 0.0
        current.append(line)
        used += above + below
    if current:
        blocks.append(current)
    return blocks


def _reveal(ms: int, length_ms: int, soft: bool, leave_at: int) -> str:
    """A word waiting, unseen but in its place, then arriving out of a blur; and everything leaving in a blur at the end."""
    arrive = (f"\\alpha&HFF&\\blur7\\t({ms},{ms + length_ms},\\alpha&H00&\\blur0)" if soft else f"\\alpha&HFF&\\t({ms},{ms + length_ms},\\alpha&H00&)")
    return f"{arrive}\\t({leave_at},{leave_at + LEAVE_MS},\\blur12)"


def _block_events(block: List[Dict[str, Any]], start: float, end: float, line: Any, frame: Frame) -> None:
    """One block's events, all from `start` to `end`: the words wait unseen in their places, so nothing moves as they arrive."""
    length = max(0.05, end - start)
    leave_at = max(0, int((length * 1000) - LEAVE_MS))
    fade = f"\\fad(0,{LEAVE_MS})"
    left = frame.text_left
    used = sum(sum(_height_of(x, frame)) for x in block)
    top = frame.text_top if frame.text_top + used <= frame.text_bottom else max(frame.text_top - 130, frame.text_bottom - used)
    y = float(top)
    def ms(t: float) -> int:
        return max(0, round((t - start) * 1000))
    for item in block:
        above, below = _height_of(item, frame)
        baseline = y + above
        y = baseline + below
        words = item["words"]
        if item["kind"] == "big":
            m = _metrics(item["family"], item["em"])
            face = "" if item["family"] == DISPLAY else f"\\fn{item['family']}"
            line(3, start, end, "Big", f"{{\\an1\\pos({left},{baseline + m['descent']:.0f})\\fs{m['fs']:.0f}{face}{fade}{_reveal(ms(words[0]['start']), 60, False, leave_at)}}}{ass_clean(item['text'])}")
        elif item["kind"] == "bold":
            m = _metrics("Inter Bold", item["em"])
            text = ass_clean(item["text"])
            line(3, start, end, "Bold", f"{{\\an1\\pos({left},{baseline + m['descent']:.0f})\\fs{m['fs']:.0f}{fade}{_reveal(ms(words[0]['start']), 70, False, leave_at)}}}{text}")
        elif item["kind"] == "serif":
            family = item["family"]
            m = _metrics(family, item["em"])
            face = "" if family == "Instrument Serif" else f"\\fn{FACES.get(family, family)}\\i1"
            runs = "".join(f"{{{_reveal(ms(w['start']), WORD_MS, True, leave_at)}}}{ass_clean(plain(w['text']))} " for w in words)
            line(3, start, end, "Serif", f"{{\\an1\\pos({left},{baseline + m['descent']:.0f})\\fs{m['fs']:.0f}{face}{fade}}}{runs.rstrip()}")
        else:
            m = _metrics("Inter Medium", frame.small_em)
            runs = []
            pills = [k for k, w in enumerate(words) if w.get("pill")]
            for k, w in enumerate(words):
                text = ass_clean(w["text"])
                if w.get("pill"):
                    before = " ".join(x["text"] for x in words[:k])
                    air = "  " if pills[0] > 0 else " "    # a word on a background keeps its neighbours off it
                    x = left + _measure(f"{before}{air}" if before else "", "Inter Medium", frame.small_em)
                    width = _measure(w["text"], "Inter Medium", frame.small_em)
                    pad_x, pad_y = 18, 15
                    box_h = m["cap"] + pad_y * 2
                    path = _rounded_path(width + pad_x * 2, box_h, 16)
                    line(0, start, end, "Pill", f"{{\\an7\\pos({x - pad_x:.0f},{baseline - m['cap'] - pad_y:.0f})\\p1{fade}{_reveal(ms(w['start']), WORD_MS, False, leave_at)}}}{path}{{\\p0}}")
                if pills and k == pills[0] and k > 0:
                    text = f"\\h{text}"
                if pills and k == pills[-1]:
                    text = f"{text}\\h"
                runs.append(f"{{{_reveal(ms(w['start']), WORD_MS, True, leave_at)}}}{text}")
            line(2, start, end, "Small", f"{{\\an1\\pos({left},{baseline + m['descent']:.0f})\\fs{m['fs']:.0f}{fade}}}" + " ".join(runs))


def build_ass(plan: Dict[str, Any], sentences: List[Dict[str, Any]], t0: float, length: float, frame: Frame = VERTICAL) -> str:
    hook_end = min(2.6, length)
    events: List[str] = []
    def line(layer: int, start: float, end: float, style: str, text: str) -> None:
        if end - start >= 0.05:
            events.append(f"Dialogue: {layer},{ass_time(start)},{ass_time(end)},{style},,0,0,0,,{text}")
    if plan.get("hook_big"):
        small = [{"text": w, "start": 0.0} for w in str(plan.get("hook_small") or "").split()]
        hook = [{"kind": "small", "words": row} for row in _wrapped(small, frame) if row]
        hook.append(_prepare({"kind": "big", "words": [{"text": str(plan["hook_big"]), "start": 0.08}]}, frame, upper=False))
        _block_events(hook, 0.0, hook_end, line, frame)
    planned = {p["index"]: p for p in plan["sentences"]}
    for si, sentence in enumerate(sentences):
        following = sentences[si + 1] if si + 1 < len(sentences) else None
        last = min(sentence["end"] - t0 + 0.4, following["start"] - t0 if following else length)
        info = planned.get(sentence["index"]) or {}
        emphasis = info.get("emphasis") or ""
        at = find_emphasis(sentence["words"], emphasis) if emphasis else -1
        accent = info.get("accent") if info.get("accent") in ACCENTS else "big"
        count = len(emphasis.split()) if at >= 0 else 0
        words = [{**w, "start": w["start"] - t0, "end": w["end"] - t0} for w in sentence["words"]]
        blocks = _blocks_of([_prepare(x, frame) for x in _lines_of(words, at, count, accent, frame)], frame)
        for bi, block in enumerate(blocks):
            begin = block[0]["words"][0]["start"]
            finish = min(blocks[bi + 1][0]["words"][0]["start"], last) if bi + 1 < len(blocks) else last
            if finish <= hook_end or begin >= last:
                continue
            _block_events(block, max(begin, hook_end) if begin < hook_end else begin, finish, line, frame)
    style = lambda name, font, fs, shadow=2: f"Style: {name},{font},{fs:.0f},&H00FFFFFF,&H00FFFFFF,&H00000000,&H78000000,0,0,0,0,100,100,0,0,1,0,{shadow},7,0,0,0,1"   # noqa: E731
    head = ["[Script Info]", "ScriptType: v4.00+", f"PlayResX: {frame.w}", f"PlayResY: {frame.h}", "WrapStyle: 2", "ScaledBorderAndShadow: yes", "", "[V4+ Styles]",
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
            style("Small", "Inter Medium", _metrics("Inter Medium", frame.small_em)["fs"]),
            f"Style: Bold,Inter,{_metrics('Inter Bold', frame.bold_em)['fs']:.0f},&H00FFFFFF,&H00FFFFFF,&H00000000,&H78000000,-1,0,0,0,100,100,0,0,1,0,2,7,0,0,0,1",
            style("Big", DISPLAY, _metrics(DISPLAY, frame.big_em)["fs"], 3),
            f"Style: Serif,Instrument Serif,{_metrics('Instrument Serif', frame.serif_em)['fs']:.0f},&H00FFFFFF,&H00FFFFFF,&H00000000,&H78000000,0,-1,0,0,100,100,0,0,1,0,2,7,0,0,0,1",
            f"Style: Pill,Inter Medium,10,{TERRACOTTA_ASS.replace('&H', '&H00')},&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1",
            "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]
    return "\n".join([*head, *events, ""])


def _even(v: float) -> int:
    return max(2, round(v / 2) * 2)


def _even_pos(v: float) -> int:
    return max(0, int(v // 2) * 2)


def _window(sw: int, sh: int, frame: Frame, zoom: float, face: Dict[str, float]) -> Tuple[int, int, int, int]:
    """The part of the picture that fills the frame: its shape, `zoom` times closer, with the face where the frame holds it. (w, h, x, y)"""
    if sw / sh > frame.w / frame.h:
        ch = max(2, _even_pos(sh / zoom))                   # rounded down: a picture of an odd size has no pixel beyond its edge
        cw = max(2, _even_pos(min(sw, ch * frame.w / frame.h)))
    else:
        cw = max(2, _even_pos(sw / zoom))
        ch = max(2, _even_pos(min(sh, cw * frame.h / frame.w)))
    x = _even_pos(min(sw - cw, max(0, face["x"] * sw - cw * frame.face_at)))
    y = _even_pos(min(sh - ch, max(0, face["y"] * sh - ch * (0.34 if zoom > 1.01 else 0.3))))
    return cw, ch, x, y


def area_at(areas: Optional[List[Dict[str, Any]]], at: float) -> Optional[Dict[str, Any]]:
    """Where the real picture is at this moment of a video joined from parts of different shapes."""
    return next((a for a in areas or [] if a["from"] <= at < a["to"]), (areas or [None])[-1])


def window_in(area: Optional[Dict[str, Any]], sw: int, sh: int, frame: Frame, zoom: float, focus: Dict[str, float]) -> Tuple[int, int, int, int]:
    """The window inside a part's real picture (`focus` in that picture's own fractions), or inside the whole frame when there is one picture."""
    if not area:
        return _window(sw, sh, frame, zoom, focus)
    cw, ch, x, y = _window(int(area["w"]), int(area["h"]), frame, zoom, focus)
    return cw, ch, x + int(area["x"]), y + int(area["y"])


def _clip_light(video: str, t0: float, length: float, folder: str) -> float:
    """How light the clip is, from three of its frames."""
    frames = []
    for k, part in enumerate((0.2, 0.5, 0.8)):
        name = f"light{k}.png"
        try:
            run_ffmpeg(["-ss", f"{t0 + length * part:.3f}", "-i", video, "-frames:v", "1", "-vf", "scale=64:-2", name], cwd=folder)
            frames.append(os.path.join(folder, name))
        except StudioError:                                 # a frame that cannot be had counts as light: the words stay readable
            frames.append("")
    return lightness(frames)


def render_clip(video: str, clip: Dict[str, Any], sentences: List[Dict[str, Any]], plan: Dict[str, Any], shots: List[Dict[str, Any]],
                target: Path, brand: Optional[Dict[str, Any]], art: Optional[Dict[str, Optional[bytes]]] = None,
                videos: Optional[Dict[str, Optional[bytes]]] = None, frame: Frame = VERTICAL, areas: Optional[List[Dict[str, Any]]] = None) -> float:
    """Writes the video to `target`; returns its length in seconds."""
    t0 = clip["from_second"]
    length = clip["to_second"] - t0
    video = str(Path(video).resolve())                      # ffmpeg works inside a temporary folder
    seen = probe(video)
    sw, sh = seen["width"], seen["height"]
    marks = {0.0, length}
    marks |= {round(s["start"] - t0, 2) for s in sentences if 0.3 < s["start"] - t0 < length - 0.3}
    marks |= {round(s["start"], 2) for s in shots if 0.3 < s["start"] < length - 0.3}
    ordered = sorted(marks)
    bounds = [b for i, b in enumerate(ordered) if i == 0 or i == len(ordered) - 1 or b - ordered[i - 1] >= 0.6]
    cards = time_cards(plan, sentences, t0, length, brand, art or {}, videos or {})
    ending = END_SECONDS if brand and (not frame.most or length + END_SECONDS <= frame.most) else 0.0   # the last card never takes it past the platform's limit
    total = length + ending
    spoken = sum(s["end"] - s["start"] for s in shots)
    if frame.landscape and spoken and sum(s["face"]["x"] * (s["end"] - s["start"]) for s in shots) / spoken < 0.42:
        frame = frame.mirrored()                            # a speaker on the left: the words go on the right
    W, H = frame.w, frame.h
    with tempfile.TemporaryDirectory(prefix="agentco-reel-") as folder:
        os.mkdir(os.path.join(folder, "fonts"))
        for name in FILES.values():
            shutil.copy(FONTS / name, os.path.join(folder, "fonts", name))
        Path(folder, "captions.ass").write_text(build_ass(plan, sentences, t0, length, frame), encoding="utf-8")
        inputs: List[str] = ["-ss", f"{t0:.3f}", "-t", f"{length:.3f}", "-i", video]    # one reading for the picture and the sound, so they cannot part
        pieces = list(zip(bounds, bounds[1:]))
        graph: List[str] = [f"[0:v]fps={FPS}:start_time=0,tpad=stop_mode=clone:stop_duration={length + 1:.0f},split={len(pieces)}" + "".join(f"[c{i}]" for i in range(len(pieces)))]
        segments: List[str] = []
        def next_input() -> int:
            return inputs.count("-i")
        planned = {p["index"]: p for p in plan["sentences"]}
        for i, (a, b) in enumerate(pieces):
            middle = (a + b) / 2
            cut = f"[c{i}]trim=start_frame={round(a * FPS)}:end_frame={round(b * FPS)},setpts=PTS-STARTPTS"   # by frame number: nothing adds up over a long clip
            sentence = next((s for s in sentences if s["start"] <= t0 + middle <= s["end"] + 0.6), sentences[0])
            lower = any((c.get("card") or {}).get("kind") in ("pill", "brand") and c["start"] - 0.3 <= middle <= c["end"] for c in cards)
            shot = "medium" if lower else (planned.get(sentence["index"]) or {}).get("shot", "medium")   # a tag would cover the chin
            face = next((s["face"] for s in shots if s["start"] <= middle < s["end"]), shots[0]["face"] if shots else CENTER)
            tall_source = frame.landscape and sw < sh
            whole = not frame.landscape and sw > sh * 1.2 and (shot == "wide" or face.get("whole"))   # the "zoom out" moment, or a title a crop would cut
            if tall_source or whole:                            # all of the picture, on itself blurred dark
                fg_w, fg_h = (_even(H * sw / sh), H) if tall_source else (W, _even(W * sh / sw))
                fx = (_even_pos(W - fg_w - 120) if frame.words_on_left else 120) if tall_source else 0
                fy = 0 if tall_source else _even_pos(frame.strip_y - fg_h / 2)
                graph.append(f"{cut},setsar=1,split[wb{i}][wf{i}];[wb{i}]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},boxblur=30:2,eq=brightness=-0.32:saturation=0.7[wg{i}];"
                             f"[wf{i}]scale={fg_w}:{fg_h}:flags=lanczos[wc{i}];[wg{i}][wc{i}]overlay={fx}:{fy},setsar=1[s{i}]")
            else:
                zoom = 1.0 if shot == "wide" else frame.close_zoom if shot == "close" else frame.medium_zoom
                area = area_at(areas, t0 + middle)
                focus = {"x": (face["x"] * sw - area["x"]) / area["w"], "y": (face["y"] * sh - area["y"]) / area["h"]} if area else face    # the model saw the whole joined picture
                cw, ch, x, y = window_in(area, sw, sh, frame, zoom, focus)
                graph.append(f"{cut},crop={cw}:{ch}:{x}:{y},scale={W}:{H}:flags=lanczos,setsar=1[s{i}]")
            segments.append(f"[s{i}]")
        graph.append(f"{''.join(segments)}concat=n={len(segments)}:v=1:a=0,tpad=stop_mode=clone:stop_duration={ending},"
                     "eq=contrast=1.04:saturation=0.95:gamma=1.08,colorbalance=rs=-0.05:gs=-0.01:bs=0.07:rh=0.03:bh=-0.02,"
                     "vignette=angle=PI/6,unsharp=5:5:0.45:5:5:0[base]")
        graph.append(f"[0:a]loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000,aformat=sample_rates=48000:channel_layouts=stereo,apad=pad_dur={ending}[a0]")
        last = ["[base]"]
        count = [0]
        def layer(filters: str) -> None:
            out = f"[l{count[0]}]"
            count[0] += 1
            graph.append(f"{last[0]}{filters}{out}")
            last[0] = out
        sounds: List[str] = []
        def whoosh(at: float) -> None:
            k = next_input()
            inputs.extend(["-f", "lavfi", "-t", "0.6", "-i", "anoisesrc=color=pink:amplitude=0.6:sample_rate=48000"])
            graph.append(f"[{k}:a]highpass=f=400,lowpass=f=4500,afade=t=in:d=0.18,afade=t=out:st=0.18:d=0.42,volume=0.22,"
                         f"aformat=sample_rates=48000:channel_layouts=stereo,adelay={round(at * 1000)}:all=1[w{k}]")
            sounds.append(f"[w{k}]")
        def pop(at: float) -> None:
            k = next_input()
            inputs.extend(["-f", "lavfi", "-t", "0.15", "-i", "sine=frequency=1100:sample_rate=48000"])
            graph.append(f"[{k}:a]afade=t=out:st=0.01:d=0.13,volume=0.1,aformat=sample_rates=48000:channel_layouts=stereo,"
                         f"adelay={round(at * 1000)}:all=1[w{k}]")
            sounds.append(f"[w{k}]")
        for i, timed in enumerate(cards):                   # 1. AI videos: over the speaker, under the subtitles
            if not timed.get("broll"):
                continue
            name = f"broll{i}.mp4"
            Path(folder, name).write_bytes(timed["broll"])
            k = next_input()
            inputs.extend(["-i", name])
            graph.append(f"[{k}:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps={FPS},setsar=1,"
                         f"trim=duration={timed['end'] - timed['start']:.3f},setpts=PTS-STARTPTS+{timed['start']:.3f}/TB[b{i}]")
            layer(f"[b{i}]overlay=0:0:eof_action=pass")
            whoosh(timed["start"])
        scrim = next_input()                                # 2. dark behind the words, then the words: no outline to read them by
        inputs.extend(["-i", draw_scrim(folder, _clip_light(video, t0, length, folder), frame)])
        layer(f"[{scrim}:v]overlay=0:0")
        layer("subtitles=filename=captions.ass:fontsdir=fonts")     # relative names: nothing to escape in a filter
        def overlay_card(card: Dict[str, Any], start: float, seconds: float, name: str) -> None:   # 3. the cards
            pattern = draw_card(card, folder, name, brand, frame)
            k = next_input()
            inputs.extend(["-framerate", str(FPS), "-i", pattern])
            hold = max(0.0, seconds - frames_for(card) / FPS)
            leaving = "" if fullscreen(card) else f"fade=t=out:st={seconds - 0.17:.3f}:d=0.17:alpha=1,"    # full-screen cards cut in and out hard
            graph.append(f"[{k}:v]format=rgba,tpad=stop_mode=clone:stop_duration={hold:.3f},trim=duration={seconds:.3f},{leaving}setpts=PTS-STARTPTS+{start:.3f}/TB[{name}]")
            layer(f"[{name}]overlay=0:0:eof_action=pass")
            if fullscreen(card):
                whoosh(start)
            elif card["kind"] != "recap":
                pop(start)
        for i, timed in enumerate(cards):
            if timed.get("card"):
                overlay_card(timed["card"], timed["start"], timed["end"] - timed["start"], f"card{i}")
        if brand:                                           # 4. the account's name, hidden under what takes its place
            mark = draw_watermark(folder, brand, frame)
            k = next_input()
            inputs.extend(["-i", mark])
            hidden = "".join(f"*not(between(t,{c['start']:.3f},{c['end']:.3f}))" for c in cards if c.get("card") and c["card"]["kind"] != "pill")
            layer(f"[{k}:v]overlay=0:0:enable='lt(t,{length:.3f}){hidden}'")
            if ending:
                overlay_card({"kind": "end"}, length, END_SECONDS, "endcard")    # 5. the last card
        graph.append(f"{last[0]}null[v]")
        graph.append(f"[a0]{''.join(sounds)}amix=inputs={len(sounds) + 1}:normalize=0:duration=first[a]" if sounds else "[a0]anull[a]")
        kbps = video_kbps(total)
        run_ffmpeg([*inputs, "-filter_complex", ";".join(graph), "-map", "[v]", "-map", "[a]", "-t", f"{total:.3f}",
                    "-c:v", "libx264", "-preset", "slow" if kbps < 6000 else "medium", "-crf", "19", "-maxrate", f"{kbps}k",
                    "-bufsize", f"{kbps * 2}k", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", f"{AUDIO_KBPS}k",
                    "-movflags", "+faststart", "reel.mp4"], cwd=folder)
        shutil.move(os.path.join(folder, "reel.mp4"), target)
    return total
