"""Recruitment business logic (views stay thin). Every function takes the HrCaller and raises HrError for the client.

Rules (DOMAIN_MODEL.md → Recruitment state machines):
- Job status: ACTIVE ⇄ UNACTIVE, ACTIVE/UNACTIVE → CLOSED, CLOSED → ACTIVE (reopen). Candidates join ACTIVE jobs only.
- Stages: system stages (APPLIED, OFFERED, HIRED, REJECTED) are locked: never renamed, moved or removed. A new custom
  stage is placed before OFFERED and appended to every job's pipeline at that position.
- `transition()`: a candidate moves only to a stage in its job's pipeline; HIRED is terminal (nothing moves out of it);
  a move to REJECTED keeps the reason; every move writes a STAGE_MOVED activity. Reaching HIRED only RECORDS the event:
  the employee DRAFT is created by the employees module later (the hired candidate's id is on the activity).
- Reads: `hr.recruitment.view` sees everything; a hiring-team member without it sees the jobs they are on and their
  candidates (object rule), nothing else.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, List, Optional

from django.db import transaction
from django.db.models import Count, Q, QuerySet
from django.utils import timezone

from hrapp.apps.hr import files as hr_files
from hrapp.apps.hr.access import HrCaller, HrError
from hrapp.apps.hr.core.models import EmployeeProfile, EmploymentType
from hrapp.runtime.clock import company_now

from .models import (ActivityKind, Candidate, CandidateActivity, CandidateComment, CandidateEmail, CandidateEvaluation,
                     CandidateFile, CandidateTag, EmailTemplate, FileKind, Job, JobHiringTeamMember, JobStage, JobStatus,
                     Rating, RecruitmentStage, RecruitmentTag, StageKind, StageRole, TagKind)

TINTS = ["green", "blue", "violet", "orange", "teal", "yellow"]
MAX_TEXT = 20000


def now() -> datetime:
    """An instant for a timestamptz column (aware). The company's DAY is `today()`: its own clock, never UTC's."""
    return timezone.now()


def today() -> date:
    return company_now().date()


def not_found() -> HrError:
    return HrError("not found", "not_found", 404)


# ------------------------------------------------------------------ lookups (ids are numbers; seed aliases accepted)

def _pk(model, value: Any, *, required: bool = True):
    if value in (None, "", 0):
        if required:
            raise not_found()
        return None
    try:
        row = model.objects.filter(id=int(value)).first()
    except (TypeError, ValueError):
        row = model.objects.filter(legacy_id=str(value)).first() if hasattr(model, "legacy_id") else None
    if row is None:
        if required:
            raise not_found()
        return None
    return row


def _text(body: dict, key: str, *, required: bool = False, default: str = "", limit: int = 400) -> str:
    value = body.get(key, default)
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise HrError("bad value", "validation", 400, {key: "text expected"})
    value = value.strip() if limit <= 400 else value
    if required and not value.strip():
        raise HrError("required", "validation", 400, {key: "required"})
    if len(value) > limit:
        raise HrError("too long", "validation", 400, {key: f"at most {limit} characters"})
    return value


def _date(body: dict, key: str) -> Optional[date]:
    value = body.get(key)
    if value in (None, ""):
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        raise HrError("bad date", "validation", 400, {key: "YYYY-MM-DD"}) from None


def _employment_type(value: Any) -> str:
    text = str(value or "FULLTIME").upper()
    if text not in EmploymentType.values:
        raise HrError("bad employment type", "validation", 400, {"employmentType": "Fulltime | Parttime | Contractor"})
    return text


def tint_for(name: str) -> str:
    return TINTS[len(name) % len(TINTS)]


# ------------------------------------------------------------------ scope

def visible_jobs(caller: HrCaller, can_view: bool) -> QuerySet:
    """Every job for `hr.recruitment.view`; otherwise the jobs whose hiring team the caller is on."""
    if can_view or caller.is_operator:
        return Job.objects.all()
    if caller.employee is None:
        return Job.objects.none()
    return Job.objects.filter(team_links__employee_id=caller.employee.id).distinct()


def visible_candidates(caller: HrCaller, can_view: bool) -> QuerySet:
    """The candidates of the visible jobs; the reserve (no vacancy yet: yollash) only with `hr.recruitment.view`."""
    if can_view or caller.is_operator:
        return Candidate.objects.filter(Q(job__in=visible_jobs(caller, can_view)) | Q(job__isnull=True))
    return Candidate.objects.filter(job__in=visible_jobs(caller, can_view))


# ------------------------------------------------------------------ serialisers (camelCase, the UI's shapes)

def _iso(value) -> Optional[str]:
    return value.isoformat() if value is not None else None


class Keys:
    """The key the UI knows a row by: its seed alias (`legacy_id`, e.g. `st-rejected`, `emp-001`) when it has one, else
    its id as text. Every answer carries numeric ids (`id`, `jobId`, …) AND these keys (`key`, `jobKey`, …); every
    address and body accepts either (`_pk`). One small query per table per answer."""

    def __init__(self) -> None:
        self._maps: dict = {}

    def of(self, model, pk) -> Optional[str]:
        if pk is None:
            return None
        found = self._maps.get(model)
        if found is None:
            found = self._maps[model] = {i: (legacy or str(i)) for i, legacy in model.objects.values_list("id", "legacy_id")}
        return found.get(pk) or str(pk)


def _own(row) -> str:
    return row.legacy_id or str(row.id)


def stage_out(stage: RecruitmentStage) -> dict:
    return {"id": stage.id, "legacyId": stage.legacy_id, "key": _own(stage), "name": stage.name, "kind": stage.kind,
            "role": stage.role or "", "locked": stage.locked, "order": stage.sort_order}


def _role(body: dict, default: str = "") -> str:
    """A custom stage's behaviour (StageRole): "" (manual), screening, interview — by this code, never by its name."""
    role = str(body.get("role", default) or "")
    if role not in StageRole.values:
        raise HrError("unknown stage role", "validation", 400)
    return role


