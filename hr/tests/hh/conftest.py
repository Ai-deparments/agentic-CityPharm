"""A fake hh for the hh tests: no network. `FakeHh` answers like api.hh.ru and records every request."""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional
from urllib.parse import parse_qs

import httpx
import pytest

SECRET = "SECRET-client-secret-9f8e7d"
CLIENT_ID = "CLIENTID-abc123"
REDIRECT = "https://other-system.example.uz/hh/callback"


class Clock:
    def __init__(self, t: float = 1_800_000_000.0):
        self.t, self.slept = t, []

    def __call__(self) -> float:
        return self.t

    def sleep(self, s: float) -> None:
        self.slept.append(round(s, 3))
        self.t += s


class FakeHh:
    def __init__(self):
        self.requests: List[httpx.Request] = []
        self.routes: Dict[str, List[Callable[[httpx.Request], httpx.Response]]] = {}
        self.issued = 0

    def on(self, method: str, path: str, *answers: Any) -> None:
        """Answers in turn (the last repeats): an httpx.Response, a dict (200 JSON) or a callable(request)."""
        self.routes[f"{method} {path}"] = list(answers)

    def token_answer(self, expires_in: int = 3600) -> httpx.Response:
        self.issued += 1
        return httpx.Response(200, json={"access_token": f"ACCESS-{self.issued}-zz", "refresh_token": f"REFRESH-{self.issued}-yy",
                                         "expires_in": expires_in, "token_type": "bearer"})

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        key = f"{request.method} {request.url.path}"
        answers = self.routes.get(key)
        if not answers:
            return httpx.Response(404, json={"errors": [{"type": "not_found"}]})
        a = answers.pop(0) if len(answers) > 1 else answers[0]
        if callable(a):
            a = a(request)
        return a if isinstance(a, httpx.Response) else httpx.Response(200, json=a)

    def http(self) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(self.handler))

    @staticmethod
    def form(request: httpx.Request) -> Dict[str, str]:
        return {k: v[0] for k, v in parse_qs(request.content.decode()).items()}


@pytest.fixture
def company(tmp_path, monkeypatch):
    for k in ("HH_CLIENT_ID", "HH_CLIENT_SECRET", "HH_REDIRECT_URI", "HH_TOKEN", "HH_USER_AGENT_CONTACT",
              "HH_RATE_PER_SEC", "HH_DAILY_LIMIT", "HH_AUTH_SITE", "COMPANY_DIR"):
        monkeypatch.delenv(k, raising=False)
    d = tmp_path / "company"
    d.mkdir()
    (d / ".env").write_text(f"HH_CLIENT_ID={CLIENT_ID}\nHH_CLIENT_SECRET={SECRET}\nHH_REDIRECT_URI={REDIRECT}\n"
                            "HH_USER_AGENT_CONTACT=it@example.uz\n", encoding="utf-8")
    return d


@pytest.fixture
def fake():
    return FakeHh()


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def make_client(company, fake, clock):
    from hrapp.hh.client import HhClient, Settings

    def make(env: Optional[Dict[str, str]] = None, **kw: Any) -> HhClient:
        return HhClient(Settings.load(company, env=env or {}), http=fake.http(), clock=clock, sleep=clock.sleep,
                        today=lambda: "2026-11-23", **kw)
    return make


@pytest.fixture
def connect(clock):
    """Tokens as a finished login leaves them."""
    def do(client, expires_in: int = 3600, employer: Optional[Dict[str, Any]] = None) -> None:
        client.tokens.save({"access_token": "ACCESS-0-zz", "refresh_token": "REFRESH-0-yy",
                            "expires_at": clock() + expires_in, "obtained_at": clock(),
                            "employer": employer or {"id": "777", "name": "Demo Kompaniya"}})
    return do
