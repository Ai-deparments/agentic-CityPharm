"""Учётки и доступ по разделам (web/auth.py, web/uchetki.py, web/razdely.py).

Главное: учётка с частью разделов не получает чужие числа ни в одном
ответе API — не «меню спрятало», а сервер не отправил. Состояние здесь
поддельное: у каждого блока своё число-метка, и по меткам видно, что ушло
в ответ. Числа придуманные.
"""
import http.client
import json
import os
import re
import secrets
import threading
from http.server import ThreadingHTTPServer

import pytest

from src.taminot.db import orders as O
from src.taminot.web import server as srv

auth, uchetki, RZ = srv.auth, srv.uchetki, srv.RZ
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SIDEBAR = os.path.join(ROOT, "ui", "app", "components", "Sidebar.tsx")

# Учётка «только отчёты и заказы после «да»».
MOI = ["hisobot", "buyurtmalar"]


def _metka(i: int) -> int:
    return 900_000_000 + i * 1111


def poddelnoe_state():
    """Каждый верхний ключ настоящего состояния — со своей меткой."""
    klyuchi = ["kpi", "order", "abc", "dead", "quality", "suppliers", "sales_daily", "qimmat", "ref",
               "dolgi", "postavshiki", "tovary", "plan", "filialy", "yetkazish", "qoidalar", "bugun",
               "zakazy", "tolov", "foyda", "readiness"]
    st = {k: {"v": _metka(i), "text": "metka {}".format(_metka(i))} for i, k in enumerate(klyuchi)}
    st["order"].update(total_rows=_metka(50), rows=[{"x": _metka(51)}])
    st["dead"].update(by_cat=[{"x": _metka(52)}], total={"raw": _metka(53)}, total_rows=1)
    st["zakazy"]["drafts"] = [{"x": _metka(54)}]
    st["dolgi"].update(kind="billz", billz_total={"raw": _metka(55)}, rows=[{"x": _metka(56)}])
    st["meta"] = {"client": "citypharm", "today": "2026-10-28"}
    st["team"] = {"members": [{"key": "boshliq", "live": True}]}
    st["freshness"] = {"stock_date": "28.10", "last_sale": "27.10", "stale_days": 0,
                       "fx": {"rate": _metka(60)}, "stores": 2, "suppliers": _metka(61),
                       "manba": {"text": "данные на 10:00", "live": True}}
    st["novyy_blok"] = {"v": _metka(70)}          # о нём карта ещё не знает — не уходит
    return st



def chisla(body: bytes):
    return {int(x) for x in re.findall(rb"9\d{8}", body)}


@pytest.fixture
def stend(tmp_path, monkeypatch):
    db = str(tmp_path / "t.db")
    O.connect(db).close()
    monkeypatch.setattr(auth, "PUT", str(tmp_path / "auth.json"))
    monkeypatch.setattr(auth, "KRUGOV", 1)
    monkeypatch.setattr(srv, "DB_PATH", db)
    monkeypatch.setattr(srv, "collect", lambda *a, **k: poddelnoe_state())
    monkeypatch.setattr(srv, "collect_live", lambda *a, **k: {"feed": [{"t": "summa {}".format(_metka(200))}],
                                                               "agents": []})
    monkeypatch.setattr(srv.svezhest, "dlya_stranicy", lambda *a, **k: None)     # в учёт не ходим
    monkeypatch.setattr(auth, "ZHURNAL_PISAT", auth._pisat_fayl)
    monkeypatch.setattr(auth, "ZHURNAL_CHITAT", auth._chitat_fayl)
    assert RZ.podklyuchit_zhurnal(db)
    auth.sozdat("cli:test", "ega", "parol-ega-12345", vladelec_=True)
    auth.sozdat("ega", "abc", "parol-abc-12345", razdely=MOI, vse=list(RZ.VSE))
    # вход до 28.10: без роли — все разделы, не владелец
    d = json.load(open(auth.PUT))
    sol = secrets.token_bytes(16)
    d["users"]["staryy"] = {"salt": sol.hex(), "iter": 1, "hash": auth._hash("staryy-parol-1", sol, 1)}
    json.dump(d, open(auth.PUT, "w"))
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), srv.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    def zapros(metod, path, body=None, imya=None, cookie=None):
        c = http.client.HTTPConnection("127.0.0.1", httpd.server_address[1], timeout=10)
        h = {"Content-Type": "application/json"}
        if imya or cookie:
            h["Cookie"] = "{}={}".format(auth.COOKIE, cookie or auth.vydat(imya))
        c.request(metod, path, body=None if body is None else json.dumps(body), headers=h)
        r = c.getresponse()
        out = r.status, r.read(), r.getheader("Set-Cookie") or ""
        c.close()
        return out

    yield zapros, db
    httpd.shutdown()


