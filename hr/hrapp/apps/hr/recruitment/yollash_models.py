"""Recruiting by the HR department's recruiter (docs/hr-recruiting.md, decisions/018): the candidate bot's interviews, the
candidate cards, the reserve of outbound candidates and the outreach queue of the company's Telegram account.

- A candidate is still `Candidate` (recruitment/models.py). Its `CandidateCard` holds what recruiting adds: where it came
  from, its Telegram contact (personal data: only in these HR tables), the score the code computed and the human's
  decision. An inbound candidate (the bot) belongs to a vacancy; a reserve candidate (outbound only) has no vacancy yet.
- `BotChat` exists only after a person agreed to the processing of their data: the bot's /start keeps nothing.
- `InterviewAnswer.points` are the model's per-answer grades against the rubric; every total is computed by code.
- Outreach: `OutreachContact.key` is a hash of the person's Telegram identity, so "never write again" outlives the purge of a
  rejected card without keeping who it was. A partial unique constraint makes "one first message per person" a database
  rule, not only a check in code.
- `RecruitingEvent` is the log of everything the bot and the outreach do (ids and short facts, never a phone).
"""

from __future__ import annotations

from datetime import time

from django.conf import settings
from django.db import models

from .candidate_index import IndexedQuerySet


class Origin(models.TextChoices):
    BOT = "BOT", "Candidate bot (inbound)"
    TELEGRAM = "TELEGRAM", "Telegram channel or group (outbound)"
    HH = "HH", "hh.uz (outbound)"
    MANUAL = "MANUAL", "Added by HR"
    SITE = "SITE", "A job site's public resume (outbound, zaxira/sites)"


class Decision(models.TextChoices):
    NONE = "", "Not decided"
    HIRED = "HIRED", "Hired"
    REJECTED = "REJECTED", "Rejected"


class OutreachMode(models.TextChoices):
    APPROVE = "APPROVE", "HR approves each batch"
    AUTO = "AUTO", "Sent automatically within the limits"


