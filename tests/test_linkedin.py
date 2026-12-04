"""LinkedIn: the connected person's own profile (`professional_network`) — the demo profile, the checks made before anyone is
asked to approve a post, LinkedIn's official API (a fake of it: the token's state, posts, pictures, a video in parts, a
document, a poll, comments and reactions on the older paths that take w_member_social), what was published here written
down, the secrets never shown, and a post that waits for a person."""

from __future__ import annotations

import io
import json
import time
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import httpx
import pytest
import yaml

from agentco import contracts
from agentco.bundle import client_org
from agentco.catalog import load_catalog
from agentco.onboard import finalize
from agentco.resolver import resolve
from agentco.runtime.api import CompanyAPI, FrontError
from agentco.runtime.connectors import load_python_tools
from agentco.runtime.engine import Engine
from agentco.runtime.llm import ScriptedLLM
from agentco.runtime.store import Store
from agentco.schema import CompanyConfig

ROOT = Path(__file__).resolve().parent.parent
MARKET = ROOT / "marketplace"
OWNER = 1
SECRETS = {"LINKEDIN_CLIENT_ID": "86client4id", "LINKEDIN_CLIENT_SECRET": "WPL_AP1.very-secret", "LINKEDIN_ACCESS_TOKEN": "AQX-token-very-secret"}
ME = "urn:li:person:aBc-123_x"
PICTURE = "20261201-101500-ab12cd-photo.png"


def tools(mode="mock"):
    """The connector; a post's words are the person's unless a test says otherwise."""
    loaded = load_python_tools("linkedin", "tools.py", mode, MARKET)
    post = loaded["publish_post"]
    loaded["publish_post"] = lambda *a, **kw: post(*a, **{"text_from": "theirs", **kw})
    return loaded


def png(width=40, height=30, fmt="PNG"):
    from PIL import Image
    out = io.BytesIO()
    Image.new("RGB", (width, height), "red").save(out, fmt)
    return out.getvalue()


