"""Sign designs (the owner, 2026-11-21): the seller makes four designs at once (Engine.spend: within the day's budget,
each cost counted), they reach the customer as ONE picture numbered 1–4, the one they like is noted and goes with their
lead, and the managers' account gets it as a card with that design's picture (docs/seller-desk.md → Sign designs)."""

from __future__ import annotations

import shutil
import subprocess

import pytest

from agentco.apps.seller import channels as ch
from agentco.apps.seller.desk import Desk
from agentco.apps.seller.models import SellerChannel, SellerCustomer, SellerDesign, SellerMessage, SellerOrder
from agentco.runtime import media
from agentco.runtime.llm import ScriptedLLM
from test_seller_desk import NOW, Sent, company, db, tg_message, wait_answered
from test_seller_leads import AENV, settled

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="the collage needs ffmpeg")


def _has_drawtext() -> bool:
    """The numbers on the collage are ffmpeg's drawtext, which needs libfreetype: Ubuntu's ffmpeg has it, some builds
    (Homebrew's ffmpeg 9) do not."""
    if not shutil.which("ffmpeg"):
        return False
    filters = subprocess.run(["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True).stdout
    return any(line.split()[1:2] == ["drawtext"] for line in filters.splitlines() if line.strip())


needs_drawtext = pytest.mark.skipif(not _has_drawtext(), reason="this ffmpeg has no drawtext (built without libfreetype)")


def jpeg(color: str) -> bytes:
    return subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", f"color={color}:s=256x256",
                           "-frames:v", "1", "-f", "mjpeg", "pipe:1"], capture_output=True, check=True).stdout


def designer(tmp_path, monkeypatch, replies, cost=0.05):
    """The desk on the company's Telegram account, OpenAI's pictures faked: each call makes a coloured picture."""
    monkeypatch.setattr(media, "FILES_DIR", tmp_path / "made")
    api, engine, llm = company(tmp_path, replies)
    Sent(monkeypatch)
    out = []
    monkeypatch.setattr(ch, "tga_send", lambda env, chat, text: out.append(("text", chat, text)) or [f"tga:{chat}:{len(out)}"])
    monkeypatch.setattr(ch, "tga_photo", lambda env, chat, data=b"", url="", name="p.jpg":
                        (out.append(("photo", chat, data)) or [f"tga:{chat}:{len(out)}"], f"{chat}:{len(out)}"))
    monkeypatch.setattr(ch, "tga_typing", lambda env, chat: None)
    db(engine.store, SellerChannel, "set_ai", "tga", True, "Begzod", NOW)
    colors, prompts = iter(["red", "green", "blue", "orange"] * 3), []

    def generate_image(prompt, model=None, aspect_ratio=None, reference_urls=None, dry_run=False):
        if dry_run:
            return {"ok": True, "preview": "a picture", "cost": cost, "unit": "USD"}
        prompts.append((prompt, list(reference_urls or [])))
        return {"ok": True, "status": "completed", "file": media.keep_file("picture.jpg", jpeg(next(colors))),
                "cost": cost, "unit": "USD"}
    engine.connector_tools["creative"] = {"generate_image": generate_image, "get_cost": lambda **k: {"cost": cost}}
    app = engine.hub.apps["seller-desk"]
    app.config["designs"] = {"enabled": True}
    posted = []
    engine.hub.senders["main"] = lambda chat, text, rows: posted.append((chat, text))
    return api, engine, Desk(engine, api, AENV), out, prompts, posted


@needs_drawtext
def test_four_designs_go_as_one_numbered_picture_and_the_liked_one_makes_the_lead_card(tmp_path, monkeypatch):
    from agentco.apps.seller import desk as desk_mod
    from agentco.apps.seller.models import SellerSetting
    import agentco.runtime.telegram as tg
    api, engine, d, out, prompts, posted = designer(tmp_path, monkeypatch, [
        {"tool": "seller-desk:make_designs", "input": {"text": "NON UYI", "details": "qizil harflar"}},
        "Mana 4 xil dizayn — qaysi biri yoqdi? Raqamini yozing.",
        {"tool": "seller-desk:design_chosen", "input": {"number": 2}},
        "Yaxshi, belgilab qo'ydim — operatorimiz siz bilan bog'lanadi. Raqamingizni yozasizmi?"])
    monkeypatch.setattr(desk_mod, "DESK", d)
    cards = []
    monkeypatch.setattr(tg, "tg_upload", lambda token, method, fields, files, **kw: cards.append((method, fields, files)))
    db(engine.store, SellerSetting, "put", "lead_notify", "7708456933 @begzod", "Begzod", NOW)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "42:main")                         # the company's main bot
    d.account({"message": tg_message("Do'konimga vyveska kerak, nomi NON UYI, rasm yo'q", chat=91)})
    c = db(engine.store, SellerCustomer, "touch", "tga", "91", NOW)
    wait_answered(d, c["id"])
    assert [kind for kind, _, _ in out] == ["text", "photo"]                    # the words, then ONE picture
    assert out[1][2][:3] == b"\xff\xd8\xff" and len(prompts) == 4                # four made, put together as a JPEG
    assert all('reads exactly: "NON UYI"' in p and "qizil harflar" in p and not refs for p, refs in prompts)
    assert len({p.split("Style: ")[1][:30] for p, _ in prompts}) == 4           # four different styles
    assert engine.store.spent_today() == pytest.approx(0.20, abs=0.01)           # each counted (and the model)
    rounds = db(engine.store, SellerDesign, "latest", c["id"])
    assert [v["n"] for v in rounds["variants"]] == [1, 2, 3, 4] and rounds["text"] == "NON UYI" and rounds["collage"]
    shown = [r for r in db(engine.store, SellerMessage, "page", c["id"], 10)["rows"] if r["text"] == "[rasm]"]
    assert shown and shown[0]["author"] == "bot"                                 # on the page too
    d.account({"message": tg_message("2-si yoqdi", chat=91, mid=2)})
    wait_answered(d, c["id"])
    settled()
    lead = db(engine.store, SellerOrder, "of_customer", c["id"])[0]
    assert "NON UYI" in lead["summary"] and "2-dizayn" in lead["summary"] and lead["phone"] == ""
    assert db(engine.store, SellerDesign, "liked", c["id"])["n"] == 2
    method, fields, files = cards[-1]                                            # the card: the liked design, the lead
    assert method == "sendPhoto" and fields["chat_id"] == "7708456933" and files["photo"][1][:3] == b"\xff\xd8\xff"
    assert "Yangi lid" in fields["caption"] and "2-chi" in fields["caption"] and not posted
    assert out[-1][2].startswith("Yaxshi, belgilab qo'ydim")


