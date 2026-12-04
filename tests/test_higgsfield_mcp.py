"""The Higgsfield account route (marketplace/connectors/higgsfield-mcp): the sign-in (a link, then the address the browser
lands on pasted back: OAuth code + PKCE), the kept refresh token, signing out, and what the connector answers before its
tools are mapped. Higgsfield's sign-in is a fake here."""

from __future__ import annotations

import base64
import hashlib
import importlib.util
import json
import os
import stat
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from agentco import contracts
from agentco.envfile import read_env
from agentco.runtime.connectors import load_python_tools

CONNECTOR = "marketplace/connectors/higgsfield-mcp"


class Reply:
    def __init__(self, status, body, headers=None, sse=False):
        self.status_code, self._body = status, body
        self.text = f"event: message\ndata: {json.dumps(body)}\n\n" if sse else json.dumps(body)
        self.content = self.text.encode()
        self.headers = {"content-type": "text/event-stream" if sse else "application/json", **(headers or {})}

    def json(self):
        return self._body


class FakeClerk:
    """Higgsfield's sign-in: metadata, registration, the code for tokens (PKCE checked), refresh with rotation."""

    def __init__(self):
        self.calls, self.challenge, self.tools, self.video_done = [], None, [], False

    def get(self, url, timeout=None):
        assert url.endswith("/.well-known/oauth-authorization-server")
        base = "https://clerk.higgsfield.ai/oauth"
        return Reply(200, {"registration_endpoint": f"{base}/register", "authorization_endpoint": f"{base}/authorize",
                           "token_endpoint": f"{base}/token", "revocation_endpoint": f"{base}/token/revoke"})

    def post(self, url, data=None, json=None, headers=None, timeout=None):
        if url == "https://mcp.higgsfield.ai/mcp":
            return self.mcp(json, headers)
        self.calls.append((url.rsplit("/", 1)[-1], data or json))
        if url.endswith("/register"):
            assert json["token_endpoint_auth_method"] == "none" and json["redirect_uris"]         # Clerk requires one
            return Reply(201, {"client_id": "client-1"})
        if url.endswith("/token") and data["grant_type"] == "authorization_code":
            proof = base64.urlsafe_b64encode(hashlib.sha256(data["code_verifier"].encode()).digest()).rstrip(b"=").decode()
            if data["code"] != "code-1" or proof != self.challenge:
                return Reply(400, {"error": "invalid_grant"})
            return Reply(200, {"access_token": "acc-1", "refresh_token": "ref-1", "expires_in": 3600})
        if url.endswith("/token") and data["grant_type"] == "refresh_token":
            return Reply(200, {"access_token": "acc-2", "refresh_token": "ref-2", "expires_in": 3600})
        if url.endswith("/revoke"):
            return Reply(200, {})
        raise AssertionError(url)

    def mcp(self, message, headers):
        """Higgsfield's MCP server: answers in server-sent events, keeps a session, speaks 2025-06-18."""
        assert headers["Authorization"] == "Bearer acc-2" and headers["MCP-Protocol-Version"] == "2025-06-18"
        method = message["method"]
        if method == "initialize":
            assert message["params"]["protocolVersion"] == "2025-06-18"
            return Reply(200, {"jsonrpc": "2.0", "id": 1, "result": {"protocolVersion": "2025-06-18"}}, {"mcp-session-id": "s-1"}, sse=True)
        assert headers["Mcp-Session-Id"] == "s-1"
        if method == "notifications/initialized":
            assert "id" not in message
            return Reply(202, {})
        if method == "tools/list":
            if not message["params"].get("cursor"):
                return Reply(200, {"jsonrpc": "2.0", "id": 1, "result": {"tools": [
                    {"name": "models_explore", "description": "Models and prices", "inputSchema": {"type": "object"}}],
                    "nextCursor": "p2"}}, sse=True)
            return Reply(200, {"jsonrpc": "2.0", "id": 1, "result": {"tools": [
                {"name": "generate_video", "description": "A video", "inputSchema": {"type": "object"}}]}}, sse=True)
        if method == "tools/call" and message["params"]["name"] in ACCOUNT:
            name, args = message["params"]["name"], message["params"]["arguments"]
            self.tools.append((name, args))
            return Reply(200, {"jsonrpc": "2.0", "id": 1, "result": {"structuredContent": ACCOUNT[name](self, args)}}, sse=True)
        if method == "tools/call":
            if message["params"]["name"] == "broken":
                return Reply(200, {"jsonrpc": "2.0", "id": 1, "result": {"isError": True,
                                   "content": [{"type": "text", "text": "not enough credits"}]}}, sse=True)
            return Reply(200, {"jsonrpc": "2.0", "id": 1, "result": {"content": [{"type": "text", "text": '{"job_id": "j-1"}'}]}})
        raise AssertionError(method)


