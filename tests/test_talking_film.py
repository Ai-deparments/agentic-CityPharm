"""Films of a real person (package talking-film, docs/talking-video.md → Films): a screenplay checked and priced, one approval
for the exact words and the most credits, then voices, shots, retries, lip fixes and the cut by themselves; and what the
voice connector says (the Uzbek pronunciation, the words' seconds). Every outside service is a fake; nothing is generated."""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from agentco.bundle import client_org
from agentco.catalog import load_catalog
from agentco.resolver import resolve
from agentco.runtime import acting
from agentco.runtime.api import CompanyAPI
from agentco.runtime.engine import Engine
from agentco.runtime.llm import ScriptedLLM
from agentco.runtime.packages import search_path
from agentco.runtime.store import Store
from agentco.schema import CompanyConfig

ROOT = Path(__file__).resolve().parent.parent
MARKET = ROOT / "marketplace"
PKG = MARKET / "packages" / "talking-film"
OWNER, STAFF, GROUP = 1, 77, "-1001"
NAMES = {"Demo Academy": "Demo Akademiya", "Katta Biznes Maktabi": "Katta Biznes Maktabi", "DBA": "De-Be-A", "Academy": "Akademiya",
         "QQ Academy": "Qa-Qa Akademiya"}
SETTING = ("A large business conference hall at night. One wide stage at the front with a dark-blue LED screen showing no text. About 150 "
           "people seated in rows. The man from the reference photos wears a dark suit and one small black lapel microphone.")
OTHER = "a man in his early thirties in a grey blazer, short dark hair, standing up in the third row"
SHOTS = [
    {"camera": "Camera A: medium shot from the left wing of the stage, waist up. He walks to the centre and looks at the audience.",
     "speaker": "person", "line": "[excited] Bitta savol. [pause] Agar ertaga siz bir oyga yo'qolsangiz, biznesingiz nima bo'ladi?"},
    {"camera": "Camera B: wide low shot from the right side wall of the hall. He slowly looks across the hall.", "speaker": "none", "seconds": 4},
    {"camera": "Camera C: close-up from the right side of the stage. He points with an open palm.", "speaker": "person",
     "line": "Siz. Ha, siz. Turing-chi.", "looks_at": "person"},
    {"camera": "Camera D: on the stage, looking out over the hall toward a man who stands up.", "speaker": "other",
     "line": "Bilmadim... [pause] To'xtab qolsa kerak."},
    {"camera": "Camera E: wide low shot from the side wall. Applause begins; he smiles.", "speaker": "person",
     "line": "QQ Academy'da aynan shu tizimni quramiz.", "sfx": "applause"},
]


