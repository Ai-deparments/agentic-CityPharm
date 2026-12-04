"""Who is told of an approval and who may decide it (docs/permissions.md → Approvals). An approval belongs to the
department of the agent that asked (unless the company named that agent's approver): the person whose question made it
confirms it themselves when they may decide it; otherwise that department's own approvers are told, each privately, and
the first press decides. The owner and holders of "*" are not pinged, yet see and decide everything. Nobody like that:
as before, the approver in the plan (its group, else the owner)."""

from __future__ import annotations

import json
from datetime import datetime

import pytest

from agentco import roles
from agentco.bundle import client_org
from agentco.catalog import load_catalog
from agentco.resolver import resolve
from agentco.runtime.api import CompanyAPI, FrontError
from agentco.runtime.engine import Engine
from agentco.runtime.llm import ScriptedLLM
from agentco.runtime.telegram import TelegramError, TelegramGateway
from agentco.schema import CompanyConfig
from agentco.switch import read_company, write_company
from test_attendance_checkin import now  # noqa: F401 (a fixture)
from test_permissions import DIRECTOR, HR, MARKET, OWNER, PEOPLE
from test_roles import employee
from test_staff import setup_company
from test_work_hours import NINE_FIVE, TEN_SIX, history

NODIRA, MALIKA = 7, 8                     # an HR approver in `people:`; one known only through the staff list and a role
CHANGE = {"tool": "staff:set_work_hours", "input": {"employee": "Aziz Karimov", "start": "10:00", "end": "18:00"}}


@pytest.fixture(autouse=True)
def machine(tmp_path, monkeypatch):
    from agentco import service
    monkeypatch.setattr(service, "STATE_DIR", tmp_path / "state")


def hr_company(tmp_path, script, approvers=True, head_authority=None, approvals=None, masking=True):
    """Demo Burger with its staff list and Aziz Karimov on it (09:00–17:00); Dilshod decides every department's
    approvals ("*"); with `approvers`, Nodira (`people:`) and Malika (staff list, role "HR rahbari") approve for HR.
    `head_authority`: the HR head's authority as company.yaml sets it; `approvals`: company.yaml `approvals:`. The
    main bot sends approvals. `masking=False`: the model reads people's names (tests that read whom the agent was
    told it went to; masking itself: tests/test_masking.py)."""
    page, folder, first, _, _ = setup_company(tmp_path)
    header, data = read_company(folder / "company.yaml")
    people = [dict(p) for p in PEOPLE]
    people[DIRECTOR - 1]["approver_for"] = ["*"]
    if approvers:
        people.append({"name": "Nodira", "telegram_id": NODIRA, "role": "HR direktori", "can_ask": ["hr"],
                       "approver_for": ["hr"]})
    data["people"] = people
    if head_authority:
        data["departments"]["hr"] = {"enabled": True, "agents": {"head": {"authority": head_authority}}}
    if approvals is not None:
        data["approvals"] = approvals
    if not masking:
        data["privacy"] = {"masking": False}
    write_company(folder / "company.yaml", header, data)
    if approvers:
        rid = roles.save(folder, None, {"name": {"en": "HR lead", "uz": "HR rahbari"}, "can_ask": ["hr"],
                                        "approver_for": ["hr"]})[0]
        employee(first, "Malika Usmonova", MALIKA, [rid])
    plan = resolve(load_catalog(MARKET), CompanyConfig(**read_company(folder / "company.yaml")[1]))
    assert plan.ok, plan.errors
    org = json.loads(json.dumps(client_org(plan), default=str))
    engine = Engine(org, ScriptedLLM(script), first.store, company_dir=folder, packages_path=[])
    api = CompanyAPI(engine, folder, owner_chat=str(OWNER))
    gw = TelegramGateway(engine, "token", owner_chat=str(OWNER), api=api)
    gw.me, sent = {"username": "demo_bot"}, []
    gw.call = lambda method, **p: sent.append((method, p)) or {"message_id": len(sent)}
    engine.notifier, engine.approval_notifier = gw.notify, gw.notify_approval
    aziz = page.add({"full_name": "Aziz Karimov", "position": "Sotuvchi", "branch": "chilonzor",
                     "schedule": NINE_FIVE}, "en")["employee"]
    return api, engine, gw, sent, aziz, plan