def test_razdely_karty_sovpadayut_s_menyu():
    """Ключи карты — те же id, что в меню. Новый раздел меню без строки
    в razdely.py — красный тест, а не молча закрытый раздел."""
    menyu = re.findall(r'\{ id: "([a-z_]+)", icon:', open(SIDEBAR, encoding="utf-8").read())
    menyu = [m for m in menyu if m not in ("polzovateli", "profil")]   # экраны учётки, не разделы доступа
    assert menyu and set(menyu) == set(RZ.RAZDELY) == set(RZ.VSE)


def test_urezannaya_uchetka_ne_poluchaet_chuzhih_chisel(stend):
    zapros, _ = stend
    st = poddelnoe_state()
    vse_chisla = chisla(json.dumps(st).encode()) | {_metka(200)}
    moi = chisla(json.dumps({k: st[k] for k in ("zakazy", "abc", "dead", "quality", "readiness")}).encode())
    poluchil = set()
    for path in ("/api/state?lang=ru", "/api/state?lang=uz", "/api/live",
                 "/api/me", "/api/users"):
        code, body, _ = zapros("GET", path, imya="abc")
        assert code in (200, 403), path
        poluchil |= chisla(body)
    assert poluchil <= moi, sorted(poluchil - moi)
    assert vse_chisla - moi                        # чужие метки в данных есть — и не дошли
    # своё — пришло
    code, body, _ = zapros("GET", "/api/state", imya="abc")
    d = json.loads(body)
    assert d["zakazy"]["v"] == st["zakazy"]["v"] and "order" not in d and "novyy_blok" not in d
    assert {k: d["ya"][k] for k in ("user", "vladelec", "razdely", "da")} == \
        {"user": "abc", "vladelec": False, "razdely": MOI, "da": False}
    assert d["freshness"] == {"stock_date": "28.10", "last_sale": "27.10", "stale_days": 0,
                              "manba": st["freshness"]["manba"]}


def test_pryamoy_zapros_k_chuzhomu_403(stend, monkeypatch):
    zapros, _ = stend
    vyzovy = []
    for mod, fn in ((srv.nastroyki, "izmenit"), (srv.SR, "snyat"), (srv.SR, "naznachit"),
                    (srv.YK, "naznachit"), (srv.YK, "snyat")):
        monkeypatch.setattr(mod, fn, lambda *a, _f=fn, **k: vyzovy.append(_f))
    auth.smenit_dostup("ega", "abc", ["buyurtmalar"], vse=list(RZ.VSE))
    assert zapros("GET", "/api/live", imya="abc")[0] == 403
    assert zapros("GET", "/api/users", imya="abc")[0] == 403
    for path, body in (("/api/settings", {"key": "lead_days", "value": 5}),
                       ("/api/yetkazish", {"deystvie": "naznachit", "supplier": "A", "dney": 5}),
                       ("/api/srok", {"deystvie": "snyat", "supplier": "A"}),
                       ("/api/users", {"deystvie": "sozdat", "imya": "x1", "parol": "dlinnyy-parol"})):
        assert zapros("POST", path, body, imya="abc")[0] == 403, path
    # и правда не записали: 403 — не только код ответа (была ошибка: запись шла следом)
    assert vyzovy == []
    tablica = {"fmt": "csv", "title": "T", "cols": [{"h": "a"}], "rows": [[{"t": "1"}]]}
    assert zapros("POST", "/api/export", {**tablica, "razdel": "zakaz"}, imya="abc")[0] == 403
    assert zapros("POST", "/api/export", tablica, imya="abc")[0] == 403
    assert zapros("POST", "/api/export", {**tablica, "razdel": "buyurtmalar"}, imya="abc")[0] == 200
    # вход до 28.10 и владелец — всё как было
    for imya in ("staryy", "ega"):
        assert zapros("POST", "/api/export", tablica, imya=imya)[0] == 200
        code, body, _ = zapros("GET", "/api/state", imya=imya)
        assert "order" in json.loads(body) and "novyy_blok" in json.loads(body)
        assert zapros("GET", "/api/live", imya=imya)[0] == 200
    assert zapros("GET", "/api/users", imya="staryy")[0] == 403      # но учётки — только владелец