def _module(folder: Path, name: str):
    spec = importlib.util.spec_from_file_location(f"t_{folder.name.replace('-', '_')}_{name}", folder / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


speech = _module(MARKET / "connectors" / "elevenlabs-voice", "speech")
plan = _module(PKG, "plan")
montage = _module(PKG, "montage")


# ------------------------------------------------------------------ what the voice says

@pytest.mark.parametrize("given,want", [
    ("QQ Academy'da shuni o'rgatamiz.", "Qa-Qa Akademiyada shuni o'rgatamiz."),
    ("[excited] Demo Academy bilan o'sing!", "[excited] Demo Akademiya bilan o'sing!"),
    ("DBA jamoasi", "De-Be-A jamoasi"),
    ("CRM'ni o'rnating va KPI ni kuzating", "Se-er-emni o'rnating va Ka-pe-i ni kuzating"),
    ("SMM va AI", "Es-em-em va A-i"),
    ("[pause] Biznesingiz o'smayaptimi?", "[pause] Biznesingiz o'smayaptimi?"),
    ("SIZ emas, HAMMA! YO'Q", "SIZ emas, HAMMA! YO'Q"),                        # words said loudly are words
    ("OK, BIZNES", "OK, BIZNES"),
])
def test_names_and_abbreviations_are_said_the_uzbek_way_and_loud_words_stay_words(given, want):
    assert speech.pronounce(given, NAMES) == want


def test_the_companys_list_is_read_as_people_type_it():
    assert speech.wordlist("Demo Academy = Demo Akademiya; DBA=De-Be-A;;\n X =") == {"Demo Academy": "Demo Akademiya", "DBA": "De-Be-A"}
    assert speech.wordlist("") == {}


def alignment(*said):
    chars, starts, ends = [], [], []
    for i, (w, a, b) in enumerate(said):
        step = (b - a) / max(1, len(w))
        for k, c in enumerate(w):
            chars.append(c)
            starts.append(a + k * step)
            ends.append(a + (k + 1) * step)
        if i < len(said) - 1:
            chars.append(" ")
            starts.append(b)
            ends.append(b)
    return {"characters": chars, "character_start_times_seconds": starts, "character_end_times_seconds": ends}


def test_the_timeline_has_phrases_and_pauses_and_no_tags():
    timed = speech.words(alignment(("[excited]", 0, 0.08), ("Biznesingiz", 0.08, 0.75), ("o'smayaptimi?", 0.77, 1.52), ("[pause]", 2.08, 2.16),
                                   ("Demak,", 2.16, 2.6), ("hamma", 2.8, 3.0), ("ishni", 3.1, 3.4), ("qilyapsiz.", 3.5, 4.7)))
    assert [w for w, _, _ in timed] == ["Biznesingiz", "o'smayaptimi?", "Demak,", "hamma", "ishni", "qilyapsiz."]
    line = speech.timeline(timed, 5.2)
    assert line[0] == {"from": 0.08, "to": 1.52, "say": "Biznesingiz o'smayaptimi?"} and line[1] == {"pause": [1.52, 2.16]}
    assert line[-1] == {"pause": [4.7, 5.2]} and speech.timeline([], 3) == []


def test_captions_show_the_name_as_it_is_written_never_as_it_is_said():
    timed = [("Qa-Qa", 0.0, 0.3), ("Akademiyada", 0.3, 0.9), ("aynan", 0.9, 1.2)]
    for line in ("QQ Academy'da aynan", "Qa-Qa Akademiyada aynan"):
        assert [w for w, _, _ in speech.as_written(timed, line, NAMES)] == ["QQ", "Academy'da", "aynan"]
    assert [w for w, _, _ in speech.as_written([("De-Be-Aning", 0, 1)], "", NAMES)] == ["DBA'ning"]
    assert speech.as_written([("bir", 0, 1)], "bir ikki uch", {}) == [("bir", 0, 1)]       # counts disagree: what was said


# ------------------------------------------------------------------ the screenplay

def test_a_screenplay_becomes_timed_shots_and_a_bad_one_is_refused_with_the_reason():
    shots = plan.shots_of(json.dumps({"shots": SHOTS}), "stage", "uz", {}, 60)               # a model sends JSON text sometimes
    assert [s["speaker"] for s in shots] == ["person", "none", "person", "other", "person"]
    assert all(s["seconds"] >= 4 for s in shots) and shots[1]["length"] == 4.0 and shots[3]["shows"] is False
    assert shots[2]["looks_at"] == "person" and shots[0]["looks_at"] == "audience"
    good = {"camera": "Camera A: medium shot from the left wing", "speaker": "person", "line": "Salom."}
    for bad, why in (([], "1 to 10"), ([dict(good, camera="yaqin")], "describe the camera"), ([dict(good, line="[pause]")], "needs its line"),
                     ([dict(good, line="Салом")], "Latin"), ([dict(good, speaker="boshlovchi")], "speaker is"), ([dict(good, speaker="none")], "no line"),
                     ([dict(good, sfx="boom")], "sfx is"), ([dict(good, line="so'z " * 60)] * 5, "at most 60 seconds"),
                     ([dict(good, line="so'z " * 120)], "split the line"), ([dict(good, line="", recording="voice/x.mp3")], "not a recording"),
                     ([dict(good, shows_person=False)], "in the picture"), ("nonsense", "list of shots")):
        with pytest.raises(plan.PlanError, match=why):
            plan.shots_of(bad, "stage", "uz", {}, 60)
    kept = plan.shots_of([dict(good, line="", recording="voice/a.mp3")], "room", "uz",
                         {"voice/a.mp3": {"file": "voice/a.mp3", "seconds": 5.56, "text": "Salom.", "spoken": "Salom."}}, 60)[0]
    assert kept["seconds"] == 6 and kept["looks_at"] == "camera" and kept["line"] == "Salom."
    notes = plan.advice(plan.shots_of([dict(good, line="so'z " * 45), good], "stage", "uz", {}, 60))
    assert "two shots" in notes[0] and "same camera" in notes[1]


def test_the_direction_rules_are_in_every_prompt_whatever_the_screenplay_forgot():
    film = {"setting": SETTING, "scene": "stage", "person": "the man from the reference photos", "other_person": OTHER, "language": "uz"}
    texts = [plan.prompt_of(film, s) for s in plan.shots_of(SHOTS, "stage", "uz", {}, 60)]
    for text in texts:
        for rule in ("exactly one stage", "no headset", "never placed behind the audience", "no text and no logos", "One continuous shot"):
            assert rule in text
    assert "never looks into the camera lens" in texts[0] and 'exactly: "Bitta savol. Agar ertaga' in texts[0] and "[excited]" not in texts[0]
    assert "every mouth stays closed" in texts[1] and "audio reference" not in texts[1]
    assert "looks straight at that person in the rows" in texts[2]
    assert texts[3].count(OTHER[1:]) == 1 and "no stage and no screen behind them" in texts[3]
    assert "hands never rise above the chin" in texts[4]
    room = plan.prompt_of({**film, "scene": "room"}, plan.shots_of([SHOTS[0]], "room", "uz", {}, 60)[0])
    assert "stage," not in room.replace(SETTING, "").replace(SHOTS[0]["camera"], "") and "looks straight into the camera lens" in room


# ------------------------------------------------------------------ the company, its film and two fake systems

class Systems:
    """Higgsfield and ElevenLabs as their contracts answer, with what a test wants to go wrong."""

    def __init__(self, home: Path):
        self.home, self.calls, self.jobs, self.said = home, [], {}, {}
        self.match, self.fail_prompts, self.busy, self.left = 0.8, {}, 0, 1000.0
        (home / "data" / "kreator" / "voice").mkdir(parents=True, exist_ok=True)

    def _job(self, **row):
        job = f"00000000-0000-0000-0000-{len(self.jobs) + 1:012d}"
        self.jobs[job] = {"status": "completed", "url": f"https://cdn.example/{job}.mp4", **row}
        return job

    def make_recording(self, text, language=None, voice_id=None, spoken=None, dry_run=False):
        assert not dry_run
        name = f"voice/r{len(self.said) + 1}.mp3"
        length = round(len(text) / 16, 2)
        self.said[name] = {"file": name, "text": text, "spoken": spoken or text.replace("QQ Academy'da", "Qa-Qa Akademiyada"), "seconds": length,
                           "voice": voice_id, "words": [[w, i * 0.3, i * 0.3 + 0.25] for i, w in enumerate(plan.bare(text).split())]}
        (self.home / "data" / "kreator" / name).write_bytes(b"mp3")
        self.calls.append(("make_recording", text, voice_id))
        return {"ok": True, "file": name, "seconds": length}

    def recordings(self, limit=10, file=None):
        return {"rows": [self.said[file]]} if file in self.said else {"error": "not a recording"}

    def voices(self):
        return {"voices": [{"voice_id": "clone1", "name": "Rahbar", "kind": "clone", "standing": True},
                           {"voice_id": "will1", "name": "Will", "kind": "ready-made", "other": True}]}

    def make_sound(self, text, seconds=10, dry_run=False):
        self.calls.append(("make_sound", text))
        return {"ok": True, "file": f"sounds/made-{len(text)}.mp3"}

    def film_shot(self, prompt, seconds, voice=None, character=None, show_person=True, aspect_ratio=None, label=None, dry_run=False):
        if dry_run:
            return {"ok": True, "credits": 2.5 * seconds, "credits_lip_fix": 3.3 * seconds, "preview": "p"}
        if self.busy:
            self.busy -= 1
            return {"error": "Rate limit reached: max 6 concurrent job(s)", "busy": True}
        self.calls.append(("film_shot", label, voice, seconds, show_person))
        n = int(label.split("-")[2])
        if self.fail_prompts.get(n):
            why = self.fail_prompts[n].pop(0)
            if why:
                job = self._job(status="failed", error=why, url=None)
                return {"ok": True, "status": "in_progress", "request_id": job, "credits": 2.5 * seconds, "cost": 0.1}
        return {"ok": True, "status": "in_progress", "request_id": self._job(label=label), "credits": 2.5 * seconds, "cost": 0.1}

    def lipsync_video(self, request_id, voice, label=None, dry_run=False):
        self.calls.append(("lipsync", label, request_id))
        return {"ok": True, "status": "in_progress", "request_id": self._job(label=label), "credits": 13.2, "cost": 0.2}

    def generation_status(self, request_id):
        return {"request_id": request_id, **self.jobs[request_id]}

    def check_talking_video(self, request_id, voice, character=None, face=True):
        self.calls.append(("check", request_id, face))
        match = self.match.pop(0) if isinstance(self.match, list) else self.match
        return {"deliver": "yes", "voice": {"sound": True, "match": match, "shift_ms": 80, "verdict": "ours"},
                "face": {"checked": face, "same_person_in_frames": True, "matches_photos": "yes", "big_enough": True}, "video": {}}

    def generations(self, limit=10):
        return {"rows": [{"request_id": j, "label": r.get("label"), "credits": 10} for j, r in self.jobs.items() if r.get("label")]}

    def balance(self):
        return {"credits": self.left}

    def tools(self, *names):
        return {n: getattr(self, n) for n in names}

    def of(self, kind):
        return [c for c in self.calls if c[0] == kind]


CONFIG = {"company": {"id": "t", "name": "Demo Academy", "industry_pack": "general"},
          "people": [{"name": "Owner", "telegram_id": OWNER, "owner": True}, {"name": "Aziz", "telegram_id": STAFF, "can_ask": ["marketing"]}],
          "groups": [{"chat": GROUP, "title": "Marketing", "status": "approved", "department": "marketing"}],
          "departments": {"marketing": {"enabled": True}, "savdo": False, "taminot": False, "moliya": False, "hr": False, "bi": False},
          "connectors": {"creative": {"use": "higgsfield-mcp", "mode": "mock"}},
          "packages": {"talking-film": True, "knowledge": False}}


@pytest.fixture()
def studio(tmp_path, monkeypatch):
    home = tmp_path / "client-t"
    home.mkdir()
    (home / "company.yaml").write_text("company: {id: t, name: Demo Academy, industry_pack: general}\n", encoding="utf-8")
    (home / "company.private.yaml").write_text(json.dumps({"people": CONFIG["people"], "groups": CONFIG["groups"]}), encoding="utf-8")
    resolved = resolve(load_catalog(MARKET, company_dir=home), CompanyConfig(**CONFIG))
    assert resolved.ok, resolved.errors
    org = json.loads(json.dumps(client_org(resolved), default=str))
    engine = Engine(org, ScriptedLLM([]), Store(), packages_path=search_path(), company_dir=home)
    engine.store.execute("DELETE FROM talking_films")
    api = CompanyAPI(engine, home, owner_chat=str(OWNER))
    fake = Systems(home)
    engine.connector_tools["creative"] = fake.tools("film_shot", "lipsync_video", "generation_status", "check_talking_video", "generations", "balance")
    engine.connector_tools["voiceover"] = fake.tools("make_recording", "recordings", "voices", "make_sound")
    for cap in ("creative", "voiceover"):
        engine.org["connectors"][cap] = {**(engine.org["connectors"].get(cap) or {}), "mode": "real"}
    fake.engine, fake.api, fake.sent, fake.videos = engine, api, [], []
    engine.hub.senders["main"] = lambda chat, text, buttons: fake.sent.append((chat, text))

    def send_video(chat, path, text):
        fake.videos.append((chat, Path(path).name, text))
        return True
    engine.hub.videos["main"] = send_video
    fake.tool = engine.hub.tools["talking-film"]
    fake.provider = engine.hub.apps["talking-film"]
    package = fake.tool["make_film"].__globals__                                 # its module, reached through one of its tools
    fake.maker = package["_maker"]
    monkeypatch.setitem(package, "_hand", lambda film_id: None)                  # the tests move the films themselves

    def assemble(segments, out, work, size, room=None, extras=(), subtitles=True):
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"0" * 64)
        fake.segments, fake.assembled = segments, {"size": size, "room": room, "extras": list(extras), "subtitles": subtitles}
        return {"file": str(out), "seconds": sum(s["length"] for s in segments), "shots": len(segments), "captions": 3, "starts": []}
    monkeypatch.setattr(fake.maker.montage, "assemble", assemble)
    monkeypatch.setattr(fake.maker.montage, "fetch", lambda url, target: target)
    return fake


