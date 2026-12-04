"""hh client: pacing, the daily limit, 429 and Retry-After, read-only, no secrets in errors or logs."""

from __future__ import annotations

import logging
import re
from pathlib import Path

import httpx
import pytest

from hrapp.hh.client import HhError

SECRET = "SECRET-client-secret-9f8e7d"
ROOT = Path(__file__).resolve().parents[2]


def test_throttle_spaces_requests(make_client, fake, clock, connect):
    client = make_client(env={"HH_RATE_PER_SEC": "2"})
    connect(client)
    fake.on("GET", "/dictionaries", {"ok": 1})
    for _ in range(3):
        client.get("/dictionaries")
    assert clock.slept == [0.5, 0.5]                      # 2 a second: the 2nd and 3rd wait half a second


def test_throttle_is_shared_through_the_company_folder(make_client, fake, clock, connect):
    a, b = make_client(env={"HH_RATE_PER_SEC": "1"}), make_client(env={"HH_RATE_PER_SEC": "1"})
    connect(a)
    fake.on("GET", "/dictionaries", {"ok": 1})
    a.get("/dictionaries")
    b.get("/dictionaries")                                 # another process of the same company
    assert clock.slept == [1.0]


def test_daily_limit_stops_before_sending(make_client, fake, clock, connect):
    client = make_client(env={"HH_DAILY_LIMIT": "2"})
    connect(client)
    fake.on("GET", "/dictionaries", {"ok": 1})
    client.get("/dictionaries")
    client.get("/dictionaries")
    with pytest.raises(HhError) as e:
        client.get("/dictionaries")
    assert e.value.kind == "daily_limit" and len(fake.requests) == 2
    assert client.usage.today_count() == 2
    nxt = make_client(env={"HH_DAILY_LIMIT": "2"})
    nxt.today = lambda: "2026-11-24"
    nxt.usage.today = nxt.today
    nxt.get("/dictionaries")                               # a new day starts again
    assert len(fake.requests) == 3


def test_429_waits_retry_after_and_tries_again(make_client, fake, clock, connect):
    client = make_client()
    connect(client)
    fake.on("GET", "/vacancies", httpx.Response(429, headers={"Retry-After": "3"}, json={"errors": [{"type": "too_many_requests"}]}),
            {"found": 0, "items": []})
    assert client.search_vacancies(text="oshpaz")["found"] == 0
    assert 3.0 in clock.slept and len(fake.requests) == 2


def test_429_gives_up_politely(make_client, fake, clock, connect):
    client = make_client()
    connect(client)
    fake.on("GET", "/vacancies", httpx.Response(429, json={"errors": [{"type": "too_many_requests"}]}))
    with pytest.raises(HhError) as e:
        client.search_vacancies(text="oshpaz")
    assert e.value.kind == "rate_limited" and e.value.status == 429
    assert len(fake.requests) == 3                         # the first try and two more


def test_429_with_long_retry_after_does_not_block(make_client, fake, clock, connect):
    client = make_client()
    connect(client)
    fake.on("GET", "/resumes/abc", httpx.Response(429, headers={"Retry-After": "3600"}, json={"errors": [{"type": "limit"}]}))
    with pytest.raises(HhError) as e:
        client.resume("abc")
    assert e.value.kind == "rate_limited" and e.value.retry_after == 3600 and len(fake.requests) == 1
    assert 3600 not in clock.slept


def test_403_on_resume_search_is_no_access(make_client, fake, connect):
    client = make_client()
    connect(client)
    fake.on("GET", "/resumes", httpx.Response(403, json={"errors": [{"type": "forbidden", "value": "no_paid_access"}]}))
    with pytest.raises(HhError) as e:
        client.search_resumes(text="oshpaz")
    assert e.value.kind == "no_access" and e.value.as_dict()["needs_access"] is True


def test_not_connected_sends_nothing(make_client, fake):
    client = make_client()
    with pytest.raises(HhError) as e:
        client.me()
    assert e.value.kind == "not_connected" and not fake.requests


def test_only_reads_and_token_requests_can_leave(make_client, fake, connect):
    client = make_client()
    connect(client)
    for method, url in (("POST", "https://api.hh.ru/negotiations/phone_interview"), ("PUT", "https://api.hh.ru/negotiations/consider/1"),
                        ("DELETE", "https://api.hh.ru/vacancies/1"), ("POST", "https://api.hh.ru/negotiations/read"),
                        ("GET", "https://evil.example/steal"), ("PATCH", "https://api.hh.ru/me")):
        with pytest.raises(HhError) as e:
            client._send(method, url)
        assert e.value.kind == "refused"
    for param in ("with_contact", "topic_id"):
        with pytest.raises(HhError):
            client.get("/resumes/abc", {param: "1"})
    with pytest.raises(HhError):
        client.get("/resumes/../negotiations")
    with pytest.raises(HhError):
        client.resume("abc/../../x")
    assert not fake.requests


def test_source_has_no_writing_calls():
    """No write verb anywhere but the token endpoints in client._send."""
    files = list((ROOT / "hrapp" / "hh").glob("*.py")) + [ROOT / "marketplace" / "connectors" / "hh" / "tools.py"]
    for f in files:
        text = f.read_text(encoding="utf-8")
        assert not re.search(r"\.(post|put|patch|delete)\(", text), f
        assert "with_contact=" not in text and '"with_contact":' not in text.replace('REFUSED_PARAMS = {"with_contact"', "")
    client = (ROOT / "hrapp" / "hh" / "client.py").read_text(encoding="utf-8")
    assert client.count('_send("POST"') == 2 and client.count('_send("DELETE"') == 1


def test_errors_and_logs_never_hold_secrets(make_client, fake, connect, caplog):
    caplog.set_level(logging.DEBUG)
    client = make_client()
    connect(client)
    fake.on("GET", "/me", httpx.Response(500, json={"errors": [{"type": "boom", "value": "ACCESS-0-zz " + SECRET}]}))
    with pytest.raises(HhError) as e:
        client.me()
    assert "ACCESS-0-zz" not in str(e.value) and SECRET not in str(e.value) and "***" in str(e.value)
    logs = "\n".join(r.getMessage() for r in caplog.records)
    assert "ACCESS-0-zz" not in logs and SECRET not in logs and "/me" in logs


def test_user_agent_default_has_no_contact(tmp_path, fake, clock, connect):
    from hrapp.hh.client import HhClient, Settings
    client = HhClient(Settings.load(tmp_path, env={}), http=fake.http(), clock=clock, sleep=clock.sleep)
    connect(client)
    fake.on("GET", "/vacancies", {"found": 0, "items": []})
    client.search_vacancies(text="x")
    r = fake.requests[0]
    assert r.headers["HH-User-Agent"] == "HrApp/1.0" and r.headers["User-Agent"] == "HrApp/1.0"
    assert r.headers["Authorization"] == "Bearer ACCESS-0-zz"
