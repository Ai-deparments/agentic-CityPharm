"""Установка на сервер: настройки машины и шаблоны служб systemd."""
from __future__ import annotations

import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import load_env  # noqa: E402

SYSTEMD = os.path.join(ROOT, "deploy", "systemd")


def test_mashina_ne_perebivaet_okruzhenie(tmp_path, monkeypatch):
    kl, ma = tmp_path / "klyuchi", tmp_path / "mashina.conf"
    kl.write_text("TG_X=1\n", encoding="utf-8")
    ma.write_text("# настройки\n\nPOCHTA_DB=/opt/otdel-pochta/pochta.db\nPOCHTA_MODE=660\nPUSTO=\n", encoding="utf-8")
    monkeypatch.setattr(load_env, "PATH", kl)
    monkeypatch.setattr(load_env, "MASHINA", ma)
    for k in ("TG_X", "POCHTA_DB", "POCHTA_MODE", "PUSTO"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("POCHTA_MODE", "600")                  # окружение главнее файла
    assert load_env.mashina() == 2 and "TG_X" not in os.environ   # только машина, без ключей
    assert os.environ["POCHTA_DB"] == "/opt/otdel-pochta/pochta.db"
    assert os.environ["POCHTA_MODE"] == "600" and "PUSTO" not in os.environ
    assert load_env.load() == 3 and os.environ["TG_X"] == "1"


def test_bez_fayla_mashiny_vsyo_kak_ranshe(tmp_path, monkeypatch):
    monkeypatch.setattr(load_env, "PATH", tmp_path / "net")
    monkeypatch.setattr(load_env, "MASHINA", tmp_path / "net.conf")
    assert load_env.load() == 0 and load_env.mashina() == 0


def test_shablony_sluzhb_sobirayutsya(tmp_path):
    """Каждый шаблон: только известные метки, ExecStart — на файлы из репозитория."""
    for f in sorted(os.listdir(SYSTEMD)):
        txt = open(os.path.join(SYSTEMD, f), encoding="utf-8").read()
        assert set(re.findall(r"@[A-Z]+@", txt)) <= {"@ROOT@", "@PATH@", "@CLIENT@"}, f
        gotov = txt.replace("@ROOT@", ROOT).replace("@PATH@", "/usr/bin:/bin").replace("@CLIENT@", "citypharm")
        assert "@" not in re.sub(r"(?m)^#.*$", "", gotov), f
        if f.endswith(".service"):
            ex = re.search(r"(?m)^ExecStart=(.+)$", gotov).group(1).split()
            prog = ex[1] if ex[0] in ("/bin/bash", ROOT + "/.venv/bin/python") else ex[0]
            assert os.path.exists(prog), (f, prog)
            assert re.search(r"(?m)^WorkingDirectory=" + re.escape(ROOT) + "$", gotov), f
        else:
            sluzhba = re.search(r"(?m)^Unit=(.+)$", txt).group(1)
            assert os.path.exists(os.path.join(SYSTEMD, sluzhba)), (f, sluzhba)


def test_otdel_ne_gasit_agentov_pri_perezapuske():
    txt = open(os.path.join(SYSTEMD, "taminot-otdel.service"), encoding="utf-8").read()
    assert re.search(r"(?m)^KillMode=process$", txt) and re.search(r"(?m)^Restart=always$", txt)