def start(studio, **more):
    args = {"shots": SHOTS, "setting": SETTING, "other_person": OTHER, "title": "Bir oyga yo'qolsangiz", **more}
    preview = studio.tool["make_film"](**args, dry_run=True)
    assert preview.get("ok"), preview
    with acting.calling("marketing.montage", 5, "Owner", lang="uz"):
        made = studio.tool["make_film"](**{**args, **preview.get("pinned", {})})
    assert made.get("ok"), made
    return made["film"], preview


def run(studio, film_id, steps=8):
    for _ in range(steps):
        if studio.maker.step(film_id) in ("done", "failed", "stopped", None):
            break
    return studio.maker.films.get(film_id)


def test_ammor_gets_the_films_and_every_paid_one_waits_for_a_person():
    cat = load_catalog(MARKET)
    org = resolve(cat, CompanyConfig(**CONFIG))
    assert {"talking-film:make_film", "talking-film:film_estimate", "talking-film:film_again"} <= set(org.agents["marketing.montage"].tools)
    assert not any(t.startswith("talking-film:") for a in org.agents.values() if a.id != "marketing.montage" for t in a.tools)
    tools = {t.name: t for t in cat.packages["talking-film"].tools}
    assert {n for n, t in tools.items() if t.write} == {"make_film", "film_again"}
    assert all(tools[n].preview and tools[n].approval is not False for n in ("make_film", "film_again"))
    shot = next(t for t in cat.capabilities["creative"].tools if t.name == "film_shot")
    assert shot.write and shot.approval is not False and not any("creative:film_shot" in a.tools for a in org.agents.values())


