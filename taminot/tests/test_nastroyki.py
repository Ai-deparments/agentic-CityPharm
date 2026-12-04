"""Правка правил из дашборда (web/nastroyki.py, POST /api/settings).

Проверяем то, ради чего правка вообще допустима: поменянное значение
видит следующий расчёт (тот же settings(), которым пользуются агенты и
утренний заказ), а то, что открывает отправку наружу или расширяет право
подтверждать заказы, из дашборда не меняется. Сеть не нужна: сервер
поднимаем на 127.0.0.1 на свободном порту, конфиг — копия в tmp.

Запуск:  pytest tests/test_nastroyki.py -v
"""
import http.client
import json
import os
import shutil
import secrets
import stat
import sys
import threading
from http.server import ThreadingHTTPServer

import pytest

from src.taminot.web import server as srv

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLIENT = "citypharm"

# Сервер импортирует пакет как taminot.web.* (sys.path в server.py), тесты —
# как src.taminot.web.*. Подменяем пути в тех модулях, которыми он пользуется.
N = srv.nastroyki
STATE = sys.modules[N.__name__.rsplit(".", 1)[0] + ".state"]


@pytest.fixture
def root(tmp_path, monkeypatch):
    cfg = tmp_path / "config" / "clients"
    cfg.mkdir(parents=True)
    shutil.copy(os.path.join(ROOT, "config", "settings.default.yaml"), tmp_path / "config")
    shutil.copy(os.path.join(ROOT, "config", "clients", CLIENT + ".yaml"), cfg)
    monkeypatch.setattr(N, "ROOT", str(tmp_path))
    monkeypatch.setattr(STATE, "ROOT", str(tmp_path))
    return tmp_path


def _log(root):
    p = root / "logs" / "settings_changes.jsonl"
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []


# ─────────────────────────── слой настроек ───────────────────────────

def test_override_reaches_next_calculation(root):
    base = STATE.settings(CLIENT)["lead_days"]
    N.izmenit(CLIENT, "lead_days", base + 5, "ega")
    # тот же вызов, что у ask.sh, button_worker и /api/state — без кэша
    assert STATE.settings(CLIENT)["lead_days"] == base + 5
    assert STATE.settings(CLIENT, override=False)["lead_days"] == base
    row = next(r for r in N.stranica(CLIENT, "ru") if r["key"] == "lead_days")
    assert row["overridden"] and row["num"] == base + 5 and row["changed_by"] == "ega"
    assert row["default"] == str(base)


def test_reset_returns_yaml_value_and_logs_both(root):
    base = STATE.settings(CLIENT)["safety_days"]
    N.izmenit(CLIENT, "safety_days", base + 1, "a")
    r = N.izmenit(CLIENT, "safety_days", None, "b")
    assert (r["value"], r["overridden"], r["changed_by"]) == (base, False, None)
    assert STATE.settings(CLIENT)["safety_days"] == base
    log = _log(root)
    assert [(e["who"], e["old"], e["new"], e["reset"]) for e in log] == [
        ("a", base, base + 1, False), ("b", base + 1, base, True)]


@pytest.mark.parametrize("key", ["dry_run", N.TERMS, "overpay_pct"])
def test_locked_keys_refused(root, key):
    with pytest.raises(N.Otkaz) as e:
        N.izmenit(CLIENT, key, 0, "x")
    assert e.value.code == 403
    assert not _log(root)


def test_unknown_key_refused(root):
    with pytest.raises(N.Otkaz) as e:
        N.izmenit(CLIENT, "client", "citypharm", "x")
    assert e.value.code == 400


@pytest.mark.parametrize("value", [0, 121, -3, "abc", True, 7.5, [1]])
def test_out_of_bounds_refused(root, value):
    with pytest.raises(N.Otkaz) as e:
        N.izmenit(CLIENT, "lead_days", value, "x")
    assert e.value.code == 400
    assert STATE.settings(CLIENT)["lead_days"] == STATE.settings(CLIENT, override=False)["lead_days"]