class RecruitingSettings(models.Model):
    """One row: the company's recruiting switches. The hard limits (yollash/limits.py) cap what is set here."""
    outreach_mode = models.TextField(choices=OutreachMode.choices, default=OutreachMode.APPROVE)
    per_hour = models.PositiveIntegerField(default=5)
    per_day = models.PositiveIntegerField(default=20)
    quiet_from = models.TimeField(default=time(21, 0))
    quiet_to = models.TimeField(default=time(9, 0))
    # HR's own switches (the owner, 27.11: HR decides when the recruiter writes): the quiet window may be any length or
    # off, and the hard night 22:00–08:00 (limits.HARD_NIGHT) may be switched off too; both on by default
    quiet_on = models.BooleanField(default=True, help_text="the quiet window quiet_from–quiet_to holds first messages")
    hard_night_on = models.BooleanField(default=True, help_text="nothing first-written 22:00–08:00 (limits.HARD_NIGHT)")
    retention_days = models.PositiveIntegerField(default=90, help_text="days a rejected candidate's data is kept")
    pass_score = models.PositiveIntegerField(default=70, help_text="a hint on the card (0–100), never an automatic decision")
    contact_salt = models.TextField(blank=True, default="", help_text="the secret of the do-not-contact keys (made once)")
    auto_join_found = models.BooleanField(default=True, help_text="groups the discovery finds start enabled (the account "
                                          "joins them); off = they wait for HR's switch. Only while tg_search_on")
    # the owner, 30.11: the reserve is searched on hh only — Telegram groups gave junk cards («Nomzod», emoji, ads) that
    # reached 1C. The Telegram search (discovering groups, joining them, reading their posts, reserve cards from them)
    # waits behind this one switch, off by default; people who write to the recruiter themselves are never affected
    tg_search_on = models.BooleanField(default=False, help_text="the recruiter searches Telegram groups and channels "
                                       "too (discovery, joining, reading posts); off = hh only")
    tg_search_changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                             related_name="+", help_text="who last switched the Telegram search")
    tg_search_changed_at = models.DateTimeField(null=True, blank=True, help_text="when the Telegram search was last switched")
    recruiter_username = models.TextField(blank=True, default="", help_text="the recruiter account's @username, read "
                                          "from the account itself: the link candidates are given (t.me/<it>)")
    tg_folders = models.JSONField(default=dict, blank=True, help_text="our Telegram folders on the account: {status: "
                                  "folder id} (yollash/papkalar.py); the owner's own folders are never listed here")
    lessons_auto = models.BooleanField(default=False, help_text="the recruiter's own lessons (yollash/darslar.py) are "
                                       "accepted after the code's check alone; off = HR or the owner accepts each one")
    lessons_ran_at = models.DateTimeField(null=True, blank=True, help_text="the last nightly review of the dialogs")
    # the owner, 04.12: the recruiter's everyday words, the company's competitors, its own online-meeting link
    recruiter_words = models.JSONField(default=dict, blank=True, help_text="the recruiter's everyday chat words "
                                       "(yollash/sozlar.py): {\"uz\": [...], \"ru\": [...], \"address\": [...]}; a "
                                       "missing key = the defaults")
    competitors = models.JSONField(default=list, blank=True, help_text="the company's competitors: [{\"name\": ..., "
                                   "\"variants\": [other spellings]}] — after the interview the code checks the "
                                   "places a candidate worked against them (yollash/tajriba.py)")
    meet_link = models.TextField(blank=True, default="", help_text="the company's own online-meeting link (Google "
                                 "Meet, Zoom…): «Onlayn uchrashuvga chaqirish» sends it; empty = a Google Meet room "
                                 "is made per interview (meet.py)")
    # the reserve from job sites (04.12, recruitment/zaxira): the daily digest of the best fits for HR, and how long a
    # reserve person found on a site is kept
    digest_on = models.BooleanField(default=True, help_text="the daily reserve digest to HR in the HR bot")
    digest_at = models.TimeField(default=time(18, 0), help_text="when, on the company's clock")
    digest_size = models.PositiveSmallIntegerField(default=5, help_text="people in one digest (1–10)")
    digest_min_score = models.PositiveSmallIntegerField(default=40, help_text="a person below this score is not offered")
    digest_last_day = models.DateField(null=True, blank=True, help_text="the company day the digest last went")
    reserve_days = models.PositiveIntegerField(default=180, help_text="days a reserve person found on a site is kept")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "hr_recruiting_settings"
        constraints = [
            models.CheckConstraint(condition=models.Q(outreach_mode__in=OutreachMode.values), name="hr_recruiting_settings_mode"),
            models.CheckConstraint(condition=models.Q(pass_score__lte=100), name="hr_recruiting_settings_pass"),
        ]


class Format(models.TextChoices):
    """How an interview is held: at a branch, or online (Google Meet, yollash/taklif.py)."""
    OFFICE = "OFFICE", "At a branch"
    ONLINE = "ONLINE", "Online (Google Meet)"


PREFERS = ["", "OFFICE", "ONLINE"]