def stage_with_role(role: str) -> Optional[RecruitmentStage]:
    """The first custom stage with this role (the pipeline's order), or None."""
    return RecruitmentStage.objects.filter(kind=StageKind.CUSTOM, role=role).order_by("sort_order", "id").first()


def job_out(job: Job, *, team_ids: Optional[list] = None, stage_ids: Optional[list] = None, keys: Optional[Keys] = None) -> dict:
    keys = keys or Keys()
    if team_ids is None:
        team_ids = list(job.team_links.order_by("id").values_list("employee_id", flat=True))   # the first meets candidates
    if stage_ids is None:
        stage_ids = list(job.stage_links.order_by("sort_order", "id").values_list("stage_id", flat=True))
    return {
        "id": job.id, "legacyId": job.legacy_id, "key": _own(job), "title": job.title, "department": job.department,
        "office": job.office, "employmentType": EmploymentType(job.employment_type).label, "quantity": job.quantity,
        "closingDate": _iso(job.closing_date), "description": job.description, "status": job.status,
        "createdAt": _iso(job.created_at), "hiringTeamIds": team_ids, "stageIds": stage_ids,
        "hiringTeamKeys": [keys.of(EmployeeProfile, i) for i in team_ids],
        "stageKeys": [keys.of(RecruitmentStage, i) for i in stage_ids],
    }


def _preview(c: Candidate) -> dict:
    return {"id": c.id, "key": _own(c), "firstName": c.first_name, "lastName": c.last_name, "avatarTint": c.avatar_tint}


def candidate_out(c: Candidate, *, deep: bool = True, keys: Optional[Keys] = None) -> dict:
    keys = keys or Keys()
    rows = list(c.files.all())
    files = {f.kind: f.name for f in rows}
    kept = {f.kind for f in rows if f.stored_name}
    tag_ids = [t.tag_id for t in c.tag_links.all()]
    out = {
        "id": c.id, "legacyId": c.legacy_id, "key": _own(c), "firstName": c.first_name, "lastName": c.last_name,
        "email": c.email, "phone": c.phone, "jobId": c.job_id, "jobKey": keys.of(Job, c.job_id), "stageId": c.stage_id,
        "stageKey": keys.of(RecruitmentStage, c.stage_id), "cvName": files.get(FileKind.CV),
        "photoName": files.get(FileKind.PHOTO), "attachmentName": files.get(FileKind.ATTACHMENT),
        "cvKept": FileKind.CV in kept, "photoKept": FileKind.PHOTO in kept, "attachmentKept": FileKind.ATTACHMENT in kept,
        "coverLetter": c.cover_letter, "sourceId": c.source_id, "sourceKey": keys.of(RecruitmentTag, c.source_id),
        "tagIds": tag_ids, "tagKeys": [keys.of(RecruitmentTag, i) for i in tag_ids],
        "createdAt": _iso(c.applied_at), "avatarTint": c.avatar_tint, "rating": None, "evaluationNote": "",
        "rejectReason": c.reject_reason, "commentsCount": 0, "comments": [], "emails": [],
    }
    comments = list(c.comments.all())
    out["commentsCount"] = len(comments)
    latest = max(c.evaluations.all(), key=lambda e: (e.at, e.id), default=None)
    if latest is not None:
        out["rating"], out["evaluationNote"] = latest.rating, latest.note
    if deep:
        out["comments"] = [{"id": m.id, "key": _own(m), "authorId": m.author_id, "authorKey": keys.of(EmployeeProfile, m.author_id),
                            "body": m.body, "at": _iso(m.at)} for m in comments]
        out["emails"] = [{"id": e.id, "templateId": e.template_id, "templateKey": keys.of(EmailTemplate, e.template_id),
                          "subject": e.subject, "body": e.body, "sentById": e.sent_by_id, "delivery": e.delivery_status,
                          "sentByKey": keys.of(EmployeeProfile, e.sent_by_id), "at": _iso(e.at)} for e in c.emails.all()]
    return out


def activity_out(a: CandidateActivity, keys: Optional[Keys] = None) -> dict:
    keys = keys or Keys()
    return {"id": a.id, "key": _own(a), "candidateId": a.candidate_id, "candidateKey": keys.of(Candidate, a.candidate_id),
            "jobId": a.job_id, "jobKey": keys.of(Job, a.job_id), "actorId": a.actor_id,
            "actorKey": keys.of(EmployeeProfile, a.actor_id), "kind": a.kind,
            "fromStageId": a.from_stage_id, "fromStageKey": keys.of(RecruitmentStage, a.from_stage_id),
            "toStageId": a.to_stage_id, "toStageKey": keys.of(RecruitmentStage, a.to_stage_id),
            "reason": a.reason or None, "detail": a.detail or None, "at": _iso(a.at)}