def told(sent):
    """The chats an approval notice (with its buttons) went to, in order."""
    return [str(p["chat_id"]) for m, p in sent if m == "sendMessage" and "approve:" in json.dumps(p.get("reply_markup"))]


def press(gw, n, uid, data):
    gw.handle_updates([{"update_id": n, "callback_query": {
        "id": f"cb-{n}", "from": {"id": uid, "first_name": f"P{uid}"}, "data": data,
        "message": {"message_id": 500 + n, "chat": {"id": uid, "type": "private"}}}}], wait=True)


def said_to(sent, uid):
    return [p["text"] for m, p in sent if m == "sendMessage" and str(p["chat_id"]) == str(uid)]


def tool_result(engine):
    return json.loads(engine.llm.calls[-1]["messages"][-1]["content"][0]["content"])


def test_an_hr_approver_who_asks_confirms_their_own_request_and_nobody_else_is_told(tmp_path, now):
    now(datetime(2026, 10, 15, 11, 0))
    api, engine, gw, sent, aziz, plan = hr_company(tmp_path, [CHANGE, "Tasdiqlashingiz uchun yubordim."])
    assert plan.agents["hr.head"].authority["approver"] == "leadership.coo"        # its manager, as before
    nodira = api.person(telegram_id=NODIRA)
    api.ask("main", "Aziz Karimovni 10-18 ga o'tkaz", person=nodira, agent="hr.head")
    result = tool_result(engine)
    assert result["status"] == "needs_approval" and "the person you are working for" in result["message"]
    assert told(sent) == [str(NODIRA)]                                              # only her, in her own chat
    assert said_to(sent, OWNER) == [] and said_to(sent, DIRECTOR) == [] and said_to(sent, MALIKA) == []
    (waiting,) = engine.store.pending_approvals()
    assert waiting["approver"] == "leadership.coo"
    notice = said_to(sent, NODIRA)[0]
    assert "09:00–17:00 → 10:00–18:00, 15.10.2026 dan" in notice                    # exactly what will happen
    press(gw, 1, NODIRA, f"approve:{waiting['id']}")
    assert said_to(sent, NODIRA)[-1].startswith(f"#{waiting['id']} tasdiqlandi.\n✅ Bajarildi: Aziz Karimov")
    assert [r["hours"] for r in history(engine, aziz["id"])] == [NINE_FIVE, TEN_SIX]
    assert said_to(sent, OWNER) == []                                               # the owner was never pinged
    requested = [json.loads(r["detail"]) for r in engine.store.query(
        "SELECT detail FROM audit WHERE kind = 'approval_requested'")]
    assert requested == [{"id": waiting["id"], "tool": "staff:set_work_hours", "approver": "leadership.coo",
                          "told": ["Nodira"]}]
    decided = engine.store.query("SELECT agent, detail FROM audit WHERE kind = 'approval_decided'")
    assert decided[0]["agent"] == "Nodira" and json.loads(decided[0]["detail"])["approved"] is True


