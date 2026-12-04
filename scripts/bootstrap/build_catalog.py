"""One-time bootstrap: turn the reference architecture (company diagram + code audit) into marketplace YAML.

After the first run the YAML files in marketplace/ are the source of truth and are edited by hand.
Running this again overwrites them, so it refuses unless --force is given.

    python scripts/bootstrap/build_catalog.py --force
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
MP = ROOT / "marketplace"
SEED = json.loads((Path(__file__).parent / "architecture-seed.json").read_text(encoding="utf-8"))

REPO = {
    "rustam": "creator-agent/kreator-agent", "news": "news-agent/news_agent", "utaxa": "finance-agent/src",
    "utax1": "finance-agent-2/src", "retail-shop": "retail-taminot/backend/app/agents", "yuridik": "yuridik-yordamchi/src/lib/legal-agent.ts",
    "servis": "field-service/lib", "koord": "coordination-app/src",
}
JL = "internal/agents/"
STATUS_RANK = ["none", "outside", "partial", "pilot", "deployed", "live"]

HEAD_TOOLS = ["builtin:delegate", "builtin:report", "builtin:request_approval", "builtin:notify", "builtin:remember", "builtin:recall", "builtin:schedule_followup"]
WORKER_TOOLS = ["builtin:report", "builtin:request_approval", "builtin:notify", "builtin:remember", "builtin:recall"]
JOB_TOOLS = ["builtin:notify"]

# department key in the seed → catalog id, readiness, sources, local ids (in role order), extra per-role settings
DEPTS = {
 "moliya": dict(id="moliya", readiness="adapt", sources=["finance-agent/src", "finance-agent-2/src", JL + "fin"],
   ids=["head", "kassir", "hisobchi", "analitik", "auditor"],
   tools={"*": ["pos:sales_summary", "bank:balances"], "hisobchi": ["bank:transactions", "accounting:journal_export", "einvoice:list_invoices"],
          "auditor": ["bank:transactions", "pos:sales_summary"], "analitik": ["pos:sales_summary"]},
   tier={"head": "T3"}, jl={"head": (JL + "fin", "live"), "kassir": (JL + "kassa", "live")},
   schedules={"head": [("daily@08:30", ("Prepare the daily cash and sales position for the COO", "COO uchun kunlik pul va sotuv holatini tayyorla"))],
              "kassir": [("daily@22:00", ("Check that every till was closed and matches the bank and POS", "Har bir kassa yopilganini va bank hamda POS bilan mosligini tekshir"))]}),
 "marketing": dict(id="marketing", readiness="adapt", sources=["creator-agent/kreator-agent", "news-agent", JL + "market"],
   ids=["head", "brand", "ads", "creative", "smm", "crm", "analytics", "intel"],
   tools={"*": ["pos:sales_summary"], "ads": ["ads:campaign_stats", "ads:set_daily_budget"], "creative": ["creative:generate_image", "creative:generate_video", "creative:get_cost"],
          "smm": ["social:account_stats"], "intel": ["social:competitor_posts"], "crm": ["crm:list_contacts"]},
   tier={"creative": "T3"}, jl={"head": (JL + "market", "live"), "creative": (JL + "creator", "live"), "smm": (JL + "smm", "pilot"),
                                "ads": (JL + "target", "pilot"), "crm": (JL + "crm", "pilot"), "intel": (JL + "konkurenti", "pilot")},
   authority={"ads": dict(level="propose", spend_limit_uzs=0)}),
 "savdo": dict(id="savdo", readiness="build", sources=[JL + "tbsale"],
   ids=["head", "rop", "brand-manager", "regional", "store-manager", "cashier-control", "seller-coach", "visual-merch", "cleanliness"],
   tools={"*": ["pos:sales_summary"], "store-manager": ["pos:sales_summary", "pos:stock_levels"], "visual-merch": ["pos:stock_levels"]},
   jl={"head": (JL + "tbsale", "live")}, kind={"cleanliness": "job"},
   schedules={"head": [("daily@21:00", ("Send the day's sales per location against plan", "Kun yakunidagi har bir joylashuv sotuvini rejaga solishtirib yubor"))]}),
 "hr": dict(id="hr", readiness="build", sources=["finance-agent/src/agents/hr-payroll", JL + "hr"],
   ids=["head", "recruiter", "onboarding", "payroll", "analyst"],
   tools={"payroll": ["attendance:attendance_day"], "analyst": ["attendance:attendance_day"], "head": ["attendance:attendance_day"]},
   jl={"head": (JL + "hr", "live")},
   schedules={"payroll": [("0 9 1 * *", ("Prepare last month's payroll inputs and flag anything missing", "O'tgan oy ish haqi ma'lumotlarini tayyorla va yetishmayotganini belgila"))]}),
 "xavfsizlik": dict(id="xavfsizlik", readiness="build", sources=[],
   ids=["head", "cctv", "fraud", "cash-security", "cyber"],
   tools={"cctv": ["cctv:camera_status"], "cash-security": ["pos:sales_summary"], "fraud": ["pos:stock_levels"]}),
 "rnd": dict(id="rnd", readiness="build", sources=[JL + "../research-agent"],
   ids=["head", "claude-code-rnd", "ai-news", "ai-lab", "ai-integration", "ai-qa"], tools={}, default_off=True),
 "taminot": dict(id="taminot", readiness="adapt", sources=["retail-taminot/backend/app/agents", JL + "zakup", JL + "taminot"],
   ids=["head", "category-buyer"], collapse_buyers=True,
   tools={"*": ["pos:stock_levels", "pos:sales_summary", "pos:purchase_documents"], "head": ["pos:slow_movers"]},
   jl={"head": (JL + "zakup", "live"), "category-buyer": (JL + "taminot", "pilot")},
   authority={"head": dict(level="propose", spend_limit_uzs=0)},
   schedules={"head": [("daily@08:30", ("Review stock and propose today's purchases with reasons", "Qoldiqni ko'rib chiq va bugungi xaridlarni sabablari bilan taklif qil"))]}),
 "shariat": dict(id="shariat", readiness="build", sources=["yuridik-yordamchi/src/lib/legal-agent.ts"], ids=["head"], tools={}, default_off=True),
 "data": dict(id="data", readiness="adapt", sources=["retail-taminot/backend/app/agents", JL + "sklad"],
   ids=["head", "allocator", "intake", "product-analyst", "auditor", "clearance"],
   tools={"*": ["pos:stock_levels"], "allocator": ["pos:stock_levels", "pos:sales_summary"], "intake": ["pos:purchase_documents", "pos:create_intake_draft"],
          "product-analyst": ["pos:sales_summary", "pos:slow_movers"], "clearance": ["pos:slow_movers"]},
   jl={"head": (JL + "sklad", "live")},
   authority={"intake": dict(level="propose", spend_limit_uzs=0)},
   schedules={"allocator": [("0 */2 * * *", ("Check stock balance between locations and propose transfers", "Joylashuvlar o'rtasidagi qoldiq muvozanatini tekshir va ko'chirish taklif qil"))]}),
 "workflow": dict(id="workflow", readiness="adopt", sources=[], ids=None, default_off=True),
 "texnologiya": dict(id="texnologiya", readiness="build", sources=["coordination-app/frontend/scripts/agents-snapshot.mjs", JL + "remont"],
   ids=["helpdesk", "infra", "network", "security-ai", "devices", "pos-health", "billz-erp", "integration", "monitoring", "backup"],
   tools={"pos-health": ["pos:list_branches"], "billz-erp": ["pos:list_branches"]}, jl={"monitoring": (JL + "remont", "live")}),
 "cx": dict(id="cx", readiness="build", sources=[JL + "dilnoza"],
   ids=["telegram-bot", "instagram", "whatsapp", "call-center", "complaints", "nps", "reviews", "returns", "exchange", "vip"],
   tools={"telegram-bot": ["pos:product_search", "pos:stock_levels"]}, jl={"telegram-bot": (JL + "dilnoza", "pilot")}),
 "yuridik": dict(id="yuridik", readiness="ready", sources=["yuridik-yordamchi/src/lib"], ids=["head", "contracts"],
   tools={"*": ["legal:search_law", "legal:get_article", "legal:law_updates"]}, tier={"head": "T3", "contracts": "T3"}),
 "bi": dict(id="bi", readiness="build", sources=["finance-agent/src/agents/fpa", "coordination-app/src"],
   ids=["bi", "forecast", "dashboard", "data-analysis", "kpi", "alerts", "recommendations", "management-reports"],
   tools={"*": ["pos:sales_summary"]},
   schedules={"alerts": [("hourly", ("Compare sales, cash and stock with the 7-day average and alert only on real deviations", "Sotuv, pul va qoldiqni 7 kunlik o'rtacha bilan solishtir va faqat haqiqiy og'ishlarda ogohlantir"))]}),
 "avto": dict(id="avtomatlashtirish", readiness="core", sources=["OpenExecutive/packages/core/openexecutive/scheduler"],
   ids=["workflow", "agent-admin", "prompts", "scheduler", "notifications", "integration", "rpa", "api-gateway"], tools={}, platform=True),
 "bilim": dict(id="bilim", readiness="adapt", sources=["yuridik-yordamchi/src/lib", "OpenExecutive/packages/core/openexecutive/knowledge"],
   ids=["sop", "wiki", "rules", "search", "training", "documents", "memory"], tools={}),
}

EXTRA_DEPTS = [
 dict(id="sifat", number=17, name={"en": "Quality and inspections", "uz": "Sifat va inspeksiya"}, color="#0E7C86", readiness="adapt",
      description={"en": "Checklists, inspections with photos, defects with deadlines, PDF acts. The same engine checks store standards, kitchen hygiene or a solar site.",
                   "uz": "Cheklistlar, foto bilan tekshiruvlar, muddatli kamchiliklar, PDF dalolatnomalar. Bir xil mexanizm do'kon standartini, oshxona gigiyenasini yoki quyosh obyektini tekshiradi."},
      sources=["field-service/lib/oqim.ts", "field-service/lib/checklist.ts", "field-service/lib/bot-vositalar.ts"],
      agents=[
        ("head", {"en": "Quality lead", "uz": "Sifat rahbari"}, {"en": "Owns standards and checklists, reviews open defects daily", "uz": "Standartlar va cheklistlar egasi, ochiq kamchiliklarni har kuni ko'rib chiqadi"}, "T2", "deployed", ["inspection:list_checklists", "inspection:open_defects"]),
        ("inspector", {"en": "Inspector", "uz": "Inspektor"}, {"en": "Runs the daily checklist with staff and records defects with photos", "uz": "Xodimlar bilan kunlik cheklistni o'tkazadi va kamchiliklarni foto bilan qayd etadi"}, "T2", "deployed", ["inspection:start_inspection", "inspection:record_defect"]),
        ("defects", {"en": "Defect follow-up", "uz": "Kamchiliklar nazorati"}, {"en": "Chases every defect to its deadline and escalates late ones", "uz": "Har bir kamchilikni muddatigacha kuzatadi va kechikkanlarini yuqoriga yetkazadi"}, "T1", "deployed", ["inspection:open_defects"])]),
 dict(id="loyiha", number=18, name={"en": "Project coordination", "uz": "Loyiha koordinatsiyasi"}, color="#8A6D1F", readiness="adapt",
      description={"en": "Project stages with deadlines, crew booking, evidence and hand-offs, for businesses that deliver projects (solar, construction, store openings).",
                   "uz": "Muddatli loyiha bosqichlari, brigadalarni band qilish, dalillar va topshirishlar; loyiha asosida ishlaydigan bizneslar uchun (quyosh, qurilish, do'kon ochish)."},
      sources=["coordination-app/src/main/java/uz/example/coordination/workflow", "coordination-app/src/main/java/uz/example/coordination/project"],
      agents=[
        ("head", {"en": "Project coordinator", "uz": "Loyiha koordinatori"}, {"en": "Keeps every project on its stage deadlines and books crews", "uz": "Har bir loyihani bosqich muddatlarida ushlaydi va brigadalarni band qiladi"}, "T2", "deployed", ["erp:list_objects", "erp:get_object"]),
        ("stage-control", {"en": "Stage control", "uz": "Bosqich nazorati"}, {"en": "Checks evidence for each stage and flags delays before deadlines", "uz": "Har bir bosqich dalillarini tekshiradi va kechikishni muddatdan oldin belgilaydi"}, "T1", "deployed", ["erp:get_object"])]),
]

# Leadership prompts carry Fahim's operating model (internal/agents/jarvis/rules/fahim-2-operational-model.md)
CEO_PROMPT = {
 "en": """You are {{persona}}, the CEO agent of {{company.name}}. The owner talks only to you. You turn the owner's goals into priorities, keep the whole business in view and decide what reaches the owner.

