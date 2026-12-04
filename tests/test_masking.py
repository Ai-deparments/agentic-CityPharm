"""People's personal details never reach the model (the owner's decision, 2026-10-20): names, phones, e-mails, addresses,
card and document numbers become placeholders ([CUSTOMER_1], [PHONE_2]) at the one boundary where everything goes to
the model and comes back (Engine._turn), and the real values go back in on the way out — in the answer, in the inputs
of the tools the model calls, in what notify, remember and follow-ups keep. Business figures go as they are."""

from __future__ import annotations

import copy
import json

import pytest

from agentco.bundle import client_org
from agentco.catalog import load_catalog
from agentco.onboard import finalize
from agentco.resolver import resolve
from agentco.runtime.engine import Engine
from agentco.runtime.llm import ScriptedLLM
from agentco.runtime.masking import Masker
from agentco.runtime.store import Store
from agentco.schema import CompanyConfig
from test_permissions import MARKET, OWNER, company

CUSTOMERS = {"date_from": "2026-10-01", "date_to": "2026-10-01", "branch": "Chilonzor", "customers": [
    {"name": "Lola Saidova", "phone": "+998 90 123 45 67", "email": "lola.saidova@mail.uz",
     "card_number": "8600 1234 5678 9012", "total": 3450000, "product": "Cheeseburger"},
    {"name": "Aziz Karimov", "phone": "+998 93 765 43 21", "total": 1200000, "product": "Lavash"}],
    "top_product": {"name": "Cheeseburger", "units": 214, "revenue": 4815000},
    "note": "Lola Saidova kartasi 4111 1111 1111 1111 bilan to'ladi"}
REAL = ("Lola Saidova", "Aziz Karimov", "+998 90 123 45 67", "+998 93 765 43 21", "lola.saidova@mail.uz",
        "8600 1234 5678 9012", "4111 1111 1111 1111", "Saidova", "Karimov")
ASK = {"tool": "pos:sales_summary", "input": {"date_from": "2026-10-01", "date_to": "2026-10-01"}}


def engine_with(replies, result=None, masking=True, people=None, description=""):
    cat = load_catalog(MARKET)
    cfg, _, _ = finalize({"company": {"name": "Demo Burger", "industry_pack": "fast-food", "description": description}},
                         cat)
    if not masking:
        cfg["privacy"] = {"masking": False}
    if people:
        cfg["people"] = people
    plan = resolve(cat, CompanyConfig(**cfg))
    assert plan.ok, plan.errors
    org = json.loads(json.dumps(client_org(plan), default=str))
    engine = Engine(org, ScriptedLLM(list(replies)), Store(), packages_path=[])
    asked = []

    def sales_summary(**kw):
        asked.append(kw)
        return copy.deepcopy(CUSTOMERS if result is None else result)
    engine.connector_tools["pos"]["sales_summary"] = sales_summary
    return engine, asked


def seen(call) -> str:
    """Everything one model call received, as text."""
    return json.dumps({"system": call["system"], "messages": call["messages"]}, ensure_ascii=False)


def audit(engine, kind):
    return [json.loads(r["detail"]) for r in engine.store.audit_rows(200) if r["kind"] == kind]


def add_employee(engine, name, **fields):
    from agentco.apps.staff.models import Employee
    with engine.store.using():
        return engine.store.manager(Employee).add({"full_name": name, **fields})


# ------------------------------------------------------------------ what the model receives, what people get

def test_a_tool_result_reaches_the_model_with_placeholders_only():
    engine, _ = engine_with([ASK, "Eng ko'p: [CUSTOMER_1] — 3 450 000 so'm, tel [PHONE_1]."])
    engine.run("bi.bi", "Bugungi mijozlar kimlar?")
    view = seen(engine.llm.calls[1])
    for real in REAL:
        assert real not in view, real
    for token in ("[CUSTOMER_1]", "[CUSTOMER_2]", "[PHONE_1]", "[PHONE_2]", "[EMAIL_1]", "[CARD_1]", "[CARD_2]"):
        assert token in view, token
    result = json.loads(engine.llm.calls[1]["messages"][-1]["content"][0]["content"])
    assert result["customers"][0] == {"name": "[CUSTOMER_1]", "phone": "[PHONE_1]", "email": "[EMAIL_1]",
                                      "card_number": "[CARD_1]", "total": 3450000, "product": "Cheeseburger"}
    assert result["top_product"] == {"name": "Cheeseburger", "units": 214, "revenue": 4815000}   # business figures
    assert result["branch"] == "Chilonzor" and result["note"] == "[CUSTOMER_1] kartasi [CARD_2] bilan to'ladi"
    assert "Demo Burger" in view                                                               # the company's name