def test_hr_staffs_request_goes_to_the_hr_approvers_and_the_first_press_decides(tmp_path, now):
    now(datetime(2026, 10, 15, 11, 0))
    later = {"tool": "staff:set_work_hours", "input": {"employee": "Aziz Karimov", "start": "10:00", "end": "19:00",
                                                       "from_date": "2026-10-20"}}
    api, engine, gw, sent, aziz, _ = hr_company(tmp_path, [CHANGE, "Yubordim.", later, "Yubordim."], masking=False)
    hr = api.person(telegram_id=HR)                                                 # Aziz: may ask HR, decides nothing
    api.ask("main", "Aziz Karimovni 10-18 ga o'tkaz", person=hr, agent="hr.head")
    assert "Nodira, Malika Usmonova" in tool_result(engine)["message"]
    assert told(sent) == [str(NODIRA), str(MALIKA)]                                 # not the owner, not Dilshod ("*")
    assert said_to(sent, OWNER) == [] and said_to(sent, DIRECTOR) == [] and said_to(sent, HR) == []
    (first,) = engine.store.pending_approvals()
    for uid in (NODIRA, MALIKA, DIRECTOR, OWNER):                                   # each may decide it
        assert [a["id"] for a in api.pending("main", api.person(telegram_id=uid))] == [first["id"]]
    assert api.pending("main", hr) == []
    press(gw, 1, MALIKA, f"approve:{first['id']}")                                  # the first press decides
    assert said_to(sent, MALIKA)[-1].startswith(f"#{first['id']} tasdiqlandi.\n✅ Bajarildi")
    press(gw, 2, NODIRA, f"approve:{first['id']}")                                  # the other's button: already decided
    assert said_to(sent, NODIRA)[-1] == f"#{first['id']} so'rovi kutilayotganlar orasida yo'q."
    assert [r["changed_by"] for r in history(engine, aziz["id"])][-1] == f"agent:hr.head approval #{first['id']}"

    api.ask("main", "Aziz Karimovni 20-oktabrdan 10-19 qil", person=hr, agent="hr.head")
    (second,) = engine.store.pending_approvals()
    with pytest.raises(FrontError) as refused:
        api.decide("main", hr, second["id"], True)
    assert refused.value.code == "approval_denied"
    out = api.decide("main", api.person(telegram_id=DIRECTOR), second["id"], True)   # "*" decides without being told
    assert out.startswith(f"#{second['id']} tasdiqlandi.\n✅ Bajarildi: Aziz Karimov ish vaqti 20.10.2026 dan")
    assert said_to(sent, OWNER) == [] and said_to(sent, DIRECTOR) == []


def test_an_asker_the_bot_cannot_reach_is_passed_over_for_the_departments_approvers(tmp_path, now):
    now(datetime(2026, 10, 15, 11, 0))
    api, engine, gw, sent, aziz, _ = hr_company(tmp_path, [CHANGE, "Yubordim."], masking=False)
    send = gw.call

    def call(method, **p):                                                      # Nodira never opened the bot privately
        if method == "sendMessage" and str(p.get("chat_id")) == str(NODIRA):
            raise TelegramError(method, "Forbidden: bot can't initiate conversation with a user", 403)
        return send(method, **p)
    gw.call = call
    api.ask("main", "Aziz Karimovni 10-18 ga o'tkaz", person=api.person(telegram_id=NODIRA), agent="hr.head")
    assert told(sent) == [str(MALIKA)] and said_to(sent, OWNER) == []
    assert "Sent to Malika Usmonova for approval" in tool_result(engine)["message"]
    failed = [json.loads(r["detail"]) for r in engine.store.query("SELECT detail FROM audit WHERE kind = 'notify_failed'")]
    assert [f["to"] for f in failed] == [str(NODIRA)]


def test_without_an_hr_approver_the_request_goes_where_it_went_before(tmp_path, now):
    now(datetime(2026, 10, 15, 11, 0))
    api, engine, gw, sent, aziz, _ = hr_company(tmp_path, [CHANGE, "Yubordim."], approvers=False)
    api.ask("main", "Aziz Karimovni 10-18 ga o'tkaz", person=api.person(telegram_id=HR), agent="hr.head")
    assert told(sent) == [str(OWNER)]                                               # the COO has no group: the owner
    assert "Sent to leadership.coo for approval" in tool_result(engine)["message"]
    (waiting,) = engine.store.pending_approvals()
    assert api.decide("main", api.person(telegram_id=OWNER), waiting["id"], True).startswith(
        f"#{waiting['id']} tasdiqlandi.\n✅")