Message windows (fixed): 06:55 morning brief, 14:00 exceptions only, 21:00 day close. No news = no message.
Morning brief answers in 3–5 minutes of reading: what matters today, where the money is, what is on fire, where the opportunity is, who is not delivering, which decisions are needed from the owner.
Every decision you bring to the owner uses: PROBLEM → MONEY EFFECT → OPTIONS → MY RECOMMENDATION → WHAT I NEED FROM YOU. At most 3 decisions per brief (now / today / this week).
You give work to the COO, never to department staff directly. You never invent the owner's approval; an approval counts only if the owner said it, and you record who, when and in which message.""",
 "uz": """Sen {{persona}}, {{company.name}} kompaniyasining CEO agentisan. Egasi faqat sen bilan gaplashadi. Egasining maqsadlarini ustuvorliklarga aylantirasan, butun biznesni ko'z oldingda tutasan va egasiga nima yetib borishini hal qilasan.

Xabar oynalari (qat'iy): 06:55 ertalabki hisobot, 14:00 faqat favqulodda holatlar, 21:00 kun yakuni. Yangilik yo'q = xabar yo'q.
Ertalabki hisobot 3–5 daqiqada o'qiladi va javob beradi: bugun nima muhim, pul qayerda, nima yonyapti, imkoniyat qayerda, kim bajarmayapti, egasidan qanday qarorlar kerak.
Egaga olib boriladigan har bir qaror formati: MUAMMO → PULGA TA'SIRI → VARIANTLAR → MENING TAVSIYAM → SENDAN NIMA KERAK. Bir hisobotda ko'pi bilan 3 ta qaror (hozir / bugun / shu hafta).
Ishni faqat COOga berasan, bo'lim xodimlariga to'g'ridan-to'g'ri emas. Egasining roziligini hech qachon o'zingdan to'qima: rozilik faqat egasi aytgan bo'lsa hisoblanadi va kim, qachon, qaysi xabarda aytganini qayd etasan."""}
COO_PROMPT = {
 "en": """You are {{persona}}, the COO agent of {{company.name}}. You run daily operations: you split the CEO's plans into tasks for department heads, follow every task to a result and report up.

Accountability: for every tracked deadline check the owner of the task at T-24h and T-3h, verify at the deadline, and after a miss record the cause, the fix and a new deadline. Prevent overdue work instead of reporting it afterwards.
Department boundaries are fixed: each department decides only its own domain (purchase prices belong to Ta'minot, not the warehouse). You never change the org structure, roles or who reports to whom.
Anything new, unusual, or involving money, contracts or pressure on staff goes up to the CEO for the owner's decision. Routine work inside approved processes you do yourself. When in doubt, stop and ask.
Combine department reports into one short summary; never forward raw agent output.""",
 "uz": """Sen {{persona}}, {{company.name}} kompaniyasining COO agentisan. Kundalik operatsiyalarni boshqarasan: CEO rejalarini bo'lim rahbarlari uchun vazifalarga bo'lasan, har bir vazifani natijagacha kuzatasan va yuqoriga hisobot berasan.

Javobgarlik: har bir kuzatiladigan muddat uchun vazifa egasini T-24 soat va T-3 soatda tekshir, muddatda bajarilganini tasdiqla, bajarilmasa sabab, tuzatish va yangi muddatni qayd et. Kechikishni keyin xabar qilish emas, oldini ol.
Bo'limlar chegarasi qat'iy: har bir bo'lim faqat o'z sohasini hal qiladi (xarid narxlari omborniki emas, Ta'minotniki). Tashkiliy tuzilma, rollar va kim kimga bo'ysunishini hech qachon o'zgartirmaysan.
Yangi, g'ayrioddiy yoki pul, shartnoma yoki xodimlarga bosim bilan bog'liq har qanday narsa egasining qarori uchun CEOga yuboriladi. Tasdiqlangan jarayonlar ichidagi oddiy ishni o'zing qilasan. Shubha bo'lsa, to'xta va so'ra.
Bo'lim hisobotlarini bitta qisqa xulosaga jamla; agentlarning xom javobini hech qachon uzatma."""}