def test_the_price_and_every_word_are_in_the_approval_and_nothing_is_made_before_it(studio):
    est = studio.tool["film_estimate"](SHOTS, SETTING)
    assert est["credits_most"] > est["credits"] > 0 and est["balance"] == 1000 and est["enough"] is True and len(est["shots"]) == 5
    preview = studio.tool["make_film"](SHOTS, SETTING, other_person=OTHER, dry_run=True)
    assert preview["credits"] == est["credits_most"] and f"{est['credits_most']:g}" in preview["preview"] and "Balans: 1000" in preview["preview"]
    for shot in SHOTS:
        assert not shot.get("line") or f"«{shot['line']}»" in preview["preview"]
    studio.left = 10
    assert "BALANS YETMAYDI" in studio.tool["make_film"](SHOTS, SETTING, dry_run=True)["preview"]
    assert not studio.calls and studio.maker.films.get() is None
    for shots, setting, why in ((SHOTS, "short", "describe the place"), ([], SETTING, "1 to 10"), ([{"camera": "x", "speaker": "person"}], SETTING, "describe the camera")):
        assert why in studio.tool["film_estimate"](shots, setting)["error"]


def test_a_film_is_made_by_itself_and_comes_to_the_chat_with_our_recordings_as_its_voices(studio):
    film_id, _ = start(studio)
    film = run(studio, film_id)
    assert film["stage"] == "done", film
    assert [c[2] for c in studio.of("make_recording")] == [None, None, "will1", None]           # the other one has their own voice
    assert len(studio.of("film_shot")) == 5 and all(c[4] for c in studio.of("film_shot") if c[1] != f"film-{film_id}-4-try1")
    assert [c[2] for c in studio.of("check")] == [True, True, False, True]                      # somebody else's face is not judged by the sheet
    assert not studio.of("lipsync") and {s["lip"] for s in film["shots"] if s["speaker"] != "none"} == {"ours"}
    voices = [s["voice"] for s in studio.segments]
    assert voices[1] is None and voices[0].name == "r1.mp3" and studio.segments[0]["offset"] == pytest.approx(0.08)
    assert studio.segments[4]["words"][0][0] == "QQ"                                            # captions: as it is written
    assert studio.assembled["size"] == (1080, 1920) and studio.assembled["subtitles"] and studio.assembled["extras"][0][1] == 4
    assert [v[:2] for v in studio.videos] == [("owner", f"film-{film_id}.mp4")]
    assert "5 kadr" in studio.videos[0][2] and f"film-{film_id}.mp4" in studio.videos[0][2] and film["spent"] <= film["most"]
    spent = sum(c[3] * 2.5 for c in studio.of("film_shot"))
    assert film["spent"] == pytest.approx(spent)
    status = studio.tool["film_status"]()
    assert status["stage"] == "done" and status["file"] == f"film-{film_id}.mp4" and len(status["shots"]) == 5


