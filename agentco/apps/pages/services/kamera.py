"""The Kamera pages inside the monitor (City Pharm's third department): each branch's cameras, online or offline, and
the events the video system reports — a cash desk's receipt against its video (a cancelled or returned receipt with no
customer at the desk), a queue at the counter, a broken service standard. Read only, numbers counted here.

Where they come from: until City Pharm names its video system (Hikvision, Dahua, EZVIZ… — the platform has the `cctv`
contract and their connectors), a DEMO made here: the cameras of the same demo branches as the procurement snapshot
(`<company>/taminot/taminot.db`), their states and seven days of events drawn by a fixed seed (the same every time
for the same day), the cash desk events carrying the amount of a real receipt of that branch and day from the snapshot.
Every answer says "demo". No video or picture of a person passes through here.

    overview(company_dir, lang)            the numbers, branches, the last events, events by day
    events(company_dir, lang, kind)        every event of the seven days, of one kind or all
    drill(company_dir, kind, key, lang)    what lies under a number: a branch (camb), a camera (cam), an event (camev),
                                           a number taken apart (camk)
"""

from __future__ import annotations

import random
import sqlite3
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Dict, List, Tuple

from . import taminot as base

DAYS = 7
ZONES = (("kassa1", "Kassa 1", "Касса 1"), ("kassa2", "Kassa 2", "Касса 2"), ("zal", "Savdo zali", "Торговый зал"),
         ("kirish", "Kirish", "Вход"), ("ombor", "Ombor", "Склад"), ("retsept", "Retsept boʻlimi", "Рецептурный отдел"))
KINDS = {
    "kassa": ("Kassa ↔ video", "Касса ↔ видео"),
    "navbat": ("Navbat", "Очередь"),
    "standart": ("Standart buzilishi", "Нарушение стандарта"),
}
TEXTS = {
    "kassa": (("Chek bekor qilindi, kamerada xaridor yoʻq", "Чек отменён, на видео нет покупателя"),
              ("Qaytarish qilindi, kamerada xaridor yoʻq", "Оформлен возврат, на видео нет покупателя"),
              ("Chegirma berildi, kamerada xaridor yoʻq", "Скидка без покупателя на видео")),
    "navbat": (("Kassada navbat: {n} kishi, {m} daqiqa", "Очередь у кассы: {n} чел., {m} мин"),),
    "standart": (("Kassa {m} daqiqa boʻsh qoldi", "Касса пустовала {m} мин"),
                 ("Xodim formasiz", "Сотрудник без формы"),
                 ("Retseptli dori retseptsiz berildi", "Рецептурный препарат отпущен без рецепта")),
}
L = {
    "branch": ("Filial", "Филиал"), "camera": ("Kamera", "Камера"), "event": ("Hodisa", "Событие"), "kpi": ("Raqam tarkibi", "Из чего сложено число"),
    "cameras": ("Kameralar", "Камер"), "online": ("Ishlayapti", "Работают"), "offline": ("Oʻchiq", "Не в сети"),
    "events7": ("Hodisalar, 7 kun", "События за 7 дней"), "today": ("Bugungi hodisalar", "События сегодня"),
    "kassa7": ("Kassa ↔ video, 7 kun", "Касса ↔ видео за 7 дней"), "kassa_sum": ("Kassa hodisalari summasi", "Сумма по кассовым событиям"),
    "zone": ("Joy", "Место"), "status": ("Holat", "Статус"), "last_seen": ("Oxirgi aloqa", "Последний сигнал"),
    "uptime": ("Ishlagan, %", "Работала, %"), "kind": ("Turi", "Тип"), "when": ("Vaqt", "Время"),
    "what": ("Nima boʻldi", "Что случилось"), "sum": ("Summa", "Сумма"), "cams": ("Filial kameralari", "Камеры филиала"),
    "events": ("Hodisalar", "События"), "by_day": ("Kunlar boʻyicha hodisalar", "События по дням"),
    "on": ("ishlayapti", "в сети"), "off": ("oʻchiq", "не в сети"), "sale_day": ("Shu kun savdosi", "Продажи за этот день"),
    "no_video": ("Video bu yerga kelmaydi: uni filialning video tizimida koʻring.", "Видео сюда не приходит: его смотрят в видеосистеме филиала."),
    "all": ("Barcha hodisalar", "Все события"), "offline_list": ("Oʻchiq kameralar", "Камеры не в сети"),
    "count": ("Soni", "Количество"), "branches": ("Filiallar", "Филиалы"),
}