JOB_IMAGE, JOB_VIDEO = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"
JOB_SYNC = "33333333-3333-4333-8333-333333333333"


def _waited(fake, args):
    job = args["jobs"][0]["job_id"]
    if job == JOB_VIDEO and not fake.video_done:
        fake.video_done = True
        return {"all_terminal": False, "poll_after_seconds": 20, "jobs": [{"index": 0, "job_id": job, "status": "in_progress"}]}
    url = {JOB_IMAGE: "https://cdn.example/out.png", JOB_SYNC: "https://cdn.example/synced.mp4"}.get(job, "https://cdn.example/out.mp4")
    return {"all_terminal": True, "jobs": [{"index": 0, "job_id": job, "status": "completed", "result_url": url,
                                             "thumbnail_url": "https://cdn.example/thumb.jpg"}]}


ACCOUNT = {   # what the account's server answers (shapes as its tools describe them)
    "generate_image": lambda f, a: ({"cost": {"credits": 0.25, "credits_exact": 0.25}} if a["params"].get("get_cost")
                                    else {"error": "use the batch"}),                      # the real answer's shape
    "generate_video": lambda f, a: (                       # "animate this image" without the image: no price
        {"recovery_tool": "media_upload_widget", "message": "attach the image"}
        if a["params"].get("prompt", "").startswith("Animate this") and not a["params"].get("medias") else
        {"cost": {"credits": 11, "credits_exact": 11}} if a["params"]["model"] == "sync_so" else
        {"cost": {"credits": 70 if a["params"].get("duration", 5) >= 10 else 35,
                  "credits_exact": 70 if a["params"].get("duration", 5) >= 10 else 35}}),
    "generate_image_batch": lambda f, a: {"jobs": [{"index": 0, "job_id": JOB_IMAGE}]},
    "generate_video_batch": lambda f, a: {"jobs": [{"index": 0, "job_id": JOB_SYNC if a["requests"][0]["params"]["model"] == "sync_so" else JOB_VIDEO}]},
    "jobs_wait": _waited,
    "media_import_url": lambda f, a: {"media_id": "m-1", "type": a["type"]},
    "balance": lambda f, a: {"credits": 120, "plan": "Basic"},
    "get_preset_instructions": lambda f, a: _preset(a.get("preset")),
    "media_upload": lambda f, a: {"media_id": "up-1", "upload_url": "https://upload.example/put/up-1"},
    "media_confirm": lambda f, a: {"confirmed": [a.get("media_id")], "type": a.get("type")},
    "models_explore": lambda f, a: (
        {"id": "seedance_2_5", "name": "Seedance 2.5", "output_type": "video", "aspect_ratios": ["9:16", "1:1"],
         "parameters": [{"name": "duration", "required": "optional", "type": "number", "min": 4, "max": 30, "default": 5}],
         "medias": [{"name": "medias", "type": "image", "roles": ["start_image", "end_image"]}], "unlim": {}}
        if a == {"action": "get", "model_id": "seedance_2_5"} else {"error": "model not found"}),
}