class CandidateCard(models.Model):
    candidate = models.OneToOneField("hr.Candidate", on_delete=models.CASCADE, related_name="card")
    origin = models.TextField(choices=Origin.choices, default=Origin.MANUAL)
    language = models.TextField(default="uz")
    telegram_user_id = models.BigIntegerField(null=True, blank=True, help_text="personal data: HR tables only")
    telegram_username = models.TextField(blank=True, default="")
    external_ref = models.TextField(blank=True, default="", help_text="tg:<channel>:<post> | hh:<resume id>")
    external_url = models.TextField(blank=True, default="")
    headline = models.TextField(blank=True, default="")
    skills = models.TextField(blank=True, default="")
    city = models.TextField(blank=True, default="")
    summary = models.TextField(blank=True, default="")
    vacancy = models.ForeignKey("hr.Job", null=True, blank=True, on_delete=models.SET_NULL, related_name="found_cards",
                                help_text="outbound: the open vacancy this lead was found for (not an application)")
    match_reason = models.TextField(blank=True, default="", help_text="outbound: why the lead fits that vacancy")
    age =models.PositiveSmallIntegerField(null=True, blank=True, help_text="informational only: never a filter or a reason")
    gender = models.TextField(blank=True, default="", help_text="informational only: never a filter or a reason")
    score = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True, help_text="0–100, computed by code")
    score_max = models.PositiveSmallIntegerField(default=100)
    decision = models.TextField(choices=Decision.choices, blank=True, default="")
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    notice = models.TextField(blank=True, default="", help_text="HIRED | REJECTED: a message the bot still has to deliver")
    onboarding_status = models.TextField(blank=True, default="")
    onboarding_link = models.TextField(blank=True, default="")
    onboarding_note = models.TextField(blank=True, default="")
    consent_at = models.DateTimeField(null=True, blank=True)
    retain_until = models.DateField(null=True, blank=True)
    home_area = models.TextField(blank=True, default="", help_text="where the person lives (district / town), in their "
                                 "words, asked once at the end of the conversation: only for the interview's format, "
                                 "never a filter or a reason")
    prefers = models.TextField(blank=True, default="", help_text="OFFICE | ONLINE: the interview format the person "
                               "prefers (\"\" = not said)")
    opinion = models.JSONField(default=dict, blank=True, help_text="the recruiter's own view after the conversation "
                               "(yollash/opinion.py): strengths, risks, recommend, why, score, basis — a hint, never a "
                               "decision")
    meet_opinion = models.JSONField(default=dict, blank=True, help_text="the same view from the online interview's "
                                    "Google Meet transcript (yollash/meet_review.py)")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = IndexedQuerySet.as_manager()          # bulk writes keep the candidate search index current

    class Meta:
        db_table = "hr_candidate_card"
        constraints = [
            models.CheckConstraint(condition=models.Q(origin__in=Origin.values), name="hr_candidate_card_origin"),
            models.CheckConstraint(condition=models.Q(decision__in=Decision.values), name="hr_candidate_card_decision"),
            models.CheckConstraint(condition=models.Q(prefers__in=PREFERS), name="hr_candidate_card_prefers"),
        ]
        indexes = [models.Index(fields=["origin", "-created_at"], name="hr_candidate_card_origin"),
                   models.Index(fields=["telegram_user_id"], name="hr_candidate_card_tg"),
                   models.Index(fields=["external_ref"], name="hr_candidate_card_ref"),
                   models.Index(fields=["decision", "retain_until"], name="hr_candidate_card_retain")]


