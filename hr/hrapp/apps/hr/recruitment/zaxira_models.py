"""The candidate reserve from job sites (the owner, 04.12: «резерв кандидатов — сбор резюме с сайтов, отдельные вакансии
для резерва, ежедневная подборка топ-5 в 18:00 с предложением провести опрос»). docs/hr-rezerv.md.

- `ReserveProfile` — «Zaxira uchun» vacancies: whom HR wants to keep in the reserve (a role, where, how much experience,
  the pay range, keywords, what is a must). Not a `Job`: nobody applies to it, it is never published; HR adds, edits and
  switches them off on the cabinet's page. The open vacancies (`Job`, ACTIVE) are matched too.
- `ReserveSite` — one row per resume source (an adapter in recruitment/zaxira/sites): HR's switch, the day's count of
  requests (each source has its own cap in code) and what the last run did. Off by default.
- `ResumeSighting` — one resume seen on one site (`site`, `ref`): the reserve person it belongs to. One person seen on hh
  and on olx is ONE candidate with two sightings (zaxira/dedupe.py); the same resume seen again adds nothing.
- `ReserveResume` — the work facts of a reserve person the code scores by (experience, pay asked, the resume's date):
  only what matching needs; never a photo, a passport, an age or a birth date.
- `ReserveOffer` — what the daily digest offered HR (zaxira/digest.py): one row per person offered, the target it was
  offered for, the score and why, and what HR pressed. A person offered once is not offered again (except «Keyingisi»,
  after NEXT_DAYS).
"""

from __future__ import annotations

from django.conf import settings
from django.db import models