def _t(key: str, lang: str) -> str:
    uz, ru = L[key]
    return uz if lang == "uz" else ru


def _kind(k: str, lang: str) -> str:
    return KINDS[k][0 if lang == "uz" else 1]


class Snapshot:
    """The demo cameras and events of a company, drawn once per day of its procurement snapshot."""

    def __init__(self, company_dir: Path):
        db = base.snapshot(company_dir)
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        con.row_factory = sqlite3.Row
        try:
            self.stores: List[Tuple[str, str]] = [(r["id"], r["name"]) for r in con.execute(
                "SELECT id, name FROM stores WHERE is_active = 1 ORDER BY name")]
            last = con.execute("SELECT MAX(sale_date) d FROM sales").fetchone()["d"] or date.today().isoformat()
            self.today = last
            self.days = [(date.fromisoformat(last) - timedelta(days=i)).isoformat() for i in range(DAYS - 1, -1, -1)]
            receipts: Dict[Tuple[str, str], List[float]] = {}
            for r in con.execute("""SELECT store_id, sale_date, total FROM sales WHERE sale_date >= ? AND total > 0""",
                                 (self.days[0],)):
                receipts.setdefault((r["store_id"], r["sale_date"]), []).append(float(r["total"]))
        finally:
            con.close()
        self.cameras: List[Dict[str, Any]] = []
        self.events: List[Dict[str, Any]] = []
        for sid, sname in self.stores:
            rnd = random.Random(f"cam|{sid}|{self.today}")
            zones = ZONES if rnd.random() < .5 else ZONES[:5]
            for n, (zone, uz, ru) in enumerate(zones, 1):
                online = rnd.random() > .12
                hours_off = 0 if online else rnd.randint(2, 40)
                seen_h, seen_m = (9 + (17 - hours_off % 17)) % 24, rnd.randint(0, 59)
                self.cameras.append({
                    "id": f"{sid}-c{n}", "store": sid, "branch": sname, "zone": zone, "name": (uz, ru), "online": online,
                    "last_seen": (self.today, f"{21 if online else seen_h:02d}:{58 if online else seen_m:02d}"),
                    "uptime": round(100 - (hours_off / (DAYS * 24)) * 100 - rnd.random() * 1.5, 1),
                })
            cams = [c for c in self.cameras if c["store"] == sid]
            for day in self.days:
                rnd = random.Random(f"ev|{sid}|{day}")
                for _ in range(rnd.randint(1, 5)):
                    kind = rnd.choices(("kassa", "navbat", "standart"), (3, 4, 3))[0]
                    variant = rnd.randrange(len(TEXTS[kind]))
                    cam = next((c for c in cams if c["zone"] == "kassa1"), cams[0]) if kind != "standart" or variant != 2 \
                        else next((c for c in cams if c["zone"] == "retsept"), cams[0])
                    if kind == "standart" and variant == 1:
                        cam = rnd.choice(cams)
                    people, minutes = rnd.randint(5, 11), rnd.randint(6, 25)
                    pool = receipts.get((sid, day)) or []
                    amount = rnd.choice(pool) if kind == "kassa" and pool else None
                    self.events.append({
                        "id": f"{sid}-{day}-{len(self.events)}", "store": sid, "branch": sname, "camera": cam["id"],
                        "camera_name": cam["name"], "kind": kind, "variant": variant, "day": day,
                        "time": f"{rnd.randint(9, 21):02d}:{rnd.randint(0, 59):02d}",
                        "people": people if kind == "navbat" else None,
                        "minutes": minutes if kind == "navbat" or (kind == "standart" and variant == 0) else None,
                        "sum": amount})
        self.events.sort(key=lambda e: (e["day"], e["time"]), reverse=True)

    # ------------------------------------------------------------------ rows for the pages, in uz or ru
    def camera_row(self, c: Dict[str, Any], lang: str, m) -> Dict[str, Any]:
        i = 0 if lang == "uz" else 1
        evs = [e for e in self.events if e["camera"] == c["id"]]
        return {"id": c["id"], "name": c["name"][i], "branch": c["branch"], "online": c["online"],
                "status": _t("on" if c["online"] else "off", lang), "tone": None if c["online"] else "bad",
                "last_seen": f"{c['last_seen'][1]}", "uptime": {"raw": c["uptime"], "fmt": f"{c['uptime']:.1f}".replace(".", ",")},
                "events": len(evs), "_open": {"kind": "cam", "key": c["id"]}}

    def event_row(self, e: Dict[str, Any], lang: str, m, D) -> Dict[str, Any]:
        i = 0 if lang == "uz" else 1
        what = TEXTS[e["kind"]][e["variant"]][i].format(n=e["people"], m=e["minutes"])
        return {"id": e["id"], "when": f"{D(e['day'], True)} {e['time']}", "branch": e["branch"], "camera": e["camera_name"][i],
                "kind": _kind(e["kind"], lang), "kind_id": e["kind"], "what": what,
                "sum": m(e["sum"]) if e["sum"] is not None else {"raw": None, "fmt": "—"},
                "_open": {"kind": "camev", "key": e["id"]}}

    def branch_rows(self, lang: str, m) -> List[Dict[str, Any]]:
        rows = []
        for sid, sname in self.stores:
            cams = [c for c in self.cameras if c["store"] == sid]
            evs = [e for e in self.events if e["store"] == sid]
            rows.append({"id": sid, "name": sname, "cameras": len(cams), "online": sum(c["online"] for c in cams),
                         "offline": sum(not c["online"] for c in cams), "events": len(evs),
                         "kassa": sum(1 for e in evs if e["kind"] == "kassa"),
                         "kassa_sum": m(sum(e["sum"] or 0 for e in evs if e["kind"] == "kassa")),
                         "_open": {"kind": "camb", "key": sid}})
        return rows