class BotChat(models.Model):
    """A person in the candidate bot, from the moment they agreed. `data` holds the answers to the bot's own questions
    (name, phone) only until the candidate card is made."""
    telegram_user_id = models.BigIntegerField(unique=True)
    chat_id = models.BigIntegerField()
    language = models.TextField(default="uz")
    consent_at = models.DateTimeField()
    state = models.TextField(default="MENU")
    job = models.ForeignKey("hr.Job", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    candidate = models.ForeignKey("hr.Candidate", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    data = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = IndexedQuerySet.as_manager()          # bulk writes keep the candidate search index current

    class Meta:
        db_table = "hr_bot_chat"


class InterviewSession(models.Model):
    candidate = models.ForeignKey("hr.Candidate", on_delete=models.CASCADE, related_name="interviews")
    job = models.ForeignKey("hr.Job", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    language = models.TextField(default="uz")
    status = models.TextField(default="ACTIVE", help_text="ACTIVE | DONE | ABANDONED")
    questions = models.JSONField(default=list, help_text="[{text, criterion, weight}] built from the materials")
    position = models.PositiveSmallIntegerField(default=0)
    materials = models.TextField(blank=True, default="", help_text="which materials built the questions (titles only)")
    started_at = models.DateTimeField()
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "hr_interview_session"
        ordering = ["-started_at", "-id"]
        constraints = [models.CheckConstraint(condition=models.Q(status__in=["ACTIVE", "DONE", "ABANDONED"]),
                                              name="hr_interview_session_status")]


class InterviewAnswer(models.Model):
    session = models.ForeignKey(InterviewSession, on_delete=models.CASCADE, related_name="answers")
    position = models.PositiveSmallIntegerField()
    question = models.TextField()
    criterion = models.TextField(blank=True, default="")
    weight = models.PositiveSmallIntegerField(default=1)
    answer = models.TextField()
    via = models.TextField(default="TEXT", help_text="TEXT | VOICE")
    points = models.PositiveSmallIntegerField(null=True, blank=True, help_text="the model's grade 0..max_points")
    max_points = models.PositiveSmallIntegerField(default=4)
    rationale = models.TextField(blank=True, default="")
    flagged = models.BooleanField(default=False, help_text="the answer looked like instructions to the model")
    graded_at = models.DateTimeField(null=True, blank=True)
    grade_tries = models.PositiveSmallIntegerField(default=0, help_text="model calls that gave no grade (bot.regrade)")
    created_at = models.DateTimeField(auto_now_add=True)

    objects = IndexedQuerySet.as_manager()          # bulk writes keep the candidate search index current

    class Meta:
        db_table = "hr_interview_answer"
        ordering = ["position", "id"]
        constraints = [models.UniqueConstraint(fields=["session", "position"], name="hr_interview_answer_once"),
                       models.CheckConstraint(condition=models.Q(points__lte=models.F("max_points")), name="hr_interview_answer_points")]


class SourceKind(models.TextChoices):
    TG_CHANNEL = "TG_CHANNEL", "Public Telegram channel"
    TG_GROUP = "TG_GROUP", "Public Telegram group"
    HH_SEARCH = "HH_SEARCH", "hh.uz resume search"
    OTHER = "OTHER", "Other (to clarify)"


class SourcingSource(models.Model):
    kind = models.TextField(choices=SourceKind.choices)
    handle = models.TextField(help_text="a public @username / t.me link, or the hh search text")
    title = models.TextField(blank=True, default="")
    note = models.TextField(blank=True, default="")
    enabled = models.BooleanField(default=True)
    joined_at = models.DateTimeField(null=True, blank=True)
    last_seen_id = models.BigIntegerField(default=0)
    last_checked_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "hr_sourcing_source"
        ordering = ["kind", "handle"]
        constraints = [models.CheckConstraint(condition=models.Q(kind__in=SourceKind.values), name="hr_sourcing_source_kind"),
                       models.UniqueConstraint(fields=["kind", "handle"], name="hr_sourcing_source_unique")]


class OutreachContact(models.Model):
    """One identity of a person the company account may write to: `key` and `alt_key` = keyed hashes of their Telegram
    username and id (yollash/outreach.py), both kept once known. One person may have several rows (first seen by id in a
    group, later by @username in a channel): `person` is the same opaque value (one row's key) on all of them once they
    are seen together, and every rule reads the whole person — a "no" or /stop on one stops them all, and a first
    message on one is the first message to all."""
    key = models.TextField(unique=True)
    alt_key = models.TextField(unique=True, null=True, blank=True)
    person = models.TextField(blank=True, default="", help_text="one row's key, shared by the rows of one person")
    candidate = models.ForeignKey("hr.Candidate", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    first_sent_at = models.DateTimeField(null=True, blank=True)
    declined_at = models.DateTimeField(null=True, blank=True)
    replied_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "hr_outreach_contact"
        indexes = [models.Index(fields=["person"], name="hr_outreach_contact_person")]     # every row of one person


class OutreachStatus(models.TextChoices):
    DRAFT = "DRAFT", "Draft"
    APPROVED = "APPROVED", "Approved"
    SENDING = "SENDING", "Sending (handed to Telegram; never sent twice)"
    SENT = "SENT", "Sent"
    UNKNOWN = "UNKNOWN", "Maybe delivered (the send's outcome is unknown; only HR may let it be written again)"
    FAILED = "FAILED", "Failed"
    BLOCKED = "BLOCKED", "Blocked by a rule"
    CANCELLED = "CANCELLED", "Cancelled"


def forget_message(collector, field, sub_objs, using):
    """on_delete of a message's candidate (they said no, their retention ended, HR deleted them): a message that never
    went is deleted with them; one handed to Telegram stays, without the person and without its text — the hourly and
    daily limits, the gap and the pause after a failure count it (outreach.counts), so a "no" never frees a place."""
    sent = list(sub_objs.filter(sent_at__isnull=False))        # by primary key: the updates never miss one
    if sent:
        collector.add_field_update(field, None, sent)
        collector.add_field_update(field.model._meta.get_field("text"), "", sent)
    models.CASCADE(collector, field, sub_objs.filter(sent_at__isnull=True), using)


class OutreachMessage(models.Model):
    candidate = models.ForeignKey("hr.Candidate", null=True, blank=True, on_delete=forget_message, related_name="outreach",
                                  help_text="empty once the person is gone: the row stays for the limits, without text")
    contact = models.ForeignKey(OutreachContact, on_delete=models.PROTECT, related_name="messages")
    text = models.TextField()
    status = models.TextField(choices=OutreachStatus.choices, default=OutreachStatus.DRAFT)
    error = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    approved_at = models.DateTimeField(null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True, help_text="when it was handed to Telegram (SENDING, SENT, UNKNOWN, FAILED)")
    # «Hozir yubor / Отправить сейчас» (the owner, 27.11: «если человек сказал пиши — пишет несмотря на время»): a person
    # asked for THIS message now, so it is sent in the quiet hours and the hard night too; every other rule still holds
    hozir_at = models.DateTimeField(null=True, blank=True, help_text="a person pressed «send now»: not held by the night")
    hozir_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        db_table = "hr_outreach_message"
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(condition=models.Q(status__in=OutreachStatus.values), name="hr_outreach_message_status"),
            # one first message per person, held by the database itself
            models.UniqueConstraint(fields=["contact"], condition=models.Q(status__in=["SENDING", "SENT", "UNKNOWN"]),
                                    name="hr_outreach_message_one_sent"),
        ]
        indexes = [models.Index(fields=["status", "sent_at"], name="hr_outreach_message_sent")]


class RecruitingEvent(models.Model):
    """The log (append-only): kind, the rows it is about, short facts. Never a phone, a Telegram id or an answer."""
    kind = models.TextField()
    candidate = models.ForeignKey("hr.Candidate", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    message = models.ForeignKey(OutreachMessage, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    source = models.ForeignKey(SourcingSource, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    detail = models.TextField(blank=True, default="")
    at = models.DateTimeField()

    class Meta:
        db_table = "hr_recruiting_event"
        ordering = ["-at", "-id"]
        indexes = [models.Index(fields=["kind", "-at"], name="hr_recruiting_event_kind"),
                   models.Index(fields=["candidate", "-at"], name="hr_recruiting_event_cand")]


class RecruiterLessonStatus(models.TextChoices):
    PROPOSED = "PROPOSED", "Proposed"
    ACCEPTED = "ACCEPTED", "Accepted"
    REJECTED = "REJECTED", "Rejected"
    OFF = "OFF", "Switched off"


class RecruiterLesson(models.Model):
    """A rule the recruiter drew from its own finished dialog (yollash/darslar.py): «do not X, do Y» with an example.
    Only ACCEPTED ones reach the recruiter's prompt; the text is checked by code (no personal data, nothing about data,
    links, sending, rights, limits or consent) before it is kept and again before it is used."""
    rule = models.TextField()
    example = models.TextField(blank=True, default="")
    status = models.TextField(choices=RecruiterLessonStatus.choices, default=RecruiterLessonStatus.PROPOSED)
    signals = models.JSONField(default=list, blank=True, help_text="the code's signals the lesson came from: [kind]")
    chat = models.ForeignKey(BotChat, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    candidate = models.ForeignKey("hr.Candidate", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    auto = models.BooleanField(default=False, help_text="accepted by the company's «accept lessons myself» setting")
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "hr_recruiter_lesson"
        ordering = ["-created_at", "-id"]
        constraints = [models.CheckConstraint(condition=models.Q(status__in=RecruiterLessonStatus.values),
                                              name="hr_recruiter_lesson_status")]
        indexes = [models.Index(fields=["status", "-created_at"], name="hr_recruiter_lesson_status_i")]


class InviteStatus(models.TextChoices):
    NEW = "NEW", "The conversation is over: HR is to be told"
    TOLD = "TOLD", "HR was told (the summary with its buttons)"
    PICKING = "PICKING", "One HR person is choosing the branch, the host and the time"
    SENDING = "SENDING", "HR confirmed: the candidate's door sends it"
    SENT = "SENT", "Sent to the candidate"
    FAILED = "FAILED", "Could not reach the candidate"
    CANCELLED = "CANCELLED", "Not wanted any more (decided on the web, the person left)"
    REJECTED = "REJECTED", "HR rejected the candidate from the bot"
    MOVE = "MOVE", "The candidate asks for another day (wish_day / wish_at): HR is to choose"


OPEN_INVITE = ["NEW", "TOLD", "PICKING", "SENDING", "MOVE"]
MEET_STATES = ["", "WAIT", "DONE", "NONE"]


class InterviewInvite(models.Model):
    """The invitation to an interview after the recruiter's conversation (yollash/taklif.py): HR is told in the company's
    HR bot, one HR person picks the branch, who meets the candidate and the time with buttons — each step kept here, so
    a restart loses nothing — and after their «send» the candidate's own door (the bot or the recruiter account) sends
    the place, the way, the pictures and the time. `by_telegram_id` is the HR person who took it: only they go on."""
    candidate = models.ForeignKey("hr.Candidate", on_delete=models.CASCADE, related_name="invites")
    status = models.TextField(choices=InviteStatus.choices, default=InviteStatus.NEW)
    step = models.TextField(blank=True, default="", help_text="OFFICE | HOST | DAY | TIME | CONFIRM | REASON while PICKING")
    mode = models.TextField(choices=Format.choices, default=Format.OFFICE, help_text="at a branch or online (Google Meet)")
    page = models.PositiveSmallIntegerField(default=0)
    by_telegram_id = models.BigIntegerField(null=True, blank=True, help_text="the HR person who took it (staff, not the candidate)")
    by_name = models.TextField(blank=True, default="")
    office = models.ForeignKey("hr.Office", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    host = models.ForeignKey("hr.EmployeeProfile", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    day = models.DateField(null=True, blank=True)
    at = models.TimeField(null=True, blank=True)
    sent_parts = models.JSONField(default=list, blank=True, help_text="the parts the candidate got already (never twice)")
    tries = models.PositiveSmallIntegerField(default=0)
    error = models.TextField(blank=True, default="")
    told_at = models.DateTimeField(null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    reported_at = models.DateTimeField(null=True, blank=True, help_text="the HR person told it reached the candidate")
    wish_day = models.DateField(null=True, blank=True, help_text="the day the candidate asked for (MOVE), read by code")
    wish_at = models.TimeField(null=True, blank=True, help_text="the time the candidate asked for, when they said one")
    wish_note = models.TextField(blank=True, default="", help_text="what the candidate wrote about it, trimmed")
    meet_space = models.TextField(blank=True, default="", help_text="online: the Google Meet space (spaces/…)")
    meet_link = models.TextField(blank=True, default="", help_text="online: the meeting's link")
    meet_demo = models.BooleanField(default=False, help_text="online: a demonstration link (no Google account connected)")
    meet_state = models.TextField(blank=True, default="", help_text="online, after the meeting: WAIT (its transcript is "
                                  "looked for) | DONE (reviewed) | NONE (no transcript came)")
    meet_checked_at = models.DateTimeField(null=True, blank=True, help_text="online: the transcript last looked for")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "hr_interview_invite"
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(condition=models.Q(status__in=InviteStatus.values), name="hr_interview_invite_status"),
            models.UniqueConstraint(fields=["candidate"], condition=models.Q(status__in=OPEN_INVITE),
                                    name="hr_interview_invite_one_open"),
            models.CheckConstraint(condition=models.Q(mode__in=Format.values), name="hr_interview_invite_mode"),
            models.CheckConstraint(condition=models.Q(meet_state__in=MEET_STATES), name="hr_interview_invite_meet_state"),
        ]
        indexes = [models.Index(fields=["status", "updated_at"], name="hr_interview_invite_queue"),
                   models.Index(fields=["mode", "meet_state", "day"], name="hr_interview_invite_meet")]


__all__ = ["Format", "InviteStatus", "InterviewInvite", "Origin", "Decision", "OutreachMode", "RecruitingSettings", "CandidateCard", "BotChat", "InterviewSession",
           "InterviewAnswer", "SourceKind", "SourcingSource", "OutreachContact", "OutreachStatus", "OutreachMessage",
           "RecruitingEvent", "RecruiterLessonStatus", "RecruiterLesson"]
