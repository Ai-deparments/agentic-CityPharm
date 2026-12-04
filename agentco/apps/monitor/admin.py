from django.contrib import admin

from agentco.apps.core.backoffice import BigTableAdmin

from .models import QuestionAnswer

# flagged_messages is not listed here: without a time range the view checks every question ever asked. The monitor's
# "Needs a look" reads it for a chosen period (agentco/apps/pages/services/monitor.py).


@admin.register(QuestionAnswer)
class QuestionAnswerAdmin(BigTableAdmin):
    list_display = ("asked_at", "department", "agent", "employee", "question", "answer", "status", "answer_seconds", "cost_usd")
    list_filter = (("asked_at", admin.DateFieldListFilter),)                         # messages_created, under the view
