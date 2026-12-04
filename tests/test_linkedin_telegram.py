"""LinkedIn from Telegram (the owner, 2026-12-01: «Telegramdan yuborganda ham ishlasin … pdf yoki rasm yoki post»): a photo,
an album, a video or a document sent in the bot's private chat with words that ask for LinkedIn — before, with or after it —
is kept and goes straight to whoever posts on the connected profile, by the name its publish_post takes. Telegram is a fake."""

from __future__ import annotations

import os
import time

import pytest

from agentco import files as documents
from agentco.runtime import telegram as tg
from agentco.runtime.llm import ScriptedLLM
from test_telegram_api import JPEG, MP4, OWNER, asking, buttons, company, dm, folder, gateway, message, press, said  # noqa: F401

SMM = "marketing.smm"
PDF = b"%PDF-1.7 " + b"x" * 500


def bot(folder, monkeypatch, studio="real", ads="real", social="real", network="real", served=MP4):
    engine, api = company(folder, studio=studio)
    for org in (engine.org, api.org):
        for cap, mode in (("ads", ads), ("social", social), ("professional_network", network)):
            org["connectors"][cap]["mode"] = mode
    gw, sent = gateway(engine, api)
    monkeypatch.setattr(gw, "fetch_file", lambda path: served)
    monkeypatch.setattr(documents, "read_text", lambda path: "Uch qadam: tanlang, yozing, tekshiring")
    engine.llm = ScriptedLLM(["Bo'ldi."] * 6)
    return engine, api, gw, sent, asking(api, monkeypatch)


def kept(folder, place="videos"):
    return sorted(p.name for p in (folder / place).iterdir()) if (folder / place).is_dir() else []


VIDEO = {"video": {"file_id": "v", "file_size": 100, "duration": 17, "width": 1080, "height": 1920}}
PHOTO = {"photo": [{"file_id": "p", "file_size": 100, "width": 800, "height": 800}]}
DOC = {"document": {"file_id": "d", "file_name": "Uch qadam [2026].pdf", "file_size": 600, "mime_type": "application/pdf"}}


# ------------------------------------------------------------------ photos and videos

@pytest.mark.parametrize("words", ["Buni LinkedIn'ga joyla, hammaga ochiq", "linkedin ga qo'y", "LinkedIn uchun post qil",
                                   "Выложи в линкедин", "post this on LinkedIn"])
@pytest.mark.parametrize("what, kind", [(VIDEO, "video"), (PHOTO, "photo")])
def test_a_photo_or_video_with_words_for_linkedin_goes_straight_to_whoever_posts_there(folder, monkeypatch, what, kind, words):  # noqa: F811
    engine, api, gw, sent, asked = bot(folder, monkeypatch, served=MP4 if kind == "video" else JPEG)
    dm(gw, message(caption=words, **what))
    [name] = kept(folder)
    (text, agent), = asked
    assert agent == SMM and text.startswith(words) and name in text and f"-{kind}." in name and kept(folder, "video/inbox") == []
    found = engine.connector_tools["professional_network"].module._sent                    # the name its publish_post takes
    assert found(name).read_bytes() == (MP4 if kind == "video" else JPEG)


def test_words_about_linkedin_that_ask_for_no_post_change_nothing(folder, monkeypatch):  # noqa: F811
    """A candidate's resume from LinkedIn is HR's, not a post."""
    engine, api, gw, sent, asked = bot(folder, monkeypatch)
    for words in ("LinkedIn'dan olingan rezyume, ko'rib baho ber", "Bu odamning LinkedIn sahifasi", "резюме с LinkedIn, оцени"):
        assert gw._poster(str(OWNER), words, None, {"name": "Otabek"}, False) is None, words
    dm(gw, message(caption="LinkedIn'dan olingan rezyume, ko'rib baho ber", **DOC))
    (text, agent), = asked
    assert agent != SMM and kept(folder) == [] and "publish_post" not in text


def test_linkedin_has_no_button_the_person_says_it(folder, monkeypatch):  # noqa: F811
    """The owner, 2026-12-01: «LinkedIn'ga joylash bu tugma kerak emas … user aytadi manashuni linkedingga joylagin deb»."""
    engine, api, gw, sent, asked = bot(folder, monkeypatch)
    dm(gw, message(**VIDEO), 1)
    assert not [t for t, d in buttons(sent) if "inkedIn" in t or "linkedin" in d] and asked == []
    [name] = kept(folder, "video/inbox")                                                    # the studio's inbox, as before
    dm(gw, message("manashuni linkedingga joylagin", n=10), 2)
    (text, agent), = asked
    assert agent == SMM and text.startswith("manashuni linkedingga joylagin") and name in text and "video tools" not in text
    assert engine.connector_tools["professional_network"].module._sent(name).is_file()      # … read there too