def test_vladelec_zavodit_menyaet_udalyaet(stend):
    zapros, db = stend
    code, body, _ = zapros("POST", "/api/users", {"deystvie": "sozdat", "imya": "kassa", "gen": True,
                                                   "razdely": ["hisobot", "tovary"], "da": True}, imya="ega")
    assert code == 200
    r = json.loads(body)
    parol = r["parol"]                                  # придуманный — один раз, в этом ответе
    assert len(parol) >= auth.MIN_PAROL and r["user"]["razdely"] == ["hisobot", "tovary"]
    assert zapros("POST", "/api/login", {"user": "kassa", "password": parol})[0] == 200
    code, body, _ = zapros("GET", "/api/users", imya="ega")
    spisok = json.loads(body)
    assert {u["imya"] for u in spisok["users"]} == {"ega", "abc", "staryy", "kassa"}
    txt = body.decode()
    dfile = json.load(open(auth.PUT))
    for u in dfile["users"].values():                   # ни хеша, ни соли в ответе
        assert u["hash"] not in txt and u["salt"] not in txt
    assert parol not in txt and "parol-abc" not in txt
    # неизвестный раздел и короткий пароль — отказ
    assert zapros("POST", "/api/users", {"deystvie": "sozdat", "imya": "y", "parol": "1"}, imya="ega")[0] == 400
    assert zapros("POST", "/api/users", {"deystvie": "dostup", "imya": "kassa", "razdely": ["net_takogo"]},
                  imya="ega")[0] == 400
    # смена доступов — старый вход кассы больше не работает
    staryy = auth.vydat("kassa")
    assert zapros("GET", "/api/state", cookie=staryy)[0] == 200
    assert zapros("POST", "/api/users", {"deystvie": "dostup", "imya": "kassa", "razdely": ["hisobot"]},
                  imya="ega")[0] == 200
    assert zapros("GET", "/api/state", cookie=staryy)[0] == 401
    staryy = auth.vydat("kassa")
    assert zapros("POST", "/api/users", {"deystvie": "parol", "imya": "kassa", "parol": "novyy-parol-123"},
                  imya="ega")[0] == 200
    assert zapros("GET", "/api/state", cookie=staryy)[0] == 401
    assert zapros("POST", "/api/login", {"user": "kassa", "password": "novyy-parol-123"})[0] == 200
    # себя не удалить, единственного владельца не снять
    assert zapros("POST", "/api/users", {"deystvie": "udalit", "imya": "ega"}, imya="ega")[0] == 409
    assert zapros("POST", "/api/users", {"deystvie": "dostup", "imya": "ega", "razdely": ["hisobot"]},
                  imya="ega")[0] == 409
    assert auth.vladelec("ega")
    # свой пароль: старый вход гаснет, новый приходит cookie
    code, _, cookie = zapros("POST", "/api/users", {"deystvie": "parol", "imya": "ega", "parol": "ega-novyy-123"},
                             imya="ega")
    assert code == 200 and cookie.startswith(auth.COOKIE + "=")
    assert zapros("GET", "/api/users", cookie=cookie.split(";")[0].split("=", 1)[1])[0] == 200
    assert zapros("POST", "/api/users", {"deystvie": "udalit", "imya": "kassa"}, imya="ega")[0] == 200
    assert auth.dostup("kassa") is None
    # журнал — в audit_log, без паролей
    con = O.connect(db)
    rows = con.execute("SELECT action, before_json, after_json FROM audit_log WHERE action LIKE 'uchetka_%'").fetchall()
    con.close()
    deystviya = [r[0] for r in rows]
    assert deystviya[:2] == ["uchetka_sozdat", "uchetka_sozdat"] and "uchetka_udalit" in deystviya
    assert all(parol not in (r[1] or "") + (r[2] or "") for r in rows)
    z = auth.zhurnal(5)
    assert z[0]["deystvie"] == "udalit" and z[0]["kem"] == "ega" and z[0]["komu"] == "kassa"