def tag_out(tag: RecruitmentTag, count: int = 0) -> dict:
    return {"id": tag.id, "legacyId": tag.legacy_id, "key": _own(tag), "name": tag.name, "kind": tag.kind,
            "candidateCount": count}


def template_out(t: EmailTemplate, keys: Optional[Keys] = None) -> dict:
    keys = keys or Keys()
    return {"id": t.id, "legacyId": t.legacy_id, "key": _own(t), "name": t.name, "subject": t.subject, "stageId": t.stage_id,
            "stageKey": keys.of(RecruitmentStage, t.stage_id), "body": t.body, "lastModified": _iso(t.last_modified),
            "locked": t.locked}


def _candidates_qs(qs: QuerySet) -> QuerySet:
    return qs.select_related("job").prefetch_related("files", "tag_links", "comments", "evaluations", "emails")


# ------------------------------------------------------------------ stages

def ensure_system_stages() -> list[RecruitmentStage]:
    """The four locked stages exist once (seed and first use)."""
    wanted = [("st-applied", "Ariza", StageKind.APPLIED, 0), ("st-offered", "Taklif", StageKind.OFFERED, 100),
              ("st-hired", "Ishga olingan", StageKind.HIRED, 101), ("st-rejected", "Rad etilgan", StageKind.REJECTED, 102)]
    out = []
    for legacy, name, kind, order in wanted:
        row = RecruitmentStage.objects.filter(kind=kind).first()
        if row is None:
            row = RecruitmentStage.objects.create(legacy_id=legacy, name=name, kind=kind, sort_order=order)
        out.append(row)
    return out


def list_stages() -> list[dict]:
    return [stage_out(s) for s in RecruitmentStage.objects.order_by("sort_order", "id")]


def _normalise_stage_order() -> list[RecruitmentStage]:
    stages = list(RecruitmentStage.objects.order_by("sort_order", "id"))
    for index, stage in enumerate(stages):
        if stage.sort_order != index:
            stage.sort_order = index
            stage.save(update_fields=["sort_order"])
    return stages


@transaction.atomic
def create_stage(body: dict) -> dict:
    name = _text(body, "name", required=True, limit=40)
    role = _role(body)
    ensure_system_stages()
    offered = RecruitmentStage.objects.get(kind=StageKind.OFFERED)
    stage = RecruitmentStage.objects.create(name=name, kind=StageKind.CUSTOM, role=role, sort_order=offered.sort_order)
    offered.sort_order += 1
    offered.save(update_fields=["sort_order"])
    RecruitmentStage.objects.filter(kind__in=[StageKind.HIRED, StageKind.REJECTED]).update(sort_order=offered.sort_order + 1)
    _normalise_stage_order()
    for job in Job.objects.all():                              # every pipeline picks the new stage up at its position
        JobStage.objects.get_or_create(job=job, stage=stage, defaults={"sort_order": stage.sort_order})
        _resequence_job(job)
    return stage_out(stage)


def rename_stage(stage_id, body: dict) -> dict:
    stage = _pk(RecruitmentStage, stage_id)
    if stage.locked:
        raise HrError("a system stage keeps its name", "state", 409)
    stage.name = _text(body, "name", required=True, limit=40)
    stage.role = _role(body, stage.role)                    # the behaviour stays with the stage whatever its name
    stage.save(update_fields=["name", "role"])
    return stage_out(stage)


@transaction.atomic
def delete_stage(stage_id) -> None:
    stage = _pk(RecruitmentStage, stage_id)
    if stage.locked:
        raise HrError("a system stage cannot be removed", "state", 409)
    before = (RecruitmentStage.objects.filter(sort_order__lt=stage.sort_order).exclude(id=stage.id)
              .order_by("-sort_order", "-id").first() or RecruitmentStage.objects.get(kind=StageKind.APPLIED))
    Candidate.objects.filter(stage=stage).update(stage=before)      # its candidates step back to the stage before it
    stage.delete()
    _normalise_stage_order()
    for job in Job.objects.all():
        _resequence_job(job)


@transaction.atomic
def reorder_stages(body: dict) -> list[dict]:
    ids = body.get("orderedIds") or []
    stages = {s.id: s for s in RecruitmentStage.objects.all()}
    by_alias = {s.legacy_id: s for s in stages.values() if s.legacy_id}
    if not isinstance(ids, list):
        raise HrError("every stage once", "validation", 400, {"orderedIds": "every stage once"})
    try:
        ordered = [by_alias[i] if isinstance(i, str) and i in by_alias else stages[int(i)] for i in ids]   # an id or a seed alias
    except (KeyError, TypeError, ValueError):
        raise HrError("unknown stage", "validation", 400, {"orderedIds": "every stage once"}) from None
    if len(ordered) != len(stages) or len({s.id for s in ordered}) != len(ordered):
        raise HrError("every stage once", "validation", 400, {"orderedIds": "every stage once"})
    locked_before = [s.id for s in sorted(stages.values(), key=lambda s: (s.sort_order, s.id)) if s.locked]
    locked_after = [s.id for s in ordered if s.locked]
    if locked_before != locked_after or ordered[0].kind != StageKind.APPLIED or ordered[-1].kind != StageKind.REJECTED:
        raise HrError("system stages keep their place", "state", 409)
    for index, stage in enumerate(ordered):
        stage.sort_order = index
        stage.save(update_fields=["sort_order"])
    for job in Job.objects.all():
        _resequence_job(job)
    return list_stages()


