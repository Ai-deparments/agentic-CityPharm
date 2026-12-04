"""Голос агентов в Telegram-группе.

Importers: scripts/majlis.py, scripts/say.py, scripts/button_worker.py,
агентские сессии.

У каждого агента свой бот: своё имя, своя аватарка, свой профиль. В
группе это читается как девять разных собеседников, а не как один бот,
подписывающийся разными именами. Токены заводит scripts/make_bots.py и
кладёт в .telegram-state/bots.json.

Агент без своего бота (ещё не создан, лимит BotFather) не замолкает —
говорит общим ботом и подписывается именем, как раньше. Поэтому отдел
работает и на половине готовых ботов.

Наружу — только в свою группу. Закон 3 CLAUDE.md: поставщику, в чужой
чат и на почту агент не пишет ничего.
"""
from __future__ import annotations

import json
import os
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Dict, List, Optional

API = "https://api.telegram.org/bot{}/{}"
TIMEOUT = 30
# Отправка ждёт меньше и повторяет один раз. 27.10 на сервере sendMessage
# главного висел 31 с при обычных 0.05–0.5 с: человек ждал ответ втрое
# дольше, чем агент его писал. Повтор может изредка дать дубль, если
# первый запрос дошёл, а ответ потерялся, — это лучше полуминуты тишины.
# getUpdates сюда не попадает: у него свой долгий опрос.
SEND_TIMEOUT = 10

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
BOTS_FILE = os.path.join(ROOT, ".telegram-state", "bots.json")
CHAT_LOG = os.path.join(ROOT, ".telegram-state", "chat-otdel.jsonl")


class TelegramError(Exception):
    pass


def shared_token() -> str:
    """Общий бот отдела. Нужен тем, у кого своего ещё нет."""
    t = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not t:
        raise TelegramError(
            "Нет TELEGRAM_BOT_TOKEN. Ключи лежат в .telegram-state, "
            "подними их через scripts/load_env.py")
    return t


# Старое имя: им пользуются сценарии, написанные до появления своих ботов.
token = shared_token


_cache: Optional[Dict[str, Dict]] = None


def bots(refresh: bool = False) -> Dict[str, Dict]:
    """Реестр личных ботов: ключ агента -> {username, name, token}."""
    global _cache
    if _cache is not None and not refresh:
        return _cache
    if os.path.exists(BOTS_FILE):
        with open(BOTS_FILE, encoding="utf-8") as f:
            _cache = json.load(f)
    else:
        _cache = {}
    return _cache


def _key_of(agent) -> str:
    return getattr(agent, "key", "") if not isinstance(agent, str) else agent


def bot_of(agent) -> Optional[Dict]:
    """Личный бот агента или None, если ещё не заведён."""
    return bots().get(_key_of(agent))


def token_for(agent) -> str:
    rec = bot_of(agent)
    return rec["token"] if rec else shared_token()


def call(method: str, _token: Optional[str] = None, **params) -> Dict:
    data = urllib.parse.urlencode(
        {k: v for k, v in params.items() if v is not None}).encode()
    req = urllib.request.Request(
        API.format(_token or shared_token(), method), data=data)
    otpravka = method.startswith("send")
    t0 = time.time()
    for popytka in (1, 2) if otpravka else (1,):
        try:
            with urllib.request.urlopen(
                    req, timeout=SEND_TIMEOUT if otpravka else TIMEOUT) as r:
                out = json.loads(r.read().decode())
            break
        except urllib.error.HTTPError as e:
            raise TelegramError("{} {}: {}".format(
                method, e.code, e.read().decode()[:300]))
        except (socket.timeout, TimeoutError, urllib.error.URLError) as e:
            _medlenno(method, time.time() - t0, "попытка {}: {}".format(
                popytka, type(e).__name__))
            if popytka == 2 or not otpravka:
                raise
    if otpravka and time.time() - t0 > 3:
        _medlenno(method, time.time() - t0, "дошло")
    if not out.get("ok"):
        raise TelegramError("{}: {}".format(method, out.get("description")))
    return out["result"]