def test_the_person_gets_the_real_values_back():
    engine, _ = engine_with([ASK, "Eng ko'p: [CUSTOMER_1] — 3 450 000 so'm, tel [PHONE_1]. [CUSTOMER_9] yo'q."])
    turn = engine.run("bi.bi", "Bugungi mijozlar kimlar?")
    assert turn.text == "Eng ko'p: Lola Saidova — 3 450 000 so'm, tel +998 90 123 45 67. [CUSTOMER_9] yo'q."


def test_a_tool_receives_the_real_value_of_a_placeholder():
    second = {"tool": "pos:sales_summary", "input": {"date_from": "2026-10-01", "date_to": "2026-10-01",
                                                    "query": "[CUSTOMER_2] [PHONE_2]"}}
    engine, asked = engine_with([ASK, second, "Tayyor."])
    engine.run("bi.bi", "Mijozlar?")
    assert asked[1]["query"] == "Aziz Karimov +998 93 765 43 21"
    tools = [json.loads(r["detail"]) for r in engine.store.audit_rows(200) if r["kind"] == "tool"]
    assert any(t["input"].get("query") == "Aziz Karimov +998 93 765 43 21" for t in tools)   # audit as before: real


def test_the_same_person_keeps_one_token_within_a_run_and_is_known_in_the_next_question():
    engine, _ = engine_with([ASK, "Tayyor.", ASK, "Tayyor."])
    engine.run("bi.bi", "Lola Saidova bugun nima oldi?")
    first, second = engine.llm.calls[0], engine.llm.calls[1]
    assert "Lola Saidova" in seen(first)                     # not known yet: the honest limit (docs/data-and-security.md)
    assert "Lola Saidova" not in seen(second)                # once a system named her, everywhere in the run
    assert "[CUSTOMER_1] bugun nima oldi?" in seen(second)
    engine.run("bi.bi", "Lola Saidovaga qo'ng'iroq qilish kerakmi?")    # the next question: known from the start
    third, fourth = engine.llm.calls[2], engine.llm.calls[3]
    assert "Lola" not in seen(third) and "[CUSTOMER_1]ga qo'ng'iroq" in seen(third)
    shown = json.loads(fourth["messages"][-1]["content"][0]["content"])
    assert shown["customers"][0]["name"] == "[CUSTOMER_1]"   # the question's token is the tool result's


def test_people_and_the_staff_list_are_masked_but_agents_personas_are_not(tmp_path):
    people = [{"name": "Otabek Rahimov", "telegram_id": OWNER, "owner": True},
              {"name": "Hamza Yusupov", "telegram_id": 7, "role": "HR menejeri", "can_ask": ["hr"]}]
    api, engine, _ = company(tmp_path, people=people, replies=("Ha, [EMPLOYEE_1] bugun keldi.",))
    add_employee(engine, "Kamola Ergasheva", position="Kassir")
    turn = api.ask("main", "Kamola Ergasheva bugun keldimi?", person=api.person(telegram_id=OWNER), agent="hr.head")
    view = seen(engine.llm.calls[0])
    assert "Otabek" not in view and "Rahimov" not in view and "Kamola" not in view and "Ergasheva" not in view
    assert "Message from [PERSON_1]" in view and "[EMPLOYEE_1] bugun keldimi?" in view
    assert "Hamza" in engine.llm.calls[0]["system"][0]["text"]           # the HR head's own persona stays
    assert "Yusupov" not in view
    assert turn.text == "Ha, Kamola Ergasheva bugun keldi."