def _resequence_job(job: Job) -> None:
    order = {s.id: s.sort_order for s in RecruitmentStage.objects.all()}
    for link in job.stage_links.all():
        wanted = order.get(link.stage_id, link.sort_order)
        if link.sort_order != wanted:
            link.sort_order = wanted
            link.save(update_fields=["sort_order"])


# ------------------------------------------------------------------ jobs

def list_jobs(caller: HrCaller, can_view: bool, params) -> list[dict]:
    qs = visible_jobs(caller, can_view).annotate(candidate_count=Count("candidates", distinct=True)).order_by("-created_at", "-id")
    q = (params.get("search") or "").strip()
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(department__icontains=q) | Q(office__icontains=q))
    status = (params.get("status") or "").upper()
    if status in JobStatus.values:
        qs = qs.filter(status=status)
    jobs = list(qs.prefetch_related("team_links", "stage_links"))
    previews: dict[int, list] = {}
    for c in Candidate.objects.filter(job__in=jobs).order_by("job_id", "applied_at", "id"):
        bucket = previews.setdefault(c.job_id, [])
        if len(bucket) < 3:
            bucket.append(_preview(c))
    out, keys = [], Keys()
    for job in jobs:
        row = job_out(job, team_ids=[l.employee_id for l in sorted(job.team_links.all(), key=lambda l: l.id)], keys=keys,
                      stage_ids=[l.stage_id for l in sorted(job.stage_links.all(), key=lambda l: (l.sort_order, l.id))])
        row["candidateCount"] = job.candidate_count
        row["preview"] = previews.get(job.id, [])
        out.append(row)
    return out


def get_job(caller: HrCaller, can_view: bool, job_id) -> dict:
    job = _pk(Job, job_id)
    if not visible_jobs(caller, can_view).filter(id=job.id).exists():
        raise not_found()
    return job_out(job)


def job_board(caller: HrCaller, can_view: bool, job_id) -> dict:
    """The kanban: the job, its ordered stages, and the candidates of each column."""
    job = _pk(Job, job_id)
    if not visible_jobs(caller, can_view).filter(id=job.id).exists():
        raise not_found()
    stages = [l.stage for l in job.stage_links.select_related("stage").order_by("sort_order", "id")]
    cands = list(_candidates_qs(job.candidates.all()).order_by("applied_at", "id"))
    keys = Keys()
    columns = [{"stage": stage_out(s), "candidates": [candidate_out(c, deep=False, keys=keys) for c in cands if c.stage_id == s.id]}
               for s in stages]
    return {"job": job_out(job, keys=keys), "columns": columns, "candidateCount": len(cands)}


def _job_fields(job: Job, body: dict, *, partial: bool) -> None:
    if not partial or "title" in body:
        job.title = _text(body, "title", required=True, limit=120)
        if len(job.title) < 2:
            raise HrError("title too short", "validation", 400, {"title": "at least 2 characters"})
    if not partial or "department" in body:
        job.department = _text(body, "department", limit=80)
    if not partial or "office" in body:
        job.office = _text(body, "office", limit=80)
    if not partial or "employmentType" in body:
        job.employment_type = _employment_type(body.get("employmentType"))
    if not partial or "quantity" in body:
        try:
            job.quantity = int(body.get("quantity", 1))
        except (TypeError, ValueError):
            raise HrError("bad quantity", "validation", 400, {"quantity": "a whole number"}) from None
        if job.quantity < 1:
            raise HrError("bad quantity", "validation", 400, {"quantity": "at least 1"})
    if not partial or "closingDate" in body:
        job.closing_date = _date(body, "closingDate")
    if not partial or "description" in body:
        job.description = _text(body, "description", limit=MAX_TEXT)


def _set_team(job: Job, ids) -> None:
    """The hiring team in the order HR chose it: its first member meets the candidates by default (yollash/taklif.py
    default_host, 01.12), so the new ones are added in the given order (a set used to shuffle them)."""
    order: List[int] = []
    for i in ids or []:
        pk = _pk(EmployeeProfile, i).id
        if pk not in order:
            order.append(pk)
    job.team_links.exclude(employee_id__in=order).delete()
    have = set(job.team_links.values_list("employee_id", flat=True))
    JobHiringTeamMember.objects.bulk_create([JobHiringTeamMember(job=job, employee_id=i) for i in order if i not in have])


def _set_stages(job: Job, ids) -> None:
    ensure_system_stages()
    stages = [_pk(RecruitmentStage, i) for i in (ids or [])] or list(RecruitmentStage.objects.order_by("sort_order", "id"))
    for kind in (StageKind.APPLIED, StageKind.OFFERED, StageKind.HIRED, StageKind.REJECTED):
        if not any(s.kind == kind for s in stages):
            stages.append(RecruitmentStage.objects.get(kind=kind))
    stages.sort(key=lambda s: (s.sort_order, s.id))
    job.stage_links.exclude(stage_id__in=[s.id for s in stages]).delete()
    for s in stages:
        JobStage.objects.update_or_create(job=job, stage=s, defaults={"sort_order": s.sort_order})