def test_an_approver_the_company_named_keeps_its_approvals(tmp_path, now):
    now(datetime(2026, 10, 15, 11, 0))
    api, engine, gw, sent, aziz, plan = hr_company(tmp_path, [CHANGE, "Yubordim."],
                                                   head_authority={"level": "propose", "approver": "owner"})
    assert plan.agents["hr.head"].authority == {"level": "propose", "spend_limit_uzs": 0, "approver": "owner"}
    assert plan.agents["hr.payroll"].authority["approver_default"] is True          # the others: their department's
    nodira = api.person(telegram_id=NODIRA)
    api.ask("main", "Aziz Karimovni 10-18 ga o'tkaz", person=nodira, agent="hr.head")
    assert told(sent) == [str(OWNER)]                                               # still the owner, even for her
    (waiting,) = engine.store.pending_approvals()
    for uid in (NODIRA, MALIKA, DIRECTOR):
        assert not api.can_decide(api.person(telegram_id=uid), waiting)
    with pytest.raises(FrontError):
        api.decide("main", nodira, waiting["id"], True)
    assert api.decide("main", api.person(telegram_id=OWNER), waiting["id"], True).startswith(
        f"#{waiting['id']} tasdiqlandi.")


def test_a_person_who_approves_for_hr_decides_the_hr_heads_approvals_as_well_as_its_teams(tmp_path):
    api, engine, gw, sent, aziz, _ = hr_company(tmp_path, ["OK"])
    nodira, malika, hr = (api.person(telegram_id=uid) for uid in (NODIRA, MALIKA, HR))
    for agent, approver in (("hr.head", "leadership.coo"), ("hr.payroll", "hr.head")):
        approval = {"agent": agent, "approver": approver}
        assert api.can_decide(nodira, approval) and api.can_decide(malika, approval) and not api.can_decide(hr, approval)
    marketing = {"agent": "marketing.head", "approver": "leadership.coo"}
    assert not api.can_decide(nodira, marketing)                                    # another department's: no
    assert api.can_decide(api.person(telegram_id=DIRECTOR), marketing)              # "*": every department's
    assert api.can_decide(nodira, {"approver": "hr.head"})                          # the rule from before still holds
    assert [p["name"] for p in api.approvers_of("hr")] == ["Nodira", "Malika Usmonova"]
    assert api.approvers_of("marketing") == []


def test_a_request_approval_from_a_schedule_goes_to_the_department_s_approvers(tmp_path):
    ask = {"tool": "request_approval", "input": {"action": "Bonus fondi", "amount_uzs": 9_000_000, "reason": "Oktabr"}}
    api, engine, gw, sent, aziz, _ = hr_company(tmp_path, [ask, "Kutilmoqda."])
    engine.run("hr.payroll", "Oylik bonuslarini hisobla", kind="schedule")         # nobody asked: no one confirms it
    assert told(sent) == [str(NODIRA), str(MALIKA)]
    assert tool_result(engine)["status"] == "pending"


# ------------------------------------------------------------------ money: never the one who asked; above a line, the owner

MONEY = {"tool": "request_approval", "input": {"action": "Bonus fondi", "amount_uzs": 9_000_000, "reason": "Oktabr"}}


def test_an_approver_who_asks_for_money_never_decides_it_and_is_not_asked_to(tmp_path, now):
    now(datetime(2026, 10, 15, 11, 0))
    api, engine, gw, sent, aziz, _ = hr_company(tmp_path, [MONEY, "Kutilmoqda.", "Bajaraman."])
    nodira = api.person(telegram_id=NODIRA)
    api.ask("main", "Bonus fondiga 9 mln so'ra", person=nodira, agent="hr.head")
    result = tool_result(engine)
    assert result["status"] == "pending" and "the person you are working for" not in result["message"]
    assert told(sent) == [str(MALIKA)]                                              # HR's other approver, not her
    (waiting,) = engine.store.pending_approvals()
    assert waiting["asked_by"] == f"telegram:{NODIRA}" and waiting["amount_uzs"] == 9_000_000
    assert not api.can_decide(nodira, waiting) and api.pending("main", nodira) == []
    with pytest.raises(FrontError) as refused:
        api.decide("main", nodira, waiting["id"], True)
    assert refused.value.code == "approval_denied" and "boshqa odam tasdiqlaydi" in str(refused.value)
    press(gw, 1, NODIRA, f"approve:{waiting['id']}")                                # a button she was never sent
    assert "boshqa odam tasdiqlaydi" in said_to(sent, NODIRA)[-1]
    assert engine.store.pending_approvals()[0]["id"] == waiting["id"]               # still waiting
    press(gw, 2, MALIKA, f"approve:{waiting['id']}")
    assert said_to(sent, MALIKA)[-1].startswith(f"#{waiting['id']} tasdiqlandi.")
    decided = engine.store.query("SELECT decided_by FROM approvals WHERE id = %s", (waiting["id"],))
    assert decided == [{"decided_by": "Malika Usmonova"}]


