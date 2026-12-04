"""Each HR agent's own materials (the owner's design, 2026-11-17): the files HR uploads on the web for one agent —
scripts, requirements, skills, lessons — and the company information every HR agent shares.

The bytes stay in the company's own folder (`<company>/data/hr-materials/`, never in a repository: the client folder's
.gitignore keeps `data/` out of git and the two-server mode saves it in the company's database); only their text is
here, cut into passages (`MaterialChunk`) that `materials.search` finds. Which agent reads which row is decided in code
(`materials.search.scope`), never by the model: docs/hr-materials.md.
"""

from __future__ import annotations

from django.conf import settings
from django.contrib.postgres.indexes import GinIndex
from django.contrib.postgres.search import SearchVector
from django.db import models


class MaterialAgent(models.TextChoices):
    """Whose material it is: the HR department's five agents (marketplace/departments/hr/agents), or `all` — company
    information, which every HR agent reads."""
    HEAD = "head", "HR bosh boshligʻi (Hamza)"
    RECRUITER = "recruiter", "Rekruter (Rauf)"
    ONBOARDING = "onboarding", "Onboarding (Suhayl)"
    PAYROLL = "payroll", "Payroll (Bexruz)"
    ANALYST = "analyst", "Analitik (Husayn)"
    ALL = "all", "Barcha HR agentlari"


class MaterialKind(models.TextChoices):
    SCRIPT = "script", "Skript"
    REQUIREMENTS = "requirements", "Talablar"
    SKILLS = "skills", "Koʻnikmalar"
    COMPANY_INFO = "company_info", "Kompaniya haqida"
    LESSON = "lesson", "Dars"


class MaterialStatus(models.TextChoices):
    READY = "ready", "Ready"
    FAILED = "failed", "Its text could not be read"


class AgentMaterial(models.Model):
    """One uploaded file of one agent. `company_info` is always `agent=all` and only it is; `role` (a job title such as
    sotuvchi, kassir) is for the onboarding agent's materials only ('' = every role). A removed material keeps its row
    (`active=False`, no passages, no file) so past lessons still say what they were made of."""

    agent = models.TextField(choices=MaterialAgent.choices)
    kind = models.TextField(choices=MaterialKind.choices)
    role = models.TextField(blank=True, default="", help_text="the job title as HR typed it; '' = every role")
    role_key = models.TextField(blank=True, default="", help_text="`role` normalised for matching (services.role_key)")
    title = models.TextField()
    file_name = models.TextField(help_text="the uploaded file's own name (shown, never used as a path)")
    stored_name = models.TextField(blank=True, default="", help_text="the file under the materials folder; '' once removed")
    ext = models.TextField()
    size_bytes = models.PositiveIntegerField(default=0)
    sha256 = models.TextField(blank=True, default="")
    chars = models.PositiveIntegerField(default=0, help_text="characters of text read from it")
    status = models.TextField(choices=MaterialStatus.choices, default=MaterialStatus.READY)
    problem = models.TextField(blank=True, default="", help_text="why its text could not be read (hrapp.files code)")
    active = models.BooleanField(default=True)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "hr_agent_material"
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(condition=models.Q(agent__in=MaterialAgent.values), name="hr_agent_material_agent"),
            models.CheckConstraint(condition=models.Q(kind__in=MaterialKind.values), name="hr_agent_material_kind"),
            models.CheckConstraint(condition=models.Q(status__in=MaterialStatus.values), name="hr_agent_material_status"),
            # company information is everyone's, and only it is
            models.CheckConstraint(condition=models.Q(kind="company_info", agent="all")
                                   | (~models.Q(kind="company_info") & ~models.Q(agent="all")),
                                   name="hr_agent_material_shared"),
            models.CheckConstraint(condition=models.Q(role="") | models.Q(agent="onboarding"),
                                   name="hr_agent_material_role_onboarding"),
        ]
        indexes = [models.Index(fields=["agent", "active"], name="hr_agent_material_agent_on"),
                   models.Index(fields=["role_key", "active"], name="hr_agent_material_role_on")]


class MaterialChunk(models.Model):
    """One passage of a material's text, in order. `search_text` is the passage as the search reads it (lower case,
    the Uzbek apostrophes ʻ ʼ ' ` left out, so oʻqish, o'qish and oqish are one word)."""

    material = models.ForeignKey(AgentMaterial, on_delete=models.CASCADE, related_name="chunks")
    seq = models.PositiveIntegerField()
    body = models.TextField()
    search_text = models.TextField()

    class Meta:
        db_table = "hr_material_chunk"
        ordering = ["material_id", "seq"]
        constraints = [models.UniqueConstraint(fields=["material", "seq"], name="hr_material_chunk_unique")]
        # the search (materials/search.py): to_tsvector('simple', search_text) @@ to_tsquery('simple', …)
        indexes = [GinIndex(SearchVector("search_text", config="simple"), name="hr_material_chunk_fts")]