@transaction.atomic
def create_job(caller: HrCaller, body: dict) -> dict:
    job = Job(created_by_id=caller.user_id, status=JobStatus.ACTIVE)
    _job_fields(job, body, partial=False)
    job.save()
    _set_team(job, body.get("hiringTeamIds"))
    _set_stages(job, body.get("stageIds"))
    return job_out(job)


@transaction.atomic
def update_job(job_id, body: dict) -> dict:
    job = _pk(Job, job_id)
    _job_fields(job, body, partial=True)
    job.save()
    if "hiringTeamIds" in body:
        _set_team(job, body.get("hiringTeamIds"))
    if "stageIds" in body:
        _set_stages(job, body.get("stageIds"))
    return job_out(job)


JOB_TRANSITIONS = {
    JobStatus.ACTIVE: {JobStatus.UNACTIVE, JobStatus.CLOSED},
    JobStatus.UNACTIVE: {JobStatus.ACTIVE, JobStatus.CLOSED},
    JobStatus.CLOSED: {JobStatus.ACTIVE},
}


def set_job_status(job_id, body: dict) -> dict:
    job = _pk(Job, job_id)
    status = str(body.get("status") or "").upper()
    if status not in JobStatus.values:
        raise HrError("bad status", "validation", 400, {"status": "ACTIVE | UNACTIVE | CLOSED"})
    if status == job.status:
        return job_out(job)
    if status not in JOB_TRANSITIONS[job.status]:
        raise HrError(f"{job.status} → {status} is not allowed", "state", 409)
    job.status = status
    job.save(update_fields=["status", "updated_at"])
    return job_out(job)


def delete_job(job_id) -> None:
    """Only a vacancy nobody applied to goes: the candidates would cascade with it, hired ones too (28.11: one press
    wiped a whole vacancy's people on the stand). With candidates it is closed instead — they stay."""
    job = _pk(Job, job_id)
    count = job.candidates.count()
    if count:
        raise HrError(f"the vacancy has {count} candidates: close it instead", "has_candidates", 409, {"candidates": count})
    job.delete()                       # its links and activities cascade


# ------------------------------------------------------------------ candidates

def list_candidates(caller: HrCaller, can_view: bool, params) -> list[dict]:
    qs = visible_candidates(caller, can_view).filter(job__isnull=False)      # the reserve has its own page (yollash)
    if params.get("jobId"):
        qs = qs.filter(job=_pk(Job, params["jobId"]))
    if params.get("stageId"):
        qs = qs.filter(stage=_pk(RecruitmentStage, params["stageId"]))
    if params.get("office"):
        qs = qs.filter(job__office=params["office"])
    if params.get("from"):
        qs = qs.filter(applied_at__gte=params["from"][:10])
    if params.get("to"):
        qs = qs.filter(applied_at__lte=params["to"][:10])
    q = (params.get("search") or "").strip()
    if q:
        qs = qs.filter(Q(first_name__icontains=q) | Q(last_name__icontains=q) | Q(email__icontains=q) | Q(phone__icontains=q)
                       | Q(job__title__icontains=q))
    keys = Keys()
    return [candidate_out(c, deep=False, keys=keys) for c in _candidates_qs(qs).order_by("-applied_at", "-id")]


def get_candidate(caller: HrCaller, can_view: bool, candidate_id) -> dict:
    c = _pk(Candidate, candidate_id)
    if not visible_candidates(caller, can_view).filter(id=c.id).exists():
        raise not_found()
    return candidate_out(_candidates_qs(Candidate.objects.filter(id=c.id)).get())


def _log(c: Candidate, caller: HrCaller, kind: str, **fields) -> CandidateActivity:
    return CandidateActivity.objects.create(candidate=c, job_id=c.job_id, actor=caller.employee, kind=kind, at=now(), **fields)


def _set_file(c: Candidate, kind: str, name) -> None:
    """A file's name from the JSON doors: none → the row (and its bytes) go; another name → the bytes behind the old
    one are dropped (a name never points at another file's bytes); the same name → nothing changes."""
    row = c.files.filter(kind=kind).first()
    if name in (None, ""):
        if row is not None:
            stored = row.stored_name
            row.delete()
            hr_files.forget_later(stored, CandidateFile)
        return
    name = hr_files.safe_name(str(name), 200) or "fayl"
    if row is None:
        CandidateFile.objects.create(candidate=c, kind=kind, name=name)
    elif row.name != name:
        stored = row.stored_name
        row.name, row.stored_name, row.sha256, row.size, row.content_type = name, "", "", 0, ""
        row.save()
        hr_files.forget_later(stored, CandidateFile)


FILE_KINDS = {"cv": FileKind.CV, "photo": FileKind.PHOTO, "attachment": FileKind.ATTACHMENT}


def file_kind(value: Any) -> str:
    kind = FILE_KINDS.get(str(value or "").lower())
    if kind is None:
        raise not_found()
    return kind


def _visible(caller: HrCaller, can_view: bool, candidate_id) -> Candidate:
    """A candidate the caller may see, else 404 (a hiring-team member sees only their jobs' candidates)."""
    c = _pk(Candidate, candidate_id)
    if not visible_candidates(caller, can_view).filter(id=c.id).exists():
        raise not_found()
    return c