def _medlenno(method: str, sek: float, chto: str) -> None:
    """Строка в logs/tg-medlenno.log: какой вызов и сколько ждал. Без текста и токена."""
    try:
        with open(os.path.join(ROOT, "logs", "tg-medlenno.log"), "a", encoding="utf-8") as fh:
            fh.write("{} {} {:.1f}s {}\n".format(
                time.strftime("%Y-%m-%d %H:%M:%S"), method, sek, chto))
    except OSError:
        pass

def me(_token: Optional[str] = None) -> Dict:
    return call("getMe", _token=_token)


def _kto_po_tokenu(token: Optional[str]) -> str:
    """Чей это бот. Нужно, чтобы в журнале стояло имя, а не номер."""
    if not token:
        return "otdel"
    for key, rec in (bots() or {}).items():
        if rec.get("token") == token:
            return key
    return "otdel"


def zapisat(chat_id, kto: str, text: str, mid=None, **extra) -> None:
    """Строка в журнал группы.

    Зачем он есть. Bot API не умеет читать историю чата — метода нет
    совсем, бот видит только то, что приходит ему сейчас. Значит агент,
    поднятый заново, не помнит ни своих реплик, ни чужих, и на «закажи
    вот эти» отвечать ему нечем: что такое «эти», осталось в чате,
    куда он смотреть не может.

    Поэтому историю ведём сами. Пишем здесь, в самом низу, а не в
    say.py: через `send` проходит всё — и мажлис, и кнопка, и ответ
    на команду, — а через say.py только часть. Пропущенная реплика
    в журнале хуже отсутствующего журнала: агент будет уверен, что
    прочитал всё.

    Журнал не растёт бесконечно: читатель берёт хвост, а раз в сутки
    его подрезает `podrezat`.

    Тот же журнал читает живая лента дашборда (web/live.py), второго
    не заводим. Ей нужно больше, чем агенту, и это едет в extra:
    `dir` (in — человек, out — наш бот), `from_id`, `allowed` (впущен
    ли), `to` (кого позвали), `voice`. Плюс `ts` с секундами: в `at`
    только минуты, и «12 секунд назад» из него не посчитать. Старые
    строки без этих полей лента понимает и так.

    Файл создаётся с правами 600: в нём реплики с закупочными ценами.
    """
    try:
        os.makedirs(os.path.dirname(CHAT_LOG), exist_ok=True)
        chistyi = re.sub(r"<[^>]+>", "", text or "")
        rec = {
            "at": time.strftime("%Y-%m-%d %H:%M"),
            "ts": round(time.time(), 3),
            "chat": int(chat_id),
            "kto": kto,
            "mid": mid,
            "text": chistyi,
        }
        rec.update({k: v for k, v in extra.items() if v is not None})
        fd = os.open(CHAT_LOG, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:
        # Журнал — удобство, а не условие работы. Не смогли записать —
        # реплика всё равно должна уйти в группу.
        pass


def _perepisat_avtora(mid, kto: str) -> None:
    """Поправить имя в последней записи журнала."""
    if not mid:
        return
    try:
        with open(CHAT_LOG, encoding="utf-8") as fh:
            stroki = fh.readlines()
        for i in range(len(stroki) - 1, max(-1, len(stroki) - 4), -1):
            r = json.loads(stroki[i])
            if r.get("mid") == mid:
                r["kto"] = kto
                stroki[i] = json.dumps(r, ensure_ascii=False) + "\n"
                with open(CHAT_LOG, "w", encoding="utf-8") as fh:
                    fh.writelines(stroki)
                return
    except Exception:
        pass


def podrezat(hranit: int = 400) -> None:
    """Оставить последние строки. Зовётся читателем, не писателем."""
    try:
        with open(CHAT_LOG, encoding="utf-8") as fh:
            stroki = fh.readlines()
        if len(stroki) <= hranit * 2:
            return
        with open(CHAT_LOG, "w", encoding="utf-8") as fh:
            fh.writelines(stroki[-hranit:])
    except Exception:
        pass


def istoriya(chat_id=None, skolko: int = 30) -> List[Dict]:
    """Последние реплики группы, старые сверху."""
    try:
        with open(CHAT_LOG, encoding="utf-8") as fh:
            rows = [json.loads(l) for l in fh if l.strip()]
    except Exception:
        return []
    if chat_id is not None:
        rows = [r for r in rows if r.get("chat") == int(chat_id)]
    return rows[-skolko:]


def send(chat_id, text: str, silent: bool = False,
         reply_to: Optional[int] = None,
         _token: Optional[str] = None, **extra) -> Dict:
    """Одно сообщение. extra — например reply_markup с кнопкой."""
    kw = dict(_token=_token, chat_id=chat_id, disable_notification=silent or None,
              reply_to_message_id=reply_to,
              link_preview_options=json.dumps({"is_disabled": True}), **extra)
    try:
        r = call("sendMessage", text=text, parse_mode="HTML", **kw)
    except TelegramError as e:
        if "parse entities" not in str(e):
            raise
        # Разметка сломалась (теги перекрылись) — лучше без шрифтов, чем без ответа.
        import html
        import re
        text = html.unescape(re.sub(r"<[^>]+>", "", text))
        r = call("sendMessage", text=text, **kw)
    zapisat(chat_id, _kto_po_tokenu(_token), text, r.get("message_id"), dir="out")
    return r


def send_document(chat_id, path: str, caption: str = "",
                  _token: Optional[str] = None, reply_markup: str = "") -> Dict:
    """Файл заявки. Multipart руками — ради одного вызова requests не тянем."""
    import mimetypes
    import uuid

    boundary = uuid.uuid4().hex
    name = os.path.basename(path)
    ctype = mimetypes.guess_type(name)[0] or "application/octet-stream"
    with open(path, "rb") as fh:
        blob = fh.read()

    parts: List[bytes] = []
    for key, val in (("chat_id", str(chat_id)), ("caption", caption),
                     ("parse_mode", "HTML" if caption else ""),
                     ("reply_markup", reply_markup)):
        if val == "":
            continue
        parts.append(("--{}\r\nContent-Disposition: form-data; name=\"{}\"\r\n"
                      "\r\n{}\r\n".format(boundary, key, val)).encode())
    parts.append(("--{}\r\nContent-Disposition: form-data; name=\"document\"; "
                  "filename=\"{}\"\r\nContent-Type: {}\r\n\r\n".format(
                      boundary, name, ctype)).encode())
    parts.append(blob)
    parts.append("\r\n--{}--\r\n".format(boundary).encode())
    body = b"".join(parts)

    req = urllib.request.Request(
        API.format(_token or shared_token(), "sendDocument"), data=body)
    req.add_header("Content-Type",
                   "multipart/form-data; boundary=" + boundary)
    with urllib.request.urlopen(req, timeout=120) as r:
        out = json.loads(r.read().decode())
    if not out.get("ok"):
        raise TelegramError("sendDocument: " + str(out.get("description")))
    # В журнал — как и текст. Иначе отдел не помнит, что бумага уже
    # ушла: следующий спросит «отправили заявку?», а в истории пусто,
    # и агент честно ответит «нет», хотя файл у человека на руках.
    rez = out["result"]
    imya = os.path.basename(path)
    zapisat(chat_id, _kto_po_tokenu(_token),
            "📎 {}{}".format(imya, ("\n" + caption) if caption else ""),
            rez.get("message_id"), dir="out")
    return rez


# Люди нашей команды: основы имён без окончаний, в нижнем регистре.
# Клиенту их не называем, для него есть только отдел (24.10 главный
# написал в группе «утвердить заявку можно через <имя>»).
def _ichki_ismlar() -> tuple:
    """Имена людей нашей команды, которых клиенту не называем.

    В репозитории их нет (он публичный): список задаётся на машине отдела
    переменной TAMINOT_ICHKI_ISMLAR — основы имён через запятую, латиницей
    и кириллицей («ism,исм»). Пусто — проверка молчит, правило остаётся
    в персонах.
    """
    raw = os.environ.get("TAMINOT_ICHKI_ISMLAR", "")
    return tuple(x.strip().casefold() for x in raw.split(",") if x.strip())


ICHKI_ISMLAR = _ichki_ismlar()


def ichki_ism(text: Optional[str], ismlar=None) -> Optional[str]:
    """Основа имени человека нашей команды, если она есть в тексте.

    Без окончаний и без регистра: основа «рустам» ловит и «Рустаму», и
    «Rustamga» (если в списке есть обе записи). Зовёт scripts/say.py до отправки: реплику с именем
    агент переписывает, а не отправляет.
    """
    if ismlar is None:
        ismlar = _ichki_ismlar()
    t = (text or "").casefold()
    return next((x for x in ismlar if x and x.casefold() in t), None)


def say(chat_id, agent, text: str, silent: bool = False, **extra) -> Dict:
    """Реплика от имени агента.

    Есть свой бот — подпись не нужна: имя и аватарка уже стоят над
    сообщением, и дублировать их значит писать имя дважды подряд.
    Нет своего бота — подписываемся первой строкой, как раньше.
    """
    rec = bot_of(agent)
    body = _esc(text)
    if rec is None:
        sig = agent.signature() if hasattr(agent, "signature") else str(agent)
        body = "<b>{}</b>\n{}".format(_esc(sig), body)
    r = send(chat_id, body, silent=silent,
             _token=rec["token"] if rec else None, **extra)
    # Переписываем автора в журнале: у агента без своего бота `send`
    # видит общий токен и записал бы «otdel», а читателю важно, кто
    # именно это сказал.
    if rec is None:
        _perepisat_avtora(r.get("message_id"), _key_of(agent))
    perestat_pechatat(_key_of(agent))
    return r


def say_document(chat_id, agent, path: str, caption: str = "",
                 reply_markup: str = "") -> Dict:
    """Файл от имени агента — заявку кладёт Документовед, а не общий бот."""
    rec = bot_of(agent)
    r = send_document(chat_id, path, _esc(caption) if caption else "",
                      _token=rec["token"] if rec else None,
                      reply_markup=reply_markup)
    perestat_pechatat(_key_of(agent))
    return r


def _esc(s: str) -> str:
    """Telegram HTML: экранируем всё, потом возвращаем свою разметку.

    Агенты пишут привычным markdown, а Telegram ждёт HTML. Понимаем
    ровно столько, сколько нужно человеку на телефоне:

        **жирное**        главный вывод, цифра, на которой держится решение
        *наклонное*       оговорка, пояснение вполголоса
        `MGS2403`         артикул — моноширинным, чтобы скопировать
        > строка          цитата: чей-то вопрос или прошлый ответ
        __подчёркнутое__  срок или условие, которое нельзя пропустить
        ~~зачёркнутое~~   зачёркнутое (старую цифру — не им, а стрелкой «12 → 8 шт»:
                          зачёркивание пропадает в уведомлении и журнале, 24.11)
        ||скрытое||       спойлер: закупочная цена, маржа — открывают нажатием
        >> строка         свёрнутая цитата: подробности, расчёт — раскрываются
        ```               блок моноширинным: столбик артикулов и количеств

    Подчёркивание курсивом не считаем намеренно: оно живёт в артикулах
    и юзернеймах (`@citypharm_qorovul_bot`), и каждое такое слово
    развалилось бы на наклонные куски.
    """
    import re
    s = (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))
    # Код первым: внутри него звёздочки — это звёздочки, а не разметка.
    kody: List[str] = []

    def _spryatat(m):
        kody.append(m.group(1))
        return "\x00{}\x00".format(len(kody) - 1)
    bloki: List[str] = []

    def _blok(m):
        bloki.append(m.group(1).strip("\n"))
        return "\x01{}\x01".format(len(bloki) - 1)
    s = re.sub(r"```[a-z]*\n?(.*?)```", _blok, s, flags=re.S)
    s = re.sub(r"`([^`\n]+)`", _spryatat, s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s, flags=re.S)
    s = re.sub(r"(?<!\w)__(?!\s)(.+?)(?<!\s)__(?!\w)", r"<u>\1</u>", s)
    s = re.sub(r"~~(?!\s)(.+?)(?<!\s)~~", r"<s>\1</s>", s)
    s = re.sub(r"\|\|(?!\s)(.+?)(?<!\s)\|\|", r"<tg-spoiler>\1</tg-spoiler>", s)
    s = re.sub(r"(?<![\w*])\*(?!\s)([^*\n]+?)(?<!\s)\*(?![\w*])", r"<i>\1</i>", s)
    # Свёрнутая цитата «>> …» — раньше обычной, иначе её съест «>».
    s = re.sub(r"(?m)((?:^&gt;&gt; ?.*(?:\n|$))+)",
               lambda m: "<blockquote expandable>{}</blockquote>\n".format(
                   re.sub(r"(?m)^&gt;&gt; ?", "", m.group(1)).rstrip("\n")), s)
    # Цитата: подряд идущие строки «> …» склеиваем в один блок.
    s = re.sub(r"(?m)((?:^&gt; ?.*(?:\n|$))+)",
               lambda m: "<blockquote>{}</blockquote>\n".format(
                   re.sub(r"(?m)^&gt; ?", "", m.group(1)).rstrip("\n")), s)
    s = re.sub(r"\x00(\d+)\x00", lambda m: "<code>{}</code>".format(
        kody[int(m.group(1))]), s)
    s = re.sub(r"\x01(\d+)\x01", lambda m: "<pre>{}</pre>".format(
        bloki[int(m.group(1))]), s)
    return s.rstrip("\n") if s.endswith("</blockquote>\n") else s