@pytest.fixture(autouse=True)
def _company(monkeypatch, tmp_path):
    monkeypatch.setenv("COMPANY_TIMEZONE", "Asia/Tashkent")
    monkeypatch.setenv("COMPANY_LANGUAGE", "en")
    monkeypatch.setenv("COMPANY_DIR", str(tmp_path))
    (tmp_path / "videos").mkdir()
    (tmp_path / "media").mkdir()
    (tmp_path / "videos" / PICTURE).write_bytes(png())
    (tmp_path / "videos" / "talk.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * (9_000_000 - 12))
    (tmp_path / "media" / "guide.pdf").write_bytes(b"%PDF-1.7 " + b"x" * 2000)


# ------------------------------------------------------------------ demo and the checks before approval

def test_the_demo_profile_answers_its_contract():
    li = tools()
    for name in ("profile", "posts"):
        spec = contracts.tool("professional_network", name)
        answer = li[name](**spec.sample)
        assert contracts.problems(spec.returns, answer) == [] and answer["demo"] is True, name


def test_every_tool_of_the_contract_is_there_and_every_change_is_previewed():
    li = tools()
    spec = {t.name: t for t in load_catalog(MARKET).capabilities["professional_network"].tools}
    assert set(spec) == set(li)
    assert {n for n, t in spec.items() if t.write} == set(li) - {"profile", "posts"}
    assert all(t.preview for t in spec.values() if t.write)


def test_a_post_is_checked_before_anyone_is_asked_to_approve_it():
    li = tools()
    check = lambda **kw: li["publish_post"](**{"text": "Uch qadam", "visibility": "public", "dry_run": True, **kw})    # noqa: E731
    assert "needs its words" in check(text="  ")["error"]
    assert "LinkedIn allows 3000" in check(text="x" * 3001)["error"]
    assert "ask the person who may see it" in check(visibility="")["error"]                    # never chosen for the person
    assert "either files" in check(files=["a.png"], link="https://rb.uz/a", link_title="A")["error"]
    assert "give link_title too" in check(link="https://rb.uz/a")["error"]
    assert "full address" in check(link="rb.uz")["error"]
    assert "not mixed" in check(files=["a.png", "b.mp4"])["error"]
    assert "one video" in check(files=["a.mp4", "b.mp4"])["error"]
    assert "at most 20 pictures" in check(files=[f"{i}.png" for i in range(21)])["error"]
    assert "needs a title" in check(files=["guide.pdf"])["error"]
    assert "https:// link" in check(files=["http://rb.uz/a.png"])["error"]
    shown = check(text="Birinchi qator\n\n#sotuv", files=[PICTURE, "x.png"], no_reshare=True)["preview"]
    assert shown.startswith("Post on LinkedIn — the profile «Demo Profile». Visibility: Public (everyone). Pictures (2): ")
    assert f"{PICTURE} (40×30), x.png" in shown and "Nobody can share it again." in shown
    assert shown.endswith("\n\nBirinchi qator\n\n#sotuv")                                       # the exact words, whole
    assert "Connections only" in check(visibility="kontaktlar")["preview"]
    assert "Link: «Kurs» https://rb.uz/kurs." in check(link="https://rb.uz/kurs", link_title="Kurs")["preview"]
    assert "https://rb.uz/kurs (Uch oy)." in check(link="https://rb.uz/kurs", link_title="Kurs", link_description="Uch oy")["preview"]
    assert "Video «Dars»: a.mp4." in check(files=["a.mp4"], title="Dars")["preview"]             # everything that will be seen
    assert "What the pictures show (alt): «qizil»." in check(files=[PICTURE], alt="qizil")["preview"]


def test_a_text_nobody_agreed_to_is_never_sent_for_approval():
    """The owner, 2026-12-01: «agent aniqlashtirsin so'rab, keyin oxirida chiqarsin»."""
    li = tools()
    for given in ("", "mine", "draft"):
        said = li["publish_post"]("Uch qadam", "public", files=["a.png"], text_from=given, dry_run=True)["error"]
        assert "ask the person first" in said and "first comment" in said
    assert "who may see it" in li["publish_post"]("Uch qadam", "", text_from="agreed", dry_run=True)["error"]
    for given in ("theirs", "agreed", "left_to_me"):
        assert li["publish_post"]("Uch qadam", "public", text_from=given, dry_run=True)["ok"]
    spec = contracts.tool("professional_network", "publish_post").input_schema
    assert {"text", "text_from", "visibility"} <= set(spec["required"])


def test_a_first_comment_goes_under_the_post_in_the_same_approval():
    li = tools()
    shown = li["publish_post"]("Uch qadam", "public", first_comment="Havola: https://rb.uz", dry_run=True)["preview"]
    assert shown.endswith("\n\nUch qadam\n\nFirst comment: «Havola: https://rb.uz»")
    assert "LinkedIn allows 1250" in li["publish_post"]("Uch qadam", "public", first_comment="x" * 1251, dry_run=True)["error"]
    out = li["publish_post"]("Uch qadam", "public", first_comment="Havola: https://rb.uz")
    row, = li["posts"]()["comments"]
    assert row["post"] == out["id"] and row["text"] == "Havola: https://rb.uz" and "first comment" in out["message"].lower()
    assert "First comment" not in li["publish_post"]("Yana", "public", dry_run=True)["preview"]


def test_a_list_is_taken_however_the_agent_wrote_it():
    """The SMM agent (2026-12-01) sent the files' list as one text and was refused once before it got it right."""
    names = tools().module._names
    for given in (["a.png", "b.jpg"], json.dumps(["a.png", "b.jpg"]), "a.png, b.jpg", "a.png\nb.jpg"):
        assert names(given) == ["a.png", "b.jpg"]
    assert names("https://rb.uz/a,b.png") == ["https://rb.uz/a,b.png"] and names(None) == [] and names("") == []


def test_a_poll_is_checked_before_anyone_is_asked():
    li = tools()
    check = lambda **kw: li["publish_poll"](**{"text": "Fikringiz?", "question": "Qaysi biri?", "options": ["A", "B"], "days": 3,    # noqa: E731
                                              "visibility": "public", "dry_run": True, **kw})
    assert "1 to 140" in check(question="q" * 141)["error"]
    assert "2 to 4" in check(options=["A"])["error"] and "2 to 4" in check(options=["A", "a"])["error"]
    assert "at most 30" in check(options=["A", "b" * 31])["error"]
    assert "1, 3, 7 or 14" in check(days=5)["error"]
    assert "ask the person" in check(visibility="all")["error"]
    assert "Question: «Qaysi biri?». Options: A / B." in check()["preview"]


def test_the_text_goes_as_the_person_wrote_it():
    """LinkedIn's little text format: an unescaped ( or [ cuts a post off there."""
    little = tools().module.little
    assert little("Narx (so'm) [50%] a_b *x* ~ C# <b> @ali {x} | \\") == \
        "Narx \\(so'm\\) \\[50%\\] a\\_b \\*x\\* \\~ C\\# \\<b\\> \\@ali \\{x\\} \\| \\\\"
    assert little("#sotuv va #biznes_2026, #1 o'rin") == "{hashtag|\\#|sotuv} va {hashtag|\\#|biznes\\_2026}, \\#1 o'rin"
    assert little("https://rb.uz/#kurs") == "https://rb.uz/\\#kurs"


def test_a_post_is_known_by_its_id_or_its_linkedin_link():
    urn = tools().module._urn
    assert urn("urn:li:share:7401234567890123456") == "urn:li:share:7401234567890123456"
    assert urn("https://www.linkedin.com/feed/update/urn%3Ali%3Aactivity%3A7401234567890123456/") == "urn:li:activity:7401234567890123456"
    assert urn("https://www.linkedin.com/posts/ali_salom-share-7401234567890123456-abCd?utm=1") == "urn:li:share:7401234567890123456"
    assert urn("https://uz.linkedin.com/posts/ali_x-ugcPost-7401234567890123456-abCd") == "urn:li:ugcPost:7401234567890123456"
    assert urn("https://evil.example/posts/a-share-7401234567890123456-x") is None and urn("last") is None


def test_the_demo_keeps_what_was_published_and_changed():
    li = tools()
    up = li["publish_post"](text="Yangi post", visibility="connections", files=["any.png"])
    assert up["demo"] and up["kind"] == "picture" and up["visibility"] == "connections" and up["link"].endswith(f"{up['id']}/")
    assert li["posts"](limit=1)["posts"][0]["text"] == "Yangi post"
    assert li["edit_post"]("last", "Yangi post 2")["ok"] and li["posts"](limit=1)["posts"][0]["edited"]
    assert "already the post's text" in li["edit_post"]("last", "Yangi post 2")["error"]
    said = li["comment_post"](up["link"], "Savol bormi?")
    assert li["posts"]()["comments"][0]["id"] == said["id"]
    assert li["edit_comment"](said["id"], "Savollar bormi?")["ok"] and li["posts"]()["comments"][0]["text"] == "Savollar bormi?"
    assert li["react_post"]("last", "celebrate")["reaction"] == "celebrate"
    assert "already on this post" in li["react_post"]("last", "like", dry_run=True)["error"]
    assert "one of like" in li["react_post"]("last", "wow")["error"]
    assert li["remove_reaction"](up["id"])["ok"] and li["posts"]()["reactions"] == []
    assert li["delete_comment"]("last")["ok"] and li["posts"]()["comments"] == []
    again = li["reshare_post"]("last", "public", "Yana bir bor")
    assert again["kind"] == "reshare" and "Shared again" in again["message"]
    assert "number (activity)" in li["reshare_post"]("urn:li:activity:7401234567890123456", "public", dry_run=True)["error"]
    assert "DELETE for good" in li["delete_post"](up["id"], dry_run=True)["preview"]
    assert li["delete_post"](up["id"])["ok"] and up["id"] not in [p["id"] for p in li["posts"](limit=50)["posts"]]
    assert "not a post published through here" in li["delete_post"](up["id"])["error"]


def test_only_the_companys_own_files_are_taken(tmp_path):
    sent = tools().module._sent
    assert sent(PICTURE) == tmp_path / "videos" / PICTURE
    (tmp_path / "secret.png").write_bytes(png())
    (tmp_path / "knowledge").mkdir()
    (tmp_path / "knowledge" / "prices.pdf").write_bytes(b"%PDF-1.7")
    err = tools().module.LinkedInError
    for name in ("../secret.png", str(tmp_path / "secret.png"), "prices.pdf", "../knowledge/prices.pdf"):
        with pytest.raises(Exception, match="there is no"):
            sent(name)
    with pytest.raises(Exception, match="neither a public https link"):
        sent(".env")
    assert issubclass(err, Exception)


def test_a_file_is_what_its_name_says_and_fits_linkedin(tmp_path, monkeypatch):
    m = tools().module
    (tmp_path / "videos" / "fake.mp4").write_bytes(b"<html>" + b"x" * 100_000)
    (tmp_path / "videos" / "phone.mov").write_bytes(b"\x00\x00\x00\x14ftypqt  " + b"\x00" * 100_000)
    (tmp_path / "videos" / "tiny.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42")
    (tmp_path / "media" / "fake.pdf").write_bytes(b"<html>")
    for name, kind, why in (("fake.mp4", "video", "MP4 only"), ("phone.mov", "video", "MP4 only"), ("tiny.mp4", "video", "75 KB"),
                            ("fake.pdf", "document", "not a pdf document")):
        with pytest.raises(m.LinkedInError, match=why):
            m._checked(m._sent(name), kind)
    monkeypatch.setattr(m, "_probe", lambda p: {"duration": 2000.0, "width": 1080.0, "height": 1920.0})
    with pytest.raises(m.LinkedInError, match="3 seconds to 30 minutes"):
        m._checked(m._sent("talk.mp4"), "video")
    (tmp_path / "videos" / "pic.webp").write_bytes(png(fmt="WEBP"))
    content, size = m._picture(m._sent("pic.webp"))
    assert content[:2] == b"\xff\xd8" and size == "40×30"                                       # WebP goes as a JPEG
    assert m._picture(m._sent(PICTURE))[0] == png()                                             # a PNG as it is


def test_a_files_link_must_be_public(monkeypatch):
    m = tools().module
    for url in ("http://rb.uz/a.png", "https://user:pass@rb.uz/a.png", "file:///etc/passwd"):
        with pytest.raises(m.LinkedInError, match="public https"):
            m._public(url)
    for address in ("127.0.0.1", "10.0.0.5", "169.254.169.254", "::1"):
        monkeypatch.setattr(m.socket, "getaddrinfo", lambda *a, _ip=address, **k: [(0, 0, 0, "", (_ip, 443))])
        with pytest.raises(m.LinkedInError, match="private address"):
            m._public("https://rb.uz/a.png")


# ------------------------------------------------------------------ real mode against a fake of LinkedIn's API

class FakeLinkedIn:
    """LinkedIn's API as its reference pages describe it, with what a real w_member_social token got (2026-12-01)."""

    def __init__(self):
        self.calls, self.parts, self.put = [], {}, {}
        self.scope, self.active, self.days = "email,openid,profile,w_member_social", True, 59.5
        self.n, self.posts, self.status = 7400000000000000000, {}, "AVAILABLE"
        self.refuse = None                                                      # (status, body) of the next post
        self.upload_host = "https://www.linkedin.com"

    def request(self, method, url, json=None, data=None, headers=None, content=None, timeout=None, **_):
        u = urlparse(url)
        headers = dict(headers or {})
        self.calls.append({"method": method, "host": u.netloc, "path": unquote(u.path), "query": {k: v[0] for k, v in parse_qs(u.query).items()},
                           "json": json, "data": data, "headers": headers, "bytes": len(content or b"")})
        req = httpx.Request(method, url)
        answer = lambda status, body=None, head=None: httpx.Response(status, json=body, headers=head, request=req) if body is not None \
            else httpx.Response(status, headers=head, request=req)               # noqa: E731
        if u.path == "/oauth/v2/introspectToken":
            if data["client_secret"] != SECRETS["LINKEDIN_CLIENT_SECRET"]:
                return answer(401, {"error": "invalid_client"})
            return answer(200, {"active": self.active, "status": "active" if self.active else "expired", "scope": self.scope,
                                "expires_at": int(time.time() + self.days * 86400), "auth_type": "3L"})
        if u.path.startswith("/dms-uploads/"):
            assert method == "PUT"
            self.put[u.path] = content
            if "/video/" in u.path:
                assert "Authorization" not in headers                              # a video's part takes no token
                return answer(200, head={"ETag": f'"tag-{u.path[-1]}"'})
            assert headers["Authorization"] == f"Bearer {SECRETS['LINKEDIN_ACCESS_TOKEN']}"
            return answer(201)
        assert u.netloc == "api.linkedin.com" and headers["Authorization"] == f"Bearer {SECRETS['LINKEDIN_ACCESS_TOKEN']}"
        path = unquote(u.path)
        if (method, path) == ("GET", "/v2/userinfo"):
            return answer(200, {"sub": ME.rsplit(":", 1)[1], "name": "Ali Valiyev", "email": "ali@example.com", "picture": "https://x/y.jpg"})
        if path.startswith("/rest/"):
            assert headers["Linkedin-Version"] == "202611" and headers["X-Restli-Protocol-Version"] == "2.0.0"
        if path in ("/rest/images", "/rest/documents") and method == "POST":
            assert json == {"initializeUploadRequest": {"owner": ME}}
            self.n += 1
            kind = path.split("/")[-1][:-1]
            return answer(200, {"value": {"uploadUrl": f"{self.upload_host}/dms-uploads/{kind}/{self.n}", kind: f"urn:li:{kind}:C{self.n}"}})
        if path == "/rest/videos" and "initializeUpload" in u.query:
            size, part = json["initializeUploadRequest"]["fileSizeBytes"], 4194304
            return answer(200, {"value": {"video": "urn:li:video:V1", "uploadToken": "", "uploadInstructions": [
                {"firstByte": at, "lastByte": min(at + part, size) - 1, "uploadUrl": f"https://www.linkedin.com/dms-uploads/video/{at // part}"}
                for at in range(0, size, part)]}})
        if path == "/rest/videos" and "finalizeUpload" in u.query:
            self.parts = json["finalizeUploadRequest"]
            return answer(200)
        if method == "GET" and path.split("/")[2] in ("images", "videos", "documents"):
            return answer(200, {"status": self.status})
        if (method, path) == ("POST", "/rest/posts"):
            if self.refuse:
                return answer(*self.refuse)
            self.n += 1
            urn = f"urn:li:share:{self.n}"
            self.posts[urn] = json
            return answer(201, head={"x-restli-id": urn})
        if path.startswith("/rest/posts/") and method in ("POST", "DELETE"):
            urn = path.rsplit("/", 1)[1]
            if urn not in self.posts:
                return answer(404, {"code": "NOT_FOUND", "message": "Could not find entity", "status": 404})
            if method == "DELETE":
                del self.posts[urn]
            else:
                assert headers["X-RestLi-Method"] == "PARTIAL_UPDATE"
                self.posts[urn].update(json["patch"]["$set"])
            return answer(204)
        if path.startswith(("/rest/socialActions", "/rest/reactions")):          # wants w_member_social_feed
            return answer(403, {"status": 403, "code": "ACCESS_DENIED", "message": "Not enough permissions to access: partnerApiSocialActions.CREATE"})
        if path.startswith("/v2/socialActions/"):
            assert "Linkedin-Version" not in headers
            if method == "POST" and path.endswith("/comments"):
                assert json["actor"] == ME and path.split("/")[3] == json["object"]
                return answer(201, {"id": "7400000000000000555", "object": "urn:li:activity:7400000000000000444",
                                    "$URN": "urn:li:comment:(urn:li:activity:7400000000000000444,7400000000000000555)"})
            assert unquote(u.query) == f"actor={ME}" and path.endswith("/comments/7400000000000000555")
            return answer(200, {}) if method == "POST" else answer(204)
        if path.startswith("/v2/reactions"):
            return answer(201, {"id": "r"}) if method == "POST" else answer(204)
        raise AssertionError((method, url))


@pytest.fixture()
def real(monkeypatch):
    fake = FakeLinkedIn()
    monkeypatch.setattr(httpx, "request", fake.request)
    for k, v in SECRETS.items():
        monkeypatch.setenv(k, v)
    return fake


def published(real):
    return [c for c in real.calls if c["method"] == "POST" and c["path"] == "/rest/posts"]


def test_real_mode_says_whose_profile_it_is_and_what_it_can_do(real):
    li = tools("real")
    have = li["profile"]()
    assert contracts.problems(contracts.tool("professional_network", "profile").returns, have) == []
    assert have["ready"] and have["profile"] == {"name": "Ali Valiyev"} and have["days_left"] == 59 and "demo" not in have
    assert "ali@example.com" not in json.dumps(have) and any("statistics" in c for c in have["cannot"])
    real.scope, real.days = "openid,profile", 5
    li = tools("real")
    have = li["profile"]()
    assert not have["ready"] and have["missing"] == ["scope:w_member_social"] and "ends in 4 days" in have["note"]
    assert "w_member_social" in li["publish_post"]("Salom", "public", dry_run=True)["error"]     # before anyone is asked
    real.active = False
    li = tools("real")
    assert li["profile"]()["missing"][0] == "token" and "make a new one" in li["publish_post"]("Salom", "public", dry_run=True)["error"]


def test_real_mode_publishes_exactly_what_was_approved_and_writes_it_down(real, tmp_path):
    li = tools("real")
    text = "Sotuv (B2B) qoidasi\n\n1. Tinglang\n#sotuv"
    assert "the profile «Ali Valiyev»" in li["publish_post"](text, "public", dry_run=True)["preview"]
    assert published(real) == [] and not (tmp_path / "data").exists()                            # a preview publishes nothing
    out = li["publish_post"](text, "public", no_reshare=True)
    call, = published(real)
    assert call["json"] == {"author": ME, "commentary": "Sotuv \\(B2B\\) qoidasi\n\n1. Tinglang\n{hashtag|\\#|sotuv}", "visibility": "PUBLIC",
                            "distribution": {"feedDistribution": "MAIN_FEED", "targetEntities": [], "thirdPartyDistributionChannels": []},
                            "lifecycleState": "PUBLISHED", "isReshareDisabledByAuthor": True}
    assert out["link"] == f"https://www.linkedin.com/feed/update/{out['id']}/" and out["message"].endswith(out["link"])
    kept = json.loads((tmp_path / "data" / "linkedin" / "posts.json").read_text(encoding="utf-8"))
    assert kept["posts"][0]["text"] == text
    again = tools("real")                                                                        # after a restart
    row, = again["posts"]()["posts"]
    assert row["id"] == out["id"] and row["kind"] == "text" and row["visibility"] == "public"
    assert contracts.problems(contracts.tool("professional_network", "posts").returns, again["posts"]()) == []


def test_real_mode_changes_and_deletes_only_what_was_published_here(real):
    li = tools("real")
    out = li["publish_post"]("Birinchi", "connections")
    assert published(real)[0]["json"]["visibility"] == "CONNECTIONS"
    preview = li["edit_post"]("last", "Ikkinchi #yangi", dry_run=True)["preview"]
    assert "Now: «Birinchi»" in preview and preview.endswith("Ikkinchi #yangi") and real.posts[out["id"]]["commentary"] == "Birinchi"
    assert li["edit_post"](out["link"], "Ikkinchi #yangi")["ok"] and real.posts[out["id"]]["commentary"] == "Ikkinchi {hashtag|\\#|yangi}"
    for tool, args in (("edit_post", ("urn:li:share:7411111111111111111", "x")), ("delete_post", ("urn:li:share:7411111111111111111",))):
        assert "not a post published through here" in li[tool](*args)["error"]
    assert li["delete_post"](out["id"])["ok"] and real.posts == {} and li["posts"]()["posts"] == []


def test_real_mode_pictures_a_document_and_a_link_card(real):
    li = tools("real")
    assert li["publish_post"]("Bitta", "public", files=[PICTURE], alt="qizil")["kind"] == "picture"
    media = published(real)[-1]["json"]["content"]["media"]
    assert media["altText"] == "qizil" and media["id"].startswith("urn:li:image:")
    assert li["publish_post"]("Ikkita", "public", files=[PICTURE, PICTURE])["kind"] == "pictures"
    assert len(published(real)[-1]["json"]["content"]["multiImage"]["images"]) == 2
    assert list(real.put.values()) == [png()] * 3
    assert li["publish_post"]("Qo'llanma", "public", files=["guide.pdf"], title="Sotuv qo'llanmasi")["kind"] == "document"
    media = published(real)[-1]["json"]["content"]["media"]
    assert media["title"] == "Sotuv qo'llanmasi" and media["id"].startswith("urn:li:document:")
    assert li["publish_post"]("Kurs", "public", link="https://rb.uz/kurs", link_title="Kurs", link_description="Uch oy")["kind"] == "link"
    assert published(real)[-1]["json"]["content"] == {"article": {"source": "https://rb.uz/kurs", "title": "Kurs", "description": "Uch oy"}}


def test_real_mode_sends_a_video_in_parts_and_publishes_when_linkedin_has_it(real, tmp_path, monkeypatch):
    li = tools("real")
    monkeypatch.setattr(li.module, "_probe", lambda p: {"duration": 36.0, "width": 1080.0, "height": 1920.0})
    assert "Video: talk.mp4 (1080×1920, 36 s, 8.6 MB)." in li["publish_post"]("Video", "public", files=["talk.mp4"], dry_run=True)["preview"]
    assert real.put == {}
    out = li["publish_post"]("Video", "public", files=["talk.mp4"], title="Dars")
    assert out["kind"] == "video" and b"".join(real.put[k] for k in sorted(real.put)) == (tmp_path / "videos" / "talk.mp4").read_bytes()
    assert real.parts == {"video": "urn:li:video:V1", "uploadToken": "", "uploadedPartIds": ["tag-0", "tag-1", "tag-2"]}
    assert published(real)[-1]["json"]["content"] == {"media": {"id": "urn:li:video:V1", "title": "Dars"}}
    real.status = "PROCESSING_FAILED"
    before = len(published(real))
    assert "could not read this file" in li["publish_post"]("Yana", "public", files=["talk.mp4"])["error"]
    assert len(published(real)) == before


def test_real_mode_poll_and_sharing_again(real):
    li = tools("real")
    poll = li["publish_poll"]("Fikringiz?", "Qaysi biri?", ["A", "B"], 7, "public")
    assert poll["kind"] == "poll" and published(real)[-1]["json"]["content"] == {
        "poll": {"question": "Qaysi biri?", "options": [{"text": "A"}, {"text": "B"}], "settings": {"duration": "SEVEN_DAYS"}}}
    again = li["reshare_post"]("last", "connections", "Ovoz bering")
    assert again["kind"] == "reshare" and published(real)[-1]["json"]["reshareContext"] == {"parent": poll["id"]}


def test_real_mode_comments_and_reactions_use_the_paths_this_token_has(real):
    li = tools("real")
    post = li["publish_post"]("Salom", "public")
    said = li["comment_post"]("last", "Savol bormi (yozing)?")
    assert said["id"] == "7400000000000000555"
    call = next(c for c in real.calls if c["path"].endswith("/comments") and c["method"] == "POST")
    assert call["path"].startswith("/v2/socialActions/") and call["json"]["message"] == {"text": "Savol bormi (yozing)?"}
    assert li["edit_post"]("https://www.linkedin.com/feed/update/urn:li:activity:7400000000000000444/", "Salom 2")["ok"]   # its page's own number
    assert li["edit_comment"](said["id"], "Savollar?")["ok"]
    assert li["delete_comment"]("last")["ok"] and "not a comment written through here" in li["delete_comment"](said["id"])["error"]
    assert li["react_post"](post["id"], "love")["ok"]
    call = next(c for c in real.calls if c["path"] == "/v2/reactions")
    assert call["query"] == {"actor": ME} and call["json"] == {"root": post["id"], "reactionType": "EMPATHY"}
    assert li["remove_reaction"]("last")["ok"] and real.calls[-1]["path"] == f"/v2/reactions/(actor:{ME},entity:{post['id']})"
    other = "https://www.linkedin.com/feed/update/urn:li:activity:7409999999999999999/"
    assert li["react_post"](other, "like", dry_run=True)["preview"].endswith(other)
    assert not [c for c in real.calls if c["path"].startswith(("/rest/socialActions", "/rest/reactions"))]


def test_a_first_comment_that_fails_is_said_and_the_post_stays(real, monkeypatch):
    li = tools("real")
    monkeypatch.setattr(li.module.time, "sleep", lambda s: None)
    out = li["publish_post"]("Salom", "public", first_comment="Savol bormi?")
    assert out["ok"] and li["posts"]()["comments"][0]["post"] == out["id"]
    tries = []

    def broken(method, url, **kw):
        if url.endswith("/comments"):
            tries.append(url)
            return httpx.Response(404 if len(tries) < 3 else 403, json={"message": "Unable to obtain activity"}, request=httpx.Request(method, url))
        return real.request(method, url, **kw)
    monkeypatch.setattr(httpx, "request", broken)
    out = li["publish_post"]("Salom 2", "public", first_comment="Savol bormi?")
    assert out["ok"] and "is up, but its first comment was not written" in out["message"] and len(tries) == 3   # a post just made is found later
    assert li["posts"]()["posts"][0]["text"] == "Salom 2" and len(li["posts"]()["comments"]) == 1


def test_what_linkedin_refuses_is_said_and_nothing_is_published_twice(real):
    li = tools("real")
    for refuse, why in (((422, {"message": "Content is a duplicate of urn:li:share:7", "status": 422}), "refuses the same post twice"),
                        ((401, {"message": "The token used in the request has expired", "status": 401}), "no longer accepts LINKEDIN_ACCESS_TOKEN"),
                        ((403, {"message": f"denied for {ME}", "code": "ACCESS_DENIED"}), "w_member_social"),
                        ((426, {"message": "Requested version is not active"}), "version 202611"),
                        ((429, {"message": "throttle"}), "daily allowance"), ((500, {"message": "oops"}), "oops")):
        real.refuse, before = refuse, len(published(real))
        said = li["publish_post"]("Salom", "public")["error"]
        assert why in said and ME not in said and len(published(real)) == before + 1            # asked once: never a second post
    assert li["posts"]()["posts"] == []


def test_the_secrets_never_leave_linkedin_and_never_show(real):
    li = tools("real")
    real.upload_host = "https://evil.example"
    assert "outside linkedin.com" in li["publish_post"]("Rasm", "public", files=[PICTURE])["error"] and real.put == {}
    real.refuse = (400, {"message": f"bad token {SECRETS['LINKEDIN_ACCESS_TOKEN']} of {SECRETS['LINKEDIN_CLIENT_SECRET']}"})
    said = json.dumps([li["publish_post"]("Salom", "public"), li["profile"](), li["posts"]()])
    assert not any(s in said for s in SECRETS.values())


def test_what_is_missing_is_named(monkeypatch):
    for k in SECRETS:
        monkeypatch.delenv(k, raising=False)
    li = tools("real")
    for answer in (li["profile"](), li["posts"](), li["publish_post"]("Salom", "public", dry_run=True), li["delete_post"]("last")):
        assert answer["needs"] == list(SECRETS)


# ------------------------------------------------------------------ in a company

def company(tmp_path, script):
    cat = load_catalog(MARKET)
    cfg, _, _ = finalize({"company": {"name": "Demo Academy", "industry_pack": "general", "language": "uz"}}, cat)
    cfg["departments"]["marketing"] = True
    cfg["people"] = [{"name": "Otabek", "telegram_id": OWNER, "owner": True}]
    folder = tmp_path / "client-demo"
    folder.mkdir()
    (folder / "company.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True), encoding="utf-8")
    plan = resolve(cat, CompanyConfig(**cfg))
    assert plan.ok, plan.errors
    org = json.loads(json.dumps(client_org(plan), default=str))
    told = []
    engine = Engine(org, ScriptedLLM(script), Store(), notifier=lambda to, text: told.append((to, text)), packages_path=[])
    return CompanyAPI(engine, folder, owner_chat=str(OWNER)), engine, told, plan


def test_linkedin_is_smms_alone(tmp_path):
    *_, plan = company(tmp_path, [])
    assert plan.connectors["professional_network"].connector == "linkedin" and plan.connectors["professional_network"].mode == "mock"
    smm = {t for t in plan.agents["marketing.smm"].tools if t.startswith("professional_network:")}
    assert smm == {f"professional_network:{t}" for t in tools()}
    others = {t for a, ra in plan.agents.items() if a != "marketing.smm" for t in ra.tools}
    assert not {t for t in others if t.startswith("professional_network:")}
    assert "LinkedIn ham seniki" in plan.agents["marketing.smm"].prompt and "LinkedIn (ulangan odamning profili" in plan.agents["marketing.head"].prompt


def test_smm_asks_before_it_posts(tmp_path):
    *_, plan = company(tmp_path, [])
    prompt = plan.agents["marketing.smm"].prompt
    for words in ("BITTA qisqa xabarda aniqla", "kim ko'radi — Public (hamma) yoki Connections", "sen rasmni ko'rmaysan", "birinchi izoh",
                  "Video: sarlavhasi va matni", "Hujjat (PDF, Word, PowerPoint)", "Ochiq savol qolmagandagina publish_post", "«ha» deyishini kut", "hech qachon qayta yuborilmaydi"):
        assert words in prompt, words


def test_a_post_waits_for_a_person_and_is_published_once_approved(tmp_path):
    post = {"text": "Uch qadam\n\n#sotuv", "text_from": "agreed", "visibility": "public"}
    api, engine, told, _ = company(tmp_path, [{"tool": "professional_network:publish_post", "input": post}, "Tasdiqqa yubordim."])
    owner = api.person(telegram_id=OWNER)
    turn = api.ask("main", "LinkedIn'ga public post qo'y", person=owner, agent="marketing.smm")
    assert turn.text == "Tasdiqqa yubordim."
    (to, text), = told
    assert to == str(OWNER) and "LinkedIn'ga post — «Demo Profile» profili. Ko'rinishi: Public (hamma ko'radi)." in text and "Uch qadam\n\n#sotuv" in text
    network = engine.connector_tools["professional_network"]
    assert network["posts"](limit=1)["posts"][0]["text"] != post["text"]                         # nothing yet
    waiting, = engine.store.pending_approvals()
    assert waiting["action"] == "professional_network:publish_post"
    out = api.decide("main", owner, waiting["id"], True)
    assert out.startswith(f"#{waiting['id']} tasdiqlandi.") and "LinkedIn'ga joylandi: https://www.linkedin.com/feed/update/urn:li:share:" in out
    with pytest.raises(FrontError):                                                              # it runs once
        api.decide("main", owner, waiting["id"], True)
    assert network["posts"](limit=1)["posts"][0]["text"] == post["text"] and engine.store.pending_approvals() == []