def store_file(caller: HrCaller, can_view: bool, candidate_id, kind: Any, uploaded) -> CandidateFile:
    """One real file for a candidate's CV, photo or attachment (multipart): checked and kept by hr/files.py, replacing
    the kind's earlier file. Out of scope: 404 before anything is read."""
    c = _visible(caller, can_view, candidate_id)
    kind = file_kind(kind)
    if uploaded is None:
        raise HrError("send the file as multipart field `file`", "validation", 400, {"file": "required"})
    name, mime, chunks, size, sha = hr_files.read_upload(uploaded)
    with transaction.atomic(using=hr_files.db_of(CandidateFile)):
        row = CandidateFile.objects.select_for_update().filter(candidate=c, kind=kind).first()
        old = row.stored_name if row is not None else ""
        if row is None:
            row = CandidateFile(candidate=c, kind=kind)
        row.name, row.content_type, row.size, row.sha256 = name[:200], mime, size, sha
        row.save()
        row.stored_name = f"cand-{c.id}-{kind.lower()}-{row.id}-{sha[:16]}"
        hr_files.keep(row.stored_name, chunks)
        row.save(update_fields=["stored_name"])
        if old and old != row.stored_name:
            hr_files.forget_later(old, CandidateFile)
    return row


def candidate_file(caller: HrCaller, can_view: bool, candidate_id, kind: Any):
    """(path, row) of a candidate's file for whoever may see the candidate; the rest — out of scope, no file, a name
    without bytes — is 404."""
    c = _visible(caller, can_view, candidate_id)
    row = c.files.filter(kind=file_kind(kind)).first()
    if row is None:
        raise not_found()
    return hr_files.path_of(row.stored_name), row


def _name_from_file(name: str) -> tuple[str, str]:
    """"Jane_Doe.pdf" → ("Jane", "Doe"); nothing usable → ("Yangi", "Nomzod")."""
    base = name.rsplit(".", 1)[0]
    for sep in "-_.":
        base = base.replace(sep, " ")
    parts = base.split()
    return (parts[0][:80] if parts else "Yangi"), (" ".join(parts[1:])[:80] or "Nomzod")


def create_from_cv(caller: HrCaller, job_id: Any, uploaded) -> dict:
    """The bulk CV upload, one file per request: the file is checked first, then a candidate is made on the job from
    its name ("Jane_Doe.pdf" → Jane Doe; e-mail and phone are never invented) with the CV's bytes kept."""
    if uploaded is None:
        raise HrError("send the file as multipart field `file`", "validation", 400, {"file": "required"})
    hr_files.check_upload(uploaded.name, getattr(uploaded, "content_type", ""), uploaded.size)
    name = hr_files.safe_name(uploaded.name, 200)
    first, last = _name_from_file(name)
    source = RecruitmentTag.objects.filter(kind=TagKind.SOURCE, legacy_id="src-cv").first()
    with transaction.atomic(using=hr_files.db_of(Candidate)):
        made = create_candidate(caller, {"jobId": job_id, "firstName": first, "lastName": last, "email": "", "phone": "",
                                         "sourceId": source.id if source else None, "cvName": name}, detail="CV")
        store_file(caller, True, made["id"], "cv", uploaded)
    return get_candidate(caller, True, made["id"])


def _candidate_fields(c: Candidate, body: dict, *, partial: bool) -> None:
    if not partial or "firstName" in body:
        c.first_name = _text(body, "firstName", required=True, limit=80)
    if not partial or "lastName" in body:
        c.last_name = _text(body, "lastName", limit=80)
    if not partial or "email" in body:
        c.email = _text(body, "email", limit=200)
    if not partial or "phone" in body:
        c.phone = _text(body, "phone", limit=40)
    if not partial or "coverLetter" in body:
        c.cover_letter = _text(body, "coverLetter", limit=MAX_TEXT)
    if not partial or "sourceId" in body:
        source = _pk(RecruitmentTag, body.get("sourceId"), required=False)
        if source is not None and source.kind != TagKind.SOURCE:
            raise HrError("not a source", "validation", 400, {"sourceId": "a source, not a tag"})
        c.source = source


@transaction.atomic
def create_candidate(caller: HrCaller, body: dict, *, detail: str = "") -> dict:
    job = _pk(Job, body.get("jobId"))
    if job.status != JobStatus.ACTIVE:
        raise HrError("the job is not active", "state", 409)
    ensure_system_stages()
    applied = RecruitmentStage.objects.get(kind=StageKind.APPLIED)
    c = Candidate(job=job, stage=applied, applied_at=today(), created_by_id=caller.user_id)
    _candidate_fields(c, body, partial=False)
    c.avatar_tint = tint_for(c.first_name + c.last_name)
    c.save()
    for kind, key in ((FileKind.CV, "cvName"), (FileKind.PHOTO, "photoName"), (FileKind.ATTACHMENT, "attachmentName")):
        _set_file(c, kind, body.get(key))
    _set_tags(c, body.get("tagIds"))
    _log(c, caller, ActivityKind.CREATED, detail=detail or _text(body, "detail", limit=200))
    return get_candidate(caller, True, c.id)


def bulk_create_candidates(caller: HrCaller, body: dict) -> list[dict]:
    """One candidate per CV file name ("Jane_Doe.pdf" → Jane Doe); the file itself is a later upload step."""
    files = body.get("files") or []
    if not isinstance(files, list) or len(files) > 200:
        raise HrError("files", "validation", 400, {"files": "a list of up to 200 names"})
    source = RecruitmentTag.objects.filter(kind=TagKind.SOURCE, legacy_id="src-cv").first()
    out = []
    for item in files:
        name = str((item or {}).get("name") if isinstance(item, dict) else item or "").strip()
        if not name:
            continue
        first, last = _name_from_file(name)
        out.append(create_candidate(caller, {"jobId": body.get("jobId"), "firstName": first, "lastName": last,
                                             "email": "", "phone": "",          # never invented: HR fills them in
                                             "sourceId": source.id if source else None, "cvName": name}, detail="CV"))
    return out