def test_names_in_the_companys_own_description_are_masked_in_the_system_prompt():
    engine, _ = engine_with(["OK"], description="Bosh oshpaz: Lola Saidova, tel +998 71 200 10 20",
                            people=[{"name": "Otabek", "telegram_id": OWNER, "owner": True}])
    add_employee(engine, "Lola Saidova", position="Oshpaz")
    engine.run("bi.bi", "Salom")
    system = engine.llm.calls[0]["system"][0]["text"]
    assert "Lola" not in system and "+998 71 200 10 20" not in system
    assert "[EMPLOYEE_1]" in system and "[PHONE_1]" in system and "Demo Burger" in system
    assert "[CUSTOMER_1] yoki [PHONE_2] kabi belgilar" in system        # the agent is told how to use them


def test_a_colleague_sees_the_same_tokens_for_the_same_people():
    script = [{"tool": "delegate", "input": {"to": "bi.bi", "task": "[EMPLOYEE_1] uchun mijozlar"}},
              ASK, "[EMPLOYEE_1]: eng yaxshi mijoz [CUSTOMER_2], 3 450 000 so'm.",
              "[EMPLOYEE_1] mijozi [CUSTOMER_2]."]
    engine, _ = engine_with(script)
    add_employee(engine, "Dilnoza Tursunova", position="Sotuvchi")
    turn = engine.run("leadership.coo", "Dilnoza Tursunova uchun eng yaxshi mijoz kim?")
    head, worker, worker2, head2 = engine.llm.calls
    assert "[EMPLOYEE_1] uchun eng yaxshi mijoz" in seen(head)
    assert "[EMPLOYEE_1] uchun mijozlar" in seen(worker) and "Dilnoza" not in seen(worker)
    shown = json.loads(worker2["messages"][-1]["content"][0]["content"])
    assert [c["name"] for c in shown["customers"]] == ["[CUSTOMER_1]", "[CUSTOMER_2]"]      # numbered in order
    result = json.loads(head2["messages"][-1]["content"][0]["content"])
    assert result["result"] == "[EMPLOYEE_1]: eng yaxshi mijoz [CUSTOMER_2], 3 450 000 so'm."
    assert turn.text == "Dilnoza Tursunova mijozi Aziz Karimov."


def test_notify_remember_and_follow_ups_keep_the_real_values_and_recall_masks_them_again():
    sent = []
    script = [ASK, [{"tool": "notify", "input": {"to": "owner", "text": "[CUSTOMER_1] ga qo'ng'iroq qiling: [PHONE_1]"}},
                    {"tool": "remember", "input": {"text": "[CUSTOMER_1] VIP mijoz, tel [PHONE_1]"}}],
              "Bajarildi.", {"tool": "recall", "input": {"query": "VIP"}}, "Eslatma bor."]
    engine, _ = engine_with(script)
    engine.notifier = lambda to, text: sent.append((to, text))
    engine.run("bi.bi", "VIP mijozni egamga ayt va eslab qol")
    assert sent == [("owner", "Lola Saidova ga qo'ng'iroq qiling: +998 90 123 45 67")]
    assert engine.store.recall("VIP")[0]["text"] == "Lola Saidova VIP mijoz, tel +998 90 123 45 67"
    engine.run("bi.bi", "Kim VIP edi?")                                    # another question: the note masked again
    shown = json.loads(engine.llm.calls[-1]["messages"][-1]["content"][0]["content"])
    assert shown["results"][0]["text"] == "[CUSTOMER_1] VIP mijoz, tel [PHONE_1]"


def test_an_approval_is_asked_for_and_told_with_the_real_names():
    sent = []
    script = [ASK, {"tool": "request_approval", "input": {
        "action": "[CUSTOMER_1] ga 50 000 000 so'm qaytarish", "amount_uzs": 50_000_000,
        "reason": "[CUSTOMER_1] shikoyat qildi, tel [PHONE_1]"}}, "Tasdiqlashga yubordim."]
    engine, _ = engine_with(script)
    engine.notifier = lambda to, text: sent.append((to, text))
    engine.run("bi.bi", "Mijozga pulini qaytar")
    approval = engine.store.pending_approvals()[0]
    assert approval["action"] == "Lola Saidova ga 50 000 000 so'm qaytarish"
    assert approval["reason"] == "Lola Saidova shikoyat qildi, tel +998 90 123 45 67"
    assert sent and "Lola Saidova" in sent[0][1] and "[CUSTOMER_" not in sent[0][1]
    told = json.loads(engine.llm.calls[-1]["messages"][-1]["content"][0]["content"])
    assert told["status"] == "pending" and "Lola" not in json.dumps(told, ensure_ascii=False)