_CACHE: Dict[str, Tuple[str, Snapshot]] = {}


def _snap(company_dir: Path) -> Snapshot:
    key = str(company_dir)
    hit = _CACHE.get(key)
    db = base.snapshot(company_dir)
    stamp = f"{db.stat().st_mtime}"
    if hit and hit[0] == stamp:
        return hit[1]
    snap = Snapshot(company_dir)
    _CACHE[key] = (stamp, snap)
    return snap


def _fmt(lang: str):
    state = base._engine()
    return state._m, state._n, (lambda iso, short=False: state._date_ru(iso, short, lang)), state


def _out(lang: str, state, body: Dict[str, Any], s: Snapshot) -> Dict[str, Any]:
    body["meta"] = {"demo": True}
    body["freshness"] = {"stock_date": state._date_ru(s.today, False, lang), "stores": len(s.stores)}
    return state._uz_fmt(body) if lang == "uz" else body


def overview(company_dir: Path, lang: str) -> Dict[str, Any]:
    lang = "uz" if lang == "uz" else "ru"
    s = _snap(company_dir)
    m, n, D, state = _fmt(lang)
    today = [e for e in s.events if e["day"] == s.today]
    kassa = [e for e in s.events if e["kind"] == "kassa"]
    kpi = [
        {"id": "cameras", "label": _t("cameras", lang), "v": n(len(s.cameras), 0)},
        {"id": "online", "label": _t("online", lang), "v": n(sum(c["online"] for c in s.cameras), 0), "tone": "good"},
        {"id": "offline", "label": _t("offline", lang), "v": n(sum(not c["online"] for c in s.cameras), 0), "tone": "bad"},
        {"id": "today", "label": _t("today", lang), "v": n(len(today), 0)},
        {"id": "kassa", "label": _t("kassa7", lang), "v": n(len(kassa), 0), "tone": "bad",
         "hint": m(sum(e["sum"] or 0 for e in kassa))["fmt"]},
    ]
    by_day = [{"date": D(d, True), "iso": d, "revenue": n(sum(1 for e in s.events if e["day"] == d), 0)} for d in s.days]
    by_kind = [{"id": k, "label": _kind(k, lang), "n": sum(1 for e in s.events if e["kind"] == k),
                "_open": {"kind": "camk", "key": k}} for k in KINDS]
    return _out(lang, state, {"kpi": kpi, "branches": s.branch_rows(lang, m), "by_day": by_day, "by_kind": by_kind,
                              "events": [s.event_row(e, lang, m, D) for e in s.events[:12]],
                              "offline": [s.camera_row(c, lang, m) for c in s.cameras if not c["online"]]}, s)


