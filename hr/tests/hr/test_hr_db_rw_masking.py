"""The platform's masking stays in front of the model while the owner gets real names (30.11: «Jasur Pulatov bilan
suhbat tugadimi?»): the real Engine, plan and hr-desk package over a Store of its own; the model writes its SQL from
what it sees (a placeholder), the tool runs it with the real name, the answer comes back real. Invented people."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OWNER = {"name": "Egasi", "telegram_id": 1001, "owner": True}


def _seed(store):
    """The rows on the Store's own database (the tool reads through its alias, like the runtime on a server)."""
    from django.utils import timezone

    from hrapp.apps.hr.recruitment.models import Candidate, Job, JobStatus, RecruitmentStage
    from hrapp.apps.hr.recruitment.yollash_models import InterviewSession
    with store.using() as db:
        stage = RecruitmentStage.objects.using(db).create(name="Applied", kind="CUSTOM")
        job = Job.objects.using(db).create(title="Sotuvchi", status=JobStatus.ACTIVE)
        c = Candidate.objects.using(db).create(job=job, stage=stage, first_name="Jasur", last_name="Pulatov",
                                              phone="+998 93 777 88 99", applied_at=timezone.now().date())
        InterviewSession.objects.using(db).create(candidate=c, job=job, started_at=timezone.now(), status="DONE",
                                                  finished_at=timezone.now())


class NameAwareLLM:
    """A model that writes its SQL from what it SEES: the asked name as a placeholder when masked."""

    def __init__(self):
        self.calls = []

    def complete(self, model, tier, system, messages, tools, web=False):
        import re

        from hrapp.runtime.llm import LLMReply
        self.calls.append({"system": system, "messages": json.loads(json.dumps(messages, default=str))})
        if len(self.calls) == 1:
            last = messages[-1]["content"]
            asked = last if isinstance(last, str) else json.dumps(last, ensure_ascii=False)
            ph = re.findall(r"\[[A-Z]+_\d+\]", asked)
            who = "Jasur Pulatov" if "Jasur Pulatov" in asked else (" ".join(ph) if ph else "?")
            self.question_seen = asked
            sql = ("select c.first_name, c.last_name, c.phone, s.status from hr_candidate c join hr_interview_session s "
                   f"on s.candidate_id = c.id where c.first_name || ' ' || c.last_name ilike '{who}'")
            return LLMReply([{"type": "tool_use", "id": "q1", "name": "hr-desk__hr_db_query", "input": {"sql": sql}}],
                            "tool_use", {"input_tokens": 10, "output_tokens": 5}, model)
        seen = json.dumps(messages[-1], ensure_ascii=False)
        first = re.search(r'first_name\\?": \\?"([^"\\]+)', seen)
        last = re.search(r'last_name\\?": \\?"([^"\\]+)', seen)
        status = "DONE" if "DONE" in seen else "?"
        who = f"{first.group(1) if first else '?'} {last.group(1) if last else '?'}"
        return LLMReply([{"type": "text", "text": f"Ha, {who} bilan suhbat tugagan ({status})"}], "end_turn",
                        {"input_tokens": 10, "output_tokens": 5}, model)


def test_the_model_sees_placeholders_the_owner_gets_real_names():
    from hrapp.bundle import client_org
    from hrapp.catalog import load_catalog
    from hrapp.onboard import finalize
    from hrapp.resolver import resolve
    from hrapp.runtime.engine import Engine
    from hrapp.runtime.packages import search_path
    from hrapp.runtime.store import Store
    from hrapp.schema import CompanyConfig
    cat = load_catalog(ROOT / "marketplace")
    cfg, _, _ = finalize({"company": {"name": "Demo Kompyuter", "industry_pack": "distribution", "language": "uz"}}, cat)
    cfg["departments"] = {**(cfg.get("departments") or {}), "hr": True}
    cfg["packages"] = {"hr-desk": True}
    cfg["people"] = [OWNER]
    cfg["backup"] = {"enabled": False}
    plan = resolve(cat, CompanyConfig(**cfg))
    assert plan.ok, plan.errors
    org = json.loads(json.dumps(client_org(plan), default=str))
    store = Store()
    _seed(store)
    engine = Engine(org, NameAwareLLM(), store, packages_path=search_path())
    assert "hr-desk:hr_db_write" in engine.agents["hr.recruiter"]["tools"]
    with engine.asking(OWNER):
        turn = engine.run("hr.recruiter", "Jasur Pulatov bilan suhbat tugadimi?")
    second = json.dumps(engine.llm.calls[1]["messages"], ensure_ascii=False)
    assert "777 88 99" not in second                             # the phone never reached the model
    assert "DONE" in second                                      # the query ran with the real name
    assert "Jasur Pulatov" in turn.text and "[" not in turn.text and "DONE" in turn.text, turn.text
    result = json.dumps(engine.llm.calls[1]["messages"][-1], ensure_ascii=False)
    assert "Pulatov" not in result and "[PERSON_" in result     # the tool's rows: names as placeholders too