CRANE = """# Higgsfield preset: /crane-reveal

Reuse an already confirmed media ID. Otherwise call `media_upload_widget` for the source image.

1. Prepare one hidden start frame with `generate_image_batch`: one request at stable index `0`, model `nano_banana_pro`, role `image`.
2. Use the completed preprocessing image as `start_image` in `generate_video`.

## Generation parameters

```json
{"model": "seedance_2_0", "aspect_ratio": "3:4", "duration": 6, "generate_audio": false}
```

## Master prompt

Create a 6-second silent premium product video. Raise the camera vertically to reveal the full product.

## Preprocessing master prompt

Create a clean premium start frame on a seamless single-color studio background.
"""
HERO = """# Higgsfield preset: /hero-shot

Call `generate_image` with arguments inside `params`.

## Generation parameters

```json
{"model": "gpt_image_2_6", "aspect_ratio": "3:4"}
```

## Master prompt

Create a polished commercial still with the product large and dominant.
"""


def _preset(name):
    """Higgsfield's recipes: the catalog, two recipes, and a mode text for anything else."""
    if name is None:
        return {"mode": "catalog", "presets": [
            {"id": "hero-shot", "title": "Hero Shot", "description": "The product as the hero.", "output_type": "image"},
            {"id": "crane-reveal", "title": "Crane Reveal", "description": "A vertical reveal.", "output_type": "video"},
            {"id": "/genjutsu", "title": "Genjutsu", "description": "A command, not a recipe.", "output_type": "video"}]}
    if name in ("crane-reveal", "hero-shot"):
        title = {"crane-reveal": ("Crane Reveal", "video", CRANE), "hero-shot": ("Hero Shot", "image", HERO)}[name]
        return {"mode": "preset", "preset": {"id": name, "title": title[0], "description": "x", "output_type": title[1]},
                "instructions_markdown": title[2]}
    return {"mode": "instructions", "instructions_markdown": "Infer the task and use ordinary generation tools."}


