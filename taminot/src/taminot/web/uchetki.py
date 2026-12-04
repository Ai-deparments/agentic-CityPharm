"""Учётки и доступ по разделам — общее для всех дашбордов Taminot.

Importers: taminot.web.server. Копия — sklad/web/uchetki.py (склад) и
дашборд аналитики; файл один и тот же, свой у каждого только razdely.py.

Что здесь. Сервер дашборда спрашивает три вещи:

  vyrezat(dannye, dostup, karta, vsegda)
        оставить в ответе только то, что учётке можно. Белый список: в
        ответ идут пути из `vsegda` и из карты разрешённых разделов, всё
        остальное — новый ключ, о котором карта ещё не знает, тоже —
        вырезается до отправки. Путь — ключи через точку: «dolgi.kind».
  mozhno(dostup, razdely)
        можно ли хоть в один из этих разделов (для эндпоинтов: 403, если нет).
  zapros_vladeltsa(kto, metod, telo, vse_razdely)
        GET/POST /api/users — экран «Пользователи», только владелец:
        учётки, роли-шаблоны (из кода — razdely.ROLI, и свои роли
        владельца), профиль человека с последним входом и журналом.
  zapros_profilya(kto, metod, telo, roli, vse)
        GET/POST /api/profil — свой профиль: каждому вошедшему, только свой.
  menyat(dostup)
        можно ли менять со страницы (право «да»; без него — только смотреть).

dostup — то, что вернул auth.dostup(): razdely None — все разделы.
Ключи разделов — id из меню страницы (Sidebar.tsx / Shell.tsx); список
известных разделов дашборд передаёт сам (razdely.py), здесь их нет.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from . import auth

NET = object()


def vse_razdely(dostup: Optional[Dict]) -> bool:
    return bool(dostup) and dostup.get("razdely") is None


def mozhno(dostup: Optional[Dict], razdely: Iterable[str]) -> bool:
    """Хоть один из разделов разрешён. Пустой список разделов — значит,
    доступ только у учётки со всеми разделами (вопросы вроде свободного SQL)."""
    if not dostup:
        return False
    if dostup.get("razdely") is None:
        return True
    moi = set(dostup["razdely"])
    return any(r in moi for r in razdely)


def _vzyat(src: Any, put: Sequence[str]) -> Any:
    for k in put:
        if not isinstance(src, dict) or k not in src:
            return NET
        src = src[k]
    return src


def _polozhit(dst: Dict, put: Sequence[str], v: Any) -> None:
    for k in put[:-1]:
        nxt = dst.get(k)
        if not isinstance(nxt, dict):
            nxt = dst[k] = {}
        dst = nxt
    dst[put[-1]] = v


def puti(dostup: Optional[Dict], karta: Dict[str, Iterable[str]]) -> List[str]:
    """Пути, которые открывают разрешённые разделы (karta: раздел → пути)."""
    if not dostup:
        return []
    razr = karta.keys() if dostup.get("razdely") is None else dostup["razdely"]
    out: List[str] = []
    for r in razr:
        for p in karta.get(r, ()):
            if p not in out:
                out.append(p)
    return out


def vyrezat(dannye: Dict, dostup: Optional[Dict], karta: Dict[str, Iterable[str]],
            vsegda: Iterable[str] = ()) -> Dict:
    """Только разрешённое. Учётке со всеми разделами — ответ как есть."""
    if dostup and dostup.get("razdely") is None:
        return dannye
    out: Dict = {}
    # короткий путь раньше длинного: «order» целиком, а не «order.text» поверх
    for p in sorted(set(vsegda) | set(puti(dostup, karta)), key=lambda x: x.count(".")):
        put = p.split(".")
        if _vzyat(out, put) is not NET:
            continue
        v = _vzyat(dannye, put)
        if v is not NET:
            _polozhit(out, put, v)
    return out


def menyat(dostup: Optional[Dict]) -> bool:
    """Можно ли менять со страницы (настройки, сроки): владелец, вход до учёток
    или учётка с правом «да». Без него учётка только смотрит (роль «Наблюдатель»)."""
    return bool(dostup) and (dostup["vladelec"] or not dostup.get("rol") or dostup["da"])


def dlya_stranicy(dostup: Optional[Dict]) -> Optional[Dict]:
    """Что страница знает о вошедшем: меню, кнопки, значок в шапке. Проверка — всё
    равно на сервере. Контактов профиля здесь нет: этот ответ уходит и в
    /api/state, а оттуда — на любой экран."""
    if not dostup:
        return None
    return {"user": dostup["imya"], "vladelec": dostup["vladelec"], "razdely": dostup["razdely"],
            "da": dostup["da"], "shablon": dostup.get("shablon", ""), "profil": dostup.get("profil") or {}}


# ── роли ──

def spisok_roley(roli: Optional[Dict], lang: str = "ru", users: Optional[List[Dict]] = None) -> List[Dict]:
    """Роли для страницы: сначала из кода (razdely.py ROLI, подпись на языке
    страницы), потом свои роли владельца. u_kogo — логины с этой ролью."""
    uz = lang == "uz"
    users = users if users is not None else auth.spisok()
    out: List[Dict] = []
    for rid, r in (roli or {}).items():
        out.append({"id": rid, "nazv": r.get("uz" if uz else "ru") or rid,
                    "opisanie": r.get("o_uz" if uz else "o_ru") or "", "svoya": False,
                    "vladelec": bool(r.get("vladelec")), "razdely": r.get("razdely"), "da": bool(r.get("da"))})
    for rid, r in auth.svoi_roli().items():
        out.append({"id": rid, "nazv": r.get("nazv") or rid, "opisanie": "", "svoya": True, "vladelec": False,
                    "razdely": r.get("razdely"), "da": bool(r.get("da")), "kem": r.get("kem"),
                    "sozdan": r.get("sozdan")})
    for r in out:
        r["u_kogo"] = [u["imya"] for u in users if u.get("shablon") == r["id"]]
    return out


def _zanyato(roli: Optional[Dict]) -> List[str]:
    """Имена ролей из кода на обоих языках: своя роль так не назовётся."""
    return [r.get(k) for r in (roli or {}).values() for k in ("ru", "uz") if r.get(k)]


def _shablon(d: Dict, roli: Optional[Dict], vladelec_: bool) -> Tuple[str, bool]:
    """(роль, владелец) из запроса. Роль «Владелец» и галочка «Владелец» — одно и то же."""
    sh = str(d.get("shablon") or "")
    if sh and sh not in (roli or {}) and sh not in auth.svoi_roli():
        raise auth.Otkaz("Нет такой роли", "Bunday rol yoʻq")
    if sh and (roli or {}).get(sh, {}).get("vladelec"):
        vladelec_ = True
    if vladelec_:
        sh = next((k for k, r in (roli or {}).items() if r.get("vladelec")), auth.VLADELEC_ROL)
    elif sh and (roli or {}).get(sh, {}).get("vladelec"):
        sh = ""
    return sh, vladelec_


# ── экран «Пользователи» ──

def _bool(x) -> bool:
    return x is True or x in (1, "1", "true", "on")


def zapros_vladeltsa(kto: Optional[str], metod: str, telo: Dict,
                     vse: Sequence[str], roli: Optional[Dict] = None) -> Tuple[int, Dict]:
    """(код, ответ). GET — список, роли и журнал; POST {deystvie, imya, …}:
    sozdat (parol или gen), parol (parol или gen), dostup, udalit, profil
    (журнал и последний вход одного человека), rol_sozdat, rol_izmenit,
    rol_udalit (prinuditelno — роль у кого-то стоит). shablon — роль-шаблон
    учётки (id из roli или своей роли). Пароль уходит в ответе один раз и только
    придуманный сервером (gen)."""
    uz = (telo or {}).get("lang") == "uz"
    if not kto:
        return 401, {"error": "нужен вход"}
    if not auth.vladelec(kto):
        return 403, {"error": "Faqat ega" if uz else "Только владелец"}
    if metod == "GET":
        users = auth.spisok()
        return 200, {"users": users, "zhurnal": auth.zhurnal(60), "razdely": list(vse),
                     "roli": spisok_roley(roli, "uz" if uz else "ru", users), "min_parol": auth.MIN_PAROL}
    d = telo or {}
    deystvie = str(d.get("deystvie") or "")
    imya = str(d.get("imya") or "").strip()
    razdely = None if _bool(d.get("vse")) else d.get("razdely")
    da = _bool(d.get("da"))
    otvet: Dict = {}
    try:
        sh_ = str(d.get("shablon") or "")
        if deystvie in ("sozdat", "dostup") and sh_ and "razdely" not in d and "vse" not in d:
            # пришла только роль (CLI, скрипт) — галочки из неё же
            r = (roli or {}).get(sh_) or auth.svoi_roli().get(sh_) or {}
            razdely, da = r.get("razdely"), bool(r.get("da")) or da
        if deystvie in ("sozdat", "parol"):
            parol = str(d.get("parol") or "")
            if _bool(d.get("gen")):
                parol = otvet["parol"] = auth.pridumat()
            if deystvie == "sozdat":
                sh, vl = _shablon(d, roli, _bool(d.get("vladelec")))
                otvet["user"] = auth.sozdat(kto, imya, parol, razdely, da, vl, list(vse), shablon=sh)
            else:
                otvet["user"] = auth.smenit_parol(kto, imya, parol)
        elif deystvie == "dostup":
            sh, vl = _shablon(d, roli, _bool(d.get("vladelec")))
            otvet["user"] = auth.smenit_dostup(kto, imya, razdely, da, vl, list(vse), shablon=sh)
        elif deystvie == "udalit":
            auth.udalit(kto, imya)
            otvet["ok"] = True
        elif deystvie == "profil":
            k = auth.kanon(imya)
            u = next((x for x in auth.spisok() if x["imya"] == k), None)
            if u is None:
                raise auth.Otkaz("Нет такой учётки", "Bunday hisob yoʻq", 404)
            otvet.update(user=u, zhurnal=auth.zhurnal_cheloveka(k, 20))
        elif deystvie in ("rol_sozdat", "rol_izmenit"):
            rid = None if deystvie == "rol_sozdat" else str(d.get("id") or "")
            if rid is not None and rid in (roli or {}):
                raise auth.Otkaz("Роли из кода не меняются — заведите свою", "Koddagi rollar oʻzgarmaydi — oʻzingiznikini oching")
            otvet["rol"] = auth.rol_sohranit(kto, rid, str(d.get("nazv") or ""), razdely, _bool(d.get("da")),
                                             list(vse), _zanyato(roli))
        elif deystvie == "rol_udalit":
            rid = str(d.get("id") or "")
            if rid in (roli or {}):
                raise auth.Otkaz("Роли из кода не удаляются", "Koddagi rollar oʻchirilmaydi")
            otvet["byli"] = auth.rol_udalit(kto, rid, _bool(d.get("prinuditelno")))
        else:
            return 400, {"error": "Nima qilish kerakligi tushunarsiz" if uz else "Не понял, что сделать"}
    except auth.Otkaz as e:
        return e.code, {"error": e.uz if uz else e.ru}
    otvet["sam"] = auth.kanon(imya) == kto and deystvie in ("parol", "dostup")   # себе — новый вход
    return 200, otvet


# ── свой профиль: /api/profil, каждому вошедшему ──

def zapros_profilya(kto: Optional[str], metod: str, telo: Dict, roli: Optional[Dict] = None,
                    vse: Optional[Sequence[str]] = None) -> Tuple[int, Dict]:
    """(код, ответ). GET — свой профиль с контактами, роль, разделы, последний вход.
    POST {deystvie}: sohranit (поля профиля, часть или все), parol (staryy, novyy),
    vyjti_vezde. Чужой профиль отсюда не достать — только свой (kto).
    Пароль новый в ответ не уходит: его ввёл сам человек."""
    uz = (telo or {}).get("lang") == "uz"
    if not kto:
        return 401, {"error": "нужен вход"}
    d = telo or {}
    try:
        if metod == "GET":
            u = next((x for x in auth.spisok() if x["imya"] == kto), None)
            if u is None:
                return 401, {"error": "нужен вход"}
            sh = u.get("shablon") or ""
            r = next((x for x in spisok_roley(roli, "uz" if uz else "ru", []) if x["id"] == sh), None)
            return 200, {"user": kto, "profil": u["profil"], "vladelec": u["vladelec"], "rol": u["rol"],
                         "shablon": sh, "rol_nazv": r["nazv"] if r else "", "razdely": u["razdely"],
                         "vse_razdely": list(vse or ()), "da": u["da"], "vhod": u.get("vhod"),
                         "sozdan": u.get("sozdan"), "min_parol": auth.MIN_PAROL}
        deystvie = str(d.get("deystvie") or "")
        if deystvie == "sohranit":
            polya = {k: d[k] for k in ("imya", "dolzhnost", "cvet", "lang", "tema", "kontakty") if k in d}
            return 200, {"profil": auth.smenit_profil(kto, polya)}
        if deystvie == "parol":
            auth.smenit_svoy_parol(kto, str(d.get("staryy") or ""), str(d.get("novyy") or ""))
            return 200, {"ok": True, "novyy_vhod": True}
        if deystvie == "vyjti_vezde":
            auth.vyjti_vezde(kto)
            return 200, {"ok": True, "vyshel": True}
        return 400, {"error": "Nima qilish kerakligi tushunarsiz" if uz else "Не понял, что сделать"}
    except auth.Otkaz as e:
        return e.code, {"error": e.uz if uz else e.ru}