def test_who_posts_on_linkedin_only_where_it_is_connected_for_real(folder, monkeypatch):  # noqa: F811
    engine, api, gw, sent, asked = bot(folder, monkeypatch)
    assert api.network_poster("main", None) == SMM and api.network_poster("main", {"marketing.ads"}) is None
    for org in (engine.org, api.org):
        org["connectors"]["professional_network"]["mode"] = "mock"
    assert api.network_poster("main", None) is None and gw._poster(str(OWNER), "LinkedIn'ga joyla", None, {"name": "X"}, False) is None


def test_words_then_the_photo_without_words(folder, monkeypatch):  # noqa: F811
    engine, api, gw, sent, asked = bot(folder, monkeypatch, served=JPEG)
    monkeypatch.setattr(tg, "FILE_WAIT", 0)
    dm(gw, message("LinkedIn'ga post qo'yaman, hozir rasm beraman"), 1)
    dm(gw, message(n=10, **PHOTO), 2)
    text, agent = asked[-1]
    [name] = kept(folder)
    assert agent == SMM and text.startswith("LinkedIn'ga post qo'yaman") and name in text


def test_a_file_then_words_later(folder, monkeypatch):  # noqa: F811
    engine, api, gw, sent, asked = bot(folder, monkeypatch, served=JPEG)
    dm(gw, message(**PHOTO), 1)
    dm(gw, message("Shuni LinkedIn'ga joyla, faqat kontaktlar", n=10), 2)
    (text, agent), = asked
    assert agent == SMM and kept(folder, "video/inbox")[0] in text


def test_an_album_goes_as_one_post(folder, monkeypatch):  # noqa: F811
    engine, api, gw, sent, asked = bot(folder, monkeypatch, served=JPEG)
    monkeypatch.setattr(tg, "ALBUM_SECONDS", 0)
    parts = [message(n=10 + i, media_group_id="A", **({"caption": "LinkedIn'ga joyla"} if i == 0 else {}), **PHOTO) for i in range(3)]
    gw.handle_updates([{"update_id": i + 1, "message": p} for i, p in enumerate(parts)], wait=True)
    names = kept(folder) + kept(folder, "video/inbox")
    assert asked[0][1] == SMM and names and all(n in asked[0][0] for n in kept(folder))


def test_a_company_with_linkedin_alone_takes_a_photo_and_a_video_for_it(folder, monkeypatch):  # noqa: F811
    engine, api, gw, sent, asked = bot(folder, monkeypatch, studio="mock", ads="mock", social="mock", served=JPEG)
    assert api.video_takers("main", None) == {"video": SMM}                                  # a photo without such words stays a paper
    dm(gw, message(caption="LinkedIn'ga joyla", **PHOTO))
    assert asked[0][1] == SMM and kept(folder)[0] in asked[0][0]


def test_who_takes_a_file_for_ads_and_instagram_is_as_before(folder, monkeypatch):  # noqa: F811
    engine, api, gw, sent, asked = bot(folder, monkeypatch, studio="mock")
    assert api.video_takers("main", None) == {"video": "marketing.ads"}
    assert api.sent_work("marketing.ads") == ["ad", "instagram"] and api.sent_work(SMM) == ["linkedin"]
    dm(gw, message(caption="Shu videodan reklama qil", **VIDEO))
    text, agent = asked[0]
    assert agent == "marketing.head" and "marketing.ads" in text and "create_campaign takes the file" in text
    assert "marketing.smm" in text and "connected LinkedIn profile" in text                  # … and who does LinkedIn


# ------------------------------------------------------------------ documents

def test_a_document_with_words_for_linkedin_is_kept_read_and_goes_to_whoever_posts(folder, monkeypatch):  # noqa: F811
    engine, api, gw, sent, asked = bot(folder, monkeypatch, served=PDF)
    dm(gw, message(caption="Shu PDFni LinkedIn'ga joyla, hammaga ochiq", **DOC))
    [name] = kept(folder)
    (text, agent), = asked
    assert agent == SMM and name.endswith("-document.pdf") and name in text
    assert 'its own name: "Uch qadam (2026).pdf"' in text and "Uch qadam: tanlang, yozing, tekshiring" in text   # … its words too
    assert engine.connector_tools["professional_network"].module._sent(name).read_bytes() == PDF
    assert api.SENT_PATTERN.fullmatch(name)                                                  # gone after SENT_DAYS
    dm(gw, message("Ha, joyla", n=11), 2)
    assert asked[-1][1] == SMM                                                               # the chat stays with it


@pytest.mark.parametrize("words", ["manashuni linkedingga joylagin", "Shuni LinkedIn'ga joyla", "linkedinga joyla", "mana shu PDFni linkdinga qo'y",
                                   "выложи это в линкедин"])
