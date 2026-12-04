"""Tanlov bosqichlari (03.12): a custom stage behaves by its role (screening / interview), never by its name — a renamed
stage keeps working, a stage merely named «Suhbat» does nothing by itself; a deleted stage's candidates step back to the
stage before it; a letter from «Xat shablonlari» goes in Telegram when the candidate talks to the company there, else
it is only written on the card (and says so)."""

from __future__ import annotations

from django.utils import timezone

from hrapp.apps.hr.recruitment.models import Candidate, CandidateEmail, RecruitmentStage, StageKind
from hrapp.apps.hr.recruitment.yollash import taklif
from hrapp.apps.hr.recruitment.yollash.bot import CandidateBot
from hrapp.apps.hr.recruitment.yollash_models import CandidateCard, Origin

from test_recruitment import _fresh_throttle, editor, get, new_candidate, new_job, post, stage_ids  # noqa: F401 (fixtures)

import pytest

pytestmark = pytest.mark.django_db


def test_the_role_stays_after_a_rename_and_only_known_roles_are_taken(editor):
    made = post(editor, "stages/create", {"name": "Suhbat", "role": "interview"}).json()
    assert made["role"] == "interview"
    renamed = post(editor, f"stages/{made['id']}/rename", {"name": "Uchrashuv"}).json()
    assert renamed["name"] == "Uchrashuv" and renamed["role"] == "interview"                 # the name is free
    assert post(editor, f"stages/{made['id']}/rename", {"name": "Uchrashuv", "role": "boss"}).status_code == 400
    assert post(editor, "stages/create", {"name": "X", "role": "hired"}).status_code == 400
    manual = post(editor, f"stages/{made['id']}/rename", {"name": "Uchrashuv", "role": ""}).json()
    assert manual["role"] == ""
    assert {s["key"]: s["role"] for s in get(editor, "stages").json()["items"]}["st-hired"] == ""


def test_the_interview_stage_is_found_by_its_role_whatever_its_name(editor):
    job = new_job(editor)
    named = post(editor, "stages/create", {"name": "Suhbat"}).json()                         # a name only: manual
    real = post(editor, "stages/create", {"name": "Suhbat", "role": "interview"}).json()
    post(editor, f"stages/{real['id']}/rename", {"name": "Rahbar bilan uchrashuv"})
    cand = Candidate.objects.select_related("job", "stage").get(id=new_candidate(editor, job)["id"])
    assert taklif._interview_stage(cand).id == real["id"]
    assert taklif._interview_stage(cand).id != named["id"]
    post(editor, f"stages/{real['id']}/rename", {"name": "Rahbar bilan uchrashuv", "role": ""})
    assert taklif._interview_stage(cand) is None                                            # no role → nothing moves


def test_a_scored_candidate_goes_to_the_screening_stage_once(editor):
    job = new_job(editor)
    screening = post(editor, "stages/create", {"name": "Saralash", "role": "screening"}).json()
    cand = Candidate.objects.select_related("job", "stage").get(id=new_candidate(editor, job)["id"])
    assert taklif.to_screening(cand).id == screening["id"]
    cand.refresh_from_db()
    assert cand.stage_id == screening["id"]
    assert taklif.to_screening(Candidate.objects.select_related("job", "stage").get(id=cand.id)) is None  # past Ariza


def test_without_a_screening_stage_the_candidate_stays_in_ariza(editor):
    job = new_job(editor)
    cand = Candidate.objects.select_related("job", "stage").get(id=new_candidate(editor, job)["id"])
    assert taklif.to_screening(cand) is None and cand.stage.kind == StageKind.APPLIED


def test_a_deleted_stage_sends_its_candidates_to_the_stage_before_it(editor):
    job = new_job(editor)
    first = post(editor, "stages/create", {"name": "Saralash"}).json()
    second = post(editor, "stages/create", {"name": "Test topshiriq"}).json()
    cand = new_candidate(editor, job)
    post(editor, f"candidates/{cand['id']}/move", {"toStageId": second["id"]})
    assert post(editor, f"stages/{second['id']}/delete").json() == {"ok": True}
    assert get(editor, f"candidates/{cand['id']}").json()["stageId"] == first["id"]
    post(editor, f"candidates/{cand['id']}/move", {"toStageId": first["id"]})
    post(editor, f"stages/{first['id']}/delete")
    assert get(editor, f"candidates/{cand['id']}").json()["stageId"] == stage_ids()[StageKind.APPLIED]


class _Door:
    """The candidate bot's letter step alone: what it sends, to whom."""
    ORIGINS = CandidateBot.ORIGINS

    def __init__(self, fail: bool = False):
        self.sent, self.fail = [], fail

    def send(self, chat_id, text, markup=None):
        if self.fail:
            raise RuntimeError("Forbidden: bot was blocked by the user")
        self.sent.append((chat_id, text))

    def _note(self, uid, text):
        pass


def test_a_letter_goes_in_telegram_when_the_candidate_has_it_else_it_is_only_written(editor):
    job = new_job(editor)
    on_bot = new_candidate(editor, job, firstName="Botdagi")
    by_hand = new_candidate(editor, job, firstName="Qoʻlda", phone="+998900000002", email="b@example.uz")
    CandidateCard.objects.create(candidate_id=on_bot["id"], origin=Origin.BOT, telegram_user_id=555001)
    letter = {"templateId": None, "subject": "Taklif", "body": "<p>Salom!</p><p>Sizni <b>ishga</b> taklif qilamiz.</p>"}
    sent = post(editor, f"candidates/{on_bot['id']}/email", letter).json()
    assert sent["emails"][0]["delivery"] == "TELEGRAM_QUEUED"
    assert post(editor, f"candidates/{by_hand['id']}/email", letter).json()["emails"][0]["delivery"] == "RECORDED"
    door = _Door()
    assert CandidateBot._deliver_letters(door) == 1
    assert door.sent == [(555001, "Taklif\n\nSalom!\nSizni ishga taklif qilamiz.")]
    assert CandidateBot._deliver_letters(door) == 0                                          # once
    assert set(CandidateEmail.objects.values_list("delivery_status", flat=True)) == {"TELEGRAM_SENT", "RECORDED"}


def test_a_letter_the_candidate_blocked_is_marked_not_delivered(editor):
    job = new_job(editor)
    cand = new_candidate(editor, job)
    CandidateCard.objects.create(candidate_id=cand["id"], origin=Origin.TELEGRAM, telegram_user_id=555002,
                                 consent_at=timezone.now())
    post(editor, f"candidates/{cand['id']}/email", {"templateId": None, "subject": "Salom", "body": "Matn"})
    assert CandidateBot._deliver_letters(_Door(fail=True)) == 0                              # not this door's origin
    assert CandidateEmail.objects.get().delivery_status == "TELEGRAM_QUEUED"
    from hrapp.apps.hr.recruitment.yollash.recruiter import AccountRecruiter
    assert AccountRecruiter._deliver_letters(type("D", (_Door,), {"ORIGINS": AccountRecruiter.ORIGINS})(fail=True)) == 0
    assert CandidateEmail.objects.get().delivery_status == "TELEGRAM_FAILED"
    assert RecruitmentStage.objects.filter(kind=StageKind.APPLIED).exists()