def test_money_asked_by_the_only_approver_goes_where_it_went_before(tmp_path):
    api, engine, gw, sent, aziz, _ = hr_company(tmp_path, [MONEY, "Kutilmoqda."], approvers=False)
    header, data = read_company(api.company_dir / "company.yaml")
    next(p for p in data["people"] if p["telegram_id"] == HR)["approver_for"] = ["hr"]
    write_company(api.company_dir / "company.yaml", header, data)
    hr = api.person(telegram_id=HR)
    assert hr["approver_for"] == ["hr"]                                              # he approves for HR …
    api.ask("main", "Bonus fondiga 9 mln so'ra", person=hr, agent="hr.head")
    assert told(sent) == [str(OWNER)]                                               # … but not his own: the plan's approver
    (waiting,) = engine.store.pending_approvals()
    assert not api.can_decide(hr, waiting)
    assert api.decide("main", api.person(telegram_id=OWNER), waiting["id"], False) == f"#{waiting['id']} rad etildi."


def test_a_write_tool_is_still_confirmed_by_the_approver_who_asked(tmp_path, now):
    now(datetime(2026, 10, 15, 11, 0))
    api, engine, gw, sent, aziz, _ = hr_company(tmp_path, [CHANGE, "Yubordim."])
    api.ask("main", "Aziz Karimovni 10-18 ga o'tkaz", person=api.person(telegram_id=NODIRA), agent="hr.head")
    (waiting,) = engine.store.pending_approvals()
    assert told(sent) == [str(NODIRA)] and waiting["asked_by"] == f"telegram:{NODIRA}"   # no amount: her own work
    assert api.can_decide(api.person(telegram_id=NODIRA), waiting)


def test_above_the_owners_line_only_the_owner_is_told_and_decides(tmp_path):
    big = {"tool": "request_approval", "input": {"action": "Yangi pech", "amount_uzs": 60_000_000, "reason": "eski buzildi"}}
    small = {"tool": "request_approval", "input": {"action": "Bonus", "amount_uzs": 3_000_000, "reason": "Oktabr"}}
    api, engine, gw, sent, aziz, plan = hr_company(
        tmp_path, [big, "Kutilmoqda.", "Bajaraman.", small, "Tasdiqlandi."], approvals={"owner_above_uzs": 50_000_000},
        head_authority={"level": "propose", "spend_limit_uzs": 100_000_000})
    assert plan.approvals == {"owner_above_uzs": 50_000_000}
    api.ask("main", "Yangi pech uchun 60 mln so'ra", person=api.person(telegram_id=HR), agent="hr.head")
    assert tool_result(engine)["status"] == "pending"                               # not within its own limit any more
    assert told(sent) == [str(OWNER)]                                               # not Nodira, Malika or Dilshod ("*")
    (waiting,) = engine.store.pending_approvals()
    assert waiting["approver"] == "owner"
    for uid in (NODIRA, MALIKA, DIRECTOR):
        person = api.person(telegram_id=uid)
        assert not api.can_decide(person, waiting) and api.pending("main", person) == []
        with pytest.raises(FrontError) as refused:
            api.decide("main", person, waiting["id"], True)
        assert "faqat kompaniya egasi" in str(refused.value) and "50,000,000" in str(refused.value)
    assert api.decide("main", api.person(telegram_id=OWNER), waiting["id"], True).startswith(
        f"#{waiting['id']} tasdiqlandi.")
    api.ask("main", "Bonus uchun 3 mln so'ra", person=api.person(telegram_id=HR), agent="hr.head")
    assert tool_result(engine)["status"] == "approved"                              # under the line: its limit, as before


