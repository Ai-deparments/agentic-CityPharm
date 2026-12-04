"""Вход в дашборд и учётки: пароль проверяет этот сервер, а не страница.

Importers: taminot.web.server, taminot.web.uchetki.

Почему так. Страница открыта в офисной сети, а на ней закупочные цены,
маржа и остатки клиента (закон 8). Next отдаёт только пустую оболочку;
все цифры идут через /api, и без сессии сервер их не отдаёт.

Пароль не хранится: в файле — соль и PBKDF2-SHA256 (600 000 кругов).
Сессия — подписанная HMAC строка «пользователь|версия|срок» в cookie
HttpOnly, SameSite=Strict: скрипт страницы её не видит, чужой сайт не
отправит. Версия растёт при смене пароля и доступов — старые входы этой
учётки сразу перестают работать. Пять неверных попыток с одного адреса —
пауза на 5 минут.

Учётки (28.10.2026). У записи в users:
    rol      "owner" — владелец: видит всё, один заводит и меняет учётки;
             "user"  — обычная: видит только razdely;
             нет поля — вход до 28.10: все разделы, как было, но не владелец.
    razdely  id разделов меню (Sidebar.tsx); нет поля — все, и новые тоже.
    da       может говорить «да» там, где у дашборда есть такие кнопки.
    v        версия входа (см. выше).
    shablon  роль-шаблон, из которой ставили галочки (razdely.py ROLI или своя
             роль владельца из «roli»); галочки потом можно поправить руками.
    profil   своё: имя для показа, должность, цвет значка, язык, тема и
             необязательные контакты (KONTAKTY), которые человек вписал сам.
             Контакты видят он и владельцы; в /api/state, агенту и журнал
             они не идут. Данных клиента (покупатели, сотрудники OX/Billz)
             здесь нет и не будет (закон 7).
    vhod     когда входил последний раз.
Свои роли владельца (28.10) — «roli» в этом же файле: {id: {nazv, razdely, da}}.
Логин без учёта регистра: «admin» найдёт учётку «Admin».
Первого владельца назначает человек на сервере: `set ИМЯ --owner` или
`owner ИМЯ`. Со страницы владельца не завести — только он сам заводит других.

Файл с пользователями — .dashboard/auth.json (права 600, не в git).
Тот же модуль — копией — у склада (sklad/web/auth.py) и у аналитики.

    python3 -m taminot.web.auth set ИМЯ [--gen] [--owner] [--da] [--razdely a,b]
    python3 -m taminot.web.auth owner ИМЯ        сделать владельцем, пароль не трогать
    python3 -m taminot.web.auth list [-v]        кто есть (-v — роль и разделы)
    python3 -m taminot.web.auth remove ИМЯ
    python3 -m taminot.web.auth logout-all       разлогинить всех (новый ключ подписи)
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import sys
import threading
import time
from datetime import datetime
from typing import Callable, Dict, Iterable, List, Optional, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))
PUT = os.environ.get("TAMINOT_AUTH") or os.path.join(ROOT, ".dashboard", "auth.json")
PROG = "python3 -m taminot.web.auth"

KRUGOV = 600_000
SROK = 7 * 24 * 3600            # сколько живёт вход
COOKIE = "taminot_s"
POPYTOK = 5
PAUZA = 300
MIN_PAROL = 10
IMYA = re.compile(r"^[\w.\-]{2,40}$")      # \w — и кириллица, и латиница; без «|» и пробелов
RAZDEL = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
VLADELEC, OBYCHNYJ = "owner", "user"
VLADELEC_ROL = "vladelec"                 # id роли-шаблона «Владелец» (razdely.py ROLI)

_zapis = threading.Lock()


class Otkaz(ValueError):
    """Действие с учёткой не годится: ответ 400/403 с этим текстом (ru, uz)."""

    def __init__(self, ru: str, uz: str, code: int = 400):
        super().__init__(ru)
        self.ru, self.uz, self.code = ru, uz, code


def _load() -> Dict:
    try:
        with open(PUT, encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        return {}


def _save(d: Dict) -> None:
    os.makedirs(os.path.dirname(PUT), mode=0o700, exist_ok=True)
    tmp = PUT + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, PUT)


def _hash(parol: str, sol: bytes, krugov: int) -> str:
    return hashlib.pbkdf2_hmac("sha256", parol.encode("utf-8"), sol, krugov).hex()


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def nastroen() -> bool:
    d = _load()
    return bool(d.get("users")) and bool(d.get("key"))


def _klyuch(users: Dict, imya: Optional[str]) -> Optional[str]:
    """Настоящий логин в файле без учёта регистра: «admin» → «Admin»."""
    if not imya:
        return None
    if imya in users:
        return imya
    n = imya.casefold()
    for k in users:
        if k.casefold() == n:
            return k
    return None


def kanon(imya: str) -> str:
    """Логин так, как он записан в файле (вход выдаётся на него), или как ввели."""
    return _klyuch(_load().get("users", {}), imya) or imya


def proverit(imya: str, parol: str) -> bool:
    users = _load().get("users", {})
    u = users.get(_klyuch(users, imya) or "")
    if not u:
        _hash(parol, b"x" * 16, KRUGOV)       # то же время, что и для настоящего: имя не угадать по скорости
        return False
    return hmac.compare_digest(_hash(parol, bytes.fromhex(u["salt"]), u["iter"]), u["hash"])


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def vydat(imya: str) -> str:
    d = _load()
    key = bytes.fromhex(d["key"])
    v = int(d.get("users", {}).get(imya, {}).get("v") or 0)
    telo = "{}|{}|{}".format(imya, v, int(time.time()) + SROK).encode("utf-8")
    return _b64(telo) + "." + _b64(hmac.new(key, telo, hashlib.sha256).digest())


def kto(token: Optional[str]) -> Optional[str]:
    """Имя по cookie или None: подпись не та, срок вышел, пользователя убрали,
    сменили пароль или доступы (версия входа устарела)."""
    if not token or "." not in token:
        return None
    d = _load()
    if not d.get("key"):
        return None
    try:
        a, b = token.split(".", 1)
        telo = _unb64(a)
        if not hmac.compare_digest(hmac.new(bytes.fromhex(d["key"]), telo, hashlib.sha256).digest(), _unb64(b)):
            return None
        chasti = telo.decode("utf-8").split("|")
        if len(chasti) == 2:                    # вход, выданный до 28.10: версии нет, считаем 0
            imya, v, do = chasti[0], 0, int(chasti[1])
        else:
            imya, v, do = "|".join(chasti[:-2]), int(chasti[-2]), int(chasti[-1])
    except Exception:
        return None
    u = d.get("users", {}).get(imya)
    if do < time.time() or u is None or int(u.get("v") or 0) != v:
        return None
    return imya


# ── доступ ──

def _dostup_zapisi(imya: str, u: Dict) -> Dict:
    rol = u.get("rol")
    vladelec = rol == VLADELEC
    razdely = None if vladelec or rol is None else u.get("razdely")
    return {"imya": imya, "vladelec": vladelec, "rol": rol or "",
            "razdely": None if razdely is None else list(razdely),
            "da": bool(u.get("da")),
            "shablon": u.get("shablon") or (VLADELEC_ROL if vladelec else ""),
            "profil": profil_zapisi(u)}


def dostup(imya: Optional[str]) -> Optional[Dict]:
    """Что можно учётке: {imya, vladelec, rol, razdely (None — все), da}. Нет такой — None."""
    if not imya:
        return None
    u = _load().get("users", {}).get(imya)
    return _dostup_zapisi(imya, u) if u else None


def mozhet_da(imya: Optional[str]) -> bool:
    d = dostup(imya)
    return bool(d and d["da"])


def vladelec(imya: Optional[str]) -> bool:
    d = dostup(imya)
    return bool(d and d["vladelec"])


# ── журнал ──
# Кто кого завёл и что поменял. По умолчанию — строки JSON рядом с auth.json;
# дашборд, у которого есть свой audit_log, ставит сюда свою запись и чтение.

def _zhurnal_fayl() -> str:
    return os.path.join(os.path.dirname(PUT), "uchetki.jsonl")


def _pisat_fayl(zapis: Dict) -> None:
    os.makedirs(os.path.dirname(PUT), mode=0o700, exist_ok=True)
    fd = os.open(_zhurnal_fayl(), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(fd, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(zapis, ensure_ascii=False) + "\n")


def _chitat_fayl(n: int) -> List[Dict]:
    try:
        with open(_zhurnal_fayl(), encoding="utf-8") as fh:
            stroki = fh.readlines()[-n:]
    except FileNotFoundError:
        return []
    out = []
    for s in reversed(stroki):
        try:
            out.append(json.loads(s))
        except ValueError:
            continue
    return out


ZHURNAL_PISAT: Callable[[Dict], None] = _pisat_fayl
ZHURNAL_CHITAT: Callable[[int], List[Dict]] = _chitat_fayl


def _v_zhurnal(kem: str, deystvie: str, komu: str, bylo: Optional[Dict], stalo: Optional[Dict]) -> None:
    """Запись без хешей и паролей: только роль, разделы и право «да»."""
    try:
        ZHURNAL_PISAT({"ts": _now(), "kem": kem, "deystvie": deystvie, "komu": komu,
                       "bylo": bylo, "stalo": stalo})
    except Exception as exc:                      # журнал не должен ронять смену пароля
        sys.stderr.write("  ! журнал учёток не записан: {}\n".format(exc))


def zhurnal(n: int = 50) -> List[Dict]:
    try:
        return ZHURNAL_CHITAT(n)
    except Exception:
        return []


def _vid(u: Optional[Dict]) -> Optional[Dict]:
    if u is None:
        return None
    return {"rol": u.get("rol") or "", "razdely": u.get("razdely"), "da": bool(u.get("da")),
            "shablon": u.get("shablon") or ""}


# ── управление учётками (только владелец; проверяет uchetki.py и CLI) ──

def pridumat() -> str:
    """Надёжный пароль: три куска по 8 знаков без «-» и «_» внутри."""
    return "-".join(secrets.token_urlsafe(6).replace("-", "x").replace("_", "y") for _ in range(3))


def _proverit_parol(parol: str) -> None:
    if len(parol or "") < MIN_PAROL:
        raise Otkaz("Пароль короче {} знаков".format(MIN_PAROL),
                    "Parol {} belgidan qisqa".format(MIN_PAROL))
    if len(parol) > 200:
        raise Otkaz("Пароль слишком длинный", "Parol juda uzun")


def _proverit_razdely(razdely, vse: Optional[List[str]]) -> Optional[List[str]]:
    """None — все разделы; иначе список id без повторов. vse — известные разделы
    дашборда: чужой id не сохраняем (опечатка тихо закрыла бы раздел)."""
    if razdely is None:
        return None
    if not isinstance(razdely, (list, tuple)):
        raise Otkaz("Разделы — список", "Boʻlimlar — roʻyxat")
    out: List[str] = []
    for r in razdely:
        r = str(r)
        if not RAZDEL.match(r) or (vse is not None and r not in vse):
            raise Otkaz("Нет такого раздела: {}".format(r[:40]), "Bunday boʻlim yoʻq: {}".format(r[:40]))
        if r not in out:
            out.append(r)
    return out


def _vladelcev(users: Dict) -> int:
    return sum(1 for u in users.values() if u.get("rol") == VLADELEC)


def sozdat(kem: str, imya: str, parol: str, razdely=None, da: bool = False,
           vladelec_: bool = False, vse: Optional[List[str]] = None, shablon: str = "") -> Dict:
    imya = (imya or "").strip()
    if not IMYA.match(imya):
        raise Otkaz("Логин — от 2 до 40 букв, цифр, «.», «-» или «_», без пробелов",
                    "Login — 2 dan 40 gacha harf, raqam, «.», «-» yoki «_», boʻshliqsiz")
    _proverit_parol(parol)
    razdely = _proverit_razdely(razdely, vse)
    sol = secrets.token_bytes(16)
    zap = {"salt": sol.hex(), "iter": KRUGOV, "hash": _hash(parol, sol, KRUGOV),
           "rol": VLADELEC if vladelec_ else OBYCHNYJ, "da": bool(da), "v": 0,
           "sozdan": _now(), "kem": kem}
    if razdely is not None and not vladelec_:
        zap["razdely"] = razdely
    if shablon:
        zap["shablon"] = shablon
    with _zapis:
        d = _load()
        d.setdefault("key", secrets.token_hex(32))
        users = d.setdefault("users", {})
        if _klyuch(users, imya) is not None:      # «Admin» и «admin» — один логин
            raise Otkaz("Такой логин уже есть", "Bunday login bor", 409)
        users[imya] = zap
        _save(d)
    _v_zhurnal(kem, "sozdat", imya, None, _vid(zap))
    return _dostup_zapisi(imya, zap)


def _izmenit(kem: str, imya: str, fn, deystvie: str) -> Dict:
    with _zapis:
        d = _load()
        users = d.get("users", {})
        imya = _klyuch(users, imya) or imya
        u = users.get(imya)
        if u is None:
            raise Otkaz("Нет такой учётки", "Bunday hisob yoʻq", 404)
        bylo = _vid(u)
        fn(u, users)
        u["v"] = int(u.get("v") or 0) + 1         # старые входы этой учётки — всё
        u["izmenen"], u["izmenil"] = _now(), kem
        _save(d)
    _v_zhurnal(kem, deystvie, imya, bylo, _vid(u))
    return _dostup_zapisi(imya, u)


def smenit_parol(kem: str, imya: str, parol: str) -> Dict:
    _proverit_parol(parol)

    def fn(u, _users):
        sol = secrets.token_bytes(16)
        u.update(salt=sol.hex(), iter=KRUGOV, hash=_hash(parol, sol, KRUGOV))
    return _izmenit(kem, imya, fn, "parol")


def smenit_svoy_parol(imya: str, staryy: str, novyy: str) -> Dict:
    """Человек сам, из профиля: без старого пароля не меняем (вошедший с чужого
    компьютера не уведёт учётку). Перебор старого держит тот же лимит попыток,
    что у входа: его считает сервер (zablokirovan/neudacha)."""
    if not proverit(imya, staryy):
        raise Otkaz("Старый пароль не тот", "Eski parol notoʻgʻri", 403)
    if staryy == novyy:
        raise Otkaz("Новый пароль совпадает со старым", "Yangi parol eskisi bilan bir xil")
    return smenit_parol(imya, imya, novyy)


def vyjti_vezde(imya: str) -> Dict:
    """Все входы этой учётки, на всех устройствах, больше не действуют."""
    return _izmenit(imya, imya, lambda u, users: None, "vyhod")


def smenit_dostup(kem: str, imya: str, razdely=None, da: bool = False,
                  vladelec_: bool = False, vse: Optional[List[str]] = None,
                  shablon: Optional[str] = None) -> Dict:
    """shablon None — роль-шаблон не трогаем, "" — снять."""
    razdely = _proverit_razdely(razdely, vse)

    def fn(u, users):
        if u.get("rol") == VLADELEC and not vladelec_ and _vladelcev(users) <= 1:
            raise Otkaz("Это единственный владелец — сначала назначьте другого",
                        "Bu yagona ega — avval boshqasini ega qiling", 409)
        u["rol"] = VLADELEC if vladelec_ else OBYCHNYJ
        u["da"] = bool(da)
        if razdely is None or vladelec_:
            u.pop("razdely", None)
        else:
            u["razdely"] = razdely
        if shablon is not None:
            if shablon:
                u["shablon"] = shablon
            else:
                u.pop("shablon", None)
    return _izmenit(kem, imya, fn, "dostup")


def udalit(kem: str, imya: str) -> None:
    """Вместе с учёткой уходит и профиль целиком: контакты, «о себе» — всё."""
    with _zapis:
        d = _load()
        users = d.get("users", {})
        imya = _klyuch(users, imya) or imya
        if imya == kem:
            raise Otkaz("Удалить себя нельзя", "Oʻzingizni oʻchirib boʻlmaydi", 409)
        u = users.get(imya)
        if u is None:
            raise Otkaz("Нет такой учётки", "Bunday hisob yoʻq", 404)
        if u.get("rol") == VLADELEC and _vladelcev(users) <= 1:
            raise Otkaz("Это единственный владелец", "Bu yagona ega", 409)
        users.pop(imya)
        _save(d)
    _v_zhurnal(kem, "udalit", imya, _vid(u), None)


def otmetit_vhod(imya: str) -> None:
    """Когда входил последний раз — владельцу в профиле человека. Не вышло — не беда."""
    try:
        with _zapis:
            d = _load()
            u = d.get("users", {}).get(imya)
            if u is not None:
                u["vhod"] = _now()
                _save(d)
    except OSError as exc:
        sys.stderr.write("  ! время входа не записано: {}\n".format(exc))


def spisok() -> List[Dict]:
    """Учётки для экрана владельца: без соли, хеша и версии входа. С контактами
    профиля: этот список видит только владелец (uchetki.zapros_vladeltsa)."""
    out = []
    for imya, u in sorted(_load().get("users", {}).items()):
        z = _dostup_zapisi(imya, u)
        z.update(sozdan=u.get("sozdan"), kem=u.get("kem"), izmenen=u.get("izmenen"),
                 izmenil=u.get("izmenil"), vhod=u.get("vhod"), profil=profil_zapisi(u, kontakty=True))
        out.append(z)
    return out


def zhurnal_cheloveka(imya: str, n: int = 20) -> List[Dict]:
    """Что делал сам и что делали с его учёткой — для профиля у владельца."""
    return [z for z in zhurnal(500) if imya in (z.get("kem"), z.get("komu"))][:n]


# ── профиль: своё у каждого (28.10) ──
# Открытое (имя для показа, должность, цвет значка, язык, тема) — в /api/me и
# в шапке. Контакты (Telegram, Instagram, Facebook, LinkedIn, сайт, e-mail,
# телефон, «о себе») заполняет сам человек и только по желанию; видят их он сам
# и владельцы. В /api/state, агентам, «Спросить ИИ», журнал и логи сервера
# они не попадают: в журнале только «профиль изменён». Данных клиента из
# OX/Billz это не касается — там закон о персональных данных в силе.

CVETA = ("teal", "blue", "violet", "rose", "amber", "green", "slate")
KONTAKTY = ("telegram", "instagram", "facebook", "linkedin", "sayt", "email", "telefon", "o_sebe")
_UPRAVL = re.compile(r"[\x00-\x09\x0b-\x1f\x7f]")
_TG = re.compile(r"^(?:@|(?:https?://)?(?:www\.)?(?:t|telegram)\.me/)?([A-Za-z][A-Za-z0-9_]{4,31})/?$")
_IG = re.compile(r"^(?:@|(?:https?://)?(?:www\.)?instagram\.com/)?([A-Za-z0-9._]{1,30})/?$")
_FB = re.compile(r"^(?:(?:https?://)?(?:www\.|m\.)?(?:facebook|fb)\.com/)?([A-Za-z0-9.\-_]{3,80}(?:/?\?id=\d{5,20})?)/?$")
_LI = re.compile(r"^(?:(?:https?://)?(?:[a-z]{2,3}\.)?linkedin\.com/)?((?:in|company)/)?([A-Za-z0-9\-_%]{3,100})/?$")
_SAYT = re.compile(r"^https?://[A-Za-z0-9\-._~%]+\.[A-Za-z]{2,}(?::\d{2,5})?(?:[/?#][^\s<>\"']*)?$")
_EMAIL = re.compile(r"^[A-Za-z0-9._%+\-]{1,64}@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}$")
_TEL = re.compile(r"^\+?[\d\s\-()]{7,24}$")


def profil_zapisi(u: Dict, kontakty: bool = False) -> Dict:
    """Профиль учётки. kontakty=True — с контактами: только себе и владельцу."""
    p = u.get("profil") if isinstance(u.get("profil"), dict) else {}
    out = {"imya": str(p.get("imya") or ""), "dolzhnost": str(p.get("dolzhnost") or ""),
           "cvet": p.get("cvet") if p.get("cvet") in CVETA else "",
           "lang": p.get("lang") if p.get("lang") in ("ru", "uz") else "",
           "tema": p.get("tema") if p.get("tema") in ("dark", "light") else ""}
    if kontakty:
        k = p.get("kontakty") if isinstance(p.get("kontakty"), dict) else {}
        out["kontakty"] = {x: str(k.get(x) or "") for x in KONTAKTY}
    return out


def _tekst(x, dlina: int, pole_ru: str, pole_uz: str, stroki: bool = False) -> str:
    x = _UPRAVL.sub("", str(x or "")).strip()
    if not stroki:
        x = " ".join(x.split())
    if len(x) > dlina:
        raise Otkaz("{} — не длиннее {} знаков".format(pole_ru, dlina),
                    "{} — {} belgidan oshmasin".format(pole_uz, dlina))
    return x


def _kontakt(pole: str, x) -> str:
    """Простая проверка формата. Ссылку страница строит сама из имени
    (ссылка на Telegram, instagram.com/имя…), поэтому чужой адрес вроде javascript:
    сюда не пролезет. Пусто — поле очищено."""
    x = _UPRAVL.sub("", str(x or "")).strip()
    if not x:
        return ""
    if pole == "o_sebe":
        return _tekst(x, 300, "«О себе»", "«Oʻzim haqimda»", stroki=True)
    v = ""
    if pole in ("telegram", "instagram", "facebook"):
        m = {"telegram": _TG, "instagram": _IG, "facebook": _FB}[pole].match(x)
        v = m.group(1) if m else ""
    elif pole == "linkedin":
        m = _LI.match(x)
        v = (m.group(1) or "in/") + m.group(2) if m else ""
    elif pole == "sayt":
        if not re.match(r"^https?://", x, re.I):
            x = "https://" + x
        v = x if len(x) <= 200 and _SAYT.match(x) else ""
    elif pole == "email":
        v = x if len(x) <= 120 and _EMAIL.match(x) else ""
    elif pole == "telefon":
        v = " ".join(x.split()) if _TEL.match(x) and 7 <= sum(c.isdigit() for c in x) <= 15 else ""
    if not v:
        raise Otkaz("Не похоже на {}".format(KONTAKT_RU[pole]), "{} ga oʻxshamaydi".format(KONTAKT_UZ[pole]))
    return v


KONTAKT_UZ = {"telegram": "Telegram", "instagram": "Instagram", "facebook": "Facebook",
              "linkedin": "LinkedIn", "sayt": "sayt", "email": "e-mail", "telefon": "telefon",
              "o_sebe": "«Oʻzim haqimda»"}
KONTAKT_RU = {"telegram": "Telegram", "instagram": "Instagram", "facebook": "Facebook",
              "linkedin": "LinkedIn", "sayt": "сайт", "email": "e-mail", "telefon": "телефон",
              "o_sebe": "«О себе»"}


def smenit_profil(imya: str, polya: Dict) -> Dict:
    """Своё: имя для показа, должность, цвет значка, язык, тема, контакты.
    Доступ не меняется, поэтому входы не сбрасываем. Пришла часть полей —
    меняем только их; пустая строка — очистить поле."""
    novoe: Dict = {}
    if "imya" in polya:
        novoe["imya"] = _tekst(polya["imya"], 60, "Имя", "Ism")
    if "dolzhnost" in polya:
        novoe["dolzhnost"] = _tekst(polya["dolzhnost"], 60, "Должность", "Lavozim")
    for k, ok in (("cvet", CVETA), ("lang", ("ru", "uz")), ("tema", ("dark", "light"))):
        if k in polya:
            v = str(polya[k] or "")
            if v and v not in ok:
                raise Otkaz("Не понял значение: {}".format(k), "Qiymat tushunarsiz: {}".format(k))
            novoe[k] = v
    kont: Dict = {}
    if isinstance(polya.get("kontakty"), dict):
        for k in KONTAKTY:
            if k in polya["kontakty"]:
                kont[k] = _kontakt(k, polya["kontakty"][k])
    with _zapis:
        d = _load()
        users = d.get("users", {})
        u = users.get(_klyuch(users, imya) or "")
        if u is None:
            raise Otkaz("Нет такой учётки", "Bunday hisob yoʻq", 404)
        p = profil_zapisi(u, kontakty=True)
        bylo = (p["imya"], p["dolzhnost"], dict(p["kontakty"]))
        p.update(novoe)
        p["kontakty"].update(kont)
        hran = {k: v for k, v in p.items() if v and k != "kontakty"}
        if any(p["kontakty"].values()):
            hran["kontakty"] = {k: v for k, v in p["kontakty"].items() if v}
        u["profil"] = hran
        _save(d)
    if (p["imya"], p["dolzhnost"], p["kontakty"]) != bylo:   # что именно — в журнал не пишем
        _v_zhurnal(imya, "profil", imya, None, None)
    return p


# ── свои роли владельца (28.10): имя + галочки + «да», в этом же файле ──
# Роли из кода (razdely.py ROLI) здесь не живут: их знает дашборд и передаёт
# имена в zanyato, чтобы своя роль не назвалась так же.

def svoi_roli() -> Dict[str, Dict]:
    return {k: dict(v) for k, v in (_load().get("roli") or {}).items() if isinstance(v, dict)}


def rol_sohranit(kem: str, rid: Optional[str], nazv: str, razdely=None, da: bool = False,
                 vse: Optional[List[str]] = None, zanyato: Iterable[str] = ()) -> Dict:
    """Новая роль (rid None) или правка своей. Правка сразу ставит новые галочки
    всем учёткам с этой ролью (кроме владельцев) и сбрасывает их входы."""
    nazv = " ".join(_UPRAVL.sub("", str(nazv or "")).split())
    if not 2 <= len(nazv) <= 40:
        raise Otkaz("Имя роли — от 2 до 40 знаков", "Rol nomi — 2 dan 40 belgigacha")
    razdely = _proverit_razdely(razdely, vse)
    zanyato_ = {str(x).casefold() for x in zanyato}
    izmeneny: List[Tuple[str, Dict, Dict]] = []
    with _zapis:
        d = _load()
        roli = d.setdefault("roli", {})
        if rid is not None and rid not in roli:
            raise Otkaz("Нет такой роли", "Bunday rol yoʻq", 404)
        if nazv.casefold() in zanyato_ or any(
                k != rid and str(v.get("nazv", "")).casefold() == nazv.casefold() for k, v in roli.items()):
            raise Otkaz("Роль с таким именем уже есть", "Bunday nomli rol bor", 409)
        novaya = rid is None
        if novaya:
            rid = "svoya_" + secrets.token_hex(3)
            while rid in roli:
                rid = "svoya_" + secrets.token_hex(3)
            zap = {"sozdan": _now(), "kem": kem}
        else:
            zap = dict(roli[rid])
            zap.update(izmenen=_now(), izmenil=kem)
        zap.update(nazv=nazv, razdely=razdely, da=bool(da))
        roli[rid] = zap
        if not novaya:
            for imya, u in d.get("users", {}).items():
                if u.get("shablon") == rid and u.get("rol") != VLADELEC:
                    bylo = _vid(u)
                    u["rol"], u["da"] = OBYCHNYJ, bool(da)
                    if razdely is None:
                        u.pop("razdely", None)
                    else:
                        u["razdely"] = list(razdely)
                    u["v"] = int(u.get("v") or 0) + 1
                    u["izmenen"], u["izmenil"] = _now(), kem
                    izmeneny.append((imya, bylo, _vid(u)))
        _save(d)
    _v_zhurnal(kem, "rol_sozdat" if novaya else "rol_izmenit", nazv, None,
               {"rol": "", "razdely": razdely, "da": bool(da), "shablon": rid})
    for imya, bylo, stalo in izmeneny:
        _v_zhurnal(kem, "dostup", imya, bylo, stalo)
    return {"id": rid, "nazv": nazv, "razdely": razdely, "da": bool(da),
            "izmeneny": [x[0] for x in izmeneny]}


def rol_udalit(kem: str, rid: str, prinuditelno: bool = False) -> List[str]:
    """Удалить свою роль. Стоит у кого-то — без prinuditelno 409: пусть владелец
    сначала увидит, у кого. С ним — у этих учёток доступ остаётся как был, только
    без названия роли (входы не сбрасываем: доступ не поменялся)."""
    with _zapis:
        d = _load()
        roli = d.get("roli") or {}
        if rid not in roli:
            raise Otkaz("Нет такой роли", "Bunday rol yoʻq", 404)
        u_kogo = sorted(k for k, u in d.get("users", {}).items() if u.get("shablon") == rid)
        if u_kogo and not prinuditelno:
            raise Otkaz("Роль стоит у: {}".format(", ".join(u_kogo)),
                        "Bu rol bor: {}".format(", ".join(u_kogo)), 409)
        for k in u_kogo:
            d["users"][k].pop("shablon", None)
        nazv = roli.pop(rid).get("nazv", rid)
        _save(d)
    _v_zhurnal(kem, "rol_udalit", nazv, None, None)
    return u_kogo


# ── неверные попытки ──
_lock = threading.Lock()
_neudachi: Dict[str, list] = {}


def zablokirovan(adres: str) -> int:
    """Сколько секунд ещё ждать этому адресу (0 — можно пробовать)."""
    with _lock:
        t = [x for x in _neudachi.get(adres, []) if x > time.time() - PAUZA]
        _neudachi[adres] = t
        return int(t[0] + PAUZA - time.time()) + 1 if len(t) >= POPYTOK else 0


def neudacha(adres: str) -> None:
    with _lock:
        _neudachi.setdefault(adres, []).append(time.time())


def sbros(adres: str) -> None:
    with _lock:
        _neudachi.pop(adres, None)


# ── человек на сервере ──

def _roli_koda() -> Dict[str, Dict]:
    """Роли из кода дашборда (razdely.py ROLI); нет файла — пусто."""
    try:
        from . import razdely as _rz
        return dict(getattr(_rz, "ROLI", {}) or {})
    except ImportError:
        return {}


def _rol_dlya_cli(rid: str):
    """(разделы, да, владелец) роли по id — из кода или своих ролей владельца."""
    kod = _roli_koda()
    if rid in kod:
        r = kod[rid]
        return r.get("razdely"), bool(r.get("da")), bool(r.get("vladelec"))
    svoi = svoi_roli()
    if rid in svoi:
        return svoi[rid].get("razdely"), bool(svoi[rid].get("da")), False
    raise Otkaz("Нет такой роли: {} (список — {} roli)".format(rid, PROG), "Bunday rol yoʻq", 404)


def _parol_iz_stdin() -> str:
    """Пароль одной строкой со stdin: `printf '%s\\n' "$P" | … set ИМЯ --stdin`.
    На экран и в журнал не попадает."""
    stroka = sys.stdin.readline()
    return stroka[:-1] if stroka.endswith("\n") else stroka


def _main(argv) -> None:
    import argparse
    import getpass
    ap = argparse.ArgumentParser(prog=PROG, allow_abbrev=False)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("set", allow_abbrev=False)
    s.add_argument("imya")
    s.add_argument("--gen", action="store_true", help="придумать пароль и показать один раз")
    s.add_argument("--stdin", action="store_true", help="пароль одной строкой со stdin, без показа")
    s.add_argument("--owner", action="store_true", help="владелец: видит всё и заводит учётки")
    s.add_argument("--rol", help="роль-шаблон: ставит разделы и «да» (список — roli)")
    s.add_argument("--da", action="store_true", help="может говорить «да»")
    s.add_argument("--razdely", help="только эти разделы, через запятую (id из меню)")
    o = sub.add_parser("owner", allow_abbrev=False)
    o.add_argument("imya")
    r = sub.add_parser("remove")
    r.add_argument("imya")
    ls = sub.add_parser("list")
    ls.add_argument("-v", action="store_true", help="роль, разделы, право «да», последний вход")
    sub.add_parser("roli", help="роли: из кода и свои роли владельца")
    sub.add_parser("logout-all")
    a = ap.parse_args(argv)
    kem = "cli:" + (os.environ.get("USER") or "?")
    try:                                   # у дашборда свой журнал (audit_log) — пишем туда
        from . import razdely as _rz
        _rz.podklyuchit_zhurnal()
    except (ImportError, AttributeError):
        pass

    d = _load()
    d.setdefault("users", {})
    if "key" not in d:
        d["key"] = secrets.token_hex(32)
        _save(d)
    imya = _klyuch(d["users"], getattr(a, "imya", None)) or getattr(a, "imya", None)
    try:
        if a.cmd == "set":
            if a.gen and a.stdin:
                sys.exit("Или --gen, или --stdin.")
            if a.gen:
                parol = pridumat()
            elif a.stdin:
                parol = _parol_iz_stdin()
                if len(parol) < MIN_PAROL:
                    sys.exit("Пароль короче {} знаков — не ставлю.".format(MIN_PAROL))
            else:
                parol = getpass.getpass("Пароль для {}: ".format(imya))
                if len(parol) < MIN_PAROL:
                    sys.exit("Пароль короче {} знаков — не ставлю.".format(MIN_PAROL))
                if parol != getpass.getpass("Ещё раз: "):
                    sys.exit("Не совпало.")
            razdely = [x.strip() for x in a.razdely.split(",") if x.strip()] if a.razdely else None
            shablon = None
            da, owner = a.da, a.owner
            if a.rol:
                r_razdely, r_da, r_owner = _rol_dlya_cli(a.rol)
                shablon = VLADELEC_ROL if r_owner else a.rol
                razdely = r_razdely if razdely is None else razdely
                da, owner = da or r_da, owner or r_owner
            if owner:
                shablon = VLADELEC_ROL
            if imya in d["users"]:
                smenit_parol(kem, imya, parol)
                if owner or da or razdely is not None or a.rol:
                    u = _load()["users"][imya]
                    smenit_dostup(kem, imya, razdely if (razdely is not None or a.rol) else u.get("razdely"),
                                  da or bool(u.get("da")), owner or u.get("rol") == VLADELEC,
                                  shablon=shablon)
            else:
                sozdat(kem, imya, parol, razdely, da, owner, shablon=shablon or "")
            print("Пароль для «{}» задан.{}".format(imya, " Владелец." if vladelec(imya) else ""))
            if a.gen:
                print("Пароль (показываю один раз): {}".format(parol))
        elif a.cmd == "owner":
            u = d["users"].get(imya)
            if u is None:
                sys.exit("Нет такого: {}. Завести: {} set {} --owner".format(imya, PROG, imya))
            smenit_dostup(kem, imya, None, bool(u.get("da")), True, shablon=VLADELEC_ROL)
            print("«{}» — владелец. Его прежний вход сброшен, войти заново.".format(imya))
        elif a.cmd == "remove":
            udalit(kem, imya)               # последнего владельца не удалит
            print("Удалён. Его вход перестанет работать сразу.")
        elif a.cmd == "logout-all":
            d["key"] = secrets.token_hex(32)
            _save(d)
            print("Все входы сброшены.")
        elif a.cmd == "roli":
            nazv = {k: v.get("ru", k) for k, v in _roli_koda().items()}
            for rid, r in _roli_koda().items():
                print("{}\t{}\t{}{}".format(rid, nazv[rid], "всё" if r.get("vladelec") or r.get("razdely") is None
                                            else ",".join(r["razdely"]), "\tда" if r.get("da") else ""))
            for rid, r in svoi_roli().items():
                print("{}\t{} (своя)\t{}{}".format(rid, r.get("nazv"), "всё" if r.get("razdely") is None
                                                   else ",".join(r["razdely"]), "\tда" if r.get("da") else ""))
        elif a.v:
            kod = _roli_koda()
            svoi = svoi_roli()
            for z in spisok():
                sh = z["shablon"]
                rol = (kod.get(sh) or {}).get("ru") or (svoi.get(sh) or {}).get("nazv") or ""
                dostup_ = "владелец" if z["vladelec"] else ("все разделы" if z["razdely"] is None
                                                             else ",".join(z["razdely"]) or "ничего")
                print("{}\t{}\t{}{}\tвход: {}".format(z["imya"], rol or ("до учёток" if not z["rol"] else "без роли"),
                                                       dostup_, "\tда" if z["da"] else "", z.get("vhod") or "—"))
        else:
            print("\n".join(sorted(d["users"])) or "никого")
    except Otkaz as e:
        sys.exit(e.ru)


if __name__ == "__main__":
    _main(sys.argv[1:])
