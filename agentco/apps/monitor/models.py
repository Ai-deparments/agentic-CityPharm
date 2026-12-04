"""What the company sees of its people's conversations: three database views (agentco/runtime/migrations 0006 and
0009; docs/conversations.md#monitoring, decisions/009 and 014), read here as models. Django never creates, changes
or writes them (managed = False): a view changes with a migration of its own.

    question_answers   every question next to its first answer: department, agent, employee, time, cost
    activity           per month, department, agent and employee: questions, answered, failed, refused
    flagged_messages   questions worth a look, with the reason (a reason to look, not proof)

The monitor page's queries (agentco/apps/pages/services/monitor.py) are managers.MonitorQueries: QuestionAnswer.objects.feed(…).
"""

from __future__ import annotations

from django.contrib.postgres.fields import ArrayField
from django.db import models

from .managers import MonitorQueries


class QuestionAnswer(models.Model):
    message_id = models.BigIntegerField(primary_key=True)       # the question (conversations.Message)
    asked_at = models.DateTimeField()
    department = models.TextField()
    agent = models.TextField()
    employee = models.TextField()
    employee_kind = models.TextField()
    front = models.TextField()
    chat = models.TextField()
    chat_title = models.TextField(null=True)
    question = models.TextField()
    answer = models.TextField(null=True)
    status = models.TextField()
    error = models.TextField(null=True)
    answer_seconds = models.IntegerField(null=True)
    cost_usd = models.DecimalField(max_digits=18, decimal_places=4, null=True)
    tools = ArrayField(models.TextField(), null=True)

    objects = MonitorQueries()                                  # also every query of the monitor page

    class Meta:
        managed = False
        db_table = "question_answers"
        ordering = ["-asked_at"]

    def __str__(self) -> str:
        return f"#{self.message_id} {self.employee} → {self.agent}"


class Activity(models.Model):
    pk = models.CompositePrimaryKey("month", "department", "agent", "employee")
    month = models.TextField()                                   # YYYY-MM
    department = models.TextField()
    agent = models.TextField()
    employee = models.TextField()
    questions = models.BigIntegerField()
    answered = models.BigIntegerField()
    failed = models.BigIntegerField()
    refused = models.BigIntegerField()
    avg_answer_seconds = models.IntegerField(null=True)
    cost_usd = models.DecimalField(max_digits=18, decimal_places=4, null=True)
    last_asked_at = models.DateTimeField()

    class Meta:
        managed = False
        db_table = "activity"
        verbose_name_plural = "activity"
        ordering = ["-month", "department", "agent", "employee"]

    def __str__(self) -> str:
        return f"{self.month} · {self.agent} · {self.employee}"


class FlaggedMessage(models.Model):
    message_id = models.BigIntegerField(primary_key=True)
    asked_at = models.DateTimeField()
    department = models.TextField()
    agent = models.TextField()
    employee = models.TextField()
    chat = models.TextField()
    chat_title = models.TextField(null=True)
    reason = models.TextField()
    message = models.TextField()
    answer = models.TextField(null=True)

    class Meta:
        managed = False
        db_table = "flagged_messages"
        ordering = ["-asked_at"]

    def __str__(self) -> str:
        return f"#{self.message_id}: {self.reason}"