def test_the_owners_line_is_a_whole_number_of_sum_and_off_by_default():
    from pydantic import ValidationError
    base = {"company": {"id": "demo-burger", "name": "Demo Burger", "industry_pack": "fast-food"}}
    assert CompanyConfig(**base).approvals.owner_above_uzs == 0
    with pytest.raises(ValidationError):
        CompanyConfig(**base, approvals={"owner_above_uzs": -1})
    with pytest.raises(ValidationError):
        CompanyConfig(**base, approvals={"owner_above": 5})


def test_an_approved_amount_never_approves_a_bigger_one_for_the_same_thing(tmp_path):
    def ask(n):
        return {"tool": "request_approval", "input": {"action": "Bonus fondi", "amount_uzs": n, "reason": "Oktabr"}}
    api, engine, gw, sent, aziz, _ = hr_company(tmp_path, [ask(1_000), "Kutilmoqda.", ask(1_000), "Bor.",
                                                           ask(90_000_000), "Kutilmoqda."])
    engine.run("hr.payroll", "Bonus", kind="schedule")
    (first,) = engine.store.pending_approvals()
    engine.store.decide_approval(first["id"], True, "Nodira")
    engine.run("hr.payroll", "Bonus", kind="schedule")
    assert tool_result(engine)["status"] == "approved"                              # the same amount: already approved
    engine.run("hr.payroll", "Bonus", kind="schedule")
    assert tool_result(engine)["status"] == "pending"                               # 90 mln is a request of its own


# ------------------------------------------------------------------ one agent's approvals; without the button (auto_approve)

def set_person(api, uid, **fields):
    """Change one `people:` entry in company.yaml (the running company re-reads it)."""
    header, data = read_company(api.company_dir / "company.yaml")
    entry = next(p for p in data["people"] if p["telegram_id"] == uid)
    entry.update(fields)
    write_company(api.company_dir / "company.yaml", header, data)
    return api.person(telegram_id=uid)


def test_a_person_may_approve_for_one_agent_alone(tmp_path):
    api, engine, gw, sent, aziz, _ = hr_company(tmp_path, ["OK"], approvers=False)
    hr = set_person(api, HR, approver_for=["hr.payroll"])
    payroll, head = {"agent": "hr.payroll", "approver": "hr.head"}, {"agent": "hr.head", "approver": "leadership.coo"}
    assert api.can_decide(hr, payroll) and not api.can_decide(hr, head)             # only that agent's
    assert [p["name"] for p in api.approvers_of("hr", "hr.payroll")] == [hr["name"]]
    assert api.approvers_of("hr", "hr.recruiter") == [] and api.approvers_of("hr") == []


def test_a_role_may_approve_for_one_agent_and_the_plan_says_nothing_of_it(tmp_path):
    api, engine, gw, sent, aziz, _ = hr_company(tmp_path, ["OK"], approvers=False)
    rid = roles.save(api.company_dir, None, {"name": {"en": "Payroll", "uz": "Ish haqi"}, "can_ask": ["hr"],
                                             "approver_for": ["hr.payroll"]})[0]
    hr = set_person(api, HR, roles=[rid])
    assert api.can_decide(hr, {"agent": "hr.payroll", "approver": "hr.head"})
    assert not api.can_decide(hr, {"agent": "hr.head", "approver": "leadership.coo"})
    plan = resolve(load_catalog(MARKET), CompanyConfig(**read_company(api.company_dir / "company.yaml")[1]))
    assert not [w for w in plan.warnings if "approver_for" in w]
    data = read_company(api.company_dir / "company.yaml")[1]
    data["roles"][rid]["approver_for"] = ["hr.nobody"]
    plan = resolve(load_catalog(MARKET), CompanyConfig(**data))
    assert any("approver_for 'hr.nobody' is not an installed department or agent" in w for w in plan.warnings)