def events(company_dir: Path, lang: str, kind: str = "") -> Dict[str, Any]:
    lang = "uz" if lang == "uz" else "ru"
    s = _snap(company_dir)
    m, n, D, state = _fmt(lang)
    found = [e for e in s.events if not kind or e["kind"] == kind]
    return _out(lang, state, {"kinds": [{"id": k, "label": _kind(k, lang), "n": sum(1 for e in s.events if e["kind"] == k)} for k in KINDS],
                              "rows": [s.event_row(e, lang, m, D) for e in found], "total": len(found)}, s)


def drill(company_dir: Path, kind: str, key: str, lang: str) -> Dict[str, Any]:
    lang = "uz" if lang == "uz" else "ru"
    s = _snap(company_dir)
    m, n, D, state = _fmt(lang)
    t = lambda k: _t(k, lang)                                   # noqa: E731
    ev_cols = [{"key": "when", "label": t("when")}, {"key": "kind", "label": t("kind")}, {"key": "what", "label": t("what")},
               {"key": "camera", "label": t("camera")}, {"key": "sum", "label": t("sum"), "num": True}]
    cam_cols = [{"key": "name", "label": t("camera")}, {"key": "status", "label": t("status")},
                {"key": "last_seen", "label": t("last_seen")}, {"key": "uptime", "label": t("uptime"), "num": True},
                {"key": "events", "label": t("events"), "num": True}]
    if kind == "camb":
        row = next((r for r in s.branch_rows(lang, m) if r["id"] == key), None)
        if not row:
            raise base.TaminotError("not found", 404)
        cams = [s.camera_row(c, lang, m) for c in s.cameras if c["store"] == key]
        evs = [s.event_row(e, lang, m, D) for e in s.events if e["store"] == key]
        body = {"title": row["name"], "subtitle": t("branch"), "blocks": [
            {"type": "facts", "items": [{"label": t("cameras"), "value": row["cameras"]},
                                        {"label": t("online"), "value": row["online"], "tone": "good"},
                                        {"label": t("offline"), "value": row["offline"], "tone": "bad" if row["offline"] else None},
                                        {"label": t("events7"), "value": row["events"]},
                                        {"label": t("kassa_sum"), "value": row["kassa_sum"], "tone": "bad"}]},
            {"type": "table", "title": t("cams"), "rows": cams, "cols": cam_cols},
            {"type": "table", "title": t("events"), "rows": evs, "cols": ev_cols}]}
    elif kind == "cam":
        c = next((c for c in s.cameras if c["id"] == key), None)
        if not c:
            raise base.TaminotError("not found", 404)
        row = s.camera_row(c, lang, m)
        evs = [s.event_row(e, lang, m, D) for e in s.events if e["camera"] == key]
        body = {"title": f"{row['name']} · {c['branch']}", "subtitle": t("camera"), "blocks": [
            {"type": "facts", "items": [{"label": t("status"), "value": row["status"], "tone": row["tone"] or "good"},
                                        {"label": t("last_seen"), "value": f"{D(c['last_seen'][0])} {c['last_seen'][1]}"},
                                        {"label": t("uptime"), "value": row["uptime"]},
                                        {"label": t("events7"), "value": row["events"]},
                                        {"label": t("branch"), "value": c["branch"], "_open": {"kind": "camb", "key": c["store"]}}]},
            {"type": "table", "title": t("events"), "rows": evs, "cols": ev_cols}],
            "note": t("no_video")}
    elif kind == "camev":
        e = next((e for e in s.events if e["id"] == key), None)
        if not e:
            raise base.TaminotError("not found", 404)
        row = s.event_row(e, lang, m, D)
        facts = [{"label": t("kind"), "value": row["kind"], "tone": "bad" if e["kind"] == "kassa" else None},
                 {"label": t("when"), "value": f"{D(e['day'])} {e['time']}"},
                 {"label": t("branch"), "value": e["branch"], "_open": {"kind": "camb", "key": e["store"]}},
                 {"label": t("camera"), "value": row["camera"], "_open": {"kind": "cam", "key": e["camera"]}}]
        if e["sum"] is not None:
            facts.append({"label": t("sum"), "value": row["sum"], "tone": "bad"})
            facts.append({"label": t("sale_day"), "value": D(e["day"]), "_open": {"kind": "day", "key": e["day"]}})
        body = {"title": row["what"], "subtitle": t("event"), "blocks": [{"type": "facts", "items": facts}], "note": t("no_video")}
    elif kind == "camk":
        if key in ("cameras", "online", "offline"):
            cams = [c for c in s.cameras if key == "cameras" or c["online"] == (key == "online")]
            title = t(key)
            body = {"title": title, "subtitle": t("kpi"), "total": {"label": title, "value": n(len(cams), 0)}, "blocks": [
                {"type": "table", "title": t("cams"), "rows": [{**s.camera_row(c, lang, m), "branch_col": c["branch"]} for c in cams],
                 "cols": [{"key": "branch_col", "label": t("branch")}, *cam_cols]}]}
        elif key in KINDS or key == "today" or key.startswith("day-"):
            if key in KINDS:
                evs, title = [e for e in s.events if e["kind"] == key], _kind(key, lang)
            else:
                day = s.today if key == "today" else key[4:]
                evs, title = [e for e in s.events if e["day"] == day], f"{t('events')} · {D(day)}"
            total = {"label": t("count"), "value": n(len(evs), 0)}
            rows = [{**s.event_row(e, lang, m, D), "branch_col": e["branch"]} for e in evs]
            branches = {}
            for e in evs:
                b = branches.setdefault(e["store"], {"name": e["branch"], "n": 0, "sum": 0.0, "_open": {"kind": "camb", "key": e["store"]}})
                b["n"] += 1
                b["sum"] += e["sum"] or 0
            body = {"title": title, "subtitle": t("kpi"), "total": total, "blocks": [
                {"type": "table", "title": t("branches"), "rows": [{**b, "sum": m(b["sum"])} for b in branches.values()],
                 "cols": [{"key": "name", "label": t("branch")}, {"key": "n", "label": t("count"), "num": True},
                          {"key": "sum", "label": t("sum"), "num": True}]},
                {"type": "table", "title": t("events"), "rows": rows,
                 "cols": [{"key": "branch_col", "label": t("branch")}, *ev_cols]}]}
        else:
            raise base.TaminotError("not found", 404)
    else:
        raise base.TaminotError("not found", 404)
    body.update({"kind": kind, "key": key})
    return _out(lang, state, body, s)