def test_dva_vladeltsa_mozhno_snyat_sebya(stend):
    auth.smenit_dostup("ega", "abc", None, vladelec_=True, vse=list(RZ.VSE))
    auth.smenit_dostup("ega", "ega", ["hisobot"], vse=list(RZ.VSE))
    assert not auth.vladelec("ega") and auth.vladelec("abc")
    with pytest.raises(auth.Otkaz):
        auth.smenit_dostup("abc", "abc", ["hisobot"], vse=list(RZ.VSE))


def test_staryy_vhod_bez_versii_rabotaet(stend):
    """Cookie, выданная до 28.10 («имя|срок»), не выкидывает людей при обновлении."""
    import hashlib
    import hmac
    import time
    d = json.load(open(auth.PUT))
    telo = "staryy|{}".format(int(time.time()) + 100).encode()
    tok = auth._b64(telo) + "." + auth._b64(hmac.new(bytes.fromhex(d["key"]), telo, hashlib.sha256).digest())
    assert auth.kto(tok) == "staryy"
    assert auth.dostup("staryy")["razdely"] is None and not auth.vladelec("staryy")


def test_cli_owner(stend, capsys):
    auth._main(["owner", "staryy"])
    assert auth.vladelec("staryy")
    auth._main(["set", "novyy", "--gen", "--razdely", "hisobot,zakaz"])
    out = capsys.readouterr().out
    assert "показываю один раз" in out
    assert auth.dostup("novyy")["razdely"] == ["hisobot", "zakaz"]
    auth._main(["list", "-v"])
    assert "владелец" in capsys.readouterr().out


def test_sprosit_tolko_komandy_svoih_razdelov():
    from src.taminot.web import sprosit as S
    d = {"imya": "abc", "vladelec": False, "razdely": MOI, "da": False}
    tochnye, pref = S.komandy(d)
    imena = [k for k, _ in tochnye] + pref
    assert set(imena) == {"zakaz list", "zakaz late", "abc", "dead", "quality", "zakaz show"}
    rules = " ".join(S.razresheno(d))
    for chuzhoe in ("sql", "debts", "order)", "prices", "schema", "suppliers"):
        assert chuzhoe not in rules, chuzhoe
    sis = S.sistema("ru", d)
    assert " sql " not in sis and "debts —" not in sis and "нет доступа" in sis
    assert "sql:*" in " ".join(S.razresheno(None)) and "нет доступа" not in S.sistema("ru")
    argv = S.komanda("q", "ru", None, d)
    assert "Bash({} sql:*)".format(S.ASK) not in argv


# ── роли, профиль, логин без регистра, перенос старого файла (28.10, вечер) ──

def _cookie(set_cookie: str) -> str:
    return set_cookie.split(";")[0].split("=", 1)[1]