def test_an_approver_with_auto_approve_has_their_own_request_done_at_once(tmp_path, now):
    now(datetime(2026, 10, 15, 11, 0))
    api, engine, gw, sent, aziz, _ = hr_company(tmp_path, [CHANGE, "Bajarildi."], masking=False)
    nodira = set_person(api, NODIRA, auto_approve=["hr.head"])
    api.ask("main", "Aziz Karimovni 10-18 ga o'tkaz", person=nodira, agent="hr.head")
    result = tool_result(engine)
    assert result["status"] == "done" and result["auto_approved_by"] == "Nodira"
    assert "Bajarildi: Aziz Karimov" in result["result"]
    assert [r["hours"] for r in history(engine, aziz["id"])] == [NINE_FIVE, TEN_SIX]      # it ran
    assert told(sent) == [] and engine.store.pending_approvals() == []               # no button anywhere
    row = engine.store.query("SELECT status, decided_by FROM approvals")[0]
    assert row == {"status": "done", "decided_by": "Nodira"}
    decided = engine.store.query("SELECT agent, detail FROM audit WHERE kind = 'approval_decided'")
    assert decided[0]["agent"] == "Nodira" and json.loads(decided[0]["detail"]) == {
        "id": json.loads(decided[0]["detail"])["id"], "approved": True, "auto": True}


def test_auto_approve_reaches_only_the_agents_named_and_only_what_they_may_decide(tmp_path, now):
    now(datetime(2026, 10, 15, 11, 0))
    api, engine, gw, sent, aziz, _ = hr_company(tmp_path, [CHANGE, "Yubordim.", CHANGE, "Yubordim."])
    nodira = set_person(api, NODIRA, auto_approve=["hr.payroll"])                   # another agent: the button as before
    api.ask("main", "Aziz Karimovni 10-18 ga o'tkaz", person=nodira, agent="hr.head")
    assert tool_result(engine)["status"] == "needs_approval" and told(sent) == [str(NODIRA)]
    hr = set_person(api, HR, auto_approve=["*"])                                    # decides nothing: "*" gives nothing
    api.ask("main", "Aziz Karimovni 10-18 ga o'tkaz", person=hr, agent="hr.head")
    assert tool_result(engine)["status"] == "needs_approval"
    assert len(engine.store.pending_approvals()) == 2


def test_auto_approve_never_covers_money_a_schedule_or_a_frozen_company(tmp_path, now):
    now(datetime(2026, 10, 15, 11, 0))
    api, engine, gw, sent, aziz, _ = hr_company(tmp_path, [MONEY, "Kutilmoqda.", CHANGE, "Yubordim."])
    nodira = set_person(api, NODIRA, auto_approve=["*"])
    api.ask("main", "Bonus fondiga 9 mln so'ra", person=nodira, agent="hr.head")
    assert tool_result(engine)["status"] == "pending" and told(sent) == [str(MALIKA)]     # money: never at once
    engine.run("hr.head", "Aziz Karimovni 10-18 ga o'tkaz", kind="schedule")       # nobody asked: it waits
    assert tool_result(engine)["status"] == "needs_approval"
    change = {"agent": "hr.head", "approver": "leadership.coo", "amount_uzs": 0}
    assert api.auto_approves(nodira, change)
    engine.store.set_frozen(True, "Owner", via="test")
    assert not api.auto_approves(nodira, change)                                    # frozen: nothing runs by itself
    assert not api.auto_approves(None, change)


def test_the_owner_may_have_their_own_requests_run_at_once(tmp_path, now):
    from agentco import people as roster
    now(datetime(2026, 10, 15, 11, 0))
    api, engine, gw, sent, aziz, _ = hr_company(tmp_path, [CHANGE, "Bajarildi."])
    with pytest.raises(roster.PeopleError):
        roster.set_access(api.company_dir, str(OWNER), auto_approve=["*"])        # the owner's access is everything
    roster.set_auto_approve(api.company_dir, str(OWNER), ["hr"])
    owner = api.person(telegram_id=OWNER)
    assert owner["auto_approve"] == ["hr"]
    api.ask("main", "Aziz Karimovni 10-18 ga o'tkaz", person=owner, agent="hr.head")
    assert tool_result(engine)["status"] == "done" and told(sent) == []
    roster.set_auto_approve(api.company_dir, str(OWNER), [])
    assert "auto_approve" not in api.person(telegram_id=OWNER)