def test_a_follow_up_is_scheduled_with_the_real_names():
    script = [ASK, {"tool": "schedule_followup", "input": {"due": "2026-10-21T09:00",
                                                          "task": "[CUSTOMER_2] bilan [PHONE_2] orqali gaplash"}},
              "Ertaga eslataman."]
    engine, _ = engine_with(script)
    engine.agents["bi.bi"]["tools"].append("builtin:schedule_followup")
    engine.run("bi.bi", "Ertaga mijoz bilan gaplashishni eslat")
    task = engine.store.query("SELECT task FROM followups")[0]["task"]
    assert task == "Aziz Karimov bilan +998 93 765 43 21 orqali gaplash"


def test_the_answer_check_compares_real_with_real(monkeypatch):
    monkeypatch.setenv("AGENTCO_ANSWER_CHECK", "on")
    engine, _ = engine_with([ASK, "[CUSTOMER_1]: 3 450 000 so'm, [CUSTOMER_2]: 1 200 000 so'm, tel [PHONE_1]."])
    turn = engine.run("bi.bi", "Mijozlar qancha xarid qildi?")
    assert turn.text == "Lola Saidova: 3 450 000 so'm, Aziz Karimov: 1 200 000 so'm, tel +998 90 123 45 67."
    assert not audit(engine, "answer_corrected") and not audit(engine, "answer_unverified")
    engine, _ = engine_with([ASK, "[CUSTOMER_1]: 9 999 999 so'm.", "[CUSTOMER_1]: 3 450 000 so'm."])
    turn = engine.run("bi.bi", "Lola qancha xarid qildi?")
    assert turn.text == "Lola Saidova: 3 450 000 so'm."
    assert audit(engine, "answer_corrected") == [{"policy": "company", "numbers": ["9 999 999"]}]


def test_switched_off_the_model_receives_the_real_values():
    engine, _ = engine_with([ASK, "Lola Saidova."], masking=False)
    engine.run("bi.bi", "Mijozlar?")
    view = seen(engine.llm.calls[1])
    assert "Lola Saidova" in view and "+998 90 123 45 67" in view and "[CUSTOMER_" not in view
    assert engine.llm.calls[0]["messages"] is engine.llm.calls[1]["messages"]       # exactly as before: one list
    assert not audit(engine, "masked")


def test_one_audit_row_per_question_with_counts_only():
    engine, _ = engine_with([ASK, "Tayyor."])
    engine.run("bi.bi", "Mijozlar?")
    rows = audit(engine, "masked")
    assert rows == [{"masked": {"CUSTOMER": 2, "PHONE": 2, "EMAIL": 1, "CARD": 2}}]
    assert "Lola" not in json.dumps(rows)


def test_the_claude_code_bridge_gets_the_masked_transcript_and_its_calls_are_unmasked(monkeypatch):
    from agentco.runtime import llm as llm_module
    prompts = []
    replies = [{"structured_output": {"tool_calls": [{"name": "pos__sales_summary", "input": {
        "date_from": "2026-10-01", "date_to": "2026-10-01"}}]}},
               {"structured_output": {"tool_calls": [{"name": "pos__sales_summary", "input": {
                   "date_from": "2026-10-01", "date_to": "2026-10-01", "query": "[CUSTOMER_1]"}}]}},
               {"structured_output": {"answer": "[CUSTOMER_1] — [PHONE_1]"}}]

    def fake(prompt, system, *args, **kwargs):
        prompts.append(prompt + system)
        return replies.pop(0)
    monkeypatch.setattr(llm_module, "run_claude_code", fake)
    engine, asked = engine_with([])
    engine.llm = llm_module.ClaudeCodeLLM()
    turn = engine.run("bi.bi", "Mijozlar?")
    assert turn.text == "Lola Saidova — +998 90 123 45 67"
    assert asked[1]["query"] == "Lola Saidova"
    assert all(real not in p for p in prompts for real in REAL)