def test_designs_never_go_past_the_days_budget_and_need_switching_on(tmp_path, monkeypatch):
    api, engine, d, out, prompts, posted = designer(tmp_path, monkeypatch, [
        {"tool": "seller-desk:make_designs", "input": {"text": "LAZZAT"}}, "Hozir ko'rsata olmayman.",
        {"tool": "seller-desk:make_designs", "input": {"text": "LAZZAT"}}, "Hozir ko'rsata olmayman."], cost=0.10)
    engine.budget = 0.30                                                         # four at 0.10 do not fit
    d.account({"message": tg_message("LAZZAT deb vyveska kerak, rasmsiz", chat=92)})
    c = db(engine.store, SellerCustomer, "touch", "tga", "92", NOW)
    wait_answered(d, c["id"])
    assert not prompts and [k for k, _, _ in out] == ["text"] and engine.store.spent_today() < 0.01   # the model only
    assert any(r["kind"] == "budget_stop" for r in engine.store.audit_rows(20))
    engine.hub.apps["seller-desk"].config["designs"] = {"enabled": False}
    engine.budget = 20
    d.account({"message": tg_message("Qani dizayn?", chat=92, mid=2)})
    wait_answered(d, c["id"])
    assert not prompts                                                           # not switched on: nothing made


@needs_drawtext
def test_the_place_photo_is_asked_for_before_designs_without_it(tmp_path, monkeypatch):
    api, engine, d, out, prompts, posted = designer(tmp_path, monkeypatch, [
        {"tool": "seller-desk:make_designs", "input": {"text": "NON", "use_photo": "false"}},   # as the subscription sends
        "Joy (fasad) rasmini tashlang — shunga mos qilib dizayn tayyorlab yuboraman.",
        {"tool": "seller-desk:make_designs", "input": {"input": '{"text": "NON", "use_photo": false}'}},
        "Mana 4 xil dizayn — qaysi biri yoqdi?"])
    d.account({"message": tg_message("Vyveska kerak, nomi NON", chat=93)})
    c = db(engine.store, SellerCustomer, "touch", "tga", "93", NOW)
    wait_answered(d, c["id"])
    assert not prompts and out[-1][2].startswith("Joy (fasad) rasmini tashlang")   # asked first, nothing made
    d.account({"message": tg_message("Hozir rasm yo'q", chat=93, mid=2)})
    wait_answered(d, c["id"])
    assert len(prompts) == 4 and [k for k, _, _ in out][-2:] == ["text", "photo"]   # wrapped arguments unwrapped


def test_tool_arguments_are_read_as_the_tool_types_them():
    from agentco.runtime.engine import fit_arguments
    schema = {"properties": {"use_photo": {"type": "boolean"}, "number": {"type": "integer"}, "amount": {"type": "number"},
                             "items": {"type": "array"}, "text": {"type": "string"}}}
    assert fit_arguments({"use_photo": "false", "number": "2", "amount": "2.5", "items": '["a"]', "text": "true"},
                         schema) == {"use_photo": False, "number": 2, "amount": 2.5, "items": ["a"], "text": "true"}
    assert fit_arguments({"input": '{"number": "3"}'}, schema) == {"number": 3}
    assert fit_arguments({"number": "two", "use_photo": "maybe"}, schema) == {"number": "two", "use_photo": "maybe"}


def test_spend_keeps_the_agents_own_rules(tmp_path, monkeypatch):
    api, engine, d, out, prompts, posted = designer(tmp_path, monkeypatch, [])
    calls = [{"prompt": "a"}, {"prompt": "b"}]
    assert engine.spend("creative", "generate_image", calls)[0]["error"].endswith("is not allowed here")   # no agent
    engine._local.agent = "marketing.seller"
    outs = engine.spend("creative", "generate_image", calls)
    assert all(o["ok"] for o in outs) and len(prompts) == 2 and engine.store.spent_today() == pytest.approx(0.10, abs=0.01)
    assert not engine.media()                                                    # made, but not sent by itself
    engine._local.agent = "marketing.head"                                       # an agent without the tool
    assert "not allowed" in engine.spend("creative", "generate_image", calls)[0]["error"]
    engine._local.agent = "marketing.seller"
    assert engine.spend("seller-desk", "save_lead", calls)[0]["error"]           # not a priced tool
    monkeypatch.setattr(engine.store, "frozen", lambda: True)
    assert engine.spend("creative", "generate_image", calls)[0].get("frozen") and len(prompts) == 2
