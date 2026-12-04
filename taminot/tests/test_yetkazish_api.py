"""POST /api/yetkazish — свой срок доставки поставщику из дашборда (web/server.py).

Без входа — 401, вне 1..120 — 400 с причиной на языке страницы, в журнал —
имя того, кто вошёл. Числа придуманные.
"""
import http.client
import json
import secrets
import threading
from http.server import ThreadingHTTPServer

from src.taminot.db import orders as O
from src.taminot.web import server as srv


def test_api(tmp_path, monkeypatch):
    db = str(tmp_path / "t.db")
    con = O.connect(db)
    con.execute("INSERT INTO suppliers(id, name) VALUES('A', 'Поставщик А')")
    con.commit()
    con.close()
    sol = secrets.token_bytes(16)
    put = tmp_path / "auth.json"
    put.write_text(json.dumps({"key": secrets.token_hex(32), "users": {
        "ega": {"salt": sol.hex(), "iter": 1, "hash": srv.auth._hash("p", sol, 1)}}}))
    monkeypatch.setattr(srv.auth, "PUT", str(put))
    monkeypatch.setattr(srv, "DB_PATH", db)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), srv.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    cookie = "{}={}".format(srv.auth.COOKIE, srv.auth.vydat("ega"))

    def post(body, cookie=cookie):
        c = http.client.HTTPConnection("127.0.0.1", httpd.server_address[1], timeout=10)
        h = {"Content-Type": "application/json"}
        if cookie:
            h["Cookie"] = cookie
        c.request("POST", "/api/yetkazish", body=json.dumps(body), headers=h)
        r = c.getresponse()
        out = r.status, json.loads(r.read() or b"{}")
        c.close()
        return out

    try:
        assert post({"deystvie": "naznachit", "supplier": "A", "dney": 30}, cookie=None)[0] == 401
        code, r = post({"deystvie": "naznachit", "supplier": "A", "dney": 30})
        assert code == 200 and r["days"] == 30
        code, r = post({"deystvie": "naznachit", "supplier": "A", "dney": 500, "lang": "uz"})
        assert code == 400 and "kun" in r["error"]
        code, r = post({"deystvie": "snyat", "supplier": "A"})
        assert code == 200 and r["days"] is None
        con = O.connect(db)
        log = [json.loads(a)["by"] for (a,) in con.execute(
            "SELECT after_json FROM audit_log WHERE action='yetkazish_muddati'")]
        con.close()
        assert log == ["ega", "ega"]
    finally:
        httpd.shutdown()
