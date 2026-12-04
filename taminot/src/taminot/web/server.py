"""Локальный дашборд агента. Запуск: python3 -m taminot.web.server

Importers: никто, это точка входа. Вызывается из start_dashboard.sh.

Слушает только 127.0.0.1; снаружи к нему ходит только страница Next
(прокси /api). Цифры — закупочные цены, маржа, остатки клиента (закон 8)
— отдаются только после входа: пароль и сессию проверяет auth.py здесь,
а не страница. Без входа /api/state отвечает 401.

Учётки (28.10.2026): у каждой свой набор разделов (razdely.py). Ответы
режутся здесь, до отправки (uchetki.vyrezat): чужой блок не уходит в
браузер вовсе, прямой запрос к чужому эндпоинту — 403. Учётки заводит и
меняет только владелец: /api/users.

Наружу страница не ходит ни за чем: ни шрифтов, ни библиотек с CDN.
Графики рисуются своим SVG. Причина та же — данные клиента не должны
утекать даже в виде реферера.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))

from taminot.db import orders as O, sroki as SR, yetkazish as YK  # noqa: E402
from taminot.ingest import svezhest  # noqa: E402
from taminot.web import auth, eksport, nastroyki, sprosit, uchetki  # noqa: E402
from taminot.web import razdely as RZ  # noqa: E402
from taminot.web.live import collect_live  # noqa: E402
from taminot.web.state import collect  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = os.path.join(HERE, "dashboard.html")
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))

DB_PATH = ""
CLIENT = "citypharm"


class Handler(BaseHTTPRequestHandler):
    server_version = "taminot-dashboard"
    # HTTP/1.1, а не версия по умолчанию: прокси Next держит сокет
    # открытым и переиспользует его. Сервер на HTTP/1.0 закрывает
    # соединение после ответа, прокси берёт мёртвый сокет и отдаёт
    # странице 500. Длину тела мы ставим всегда, так что keep-alive
    # здесь корректен.
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):            # тише в консоли
        if "/api/" in (self.path or ""):
            sys.stderr.write("  → {}\n".format(self.path))

    def _send(self, code: int, body: bytes, ctype: str, cookie: str = "", extra=()):
        self.send_response(code)
        if cookie:
            self.send_header("Set-Cookie", cookie)
        for k, v in extra:
            self.send_header(k, v)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, data, cookie: str = ""):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        return self._send(code, body, "application/json; charset=utf-8", cookie)

    def _adres(self) -> str:
        """Чей запрос: за прокси Next настоящий адрес — последний в
        X-Forwarded-For (его дописывает сам Next). Первый пишет браузер,
        им лимит попыток обходился бы подменой заголовка."""
        xff = self.headers.get("X-Forwarded-For", "")
        return xff.split(",")[-1].strip() or self.client_address[0]

    def _sessiya(self):
        from http.cookies import SimpleCookie
        c = SimpleCookie()
        try:
            c.load(self.headers.get("Cookie", ""))
        except Exception:
            return None
        m = c.get(auth.COOKIE)
        return auth.kto(m.value if m else None)

    def _dostup(self):
        """Что можно вошедшему (auth.dostup) или None — нужен вход."""
        return auth.dostup(self._sessiya())

    def _zapis_nelzya(self, path: str, kto: str) -> bool:
        """Запись со страницы — только с разделом, к которому она относится.
        Нельзя — ответ 403 уже ушёл и True: вызвавший сразу выходит
        (_json ничего не возвращает, проверять надо этот флаг)."""
        dostup = auth.dostup(kto)
        if uchetki.mozhno(dostup, RZ.ZAPIS.get(path, ())) and uchetki.menyat(dostup):
            return False
        # тело запроса не дочитано — сокет больше не годится, прокси должен это знать
        self.close_connection = True
        self._send(403, json.dumps({"error": "нет доступа к этому разделу"}, ensure_ascii=False).encode("utf-8"),
                   "application/json; charset=utf-8", extra=[("Connection", "close")])
        return True

    def _polzovateli(self, metod: str):
        """GET/POST /api/users — экран «Пользователи», только владелец (uchetki.py)."""
        kto = self._sessiya()
        d = {}
        if metod == "POST":
            if "application/json" not in self.headers.get("Content-Type", ""):
                return self._json(415, {"error": "нужен JSON"})
            if kto and not self._svoy_origin():
                return self._json(403, {"error": "запрос не со страницы дашборда"})
            try:
                n = min(int(self.headers.get("Content-Length") or 0), 16384)
                d = json.loads(self.rfile.read(n) or b"{}")
                if not isinstance(d, dict):
                    raise ValueError
            except Exception:
                return self._json(400, {"error": "не разобрал запрос"})
        else:
            qs = parse_qs((self.path or "").partition("?")[2])
            d = {"lang": qs.get("lang", [""])[0]}
        code, otvet = uchetki.zapros_vladeltsa(kto, metod, d, RZ.VSE, RZ.ROLI)
        cookie = ""
        if code == 200 and metod == "POST":
            sys.stderr.write("  👤 {} {} учётку «{}»\n".format(kto, d.get("deystvie"), str(d.get("imya"))[:40]))
            if otvet.pop("sam", False) and auth.dostup(kto):   # поменял себя — свой вход заново
                cookie = self._cookie(auth.vydat(kto), auth.SROK)
        otvet.pop("sam", None)
        return self._json(code, otvet, cookie)

    def _profil(self, metod: str):
        """GET/POST /api/profil — свой профиль (uchetki.zapros_profilya). Старый
        пароль подбирать нельзя: тот же лимит попыток, что у входа. Тело запроса
        в журнал сервера не пишем — там контакты человека."""
        kto = self._sessiya()
        d = {}
        adres = self._adres()
        if metod == "POST":
            if "application/json" not in self.headers.get("Content-Type", ""):
                return self._json(415, {"error": "нужен JSON"})
            if kto and not self._svoy_origin():
                return self._json(403, {"error": "запрос не со страницы дашборда"})
            try:
                n = min(int(self.headers.get("Content-Length") or 0), 16384)
                d = json.loads(self.rfile.read(n) or b"{}")
                if not isinstance(d, dict):
                    raise ValueError
            except Exception:
                return self._json(400, {"error": "не разобрал запрос"})
            if d.get("deystvie") == "parol":
                zhdat = auth.zablokirovan(adres)
                if zhdat:
                    return self._json(429, {"error": "Слишком много попыток. Подождите {} мин.".format(zhdat // 60 + 1)})
        else:
            qs = parse_qs((self.path or "").partition("?")[2])
            d = {"lang": qs.get("lang", [""])[0]}
        code, otvet = uchetki.zapros_profilya(kto, metod, d, RZ.ROLI, RZ.VSE)
        cookie = ""
        if metod == "POST" and d.get("deystvie") == "parol":
            if code == 403:
                auth.neudacha(adres)
            elif code == 200:
                auth.sbros(adres)
        if code == 200 and otvet.pop("novyy_vhod", False):     # свой пароль сменил — этот вход оставить
            cookie = self._cookie(auth.vydat(kto), auth.SROK)
        if code == 200 and otvet.get("vyshel"):
            cookie = self._cookie("", 0)
        if code == 200 and metod == "POST":
            sys.stderr.write("  👤 {} — свой профиль: {}\n".format(kto, str(d.get("deystvie"))[:20]))
        return self._json(code, otvet, cookie)

    def _cookie(self, znach: str, srok: int) -> str:
        return "{}={}; Path=/; HttpOnly; SameSite=Strict; Max-Age={}".format(
            auth.COOKIE, znach, srok)

    def _svoy_origin(self) -> bool:
        """Запрос пришёл со своей страницы. Origin браузер ставит сам,
        скрипт чужого сайта его не подделает. Нет заголовка (curl, старый
        браузер) — пропускаем: от CSRF держат SameSite=Strict и JSON."""
        origin = self.headers.get("Origin")
        if not origin:
            return True
        host = (self.headers.get("X-Forwarded-Host") or self.headers.get("Host") or "").split(",")[0].strip()
        return origin.split("://", 1)[-1].rstrip("/") == host

    def _nastroyka(self):
        """POST /api/settings {key, value | reset, lang} — правка правил.
        Что и в каких границах можно — web/nastroyki.py."""
        if "application/json" not in self.headers.get("Content-Type", ""):
            return self._json(415, {"error": "нужен JSON"})
        kto = self._sessiya()
        if not kto:
            return self._json(401, {"error": "нужен вход"})
        if not self._svoy_origin():
            return self._json(403, {"error": "запрос не со страницы дашборда"})
        if self._zapis_nelzya("/api/settings", kto):
            return
        try:
            n = min(int(self.headers.get("Content-Length") or 0), 4096)
            d = json.loads(self.rfile.read(n) or b"{}")
            key = str(d.get("key", ""))
            uz = d.get("lang") == "uz"
        except Exception:
            return self._json(400, {"error": "не разобрал запрос"})
        try:
            r = nastroyki.izmenit(CLIENT, key, None if d.get("reset") else d.get("value"), kto)
        except nastroyki.Otkaz as e:
            return self._json(e.code, {"error": e.uz if uz else e.ru})
        except Exception as exc:
            return self._json(500, {"error": "не записал: {}".format(exc)})
        sys.stderr.write("  ✎ {} поменял {} → {}\n".format(kto, key, r["value"]))
        return self._json(200, r)

    def _yetkazish(self):
        """POST /api/yetkazish {deystvie: naznachit|snyat, supplier, dney, lang} —
        свой срок доставки поставщику (db/yetkazish.py). Заказ берёт его вместо
        общего lead_days для товаров этого поставщика."""
        if "application/json" not in self.headers.get("Content-Type", ""):
            return self._json(415, {"error": "нужен JSON"})
        kto = self._sessiya()
        if not kto:
            return self._json(401, {"error": "нужен вход"})
        if not self._svoy_origin():
            return self._json(403, {"error": "запрос не со страницы дашборда"})
        if self._zapis_nelzya("/api/yetkazish", kto):
            return
        try:
            n = min(int(self.headers.get("Content-Length") or 0), 4096)
            d = json.loads(self.rfile.read(n) or b"{}")
            uz = d.get("lang") == "uz"
            deystvie = str(d.get("deystvie", ""))
        except Exception:
            return self._json(400, {"error": "не разобрал запрос"})
        if deystvie not in ("naznachit", "snyat"):
            return self._json(400, {"error": "Nima qilish kerakligi tushunarsiz" if uz else "Не понял, что сделать"})
        try:
            con = O.connect(DB_PATH)
            try:
                r = (YK.naznachit(con, d.get("supplier"), d.get("dney"), kto) if deystvie == "naznachit"
                     else YK.snyat(con, d.get("supplier"), kto))
            finally:
                con.close()
        except YK.Otkaz as e:
            return self._json(400, {"error": e.uz if uz else e.ru})
        except Exception as exc:
            return self._json(500, {"error": "не записал: {}".format(exc)})
        sys.stderr.write("  🚚 {} срок доставки «{}» → {}\n".format(kto, r["supplier"][:40], r["days"]))
        return self._json(200, r)

    def _srok(self):
        """POST /api/srok {deystvie: naznachit|snyat, supplier, srok, summa,
        primechanie, lang} — срок оплаты долга поставщику (db/sroki.py)."""
        if "application/json" not in self.headers.get("Content-Type", ""):
            return self._json(415, {"error": "нужен JSON"})
        kto = self._sessiya()
        if not kto:
            return self._json(401, {"error": "нужен вход"})
        if not self._svoy_origin():
            return self._json(403, {"error": "запрос не со страницы дашборда"})
        if self._zapis_nelzya("/api/srok", kto):
            return
        try:
            n = min(int(self.headers.get("Content-Length") or 0), 4096)
            d = json.loads(self.rfile.read(n) or b"{}")
            uz = d.get("lang") == "uz"
            deystvie = str(d.get("deystvie", ""))
        except Exception:
            return self._json(400, {"error": "не разобрал запрос"})
        if deystvie not in ("naznachit", "snyat"):
            return self._json(400, {"error": "Nima qilish kerakligi tushunarsiz" if uz else "Не понял, что сделать"})
        try:
            con = O.connect(DB_PATH)
            try:
                if deystvie == "naznachit":
                    r = SR.naznachit(con, d.get("supplier"), d.get("srok"), d.get("summa"),
                                     d.get("primechanie") or "", kto)
                else:
                    r = SR.snyat(con, d.get("supplier"), kto)
            finally:
                con.close()
        except SR.Otkaz as e:
            return self._json(400, {"error": e.uz if uz else e.ru})
        except Exception as exc:
            return self._json(500, {"error": "не записал: {}".format(exc)})
        sys.stderr.write("  ⏰ {} {} срок «{}»\n".format(kto, "назначил" if deystvie == "naznachit" else "снял",
                                                         r.get("supplier", "")[:40]))
        return self._json(200, r)

    def _sprosit(self):
        """Вопрос агенту про блок, сумму, цену или товар (web/sprosit.py)."""
        if "application/json" not in self.headers.get("Content-Type", ""):
            return self._json(415, {"error": "нужен JSON"})
        kto = self._sessiya()
        if not kto:
            return self._json(401, {"error": "нужен вход"})
        if not self._svoy_origin():
            return self._json(403, {"error": "запрос не со страницы дашборда"})
        try:
            n = min(int(self.headers.get("Content-Length") or 0), 32768)
            d = json.loads(self.rfile.read(n) or b"{}")
            ctx = d.get("ctx") if isinstance(d.get("ctx"), dict) else {}
            uz = d.get("lang") == "uz"
        except Exception:
            return self._json(400, {"error": "не разобрал запрос"})
        try:
            jid = sprosit.nachat(str(d.get("q", "")), ctx, "uz" if uz else "ru", kto, d.get("prev"),
                                 dostup=auth.dostup(kto))
        except sprosit.Zanyat:
            return self._json(429, {"error": "Agent band — bir daqiqadan keyin soʻrang" if uz
                                    else "Агент занят другими вопросами — спросите через минуту"})
        except ValueError as e:
            return self._json(400, {"error": str(e)})
        sys.stderr.write("  ? {} спросил про «{}»\n".format(kto, str(ctx.get("title", ""))[:60]))
        return self._json(200, {"id": jid})

    def _eksport(self):
        """POST /api/export — таблица раздела файлом: Excel, CSV или PDF.
        Что в файле, присылает страница; формат собирает web/eksport.py."""
        if "application/json" not in self.headers.get("Content-Type", ""):
            return self._json(415, {"error": "нужен JSON"})
        kto = self._sessiya()
        if not kto:
            return self._json(401, {"error": "нужен вход"})
        if not self._svoy_origin():
            return self._json(403, {"error": "запрос не со страницы дашборда"})
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = 0
        if n <= 0 or n > eksport.MAX_TELO:
            # тело не дочитано — сокет больше не годится, прокси должен это знать
            self.close_connection = True
            return self._send(413, json.dumps({"error": "таблица слишком большая для выгрузки"},
                                              ensure_ascii=False).encode("utf-8"),
                              "application/json; charset=utf-8", extra=[("Connection", "close")])
        try:
            telo = json.loads(self.rfile.read(n))
            # Таблицу присылает страница, но раздел проверяем: учётке без
            # раздела выгрузка его таблицы — 403, даже если строки у неё откуда-то есть.
            dostup = auth.dostup(kto)
            if not uchetki.vse_razdely(dostup):
                razdel = str((telo or {}).get("razdel") or "") if isinstance(telo, dict) else ""
                if razdel not in RZ.RAZDELY or not uchetki.mozhno(dostup, [razdel]):
                    return self._json(403, {"error": "нет доступа к этому разделу"})
            d = eksport.razobrat(telo)
        except eksport.Oshibka as e:
            return self._json(400, {"error": str(e)})
        except ValueError:
            return self._json(400, {"error": "не разобрал запрос"})
        try:
            body, ctype, imya = eksport.sobrat(d)
        except Exception as exc:
            return self._json(500, {"error": "не собрал файл: {}".format(exc)})
        sys.stderr.write("  ⇩ {} выгрузил «{}» в {}\n".format(kto, d["title"][:60], d["fmt"]))
        return self._send(200, body, ctype, extra=[("Content-Disposition", eksport.disposition(imya))])

    def do_POST(self):
        path = (self.path or "/").split("?")[0]
        if path == "/api/logout":
            return self._json(200, {"ok": True}, self._cookie("", 0))
        if path == "/api/export":
            return self._eksport()
        if path == "/api/settings":
            return self._nastroyka()
        if path == "/api/ask":
            return self._sprosit()
        if path == "/api/srok":
            return self._srok()
        if path == "/api/yetkazish":
            return self._yetkazish()
        if path == "/api/users":
            return self._polzovateli("POST")
        if path == "/api/profil":
            return self._profil("POST")
        if path != "/api/login":
            return self._send(404, b"not found", "text/plain; charset=utf-8")
        # Только JSON: форму с чужого сайта браузер так не отправит.
        if "application/json" not in self.headers.get("Content-Type", ""):
            return self._json(415, {"error": "нужен JSON"})
        adres = self._adres()
        zhdat = auth.zablokirovan(adres)
        if zhdat:
            return self._json(429, {"error": "Слишком много попыток. Подождите {} мин.".format(zhdat // 60 + 1)})
        try:
            n = min(int(self.headers.get("Content-Length") or 0), 4096)
            d = json.loads(self.rfile.read(n) or b"{}")
            imya, parol = str(d.get("user", "")).strip(), str(d.get("password", ""))
        except Exception:
            return self._json(400, {"error": "не разобрал запрос"})
        if not auth.nastroen():
            return self._json(503, {"error": "Пароль ещё не задан: python3 -m taminot.web.auth set ИМЯ"})
        if not auth.proverit(imya, parol):
            auth.neudacha(adres)
            sys.stderr.write("  ✗ неверный вход: {} с {}\n".format(imya[:40], adres))
            return self._json(401, {"error": "Неверное имя или пароль"})
        auth.sbros(adres)
        imya = auth.kanon(imya)                   # «admin» → вход на учётку «Admin»
        auth.otmetit_vhod(imya)
        return self._json(200, {"user": imya}, self._cookie(auth.vydat(imya), auth.SROK))

    def do_GET(self):
        path = (self.path or "/").split("?")[0]

        if path == "/api/me":
            ya = uchetki.dlya_stranicy(self._dostup())
            return self._json(200 if ya else 401, ya or {"user": None})

        if path == "/api/users":
            return self._polzovateli("GET")
        if path == "/api/profil":
            return self._profil("GET")

        if path in ("/", "/index.html"):
            with open(PAGE, "rb") as fh:
                return self._send(200, fh.read(), "text/html; charset=utf-8")

        if path == "/api/state":
            dostup = self._dostup()
            if not dostup:
                return self._json(401, {"error": "нужен вход"})
            try:
                qs = parse_qs((self.path or "").partition("?")[2])
                lang = "uz" if qs.get("lang", [""])[0] == "uz" else "ru"
                raw = (qs.get("budget", [""])[0] or "").replace(" ", "")
                budget = float(raw) if raw.isdigit() and 0 < float(raw) < 1e13 else None
                # Освежить данные из учёта перед сбором (ingest/svezhest.py).
                # Пока учёт не подключён, шаг пустой; сбой — collect покажет
                # прошлый снимок с его временем.
                try:
                    svezhest.dlya_stranicy(DB_PATH)
                except Exception as exc:
                    sys.stderr.write("  ✗ svezhest: {}\n".format(str(exc)[:200]))
                data = collect(DB_PATH, CLIENT, lang, budget)
            except Exception as exc:              # лучше показать причину
                data = {"meta": {"db_path": DB_PATH},
                        "error": "Сбор состояния упал: {}".format(exc)}
            data = uchetki.vyrezat(data, dostup, RZ.karta("state"), RZ.VSEGDA_STATE)
            data["ya"] = uchetki.dlya_stranicy(dostup)
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            return self._send(200, body, "application/json; charset=utf-8")

        if path == "/api/ask":
            kto = self._sessiya()
            if not kto:
                return self._json(401, {"error": "нужен вход"})
            qs = parse_qs((self.path or "").partition("?")[2])
            st = sprosit.sostoyanie(qs.get("id", [""])[0], kto)
            return self._json(200 if st else 404, st or {"error": "нет такого вопроса"})

        # Живая лента: что пишут в группе и чем заняты агенты. Страница
        # спрашивает раз в три секунды, поэтому без collect — только
        # хвосты журнала и транскриптов (live.py).
        if path == "/api/live":
            dostup = self._dostup()
            if not dostup:
                return self._json(401, {"error": "нужен вход"})
            if not uchetki.mozhno(dostup, RZ.s("live")):
                return self._json(403, {"error": "нет доступа к живой ленте"})
            try:
                data = collect_live(ROOT, CLIENT)
            except Exception as exc:
                data = {"feed": [], "agents": [],
                        "error": "Живая лента упала: {}".format(exc)}
            return self._json(200, data)

        self._send(404, b"not found", "text/plain; charset=utf-8")


def main():
    global DB_PATH, CLIENT
    ap = argparse.ArgumentParser(description="Дашборд агента Taminot")
    default_db = os.environ.get("TAMINOT_DB") or os.path.join(
        os.path.dirname(os.path.dirname(os.path.dirname(HERE))),
        "data", "taminot.db")
    ap.add_argument("--db", default=default_db)
    ap.add_argument("--client", default=os.environ.get("CLIENT", "citypharm"))
    ap.add_argument("--port", type=int, default=8275)
    args = ap.parse_args()

    DB_PATH = os.path.abspath(args.db)
    CLIENT = args.client
    RZ.podklyuchit_zhurnal(DB_PATH)          # кто кого завёл — в audit_log этой базы
    if auth.nastroen() and not any(u["vladelec"] for u in auth.spisok()):
        print("  ! владельца нет — экран «Пользователи» никому не виден. Назначить: "
              "{} owner ИМЯ".format(auth.PROG))

    # Поток на соединение: сбор состояния читает базу и занимает
    # секунды, а на одном потоке это значит, что вторая вкладка
    # ждёт первую.
    srv = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print("Дашборд: http://127.0.0.1:{}".format(args.port))
    print("База:    {}{}".format(
        DB_PATH, "" if os.path.exists(DB_PATH) else "  ← НЕТ ФАЙЛА"))
    print("Клиент:  {}".format(CLIENT))
    print("Ctrl+C — остановить")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nостановлен")


if __name__ == "__main__":
    main()
