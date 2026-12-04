"""What the cloned voice is given to say, and when it said each word (tools.py).

Pronunciation: the voice reads a name spelt the English way in English (a brand ending in "Academy" in the middle of an Uzbek line
came out in English, 2026-11-30), so the line is rewritten before it is sent: the company's own names from
its list (ELEVENLABS_VOICE_PRONOUNCE), then the usual abbreviations letter by letter with Uzbek letter names. Delivery
tags ([pause]) are left as they are.
Times: ElevenLabs gives each character's time. From them the words with their seconds (captions), and the phrases with
the pauses between them (where a gesture belongs). Captions show the line as it is written, never as it is said.
Pure functions over text and numbers; only `trim_tail` runs ffmpeg."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

Word = Tuple[str, float, float]                       # what is said, from, to (seconds)

TAG = re.compile(r"\[[^\[\]]{1,40}\]")
LETTERS = {"A": "a", "B": "be", "C": "se", "D": "de", "E": "e", "F": "ef", "G": "ge", "H": "ha", "I": "i", "J": "je",
           "K": "ka", "L": "el", "M": "em", "N": "en", "O": "o", "P": "pe", "Q": "qa", "R": "er", "S": "es", "T": "te",
           "U": "u", "V": "ve", "W": "ve", "X": "xa", "Y": "ye", "Z": "ze"}
CAPITALS = re.compile(r"(?<![\w'’ʼʻ])([A-Z]{2,5})(?![A-Za-z])(['’ʼ](?=[a-z]))?")
VOWELS = set("AEIOU")
# capitals with a vowel in them are usually a word said loudly ("SIZ", "YO'Q"): only these are read letter by letter
SPELLED = {"AI", "API", "CEO", "CFO", "CMO", "COO", "CTO", "ERP", "IT", "KPI", "ROI", "SEO", "UI", "UX"}
APOSTROPHES = "['’ʼ]?"
PAUSE = 0.3                                           # a gap this long between words is a pause
TAIL = 0.15                                           # the silence kept after the last word


def wordlist(text: str) -> Dict[str, str]:
    """The company's own names and how each is said: "Demo Academy = Demo Akademiya; DBA = De-Be-A" (or one a line)."""
    out: Dict[str, str] = {}
    for part in re.split(r"[;\n]", str(text or "")):
        name, eq, said = part.partition("=")
        if eq and name.strip() and said.strip():
            out[name.strip()] = said.strip()
    return out


def pronounce(text: str, names: Dict[str, str]) -> str:
    """The line as the voice must say it. A suffix after an apostrophe follows the new spelling ("Demo Academy'da" →
    "Demo Akademiyada"): the apostrophe belongs to the foreign one."""
    def spell(m: "re.Match[str]") -> str:
        word = m.group(1)
        if word not in SPELLED and VOWELS & set(word):
            return m.group(0)
        return "-".join(LETTERS[c] for c in word).capitalize()

    def plain(part: str) -> str:
        for name in sorted(names, key=len, reverse=True):
            part = re.sub(r"(?<![\w'’ʼ])" + re.escape(name) + APOSTROPHES, lambda _m, n=name: names[n], part, flags=re.I)
        return CAPITALS.sub(spell, part)

    return "".join(p if TAG.fullmatch(p) else plain(p) for p in re.split(r"(\[[^\[\]]{1,40}\])", str(text or "")))


def words(alignment: Dict[str, Any]) -> List[Word]:
    """Each spoken word with its start and end, from ElevenLabs' character times; delivery tags are not spoken."""
    out: List[Word] = []
    said, begin, end, tag = "", 0.0, 0.0, False
    chars = (alignment or {}).get("characters") or []
    starts = (alignment or {}).get("character_start_times_seconds") or []
    ends = (alignment or {}).get("character_end_times_seconds") or []
    for c, s, e in zip(chars, starts, ends):
        if c == "[":
            tag = True
        if tag:
            tag = c != "]"
            continue
        if str(c).isspace():
            if said:
                out.append((said, begin, end))
            said = ""
            continue
        if not said:
            begin = float(s)
        said, end = said + c, float(e)
    if said:
        out.append((said, begin, end))
    return out


def timeline(timed: List[Word], total: float) -> List[Dict[str, Any]]:
    """The line as phrases with their seconds and the pauses between them: {"from": 0.08, "to": 1.52, "say": "…"},
    {"pause": [1.52, 2.16]}, …"""
    out: List[Dict[str, Any]] = []
    phrase: List[Word] = []

    def close() -> None:
        if phrase:
            out.append({"from": round(phrase[0][1], 2), "to": round(phrase[-1][2], 2), "say": " ".join(w for w, _, _ in phrase)})
            phrase.clear()

    last = 0.0
    for w, s, e in timed:
        if (out or phrase) and s - last > PAUSE:
            close()
            out.append({"pause": [round(last, 2), round(s, 2)]})
        phrase.append((w, s, e))
        last = e
        if w[-1] in ".?!…":
            close()
    close()
    if out and total - last > PAUSE:
        out.append({"pause": [round(last, 2), round(total, 2)]})
    return out


def as_written(timed: List[Word], text: str, names: Dict[str, str]) -> List[Word]:
    """The same words with the same times, spelt as the line is written ("Demo Academy'da", never the "Demo Akademiyada"
    the voice was told to say): by place when the counts agree, then every name of the list put back. When they still
    disagree, the spoken form stays: a caption is never a word off."""
    written = TAG.sub("", str(text or "")).split()
    if len(written) == len(timed):
        timed = [(w, s, e) for w, (_, s, e) in zip(written, timed)]
    line = " ".join(w for w, _, _ in timed)
    for name, said in sorted(names.items(), key=lambda kv: -len(kv[1])):
        if " " in name or name.isupper():             # names and abbreviations, not an ordinary word of the list
            line = re.sub(r"(?<!\w)" + re.escape(said) + r"(\w*)",
                          lambda m, n=name: n + (f"'{m.group(1)}" if m.group(1) else ""), line, flags=re.I)
    shown = line.split()
    return [(w, s, e) for w, (_, s, e) in zip(shown, timed)] if len(shown) == len(timed) else list(timed)


def trim_tail(path: Path, ffmpeg: Optional[str]) -> None:
    """The silence ElevenLabs leaves after the last word is cut (it would be paid video seconds). Only the end, so every
    word's time stays true. Without ffmpeg, or when it fails, the recording stays as it came."""
    if not ffmpeg:
        return
    part = path.with_suffix(".trim.mp3")
    try:
        done = subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-i", str(path), "-af",
                               f"areverse,silenceremove=start_periods=1:start_threshold=-45dB:start_silence={TAIL},areverse",
                               "-c:a", "libmp3lame", "-b:a", "128k", str(part)], capture_output=True, timeout=120)
        if done.returncode == 0 and part.is_file() and part.stat().st_size > 1000:
            part.replace(path)
    except (OSError, subprocess.SubprocessError):
        pass
    finally:
        part.unlink(missing_ok=True)
