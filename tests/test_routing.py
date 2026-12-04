"""Routing (company.yaml llm.routing, docs/architecture.md → Routing): a question nobody named an agent for goes straight
to the agent whose work it is — one short model call picks it — instead of from the entry down the org tree. The pick
is only ever among the agents this person may ask (built in code), anything else falls back to the entry, and what the
router reads is masked like every other model call."""

from __future__ import annotations

import pytest

from agentco.runtime.api import FrontError
from agentco.runtime.conversations import ChatRef

from test_permissions import HR, OWNER, company


@pytest.fixture(autouse=True)
def routing_on(monkeypatch):
    monkeypatch.setenv("AGENTCO_ROUTING", "on")


def test_a_question_goes_straight_to_the_agent_whose_work_it_is(tmp_path):
    api, engine, _ = company(tmp_path, replies=("hr.recruiter", "OK"))
    aziz = api.person(telegram_id=HR)
    turn = api.ask("main", "yangi kassir uchun vakansiya kerak", person=aziz)
    assert turn.agent == "hr.recruiter" and turn.text == "OK"
    router = engine.llm.calls[0]
    listed = router["system"][0]["text"]
    assert "hr.recruiter" in listed and "taminot" not in listed and "marketing" not in listed   # only whom Aziz may ask
    assert router["tools"] == [] and len(engine.llm.calls) == 2                                 # one pick, one answer


def test_a_pick_outside_the_list_or_unclear_goes_to_the_entry(tmp_path):
    api, engine, _ = company(tmp_path, replies=("taminot.head", "OK", "hmm, not sure", "OK"))
    aziz = api.person(telegram_id=HR)
    assert api.ask("main", "kofe narxi qancha?", person=aziz).agent == "hr.head"     # a model's word opens nothing
    assert api.ask("main", "salom", person=aziz).agent == "hr.head"


def test_a_named_agent_and_the_tree_setting_skip_the_router(tmp_path):
    api, engine, _ = company(tmp_path, replies=("OK",))
    aziz = api.person(telegram_id=HR)
    assert api.ask("main", "salom", person=aziz, agent="hr.recruiter").agent == "hr.recruiter"
    assert len(engine.llm.calls) == 1
    api.org.setdefault("llm", {})["routing"] = "tree"
    assert api.ask("main", "vakansiya", person=aziz).agent == "hr.head" and len(engine.llm.calls) == 2
    with pytest.raises(FrontError):
        api.ask("main", "salom", person=aziz, agent="taminot.head")                    # the old limits stay


def test_a_follow_up_is_offered_to_the_agent_that_answered_last(tmp_path):
    api, engine, _ = company(tmp_path, replies=("hr.recruiter", "OK"))
    owner = api.person(telegram_id=OWNER)
    chat = ChatRef("main", str(OWNER), "private")
    api.ask("main", "vakansiyalar qanday ketyapti?", person=owner, chat=chat)
    api.ask("main", "o'tgan haftachi?", person=owner, chat=chat)
    hint = engine.llm.calls[2]["system"][0]["text"]
    assert "previous message in this chat went to hr.recruiter" in hint


def test_what_the_router_reads_is_masked(tmp_path):
    api, engine, _ = company(tmp_path, replies=("hr.recruiter", "OK"))
    api.ask("main", "Nomzod telefoni +998 90 123 45 67, chaqiring", person=api.person(telegram_id=HR))
    assert "123 45 67" not in str(engine.llm.calls[0]["messages"])
