"""A screenplay as shots: checked, timed, and each shot's English prompt (pure functions, no network, no database).

A shot: {camera, speaker: person|other|none, line, recording, spoken, seconds, sfx: ""|applause, shows_person, looks_at}.
The direction rules are written into every prompt here, so they hold when a screenplay forgets them: they come from the
eight mistakes of the first film made this way (2026-12-01): talking into the lens instead of to the hall, calling "you"
to the camera instead of to the man in the third row, a second stage behind him, an extra microphone, backs of heads."""

from __future__ import annotations

import json
import math
import re
from typing import Any, Dict, List, Optional, Tuple

SPEAKERS = ("person", "other", "none")
LOOKS = ("audience", "person", "camera")
SCENES = ("stage", "room")
RATIOS = {"9:16": (1080, 1920), "3:4": (1080, 1440), "1:1": (1080, 1080), "4:3": (1440, 1080), "16:9": (1920, 1080)}
LANGUAGES = {"uz": "Uzbek", "ru": "Russian", "en": "English"}
SHOTS_MAX = 10
SHOT_MIN, SHOT_MAX = 4, 30           # what the model makes, whole seconds
SILENT = (2.0, 8.0)                  # a silent shot's length in the film
LONG_LINE = 13.0                     # a longer line is better as two shots from two cameras
CHARS_A_SECOND = 16.0                # measured on a clone: 125, 163 and 229 characters were 7.58, 10.37 and 13.69 s
TAIL = 0.4                           # the shot outlasts its recording by this much
TAG = re.compile(r"\[[^\[\]]{1,40}\]")
CYRILLIC = re.compile(r"[Ѐ-ӿ]")


class PlanError(ValueError):
    pass


def bare(line: str) -> str:
    """The words without their delivery tags."""
    return " ".join(TAG.sub(" ", str(line or "")).split())


def seconds_of(line: str) -> float:
    """How long a line is expected to take."""
    return len(str(line)) / CHARS_A_SECOND + 0.3 * str(line).count("[pause]")


def shot_seconds(length: float) -> int:
    """What the model is asked for."""
    return max(SHOT_MIN, math.ceil(length + TAIL))


def listed(shots: Any) -> List[Dict[str, Any]]:
    """The shots as a list: a model sometimes sends the list as JSON text, or inside an object."""
    if isinstance(shots, str):
        try:
            shots = json.loads(shots)
        except ValueError:
            raise PlanError("shots is a list of shots (a JSON array)") from None
    if isinstance(shots, dict) and isinstance(shots.get("shots"), list):
        shots = shots["shots"]
    if not isinstance(shots, list) or not 1 <= len(shots) <= SHOTS_MAX:
        raise PlanError(f"a film has 1 to {SHOTS_MAX} shots")
    if any(not isinstance(s, dict) for s in shots):
        raise PlanError("every shot is an object")
    return shots


def shots_of(shots: Any, scene: str, language: str, recordings: Dict[str, Dict[str, Any]], most: float) -> List[Dict[str, Any]]:
    """The screenplay's shots, checked. `recordings`: the recordings a shot names (voiceover:recordings rows by file)."""
    out: List[Dict[str, Any]] = []
    for n, raw in enumerate(listed(shots), 1):
        speaker = str(raw.get("speaker") or "none").strip().lower()
        if speaker not in SPEAKERS:
            raise PlanError(f"shot {n}: speaker is person, other or none")
        camera = " ".join(str(raw.get("camera") or "").split())
        if len(camera) < 15:
            raise PlanError(f"shot {n}: describe the camera and what happens, in English")
        looks = str(raw.get("looks_at") or ("audience" if scene == "stage" else "camera")).strip().lower()
        if looks not in LOOKS:
            raise PlanError(f"shot {n}: looks_at is audience, person or camera")
        sfx = str(raw.get("sfx") or "").strip().lower()
        if sfx not in ("", "applause"):
            raise PlanError(f"shot {n}: sfx is applause or empty")
        shot: Dict[str, Any] = {"n": n, "speaker": speaker, "camera": camera, "looks_at": looks, "sfx": sfx, "line": "",
                                "shows": bool(raw["shows_person"]) if raw.get("shows_person") is not None else speaker != "other"}
        if speaker == "person" and not shot["shows"]:
            raise PlanError(f"shot {n}: the person speaks in it, so they are in the picture (a voice over other pictures is not made here)")
        line, file = " ".join(str(raw.get("line") or "").split()), str(raw.get("recording") or "").strip()
        if speaker == "none":
            if line or file:
                raise PlanError(f"shot {n}: nobody speaks in it, so it has no line")
            try:
                shot["length"] = round(min(SILENT[1], max(SILENT[0], float(raw.get("seconds") or 3))), 1)
            except (TypeError, ValueError):
                raise PlanError(f"shot {n}: seconds is a number") from None
        elif file:
            row = recordings.get(file)
            if not row:
                raise PlanError(f"shot {n}: {file[:60]} is not a recording made here")
            shot.update(recording=row["file"], line=str(row.get("text") or ""), spoken=str(row.get("spoken") or row.get("text") or ""),
                        length=float(row["seconds"]))
        else:
            if not bare(line):
                raise PlanError(f"shot {n}: a speaking shot needs its line, or a recording made before")
            if language == "uz" and CYRILLIC.search(line):
                raise PlanError(f"shot {n}: write the Uzbek line in Latin letters")
            shot.update(line=line, length=round(seconds_of(line), 1))
            if raw.get("spoken"):
                shot["spoken"] = " ".join(str(raw["spoken"]).split())
        shot["seconds"] = shot_seconds(shot["length"])
        if shot["seconds"] > SHOT_MAX:
            raise PlanError(f"shot {n} is about {shot['length']:g} s and one shot at most {SHOT_MAX}: split the line in two")
        out.append(shot)
    total = sum(s["length"] for s in out)
    if total > most:
        raise PlanError(f"a film is at most {most:g} seconds, this one is about {total:.0f}")
    return out