def test_a_mouth_that_drifted_is_fixed_inside_the_approved_credits_and_said(studio):
    studio.match = [0.4, 0.8, 0.8, 0.8]
    film_id, _ = start(studio)
    film = run(studio, film_id)
    assert film["stage"] == "done" and len(studio.of("lipsync")) == 1
    assert film["shots"][0]["lip"] == "fixed" and studio.segments[0]["offset"] == 0.0
    assert "Lab tuzatildi: 1-kadr" in studio.videos[0][2]
    poor = start(studio)[0]                                                                      # no room left for the fix
    studio.match = [0.4, 0.8, 0.8, 0.8]
    kept = studio.maker.films.get(poor)
    kept["most"] = round(sum(kept["rate"] * s["seconds"] for s in kept["shots"]) + 1, 2)
    studio.maker.films.save(kept)
    studio.maker.films.release(poor)
    film = run(studio, poor)
    assert film["stage"] == "done" and film["shots"][0]["lip"] == "unfixed" and film["spent"] <= film["most"]
    assert "1-kadr (tuzatilmadi)" in studio.videos[-1][2]


def test_a_failed_shot_is_tried_again_and_after_three_the_film_stops_and_goes_on_later(studio):
    studio.fail_prompts = {2: ["server error", None]}
    film = run(studio, start(studio)[0], steps=16)
    assert film["stage"] == "done" and len([c for c in studio.of("film_shot") if c[1].split("-")[2] == "2"]) == 2
    studio.calls.clear()
    studio.fail_prompts = {3: ["a", "b", "c"]}
    film_id, _ = start(studio)
    film = run(studio, film_id, steps=20)
    assert film["stage"] == "failed" and film["shots"][2]["state"] == "failed" and film["spent"] <= film["most"]
    assert "3-kadr chiqmadi" in studio.sent[-1][1] and "davom ettir" in studio.sent[-1][1]
    again = studio.tool["film_again"](dry_run=True)
    assert again["pinned"] == {"film": film_id, "credits_most": again["credits"]} and "3-kadr" in again["preview"] and "1. «" not in again["preview"]
    before = len(studio.of("film_shot"))
    assert studio.tool["film_again"](film=film_id)["ok"]
    film = run(studio, film_id)
    assert film["stage"] == "done" and len(studio.of("film_shot")) == before + 1                 # only the failed one was made