def test_roli_iz_koda_i_svoi(stend):
    zapros, _ = stend
    for rid, r in RZ.ROLI.items():                       # галочки ролей — известные разделы
        assert r["ru"] and r["uz"] and (r.get("razdely") is None or set(r["razdely"]) <= set(RZ.VSE)), rid
    assert [r for r in RZ.ROLI.values() if r.get("vladelec")] == [RZ.ROLI["vladelec"]]
    code, body, _ = zapros("GET", "/api/users?lang=uz", imya="ega")
    roli = {r["id"]: r for r in json.loads(body)["roli"]}
    assert roli["nablyudatel"]["nazv"] == "Kuzatuvchi" and not roli["nablyudatel"]["svoya"]
    assert roli["vladelec"]["u_kogo"] == ["ega"]
    # только роль, без галочек — галочки из роли; с галочками — как прислали (поправлено руками)
    code, body, _ = zapros("POST", "/api/users", {"deystvie": "sozdat", "imya": "nab", "gen": True,
                                                   "shablon": "nablyudatel"}, imya="ega")
    u = json.loads(body)["user"]
    assert code == 200 and u["shablon"] == "nablyudatel" and u["razdely"] == RZ.ROLI["nablyudatel"]["razdely"]
    assert not u["da"] and not u["vladelec"]
    code, body, _ = zapros("POST", "/api/users", {"deystvie": "sozdat", "imya": "buh", "gen": True,
                                                   "shablon": "buhgalter", "razdely": ["dolgi"], "da": True}, imya="ega")
    assert json.loads(body)["user"]["razdely"] == ["dolgi"] and json.loads(body)["user"]["shablon"] == "buhgalter"
    assert zapros("POST", "/api/users", {"deystvie": "sozdat", "imya": "x2", "gen": True, "shablon": "net"},
                  imya="ega")[0] == 400
    # своя роль: имя + галочки + «да»; имя роли из кода занято
    assert zapros("POST", "/api/users", {"deystvie": "rol_sozdat", "nazv": "наблюдатель", "razdely": ["dolgi"]},
                  imya="ega")[0] == 409
    code, body, _ = zapros("POST", "/api/users", {"deystvie": "rol_sozdat", "nazv": "Кассир", "razdely": ["tolov"],
                                                   "da": True}, imya="ega")
    rid = json.loads(body)["rol"]["id"]
    assert code == 200 and rid.startswith("svoya_")
    assert zapros("POST", "/api/users", {"deystvie": "dostup", "imya": "abc", "shablon": rid}, imya="ega")[0] == 200
    assert auth.dostup("abc")["razdely"] == ["tolov"] and auth.dostup("abc")["da"]
    # правка роли — сразу у всех с этой ролью, их старые входы гаснут
    staryy = auth.vydat("abc")
    code, body, _ = zapros("POST", "/api/users", {"deystvie": "rol_izmenit", "id": rid, "nazv": "Кассир",
                                                   "razdely": ["tolov", "dolgi"], "da": False}, imya="ega")
    assert code == 200 and json.loads(body)["rol"]["izmeneny"] == ["abc"]
    assert auth.dostup("abc")["razdely"] == ["tolov", "dolgi"] and not auth.dostup("abc")["da"]
    assert zapros("GET", "/api/state", cookie=staryy)[0] == 401
    # роли из кода не меняются и не удаляются
    assert zapros("POST", "/api/users", {"deystvie": "rol_izmenit", "id": "direktor", "nazv": "X1"}, imya="ega")[0] == 400
    assert zapros("POST", "/api/users", {"deystvie": "rol_udalit", "id": "direktor"}, imya="ega")[0] == 400
    # удаление роли, которая у кого-то стоит: сначала 409 с именами, потом — по подтверждению
    code, body, _ = zapros("POST", "/api/users", {"deystvie": "rol_udalit", "id": rid}, imya="ega")
    assert code == 409 and "abc" in json.loads(body)["error"]
    code, body, _ = zapros("POST", "/api/users", {"deystvie": "rol_udalit", "id": rid, "prinuditelno": True},
                           imya="ega")
    assert code == 200 and json.loads(body)["byli"] == ["abc"]
    assert auth.dostup("abc")["shablon"] == "" and auth.dostup("abc")["razdely"] == ["tolov", "dolgi"]
    assert "roli" in json.load(open(auth.PUT))          # там же, в файле учёток
    # не владелец — ни ролей, ни учёток
    assert zapros("POST", "/api/users", {"deystvie": "rol_sozdat", "nazv": "Моя", "razdely": []}, imya="abc")[0] == 403