# ───────────────────── «печатает…» ─────────────────────
#
# Человек написал — и видит, что агент над ответом работает, а не
# смотрит в пустой чат. Статус Telegram живёт пять секунд, поэтому его
# держит отдельный процесс scripts/pechataet.py, а гасит отметка-файл:
# пока она свежая, статус обновляется; агент ответил — say() её стёр.

PECHATAET_DIR = os.path.join(ROOT, ".telegram-state")


def _metka_pechati(key: str) -> str:
    return os.path.join(PECHATAET_DIR, "pechataet-" + key)


def nachat_pechatat(chat_id, key: str) -> None:
    """Включить «печатает…» у бота агента до его ответа (максимум 3 мин).

    Отметка уже есть и свежая — только продлеваем её: второй процесс на
    того же агента слал бы статус вдвое чаще и ничего бы не добавил.
    """
    import subprocess
    import time as _t
    put = _metka_pechati(key)
    os.makedirs(PECHATAET_DIR, exist_ok=True)
    zhiv = os.path.exists(put) and _t.time() - os.path.getmtime(put) < 170
    with open(put, "w") as fh:
        fh.write(str(chat_id))
    if zhiv:
        return
    py = os.path.join(ROOT, ".venv", "bin", "python")
    subprocess.Popen([py if os.path.exists(py) else "python3",
                      os.path.join(ROOT, "scripts", "pechataet.py"),
                      key, str(chat_id)],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)