def test_approval_threshold_only_tightens(root):
    big = STATE.settings(CLIENT, override=False)["big_order_uzs"]
    with pytest.raises(N.Otkaz) as e:
        N.izmenit(CLIENT, "big_order_uzs", big + 1, "x")
    assert e.value.code == 400 and "файле настроек" in e.value.ru
    N.izmenit(CLIENT, "big_order_uzs", big // 2, "x")
    assert STATE.settings(CLIENT)["big_order_uzs"] == big // 2


def test_hand_edited_file_cannot_open_anything(root):
    # кто-то дописал файл руками: dry_run и значение вне границ не применяются
    p = N.put(CLIENT)
    with open(p, "w", encoding="utf-8") as fh:
        json.dump({"values": {"dry_run": False, "lead_days": 999, "big_order_uzs": 10 ** 12,
                              "safety_days": 9}}, fh)
    cfg = STATE.settings(CLIENT)
    assert cfg["dry_run"] is True
    assert cfg["lead_days"] == STATE.settings(CLIENT, override=False)["lead_days"]
    assert cfg["big_order_uzs"] == STATE.settings(CLIENT, override=False)["big_order_uzs"]
    assert cfg["safety_days"] == 9


def test_files_are_private(root):
    N.izmenit(CLIENT, "lead_days", 10, "x")
    for p in (N.put(CLIENT), N.zhurnal()):
        assert stat.S_IMODE(os.stat(p).st_mode) == 0o600


def test_broken_file_is_loud(root):
    with open(N.put(CLIENT), "w", encoding="utf-8") as fh:
        fh.write("{не json")
    with pytest.raises(RuntimeError):
        STATE.settings(CLIENT)


# ─────────────────────────── POST /api/settings ───────────────────────────

@pytest.fixture
def api(root, tmp_path, monkeypatch):
    sol = secrets.token_bytes(16)
    put = tmp_path / "auth.json"
    put.write_text(json.dumps({"key": secrets.token_hex(32), "users": {
        "ega": {"salt": sol.hex(), "iter": 1, "hash": srv.auth._hash("p", sol, 1)}}}))
    monkeypatch.setattr(srv.auth, "PUT", str(put))
    monkeypatch.setattr(srv, "CLIENT", CLIENT)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), srv.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    cookie = "{}={}".format(srv.auth.COOKIE, srv.auth.vydat("ega"))

    def post(body, cookie=cookie, ctype="application/json", headers=None):
        c = http.client.HTTPConnection("127.0.0.1", httpd.server_address[1], timeout=10)
        h = {"Content-Type": ctype, **(headers or {})}
        if cookie:
            h["Cookie"] = cookie
        c.request("POST", "/api/settings", body=json.dumps(body), headers=h)
        r = c.getresponse()
        out = r.status, json.loads(r.read() or b"{}")
        c.close()
        return out

    yield post
    httpd.shutdown()


def test_api_needs_login(api, root):
    assert api({"key": "lead_days", "value": 10}, cookie=None)[0] == 401
    assert not _log(root)


def test_api_only_json(api):
    assert api({"key": "lead_days", "value": 10}, ctype="text/plain")[0] == 415


def test_api_foreign_origin(api, root):
    code, _ = api({"key": "lead_days", "value": 10}, headers={"Origin": "http://evil.example", "Host": "127.0.0.1:3310"})
    assert code == 403 and not _log(root)


def test_api_own_origin_through_next_proxy(api):
    h = {"Origin": "http://otdel.local:8276", "X-Forwarded-Host": "otdel.local:8276"}
    assert api({"key": "lead_days", "value": 10}, headers=h)[0] == 200


def test_api_refuses_dry_run_and_bounds(api, root):
    code, d = api({"key": "dry_run", "value": False})
    assert code == 403 and "закон 3" in d["error"]
    code, d = api({"key": "lead_days", "value": 500, "lang": "uz"})
    assert code == 400 and "gacha" in d["error"]
    assert not _log(root)


def test_api_change_and_reset(api, root):
    code, d = api({"key": "lead_days", "value": 12})
    assert code == 200
    assert (d["value"], d["value_fmt"], d["overridden"], d["changed_by"]) == (12, "12", True, "ega")
    assert STATE.settings(CLIENT)["lead_days"] == 12
    code, d = api({"key": "lead_days", "reset": True})
    assert code == 200 and d["overridden"] is False
    assert [e["who"] for e in _log(root)] == ["ega", "ega"]