def test_vladelec_zavodit_vladeltsa_posledniy_ostayotsya(stend, capsys):
    zapros, _ = stend
    code, body, _ = zapros("POST", "/api/users", {"deystvie": "sozdat", "imya": "ega2", "gen": True,
                                                   "shablon": "vladelec"}, imya="ega")
    assert code == 200 and json.loads(body)["user"]["vladelec"]
    assert zapros("GET", "/api/users", imya="ega2")[0] == 200
    # второй владелец снимает первого — можно; себя последнего — нельзя
    assert zapros("POST", "/api/users", {"deystvie": "dostup", "imya": "ega", "shablon": "nablyudatel"},
                  imya="ega2")[0] == 200
    assert not auth.vladelec("ega") and auth.dostup("ega")["shablon"] == "nablyudatel"
    assert zapros("POST", "/api/users", {"deystvie": "dostup", "imya": "ega2", "shablon": "direktor"},
                  imya="ega2")[0] == 409
    # и из CLI последнего владельца не удалить
    with pytest.raises(SystemExit):
        auth._main(["remove", "ega2"])
    assert auth.vladelec("ega2")


def test_nablyudatel_tolko_smotrit(stend, monkeypatch):
    zapros, _ = stend
    vyzovy = []
    monkeypatch.setattr(srv.SR, "snyat", lambda *a, **k: vyzovy.append("snyat") or {"supplier": "A"})
    auth.smenit_dostup("ega", "abc", ["dolgi"], da=False, vse=list(RZ.VSE))
    body = {"deystvie": "snyat", "supplier": "A"}
    assert zapros("POST", "/api/srok", body, imya="abc")[0] == 403 and vyzovy == []
    auth.smenit_dostup("ega", "abc", ["dolgi"], da=True, vse=list(RZ.VSE))
    assert zapros("POST", "/api/srok", body, imya="abc")[0] != 403 and vyzovy == ["snyat"]
    assert zapros("POST", "/api/srok", body, imya="staryy")[0] != 403     # вход до учёток — как было


def test_login_bez_registra(stend):
    zapros, _ = stend
    auth.sozdat("cli:test", "Admin", "admin-parol-1", vladelec_=True)
    code, _, ck = zapros("POST", "/api/login", {"user": "admin", "password": "admin-parol-1"})
    assert code == 200 and auth.kto(_cookie(ck)) == "Admin"
    assert zapros("POST", "/api/login", {"user": "ADMIN", "password": "admin-parol-1"})[0] == 200
    with pytest.raises(auth.Otkaz):
        auth.sozdat("ega", "admin", "drugoy-parol-1")
    assert json.load(open(auth.PUT))["users"]["Admin"]["vhod"]      # последний вход записан


def test_cli_stdin_i_rol(stend, capsys, monkeypatch):
    import io
    monkeypatch.setattr("sys.stdin", io.StringIO("prostoy parol iz slov\n"))
    auth._main(["set", "Admin", "--owner", "--stdin"])
    out = capsys.readouterr().out
    assert "prostoy" not in out and auth.vladelec("Admin") and auth.dostup("Admin")["shablon"] == "vladelec"
    assert auth.proverit("admin", "prostoy parol iz slov")
    monkeypatch.setattr("sys.stdin", io.StringIO("korotkiy\n"))
    with pytest.raises(SystemExit):
        auth._main(["set", "x3", "--stdin"])
    monkeypatch.setattr("sys.stdin", io.StringIO("snabzhenec-parol-1\n"))
    auth._main(["set", "snab", "--stdin", "--rol", "snabzhenec"])
    assert auth.dostup("snab")["razdely"] == RZ.ROLI["snabzhenec"]["razdely"] and auth.dostup("snab")["da"]
    auth._main(["roli"])
    auth._main(["list", "-v"])
    out = capsys.readouterr().out
    assert "Снабженец" in out and "Наблюдатель" in out