def test_a_document_sent_first_and_then_asked_for_linkedin(folder, monkeypatch, words):  # noqa: F811
    engine, api, gw, sent, asked = bot(folder, monkeypatch, served=PDF)
    dm(gw, message(**DOC), 1)
    assert asked == [] and kept(folder) == []                                                # nothing is done with it yet
    dm(gw, message(words, n=10), 2)
    text, agent = asked[-1]
    [name] = kept(folder)
    assert agent == SMM and text.startswith(words) and name in text and "Uch qadam" in text
    dm(gw, message("Ha, LinkedIn'ga hammaga ochiq joyla", n=11), 3)                          # an answer, not a second document
    assert asked[-1][1] == SMM and kept(folder) == [name] and "publish_post" not in asked[-1][0]


def test_a_reply_to_the_document_names_it_however_old(folder, monkeypatch):  # noqa: F811
    engine, api, gw, sent, asked = bot(folder, monkeypatch, served=PDF)
    quoted = {**message(n=3, **DOC)}
    dm(gw, message("LinkedIn'ga joyla", n=10, reply_to_message=quoted))
    assert asked[-1][1] == SMM and kept(folder)[0] in asked[-1][0]


def test_words_then_the_document_without_words(folder, monkeypatch):  # noqa: F811
    engine, api, gw, sent, asked = bot(folder, monkeypatch, served=PDF)
    monkeypatch.setattr(tg, "FILE_WAIT", 0)
    dm(gw, message("Hozir PDF tashlayman, LinkedIn'ga joyla"), 1)
    dm(gw, message(n=10, **DOC), 2)
    text, agent = asked[-1]
    assert agent == SMM and text.startswith("Hozir PDF tashlayman") and kept(folder)[0] in text


def test_an_old_document_or_one_before_a_newer_photo_is_not_taken_by_itself(folder, monkeypatch):  # noqa: F811
    engine, api, gw, sent, asked = bot(folder, monkeypatch, served=PDF)
    chat = str(OWNER)
    gw._papers[chat] = {"file_id": "d", "name": "a.pdf", "size": 9, "at": time.time() - tg.PAPER_SECONDS - 1}
    assert gw._paper_before(chat, message(), "shuni LinkedIn'ga joyla") is None
    gw._papers[chat]["at"] = time.time() - 60
    assert gw._paper_before(chat, message(), "shuni LinkedIn'ga joyla") == {"file_id": "d", "name": "a.pdf", "size": 9}
    for words in ("LinkedIn'ga sotuv haqida yangilik joyla", "LinkedIn'ga bugungi yangiliklarimizni chiroyli qilib yozib joyla"):
        assert gw._paper_before(chat, message(), words) is None                              # it speaks of no file
    gw._files[chat] = [{"kind": "photo", "name": "x.jpg", "at": time.time()}]
    assert gw._paper_before(chat, message(), "shuni LinkedIn'ga joyla") is None


def test_a_document_that_cannot_be_read_here_still_goes_with_its_name(folder, monkeypatch):  # noqa: F811
    engine, api, gw, sent, asked = bot(folder, monkeypatch, served=b"PK\x03\x04" + b"x" * 50)

    dm(gw, message(caption="LinkedIn'ga joyla", document={"file_id": "d", "file_name": "slayd.pptx", "file_size": 60}))
    (text, agent), = asked
    assert agent == SMM and kept(folder)[0].endswith("-document.pptx") and "could not be read here" in text


def test_a_file_that_is_not_the_document_its_name_says_or_is_too_big_is_refused_in_words(folder, monkeypatch):  # noqa: F811
    engine, api, gw, sent, asked = bot(folder, monkeypatch, served=b"<html>")
    dm(gw, message(caption="LinkedIn'ga joyla", **DOC))
    assert asked == [] and kept(folder) == [] and "olib bo'lmadi" in said(sent)
    big = {"document": {**DOC["document"], "file_size": 30 * 2 ** 20}}
    dm(gw, message(caption="LinkedIn'ga joyla", n=10, **big), 2)
    assert asked == [] and kept(folder) == [] and "30 MB" in said(sent)


def test_someone_who_may_not_ask_the_poster_keeps_the_usual_way(folder, monkeypatch):  # noqa: F811
    engine, api, gw, sent, asked = bot(folder, monkeypatch, served=PDF)
    assert gw._poster(str(OWNER), "LinkedIn'ga joyla", {"hr.head"}, {"name": "X"}, True) is None
    assert gw._poster(str(OWNER), "LinkedIn'ga joyla", None, None, True) is None              # nobody known
    if os.name == "posix":
        dm(gw, message(caption="LinkedIn'ga joyla", **DOC))
        assert os.stat(folder / "videos" / kept(folder)[0]).st_mode & 0o777 == 0o600
