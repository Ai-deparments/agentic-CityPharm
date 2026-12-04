#!/usr/bin/env python3
"""Вход Claude у отдела: долгий токен из файла и пауза сторожей, когда вход умер.

    scripts/claude_vhod.py exec claude ARG...   запустить claude с токеном (если файл есть)
    scripts/claude_vhod.py tekshir              сторожам: вход мёртв — сказать группе один раз, код 11
    scripts/claude_vhod.py holat                технику: есть ли файл, права, чем входит claude
    scripts/claude_vhod.py sinov                технику: одна проба входа, печатает ok / vhod / noaniq

Зачем. Агенты жили на интерактивном входе Claude Code (~/.claude
пользователя taminot). 25.11 он истёк: «Login expired · Please run
/login», в журналах сессий `"error":"authentication_failed"`. С тех пор
ни один агент не отвечал людям, а сторож отдела видел специалистов в
blocked и поднимал их ~42 раза в час — каждый подъём упирался в тот же
мёртвый вход, а группа не знала, почему отдел молчит.

Токен. `claude setup-token` выдаёт токен на год. Он лежит в
`.secrets/claude-oauth-token` (папка 700, файл 600, владелец — тот, кто
запускает отдел). Берём его, только если файл обычный, свой и закрыт от
группы и остальных; иначе молча остаётся интерактивный вход, как раньше.
Токен кладём только в окружение дочернего `claude`: не в argv (его видно
в `ps`), не в лог, не в файлы окружения, которые читают агенты.

Важно про `claude --bg`. Фоновые сессии запускает демон Claude Code
(`claude daemon run`), и окружение сессии — окружение демона, а не того,
кто позвал `claude --bg`. Проверено 27.11 на 2.1.332: при уже живом
демоне переменная из вызова до сессии не доходит, а при свежем — доходит
(поддельный токен дал «401 Invalid bearer token»). Поэтому после того,
как токен положили, демон надо перезапустить: погасить отдел
(`./start_agents.sh --stop`), дождаться, что демона нет, и поднять отдел
снова — первый же `claude --bg` из start_agents.sh поднимет демон уже с
токеном. Шаги для техника — deploy/SERVER.md, «Вход Claude».

Пауза. Как limit.py, но про вход: модель здесь недоступна, поэтому это
код без модели. Признак — самый свежий ответ любого агента в журнале
сессий: `"error":"authentication_failed"`. Он же ставится и на
истёкший вход, и на неверный токен. Перед паузой — одна дешёвая проба
`claude -p` (без MCP и личных настроек): вдруг токен уже положили и
вход жив, тогда сторож поднимает агентов как обычно. Пока вход мёртв —
проба не чаще раза в 10 минут или сразу, как поменялся файл токена или
файл входа. Группе — одно сообщение на случай, не каждый круг.

Чисел из учёта здесь нет, наружу (закон 3) — ничего: только своя группа,
тем же путём, что limit.py.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import time
from typing import Callable, Dict, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

TOKEN_FAYL = os.path.join(ROOT, ".secrets", "claude-oauth-token")
PEREMENNAYA = "CLAUDE_CODE_OAUTH_TOKEN"
KOD_VHOD = 11
SINOV_RAZ_V = 10 * 60          # пробовать вход не чаще раза в 10 минут
ELAN_RAZ_V = 60 * 60           # между двумя объявлениями — не меньше часа
SINOV_TIMEOUT = 90

# Признак отказа входа в ответе `claude -p` и в выводе CLI. Только
# признак — сам вывод никуда не пишем.
_OTKAZ_RE = re.compile(r"authenticat|/login|log ?in|bearer|oauth|expired|401",
                       re.IGNORECASE)


# ── токен ──────────────────────────────────────────────────────────

def token(path: Optional[str] = None) -> str:
    """Токен из файла или пустая строка.

    Пустая строка — и когда файла нет (обычный случай, интерактивный
    вход), и когда файл подозрительный: чужой, открыт группе или всем,
    не обычный файл, пустой или с пробелами внутри. Лучше старый вход,
    чем токен, который мог прочитать кто-то ещё. Значение не печатается.
    """
    path = path or TOKEN_FAYL
    try:
        st = os.stat(path)
    except OSError:
        return ""
    if not stat.S_ISREG(st.st_mode):
        return ""
    if hasattr(os, "getuid") and st.st_uid != os.getuid():
        return ""
    if st.st_mode & 0o077:
        return ""
    try:
        with open(path, encoding="utf-8") as f:
            v = f.read().strip()
    except (OSError, UnicodeDecodeError):
        return ""
    if not v or any(c.isspace() for c in v):
        return ""
    return v


def pochemu_net(path: Optional[str] = None) -> str:
    """Почему токен не взят — для техника, без значения."""
    path = path or TOKEN_FAYL
    try:
        st = os.stat(path)
    except OSError:
        return "файла нет — работает обычный вход claude"
    if not stat.S_ISREG(st.st_mode):
        return "это не обычный файл"
    if hasattr(os, "getuid") and st.st_uid != os.getuid():
        return "файл чужой (владелец не этот пользователь)"
    if st.st_mode & 0o077:
        return "права {:o}, нужны 600".format(st.st_mode & 0o777)
    return "файл пустой или в нём несколько слов"


def okruzhenie(base: Optional[Dict[str, str]] = None,
               path: Optional[str] = None) -> Dict[str, str]:
    """Копия окружения для дочернего claude: с токеном, если он есть.

    Нет токена — окружение как есть: поведение ровно как до токена.
    """
    env = dict(os.environ if base is None else base)
    t = token(path)
    if t:
        env[PEREMENNAYA] = t
    return env


def zapustit(argv, path: Optional[str] = None) -> None:
    """Заменить себя на argv с токеном в окружении (exec)."""
    if not argv:
        print("что запускать? scripts/claude_vhod.py exec claude …", file=sys.stderr)
        raise SystemExit(2)
    env = okruzhenie(path=path)
    try:
        os.execvpe(argv[0], list(argv), env)
    except OSError as e:
        print("{}: {}".format(argv[0], e.strerror), file=sys.stderr)
        raise SystemExit(127)


# ── проба входа ────────────────────────────────────────────────────

def razobrat_sinov(kod: int, out: str, err: str) -> str:
    """ok — модель ответила; vhod — отказ входа; noaniq — что-то другое."""
    rez = None
    for line in reversed((out or "").splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                rez = json.loads(line)
                break
            except ValueError:
                continue
    if isinstance(rez, dict):
        if not rez.get("is_error") and kod == 0:
            return "ok"
        if rez.get("api_error_status") in (401, 403) \
                or "auth" in str(rez.get("api_error_type") or "").lower() \
                or _OTKAZ_RE.search(str(rez.get("result") or "")):
            return "vhod"
        return "noaniq"
    if _OTKAZ_RE.search((out or "") + "\n" + (err or "")):
        return "vhod"
    return "noaniq"


def sinov(timeout: int = SINOV_TIMEOUT, path: Optional[str] = None) -> str:
    """Одна короткая проба `claude -p` тем же входом, каким пойдут агенты.

    Без MCP (--strict-mcp-config), без личных и проектных настроек
    (--setting-sources local в пустой временной папке), дешёвая модель.
    При мёртвом входе стоит ноль: сервер отказывает до работы модели.
    """
    env = okruzhenie(path=path)
    for k in ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT"):
        env.pop(k, None)
    argv = ["claude", "-p", "--output-format", "json", "--model", "haiku",
            "--strict-mcp-config", "--setting-sources", "local",
            "Ответь одним словом: ok"]
    with tempfile.TemporaryDirectory(prefix="claude-vhod-") as papka:
        try:
            p = subprocess.run(argv, cwd=papka, env=env, stdin=subprocess.DEVNULL,
                               capture_output=True, text=True, timeout=timeout)
        except (OSError, subprocess.TimeoutExpired):
            return "noaniq"
    return razobrat_sinov(p.returncode, p.stdout, p.stderr)


# ── сторожам: пауза на мёртвом входе ───────────────────────────────

def _limit():
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import limit  # noqa: E402 — журнал сессий и путь в группу общие с лимитом
    return limit


def _holat_fayl() -> str:
    return os.path.join(_limit().STATE, "claude-vhod.json")


def _prochitat() -> Dict:
    try:
        with open(_holat_fayl(), encoding="utf-8") as f:
            d = json.load(f)
            return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _zapisat(st: Dict) -> None:
    put = _holat_fayl()
    os.makedirs(os.path.dirname(put), exist_ok=True)
    vrem = put + ".tmp"
    with open(vrem, "w", encoding="utf-8") as f:
        json.dump(st, f)
    os.replace(vrem, put)


def otkaz_vhoda(z: Optional[Dict]) -> bool:
    """Ответ в журнале — отказ входа (истёк вход или неверный токен)."""
    if not z:
        return False
    return z.get("error") == "authentication_failed" \
        or z.get("apiError") == "authentication_failed"


def _metki(home: Optional[str] = None, path: Optional[str] = None) -> Dict[str, float]:
    """Когда менялись файл токена и файл входа claude: поменяли — пробуем сразу."""
    home = home or os.path.expanduser("~")
    out = {}
    for k, p in (("token", path or TOKEN_FAYL),
                 ("vhod", os.path.join(home, ".claude", ".credentials.json"))):
        try:
            out[k] = os.stat(p).st_mtime
        except OSError:
            out[k] = 0.0
    return out


def obyavlenie() -> str:
    return ("⏸ Вход Claude у отдела истёк — агенты сейчас не отвечают. "
            "Нужен человек: положить на сервер новый токен входа (или войти "
            "заново). Как вход вернётся, отдел заработает сам.\n\n"
            "⏸ Бўлимнинг Claude кириши муддати тугади — агентлар ҳозир жавоб "
            "бермайди. Одам керак: серверга янги кириш токенини қўйиш (ёки "
            "қайта кириш). Кириш тикланиши билан бўлим ўзи ишлай бошлайди.")


def _obyavit(client: str, tg=None, cfg: Optional[Dict] = None) -> bool:
    """Тем же путём, что limit.py: общий бот, группа из majlis.chat_id."""
    limit = _limit()
    if tg is None:
        import load_env
        load_env.load()
        sys.path.insert(0, ROOT)
        from src.taminot.agents import tg as _tg
        tg = _tg
    try:
        t = tg.shared_token()
        cfg = cfg or limit._cfg(client)
    except Exception as e:
        print("вход мёртв, но написать в группу нечем: {}".format(e), file=sys.stderr)
        return False
    if not cfg.get("chat_id"):
        return False
    try:
        tg.send(cfg["chat_id"], obyavlenie(), _token=t)
    except Exception as e:
        print("объявление о входе не ушло: {}".format(e), file=sys.stderr)
        return False
    print("объявил в группе: вход Claude истёк")
    return True


def tekshir(client: str = "citypharm", tg=None, now: Optional[float] = None,
            home: Optional[str] = None, cfg: Optional[Dict] = None,
            proba: Optional[Callable[[], str]] = None) -> int:
    """0 — вход жив или неизвестно что мешает; 11 — вход мёртв, агентов не поднимать."""
    limit = _limit()
    now = time.time() if now is None else now
    st = _prochitat()
    z = limit.posledniy_otvet(limit.ROOT, home)
    t_z = limit._vremya(z) if z else 0.0
    tiklandi = float(st.get("tiklandi") or 0)
    otkaz = otkaz_vhoda(z) and t_z > tiklandi

    if not otkaz:
        if st.get("olik"):
            # Кто-то из агентов ответил после отказа — вход жив.
            print("вход восстановлен: агент ответил")
            _zapisat({"tiklandi": now, "elan_at": st.get("elan_at") or 0})
        elif st.get("po_probe") and z and t_z > tiklandi:
            # После «проба прошла» агенты ответили сами — вход подтверждён.
            _zapisat({"tiklandi": tiklandi, "elan_at": st.get("elan_at") or 0})
        return 0

    metki = _metki(home)
    if st.get("demon"):
        # Проба проходит, а агенты получают отказ: время тут не поможет,
        # поможет только человек — новый токен/вход или перезапуск отдела.
        pora = metki != st.get("metki")
    else:
        pora = (not st.get("olik")
                or now - float(st.get("sinov_at") or 0) >= SINOV_RAZ_V
                or metki != st.get("metki"))
    rez = "rano"            # проба не нужна: вход мёртв, пробовали недавно
    if pora:
        if not token() and os.path.exists(TOKEN_FAYL):
            print("токен не взят: " + pochemu_net(), file=sys.stderr)
        rez = (proba or sinov)()
        st["sinov_at"], st["metki"] = now, metki
    if rez == "ok" and not st.get("po_probe"):
        if st.get("olik"):
            print("вход восстановлен: проба прошла")
        _zapisat({"tiklandi": now, "po_probe": True,
                  "elan_at": st.get("elan_at") or 0})
        return 0
    if rez == "ok":
        # Уже поднимали агентов по удачной пробе, а они снова получили
        # отказ входа. Так бывает, когда фоновый демон Claude живёт со
        # старым окружением (без токена): проба идёт мимо демона и
        # проходит, сессии — через него и падают. Поднимать по кругу
        # незачем.
        if not st.get("demon"):
            print("проба входа проходит, а агенты получают отказ — у демона "
                  "Claude старое окружение: ./start_agents.sh --stop, дождаться, "
                  "что `claude daemon status` не находит демона, и перезапустить "
                  "службу taminot-otdel")
        st["demon"] = True
        st.pop("po_probe", None)

    if not st.get("olik"):
        st["olik"] = now
        print("вход Claude истёк (проба: {}) — агентов не поднимаю".format(rez))
    if not st.get("elan") and now - float(st.get("elan_at") or 0) >= ELAN_RAZ_V:
        if _obyavit(client, tg, cfg):
            st["elan"], st["elan_at"] = True, now
    _zapisat(st)
    return KOD_VHOD


# ── техник ─────────────────────────────────────────────────────────

def holat() -> int:
    est = bool(token())
    print("файл токена: " + ("есть, права в порядке — claude пойдёт с ним"
                             if est else pochemu_net()))
    try:
        p = subprocess.run(["claude", "auth", "status", "--json"],
                           env=okruzhenie(), stdin=subprocess.DEVNULL,
                           capture_output=True, text=True, timeout=30)
        d = json.loads(p.stdout or "{}")
        print("claude auth status: loggedIn={} authMethod={} loginExpiresAt={}".format(
            d.get("loggedIn"), d.get("authMethod"), d.get("loginExpiresAt")))
    except Exception as e:
        print("claude auth status не ответил: {}".format(e))
    st = _prochitat()
    if st.get("olik"):
        print("сторожа на паузе: вход мёртв с {}".format(
            time.strftime("%F %T", time.localtime(float(st["olik"])))))
    else:
        print("сторожа: паузы по входу нет")
    return 0


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["exec"]:
        zapustit(argv[1:])
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("deystvie", choices=["tekshir", "holat", "sinov"])
    p.add_argument("--client", default="citypharm")
    a = p.parse_args(argv)
    if a.deystvie == "holat":
        return holat()
    if a.deystvie == "sinov":
        print(sinov())
        return 0
    # Оба сторожа зовут проверку по своим часам. Замок — чтобы проба и
    # объявление не ушли дважды из-за гонки двух кругов.
    import fcntl
    st_papka = _limit().STATE
    os.makedirs(st_papka, exist_ok=True)
    with open(os.path.join(st_papka, "claude-vhod.lock"), "w") as zamok:
        fcntl.flock(zamok, fcntl.LOCK_EX)
        return tekshir(a.client)


if __name__ == "__main__":
    sys.exit(main())