def test_perenos_starogo_fayla_vhodov(tmp_path, monkeypatch):
    """Файл входов в старом формате (только salt/iter/hash, как у Admin до
    учёток): вход работает как был, `owner ИМЯ` делает владельцем с пустым
    профилем, пароль тот же. Файл синтетический."""
    import hashlib
    put = tmp_path / "auth.json"
    monkeypatch.setattr(auth, "PUT", str(put))
    monkeypatch.setattr(auth, "KRUGOV", 1)
    monkeypatch.setattr(auth, "ZHURNAL_PISAT", auth._pisat_fayl)
    monkeypatch.setattr(auth, "ZHURNAL_CHITAT", auth._chitat_fayl)
    sol = os.urandom(16)
    staryy = {"users": {"Admin": {"salt": sol.hex(), "iter": 1,
                                   "hash": hashlib.pbkdf2_hmac("sha256", b"staryy-parol-iz-slov", sol, 1).hex()}},
              "key": os.urandom(32).hex()}
    put.write_text(json.dumps(staryy))
    assert auth.proverit("Admin", "staryy-parol-iz-slov") and auth.proverit("admin", "staryy-parol-iz-slov")
    d = auth.dostup("Admin")
    assert d["razdely"] is None and not d["vladelec"] and d["rol"] == ""
    import time as _t
    import hmac as _h
    telo = "Admin|{}".format(int(_t.time()) + 100).encode()         # старая cookie «имя|срок»
    tok = auth._b64(telo) + "." + auth._b64(_h.new(bytes.fromhex(staryy["key"]), telo, hashlib.sha256).digest())
    assert auth.kto(tok) == "Admin"
    auth._main(["owner", "admin"])
    d = auth.dostup("Admin")
    assert d["vladelec"] and d["shablon"] == "vladelec" and d["razdely"] is None
    assert d["profil"] == {"imya": "", "dolzhnost": "", "cvet": "", "lang": "", "tema": ""}
    assert auth.proverit("Admin", "staryy-parol-iz-slov")
    assert auth.kto(tok) is None                       # прежний вход сброшен — войти заново тем же паролем
    assert list(json.loads(put.read_text())["users"]) == ["Admin"]
    assert oct(put.stat().st_mode & 0o777) == "0o600"