def perestat_pechatat(key: str) -> None:
    try:
        os.remove(_metka_pechati(key))
    except FileNotFoundError:
        pass


# ───────────────────── стикеры ─────────────────────
#
# Набор «Duck» — официальный, от самого Telegram, поэтому не пропадёт
# и не окажется чужой рекламой. Настроений мало нарочно: стикер на
# каждом ответе превращает отдел снабжения в детский чат.
STIKER_NABOR = "UtyaDuck"
NASTROENIE = {
    "privet": "👋",     # утро, начало мажлиса
    "gotovo": "👌",     # заявка собрана, всё сошлось
    "ura":    "🥳",     # хорошая новость: заказывать нечего, дыра закрыта
    "dumayu": "🤔",     # нужно решение человека
    "trevoga": "😱",    # товар кончается сегодня-завтра
    "dengi":  "🤑",     # нашлись замороженные деньги
}
_stikery: Dict[str, Dict[str, str]] = {}


def stiker(chat_id, agent, nastroenie: str) -> Dict:
    """Стикер от имени агента. Неизвестное настроение — ошибка, а не
    случайный стикер: утка с сердечками под плохой новостью хуже тишины."""
    if nastroenie not in NASTROENIE:
        raise ValueError("нет такого настроения: {} (есть: {})".format(
            nastroenie, ", ".join(NASTROENIE)))
    rec = bot_of(agent)
    token = rec["token"] if rec else None
    kesh = _stikery.setdefault(token or "", {})
    if not kesh:
        # file_id у каждого бота свой — спрашиваем набор его же токеном.
        for st in call("getStickerSet", _token=token,
                       name=STIKER_NABOR).get("stickers", []):
            kesh.setdefault(st.get("emoji", ""), st["file_id"])
    fid = kesh.get(NASTROENIE[nastroenie])
    if not fid:
        raise TelegramError("в наборе нет стикера для " + nastroenie)
    return call("sendSticker", _token=token, chat_id=chat_id, sticker=fid)
