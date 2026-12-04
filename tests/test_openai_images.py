"""OpenAI's pictures (connector openai-images): the creative contract, limits in code, the picture kept as a file the
platform made, and its way out — the engine takes it only from the platform's own folder, the client apps' API hands it
out only by reference behind the front's key. OpenAI itself is faked: no key, no money."""

from __future__ import annotations

import base64
import json
from pathlib import Path

import httpx
import pytest
import yaml

from agentco.bundle import client_org
from agentco.catalog import load_catalog
from agentco.onboard import finalize
from agentco.resolver import resolve
from agentco.runtime import media
from agentco.runtime.api import CompanyAPI
from agentco.runtime.connectors import load_python_tools
from agentco.runtime.engine import Engine
from agentco.runtime.http_api import HttpFront
from agentco.runtime.llm import ScriptedLLM
from agentco.runtime.store import Store
from agentco.schema import CompanyConfig

ROOT = Path(__file__).resolve().parent.parent
MARKET = ROOT / "marketplace"
OWNER = 1
KEY = "test-front-key-0123456789abcdef"
JPEG = b"\xff\xd8\xff\xe0" + b"\x00\x10JFIF" + b"0" * 200
USAGE = {"input_tokens": 36, "input_tokens_details": {"text_tokens": 36, "image_tokens": 0}, "output_tokens": 1756,
         "output_tokens_details": {"image_tokens": 1756, "text_tokens": 0}, "total_tokens": 1792}


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """Made files in this test's own folder; no OpenAI setting from the machine running the tests."""
    monkeypatch.setattr(media, "FILES_DIR", tmp_path / "made")
    for name in ("OPENAI_IMAGE_MODEL", "OPENAI_IMAGE_QUALITY", "OPENAI_IMAGE_FORMAT", "OPENAI_IMAGE_MAX_USD",
                 "OPENAI_IMAGE_USD"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-not-a-real-key")


class FakeOpenAI:
    """Stands in for httpx.post to api.openai.com: records the request, answers like the Image API."""

    def __init__(self, status=200, body=None, picture=JPEG):
        self.calls, self.status = [], status
        self.body = body if body is not None else {
            "created": 1, "usage": USAGE, "data": [{"b64_json": base64.b64encode(picture).decode()}]}

    def __call__(self, url, json=None, headers=None, timeout=None, data=None, files=None):
        self.calls.append({"url": url, "json": json, "headers": headers, "data": data, "files": files})
        return httpx.Response(self.status, json=self.body, headers={"x-request-id": "req_123"},
                              request=httpx.Request("POST", url))


def real(monkeypatch, fake=None):
    fake = fake or FakeOpenAI()
    monkeypatch.setattr(httpx, "post", fake)
    return load_python_tools("openai-images", "tools.py", "real", MARKET), fake


# ------------------------------------------------------------------ the connector

def test_a_picture_is_priced_made_kept_as_a_file_and_counted_from_its_tokens(monkeypatch):
    oi, fake = real(monkeypatch)
    check = oi["generate_image"](prompt="Yorug'lik chiqaradigan 'NON' harflari, kechki fasad", dry_run=True)
    assert check["cost"] == 0.053 and "gpt-image-2" in check["preview"] and fake.calls == []    # a dry run asks nobody
    out = oi["generate_image"](prompt="Yorug'lik chiqaradigan 'NON' harflari", aspect_ratio="9:16")
    sent = fake.calls[-1]
    assert sent["url"] == "https://api.openai.com/v1/images/generations"
    assert sent["json"] == {"model": "gpt-image-2", "prompt": "Yorug'lik chiqaradigan 'NON' harflari", "n": 1,
                            "size": "1024x1536", "quality": "medium", "output_format": "jpeg", "output_compression": 90}
    assert sent["headers"]["Authorization"] == "Bearer sk-test-not-a-real-key"
    assert out["ok"] and out["status"] == "completed" and out["url"] is None and out["request_id"] == "req_123"
    assert media.is_made_file(out["file"]) and Path(out["file"]).read_bytes() == JPEG and out["file"].endswith(".jpg")
    assert out["cost"] == pytest.approx((36 * 5 + 1756 * 30) / 1e6)                 # what OpenAI's tokens cost
    assert "write no link" in out["message"]
    assert oi["get_cost"](kind="image") == {"kind": "image", "model": "gpt-image-2", "cost": 0.053, "unit": "USD"}
    assert "error" in oi["get_cost"](kind="video")
    assert "pictures only" in oi["generate_video"](prompt="x")["error"] and fake.calls[1:] == []


def test_a_picture_is_drawn_over_a_photo_the_platform_kept_never_over_a_link_or_a_path(monkeypatch, tmp_path):
    oi, fake = real(monkeypatch)
    place = media.keep_file("place.jpg", JPEG)                                  # a customer's photo of their shop
    out = oi["generate_image"](prompt="The sign NON on this facade", reference_urls=[place])
    sent = fake.calls[-1]
    assert sent["url"] == "https://api.openai.com/v1/images/edits" and sent["json"] is None
    assert sent["data"]["prompt"] == "The sign NON on this facade" and sent["data"]["n"] == "1"
    assert [(field, item[1]) for field, item in sent["files"]] == [("image[]", JPEG)]
    assert out["ok"] and out["references"] == 1 and "note" not in out
    elsewhere = tmp_path / "secret.jpg"
    elsewhere.write_bytes(JPEG)
    out = oi["generate_image"](prompt="x", reference_urls=[str(elsewhere), "https://example.com/a.jpg", "/etc/passwd"])
    assert fake.calls[-1]["url"].endswith("/images/generations") and fake.calls[-1]["files"] is None
    assert "not used here" in out["note"]                                        # never read, never fetched


def test_limits_and_prices_are_kept_in_code(monkeypatch):
    oi, fake = real(monkeypatch)
    monkeypatch.setenv("OPENAI_IMAGE_QUALITY", "high")
    monkeypatch.setenv("OPENAI_IMAGE_MAX_USD", "0.1")
    assert "above the limit" in oi["generate_image"](prompt="x")["error"]           # 0.211 > 0.1
    monkeypatch.delenv("OPENAI_IMAGE_MAX_USD")
    assert oi["generate_image"](prompt="x", dry_run=True)["cost"] == 0.211
    monkeypatch.setenv("OPENAI_IMAGE_MODEL", "gpt-image-9")                         # a price this connector does not know
    assert "not known" in oi["generate_image"](prompt="x")["error"] and fake.calls == []
    monkeypatch.setenv("OPENAI_IMAGE_USD", "0.07")                                  # the company gives it
    assert oi["generate_image"](prompt="x", dry_run=True)["cost"] == 0.07
    out = oi["generate_image"](prompt="x", model="dall-e-9")                        # the agent cannot pick an unpriced one
    assert fake.calls[-1]["json"]["model"] == "gpt-image-9" and out["cost"] == 0.07  # no rates: the price given
    monkeypatch.delenv("OPENAI_API_KEY")
    assert oi["generate_image"](prompt="x")["needs"] == ["OPENAI_API_KEY"]
    assert oi["generate_image"](prompt="  ")["error"] == "a prompt is needed"


@pytest.mark.parametrize("status,body,says", [
    (401, {"error": {"message": "Incorrect API key provided: sk-test-not-a-real-key", "code": "invalid_api_key"}},
     "did not accept the key"),
    (400, {"error": {"message": "Your request was rejected by the safety system.", "code": "moderation_blocked"}},
     "refused the content"),
    (429, {"error": {"message": "You exceeded your current quota", "code": "insufficient_quota"}}, "balance is too low"),
    (500, {"error": {"message": "boom sk-test-not-a-real-key"}}, "answered 500"),
    (200, {"data": [{"b64_json": base64.b64encode(b"<html>not a picture</html>").decode()}]}, "without a picture"),
])
def test_openai_errors_say_what_to_do_and_never_carry_the_key(monkeypatch, status, body, says):
    oi, _ = real(monkeypatch, FakeOpenAI(status, body))
    out = oi["generate_image"](prompt="x")
    assert says in out["error"] and "sk-test" not in json.dumps(out)
    assert not (media.FILES_DIR.exists() and any(media.FILES_DIR.iterdir()))         # nothing kept


def test_demo_mode_hands_the_placeholder_picture():
    oi = load_python_tools("openai-images", "tools.py", "mock", MARKET)
    out = oi["generate_image"](prompt="x")
    assert out["demo"] is True and media.is_demo_file(out["file"])


def test_only_files_the_platform_made_have_a_reference(tmp_path):
    made = media.keep_file("rasm 1.jpg", JPEG)
    ref = media.file_ref(made)
    assert ref and ref.endswith("/rasm 1.jpg") and media.made_file(ref) == Path(made)
    stranger = tmp_path / "secret.jpg"
    stranger.write_bytes(JPEG)
    assert media.file_ref(stranger) is None and not media.is_made_file(stranger)
    folder = ref.split("/")[0]
    for bad in (f"{folder}/../secret.jpg", f"{folder}/missing.jpg", "short/rasm 1.jpg", "../../etc/passwd", "", None,
                f"{folder}\\rasm 1.jpg"):
        assert media.made_file(bad) is None
    demo = media.demo_image()
    assert media.file_ref(demo) == "demo/demo-image.png" and media.made_file("demo/demo-image.png") == Path(demo)


# ------------------------------------------------------------------ the way out: engine, API

def company(tmp_path):
    cat = load_catalog(MARKET)
    cfg, _, _ = finalize({"company": {"name": "Demo Burger", "industry_pack": "fast-food", "language": "uz"}}, cat)
    cfg["departments"]["marketing"] = True
    cfg["connectors"]["creative"] = {"use": "openai-images", "mode": "real"}
    cfg["fronts"] = {"app": {"type": "api", "entry": "marketing", "reach": ["marketing"], "label": "Shop"}}
    cfg["people"] = [{"name": "Otabek", "telegram_id": OWNER, "owner": True}]
    folder = tmp_path / "client-demo"
    folder.mkdir()
    (folder / "company.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True))
    plan = resolve(cat, CompanyConfig(**cfg))
    assert plan.ok, plan.errors
    assert "creative:generate_image" in plan.agents["marketing.smm"].tools
    engine = Engine(json.loads(json.dumps(client_org(plan), default=str)), ScriptedLLM([]), Store(), packages_path=[])
    return CompanyAPI(engine, folder, owner_chat=str(OWNER)), engine


def test_the_picture_goes_with_the_answer_and_is_fetched_only_by_its_reference(tmp_path, monkeypatch):
    oi, fake = real(monkeypatch)
    api, engine = company(tmp_path)
    engine.connector_tools["creative"] = oi
    api.fronts["app"]["port"] = 0
    front = HttpFront(api, "app", KEY).start()
    client = httpx.Client(base_url=front.url, headers={"Authorization": f"Bearer {KEY}"}, timeout=10)
    try:
        engine.llm = ScriptedLLM([{"tool": "creative:generate_image", "input": {"prompt": "NON harflari, kechqurun"}},
                                  "Mana, taxminiy ko'rinishi."])
        body = client.post("/v1/ask", json={"text": "Vyveska qanday ko'rinadi?", "agent": "marketing.smm"}).json()
        assert body["answer"] == "Mana, taxminiy ko'rinishi." and len(fake.calls) == 1
        assert [set(m) for m in body["media"]] == [{"kind", "ref"}] and body["media"][0]["kind"] == "photo"
        assert str(tmp_path) not in json.dumps(body) and "path" not in body["media"][0]   # never the server's path
        assert engine.store.pending_approvals() == [] and engine.store.spent_today() >= 0.05   # no approval; counted
        ref = body["media"][0]["ref"]
        got = client.get(f"/v1/media/{ref}")
        assert got.status_code == 200 and got.content == JPEG and got.headers["content-type"] == "image/jpeg"
        assert httpx.get(f"{front.url}/v1/media/{ref}").status_code == 401                  # only with the front's key
        assert client.get(f"/v1/media/{ref.split('/')[0]}/other.jpg").status_code == 404
        assert client.get("/v1/media/demo/..%2F..%2Fetc%2Fpasswd").status_code == 404
    finally:
        client.close()
        front.stop()


def test_a_file_from_anywhere_else_is_never_taken(tmp_path, monkeypatch):
    api, engine = company(tmp_path)
    stranger = tmp_path / "company.env.jpg"
    stranger.write_bytes(JPEG)
    not_a_picture = media.keep_file("list.txt", b"name,phone\n")
    engine.connector_tools["creative"] = {
        "generate_image": lambda **kw: {"ok": True, "preview": "x", "cost": 0.01} if kw.get("dry_run") else
        {"ok": True, "status": "completed", "url": None, "urls": [], "files": [str(stranger), not_a_picture], "cost": 0.01}}
    engine.llm = ScriptedLLM([{"tool": "creative:generate_image", "input": {"prompt": "x"}}, "ok"])
    engine.run("marketing.smm", "rasm")
    assert engine.take_media() == []


def test_the_seller_shows_a_customer_an_approximate_picture_through_an_api_front(tmp_path, monkeypatch):
    oi, fake = real(monkeypatch)
    cfg = {"company": {"id": "t", "name": "Test Co", "industry_pack": "general", "language": "uz"},
           "people": [{"name": "Owner", "telegram_id": OWNER, "owner": True}],
           "departments": {"marketing": {"enabled": True, "agents": {"seller": True}}, "savdo": False, "taminot": False,
                           "moliya": False, "hr": False, "bi": False},
           "packages": {"seller-guide": True},
           "connectors": {"creative": {"use": "openai-images", "mode": "real"}},
           "fronts": {"telegram-account": {"type": "api", "entry": "marketing.seller", "reach": ["marketing.seller"],
                                           "label": "Telegram account"}}}
    folder = tmp_path / "client-t"
    folder.mkdir()
    (folder / "company.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True))
    plan = resolve(load_catalog(MARKET), CompanyConfig(**cfg))
    assert plan.ok, plan.errors
    assert "creative:generate_image" in plan.agents["marketing.seller"].tools
    assert not any(t.startswith("creative:") and t != "creative:generate_image" for t in plan.agents["marketing.seller"].tools)
    engine = Engine(json.loads(json.dumps(client_org(plan), default=str)), ScriptedLLM([]), Store(), packages_path=[])
    engine.connector_tools["creative"] = oi
    api = CompanyAPI(engine, folder, owner_chat=str(OWNER))
    api.fronts["telegram-account"]["port"] = 0
    front = HttpFront(api, "telegram-account", KEY).start()
    client = httpx.Client(base_url=front.url, headers={"Authorization": f"Bearer {KEY}"}, timeout=10)
    try:
        engine.llm = ScriptedLLM([{"tool": "creative:generate_image", "input": {
            "prompt": "Evening facade of a bakery, illuminated 3D letters NON, warm white light"}},
            "Mana, taxminiy ko'rinishi. Aniq dizaynni menejer tayyorlaydi."])
        body = client.post("/v1/ask", json={"text": "Vyveskam qanday ko'rinadi?", "conversation": "tg-111"}).json()
        assert body["agent"] == "marketing.seller" and body["media"][0]["kind"] == "photo"
        assert client.get(f"/v1/media/{body['media'][0]['ref']}").content == JPEG
        assert fake.calls[-1]["json"]["prompt"].startswith("Evening facade")
    finally:
        client.close()
        front.stop()