def test_profil_svoy_i_u_vladeltsa(stend):
    zapros, _ = stend
    code, body, _ = zapros("GET", "/api/profil", imya="abc")
    p = json.loads(body)
    assert code == 200 and p["user"] == "abc" and p["razdely"] == MOI and p["profil"]["kontakty"]["telegram"] == ""
    kont = {"telegram": "@kassir_ali", "instagram": "https://instagram.com/ali.k/", "facebook": "facebook.com/ali.k",
            "linkedin": "https://www.linkedin.com/in/ali-k", "sayt": "ali.uz", "email": "ali@example.com",
            "telefon": "+000 00 000-00-00", "o_sebe": "Кассир\nвторая строка"}
    code, body, _ = zapros("POST", "/api/profil", {"deystvie": "sohranit", "imya": "Али", "dolzhnost": "Кассир",
                                                    "cvet": "rose", "lang": "uz", "tema": "dark", "kontakty": kont},
                           imya="abc")
    assert code == 200, body
    k = json.loads(body)["profil"]["kontakty"]
    assert k["telegram"] == "kassir_ali" and k["instagram"] == "ali.k" and k["facebook"] == "ali.k"
    assert k["linkedin"] == "in/ali-k" and k["sayt"] == "https://ali.uz" and k["telefon"] == "+000 00 000-00-00"
    # контакты — не в /api/state, не в /api/me и не в журнале
    for path in ("/api/state", "/api/me"):
        txt = zapros("GET", path, imya="abc")[1].decode()
        assert "kassir_ali" not in txt and "ali@example.com" not in txt and "123-45-67" not in txt, path
    me = json.loads(zapros("GET", "/api/me", imya="abc")[1])
    assert me["profil"]["imya"] == "Али" and me["profil"]["lang"] == "uz" and "kontakty" not in me["profil"]
    z = [x for x in auth.zhurnal(20) if x["deystvie"] == "profil"]
    assert z and z[0]["kem"] == "abc" and "kassir" not in json.dumps(z)
    # владелец видит контакты и профиль человека; другой — нет
    code, body, _ = zapros("POST", "/api/users", {"deystvie": "profil", "imya": "abc"}, imya="ega")
    r = json.loads(body)
    assert code == 200 and r["user"]["profil"]["kontakty"]["email"] == "ali@example.com"
    assert any(x["deystvie"] == "profil" for x in r["zhurnal"])
    assert zapros("POST", "/api/users", {"deystvie": "profil", "imya": "ega"}, imya="abc")[0] == 403
    # плохой формат — отказ; очистить — можно
    for pole, x in (("telegram", "@a b"), ("sayt", "javascript:alert(1)"), ("email", "net"), ("telefon", "12")):
        assert zapros("POST", "/api/profil", {"deystvie": "sohranit", "kontakty": {pole: x}}, imya="abc")[0] == 400, pole
    assert zapros("POST", "/api/profil", {"deystvie": "sohranit", "o_sebe": "x", "kontakty": {"o_sebe": "я" * 301}},
                  imya="abc")[0] == 400
    code, body, _ = zapros("POST", "/api/profil", {"deystvie": "sohranit", "kontakty": {x: "" for x in auth.KONTAKTY}},
                           imya="abc")
    assert code == 200 and not any(json.loads(body)["profil"]["kontakty"].values())
    assert "kontakty" not in json.load(open(auth.PUT))["users"]["abc"]["profil"]
    # удалили учётку — профиль ушёл вместе с ней
    auth.smenit_profil("abc", {"kontakty": {"telegram": "kassir_ali"}})
    auth.udalit("ega", "abc")
    assert "kassir_ali" not in open(auth.PUT).read()


def test_profil_parol_i_vyhod_vezde(stend):
    zapros, _ = stend
    drugoy = auth.vydat("abc")
    for _ in range(auth.POPYTOK):
        assert zapros("POST", "/api/profil", {"deystvie": "parol", "staryy": "ne-tot-parol", "novyy": "novyy-parol-abc"},
                      imya="abc")[0] == 403
    assert zapros("POST", "/api/profil", {"deystvie": "parol", "staryy": "parol-abc-12345", "novyy": "novyy-parol-abc"},
                  imya="abc")[0] == 429                     # перебор старого пароля — пауза, как у входа
    auth.sbros("127.0.0.1")
    assert zapros("POST", "/api/profil", {"deystvie": "parol", "staryy": "parol-abc-12345", "novyy": "korotkiy"},
                  imya="abc")[0] == 400
    code, _, ck = zapros("POST", "/api/profil", {"deystvie": "parol", "staryy": "parol-abc-12345",
                                                  "novyy": "novyy-parol-abc"}, imya="abc")
    assert code == 200 and auth.kto(_cookie(ck)) == "abc"          # этот вход остался
    assert zapros("GET", "/api/state", cookie=drugoy)[0] == 401      # другие устройства — нет
    assert auth.proverit("abc", "novyy-parol-abc")
    seychas = _cookie(ck)
    code, _, ck = zapros("POST", "/api/profil", {"deystvie": "vyjti_vezde"}, cookie=seychas)
    assert code == 200 and "Max-Age=0" in ck
    assert zapros("GET", "/api/state", cookie=seychas)[0] == 401
    assert zapros("GET", "/api/profil")[0] == 401