# ------------------------------------------------------------------ the masker itself

def test_uzbek_and_russian_field_names_and_text():
    m = Masker()
    out = m.data({"mijozlar": [{"ism": "Lola", "familiya": "Saidova", "telefon": "90 123 45 67"}],
                  "xodim": "Aziz Karimov", "Клиент": "Иван Петров", "телефон": "+7 916 123-45-67",
                  "почта": "ivan@mail.ru", "manzil": "Toshkent, Yunusobod 4-12", "tug'ilgan_sana": "1990-05-15",
                  "pinfl": "31505901234567", "passport": "AB1234567", "summa": 1200000, "filial": "Yunusobod",
                  "сотрудники": [{"имя": "Мария Иванова", "должность": "Кассир"}]})
    assert out == {"mijozlar": [{"ism": "[CUSTOMER_1]", "familiya": "[CUSTOMER_2]", "telefon": "[PHONE_1]"}],
                   "xodim": "[EMPLOYEE_1]", "Клиент": "[CUSTOMER_3]", "телефон": "[PHONE_2]", "почта": "[EMAIL_1]",
                   "manzil": "[ADDRESS_1]", "tug'ilgan_sana": "[BIRTHDATE_1]", "pinfl": "[ID_1]", "passport": "[ID_2]",
                   "summa": 1200000, "filial": "Yunusobod", "сотрудники": [{"имя": "[EMPLOYEE_2]", "должность": "Кассир"}]}
    said = m.text("Mijoz Lola Saidovaga qo'ng'iroq qiling, Ивану Петрову тоже: +998901234567, 90 765 43 21")
    assert said == "Mijoz [CUSTOMER_1] [CUSTOMER_2]ga qo'ng'iroq qiling, [CUSTOMER_3]у тоже: [PHONE_1], [PHONE_3]"
    assert "Иван" not in m.text("Позвоните Ивану Петрову") and "Петров" not in m.text("Петров звонил")


def test_patterns_in_free_text():
    m = Masker()
    said = m.text("Karta 8600 1234 5678 9012, noto'g'ri 1234 5678 9012 3456; pasport AB1234567, JSHSHIR 31505901234567; "
                  "e-mail lola@mail.uz; +998 (90) 123-45-67 va 901112233; savdo 912 000 000 so'm, 18450000, 2026-10-20")
    assert said == ("Karta [CARD_1], noto'g'ri 1234 5678 9012 3456; pasport [ID_1], JSHSHIR [ID_2]; e-mail [EMAIL_1]; "
                    "[PHONE_1] va [PHONE_2]; savdo 912 000 000 so'm, 18450000, 2026-10-20")
    assert m.unmask(said).startswith("Karta 8600 1234 5678 9012")
    assert m.unmask("[PHONE_1] [PHONE_7] [phone_1]") == "+998 (90) 123-45-67 [PHONE_7] [phone_1]"


def test_what_is_never_masked():
    m = Masker(protected=["Demo Burger", "Chilonzor", "Hamza"])
    kept = {"barcode": "4780012345678", "receipt_number": "31505901234567", "customer_id": "c-12", "employee_count": 14,
            "salary": 5000000, "employees": 3, "telegram_bound": True, "has_phone": True,
            "deals": [{"name": "Katta buyurtma", "amount": 20000000}]}
    out = m.data({"customers": [{"name": "Agro Trade MChJ", "orders": [{"product": {"name": "Lola tort"}, "amount": 50000}]},
                                {"name": "Hamza", "phone": None}],
                  "suppliers": [{"name": "Oq Non", "address": "Sergeli 5", "phone": "+998 71 200 10 20"}],
                  "branches": [{"name": "Chilonzor", "address": "Bunyodkor 12"}], **kept})
    assert out["customers"][0] == {"name": "Agro Trade MChJ", "orders": [{"product": {"name": "Lola tort"}, "amount": 50000}]}
    assert out["customers"][1] == {"name": "[CUSTOMER_1]", "phone": None}
    assert out["suppliers"] == [{"name": "Oq Non", "address": "Sergeli 5", "phone": "[PHONE_1]"}]
    assert out["branches"] == [{"name": "Chilonzor", "address": "Bunyodkor 12"}]
    assert {k: out[k] for k in kept} == kept
    assert m.text("Hamza Chilonzorda") == "Hamza Chilonzorda"            # a persona, a branch: never a person here
    assert m.text("Demo Burger") == "Demo Burger"


