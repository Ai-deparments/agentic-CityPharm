"""OpenRouter images (marketplace/connectors/openrouter-images): ChatGPT's pictures through OpenRouter on the company's
one OpenRouter key — priced before, kept as a file, counted from OpenRouter's own figure, drawn over a photo the
platform kept and never over a link or another file, and every refusal said in words that tell what to do."""

from __future__ import annotations

import base64
from pathlib import Path

import httpx
import pytest

from agentco.runtime import media
from agentco.runtime.connectors import load_python_tools

ROOT = Path(__file__).resolve().parent.parent
MARKET = ROOT / "marketplace"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPEG = b"\xff\xd8\xff\xe0" + b"\x00\x10JFIF" + b"0" * 200


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(media, "FILES_DIR", tmp_path / "made")
    for name in ("OPENROUTER_IMAGE_MODEL", "OPENROUTER_IMAGE_MAX_USD", "OPENROUTER_IMAGE_USD"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-v1-test-not-a-real-key")


class FakeOpenRouter:
    """Stands in for httpx.post to openrouter.ai: records the request, answers like its chat completions."""

    def __init__(self, status=200, body=None, picture=PNG):
        self.calls, self.status = [], status
        self.body = body if body is not None else {
            "id": "gen-123", "usage": {"prompt_tokens": 2749, "completion_tokens": 5317, "cost": 0.0425565},
            "choices": [{"message": {"role": "assistant", "content": "", "images": [
                {"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(picture).decode()}}]}}]}

    def __call__(self, url, json=None, headers=None, timeout=None):
        self.calls.append({"url": url, "json": json, "headers": headers})
        return httpx.Response(self.status, json=self.body, request=httpx.Request("POST", url))


def real(monkeypatch, fake=None):
    fake = fake or FakeOpenRouter()
    monkeypatch.setattr(httpx, "post", fake)
    return load_python_tools("openrouter-images", "tools.py", "real", MARKET), fake


def test_a_picture_is_priced_made_kept_and_counted_from_openrouters_own_figure(monkeypatch):
    oi, fake = real(monkeypatch)
    check = oi["generate_image"](prompt="Yorug'lik chiqaradigan 'NON' harflari", dry_run=True)
    assert check["cost"] == 0.06 and "openai/gpt-5-image-mini" in check["preview"] and fake.calls == []
    out = oi["generate_image"](prompt="Yorug'lik chiqaradigan 'NON' harflari", aspect_ratio="1:1")
    sent = fake.calls[-1]
    assert sent["url"] == "https://openrouter.ai/api/v1/chat/completions"
    assert sent["json"]["model"] == "openai/gpt-5-image-mini" and sent["json"]["modalities"] == ["image", "text"]
    assert sent["json"]["usage"] == {"include": True} and sent["json"]["image_config"] == {"aspect_ratio": "1:1"}
    assert sent["json"]["messages"] == [{"role": "user", "content": [{"type": "text", "text": "Yorug'lik chiqaradigan 'NON' harflari"}]}]
    assert sent["headers"]["Authorization"] == "Bearer sk-or-v1-test-not-a-real-key"
    assert out["ok"] and out["status"] == "completed" and out["url"] is None and out["request_id"] == "gen-123"
    assert media.is_made_file(out["file"]) and Path(out["file"]).read_bytes() == PNG and out["file"].endswith(".png")
    assert out["cost"] == pytest.approx(0.0425565, abs=1e-6) and "write no link" in out["message"]
    assert oi["get_cost"](kind="image") == {"kind": "image", "model": "openai/gpt-5-image-mini", "cost": 0.06, "unit": "USD"}
    assert "pictures only" in oi["generate_video"](prompt="x")["error"]


def test_a_picture_is_drawn_over_a_kept_photo_never_over_a_link_or_a_path(monkeypatch, tmp_path):
    oi, fake = real(monkeypatch)
    place = media.keep_file("place.jpg", JPEG)
    out = oi["generate_image"](prompt="The sign NON on this facade", reference_urls=[place])
    parts = fake.calls[-1]["json"]["messages"][0]["content"]
    assert parts[1] == {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(JPEG).decode()}}
    assert out["references"] == 1
    elsewhere = tmp_path / "secret.jpg"
    elsewhere.write_bytes(JPEG)
    out = oi["generate_image"](prompt="x", reference_urls=[str(elsewhere), "https://example.com/a.jpg", "/etc/passwd"])
    assert len(fake.calls[-1]["json"]["messages"][0]["content"]) == 1 and "not used here" in out["note"]


def test_limits_and_refusals_say_what_to_do(monkeypatch):
    oi, fake = real(monkeypatch, FakeOpenRouter(status=402, body={"error": {"code": 402, "message": "Insufficient credits"}}))
    assert "balance is too low" in oi["generate_image"](prompt="x")["error"]
    monkeypatch.setenv("OPENROUTER_IMAGE_MODEL", "someone/new-image")
    assert "not known here" in oi["generate_image"](prompt="x")["error"]                     # never free
    monkeypatch.setenv("OPENROUTER_IMAGE_USD", "0.5")
    assert "above the limit" in oi["generate_image"](prompt="x")["error"]
    monkeypatch.delenv("OPENROUTER_IMAGE_MODEL")
    oi, fake = real(monkeypatch, FakeOpenRouter(body={"choices": [{"message": {"content": "I can't draw that."}}]}))
    said = oi["generate_image"](prompt="x")["error"]
    assert "without a picture" in said and "I can't draw that." in said
    monkeypatch.delenv("OPENROUTER_API_KEY")
    assert oi["generate_image"](prompt="x")["needs"] == ["OPENROUTER_API_KEY"]
    oi, fake = real(monkeypatch, FakeOpenRouter(status=401, body={"error": {"message": "bad key sk-or-v1-x"}}))
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-v1-x")
    assert oi["generate_image"](prompt="x")["error"] == "OpenRouter did not accept the key (OPENROUTER_API_KEY in .env)"


def test_demo_mode_hands_the_placeholder_picture():
    oi = load_python_tools("openrouter-images", "tools.py", "mock", MARKET)
    out = oi["generate_image"](prompt="Salom")
    assert out["demo"] and media.is_demo_file(out["file"])