def test_one_lost_answer_never_pays_for_a_shot_again(studio):
    film_id, _ = start(studio)
    studio.maker.step(film_id)
    lost = {"n": 0}
    real = studio.engine.connector_tools["creative"]["generation_status"]

    def status(request_id):
        lost["n"] += 1
        return {"request_id": request_id, "status": "failed", "error": "the tool failed"} if lost["n"] <= 5 else real(request_id)
    studio.engine.connector_tools["creative"]["generation_status"] = status
    film = run(studio, film_id)
    assert film["stage"] == "done" and len(studio.of("film_shot")) == 5 and not any(s.get("tries") for s in film["shots"])


def test_the_accounts_own_limit_for_a_day_is_kept_before_anyone_is_asked(studio):
    studio.engine.connector_tools["creative"]["film_shot"] = lambda **k: {**studio.film_shot(**k), "credits_left_today": 100}
    assert "100 are left of the account's own limit" in studio.tool["make_film"](SHOTS, SETTING, dry_run=True)["error"]
    assert "refused" in studio.tool["film_estimate"](SHOTS, SETTING)


def test_the_approved_number_holds_when_prices_rise_before_it_runs(studio):
    preview = studio.tool["make_film"](SHOTS, SETTING, dry_run=True)
    assert "leave conversation and credits_most" in studio.tool["make_film"](SHOTS, SETTING, credits_most=9999, dry_run=True)["error"]
    studio.engine.connector_tools["creative"]["film_shot"] = lambda **k: {"ok": True, "credits": 9 * k["seconds"], "credits_lip_fix": None} \
        if k.get("dry_run") else studio.film_shot(**k)
    made = studio.tool["make_film"](SHOTS, SETTING, **preview["pinned"])
    assert made["credits_most"] == preview["credits"] and studio.maker.films.get()["most"] == preview["credits"]


def test_the_voices_and_their_quota_are_checked_before_anyone_is_asked(studio):
    voices = studio.voices()
    studio.engine.connector_tools["voiceover"]["voices"] = lambda: {**voices, "characters_used": 9990, "characters_limit": 10000}
    assert "10 left this month" in studio.tool["film_estimate"](SHOTS, SETTING)["error"]
    studio.engine.connector_tools["voiceover"]["voices"] = lambda: {"voices": [dict(v, standing=False, other=False) for v in voices["voices"]]}
    assert "whose voice" in studio.tool["film_estimate"](SHOTS, SETTING)["error"]
    assert "somebody else speaks" in studio.tool["make_film"](SHOTS, SETTING, voice="clone1", dry_run=True)["error"]
    studio.engine.connector_tools["voiceover"]["voices"] = lambda: {"error": "ElevenLabs HTTP 401: invalid key"}
    assert "HTTP 401" in studio.tool["film_estimate"](SHOTS, SETTING)["error"]


def test_content_the_account_refuses_is_not_tried_again(studio):
    studio.fail_prompts = {2: ["Higgsfield flagged it as someone's protected content", "x", "y"]}
    film = run(studio, start(studio)[0], steps=16)
    assert film["stage"] == "failed" and len([c for c in studio.of("film_shot") if c[1].split("-")[2] == "2"]) == 1


def test_a_busy_account_is_waited_for_without_using_a_try(studio):
    studio.busy = 3
    film = run(studio, start(studio)[0], steps=14)
    assert film["stage"] == "done" and not any(s.get("tries") for s in film["shots"])


def test_at_most_five_generations_at_once(studio):
    film_id, _ = start(studio, shots=[dict(SHOTS[0], camera=f"Camera {i}: medium shot from the stage", line="Qisqa gap.") for i in range(8)])
    studio.engine.connector_tools["creative"]["generation_status"] = lambda request_id: {"request_id": request_id, "status": "in_progress"}
    studio.maker.step(film_id)
    studio.maker.step(film_id)
    assert len(studio.of("film_shot")) == 5


def test_a_start_cut_off_by_a_restart_is_found_and_never_paid_twice(studio):
    film_id, _ = start(studio)
    studio.maker.step(film_id)
    film = studio.maker.films.get(film_id)
    label = plan.label(film_id, 1, "try1")
    assert any(r.get("label") == label for r in studio.jobs.values())
    film["shots"][0].update(state="starting")                                                    # the process died before the answer was kept
    film["shots"][0].pop("job", None)
    studio.maker.films.save(film)
    studio.maker.films.release(film_id)
    film = run(studio, film_id)
    assert film["stage"] == "done" and len([c for c in studio.of("film_shot") if c[1] == label]) == 1