def advice(shots: List[Dict[str, Any]]) -> List[str]:
    """What to say about the screenplay before asking for the yes."""
    out = [f"shot {s['n']} is about {s['length']:g} s: two shots from two cameras keep the face better"
           for s in shots if s["speaker"] != "none" and s["length"] > LONG_LINE and len(shots) > 1]
    out += [f"shots {a['n']} and {b['n']} have the same camera: change the angle on the cut"
            for a, b in zip(shots, shots[1:]) if a["camera"][:24].lower() == b["camera"][:24].lower()]
    return out


# ------------------------------------------------------------------ the prompt of one shot

STAGE_LOOK = {
    "audience": "{who} talks to the seated audience in the hall: the eyes and the body are turned toward the people in front of "
                "the stage and the gaze moves across the rows. {Who} never looks into the camera lens; the camera watches from "
                "the side.",
    "person": "{who} talks to one person sitting in the audience: {who} looks straight at that person in the rows, not at the "
              "camera, with the body turned toward them. The camera is at the side of the stage, so {who} is seen in "
              "three-quarter profile looking out at the audience.",
    "camera": "{who} looks straight into the camera lens."}
ROOM_LOOK = {
    "audience": "{who} looks at the people in the room, not into the camera lens.",
    "person": "{who} looks at the other person in the scene, not at the camera, with the body turned toward them.",
    "camera": "{who} looks straight into the camera lens."}
MIC = ("The only microphone is the one described above, if any: no headset or ear-worn microphone, no microphone on the cheek, no "
       "microphone stand, podium microphone or handheld microphone. Screens and walls show no text and no logos.")
STAGE_RULES = ("Photorealistic footage of a live event. There is exactly one stage, at the front of the hall; the seated audience "
               "faces it. " + MIC + " The camera is never placed behind the audience: no backs of heads fill the foreground; wide "
               "shots are taken from the side of the hall or from the stage edge.")
ROOM_RULES = "Photorealistic footage. " + MIC


def prompt_of(film: Dict[str, Any], shot: Dict[str, Any]) -> str:
    """One shot's English prompt: the setting, its camera, who speaks and where they look, and the direction rules."""
    stage = film.get("scene") == "stage"
    who = str(film.get("person") or "").strip() or "the person from the reference photos"
    other = str(film.get("other_person") or "").strip() or ("a man in his thirties in the audience" if stage else "the other person in the scene")
    said, name = bare(shot.get("spoken") or shot.get("line") or ""), LANGUAGES.get(film.get("language") or "uz", "Uzbek")
    look = (STAGE_LOOK if stage else ROOM_LOOK)[shot.get("looks_at") or ("audience" if stage else "camera")]
    look = look.format(who=who, Who=who[:1].upper() + who[1:])
    look = look[:1].upper() + look[1:]
    lips = f'The lips move in exact sync with the provided audio reference and nothing else is said. The words are {name}, exactly: "{said}".'
    parts = [film["setting"], shot["camera"]]
    if shot["speaker"] == "person":
        parts += [f"{who[:1].upper() + who[1:]} is the one speaking.", look, lips,
                  "The hands never rise above the chin and never pass in front of the mouth."]
    elif shot["speaker"] == "other":
        parts.append(f"{other[:1].upper() + other[1:]} is the one speaking" + (", not the speaker on stage." if stage else ", not the person from the reference photos."))
        if stage:
            parts.append("The camera is on the stage, looking out over the audience toward the one who speaks: behind them are only more rows "
                         "of seated people and the back wall of the hall, no stage and no screen behind them. They look toward the stage, "
                         "not into the camera.")
        parts += [lips, "The hands stay away from the mouth."]
    else:
        parts.append("Nobody speaks in this shot: every mouth stays closed." + (" Only the quiet murmur of the hall." if stage else ""))
        if shot.get("shows") and stage:
            parts.append(STAGE_LOOK["audience"].replace("talks to", "faces").format(who=who[:1].upper() + who[1:], Who=who[:1].upper() + who[1:]))
    parts += ["One continuous shot, no cuts.", STAGE_RULES if stage else ROOM_RULES]
    return " ".join(p.strip() for p in parts if p and p.strip())


def price(shots: List[Dict[str, Any]], video: Any, lips: Any) -> Tuple[float, float]:
    """(the shots, the lip fixes) in credits. `video(seconds)` and `lips(seconds)` price one shot."""
    return (round(sum(video(s["seconds"]) for s in shots), 2),
            round(sum(lips(s["seconds"]) or 0 for s in shots if s["speaker"] != "none"), 2))


def label(film_id: Any, n: int, what: str = "") -> str:
    """A shot's name in the account's list of generations."""
    return f"film-{film_id}-{n}" + (f"-{what}" if what else "")


def caption_words(words: Any) -> List[Tuple[str, float, float]]:
    """A recording's words as voiceover:recordings gives them, whatever is missing left out."""
    out = []
    for w in words or []:
        try:
            out.append((str(w[0]), float(w[1]), float(w[2])))
        except (TypeError, ValueError, IndexError):
            continue
    return out


def ratio_of(value: Optional[str]) -> str:
    given = str(value or "9:16").strip()
    if given not in RATIOS:
        raise PlanError(f"aspect_ratio is one of {', '.join(RATIOS)}")
    return given