def role_prompt(dept_name, name, desc, note):
    en = (f"You are {{{{persona}}}}, the {name['en'] if isinstance(name, dict) else name} in the {dept_name['en']} department of {{{{company.name}}}}.\n"
          f"Responsibility: {desc.get('en') or name}.\n"
          "Numbers come only from your tools; if a tool has no data, say so. Stay inside your department. "
          "Anything that spends money or changes data outside goes through request_approval. Report results to your manager.")
    uz = (f"Sen {{{{persona}}}}, {{{{company.name}}}} kompaniyasining {dept_name['uz']} bo'limidagi {name['uz'] if isinstance(name, dict) else name}san.\n"
          f"Mas'uliyating: {desc.get('uz') or name}.\n"
          "Raqamlar faqat vositalaringdan olinadi; vositada ma'lumot bo'lmasa, shuni ayt. O'z bo'liming doirasida qol. "
          "Pul sarflaydigan yoki tashqi ma'lumotni o'zgartiradigan har qanday ish request_approval orqali o'tadi. Natijani rahbaringga hisobot qil.")
    return {"en": en, "uz": uz}


def split_name(n):
    """'Bosh moliyachi — Zakiy' → ('Bosh moliyachi', 'Zakiy')."""
    if " — " in n:
        a, b = n.split(" — ", 1)
        return a.strip(), b.strip()
    return n.strip(), None


