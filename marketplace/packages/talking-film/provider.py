"""The talking-film package: films of a real person in their own cloned voice (docs/talking-video.md → Films).

Its tools price a screenplay, start a film once a person approved it, say where it stands and go on with one that stopped.
A minute job hands the open films to one worker thread (a montage takes minutes: never in the scheduler's own thread, which
reminders and follow-ups share), which moves each a step further (films.py) and sends the finished one to the chat it was
asked in (App.send_video). Higgsfield and ElevenLabs are asked only through the `creative` and `voiceover` contracts of the
connectors the runtime already loaded: the account's sign-in is never opened a second time."""

from __future__ import annotations

import importlib.util
import json
import math
import queue
import shutil
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

HERE = Path(__file__).resolve().parent
KEEP_DAYS = 14                    # a film's shots are kept this long, so a re-cut or a remade shot needs no second download
MARGIN = 1.15                     # a line may come out this much longer than its letters say
_work: "queue.Queue[int]" = queue.Queue()
_waiting: set = set()
_worker: Optional[threading.Thread] = None
_maker: Any = None


def _load(name: str):
    spec = importlib.util.spec_from_file_location(f"agentco_pkg_talking_film_{name}", HERE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


def _run() -> None:
    while True:
        film_id = _work.get()
        _waiting.discard(film_id)
        try:
            _maker.step(film_id)
        except Exception:  # noqa: BLE001 — one film's trouble never stops the worker; its row stays and is tried again
            pass
        finally:
            _work.task_done()


def _hand(film_id: int) -> None:
    if film_id not in _waiting:
        _waiting.add(film_id)
        _work.put(film_id)


TEXTS = {
    "film": {"uz": "Film{title}: {shots} kadr, ~{sec:.0f} soniya, {ratio}. Narxi {video:g} kredit, lab tuzatish va qayta urinish bilan ko'pi bilan {most:g}.",
             "ru": "Фильм{title}: {shots} кадр., ~{sec:.0f} с, {ratio}. Цена {video:g} кредитов, с исправлением губ и повторами не больше {most:g}.",
             "en": "Film{title}: {shots} shots, ~{sec:.0f} s, {ratio}. {video:g} credits, at most {most:g} with lip fixes and retries."},
    "again": {"uz": "Film #{id}: {shots}-kadr qayta yasaladi. Yana ko'pi bilan {most:g} kredit.",
              "ru": "Фильм #{id}: кадры {shots} заново. Ещё не больше {most:g} кредитов.",
              "en": "Film #{id}: shots {shots} made again. At most {most:g} more credits."},
    "recut": {"uz": "Film #{id}: tayyor kadrlardan qayta yig'iladi (kredit ketmaydi).", "ru": "Фильм #{id}: собрать заново из готовых кадров (без кредитов).",
              "en": "Film #{id}: cut again from its finished shots (no credits)."},
    "left": {"uz": " Balans: {left:g}.", "ru": " Баланс: {left:g}.", "en": " Balance: {left:g}."},
    "short": {"uz": " BALANS YETMAYDI.", "ru": " НЕ ХВАТАЕТ КРЕДИТОВ.", "en": " NOT ENOUGH CREDITS."},
    "silent": {"uz": "jim", "ru": "без слов", "en": "silent"},
    "other": {"uz": "boshqa odam", "ru": "другой человек", "en": "another person"},
    "started": {"uz": "Film #{id} boshlandi: ovozlar, {shots} kadr, tekshiruv va montaj o'zi bo'ladi. {minutes} daqiqada shu chatga o'zi keladi.",
                "ru": "Фильм #{id} начат: записи, {shots} кадр., проверка и монтаж сами. Через {minutes} минут придёт в этот чат сам.",
                "en": "Film #{id} is started: the voices, {shots} shots, the checks and the cut happen by themselves. It comes to this chat by itself in {minutes} minutes."},
}


def register(app):
    global _worker, _maker
    from agentco.runtime import acting, clock

    plan, montage, films_mod = _load("plan"), _load("montage"), _load("films")
    app.migrate(films_mod.TABLES)
    films = films_mod.Films(app.store)
    cfg = app.config or {}

    def number(name: str, default: float) -> float:
        try:
            return float(cfg.get(name) if cfg.get(name) not in (None, "") else default)
        except (TypeError, ValueError):
            return default

    def lang() -> str:
        return str(acting.language(app.engine.reader_lang()) or "uz")

    def text(key: str, **values: Any) -> str:
        return TEXTS[key].get(lang(), TEXTS[key]["uz"]).format(**values)

    def connected(cap: str) -> Dict[str, Any]:
        return app.engine.connector_tools.get(cap) or {}

    def call(cap: str, tool: str, **args: Any) -> Dict[str, Any]:
        fn = connected(cap).get(tool)
        if fn is None:
            raise RuntimeError(f"{cap}:{tool} is not connected")
        out = fn(**args)
        return out if isinstance(out, dict) else {"error": str(out)[:200]}

    def send(film: Dict[str, Any], path: Optional[Path], words: str) -> None:
        """To the chat the film was asked in."""
        chat, front = "owner", "main"                     # the owner when that chat is gone, not approved any more or an app's
        rows = app.store.query("SELECT ch.front, ch.kind, ch.external_id FROM conversations c JOIN chats ch ON ch.id = c.chat_id "
                               "WHERE c.id = %s", (film["conversation"],)) if film.get("conversation") else []
        if rows and (rows[0]["kind"] == "private" or (rows[0]["kind"] == "group" and any(
                g["chat"] == str(rows[0]["external_id"]) and g["front"] == rows[0]["front"] for g in app.hub.company_groups()))):
            chat, front = str(rows[0]["external_id"]), str(rows[0]["front"])
        if path is not None:
            app.send_video(chat, path, words, front=front)
        elif chat == "owner" or chat.startswith("-"):
            app.post(chat, words, front=front)
        else:
            app.tell(chat, words, front=front)

    def count(film: Dict[str, Any], answer: Dict[str, Any]) -> None:
        """A generation's price in the company's spending, when the company set what a credit costs."""
        if answer.get("cost"):
            connector = ((app.org.get("connectors") or {}).get("creative") or {}).get("connector", "creative")
            app.store.record_usage(film.get("agent") or "package:talking-film", f"creative:{connector}", {}, float(answer["cost"]))

    _maker = films_mod.Maker(films, call, send, plan, montage, Path(app.company_dir or "."), frozen=lambda: app.store.frozen(), count=count,
                             log=app.log)
    if _worker is None or not _worker.is_alive():
        _worker = threading.Thread(target=_run, name="talking-film", daemon=True)
        _worker.start()
    fresh = {"start": True}

    @app.schedule("* * * * *")
    def tick():
        """Every minute: the films still being made, each handed to the worker (None: nothing to say in the log)."""
        if fresh.pop("start", None):
            films.release_all()
        ids = films.open()
        for film_id in ids:
            _hand(film_id)
        return None

    @app.schedule("daily@05:05")
    def clean():
        """The shots of films older than KEEP_DAYS (the films themselves stay as the studio's other videos do)."""
        folder, gone = Path(app.company_dir or ".") / "video" / "films", 0
        for old in folder.iterdir() if folder.is_dir() else []:
            if old.is_dir() and old.stat().st_mtime < time.time() - KEEP_DAYS * 86400 and int(old.name if old.name.isdigit() else 0) not in films.open():
                shutil.rmtree(old, ignore_errors=True)
                gone += 1
        return f"talking-film: the shots of {gone} old film(s) deleted" if gone else None

    # ------------------------------------------------------------------ planning and price
    def ready() -> Optional[str]:
        for cap, tool, where in (("creative", "film_shot", "the Higgsfield account"), ("voiceover", "make_recording", "ElevenLabs (cloned voice)")):
            if tool not in connected(cap):
                return f"films need {where}: Connections → {where}"
        return None

    def planned(shots: Any, setting: str, scene: Optional[str], language: Optional[str], aspect_ratio: Optional[str],
                other_voice: Optional[str], character: Optional[str] = None, voice: Optional[str] = None) -> Dict[str, Any]:
        scene, language = str(scene or "stage").strip().lower(), str(language or "uz").strip().lower()
        if scene not in plan.SCENES:
            raise plan.PlanError("scene is stage (an audience in a hall) or room (anywhere else)")
        if language not in plan.LANGUAGES:
            raise plan.PlanError("language is uz, ru or en")
        listed = plan.listed(shots)
        recordings = {}
        for name in {str(s.get("recording") or "").strip() for s in listed} - {""}:
            row = (call("voiceover", "recordings", file=name).get("rows") or [None])[0]
            if row:
                recordings[name] = row
        out = plan.shots_of(listed, scene, language, recordings, number("max_seconds", 60))
        said = [s for s in out if s["speaker"] != "none" and not s.get("recording")]
        if said:                                          # the voices and their quota, before anyone is asked for a yes
            account = call("voiceover", "voices")
            if account.get("error"):
                raise plan.PlanError(str(account["error"]))
            voices = account.get("voices") or []
            if any(s["speaker"] == "person" for s in said) and not voice and not any(v.get("standing") for v in voices):
                raise plan.PlanError("whose voice? Set the standing voice on the Connections page (ElevenLabs), or give voice")
            if any(s["speaker"] == "other" for s in said) and not other_voice:
                other_voice = next((v["voice_id"] for v in voices if v.get("other")), None)
                if not other_voice:
                    names = ", ".join(f"{v['name']} ({v['voice_id']})" for v in voices if v.get("kind") != "clone")[:300]
                    raise plan.PlanError("somebody else speaks in it: give other_voice, the voice ID of a ready-made voice, or set it on the "
                                         f"Connections page (ElevenLabs). Voices: {names or 'none'}")
            need, limit, used = sum(len(s["line"]) for s in said), account.get("characters_limit"), account.get("characters_used")
            if limit is not None and used is not None and need > limit - used:
                raise plan.PlanError(f"the lines are about {need} characters and the ElevenLabs plan has {max(0, limit - used)} left this month")
        if len(str(setting or "").strip()) < 30:
            raise plan.PlanError("describe the place, the light and the clothes once, in English (setting): every shot shares it")
        return {"shots": out, "setting": " ".join(str(setting).split()), "scene": scene, "language": language,
                "aspect_ratio": plan.ratio_of(aspect_ratio), "other_voice": other_voice, "character": str(character or "").strip() or None}

    def rates(shots: List[Dict[str, Any]], film: Dict[str, Any]) -> Tuple[float, Optional[float], Optional[float]]:
        """Credits a second for a shot and for its lip fix, from the account's own prices of these lengths, and what is left
        of the account's own limit for a day (None: it has none)."""
        per, lips, left = [], [], None
        for secs in sorted({s["seconds"] for s in shots}):
            out = call("creative", "film_shot", prompt="One shot of the film.", seconds=secs, show_person=any(s["shows"] for s in shots),
                       aspect_ratio=film["aspect_ratio"], dry_run=True, **({"character": film["character"]} if film.get("character") else {}))
            if out.get("error"):
                raise plan.PlanError(str(out["error"]))
            if out.get("demo"):                           # an example's price, said as demo
                per.append(2.5)
                lips.append(3.3)
                continue
            if out.get("credits") is None:
                raise plan.PlanError("the account gave no price for a shot, so nothing is made")
            per.append(float(out["credits"]) / secs)
            left = out["credits_left_today"] if out.get("credits_left_today") is not None else left
            if out.get("credits_lip_fix"):
                lips.append(float(out["credits_lip_fix"]) / secs)
        return max(per), max(lips) if lips else None, left

    def priced(shots: List[Dict[str, Any]], film: Dict[str, Any]) -> Dict[str, Any]:
        rate, lip, left = rates(shots, film)
        wide = [{**s, "seconds": s["seconds"] if s.get("recording") or s["speaker"] == "none" else plan.shot_seconds(s["length"] * MARGIN)} for s in shots]
        video = round(sum(rate * s["seconds"] for s in shots), 2)
        most = sum(rate * s["seconds"] for s in wide) + sum((lip or 0) * s["seconds"] for s in wide if s["speaker"] != "none")
        return {"rate": rate, "lip_rate": lip, "video": video, "most": float(math.ceil(most)), "left_today": left}

    def allowed(most: float, left: Optional[float] = None) -> Optional[str]:
        limit, day = number("max_credits", 300), number("daily_credits", 0)
        if most > limit:
            return f"this film may cost up to {most:g} credits, above the company's limit of {limit:g} for one film: make it shorter"
        if left is not None and most > left:
            return (f"this film may cost up to {most:g} credits and {max(0, left):g} are left of the account's own limit for today "
                    "(Connections → Higgsfield: most credits a day): the owner raises it, or it is made another day")
        if day > 0:
            used = films.approved_since(films_mod.midnight(clock.company_today(), clock.company_tz()))
            if used + most > day:
                return f"today's limit for films is {day:g} credits and {used:g} are taken: this one may need {most:g}"
        return None

    def balance() -> Optional[float]:
        try:
            value = call("creative", "balance").get("credits")
        except Exception:  # noqa: BLE001 — a price never waits for the balance
            return None
        return float(value) if value is not None else None

    def guarded(fn, *args: Any, **kwargs: Any) -> Dict[str, Any]:
        try:
            why = ready()
            return {"error": why} if why else fn(*args, **kwargs)
        except (ValueError, TypeError, RuntimeError) as exc:  # a screenplay refused (PlanError) or a system that is not there
            return {"error": str(exc)[:500]}

    def demo() -> bool:
        conns = app.org.get("connectors") or {}
        return any((conns.get(c) or {}).get("mode") != "real" for c in ("creative", "voiceover"))

    def lines(shots: List[Dict[str, Any]]) -> str:
        """Every word anyone will say, in the approval."""
        out = []
        for s in shots:
            who = text("silent") if s["speaker"] == "none" else f"«{s['line']}»" + (f" ({text('other')})" if s["speaker"] == "other" else "")
            out.append(f"{s['n']}. {who} — {s['camera'][:60]}")
        return "\n".join(out)

    # ------------------------------------------------------------------ the tools
    @app.tool("film_estimate")
    def film_estimate(shots: List[Dict[str, Any]], setting: str = "", scene: Optional[str] = None, language: Optional[str] = None,
                      aspect_ratio: Optional[str] = None, other_voice: Optional[str] = None, character: Optional[str] = None):
        def work():
            film = planned(shots, setting, scene, language, aspect_ratio, other_voice, character)
            cost = priced(film["shots"], film)
            why, left = allowed(cost["most"], cost["left_today"]), balance()
            return {"shots": [{"n": s["n"], "speaker": s["speaker"], "seconds": s["length"]} for s in film["shots"]],
                    "seconds": round(sum(s["length"] for s in film["shots"]), 1), "credits": cost["video"], "credits_most": cost["most"],
                    "balance": left, "enough": None if left is None else left >= cost["most"], "notes": plan.advice(film["shots"]),
                    **({"refused": why} if why else {}), **({"demo": True} if demo() else {})}
        return guarded(work)

    @app.tool("make_film")
    def make_film(shots: List[Dict[str, Any]], setting: str, scene: Optional[str] = None, person: Optional[str] = None,
                  other_person: Optional[str] = None, title: Optional[str] = None, character: Optional[str] = None,
                  language: Optional[str] = None, aspect_ratio: Optional[str] = None, voice: Optional[str] = None,
                  other_voice: Optional[str] = None, captions: Optional[bool] = None, ambience: Optional[bool] = None,
                  conversation: Optional[int] = None, credits_most: Optional[float] = None, dry_run: bool = False):
        def work():
            film = planned(shots, setting, scene, language, aspect_ratio, other_voice, character, voice)
            cost = priced(film["shots"], film)
            most = float(credits_most) if credits_most and not dry_run else cost["most"]      # what was approved, whatever a price is now
            why = allowed(most, cost["left_today"])
            if why:
                return {"error": why}
            many = len(film["shots"]) > 1
            name = " ".join(str(title or "").split())[:80]
            if dry_run:
                here = app.engine.conversation()
                if conversation not in (None, "", here) or credits_most not in (None, "", 0):
                    return {"error": "leave conversation and credits_most out: a film goes to the chat it was asked in, at the price shown"}
                left = balance()
                shown = text("film", title=f" «{name}»" if name else "", shots=len(film["shots"]), ratio=film["aspect_ratio"],
                             sec=sum(s["length"] for s in film["shots"]), video=cost["video"], most=cost["most"])
                shown += (text("left", left=left) + (text("short") if left < cost["most"] else "")) if left is not None else ""
                return {"ok": True, "credits": cost["most"], "preview": shown + "\n" + lines(film["shots"]),
                        "pinned": {"credits_most": cost["most"], **({"conversation": here} if here else {})}, **({"demo": True} if demo() else {})}
            if demo():
                return {"ok": True, "demo": True, "message": "Demo: Higgsfield and ElevenLabs are not connected for real, so no film is made."}
            film.update(person=" ".join(str(person or "").split()) or None, other_person=" ".join(str(other_person or "").split()) or None,
                        voice=str(voice or "").strip() or None, captions=many if captions is None else bool(captions),
                        ambience=(many and film["scene"] == "stage") if ambience is None else bool(ambience),
                        rate=cost["rate"], lip_rate=cost["lip_rate"], conversation=conversation, lang=lang(),
                        agent=(acting.current() or {}).get("agent"), started=time.time())
            film_id = films.add(film, name, most)
            app.log("film_started", {"film": film_id, "shots": len(film["shots"]), "most": most})
            _hand(film_id)
            return {"ok": True, "film": film_id, "shots": len(film["shots"]), "credits_most": most,
                    "message": text("started", id=film_id, shots=len(film["shots"]), minutes="15–25" if many else "5–15")}
        return guarded(work)

    @app.tool("film_status")
    def film_status(film: Optional[int] = None):
        got = films.get(film)
        if not got:
            return {"error": "no film was started here" if film in (None, "") else f"there is no film {film}"}
        return {"film": got["id"], "title": got["title"], "stage": got["stage"], "credits_spent": got["spent"], "credits_most": got["most"],
                "shots": [{"n": s["n"], "speaker": s["speaker"], "state": s.get("state") or "waiting", "voice_match": s.get("match"),
                           "lip": s.get("lip"), "error": s.get("error")} for s in got["shots"]],
                "file": got.get("file"), "error": got.get("error"),
                "note": "the finished film goes to its chat by itself; a failed one goes on with film_again"}

    @app.tool("film_again")
    def film_again(film: Optional[int] = None, shots: Optional[List[Dict[str, Any]]] = None, captions: Optional[bool] = None,
                   credits_most: Optional[float] = None, dry_run: bool = False):
        def work():
            got = films.get(film)
            if not got:
                return {"error": "there is no such film: film_status shows the latest"}
            if got["stage"] in films_mod.OPEN:
                return {"error": f"film {got['id']} is still being made"}
            named = {int(s.get("n") or 0): s for s in (shots if isinstance(shots, list) else json.loads(shots) if shots else [])}
            unknown = sorted(set(named) - {s["n"] for s in got["shots"]})
            if unknown:
                return {"error": f"film {got['id']} has no shot {unknown[0]}"}
            redo = []
            for shot in got["shots"]:
                change = named.get(shot["n"])
                if change is None and shot.get("state") == "done":
                    continue
                if change is not None:
                    if change.get("camera"):
                        shot["camera"] = " ".join(str(change["camera"]).split())
                    if change.get("line") and shot["speaker"] != "none":
                        checked = plan.shots_of([{**shot, "line": change["line"], "recording": "", "shows_person": shot["shows"]}], got["scene"],
                                                got["language"], {}, number("max_seconds", 60))[0]
                        shot.update(line=checked["line"], length=checked["length"], seconds=checked["seconds"])
                        for k in ("recording", "spoken", "words"):
                            shot.pop(k, None)
                for k in ("final", "url", "job", "lip", "match", "shift", "face", "error", "tries", "checks", "doubt"):
                    shot.pop(k, None)
                shot["state"] = "queued"
                redo.append(shot)
            if captions is not None:
                got["captions"] = bool(captions)
            if not redo and captions is None:
                return {"error": f"every shot of film {got['id']} is finished: name the shots to make again, or captions true or false for a new cut"}
            cost = priced(redo, got) if redo else {"video": 0.0, "most": 0.0, "left_today": None}
            most = float(credits_most) if credits_most and redo and not dry_run else cost["most"]
            why = allowed(most, cost["left_today"])
            if why:
                return {"error": why}
            if dry_run:
                if credits_most not in (None, "", 0):
                    return {"error": "leave credits_most out: it is the price shown"}
                if not redo:
                    return {"ok": True, "credits": 0, "preview": text("recut", id=got["id"]), "pinned": {"film": got["id"]}}
                left = balance()
                return {"ok": True, "credits": cost["most"], "preview":
                        text("again", id=got["id"], shots=", ".join(str(s["n"]) for s in redo), most=cost["most"])
                        + (text("left", left=left) + (text("short") if left < cost["most"] else "") if left is not None else "")
                        + "\n" + lines(redo), "pinned": {"film": got["id"], "credits_most": cost["most"]}}
            if demo():
                return {"ok": True, "demo": True, "message": "Demo: no film is made."}
            if redo:
                got.update(rate=cost["rate"], lip_rate=cost["lip_rate"])
            got.update(stage="new" if redo else "editing", most=round(got["spent"] + most, 2), started=time.time(), error=None, lang=lang(),
                       cuts=int(got.get("cuts") or 0) + 1, agent=(acting.current() or {}).get("agent") or got.get("agent"))
            got.pop("step_tries", None)
            if not films.reopen(got):
                return {"error": f"film {got['id']} is already being made"}
            app.log("film_again", {"film": got["id"], "shots": [s["n"] for s in redo], "most": most})
            _hand(got["id"])
            return {"ok": True, "film": got["id"], "shots": len(redo), "credits_most": most,
                    "message": text("started", id=got["id"], shots=len(redo) or len(got["shots"]), minutes="10–20")}
        return guarded(work)

    @app.tool("stop_film")
    def stop_film(film: Optional[int] = None):
        got = films.get(film)
        if not got or not films.set_stage(got["id"], "stopped"):
            return {"error": "no film is being made now"}
        app.log("film_stopped", {"film": got["id"]})
        return {"ok": True, "film": got["id"], "credits_spent": got["spent"],
                "note": "nothing new is started; what was already started is paid for. film_again goes on with it."}
