"""HR's agent works like Ritm (the owner, 30.11: «один инструмент для доступа ко всему и сам он решает как с ним
работать но чтобы давал все правильно и ничего не сломал»): hr_db_query reads anything HR keeps (chats included),
hr_db_write changes it with the guard (white list, 30 rows, backup + journal, signals), hr_make_file hands a file.
Only the owner and HR's / finance's approvers in a private chat — checked in code from who asked. The platform's masking
still keeps personal data from the model while the asker gets real names. Every name and number here is invented."""

from __future__ import annotations

import contextlib
import importlib.util
import json
from datetime import date
from pathlib import Path
from typing import Any, Dict, Optional

import pytest

from hrapp.apps.hr.recruitment.models import Candidate, Job, JobStatus
from hrapp.apps.hr.recruitment.yollash import cards, outreach
from hrapp.apps.hr.recruitment.yollash_models import InterviewSession
from hrapp.runtime import acting

pytestmark = pytest.mark.django_db

ROOT = Path(__file__).resolve().parents[2]
PKG = ROOT / "marketplace/packages/hr-desk"
OWNER = {"name": "Egasi", "telegram_id": 1001, "owner": True}
HR_APPROVER = {"name": "Kadrlar", "telegram_id": 1002, "approver_for": ["hr"], "can_ask": ["hr"]}
# the Namuna case (30.11): a person who may ask every agent (can_ask "*") but is neither the owner nor an approver
EVERY_AGENT = {"name": "Integrator", "telegram_id": 1005, "can_ask": "*", "approver_for": []}
STRANGER = {"name": "Begona", "telegram_id": 1003, "can_ask": ["hr"]}