class ReserveProfile(models.Model):
    """A «Zaxira uchun» vacancy: whom to look for for the reserve (HR's own words; the code matches by them)."""
    title = models.TextField(help_text="the role, as HR says it (Sotuvchi, Buxgalter)")
    city = models.TextField(blank=True, default="")
    district = models.TextField(blank=True, default="")
    experience_min = models.PositiveSmallIntegerField(null=True, blank=True, help_text="years, at least")
    experience_max = models.PositiveSmallIntegerField(null=True, blank=True, help_text="years, at most")
    salary_from = models.PositiveIntegerField(null=True, blank=True, help_text="so'm a month")
    salary_to = models.PositiveIntegerField(null=True, blank=True, help_text="so'm a month")
    keywords = models.TextField(blank=True, default="", help_text="words that make a resume fit better, one per line or comma")
    must_have = models.TextField(blank=True, default="", help_text="each line must be in the resume, else it never fits")
    note = models.TextField(blank=True, default="")
    enabled = models.BooleanField(default=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "hr_reserve_profile"
        ordering = ["-enabled", "title", "id"]
        constraints = [
            models.CheckConstraint(condition=models.Q(experience_max__isnull=True) | models.Q(experience_min__isnull=True)
                                   | models.Q(experience_max__gte=models.F("experience_min")), name="hr_reserve_profile_exp"),
            models.CheckConstraint(condition=models.Q(salary_to__isnull=True) | models.Q(salary_from__isnull=True)
                                   | models.Q(salary_to__gte=models.F("salary_from")), name="hr_reserve_profile_salary"),
        ]


class ReserveSite(models.Model):
    """One resume source's switch and its day (the adapter's own limits are in code, zaxira/sites)."""
    key = models.TextField(unique=True, help_text="the adapter's key: hh, ishbor, …")
    enabled = models.BooleanField(default=False)
    day = models.DateField(null=True, blank=True, help_text="the company day `requests` counts")
    requests = models.PositiveIntegerField(default=0, help_text="requests made to the site that day")
    last_run_at = models.DateTimeField(null=True, blank=True)
    last_result = models.TextField(blank=True, default="", help_text="what the last run did, short (no person)")
    day_limit = models.PositiveIntegerField(null=True, blank=True, help_text="HR's own cap of requests a day (the "
                                            "adapter's hard cap still holds); empty = the adapter's default")
    paused_until = models.DateField(null=True, blank=True, help_text="the site showed a captcha or refused (403/429): "
                                    "nothing is asked of it before this day — never around it")
    channels = models.TextField(blank=True, default="", help_text="telegram: the public channels to read, one per line")
    state = models.JSONField(default=dict, blank=True, help_text="the source's own bookmarks: {channel: last post id}")
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    changed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "hr_reserve_site"
        ordering = ["key"]


class ReserveResume(models.Model):
    """A reserve person's work facts, for the score (zaxira/score.py)."""
    candidate = models.OneToOneField("hr.Candidate", on_delete=models.CASCADE, related_name="resume_facts")
    experience_months = models.PositiveIntegerField(null=True, blank=True)
    salary_from = models.PositiveIntegerField(null=True, blank=True, help_text="the pay asked, so'm a month")
    salary_to = models.PositiveIntegerField(null=True, blank=True)
    positions = models.JSONField(default=list, blank=True, help_text="the last positions: [«Sotuvchi, Makro»]")
    district = models.TextField(blank=True, default="")
    resume_date = models.DateField(null=True, blank=True, help_text="when the resume was published or updated")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "hr_reserve_resume"


class ResumeSighting(models.Model):
    """One resume on one site, and whose it is. (site, ref) is unique: seen again, it is the same person."""
    candidate = models.ForeignKey("hr.Candidate", on_delete=models.CASCADE, related_name="sightings")
    site = models.TextField()
    ref = models.TextField(help_text="the site's own id of the resume")
    url = models.TextField(blank=True, default="")
    seen_at = models.DateTimeField()
    resume_date = models.DateField(null=True, blank=True)

    class Meta:
        db_table = "hr_resume_sighting"
        ordering = ["-seen_at", "-id"]
        constraints = [models.UniqueConstraint(fields=["site", "ref"], name="hr_resume_sighting_once")]


class OfferStatus(models.TextChoices):
    OFFERED = "OFFERED", "Offered to HR in the digest"
    ASKED = "ASKED", "HR pressed «Soʻrov oʻtkazish»: the recruiter writes to them"
    WAITING = "WAITING", "HR pressed «Soʻrov oʻtkazish»: their Telegram is looked up by the phone first"
    NO_CONTACT = "NO_CONTACT", "HR pressed «Soʻrov oʻtkazish», but there is no contact to write to"
    NEXT = "NEXT", "HR pressed «Keyingisi»: offered again after a while"
    NO = "NO", "HR pressed «Kerak emas»: never offered again"


class ReserveOffer(models.Model):
    candidate = models.ForeignKey("hr.Candidate", on_delete=models.CASCADE, related_name="reserve_offers")
    profile = models.ForeignKey(ReserveProfile, null=True, blank=True, on_delete=models.SET_NULL, related_name="offers")
    job = models.ForeignKey("hr.Job", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    target = models.TextField(blank=True, default="", help_text="the vacancy's title as offered (kept if it is deleted)")
    score = models.PositiveSmallIntegerField(default=0)
    why = models.JSONField(default=list, blank=True, help_text="what matched, as the code found it")
    day = models.DateField(help_text="the company day of the digest")
    status = models.TextField(choices=OfferStatus.choices, default=OfferStatus.OFFERED)
    decided_by = models.TextField(blank=True, default="", help_text="the HR person who pressed (name)")
    decided_tg = models.BigIntegerField(null=True, blank=True, help_text="their Telegram id: told how it went (staff)")
    decided_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "hr_reserve_offer"
        ordering = ["-day", "-score", "id"]
        constraints = [models.CheckConstraint(condition=models.Q(status__in=OfferStatus.values), name="hr_reserve_offer_status")]
        indexes = [models.Index(fields=["candidate", "-day"], name="hr_reserve_offer_cand"),
                   models.Index(fields=["day", "status"], name="hr_reserve_offer_day")]


__all__ = ["ReserveProfile", "ReserveSite", "ReserveResume", "ResumeSighting", "OfferStatus", "ReserveOffer"]
