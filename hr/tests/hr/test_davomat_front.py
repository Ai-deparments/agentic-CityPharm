"""hr-davomat on the employees' bot (the owner, 2026-11-20): the Mini App's menu button is set on the `onboarding` front
when the company has it (setting `front`, else `main`), and /ilova answers there; /ilova to the main bot points to the
employees' bot. Every name is invented."""

from __future__ import annotations

import contextlib
import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest

from hrapp.apps.hr.core.models import EmployeeProfile
from hrapp.apps.staff.models import Employee

pytestmark = pytest.mark.django_db

ROOT = Path(__file__).resolve().parents[2]
URL = "https://abc.trycloudflare.com/tma"


def registered(fronts, config=None):
    spec = importlib.util.spec_from_file_location("t_hr_davomat_front", ROOT / "marketplace/packages/hr-davomat/provider.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    calls, commands = [], {}

    class Store:
        @contextlib.contextmanager
        def using(self):
            yield "default"

    class App:
        def __init__(self):
            self.engine = SimpleNamespace(org={"fronts": {f: {} for f in fronts}})
            self.config, self.store, self.company_dir = dict(config or {}), Store(), "/nonexistent"

        def menu_button(self, tid, text, url, front="main"):
            calls.append((tid, front))
            return True

        def chat_command(self, name, **_kw):
            return lambda fn: commands.setdefault(name, fn)

        def schedule(self, _when):
            return lambda fn: fn

        def command(self, name):
            return lambda fn: commands.setdefault("run:" + name, fn)

    module.register(App())
    return calls, commands


@pytest.fixture
def lola(monkeypatch):
    monkeypatch.setenv("HR_TMA_URL", URL)
    staff = Employee.objects.create(full_name="Lola Saidova", position="", status="active", telegram_id=800001)
    EmployeeProfile.objects.create(employee=staff, first_name="Lola", last_name="Saidova", status="ACTIVE")
    return 800001


def test_the_button_and_ilova_are_the_onboarding_bots(lola):
    calls, commands = registered(["main", "onboarding"])
    here = commands["ilova"]({"chat_kind": "private", "front": "onboarding"})
    assert here["buttons"][0][0]["web_app"] == URL
    other = commands["ilova"]({"chat_kind": "private", "front": "main"})
    assert isinstance(other, str) and "xodimlar botida" in other
    assert commands["run:menu"]([]) == "1 menu buttons set" and calls == [(lola, "onboarding")]


def test_a_one_bot_company_or_the_setting_keeps_it_on_main(lola):
    calls, commands = registered(["main"])
    assert commands["run:menu"]([]) == "1 menu buttons set" and calls == [(lola, "main")]
    assert commands["ilova"]({"chat_kind": "private", "front": "main"})["buttons"][0][0]["web_app"] == URL
    calls, commands = registered(["main", "onboarding"], {"front": "main"})
    commands["run:menu"]([])
    assert calls == [(lola, "main")]