def test_frozen_stopped_and_limits_hold(studio):
    film_id, _ = start(studio)
    studio.maker.frozen = lambda: {"since": "now"}
    assert studio.maker.step(film_id) == "new" and not studio.calls                               # nothing new while frozen
    studio.maker.frozen = lambda: None
    assert studio.tool["stop_film"]()["ok"] and studio.maker.step(film_id) is None and not studio.calls
    assert studio.tool["film_again"](film=film_id)["ok"] and run(studio, film_id)["stage"] == "done"
    app = studio.provider
    app.config.update(max_credits=50)
    assert "limit of 50" in studio.tool["make_film"](SHOTS, SETTING, dry_run=True)["error"]
    app.config.update(max_credits=300)
    most, spent = studio.tool["film_estimate"](SHOTS, SETTING)["credits_most"], studio.maker.films.get()["spent"]
    app.config.update(daily_credits=most + spent - 1)                                             # what was made today counts
    assert "today's limit" in studio.tool["make_film"](SHOTS, SETTING, dry_run=True)["error"]
    app.config.update(daily_credits=most + spent)
    assert studio.tool["make_film"](SHOTS, SETTING, dry_run=True)["ok"]


def test_recordings_longer_than_expected_need_a_new_yes_before_any_credit(studio):
    real = studio.make_recording

    def slow(text, **kw):
        out = real(text, **kw)
        studio.said[out["file"]]["seconds"] = out["seconds"] = 12.0
        return out
    studio.engine.connector_tools["voiceover"]["make_recording"] = slow
    film_id, _ = start(studio, shots=[SHOTS[2], SHOTS[1]])
    film = run(studio, film_id)
    assert film["stage"] == "failed" and film["spent"] == 0 and not studio.of("film_shot") and "uzun chiqdi" in studio.sent[-1][1]


def test_a_single_shot_from_a_recording_made_before_is_one_talking_video(studio):
    made = studio.make_recording("Biznesdagi eng katta xato haqida gapiramiz.")
    studio.calls.clear()
    film_id, preview = start(studio, shots=[{"camera": "Chest-up, his face fills 28 percent of the frame height.", "speaker": "person",
                                             "recording": made["file"]}], scene="room", title="")
    assert "Biznesdagi eng katta xato" in preview["preview"]
    film = run(studio, film_id)
    assert film["stage"] == "done" and not studio.of("make_recording") and not studio.of("make_sound")
    assert studio.assembled["subtitles"] is False and studio.assembled["room"] is None and "Video tayyor" in studio.videos[-1][2]
    recut = studio.tool["film_again"](captions=True, dry_run=True)
    assert recut["credits"] == 0 and "kredit ketmaydi" in recut["preview"]
    assert studio.tool["film_again"](film=film_id, captions=True)["ok"]
    assert run(studio, film_id)["stage"] == "done" and studio.assembled["subtitles"] is True and len(studio.of("film_shot")) == 1


def test_the_film_goes_only_to_the_chat_it_was_asked_in(studio, monkeypatch):
    from agentco.apps.conversations.models import Chat, Conversation
    store = studio.engine.store
    with store.using() as alias:
        chat = Chat.objects.db_manager(alias).create(front="main", external_id=GROUP, kind="group")
        conv = Conversation.objects.db_manager(alias).create(chat=chat, agent="marketing.montage")
    monkeypatch.setattr(studio.engine, "conversation", lambda: conv.id)
    film_id, preview = start(studio)
    assert preview["pinned"] == {"conversation": conv.id, "credits_most": preview["credits"]}
    assert "leave conversation" in studio.tool["make_film"](SHOTS, SETTING, conversation=conv.id + 1, dry_run=True)["error"]
    assert run(studio, film_id)["stage"] == "done" and studio.videos[-1][0] == GROUP


def test_a_package_sends_only_a_video_it_made_and_only_where_it_may(studio, tmp_path):
    app = studio.provider
    out = studio.home / "video" / "out"
    out.mkdir(parents=True, exist_ok=True)
    (out / "film-9.mp4").write_bytes(b"0")
    (studio.home / ".env").write_text("X=1", encoding="utf-8")
    assert app.send_video(GROUP, out / "film-9.mp4", "tayyor") and app.send_video(str(STAFF), out / "film-9.mp4", "tayyor")
    assert studio.videos[-1] == (str(STAFF), "film-9.mp4", "tayyor")
    before = len(studio.videos)
    assert app.send_video("-999", out / "film-9.mp4", "x") is False and app.send_video("555", out / "film-9.mp4", "x") is False
    assert app.send_video("owner", studio.home / ".env", "matn") is False and len(studio.videos) == before
    assert studio.sent[-1] == ("owner", "matn")                                                  # the words still go
    studio.engine.hub.videos.clear()
    assert app.send_video("owner", out / "film-9.mp4", "matn2") is False and studio.sent[-1][1] == "matn2"


