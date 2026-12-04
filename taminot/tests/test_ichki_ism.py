"""Клиенту людей нашей команды не называем (24.10).

Главный агент написал в группе клиента «утвердить заявку можно через
<имя человека нашей команды>». Три замка: say.py не отправляет реплику с именем; в
персонах агентов и в законах проекта имени нет; дашборд не отдаёт в
браузер настройки с id людей, которых слушает группа.

Запуск:  pytest tests/test_ichki_ism.py -v
"""
import json
import os
import subprocess
import sys

import pytest

from src.taminot.agents import tg
from src.taminot.web import state as S

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Список имён живёт на машине отдела (TAMINOT_ICHKI_ISMLAR), не в репозитории.
# В тестах — выдуманное имя.
ISMLAR = "рустам,rustam"


@pytest.fixture(autouse=True)
def _ismlar(monkeypatch):
    monkeypatch.setenv("TAMINOT_ICHKI_ISMLAR", ISMLAR)


@pytest.mark.parametrize("text", [
    "Утвердить заявку можно через Рустама.",
    "передал РУСТАМУ",
    "Rustamga yozdim",
])
def test_imya_naydeno(text):
    assert tg.ichki_ism(text)


@pytest.mark.parametrize("text", ["Передал ответственному, ответ будет здесь.", "", None])
def test_bez_imeni(text):
    assert tg.ichki_ism(text) is None


def test_say_ne_otpravlyaet_imya():
    # Сеть закрыта прокси на мёртвый порт: сломайся проверка — реплика
    # всё равно не уйдёт в живую группу, упадёт соединение, тест красный.
    mertvyi = "http://127.0.0.1:9"
    env = dict(os.environ, TAMINOT_ICHKI_ISMLAR=ISMLAR, https_proxy=mertvyi, HTTPS_PROXY=mertvyi,
               http_proxy=mertvyi, HTTP_PROXY=mertvyi, no_proxy="", NO_PROXY="")
    r = subprocess.run(
        [sys.executable, os.path.join(ROOT, "scripts", "say.py"), "boshliq",
         "Утвердить заявку можно через Рустама."],
        cwd=ROOT, env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode != 0
    assert "Не отправил" in r.stderr and "ответственному" in r.stderr


def test_v_personah_net_imeni(tmp_path, monkeypatch):
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import make_personas as mp
    monkeypatch.setattr(mp, "HOME", str(tmp_path))
    assert mp.write() > 0
    for put in tmp_path.glob("*/CLAUDE.md"):
        # путь к проекту лежит в домашней папке, его имя — не реплика
        t = put.read_text(encoding="utf-8").replace(mp.ROOT, "{root}")
        assert tg.ichki_ism(t) is None, put.parent.name
        assert "ask.sh masul" in t, put.parent.name


def test_v_zakonah_net_imeni():
    with open(os.path.join(ROOT, "CLAUDE.md"), encoding="utf-8") as fh:
        assert tg.ichki_ism(fh.read()) is None


def test_dashboard_ne_otdayot_lyudey_gruppy(tmp_path, monkeypatch):
    # readiness() гоняет весь pytest, team() спрашивает claude agents —
    # три минуты ради проверки того, что лежит в ответе. Заглушки.
    monkeypatch.setattr(S, "readiness", lambda: {"modules": [], "ready": 0, "total": 0, "tests": {}})
    monkeypatch.setattr(S, "team", lambda: {"members": [], "alive": 0})
    # У City Pharm группа ещё не заведена (listen пуст) — подставляем
    # выдуманные id, чтобы проверка имела смысл.
    nastoyashchie = S.settings
    def s_lyudmi(client):
        cfg = dict(nastoyashchie(client))
        cfg["majlis"] = dict(cfg.get("majlis") or {},
                             listen={"allow": [700000101, 700000102], "owners": [700000103]})
        return cfg
    monkeypatch.setattr(S, "settings", s_lyudmi)
    st = S.collect(str(tmp_path / "net.db"), "citypharm", "ru")
    assert "settings" not in st
    listen = (S.settings("citypharm").get("majlis") or {}).get("listen") or {}
    lyudi = {str(x) for k in ("allow", "owners") for x in listen.get(k) or []}
    assert lyudi, "в конфиге клиента нет majlis.listen — проверять нечего"
    tekst = json.dumps(st, ensure_ascii=False, default=str)
    assert not [x for x in lyudi if x in tekst]