def _set_tags(c: Candidate, ids) -> None:
    if ids is None:
        return
    wanted = set()
    for i in ids:
        tag = _pk(RecruitmentTag, i)
        if tag.kind != TagKind.TAG:
            raise HrError("not a tag", "validation", 400, {"tagIds": "tags, not sources"})
        wanted.add(tag.id)
    c.tag_links.exclude(tag_id__in=wanted).delete()
    have = set(c.tag_links.values_list("tag_id", flat=True))
    CandidateTag.objects.bulk_create([CandidateTag(candidate=c, tag_id=i) for i in wanted - have])


@transaction.atomic
def update_candidate(caller: HrCaller, candidate_id, body: dict) -> dict:
    c = _pk(Candidate, candidate_id)
    _candidate_fields(c, body, partial=True)
    c.save()
    for kind, key in ((FileKind.CV, "cvName"), (FileKind.PHOTO, "photoName"), (FileKind.ATTACHMENT, "attachmentName")):
        if key in body:
            _set_file(c, kind, body.get(key))
    _set_tags(c, body.get("tagIds"))
    return get_candidate(caller, True, c.id)


def delete_candidate(candidate_id) -> None:
    c = _pk(Candidate, candidate_id)
    stored = [n for n in c.files.values_list("stored_name", flat=True) if n]
    c.delete()
    for name in stored:
        hr_files.forget_later(name, CandidateFile)


def transition(caller: HrCaller, c: Candidate, to_stage: RecruitmentStage, reason: str = "") -> Optional[CandidateActivity]:
    """The one stage-change rule; returns the activity written (None when nothing moved)."""
    if c.stage_id == to_stage.id:
        return None
    if c.job is None:
        raise HrError("a reserve candidate is put on a vacancy first", "state", 409)
    if not c.job.stage_links.filter(stage=to_stage).exists():
        raise HrError("that stage is not in this job's pipeline", "state", 409)
    if c.stage.kind == StageKind.HIRED:
        raise HrError("a hired candidate does not move", "state", 409)
    from_stage = c.stage
    c.stage = to_stage
    c.reject_reason = reason if to_stage.kind == StageKind.REJECTED else ""
    c.save(update_fields=["stage", "reject_reason", "updated_at"])
    detail = ""
    if to_stage.kind == StageKind.HIRED:
        detail = "hired: the employee record, the lesson and the onboarding checklist start (yollash/onboarding.after_hire)"
    logged = _log(c, caller, ActivityKind.STAGE_MOVED, from_stage=from_stage, to_stage=to_stage, reason=reason, detail=detail)
    from .yollash.cards import on_stage                    # a recruiting card (bot, reserve): decision, notice, retention
    on_stage(caller, c, to_stage.kind)
    if to_stage.kind == StageKind.HIRED:                   # any candidate, a card or none: the record and the checklists
        from .yollash.onboarding import after_hire
        after_hire(caller, c)
    return logged


@transaction.atomic
def move_candidate(caller: HrCaller, candidate_id, body: dict) -> dict:
    c = Candidate.objects.select_related("job", "stage").get(id=_pk(Candidate, candidate_id).id)
    transition(caller, c, _pk(RecruitmentStage, body.get("toStageId")), _text(body, "reason", limit=400))
    return get_candidate(caller, True, c.id)


@transaction.atomic
def bulk_move(caller: HrCaller, body: dict) -> dict:
    ids = body.get("candidateIds") or []
    if not isinstance(ids, list) or len(ids) > 500:
        raise HrError("candidateIds", "validation", 400, {"candidateIds": "a list of up to 500 ids"})
    to_stage = _pk(RecruitmentStage, body.get("toStageId"))
    reason = _text(body, "reason", limit=400)
    moved = 0
    for i in ids:
        c = Candidate.objects.select_related("job", "stage").get(id=_pk(Candidate, i).id)
        if transition(caller, c, to_stage, reason) is not None:
            moved += 1
    return {"moved": moved}


def evaluate(caller: HrCaller, candidate_id, body: dict) -> dict:
    c = _pk(Candidate, candidate_id)
    rating = str(body.get("rating") or "").upper()
    if rating not in Rating.values:
        raise HrError("bad rating", "validation", 400, {"rating": " | ".join(Rating.values)})
    note = _text(body, "note", limit=MAX_TEXT)
    stamp = now()
    if caller.employee is not None:
        CandidateEvaluation.objects.update_or_create(candidate=c, reviewer=caller.employee,
                                                     defaults={"rating": rating, "note": note, "at": stamp, "reviewer_user_id": caller.user_id})
    else:
        CandidateEvaluation.objects.create(candidate=c, rating=rating, note=note, at=stamp, reviewer_user_id=caller.user_id)
    _log(c, caller, ActivityKind.EVALUATED, detail=rating)
    return get_candidate(caller, True, c.id)


