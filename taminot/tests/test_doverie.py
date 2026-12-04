"""Доверие папкам агентов на новой машине: один флаг, остальное не трогаем."""
from __future__ import annotations

import json
import os
import sys
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import doverie  # noqa: E402


def _cfg(tmp_path, monkeypatch, d):
    p = tmp_path / "claude.json"
    p.write_text(json.dumps(d), encoding="utf-8")
    monkeypatch.setattr(doverie, "CFG", str(p))
    monkeypatch.setattr(doverie.time, "sleep", lambda _: None)
    zvali = []
    monkeypatch.setitem(sys.modules, "make_personas", types.SimpleNamespace(write=lambda: zvali.append(1)))
    return p, zvali


def test_stavit_tolko_flag_papok_agentov(tmp_path, monkeypatch):
    chuzhaya = {"hasTrustDialogAccepted": False, "allowedTools": ["x"]}
    p, zvali = _cfg(tmp_path, monkeypatch, {"oauthAccount": {"a": 1}, "projects": {"/chuzhaya": chuzhaya}})
    assert doverie.main([]) == 0
    d = json.loads(p.read_text(encoding="utf-8"))
    assert all(d["projects"][x]["hasTrustDialogAccepted"] is True for x in doverie.papki())
    assert d["projects"]["/chuzhaya"] == chuzhaya and d["oauthAccount"] == {"a": 1}
    assert os.stat(p).st_mode & 0o777 == 0o600 and zvali == [1]
    assert {os.path.basename(x) for x in doverie.papki()} >= {"boshliq"}


def test_check_nichego_ne_pishet(tmp_path, monkeypatch):
    p, zvali = _cfg(tmp_path, monkeypatch, {"projects": {}})
    do = p.read_text(encoding="utf-8")
    assert doverie.main(["--check"]) == 0
    assert p.read_text(encoding="utf-8") == do and zvali == []


def test_bez_vhoda_v_claude_ne_sozdayot_fayl(tmp_path, monkeypatch):
    monkeypatch.setattr(doverie, "CFG", str(tmp_path / "net.json"))
    assert doverie.main([]) == 1
    assert not (tmp_path / "net.json").exists()
