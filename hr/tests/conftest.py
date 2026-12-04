"""Tests run against a real PostgreSQL — the only database the platform uses.

A fresh database is made for the session (on HRAPP_TEST_DATABASE_URL, default the local server as this user) and
dropped at the end. `Store()` and `scratch_url()` give each test its own empty schema inside it, so nothing is shared
between tests and nothing touches a company's real database.
"""

from __future__ import annotations

import os
import uuid
from urllib.parse import urlsplit, urlunsplit

import pytest

ADMIN_URL = os.environ.get("HRAPP_TEST_DATABASE_URL", "postgresql://127.0.0.1:5432/postgres")


def _with_database(url: str, name: str) -> str:
    parts = urlsplit(url)
    return urlunsplit(parts._replace(path="/" + name))


@pytest.fixture(scope="session", autouse=True)
def scratch_database():
    import psycopg
    from hrapp.runtime.store import close_scratch_stores
    name = f"hrapp_test_{uuid.uuid4().hex[:10]}"
    try:
        admin = psycopg.connect(ADMIN_URL, autocommit=True, connect_timeout=5)
    except psycopg.OperationalError as exc:
        pytest.exit(f"The tests need PostgreSQL (the platform's only database): {exc}\n"
                    f"Start it (macOS: brew services start postgresql@17 · Linux: sudo systemctl start postgresql) "
                    f"or set HRAPP_TEST_DATABASE_URL to a server where this user may create databases.", returncode=3)
    admin.execute(f'CREATE DATABASE "{name}"')
    admin.close()
    url = _with_database(ADMIN_URL, name)
    previous = os.environ.get("HRAPP_SCRATCH_DATABASE_URL")
    os.environ["HRAPP_SCRATCH_DATABASE_URL"] = url
    yield url
    close_scratch_stores()
    if previous is None:
        os.environ.pop("HRAPP_SCRATCH_DATABASE_URL", None)
    else:
        os.environ["HRAPP_SCRATCH_DATABASE_URL"] = previous
    admin = psycopg.connect(ADMIN_URL, autocommit=True)
    admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
    admin.close()


@pytest.fixture(scope="session", autouse=True)
def _database_through_django(django_db_blocker):
    """Every Store reaches its database through Django (decisions/015): its own scratch schema, under an alias of its
    own. So no test is kept from the database; the tests of Django's own views mark django_db for its test database."""
    with django_db_blocker.unblock():
        yield


@pytest.fixture(autouse=True)
def _no_real_keys(tmp_path, monkeypatch):
    """No test sees the platform's real license keys or our vendor folder: licenses are off unless a test makes its own."""
    monkeypatch.setenv("HRAPP_LICENSE_KEYS", str(tmp_path / "license_keys.txt"))
    monkeypatch.setenv("HRAPP_VENDOR_DIR", str(tmp_path / "vendor"))
    # scripted answers are any words a test needs: the check of answers against their sources (decisions/014) is
    # tested by tests/test_grounding.py, which switches it on
    monkeypatch.setenv("HRAPP_ANSWER_CHECK", "off")
    # an answer as several chat bubbles (runtime/bubbles.py) is tested by tests/hr/test_hr_bot_bubbles.py, which
    # switches it on; every other test reads one reply as one message, as before
    monkeypatch.setenv("HRAPP_BUBBLES", "off")
    monkeypatch.setenv("HRAPP_BUBBLE_PAUSE", "0")
    # HR's recruiter answers at a person's pace (yollash/human.py: 20–90 s, "typing…"); tests/hr/test_hr_human_pause.py
    # switches it on with small numbers, every other test is answered at once, as before
    monkeypatch.setenv("HR_HUMAN_DELAY", "off")
    # every interview of the candidate bot also asks where they worked and the official and informal experience
    # (yollash/interview.ALWAYS, the owner 04.12); tests/hr/test_yollash_tili.py switches it on, every other test keeps
    # the interviews it was written for
    monkeypatch.setenv("HR_EXPERIENCE_QUESTIONS", "off")
    # a plain Telegram message would take one scripted reply to pick its agent (runtime/routing.py): the tests of
    # routing (tests/test_routing.py) switch it on
    monkeypatch.setenv("HRAPP_ROUTING", "off")


@pytest.fixture(autouse=True)
def _close_stores():
    """Every throwaway store a test opened is closed after it (PostgreSQL has a connection limit)."""
    yield
    from hrapp.runtime.store import close_scratch_stores
    close_scratch_stores()