def comment(caller: HrCaller, candidate_id, body: dict) -> dict:
    c = _pk(Candidate, candidate_id)
    text = _text(body, "body", required=True, limit=4000)
    CandidateComment.objects.create(candidate=c, author=caller.employee, body=text, at=now())
    _log(c, caller, ActivityKind.COMMENTED, detail=text[:200])
    return get_candidate(caller, True, c.id)


LETTER_QUEUED, LETTER_SENT, LETTER_FAILED, LETTER_RECORDED = "TELEGRAM_QUEUED", "TELEGRAM_SENT", "TELEGRAM_FAILED", "RECORDED"


def letter_channel(c: Candidate) -> str:
    """How a letter reaches this candidate (03.12): in Telegram when they talk to the company there (the candidates'
    bot, or the recruiter's account with their consent) — the bot sends it on its next beat (bot.deliver_notices);
    else it is only written on the card (no e-mail is sent: there is no SMTP)."""
    from .yollash_models import CandidateCard, Origin
    card = CandidateCard.objects.filter(candidate=c, telegram_user_id__isnull=False).first()
    if card is not None and (card.origin == Origin.BOT or card.consent_at is not None):
        return LETTER_QUEUED
    return LETTER_RECORDED


def send_email(caller: HrCaller, candidate_id, body: dict) -> dict:
    """A letter from «Xat shablonlari»: to the candidate's Telegram when they have it (letter_channel), else a record
    on the card only — nothing is e-mailed (no SMTP)."""
    c = _pk(Candidate, candidate_id)
    template = _pk(EmailTemplate, body.get("templateId"), required=False)
    subject = _text(body, "subject", required=True, limit=300)
    text = _text(body, "body", limit=MAX_TEXT)
    CandidateEmail.objects.create(candidate=c, template=template, subject=subject, body=text, sent_by=caller.employee, at=now(),
                                  delivery_status=letter_channel(c))
    _log(c, caller, ActivityKind.EMAIL_SENT, detail=subject)
    return get_candidate(caller, True, c.id)


def list_activities(caller: HrCaller, can_view: bool, params) -> list[dict]:
    qs = CandidateActivity.objects.filter(job__in=visible_jobs(caller, can_view))
    if params.get("candidateId"):
        qs = qs.filter(candidate=_pk(Candidate, params["candidateId"]))
    if params.get("jobId"):
        qs = qs.filter(job=_pk(Job, params["jobId"]))
    keys = Keys()
    return [activity_out(a, keys) for a in qs.order_by("-at", "-id")[:500]]


# ------------------------------------------------------------------ tags & sources

def list_tags(params) -> list[dict]:
    kind = str(params.get("kind") or "TAG").upper()
    if kind not in TagKind.values:
        raise HrError("bad kind", "validation", 400, {"kind": "TAG | SOURCE"})
    qs = RecruitmentTag.objects.filter(kind=kind)
    qs = qs.annotate(n=Count("candidate_links", distinct=True)) if kind == TagKind.TAG else qs.annotate(n=Count("sourced_candidates", distinct=True))
    return [tag_out(t, t.n) for t in qs.order_by("name")]


def create_tag(body: dict) -> dict:
    kind = str(body.get("kind") or "TAG").upper()
    if kind not in TagKind.values:
        raise HrError("bad kind", "validation", 400, {"kind": "TAG | SOURCE"})
    name = _text(body, "name", required=True, limit=40)
    if RecruitmentTag.objects.filter(kind=kind, name__iexact=name).exists():
        raise HrError("already exists", "conflict", 409, {"name": "already exists"})
    return tag_out(RecruitmentTag.objects.create(kind=kind, name=name))


def rename_tag(tag_id, body: dict) -> dict:
    tag = _pk(RecruitmentTag, tag_id)
    tag.name = _text(body, "name", required=True, limit=40)
    tag.save(update_fields=["name"])
    return tag_out(tag)


def delete_tag(tag_id) -> None:
    _pk(RecruitmentTag, tag_id).delete()      # candidate links cascade; sources are set to NULL


# ------------------------------------------------------------------ e-mail templates

def list_templates(params) -> list[dict]:
    qs = EmailTemplate.objects.all()
    if params.get("stageId"):
        qs = qs.filter(stage=_pk(RecruitmentStage, params["stageId"]))
    q = (params.get("search") or "").strip()
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(subject__icontains=q))
    keys = Keys()
    return [template_out(t, keys) for t in qs.order_by("name")]


def _template_fields(t: EmailTemplate, body: dict, *, partial: bool) -> None:
    if (not partial or "name" in body) and not t.locked:
        t.name = _text(body, "name", required=True, limit=80)
    if (not partial or "stageId" in body) and not t.locked:
        t.stage = _pk(RecruitmentStage, body.get("stageId"))
    if not partial or "subject" in body:
        t.subject = _text(body, "subject", required=True, limit=300)
    if not partial or "body" in body:
        t.body = _text(body, "body", limit=MAX_TEXT)
    t.last_modified = today()


def create_template(body: dict) -> dict:
    t = EmailTemplate(locked=False)
    _template_fields(t, body, partial=False)
    t.save()
    return template_out(t)


def update_template(template_id, body: dict) -> dict:
    t = _pk(EmailTemplate, template_id)
    _template_fields(t, body, partial=True)
    t.save()
    return template_out(t)


def delete_template(template_id) -> None:
    t = _pk(EmailTemplate, template_id)
    if t.locked:
        raise HrError("a system template cannot be removed", "state", 409)
    t.delete()