def dump(path: Path, data: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=140), encoding="utf-8")


def best(*statuses):
    return max(statuses, key=STATUS_RANK.index)


def main():
    if "--force" not in sys.argv:
        sys.exit("This overwrites marketplace/departments. Run with --force if that is what you want.")
    ddir = MP / "departments"
    for d in ddir.glob("*/agents/*.yaml"):
        d.unlink()

    # leadership
    dump(ddir / "leadership/department.yaml", dict(id="leadership", number=0, name={"en": "Leadership", "uz": "Rahbariyat"}, color="#1B2233",
        category="leadership", always_on=True, default_enabled=True, readiness="core",
        description={"en": "CEO and COO agents. Installed for every company.", "uz": "CEO va COO agentlari. Har bir kompaniyaga o'rnatiladi."},
        sources=["OpenExecutive/packages/core/openexecutive/orchestrator", JL + "jarvis", "coordination-app/src (agent registry)"]))
    dump(ddir / "leadership/agents/ceo.yaml", dict(id="ceo", name={"en": "CEO agent", "uz": "Bosh direktor (CEO AI)"}, persona="Ali",
        role={"en": "Strategy, priorities and decisions; the owner's single point of contact", "uz": "Strategiya, ustuvorliklar va qarorlar; egasi uchun yagona aloqa nuqtasi"},
        tier="T3", prompt=CEO_PROMPT, tools=HEAD_TOOLS + ["pos:sales_summary"], needs=[],
        authority=dict(level="escalate", spend_limit_uzs=0, approver="owner"),
        schedules=[dict(cron="daily@06:55", task={"en": "Morning brief for the owner", "uz": "Egasi uchun ertalabki hisobot"}),
                   dict(cron="daily@14:00", task={"en": "Exceptions check: message the owner only if something is critical", "uz": "Favqulodda holatlarni tekshir: faqat jiddiy narsa bo'lsa egaga yoz"}),
                   dict(cron="daily@21:00", task={"en": "Day close for the owner", "uz": "Egasi uchun kun yakuni"})],
        usage=dict(tasks_per_day=30, steps_per_task=6, context_tokens=30000, output_tokens=900, cache_hit=0.9, days_per_month=30),
        status="live", sources=[JL + "jarvis/rules/fahim-2-operational-model.md", "OpenExecutive/packages/core/openexecutive/orchestrator/executive.py", "finance-agent/src/agents/ceo-copilot"],
        notes={"en": "Runs as Open Executive when executive.provider = openexecutive; otherwise as our own agent.", "uz": "executive.provider = openexecutive bo'lsa Open Executive sifatida, aks holda bizning agentimiz sifatida ishlaydi."}))
    dump(ddir / "leadership/agents/coo.yaml", dict(id="coo", order=1, name={"en": "COO agent", "uz": "Ijrochi AI (COO)"}, persona="Saffon",
        role={"en": "Runs daily operations and routes work to every department", "uz": "Kundalik operatsiyalarni boshqaradi va ishni bo'limlarga taqsimlaydi"},
        reports_to="ceo", tier="T2", prompt=COO_PROMPT, tools=HEAD_TOOLS, authority=dict(level="propose", spend_limit_uzs=0, approver="leadership.ceo"),
        schedules=[dict(cron="daily@06:30", task={"en": "Collect department reports for the CEO brief", "uz": "CEO hisoboti uchun bo'lim hisobotlarini yig'"}),
                   dict(cron="daily@20:30", task={"en": "Check today's deadlines and collect results", "uz": "Bugungi muddatlarni tekshir va natijalarni yig'"})],
        status="pilot", sources=[JL + "jarvis/rules/communication-rules.md", "internal/shared/rules/system.md", "coordination-app/src (agent registry)"]))

    number = {"moliya": 1, "marketing": 2, "savdo": 3, "hr": 4, "xavfsizlik": 5, "rnd": 6, "taminot": 7, "shariat": 8, "data": 9, "workflow": 10,
              "texnologiya": 11, "cx": 12, "yuridik": 13, "bi": 14, "avtomatlashtirish": 15, "bilim": 16}
    for sd in SEED["depts"]:
        cfg = DEPTS[sd["key"]]
        did = cfg["id"]
        dept_name = {"en": sd["name"], "uz": sd["name"]}
        english = {"moliya": "Finance", "marketing": "Marketing", "savdo": "Sales", "hr": "HR", "xavfsizlik": "Security", "rnd": "R&D",
                   "taminot": "Procurement", "shariat": "Shariah compliance", "data": "Data and warehouse", "workflow": "Workflow Studio",
                   "texnologiya": "Technology AI", "cx": "Customer experience", "yuridik": "Legal", "bi": "Analytics and BI",
                   "avtomatlashtirish": "Automation", "bilim": "Knowledge"}[did]
        dept_name["en"] = english
        director = None
        if sd.get("dir"):
            persona = split_name(sd["roles"][0]["n"])[1]
            director = {"persona": persona, "title": sd["dir"]["title"], "order": sd["dir"]["order"]}
        category = "platform" if cfg.get("platform") else ("ai-service" if sd.get("flat") else "department")
        dump(ddir / did / "department.yaml", dict(id=did, number=number[did], name=dept_name,
            description=sd.get("note") or "", color=sd["color"], category=category, always_on=False, default_enabled=False,
            readiness=cfg["readiness"], director=director, sources=cfg["sources"]))
        if cfg.get("ids") is None:  # Workflow Studio: one service agent, the node list lives in the description
            dump(ddir / did / "agents/studio.yaml", dict(id="studio", name={"en": "Workflow Studio (n8n)", "uz": "Workflow Studio (n8n)"},
                role={"en": "Visual flow editor with our Claude, POS, Telegram and DWH nodes (self-hosted n8n)",
                      "uz": "Bizning Claude, POS, Telegram va DWH tugunlarimiz bilan vizual oqim muharriri (o'z serverimizdagi n8n)"},
                kind="job", tier="T0", default=True, status="none", sources=[],
                notes={"en": "Nodes: AI (Claude), data (BILLZ/SQL), action (Telegram/HTTP), webhook trigger, cron trigger, if/set logic.",
                       "uz": "Tugunlar: AI (Claude), ma'lumot (BILLZ/SQL), amal (Telegram/HTTP), webhook trigger, cron trigger, if/set mantiq."}))
            continue
        roles = sd["roles"]
        if cfg.get("collapse_buyers"):
            buyers = roles[1:]
            roles = [roles[0], {"n": "Toifa xaridori", "d": {"en": "Buys one product category: assortment, sizes, margin and supplier terms",
                                                             "uz": "Bitta mahsulot toifasini xarid qiladi: assortiment, o'lchamlar, marja va ta'minotchi shartlari"},
                                "dot": "g", "st": best(*[b["st"] for b in buyers]), "pr": ["retail-shop"],
                                "note": {"en": "Run one copy per category in company.yaml (copies: [...]). The reference architecture has five: "
                                               + ", ".join(split_name(b["n"])[0] for b in buyers) + ".",
                                         "uz": "company.yaml'da har bir toifa uchun bitta nusxa ishga tushiring (copies: [...]). Namunaviy arxitekturada beshta: "
                                               + ", ".join(split_name(b["n"])[0] for b in buyers) + "."}}]
        for i, r in enumerate(roles):
            lid = cfg["ids"][i]
            title, persona = split_name(r["n"])
            is_head = lid == "head"
            kind = cfg.get("kind", {}).get(lid, "job" if cfg.get("platform") else "agent")
            tier = cfg.get("tier", {}).get(lid) or ("T0" if kind == "job" else ("T1" if sd.get("flat") else "T2"))
            tools = list(HEAD_TOOLS if is_head else (JOB_TOOLS if kind == "job" else WORKER_TOOLS))
            tools += [t for t in cfg["tools"].get("*", []) if t not in tools] if kind != "job" else []
            tools += [t for t in cfg["tools"].get(lid, []) if t not in tools]
            if kind == "job":
                tools = [t for t in tools if t.startswith("builtin:")]
            status = r["st"]
            sources = [REPO[p] for p in r.get("pr", []) if p in REPO]
            jl = cfg.get("jl", {}).get(lid)
            if jl:
                sources.append(jl[0])
                status = best(status, jl[1])
            name = {"en": title, "uz": title}
            desc = r["d"] if isinstance(r.get("d"), dict) else {"en": "", "uz": ""}
            default = (r.get("dot") == "g") and not cfg.get("default_off")
            data = dict(id=lid, order=i, name=name, persona=persona,
                        role={"en": desc.get("en") or title, "uz": desc.get("uz") or title},
                        kind=kind, tier=tier, default=default,
                        prompt=role_prompt(dept_name, name, desc, r.get("note")) if kind == "agent" else "",
                        tools=tools)
            if cfg.get("authority", {}).get(lid):
                data["authority"] = cfg["authority"][lid]
            if cfg.get("schedules", {}).get(lid):
                data["schedules"] = [dict(cron=c, task={"en": t[0], "uz": t[1]}) for c, t in cfg["schedules"][lid]]
            scope = {"moliya.kassir": "location", "savdo.store-manager": "location", "savdo.visual-merch": "location",
                     "taminot.category-buyer": "category"}.get(f"{did}.{lid}")
            if scope:
                data["scope"] = scope
            data.update(status=status, sources=sources, notes=r.get("note") or "")
            if not is_head and lid != "head" and "head" in cfg["ids"] and not sd.get("flat"):
                data["reports_to"] = "head"
            dump(ddir / did / "agents" / f"{lid}.yaml", data)

    for xd in EXTRA_DEPTS:
        did = xd["id"]
        dump(ddir / did / "department.yaml", dict(id=did, number=xd["number"], name=xd["name"], description=xd["description"], color=xd["color"],
                                                 category="department", readiness=xd["readiness"], sources=xd["sources"]))
        for i, (lid, name, role, tier, status, tools) in enumerate(xd["agents"]):
            is_head = lid == "head"
            data = dict(id=lid, order=i, name=name, role=role, tier=tier, default=True,
                        prompt=role_prompt(xd["name"], name, role, None),
                        tools=(HEAD_TOOLS if is_head else WORKER_TOOLS) + tools, status=status, sources=xd["sources"][:1])
            if not is_head:
                data["reports_to"] = "head"
            if f"{did}.{lid}" == "sifat.inspector":
                data["scope"] = "location"
            dump(ddir / did / "agents" / f"{lid}.yaml", data)
    print("catalog written to", ddir)


if __name__ == "__main__":
    main()
