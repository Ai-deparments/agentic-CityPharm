"""01.12: the conversation is on the card for every origin. The company account (recruiter.py: AccountRecruiter is the
same CandidateBot) keeps its conversation on the same hr_bot_chat row as the bot; a TELEGRAM card showed none."""

from __future__ import annotations

import pytest

from hrapp.apps.hr.recruitment.models import Candidate
from hrapp.apps.hr.recruitment.yollash import cards, dialog, records
from hrapp.apps.hr.recruitment.yollash_models import BotChat, CandidateCard, Origin

pytestmark = pytest.mark.django_db


def _card(uid, origin):
    from hrapp.apps.hr.recruitment.services import today
    cand = Candidate.objects.create(first_name="Nomzod", last_name="", applied_at=today(), stage=records.applied_stage())
    CandidateCard.objects.create(candidate=cand, origin=origin, telegram_user_id=uid, external_ref=f"dm:{uid}")
    return cand


def test_a_telegram_candidates_conversation_with_the_account_is_on_the_card():
    cand = _card(8801, Origin.TELEGRAM)
    assert cards.card_detail(cand.id)["dialog"] == []                   # nothing said yet
    talk = [dialog.turn(dialog.BOT, "Assalomu alaykum! Vakansiya boʻyicha yozyapman."),
            dialog.turn(dialog.PERSON, "Ha, qiziq", heard="2026-12-01T10:00:00+05:00", hr=True)]
    BotChat.objects.create(telegram_user_id=8801, chat_id=8801, consent_at=records.now(), data={"talk": talk})
    rows = cards.card_detail(cand.id)["dialog"]
    assert [(r["by"], r["text"], r["channel"], r["forHr"]) for r in rows] == [
        ("bot", "Assalomu alaykum! Vakansiya boʻyicha yozyapman.", "ACCOUNT", False), ("person", "Ha, qiziq", "ACCOUNT", True)]
    assert all(r["at"] for r in rows)


def test_a_bot_card_keeps_its_channel_and_a_chat_is_found_by_the_card_it_made():
    cand = _card(8802, Origin.BOT)
    BotChat.objects.create(telegram_user_id=8802, chat_id=8802, consent_at=records.now(),
                           data={"talk": [dialog.turn(dialog.PERSON, "Salom")]})
    assert [r["channel"] for r in cards.card_detail(cand.id)["dialog"]] == ["BOT"]
    other = _card(8803, Origin.TELEGRAM)
    CandidateCard.objects.filter(candidate=other).update(telegram_user_id=None)        # only a username was known
    BotChat.objects.create(telegram_user_id=8804, chat_id=8804, consent_at=records.now(), candidate=other,
                           data={"talk": [dialog.turn(dialog.PERSON, "Assalomu alaykum")]})
    assert [r["text"] for r in cards.card_detail(other.id)["dialog"]] == ["Assalomu alaykum"]