def _module(name):
    spec = importlib.util.spec_from_file_location(f"t_{name}", f"{CONNECTOR}/{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def clerk(monkeypatch):
    fake = FakeClerk()
    monkeypatch.setattr(httpx, "get", fake.get)
    monkeypatch.setattr(httpx, "post", fake.post)
    for k in ("HIGGSFIELD_MCP_REFRESH_TOKEN", "HIGGSFIELD_MCP_CLIENT_ID", "COMPANY_DIR"):
        monkeypatch.delenv(k, raising=False)
    return fake


def _browser(clerk, said, answer="code=code-1&state={state}"):
    """The person: opens the printed link, signs in, pastes the address the browser lands on."""
    def ask(key):
        assert key == "signin.paste"
        q = parse_qs(urlparse(said[-1][1]["url"]).query)
        assert q["redirect_uri"] == ["http://127.0.0.1/callback"] and q["code_challenge_method"] == ["S256"]
        clerk.challenge = q["code_challenge"][0]
        return "http://127.0.0.1/callback?" + answer.format(state=q["state"][0])
    return ask


def test_signing_in_keeps_only_the_refresh_token_in_env(tmp_path, clerk, monkeypatch):
    said = []
    signin = _module("signin")
    monkeypatch.setattr(signin, "_tools", lambda: _with_tools(_module("tools"), []))
    assert signin.main(tmp_path, lambda key, **kw: said.append((key, kw)), _browser(clerk, said)) == 0
    assert [k for k, _ in said] == ["signin.open", "signin.ok", "signin.tools"]
    assert "ref-1" not in repr(said) and "acc-1" not in repr(said)                              # tokens are never shown
    env = read_env(tmp_path / ".env")
    assert env == {"HIGGSFIELD_MCP_REFRESH_TOKEN": "ref-1", "HIGGSFIELD_MCP_CLIENT_ID": "client-1"}   # no access token kept
    assert stat.S_IMODE(os.stat(tmp_path / ".env").st_mode) == 0o600
    assert json.loads((tmp_path / "higgsfield-tools.json").read_text()) == []


@pytest.mark.parametrize("answer, said_last", [("error=access_denied&state={state}", "signin.denied"),
                                               ("code=code-1&state=another-try", "signin.bad_paste"),
                                               ("code=old-code&state={state}", "signin.expired")])
def test_a_refused_or_wrong_address_keeps_nothing(tmp_path, clerk, monkeypatch, answer, said_last):
    said = []
    signin = _module("signin")
    monkeypatch.setattr(signin, "_tools", lambda: _with_tools(_module("tools"), []))
    assert signin.main(tmp_path, lambda key, **kw: said.append((key, kw)), _browser(clerk, said, answer)) == 1
    assert said[-1][0] == said_last and not (tmp_path / ".env").exists()


def test_a_new_refresh_token_replaces_the_kept_one_and_signing_out_removes_it(tmp_path, clerk, monkeypatch):
    hf = _module("tools")
    (tmp_path / ".env").write_text("HIGGSFIELD_MCP_REFRESH_TOKEN=ref-1\nHIGGSFIELD_MCP_CLIENT_ID=client-1\nOTHER=x\n")
    monkeypatch.setenv("HIGGSFIELD_MCP_REFRESH_TOKEN", "ref-1")
    monkeypatch.setenv("HIGGSFIELD_MCP_CLIENT_ID", "client-1")
    monkeypatch.setenv("COMPANY_DIR", str(tmp_path))
    assert hf.access_token() == "acc-2" and hf.access_token() == "acc-2"                        # cached until it expires
    assert read_env(tmp_path / ".env")["HIGGSFIELD_MCP_REFRESH_TOKEN"] == "ref-2"               # survives a restart
    assert [c for c, _ in clerk.calls].count("token") == 1
    hf.forget(tmp_path)
    assert read_env(tmp_path / ".env") == {"OTHER": "x"} and clerk.calls[-1][0] == "revoke"
    with pytest.raises(hf.SignInError) as no:
        hf.access_token()
    assert no.value.code == "signin.need"


def test_demo_mode_answers_the_contract_and_real_mode_says_what_is_missing(clerk, monkeypatch):
    demo = load_python_tools("higgsfield-mcp", "tools.py", "mock")
    for name in ("get_cost", "generate_image", "generate_video"):
        answer = demo[name](**({"kind": "image"} if name == "get_cost" else {"prompt": "a red dress"}))
        assert answer["demo"] is True and contracts.check_answer("creative", name, answer) == []
    assert demo["generate_video"](prompt="x", dry_run=True)["preview"]
    real = load_python_tools("higgsfield-mcp", "tools.py", "real")
    assert "not signed in" in real["generate_video"](prompt="x")["error"]                       # never a guessed tool name


def test_a_connector_without_a_sign_in_says_it_takes_keys(tmp_path, capsys, monkeypatch):
    from agentco import cli
    monkeypatch.setattr(cli, "_svc_dir", lambda args: tmp_path)
    assert cli.main(["signin", "billz"]) == 2
    assert "takes keys" in capsys.readouterr().out


def _with_tools(module, listed):
    module.list_tools = lambda: listed
    return module


def test_the_account_server_is_spoken_to_directly_in_its_protocol_version(tmp_path, clerk, monkeypatch):
    hf = _module("tools")
    monkeypatch.setenv("HIGGSFIELD_MCP_REFRESH_TOKEN", "ref-1")
    monkeypatch.setenv("HIGGSFIELD_MCP_CLIENT_ID", "client-1")
    assert [t["name"] for t in hf.list_tools()] == ["models_explore", "generate_video"]            # both pages, one session
    assert hf.call("some_tool", {"prompt": "x"}) == {"job_id": "j-1"}                                # text read as JSON
    assert hf.call("broken", {}) == {"error": "not enough credits"}                                  # the tool's own refusal


def _signed_in(monkeypatch):
    monkeypatch.setenv("HIGGSFIELD_MCP_REFRESH_TOKEN", "ref-1")
    monkeypatch.setenv("HIGGSFIELD_MCP_CLIENT_ID", "client-1")
    for k in ("HIGGSFIELD_MCP_MAX_CREDITS", "HIGGSFIELD_MCP_CREDIT_USD", "HIGGSFIELD_MCP_USE_UNLIM"):
        monkeypatch.delenv(k, raising=False)
    return load_python_tools("higgsfield-mcp", "tools.py", "real")


def test_an_image_is_priced_then_made_on_the_account_and_comes_back_with_its_link(clerk, monkeypatch):
    hf = _signed_in(monkeypatch)
    preview = hf["generate_image"](prompt="a red dress", dry_run=True)
    assert preview["ok"] and "0.25 credits" in preview["preview"] and preview["cost"] == 0.0  # no rate: the budget counts 0
    assert clerk.tools[-1][0] == "generate_image" and clerk.tools[-1][1]["params"]["get_cost"] is True
    made = hf["generate_image"](prompt="a red dress", aspect_ratio="4:5", reference_urls=["https://shop.example/dress.jpg"])
    assert (made["status"], made["url"], made["urls"], made["credits"]) == ("completed", "https://cdn.example/out.png",
                                                                            ["https://cdn.example/out.png"], 0.25)  # no thumbnail
    assert contracts.check_answer("creative", "generate_image", made) == []
    batch = next(a for n, a in clerk.tools if n == "generate_image_batch")["requests"][0]["params"]
    assert batch["model"] == "gpt_image_2_5" and batch["use_unlim"] is False and batch["count"] == 1   # paid from credits
    assert batch["medias"] == [{"value": "m-1", "role": "image"}]                                     # links imported first
    monkeypatch.setenv("HIGGSFIELD_MCP_CREDIT_USD", "0.05")
    assert hf["generate_image"](prompt="x", dry_run=True)["cost"] == 0.0125                           # counted in the budget


def test_a_video_above_the_credit_limit_is_refused_and_a_running_one_is_asked_later(clerk, monkeypatch):
    hf = _signed_in(monkeypatch)
    refused = hf["generate_video"](prompt="a dress turning", seconds=10)
    assert "70 credits, above the limit of 50" in refused["error"]
    assert not any(n == "generate_video_batch" for n, _ in clerk.tools)                              # nothing was made
    assert hf["get_cost"]("video", seconds=10)["note"].startswith("above the limit")
    assert hf["get_cost"]("video", seconds=5) == {"kind": "video", "model": "seedance_2_5", "credits": 35, "cost": 35,
                                                  "unit": "credits"}
    started = hf["generate_video"](prompt="a dress turning", seconds=5)
    assert (started["status"], started["request_id"], started["url"]) == ("in_progress", JOB_VIDEO, None)
    done = hf["generation_status"](JOB_VIDEO)
    assert (done["status"], done["url"]) == ("completed", "https://cdn.example/out.mp4")
    assert contracts.check_answer("creative", "generation_status", done) == []
    reachable = {"generate_image", "generate_video", "generate_image_batch", "generate_video_batch", "jobs_wait",
                 "media_import_url", "balance"}
    assert {n for n, _ in clerk.tools} <= reachable                          # nothing else on the account is ever called


def test_the_check_shows_the_balance_and_prices_without_making_anything(tmp_path, clerk, monkeypatch):
    _signed_in(monkeypatch)
    said = []
    assert _module("signin").main(tmp_path, lambda key, **kw: said.append((key, kw)), input, check=True) == 0
    assert said[0][0] == "signin.check" and '"plan": "Basic"' in said[0][1]["report"] and '"credits": 0.25' in said[0][1]["report"]
    assert not any(n.endswith("_batch") for n, _ in clerk.tools)


def test_a_video_from_a_start_image_is_priced_with_that_image_imported_once(clerk, monkeypatch):
    hf = _signed_in(monkeypatch)
    poster = "https://cdn.example/poster.png"
    args = {"prompt": "Animate this exact poster image", "seconds": "5", "model": "seedance_2_5", "start_image_url": poster}
    assert hf["generate_video"](**args, dry_run=True)["ok"]                       # what the engine asks first
    started = hf["generate_video"](**args)
    assert started["status"] == "in_progress" and started["credits"] == 35
    priced = [a["params"] for n, a in clerk.tools if n == "generate_video"]
    assert all(p["medias"] == [{"value": "m-1", "role": "start_image"}] and p["duration"] == 5 for p in priced)
    assert sum(1 for n, _ in clerk.tools if n == "media_import_url") == 1          # imported once for both
    clerk.tools.clear()
    missing = hf["generate_video"](prompt="Animate this exact poster image", seconds=5)
    assert "Higgsfield answered" in missing["error"] and "attach the image" in missing["error"]   # its words come along


def test_recipes_in_demo_mode_answer_the_contract(clerk, monkeypatch):
    demo = load_python_tools("higgsfield-mcp", "tools.py", "mock")
    answer = demo["recipes"]()
    assert answer["demo"] is True and answer["kind"] == "catalog" and contracts.check_answer("creative", "recipes", answer) == []


def test_recipes_are_read_from_the_account_as_settings_and_prompts_without_its_chat_instructions(clerk, monkeypatch):
    hf = _signed_in(monkeypatch)
    listed = hf["recipes"]()
    assert [r["id"] for r in listed["recipes"]] == ["hero-shot", "crane-reveal"]          # a /command is not a recipe
    assert contracts.check_answer("creative", "recipes", listed) == []

    crane = hf["recipes"](recipe="/crane-reveal")                                          # a leading slash is forgiven
    assert contracts.check_answer("creative", "recipes", crane) == [] and "generate_video" in crane["how"]
    r = crane["recipe"]
    assert (r["output_type"], r["params"]["model"], r["params"]["duration"], r["params"]["generate_audio"]) == (
        "video", "seedance_2_0", 6, False)
    assert r["prompt"].startswith("Create a 6-second silent") and "##" not in r["prompt"]
    assert r["start_frame"] == {"model": "nano_banana_pro",
                                "prompt": "Create a clean premium start frame on a seamless single-color studio background."}
    assert "media_upload_widget" not in str(crane)                                          # Higgsfield's chat steps stay out

    hero = hf["recipes"](recipe="hero-shot")["recipe"]
    assert hero["start_frame"] is None and hero["params"] == {"model": "gpt_image_2_6", "aspect_ratio": "3:4"}

    asked = len(clerk.tools)
    assert hf["recipes"](recipe="crane-reveal")["recipe"] == r                              # kept: Higgsfield not asked again
    assert len(clerk.tools) == asked

    assert "no ready recipe" in hf["recipes"](recipe="dance-party")["error"]               # a mode text is not a recipe
    for bad in ("katana/aura-showpiece", "use-blender now", "x" * 70):                     # never sent to the account
        assert "by its id" in hf["recipes"](recipe=bad)["error"]
    assert len(clerk.tools) == asked + 1

    limits = hf["recipes"](model="seedance_2_5")
    assert limits["model"]["aspect_ratios"] == ["9:16", "1:1"] and limits["model"]["reference_roles"] == ["end_image", "start_image"]
    assert limits["model"]["parameters"] == [{"name": "duration", "min": 4, "max": 30, "default": 5}]
    assert contracts.check_answer("creative", "recipes", limits) == []
    assert hf["recipes"](model="nope")["error"] == "model not found"                         # Higgsfield's own words

    assert {n for n, _ in clerk.tools} == {"get_preset_instructions", "models_explore"}     # read-only: nothing made or paid


def test_a_talking_video_in_demo_mode_answers_the_contract(clerk, monkeypatch):
    demo = load_python_tools("higgsfield-mcp", "tools.py", "mock")
    answer = demo["talking_video"](character_image="https://cdn.example/face.png", voice=["video/out/d1.ogg"])
    assert answer["demo"] is True and contracts.check_answer("creative", "talking_video", answer) == []


def test_a_face_speaks_a_voice_from_the_company_video_folder_on_intone(clerk, monkeypatch, tmp_path):
    """The studio's voice (a file in video/) is uploaded once (presigned PUT, then confirmed), the face is imported by its
    link, Intone gets both by their roles, priced first; a file outside video/ is never read or sent."""
    hf = _signed_in(monkeypatch)
    (tmp_path / "video" / "out").mkdir(parents=True)
    (tmp_path / "video" / "out" / "d1.mp3").write_bytes(b"ID3fake")
    monkeypatch.setenv("COMPANY_DIR", str(tmp_path))
    puts = []
    def put(url, content=None, headers=None, timeout=None):
        puts.append((url, headers["Content-Type"], len(content)))
        return Reply(200, {})
    monkeypatch.setattr(httpx, "put", put)
    face = "https://cdn.example/presenter.png"
    preview = hf["talking_video"](character_image=face, voice=["video/out/d1.mp3"], dry_run=True)
    assert preview["ok"] and "intone" in preview["preview"] and "35 credits" in preview["preview"] and "Lipsync" in preview["preview"]
    made = hf["talking_video"](character_image=face, voice="video/out/d1.mp3")
    assert (made["status"], made["request_id"], made["url"]) == ("completed", JOB_SYNC, "https://cdn.example/synced.mp4")
    assert made["talking_request_id"] == JOB_VIDEO and made["credits"] == 46       # Intone 35 + the lipsync 11
    assert list(json.loads((tmp_path / "run" / "higgsfield-spent.json").read_text()).values()) == [46.0]   # today's
    batches = [a["requests"][0]["params"] for n, a in clerk.tools if n == "generate_video_batch"]
    assert [b["model"] for b in batches] == ["intone", "sync_so"] and batches[1]["sync_mode"] == "silence"
    assert batches[1]["medias"] == [{"value": JOB_VIDEO, "role": "input_video"}, {"value": "up-1", "role": "input_audio"}]   # the same voice
    again = hf["talking_video"](character_image=face, voice=["video/out/d1.mp3"], prompt="said another way")
    assert (again["status"], again["request_id"], again["url"]) == ("completed", JOB_SYNC, "https://cdn.example/synced.mp4")
    assert "nothing new was paid" in again["note"]                                  # the same face and voice: not twice
    assert sum(1 for n, _ in clerk.tools if n == "generate_video_batch") == 2
    assert contracts.check_answer("creative", "talking_video", made) == []
    params = batches[0]
    assert params["model"] == "intone" and params["aspect_ratio"] == "9:16" and params["use_unlim"] is False
    assert [m["role"] for m in params["medias"]] == ["character_images", "audio_references"]
    assert puts == [("https://upload.example/put/up-1", "audio/mpeg", 7)]           # once for the dry run and the call
    assert ("media_confirm", {"type": "audio", "media_id": "up-1"}) in clerk.tools
    (tmp_path / "secret.mp3").write_bytes(b"x")
    assert "video folder" in hf["talking_video"](character_image=face, voice=str(tmp_path / "secret.mp3"))["error"]
    assert "voice" in hf["talking_video"](character_image=face, voice=[])["error"]
    assert len(puts) == 1                                                          # nothing outside video/ was sent
    (tmp_path / "video" / "out" / "d3.mp3").write_bytes(b"ID3voice")
    for written in ("d3", "d3.mp3", "out/d3.mp3", "video/out/d3.mp3"):             # as an agent may write voice_sample's
        assert hf["talking_video"](character_image=face, voice=written, dry_run=True)["ok"], written   # file or draft_id
    assert len(puts) == 2                                                          # d3 uploaded once, whatever its spelling
    assert "voice_sample" in hf["talking_video"](character_image=face, voice="nope")["error"]
    for as_text in ('["video/out/d3.mp3"]', '["%s"]' % (tmp_path / "video" / "out" / "d3.mp3").as_posix()):
        assert hf["talking_video"](character_image=face, voice=as_text, dry_run=True)["ok"], as_text  # a JSON list as text


def test_a_picture_from_the_studio_library_is_a_reference_without_a_public_link(clerk, monkeypatch, tmp_path):
    """The package photo a person sent lives in video/inbox: generate_image uploads it as the reference itself, so no
    public link (which needs the Wan keys) is ever asked for."""
    hf = _signed_in(monkeypatch)
    (tmp_path / "video" / "inbox").mkdir(parents=True)
    (tmp_path / "video" / "inbox" / "pack.png").write_bytes(b"\x89PNGfake")
    monkeypatch.setenv("COMPANY_DIR", str(tmp_path))
    puts = []
    monkeypatch.setattr(httpx, "put", lambda url, content=None, headers=None, timeout=None:
                        (puts.append(headers["Content-Type"]), Reply(200, {}))[1])
    made = hf["generate_image"](prompt="a young woman holds this exact package", reference_urls='["pack.png"]')
    assert made["status"] == "completed" and puts == ["image/png"]
    batch = next(a for n, a in clerk.tools if n == "generate_image_batch")["requests"][0]["params"]
    assert batch["medias"] == [{"value": "up-1", "role": "image"}]
    assert not any(n == "media_import_url" for n, _ in clerk.tools)                # uploaded, never a link imported


def test_a_day_of_generations_stops_at_the_days_credit_limit(clerk, monkeypatch, tmp_path):
    """HIGGSFIELD_MCP_DAY_CREDITS: what was started today (kept in run/, so a restart does not reset it) plus the next
    price must fit, or nothing is made."""
    hf = _signed_in(monkeypatch)
    monkeypatch.setenv("COMPANY_DIR", str(tmp_path))
    monkeypatch.setenv("HIGGSFIELD_MCP_DAY_CREDITS", "40")
    first = hf["generate_video"](prompt="a dress turning", seconds=5)                 # 35 credits: fits
    assert first["status"] in ("in_progress", "completed")
    second = hf["generate_video"](prompt="a shoe turning", seconds=5)                 # 35 more: only 5 left
    assert "only 5 of today's 40" in second["error"]
    assert sum(1 for n, _ in clerk.tools if n == "generate_video_batch") == 1
    assert hf["generate_video"](prompt="x", seconds=5, dry_run=True)["error"]         # the preview says so too


def test_a_talking_video_without_the_lipsync_is_intone_s_own_and_a_failed_lipsync_keeps_it(clerk, monkeypatch, tmp_path):
    hf = _signed_in(monkeypatch)
    (tmp_path / "video" / "out").mkdir(parents=True)
    (tmp_path / "video" / "out" / "d1.mp3").write_bytes(b"ID3fake")
    monkeypatch.setenv("COMPANY_DIR", str(tmp_path))
    monkeypatch.setattr(httpx, "put", lambda url, content=None, headers=None, timeout=None: Reply(200, {}))
    plain = hf["talking_video"](character_image="https://cdn.example/a.png", voice="d1", lipsync="false")
    assert plain["url"] == "https://cdn.example/out.mp4" and plain["credits"] == 35
    assert [a["requests"][0]["params"]["model"] for n, a in clerk.tools if n == "generate_video_batch"] == ["intone"]
    monkeypatch.setenv("HIGGSFIELD_MCP_DAY_CREDITS", "80")                           # 35 + 35 spent: no room for the lipsync
    kept = hf["talking_video"](character_image="https://cdn.example/b.png", voice="d1")
    assert kept["url"] == "https://cdn.example/out.mp4" and "not matched once more" in kept["note"]
