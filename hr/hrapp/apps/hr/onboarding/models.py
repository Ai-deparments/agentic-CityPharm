"""Onboarding lessons (the owner's design, 2026-11-17): HR gives a person — or everyone in a department — a lesson for a
while (e.g. 3 hours); the onboarding agent teaches it in their private chat from the lesson's materials only; when the
time is up the code takes the material away from that person and a test starts (questions and situations made from the
material, each answer graded by the model against its passage); the code turns the grades into a 0–100 score.

States of a lesson (`LessonStatus`), moved only by `onboarding.services`:

    waiting ──delivered──▶ active ──time up──▶ testing ──answered / test time up──▶ done
       └──────────────┴──────── cancelled (HR) ◀──────────┘

`waiting_reason` says why a lesson still waits (no Telegram account bound, no access to the onboarding agent);
`problem` why a test could not be made. Scores and points are numbers the code computes (`quiz.score`), never the model.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models

DURATION_MIN, DURATION_MAX = 15, 7 * 24 * 60            # minutes a lesson may last


class LessonStatus(models.TextChoices):
    WAITING = "waiting", "Waiting to be delivered"
    ACTIVE = "active", "Being taught"
    TESTING = "testing", "Test in progress"
    DONE = "done", "Finished, scored"
    CANCELLED = "cancelled", "Cancelled by HR"


OPEN = (LessonStatus.WAITING, LessonStatus.ACTIVE, LessonStatus.TESTING)


class Lesson(models.Model):
    """One lesson of one person. A department assignment makes one lesson per person with the same `batch`."""

    employee = models.ForeignKey("hr.EmployeeProfile", on_delete=models.CASCADE, related_name="lessons")
    title = models.TextField()
    role = models.TextField(blank=True, default="", help_text="the role whose materials it was made from; '' = chosen files")
    batch = models.TextField(blank=True, default="", help_text="one assignment to several people shares it")
    department = models.ForeignKey("hr.Department", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                                   help_text="the department it was assigned to as a whole, if it was")
    duration_minutes = models.PositiveIntegerField()
    status = models.TextField(choices=LessonStatus.choices, default=LessonStatus.WAITING)
    waiting_reason = models.TextField(blank=True, default="", help_text="no_telegram | no_access | no_agent | ''")
    language = models.TextField(default="uz", help_text="uz | ru | en: the person's bot language when it was delivered")
    pass_score = models.PositiveSmallIntegerField(default=70)
    score = models.PositiveSmallIntegerField(null=True, blank=True, help_text="0–100, computed by the code")
    passed = models.BooleanField(null=True, blank=True)
    attempt = models.PositiveSmallIntegerField(default=1)
    previous = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    test_tries = models.PositiveSmallIntegerField(default=0, help_text="how many times making the test was tried")
    problem = models.TextField(blank=True, default="")
    assigned_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="+")
    assigned_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    ends_at = models.DateTimeField(null=True, blank=True)
    test_started_at = models.DateTimeField(null=True, blank=True)
    test_ends_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    unsent_at = models.DateTimeField(null=True, blank=True,
                                     help_text="since when the bot's message of the test (the first question, the feedback "
                                               "and the next one, or the result) has not reached the person: the minute "
                                               "tick sends what they should see again")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "hr_lesson"
        ordering = ["-assigned_at", "-id"]
        constraints = [
            models.CheckConstraint(condition=models.Q(status__in=LessonStatus.values), name="hr_lesson_status"),
            models.CheckConstraint(condition=models.Q(duration_minutes__gte=DURATION_MIN, duration_minutes__lte=DURATION_MAX),
                                   name="hr_lesson_duration"),
            models.CheckConstraint(condition=models.Q(score__isnull=True) | models.Q(score__lte=100), name="hr_lesson_score"),
            models.CheckConstraint(condition=models.Q(pass_score__lte=100), name="hr_lesson_pass_score"),
            # one open lesson per person: what they write in their chat belongs to exactly one lesson
            models.UniqueConstraint(fields=["employee"], condition=models.Q(status__in=["waiting", "active", "testing"]),
                                    name="hr_lesson_one_open"),
        ]
        indexes = [models.Index(fields=["status", "ends_at"], name="hr_lesson_due"),
                   models.Index(fields=["employee", "status"], name="hr_lesson_employee_status"),
                   # the tick's "what to send again": a handful of rows at most
                   models.Index(fields=["unsent_at"], condition=models.Q(unsent_at__isnull=False), name="hr_lesson_unsent")]

    @property
    def weak(self) -> bool:
        return self.status == LessonStatus.DONE and self.passed is False


class LessonMaterial(models.Model):
    """Which materials a lesson teaches (fixed when it is assigned)."""

    lesson = models.ForeignKey(Lesson, on_delete=models.CASCADE, related_name="material_links")
    material = models.ForeignKey("hr.AgentMaterial", on_delete=models.CASCADE, related_name="+")

    class Meta:
        db_table = "hr_lesson_material"
        constraints = [models.UniqueConstraint(fields=["lesson", "material"], name="hr_lesson_material_unique")]


class QuestionKind(models.TextChoices):
    QUESTION = "question", "Question"
    SITUATION = "situation", "Situation"


class Verdict(models.TextChoices):
    CORRECT = "correct", "Correct"
    PARTIAL = "partial", "Partly correct"
    WRONG = "wrong", "Wrong"
    UNGRADED = "ungraded", "Could not be graded"


class LessonQuestion(models.Model):
    """One test question. `reference` is the passage it is graded against: the code keeps it, the agent never reads it.
    `points` (0–2) come from the verdict by the code (quiz.POINTS)."""

    lesson = models.ForeignKey(Lesson, on_delete=models.CASCADE, related_name="questions")
    seq = models.PositiveSmallIntegerField()
    kind = models.TextField(choices=QuestionKind.choices, default=QuestionKind.QUESTION)
    text = models.TextField()
    reference = models.TextField()
    answer = models.TextField(blank=True, default="")
    verdict = models.TextField(blank=True, default="", help_text="'' = not answered yet")
    points = models.PositiveSmallIntegerField(null=True, blank=True)
    feedback = models.TextField(blank=True, default="")
    answered_at = models.DateTimeField(null=True, blank=True)
    answer_message_id = models.BigIntegerField(null=True, blank=True,
                                               help_text="the person's message (conversations) that carried the answer: "
                                                         "the same text sent again after its turn failed is this answer, "
                                                         "never the next question's")

    class Meta:
        db_table = "hr_lesson_question"
        ordering = ["lesson_id", "seq"]
        constraints = [
            models.UniqueConstraint(fields=["lesson", "seq"], name="hr_lesson_question_unique"),
            models.CheckConstraint(condition=models.Q(kind__in=QuestionKind.values), name="hr_lesson_question_kind"),
            models.CheckConstraint(condition=models.Q(verdict="") | models.Q(verdict__in=Verdict.values),
                                   name="hr_lesson_question_verdict"),
            models.CheckConstraint(condition=models.Q(points__isnull=True) | models.Q(points__lte=2),
                                   name="hr_lesson_question_points"),
        ]