def test_the_bot_sends_the_file_with_its_words_and_says_when_it_could_not(monkeypatch):
    from agentco.runtime.telegram import TelegramGateway
    told = []
    bot = SimpleNamespace(_chat_for=lambda t: None if t == "nobody" else t, send=lambda chat, text: told.append((chat, text)),
                          engine=SimpleNamespace(store=SimpleNamespace(audit=lambda *a: told.append(a[1]))))
    for went, want, said in ((True, True, []), (False, True, [("-1001", "tayyor")]), (None, False, [])):
        told.clear()
        bot._send_studio = lambda chat, item, caption, extra, went=went: went
        assert TelegramGateway.send_video(bot, "-1001", "/x/film-1.mp4", "tayyor") is want and told == said
    assert TelegramGateway.send_video(bot, "nobody", "/x/film-1.mp4", "tayyor") is False and told == ["undeliverable"]


def test_without_the_two_systems_it_says_which_is_missing(studio):
    studio.engine.connector_tools["creative"].pop("film_shot")
    assert "Higgsfield" in studio.tool["film_estimate"](SHOTS, SETTING)["error"]


# ------------------------------------------------------------------ the cut, with real ffmpeg on made-up clips

def test_captions_light_one_word_at_a_time_and_never_stack():
    text, n = montage.captions([{"speaker": "person", "offset": 1.0, "words": [("Bitta", 0.1, 0.5), ("savol.", 0.5, 1.0), ("{QQ}", 1.2, 1.4)]},
                                {"speaker": "other", "offset": 2.3, "words": [("Bilmadim", 0.0, 0.4)]}], (1080, 1920))
    lines = [x for x in text.splitlines() if x.startswith("Dialogue")]
    assert n == len(lines) == 4 and "PlayResX: 1080" in text and "{QQ}" not in text
    assert lines[0].count("\\c&H0000E1FF&") == 1 and ",other," in lines[3]
    ends = [x.split(",")[2] for x in lines]
    starts = [x.split(",")[1] for x in lines]
    assert all(e <= s for e, s in zip(ends, starts[1:]))


def _ffmpeg():
    from agentco.audio import ffmpeg
    return ffmpeg()


@pytest.mark.skipif(not _ffmpeg(), reason="no ffmpeg here")
def test_the_film_is_cut_to_size_with_its_sound_and_captions(tmp_path):
    exe = _ffmpeg()
    clips = []
    for i, colour in enumerate(("navy", "darkgreen")):
        clip = tmp_path / f"c{i}.mp4"
        subprocess.run([exe, "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"color=c={colour}:s=360x640:d=3:r=25", "-c:v", "libx264",
                        "-pix_fmt", "yuv420p", str(clip)], check=True, timeout=120)
        clips.append(clip)
    voice = tmp_path / "v.mp3"
    subprocess.run([exe, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=220:duration=1.5", str(voice)], check=True, timeout=120)
    got = montage.assemble([{"video": clips[0], "length": 2.0, "voice": voice, "speaker": "person", "words": [("Bitta", 0.1, 0.5), ("savol.", 0.5, 1.2)]},
                            {"video": clips[1], "length": 1.5, "voice": None, "speaker": "none", "words": []}],
                           tmp_path / "out" / "film.mp4", tmp_path / "work", (360, 640), room=None, extras=[(voice, 1, 0.5)])
    film = Path(got["file"])
    shown = subprocess.run([exe, "-hide_banner", "-i", str(film)], capture_output=True, text=True, encoding="utf-8", errors="replace").stderr
    assert "360x640" in shown and "Audio:" in shown and abs(got["seconds"] - 3.5) < 0.3 and got["captions"] == 2
    assert not list((tmp_path / "work").glob("part*.mp4")) and os.path.getsize(film) > 5000


@pytest.mark.skipif(not _ffmpeg(), reason="no ffmpeg here")
def test_the_silence_after_the_last_word_is_cut_and_a_short_line_is_padded_for_the_model(tmp_path):
    exe = _ffmpeg()
    mp3 = tmp_path / "v.mp3"
    subprocess.run([exe, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=220:duration=1.2", "-af", "apad=whole_dur=3", str(mp3)],
                   check=True, timeout=120)
    before = montage.seconds(mp3)
    speech.trim_tail(mp3, exe)
    after = montage.seconds(mp3)
    assert 1.1 < after < 1.8 < before
    quality = _module(MARKET / "connectors" / "higgsfield-mcp", "quality")
    long = quality.padded(mp3, 2.3, tmp_path / "padded")
    assert 2.2 < montage.seconds(long) < 2.6 and quality.padded(mp3, 2.3, tmp_path / "padded") == long
    assert montage.seconds(mp3) == after                                                         # the recording itself stays
    speech.trim_tail(mp3, None)                                                                  # no ffmpeg: it stays as it came
    assert montage.seconds(mp3) == after
