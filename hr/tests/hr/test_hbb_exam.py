"""The H.B.B exam (tests/hr/hbb_exam.yaml) without a model: every case marked `find` is found by hr_find from the
person's own words alone, and every case marked `focus` has the «Hozirgi suhbat» line naming the right record before
its last message. What a model does with them is hbb_exam.py's part, on a local stand."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

import pytest
import yaml

from tests.hr.test_hr_find import OWNER, FakeApp

EXAM = yaml.safe_load((Path(__file__).with_name("hbb_exam.yaml")).read_text(encoding="utf-8"))
pytestmark = pytest.mark.django_db


def build_world(spec: Dict[str, Dict[str, Any]]) -> Dict[str, str]:
    """The exam's invented records, made here; {key: ref} (K-…, X-…, V-…, O-…)."""
    from datetime import date

    from django.utils import timezone

    from hrapp.apps.hr.core.models import EmployeeProfile, Office
    from hrapp.apps.hr.recruitment import services as rs
    from hrapp.apps.hr.recruitment.models import Candidate, Job, JobStatus
    from hrapp.apps.hr.recruitment.yollash import outreach
    from hrapp.apps.hr.recruitment.yollash_models import OutreachContact, OutreachMessage, OutreachStatus
    from hrapp.apps.staff.models import Employee
    rs.ensure_system_stages()
    refs: Dict[str, str] = {}
    jobs = {}
    for key, s in spec.items():
        if s["kind"] == "vacancy":
            jobs[key] = Job.objects.create(title=s["title"], status=JobStatus.ACTIVE)
            refs[key] = f"V-{jobs[key].id}"
        elif s["kind"] == "office":
            refs[key] = f"O-{Office.objects.create(name=s['name'], city='Toshkent').id}"
    for key, s in spec.items():
        if s["kind"] == "candidate":
            c = outreach._reserve_card(origin="TELEGRAM", ref=f"tg:exam:{key}", url="", first_name=s["first"],
                                       headline="", username=s.get("username", ""), phone=s.get("phone", ""))
            Candidate.objects.filter(id=c.id).update(last_name=s["last"], job=jobs.get(s.get("vacancy")))
            if s.get("sent"):
                contact = OutreachContact.objects.create(key=f"k-{key}", candidate=c, first_sent_at=timezone.now())
                OutreachMessage.objects.create(candidate=c, contact=contact, text="Salom!", status=OutreachStatus.SENT,
                                               sent_at=timezone.now())
            refs[key] = f"K-{c.id}"
        elif s["kind"] == "employee":
            e = Employee.objects.create(full_name=f"{s['first']} {s['last']}", position=s.get("position", ""), status="active")
            p = EmployeeProfile.objects.create(employee=e, first_name=s["first"], last_name=s["last"], hired_at=date(2025, 1, 1))
            refs[key] = f"X-{p.id}"
    return refs


def said(text: str, refs: Dict[str, str]) -> str:
    """«K-{jasur}» in a case = that record's real number."""
    for key, ref in refs.items():
        text = text.replace(f"K-{{{key}}}", ref)
    return text


CASES = EXAM["cases"]


def test_the_exam_is_40_to_60_real_phrases_with_an_expectation_each():
    assert 40 <= len(CASES) <= 60 and len({c["id"] for c in CASES}) == len(CASES)
    for c in CASES:
        assert c["say"] and c["expect"]["agent"] == "hr.head", c["id"]
        assert c["expect"].get("entity") in (None, *EXAM["world"]), c["id"]


@pytest.mark.parametrize("case", [c for c in CASES if c["expect"].get("find")], ids=lambda c: f"case{c['id']}")
def test_hr_find_alone_finds_whom_the_message_is_about(case):
    refs = build_world(EXAM["world"])
    out = FakeApp(OWNER).tools["hr_find"](what=said(case["say"][-1], refs))
    want = refs[case["expect"]["entity"]]
    got = [c["ref"] for c in out.get("cards") or []]
    assert want in got, (case["say"][-1], out.get("by"), got)
    assert len(got) <= 3, (case["say"][-1], got)                      # a short list, never the whole base


@pytest.mark.parametrize("case", [c for c in CASES if c["expect"].get("focus")], ids=lambda c: f"case{c['id']}")
def test_the_line_before_a_short_follow_up_names_the_right_record(case):
    refs = build_world(EXAM["world"])
    app = FakeApp(OWNER)
    for text in case["say"][:-1]:
        app.tools["hr_find"](what=said(text, refs))
    line = app.focus_line() or ""
    assert line.startswith(f"Hozirgi suhbat: {refs[case['expect']['entity']]} "), (case["say"], line)