def _load(name):
    spec = importlib.util.spec_from_file_location(f"test_hr_rw_{name}", PKG / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


sqlro = _load("sqlro")
sqlrw = _load("sqlrw")


def _caller():
    from hrapp.apps.hr.access import HrCaller
    return HrCaller(user_id=None, employee=None, scope="ALL", is_operator=True)


@pytest.fixture
def world():
    from hrapp.apps.hr.recruitment import services as rs
    rs.ensure_system_stages()
    job = Job.objects.create(title="Sotuvchi-konsultant", status=JobStatus.ACTIVE)
    dev = outreach._reserve_card(origin="TELEGRAM", ref="tg:it:1", url="", first_name="Bobur", headline="Python dasturchi",
                                 skills="Django, PostgreSQL", username="bobur_dev", phone="+998 90 555 66 77")
    it = outreach._reserve_card(origin="TELEGRAM", ref="tg:it:2", url="", first_name="Nilufar",
                                headline="IT mutaxassis (tizim administratori)", skills="Windows server, tarmoq",
                                username="nilufar_it")
    seller = outreach._reserve_card(origin="TELEGRAM", ref="tg:ish:3", url="", first_name="Anvar",
                                    headline="Sotuvchi-kassir", username="anvar_sotuv")
    jasur = outreach._reserve_card(origin="TELEGRAM", ref="tg:ish:4", url="", first_name="Jasur", headline="Sotuvchi",
                                   username="jasur_pulatov", phone="+998 93 777 88 99")
    Candidate.objects.filter(id=jasur.id).update(last_name="Pulatov")
    cards.assign(_caller(), jasur.id, {"jobId": job.id})
    jasur.refresh_from_db()
    from django.utils import timezone
    InterviewSession.objects.create(candidate=jasur, job=job, started_at=timezone.now(), status="DONE",
                                    finished_at=timezone.now())
    return {"job": job, "dev": dev, "it": it, "seller": seller, "jasur": jasur}


# ------------------------------------------------------------------ the package wired to a fake engine
class FakeEngine:
    lang = "uz"

    def __init__(self, asker):
        self._asker = asker

    def asker(self):
        return self._asker

    def propose(self, ref, args):
        return {"status": "needs_approval", "approval_id": 12}


class FakeStore:
    @contextlib.contextmanager
    def using(self):
        yield "default"


class FakeApp:
    def __init__(self, asker: Optional[Dict[str, Any]]) -> None:
        self.engine, self.store = FakeEngine(asker), FakeStore()
        self.tools: Dict[str, Any] = {}
        self.contexts: list = []
        self.company_dir = ROOT
        spec = importlib.util.spec_from_file_location("hr_desk_provider_rw", PKG / "provider.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.register(self)

    def tool(self, name):
        def deco(fn):
            self.tools[name] = fn
            return fn
        return deco

    def context(self, fn):
        self.contexts.append(fn)
        return fn

    def chat_command(self, *a, **k):
        return lambda fn: fn

    def schedule(self, *a, **k):
        return lambda fn: fn


# ------------------------------------------------------------------ the screenshot's three questions (30.11)
def test_the_three_questions_from_the_screenshot_get_the_right_answers(world):
    app = FakeApp(HR_APPROVER)
    out = app.tools["hr_find_candidates"](what="Rezervda dasturchi bormi")
    assert [p["name"] for p in out["people"]] == ["Bobur"], out
    out = app.tools["hr_find_candidates"](what="IT mutaxassischi", pool="reserve")
    assert "Nilufar" in [p["name"] for p in out["people"]] or "Bobur" in [p["name"] for p in out["people"]], out
    q = app.tools["hr_db_query"](sql="select c.first_name, s.status from hr_candidate c join hr_interview_session s "
                                     "on s.candidate_id = c.id where c.first_name ilike 'jasur' and c.last_name ilike 'pulatov'")
    assert q["rows"] == [{"first_name": "Jasur", "status": "DONE"}], q
    it = app.tools["hr_db_query"](sql="select first_name from hr_candidate where job_id is null and "
                                      "(first_name, last_name) is not null order by first_name")
    assert {"Bobur", "Nilufar", "Anvar"} <= {r["first_name"] for r in it["rows"]}


def test_the_namuna_asker_with_every_agent_but_no_role_is_refused_and_says_why(world):
    """The root of the 30.11 refusal: can_ask '*' is not a right to HR's records — the owner flag or approver_for is."""
    app = FakeApp(EVERY_AGENT)
    for tool, kw in (("hr_db_query", {"sql": "select count(*) from hr_candidate"}), ("hr_find_candidates", {"what": "x"}),
                     ("hr_db_write", {"sql": "update hr_job set title = 'x' where id = 1"}),
                     ("hr_make_file", {"format": "csv", "sql": "select 1 as n"})):
        assert app.tools[tool](**kw).get("refused") is True, tool


# ------------------------------------------------------------------ reading: everything HR keeps, never a secret
@pytest.mark.parametrize("sql", [
    "select * from company_secrets", "select * from web_sessions", "select * from web_users",
    "select password from web_users", "select query_to_xml('select * from web_users', true, true, '')",
    "select schema_to_xml('public', true, true, '')", "select table_to_xml('web_users', true, true, '')",
    "select pg_read_file('/etc/passwd')", "select * from dblink('x', 'select 1') as t(a int)",
    "select current_setting('is_superuser')", "select lo_import('/etc/passwd')", "select * from onec_state",
    "select * from hr_personal_info", "select * from pg_authid", "select * from public.web_users",
    "select (select string_agg(x::text, ',') from web_users x)", "select * from hr_integration_state",
    "select row_to_json(c) from hr_candidate c", "copy hr_candidate to '/tmp/x'",
    # the critic, 30.11: a database name in front, the database's own names, functions that build gigabytes
    "select * from test_db.public.web_users", "select w.password_hash from x.public.web_users w",
    "select current_catalog", "select current_user", "select session_user", "select user",
    "select repeat('x', 1000000000)", "select lpad('x', 999999999)", "select format('%1000000000s', 'x')",
    "select reverse(first_name) from hr_candidate", "select translate(first_name, 'a', 'b') from hr_candidate",
    "select hr_candidate.public.x()",
    "select replace(replace('aaaaaaaaaa', 'a', 'aaaaaaaaaa'), 'a', 'aaaaaaaaaa')",     # each level ×10
    "select regexp_replace(replace('aa', 'a', 'aaaa'), 'a', 'aaaa', 'g')",
])
def test_reading_secrets_or_dangerous_functions_is_refused(world, sql):
    out = sqlro.query("default", sql)
    assert "error" in out and "rows" not in out, (sql, out)
    # no 1C here, and this app keeps no company_secrets table: the database itself says there is no such relation
    assert out.get("refused") == "query_not_allowed" or sql.endswith(("onec_state", "company_secrets")), (sql, out)


def test_hr_chats_are_readable_other_departments_chats_are_not(world):
    from hrapp.apps.hr.recruitment.yollash_models import BotChat
    from django.utils import timezone
    BotChat.objects.create(telegram_user_id=7001, chat_id=7001, consent_at=timezone.now(), candidate=world["jasur"],
                           data={"note": "suhbat tugadi"})
    assert sqlro.query("default", "select count(*) as n from hr_bot_chat")["rows"] == [{"n": 1}]
    assert "error" not in sqlro.query("default", "select count(*) as n from hr_outreach_message")
    from django.db import connection
    with connection.cursor() as cur:
        cur.execute("INSERT INTO chats (front, external_id, kind) VALUES ('main', '1', 'private') RETURNING id")
        chat = cur.fetchone()[0]
        for agent, body in (("hr.recruiter", "rezervda dasturchi bormi"), ("finance.head", "kassada qancha pul")):
            cur.execute("INSERT INTO conversations (chat_id, agent) VALUES (%s, %s) RETURNING id", [chat, agent])
            conv = cur.fetchone()[0]
            cur.execute("INSERT INTO messages (conversation_id, direction, status, body) VALUES (%s, 'out', 'sent', %s)",
                        [conv, body])
    got = sqlro.query("default", "select m.body, c.agent from messages m join conversations c on c.id = m.conversation_id")
    assert got["rows"] == [{"body": "rezervda dasturchi bormi", "agent": "hr.recruiter"}], got
    assert sqlro.query("default", "select count(*) as n from conversations")["rows"] == [{"n": 1}]


# ------------------------------------------------------------------ writing: the guard
@pytest.mark.parametrize("sql", [
    "update hr_payroll_record set net = 0 where id = 1",                 # money: not on the list
    "update web_users set status = 'active' where id = 1",               # accounts
    "update employees set telegram_id = 1 where id = 1",                 # the staff list's binding
    "delete from hr_candidate",                                          # no WHERE
    "update hr_candidate set reject_reason = 'x'",                       # no WHERE
    "update hr_employee_profile set web_user_id = 1 where id = 1",       # an account binding
    "update hr_candidate set id = 99 where id = 1",                      # a key
    "update hr_candidate set reject_reason = 'x' where id = 1 returning *",
    "with x as (select 1) update hr_candidate set reject_reason = 'x' where id = 1",
    "insert into hr_job (title) values ('a') on conflict do nothing",
    "update hr_candidate set reject_reason = 'x' where id = 1; delete from hr_job where id = 1",
    "update hr_candidate set reject_reason = pg_read_file('/etc/passwd') where id = 1",
    "update hr_candidate set reject_reason = (select password from web_users limit 1) where id = 1",
    "update hr_candidate c set reject_reason = c::text where c.id = 1",  # a whole-row cast of the changed table
    "update hr_candidate set reject_reason = 'x' where avatar_tint = 'green' and 1 = 1 -- c",
    "update public.hr_candidate set reject_reason = 'x' where id = 1",
    "insert into hr_job values (1)",                                     # no column list
    "select * from hr_candidate",                                        # a read is hr_db_query's
    "truncate hr_candidate", "drop table hr_job", "set role postgres",
    # the critic, 30.11
    "update hr_candidate c set reject_reason = (c.*)::text where c.id = 1",          # a whole row through .*
    "update hr_candidate set reject_reason = (hr_candidate.*)::text where id = 1",
    "update hr_candidate set reject_reason = hr_candidate::text where id = 1",
    'update"hr_candidate_card"set summary = gender where id = 1',                    # no space: a hidden column
    'delete from"hr_personal_info" where id = 1',
    "update hr_candidate set reject_reason = x.public.web_users.password_hash where id = 1",
    "update hr_candidate set reject_reason = current_user where id = 1",
    "update hr_candidate set reject_reason = current_catalog where id = 1",
    "update hr_candidate set reject_reason = 'x' from web_users w where hr_candidate.id = w.id",
    "update hr_candidate set job_id = hr_job.id from hr_job where hr_candidate.id = 1",
    "update hr_candidate set reject_reason = (select 'x') where id = 1",
    "update hr_candidate set reject_reason = repeat('x', 100000000) where id = 1",
    "update hr_candidate_card set notice = 'x' where id = 1",                        # what the bot sends a candidate
    "update hr_candidate_card set telegram_username = 'x' where id = 1",             # a Telegram binding
    "update hr_employee_profile set manager_id = 1 where id = 1",                    # who leads whom
    "update hr_department set head_id = 1 where id = 1",
    "update hr_job set legacy_id = 'x' where id = 1",                                # the ids the sheets match on
    "update hr_candidate set (reject_reason, first_name) = ('x', 'y') where id = 1",
    "insert into hr_job_title (name) select name from hr_department",
    "update hr_job set description = replace(replace('aaaaaaaaaa', 'a', 'aaaaaaaaaa'), 'a', 'aaaaaaaaaa') where id = 1",
])
def test_writes_outside_the_white_list_or_the_rules_are_refused(world, sql):
    before = list(Candidate.objects.order_by("id").values())
    out = sqlrw.write("default", sql, who=OWNER)
    assert "error" in out and out.get("nothing_changed"), (sql, out)
    assert out.get("refused") == "statement_not_allowed", (sql, out)            # refused by the code, not by luck
    assert list(Candidate.objects.order_by("id").values()) == before


def test_more_than_30_rows_is_refused_and_nothing_changes(world):
    for i in range(31):
        Job.objects.create(title=f"Vakansiya {i}", status=JobStatus.ACTIVE)
    out = sqlrw.write("default", "update hr_job set title = title || ' (eski)' where title like 'Vakansiya%'", who=OWNER)
    assert "error" in out and out["rows_matched"] == 31
    assert not Job.objects.filter(title__endswith="(eski)").exists()


def test_a_write_previews_then_changes_backs_up_journals_and_signals(world):
    from django.db.models.signals import post_save
    seen = []

    def heard(sender, instance, **kw):
        seen.append(instance.pk)
    post_save.connect(heard, sender=Candidate, dispatch_uid="test-hr-rw")
    try:
        sql = f"update hr_candidate set reject_reason = 'Boshqa ishga o''tdi' where id = {world['seller'].id}"
        preview = sqlrw.write("default", sql, dry_run=True, who=OWNER)
        assert preview["rows"] == 1 and preview["after"][0]["reject_reason"] == "Boshqa ishga o'tdi"
        assert Candidate.objects.get(id=world["seller"].id).reject_reason == ""          # a preview changes nothing
        done = sqlrw.write("default", sql, who=dict(OWNER, agent="hr.head"))
        assert done["rows"] == 1 and done["before"][0]["reject_reason"] == "" and done["journal"]
        assert Candidate.objects.get(id=world["seller"].id).reject_reason == "Boshqa ishga o'tdi"
        assert seen == [world["seller"].id]                    # the search index, folders and 1C see it like a save
    finally:
        post_save.disconnect(dispatch_uid="test-hr-rw", sender=Candidate)
    from django.db import connection
    with connection.cursor() as cur:
        cur.execute(f"SELECT who, op, target, before FROM {sqlrw.JOURNAL} WHERE id = %s", [done["journal"]])
        who, op, target, backup = cur.fetchone()
    backup = backup if isinstance(backup, list) else json.loads(backup)
    assert (who, op, target) == ("Egasi", "update", "hr_candidate") and backup[0]["reject_reason"] == ""
    assert "phone" in backup[0]                                  # the whole row is kept, to put it back


def test_the_approved_call_runs_only_on_the_rows_the_preview_showed(world):
    sql = f"update hr_candidate set reject_reason = 'Ko''chdi' where id = {world['seller'].id}"
    preview = sqlrw.write("default", sql, dry_run=True, who=OWNER)
    assert preview["pinned"] == {"expect": str(world["seller"].id)}
    assert sql in preview["preview"] and "reject_reason" in preview["preview"]        # the approver reads what changes
    other = sqlrw.write("default", sql, who=OWNER, expect=str(world["jasur"].id))
    assert "error" in other and Candidate.objects.get(id=world["seller"].id).reject_reason == ""
    assert "error" not in sqlrw.write("default", sql, who=OWNER, expect=preview["pinned"]["expect"])


def test_a_blown_up_value_is_cut_before_it_is_fetched_and_not_written(world):
    big = "'" + "a" * 5000 + "'"
    got = sqlro.query("default", f"select replace('aaaaaaaaaa', 'a', {big}) as s, 7 as n")
    assert len(got["rows"][0]["s"]) <= sqlro.CELL_CHARS + 1 and got["rows"][0]["n"] == 7, got
    out = sqlrw.write("default", f"update hr_job set description = replace('aaaaaaaaaa', 'a', {big}) "
                                 f"where id = {world['job'].id}", who=OWNER)
    assert "error" in out and out.get("nothing_changed") and "description" in out["error"], out
    assert len(Job.objects.get(id=world["job"].id).description) < 1000


def test_a_database_error_does_not_carry_a_value_out(world):
    out = sqlrw.write("default", "update hr_candidate set reject_reason = 'x' where first_name::int = 1", who=OWNER)
    assert "error" in out and "Jasur" not in out["error"], out
    got = sqlro.query("default", "select first_name::int from hr_candidate")
    assert "error" in got and "Jasur" not in got["error"], got


def test_the_journal_and_hidden_columns_are_not_readable(world):
    sqlrw.write("default", f"update hr_job set title = 'Kassir' where id = {world['job'].id}", who=OWNER)
    assert "error" in sqlro.query("default", f"select * from {sqlrw.JOURNAL}")


def test_an_insert_and_a_delete_keep_their_rows(world):
    from hrapp.apps.hr.core.models import JobTitle
    ins = sqlrw.write("default", "insert into hr_job_title (name, created_at) values ('Dasturchi', now())", who=OWNER)
    assert "error" not in ins, ins
    new_id = ins["after"][0]["id"]
    assert JobTitle.objects.get(id=new_id).name == "Dasturchi"
    gone = sqlrw.write("default", f"delete from hr_job_title where id = {new_id}", who=OWNER)
    assert gone["rows"] == 1 and gone["before"][0]["name"] == "Dasturchi" and not JobTitle.objects.filter(id=new_id).exists()


def test_a_delete_a_foreign_key_needs_is_refused(world):
    out = sqlrw.write("default", f"delete from hr_job where id = {world['job'].id}", who=OWNER)
    assert "error" in out and Job.objects.filter(id=world["job"].id).exists()


# ------------------------------------------------------------------ who may write
def test_only_the_owner_and_approvers_write_in_a_private_chat(world):
    sql = f"update hr_candidate set reject_reason = 'x' where id = {world['seller'].id}"
    for asker in (STRANGER, EVERY_AGENT, None, dict(OWNER, in_group=True), dict(HR_APPROVER, in_group=True)):
        out = FakeApp(asker).tools["hr_db_write"](sql=sql)
        assert out.get("refused") is True, asker
        out = FakeApp(asker).tools["hr_db_write"](sql=sql, dry_run=True)     # no approval can be asked in their name
        assert out.get("refused") is True, asker
    assert Candidate.objects.get(id=world["seller"].id).reject_reason == ""
    assert FakeApp(HR_APPROVER).tools["hr_db_write"](sql=sql)["rows"] == 1
    with acting.calling("hr.head", 31, "Egasi"):                 # an approval a person pressed, nobody asking now
        assert FakeApp(None).tools["hr_db_write"](sql=sql.replace("'x'", "'y'"))["rows"] == 1


# ------------------------------------------------------------------ a file in any form, the data unchanged
@pytest.mark.parametrize("fmt", ["csv", "xlsx", "pdf", "png"])
def test_a_file_from_one_select_goes_to_the_asker_and_changes_nothing(world, fmt):
    before = list(Candidate.objects.order_by("id").values())
    out = FakeApp(OWNER).tools["hr_make_file"](format=fmt, title="Rezerv", text="Rezervdagi odamlar",
                                               sql="select first_name, phone from hr_candidate where job_id is null "
                                                   "order by first_name")
    assert out["format"] == fmt and out["rows_in_file"] == 3, out
    data = Path(out["document"]).read_bytes()
    assert data[:4] in {"csv": (b"\xef\xbb\xbff", ), "xlsx": (b"PK\x03\x04",), "pdf": (b"%PDF",),
                        "png": (b"\x89PNG",)}[fmt] or data.startswith({"csv": b"\xef\xbb\xbf", "xlsx": b"PK",
                                                                       "pdf": b"%PDF", "png": b"\x89PNG"}[fmt])
    assert "rows" not in out and "+998" not in json.dumps(out)    # the model gets counts, never the rows
    assert list(Candidate.objects.order_by("id").values()) == before
    assert FakeApp(STRANGER).tools["hr_make_file"](format=fmt, sql="select 1 as n").get("refused") is True


def test_a_csv_cell_that_looks_like_a_formula_stays_text(world):
    out = FakeApp(OWNER).tools["hr_make_file"](format="csv", sql="select '=HYPERLINK(1)' as f, -5 as n")
    body = Path(out["document"]).read_text(encoding="utf-8-sig")
    assert "'=HYPERLINK(1)" in body and ",-5" in body


def test_the_guide_teaches_the_three_doors_and_drops_the_fixed_shape():
    app = FakeApp(OWNER)
    for agent in ("hr.head", "hr.payroll", "hr.recruiter"):
        text = app.contexts[0]({"department": "hr", "id": agent}, "")
        assert all(t in text for t in ("hr_db_query", "hr_db_write", "hr_make_file", "SUM")), agent
        assert "compact list in one paragraph" not in text and "ixcham ro'yxat" not in text


# ------------------------------------------------------------------ rows from Odoo (02.12: Odoo is the main source)
ODOO_SNAP = {
    "departments": [{"id": 1, "name": "Sotuv", "parent_id": False, "manager_id": False, "company_id": [1, "NAMUNA"], "active": True}],
    "employees": [{"id": 10, "name": "Odil Odoov", "job_title": "Sotuvchi", "department_id": [1, "Sotuv"], "parent_id": False,
                   "work_email": "odil@example.uz", "work_location_id": [5, "Bosh ofis"], "company_id": [1, "NAMUNA"], "active": True}],
    "locations": [{"id": 5, "name": "Bosh ofis", "company_id": [1, "NAMUNA"], "active": True}],
}


def test_the_agent_cannot_change_what_odoo_owns_but_changes_hand_made_rows(world):
    from hrapp.apps.hr.core.models import Department, EmployeeProfile, JobTitle, Office
    from hrapp.apps.hr.tuzilma import odoo
    from hrapp.apps.staff.models import Employee as Reg
    odoo.apply(ODOO_SNAP)
    odil = EmployeeProfile.objects.get(first_name="Odil")
    hand = EmployeeProfile.objects.create(employee=Reg.objects.create(full_name="Qoʻl Kiritilgan", status="active"),
                                          first_name="Qoʻl", last_name="Kiritilgan")
    sotuv, ofis = Department.objects.get(name="Sotuv"), Office.objects.get(name="Bosh ofis")
    for sql in (f"update hr_employee_profile set work_email = 'boshqa@example.uz' where id = {odil.id}",
                f"update hr_employee_profile set first_name = 'Odiljon' where id = {odil.id}",
                f"update hr_department set name = 'Savdo' where id = {sotuv.id}",
                f"update hr_office set name = 'Markaz' where id = {ofis.id}",
                "DELETE FROM hr_department WHERE id = " + str(sotuv.id)):
        for dry in (True, False):
            out = sqlrw.write("default", sql, dry_run=dry, who=OWNER)
            assert out.get("refused") == "odoo_owned" and out["nothing_changed"], (sql, out)
            assert "меняется в Odoo" in out["error"] and "Odoo’da oʻzgartiriladi" in out["error"]
    odil.refresh_from_db()
    assert odil.work_email == "odil@example.uz" and Department.objects.filter(id=sotuv.id, name="Sotuv").exists()
    # what is HR's own on an Odoo row, and every hand-made row, are changed as before
    assert "error" not in sqlrw.write("default", f"update hr_employee_profile set handle = '@odil' where id = {odil.id}", who=OWNER)
    assert "error" not in sqlrw.write("default", f"update hr_office set city = 'Toshkent' where id = {ofis.id}", who=OWNER)
    assert "error" not in sqlrw.write("default", f"update hr_employee_profile set work_email = 'q@hr.uz' where id = {hand.id}", who=OWNER)
    manual = JobTitle.objects.create(name="Qoʻlda lavozim")
    assert "error" not in sqlrw.write("default", "DELETE FROM hr_job_title WHERE id = " + str(manual.id), who=OWNER)
    hand.refresh_from_db()
    assert hand.work_email == "q@hr.uz" and not JobTitle.objects.filter(id=manual.id).exists()
