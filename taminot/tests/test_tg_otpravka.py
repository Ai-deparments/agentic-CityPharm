"""Отправка в Telegram не ждёт полминуты: короткое ожидание и один повтор."""
import io
import json
import socket

from src.taminot.agents import tg


class _Otvet(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _ok():
    return _Otvet(json.dumps({"ok": True, "result": {"message_id": 7}}).encode())


def test_otpravka_povtoryaet_posle_zavisaniya(monkeypatch, tmp_path):
    monkeypatch.setattr(tg, "ROOT", str(tmp_path))
    (tmp_path / "logs").mkdir()
    vyzovy = []

    def urlopen(req, timeout):
        vyzovy.append(timeout)
        if len(vyzovy) == 1:
            raise socket.timeout("timed out")
        return _ok()

    monkeypatch.setattr(tg.urllib.request, "urlopen", urlopen)
    assert tg.call("sendMessage", _token="t", chat_id=1, text="x") == {"message_id": 7}
    assert vyzovy == [tg.SEND_TIMEOUT, tg.SEND_TIMEOUT]
    log = (tmp_path / "logs" / "tg-medlenno.log").read_text(encoding="utf-8")
    assert "sendMessage" in log and "x" not in log.split("sendMessage", 1)[1]


def test_dva_zavisaniya_podryad_eto_oshibka(monkeypatch, tmp_path):
    monkeypatch.setattr(tg, "ROOT", str(tmp_path))

    def urlopen(req, timeout):
        raise socket.timeout("timed out")

    monkeypatch.setattr(tg.urllib.request, "urlopen", urlopen)
    try:
        tg.call("sendMessage", _token="t", chat_id=1, text="x")
    except socket.timeout:
        pass
    else:
        raise AssertionError("должно было упасть")


def test_getupdates_ne_povtoryaem_i_zhdyom_dolgo(monkeypatch, tmp_path):
    monkeypatch.setattr(tg, "ROOT", str(tmp_path))
    vyzovy = []

    def urlopen(req, timeout):
        vyzovy.append(timeout)
        raise socket.timeout("timed out")

    monkeypatch.setattr(tg.urllib.request, "urlopen", urlopen)
    try:
        tg.call("getUpdates", _token="t", timeout=25)
    except socket.timeout:
        pass
    assert vyzovy == [tg.TIMEOUT]