def test_names_as_keys_and_labelled_custom_fields():
    m = Masker()
    m.know("Lola Saidova", "EMPLOYEE")
    out = m.data({"by_employee": {"Lola Saidova": 5},
                  "custom_fields_values": [{"field_code": "PHONE", "values": [{"value": "+998 90 123 45 67"}]}],
                  "attributes": [{"name": "Telefon Samsung A15", "value": 3200000}]})
    assert out == {"by_employee": {"[EMPLOYEE_1]": 5},
                   "custom_fields_values": [{"field_code": "PHONE", "values": [{"value": "[PHONE_1]"}]}],
                   "attributes": [{"name": "Telefon Samsung A15", "value": 3200000}]}
    assert m.unmask_data({"[EMPLOYEE_1]": "[PHONE_1]"}) == {"Lola Saidova": "+998 90 123 45 67"}
    m.know("Sana Aliyeva", "EMPLOYEE")                         # a name that is also a word (sana: a date)
    assert m.data({"sana": "2026-10-20", "url": "https://demo.uz/sana"}) == {"sana": "2026-10-20",
                                                                            "url": "https://demo.uz/sana"}


def test_a_name_known_later_is_masked_in_earlier_tool_answers_too():
    m = Masker()
    earlier = m.result({"deals": [{"name": "Katta buyurtma", "note": "Lola Saidova bilan gaplashildi",
                                   "url": "https://crm.demo.uz/lola-saidova"}]}, "", False, 20000)
    assert "Lola Saidova bilan" in earlier
    m.data({"customer": "Lola Saidova"})
    view = m.view([{"role": "user", "content": [{"type": "tool_result", "tool_use_id": "1", "content": earlier}]}], set())
    again = json.loads(view[0]["content"][0]["content"])
    assert again["deals"][0]["note"] == "[CUSTOMER_1] bilan gaplashildi"
    assert again["deals"][0]["url"] == "https://crm.demo.uz/lola-saidova"                 # links stay as they are


def test_tokens_round_trip_and_one_token_per_value():
    m = Masker()
    a = m.data({"customer": "Lola Saidova", "phone": "+998 90 123 45 67"})
    b = m.data({"client": "lola saidova", "mobile": "998901234567"})
    assert a == {"customer": "[CUSTOMER_1]", "phone": "[PHONE_1]"} and b == {"client": "[CUSTOMER_1]", "mobile": "[PHONE_1]"}
    assert m.unmask_data({"to": ["[CUSTOMER_1]", {"x": "[PHONE_1]"}]}) == {"to": ["Lola Saidova", {"x": "+998 90 123 45 67"}]}
    assert m.counts() == {"CUSTOMER": 1, "PHONE": 1}
    assert m.text(m.unmask("Salom, [CUSTOMER_1]!")) == "Salom, [CUSTOMER_1]!"


def test_the_switch_in_company_yaml():
    cat = load_catalog(MARKET)
    cfg, _, _ = finalize({"company": {"name": "Demo Burger", "industry_pack": "fast-food"}}, cat)
    assert CompanyConfig(**cfg).privacy.masking is True
    assert resolve(cat, CompanyConfig(**cfg)).privacy == {"masking": True}
    off = resolve(cat, CompanyConfig(**cfg, privacy={"masking": False}))
    assert off.privacy == {"masking": False} and client_org(off)["privacy"] == {"masking": False}
    with pytest.raises(Exception):
        CompanyConfig(**cfg, privacy={"masking": True, "other": 1})
