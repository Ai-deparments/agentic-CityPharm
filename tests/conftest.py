"""Tests run against a real PostgreSQL — the only database the platform uses.

A fresh database is made for the session (on AGENTCO_TEST_DATABASE_URL, default the local server as this user) and
dropped at the end. `Store()` and `scratch_url()` give each test its own empty schema inside it, so nothing is shared
between tests and nothing touches a company's real database.
"""

from __future__ import annotations

import os
import uuid
from urllib.parse import urlsplit, urlunsplit

import pytest

ADMIN_URL = os.environ.get("AGENTCO_TEST_DATABASE_URL", "postgresql://127.0.0.1:5432/postgres")


def _with_database(url: str, name: str) -> str:
    parts = urlsplit(url)
    return urlunsplit(parts._replace(path="/" + name))


@pytest.fixture(scope="session", autouse=True)
def scratch_database():
    import psycopg
    from agentco.runtime.store import close_scratch_stores
    name = f"agentco_test_{uuid.uuid4().hex[:10]}"
    try:
        admin = psycopg.connect(ADMIN_URL, autocommit=True, connect_timeout=5)
    except psycopg.OperationalError as exc:
        pytest.exit(f"The tests need PostgreSQL (the platform's only database): {exc}\n"
                    f"Start it (macOS: brew services start postgresql@17 · Linux: sudo systemctl start postgresql) "
                    f"or set AGENTCO_TEST_DATABASE_URL to a server where this user may create databases.", returncode=3)
    admin.execute(f'CREATE DATABASE "{name}"')
    admin.close()
    url = _with_database(ADMIN_URL, name)
    previous = os.environ.get("AGENTCO_SCRATCH_DATABASE_URL")
    os.environ["AGENTCO_SCRATCH_DATABASE_URL"] = url
    yield url
    close_scratch_stores()
    if previous is None:
        os.environ.pop("AGENTCO_SCRATCH_DATABASE_URL", None)
    else:
        os.environ["AGENTCO_SCRATCH_DATABASE_URL"] = previous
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
    monkeypatch.setenv("AGENTCO_LICENSE_KEYS", str(tmp_path / "license_keys.txt"))
    monkeypatch.setenv("AGENTCO_VENDOR_DIR", str(tmp_path / "vendor"))
    # scripted answers are any words a test needs: the check of answers against their sources (decisions/014) is
    # tested by tests/test_grounding.py, which switches it on
    monkeypatch.setenv("AGENTCO_ANSWER_CHECK", "off")
    # scripted replies are in the order a test wrote them: routing's own model call (tests/test_routing.py) is off
    monkeypatch.setenv("AGENTCO_ROUTING", "off")


@pytest.fixture(autouse=True)
def _close_stores():
    """Every throwaway store a test opened is closed after it (PostgreSQL has a connection limit)."""
    yield
    from agentco.runtime.store import close_scratch_stores
    close_scratch_stores()
