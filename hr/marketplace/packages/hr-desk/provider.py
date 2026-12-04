"""The HR desk (2026-11-19): full HR records for the people allowed to see them, one search, and «write to candidate»;
2026-11-20: the reserve searched by role, skills and resume words (hr_find_candidates) and people added to it or onto a
vacancy, or moved onto one (hr_add_to_reserve, hr_add_candidate, hr_move_to_vacancy, hr_update_candidate: `write: true`, previewed, run on an
approval; hrapp/apps/hr/agents/reserve.py).

Who may see what is decided in hrapp/apps/hr/agents/full.py from who asked (engine.asker, set by CompanyAPI from the
sender's account), never from the prompt: the owner, HR's approvers and HR web accounts with the page's permission, in a
private chat. Everyone else gets a refusal and keeps the anonymized tools (timeoff, payroll_summary, candidates).
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _sibling(name: str):
    """cabinet.py / sqlro.py next to this file (a package is not an importable module: loaded by path)."""
    spec = importlib.util.spec_from_file_location(f"hrapp_pkg_hr_desk_{name}", HERE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


DESK_AGENTS = ("hr.head", "hr.payroll")


def _yes(value) -> bool:
    """A model may send a boolean as text («false», «0», «yoʻq»): only those mean no; empty means the default (yes)."""
    if isinstance(value, str):
        return value.strip().lower() not in ("false", "0", "no", "yo'q", "yoʻq", "нет", "off")
    return value is not False and value != 0

GUIDE = {
    "en": (
        "The whole HR cabinet (hr-desk, read only; the code decides from who asked whether they may see it — call the "
        "tool, never refuse or guess first):\n"
        "- STATISTICS («give me statistics», «how many employees», «how are the vacancies going», «who did not pass the "
        "lessons», «дай статистику», «сколько сотрудников», «как идут вакансии», «кто не прошёл уроки») → hr_stats "
        "(section: staff | vacancies | lessons | empty = all; period: today | week | month | last_month | year | YYYY-MM "
        "or date_from/date_to; filial, department; for lessons who = one employee). The code counts every number — "
        "never recount, never delegate it. Answer in the asker's language (Uzbek Latin or Russian), at most 30 lines: "
        "the problems first (signals), then the conclusion and the key numbers. A hidden section: say they have no "
        "right to it; pay sums only when payroll_fund came.\n"
        "- pay, oylik, ish haqi, otchot, qo'lga, oklad, KPI, bonus → hr_pay_sheet (the page «Xodimlar ish haqi»: "
        "month YYYY-MM, filial / bolim / lavozim / name filters; totals and by_filial / by_bolim are the page's own). "
        "One person → hr_pay_person. Archive / closed months → hr_pay_months. Jarima, bonus, tuzatish, avans, qarz, "
        "savdo fayli → hr_pay_entries. Rules (KPI %, tiers, staj, kechikish, formulas) → hr_pay_rules. Who changed a "
        "closed month → hr_pay_journal.\n"
        "- staff → hr_staff (all, paged); one employee's page → hr_employee.\n"
        "- davomat / late / kelmagan for any period, whole company → hr_attendance_report (kind LATE / ABSENT); today's "
        "check-ins (keldi / kechikdi / hali kelmadi) → hr_checkin_today; one person's month of marks → hr_checkin_month.\n"
        "- o'qitish, dars, test → hr_onboarding, one test's answers → hr_lesson.\n"
        "- vakansiyalar with candidate counts, reserve, outreach → hr_recruitment; recruiter chats → hr_recruiter_chats; "
        "one candidate → hr_candidate; the reserve by role or skill → hr_find_candidates. Ta'til → hr_time_off; waiting "
        "requests (kutilayotgan / ожидают) → hr_time_off(status=PENDING) with NO dates — never pick a period yourself.\n"
        "- Any name, surname, K-number, @username, phone, vacancy or office → hr_find FIRST (one call; it forgives "
        "spelling, Cyrillic/Latin, Polatov=Pulatov and typos; the card has stage, messages, answer, score, invites).\n"
        "- Anything else in the database → hr_db_schema then hr_db_query (one SELECT; owner and approvers only).\n"
        "Rules: give the numbers exactly as the tool returns them (so'm), never recount or round differently; a tool's "
        "`totals` is the page's total. When `page.complete` is false, either call again with `page.next_offset` until "
        "you have every row, or say plainly how many of how many you show — never present part of a list as the whole. "
        "If an answer says CUT or INCOMPLETE, say so. When a tool says the data is not there (empty, no rows, error), "
        "say that honestly in one line — never invent. Status OPEN = the month is still counted live; CLOSED = archived."),
    "uz": (
        "Butun HR kabineti (hr-desk, faqat o'qish; kim so'raganini kod tekshiradi — avval vositani chaqir, o'zing rad "
        "etma va taxmin qilma):\n"
        "- STATISTIKA («statistika ber», «nechta xodim», «vakansiyalar qanday», «kim darsdan o'tmadi», «дай статистику», "
        "«сколько сотрудников», «как идут вакансии», «кто не прошёл уроки») → hr_stats (section: xodimlar | vakansiyalar "
        "| darslar | bo'sh = hammasi; period: bugun | hafta | oy | otgan_oy | yil | YYYY-MM yoki date_from/date_to; "
        "filial, department; darslarda who = bitta xodim). Sonlarni kod hisoblaydi — o'zing qayta hisoblama, delegate "
        "qilma. Javob: so'ragan tilida (o'zbekcha lotin yoki ruscha), 30 qatordan oshmasin: avval muammo (signals), "
        "keyin xulosa va asosiy raqamlar. hidden bo'lgan bo'lim — «bunga ruxsatingiz yo'q» de; maosh summasi faqat "
        "payroll_fund kelganda.\n"
        "- oylik, ish haqi, otchot, qo'lga, oklad, KPI, bonus → hr_pay_sheet («Xodimlar ish haqi» sahifasi: oy YYYY-MM, "
        "filial / bolim / lavozim / ism filtrlari; totals va by_filial / by_bolim — sahifaning o'z jami). Bitta odam → "
        "hr_pay_person. Arxiv / yopilgan oylar → hr_pay_months. Jarima, bonus, tuzatish, avans, qarz, savdo fayli → "
        "hr_pay_entries. Qoidalar (KPI %, pog'onalar, staj, kechikish, formulalar) → hr_pay_rules. Yopilgan oyni kim "
        "o'zgartirgan → hr_pay_journal.\n"
        "- xodimlar → hr_staff (hammasi, sahifalab); bitta xodim sahifasi → hr_employee.\n"
        "- davomat / kechikkanlar / kelmaganlar istalgan davrda, butun kompaniya → hr_attendance_report (kind LATE / "
        "ABSENT); bugungi belgilar (keldi / kechikdi / hali kelmadi) → hr_checkin_today; bir odamning oylik belgilari → "
        "hr_checkin_month.\n"
        "- o'qitish, dars, test → hr_onboarding, bitta test javoblari → hr_lesson.\n"
        "- vakansiyalar va nomzodlar soni, rezerv, outreach → hr_recruitment; rekruter suhbatlari → hr_recruiter_chats; "
        "bitta nomzod → hr_candidate; lavozim/ko'nikma bo'yicha rezerv → hr_find_candidates. Ta'til → hr_time_off; kutilayotgan "
        "arizalar → hr_time_off(status=PENDING) sanasiz — davrni o'zing tanlama.\n"
        "- Ism, familiya, K-raqam, @username, telefon, vakansiya yoki ofis nomi → AVVAL hr_find (bitta chaqiruv: "
        "imlo, kirill/lotin, Polatov=Pulatov va xatolarni kechiradi, kartada bosqich, yozishma, javob, ball, taklif).\n"
        "- Bazadagi boshqa har qanday savol → hr_db_schema, keyin hr_db_query (bitta SELECT; faqat egasi va "
        "tasdiqlovchilar).\n"
        "Qoidalar: raqamlarni vosita qaytargandek ber (so'm), qayta hisoblama; `totals` — sahifaning jami. "
        "`page.complete` false bo'lsa, `page.next_offset` bilan yana chaqirib hamma qatorni ol yoki nechtadan nechtasini "
        "ko'rsatayotganingni ochiq ayt — ro'yxatning bir qismini butuni deb berma. Javobda CUT yoki INCOMPLETE bo'lsa, "
        "ayt. Ma'lumot yo'q bo'lsa (bo'sh, qator yo'q, xato), bir qatorda halol ayt — o'ylab topma. OPEN — oy hali jonli "
        "hisoblanmoqda; CLOSED — arxivlangan."),
}


# The owner, 30.11: «как Ritm — один инструмент для доступа ко всему, сам решает как с ним работать» and «не стать
# шаблонным: любую инфу в любом типе и в любых стилях, рассчитывать как угодно». Every HR agent the person talks to gets
# the whole database (read, change, a file) and no fixed answer shape; the code still decides who may (cabinet.everyone).
DB_GUIDE = {
    "en": (
        "The HR database is yours to use (the code decides from who asked whether they may: always call, never refuse "
        "first):\n"
        "- hr_db_schema → which tables and columns exist (call it first when unsure); hr_db_query → one SELECT for "
        "anything: candidates and the reserve (hr_candidate: job_id NULL = reserve), interviews (hr_interview_session "
        "status ACTIVE / DONE / ABANDONED, hr_interview_answer), every chat HR had — the recruiter's bot chats "
        "(hr_bot_chat), outreach (hr_outreach_contact / hr_outreach_message), HR's inner chats (hr_chat_*), what people "
        "wrote to HR's agents and what they answered (conversations / messages / participants: HR's only), employees, "
        "pay (hr_payroll_*, tiyin), attendance, and the accounting sync tables (onec_*) where an accounting system is connected.\n"
        "- Calculate in the SQL (SUM, AVG, COUNT, GROUP BY, comparisons, percentages): a number you give must be one a "
        "tool returned — that is checked.\n"
        "- hr_db_write → change data yourself (one INSERT / UPDATE / DELETE, up to 30 rows, on candidates, cards, "
        "comments, vacancies, the staff structure; it names only the table it changes — find ids first with hr_db_query "
        "and write them as values); when the person asked for the change, do it and tell them what "
        "changed (the answer has before/after and the journal number to undo). If the request is unclear about WHICH "
        "rows, ask first; never change pay, attendance or accounts (the tool refuses). A row from the company's Odoo "
        "(hr_external_ref) keeps what Odoo gives it (name, e-mail, department, job title, office, manager…): the tool "
        "refuses that change («refused: odoo_owned») — tell the person it is changed in Odoo and the hourly sync brings "
        "it here; HR's own fields and rows added by hand you change as before.\n"
        "- hr_make_file → a PDF, Excel, CSV or a picture of a table for them, built from one SELECT (+ your text): "
        "use it whenever they ask for a file, a document, a table to download or «pdf qilib ber».\n"
        "- Memory: what was said before is in the database (messages, hr_bot_chat, hr_outreach_message): look it up "
        "with hr_db_query instead of guessing; recall holds only notes.\n"
        "Answer in the form and style they ask for — a list, a table, prose, numbers only, a comparison, a file; no "
        "fixed template. Real names come back to them in your answer: use the placeholders you see as they are."),
    "uz": (
        "HR bazasi senga ochiq (kim so'raganiga qarab ruxsatni kod hal qiladi: doim chaqir, o'zing oldindan rad "
        "etma):\n"
        "- hr_db_schema → qaysi jadval va ustunlar bor (bilmasang avval shu); hr_db_query → istalgan savolga bitta "
        "SELECT: nomzodlar va rezerv (hr_candidate: job_id NULL = rezerv), suhbatlar (hr_interview_session status "
        "ACTIVE / DONE / ABANDONED, hr_interview_answer), HR ning barcha yozishmalari — rekruter bot chatlari "
        "(hr_bot_chat), outreach (hr_outreach_contact / hr_outreach_message), HR ichki chatlari (hr_chat_*), odamlar HR "
        "agentlariga nima yozgani va nima javob olgani (conversations / messages / participants: faqat HR niki), "
        "xodimlar, maosh (hr_payroll_*, tiyin), davomat, hisob tizimi ulangan bo'lsa uning jadvallari (onec_*).\n"
        "- Hisob-kitobni SQL da qil (SUM, AVG, COUNT, GROUP BY, solishtirish, foiz): beradigan har bir raqaming vosita "
        "qaytargan raqam bo'lsin — bu tekshiriladi.\n"
        "- hr_db_write → ma'lumotni o'zing o'zgartirasan (bitta INSERT / UPDATE / DELETE, 30 qatorgacha: nomzodlar, "
        "kartalar, izohlar, vakansiyalar, tuzilma; faqat o'zgartiriladigan jadval nomi bo'ladi — id larni avval "
        "hr_db_query bilan top va qiymat qilib yoz); odam so'ragan bo'lsa — qil va nima o'zgarganini ayt (javobda "
        "oldin/keyin va qaytarish uchun jurnal raqami bor). QAYSI qatorlar ekani noaniq bo'lsa, avval so'ra; maosh, "
        "davomat, akkauntlarni o'zgartirma (vosita rad etadi). Kompaniya Odoo sidan kelgan qator (hr_external_ref) "
        "Odoo bergan maydonlarini saqlaydi (ism, pochta, bo'lim, lavozim, filial, rahbar…): vosita buni rad etadi "
        "(«refused: odoo_owned») — odamga bu Odoo da o'zgartirilishini va har soatlik sinxronlash shu yerga olib "
        "kelishini ayt; HR ning o'z maydonlari va qo'lda qo'shilgan qatorlarni avvalgidek o'zgartirasan.\n"
        "- hr_make_file → PDF, Excel, CSV yoki jadval rasmi, bitta SELECT (+ sening matning) dan: fayl, hujjat, "
        "yuklab olinadigan jadval yoki «pdf qilib ber» so'ralganda.\n"
        "- Xotira: oldin nima gaplashilgani bazada (messages, hr_bot_chat, hr_outreach_message): taxmin qilma, "
        "hr_db_query bilan top; recall da faqat eslatmalar.\n"
        "Javobni so'ralgan shakl va uslubda ber — ro'yxat, jadval, matn, faqat raqam, solishtirish, fayl; qotib qolgan "
        "shablon yo'q. Haqiqiy ismlar odamga javobingda qaytadi: ko'rgan belgilaringni o'zgartirmasdan ishlat."),
}
DB_AGENTS = ("hr.head", "hr.payroll", "hr.recruiter")

# The owner, 02.12: «Агент должен уметь всё, что может дашборд» — one rule, no list of functions (webapi.py).
API_RULE = {
    "en": ("Everything the HR dashboard can do, you do through hr-desk:hr_api, as the person who asked: look at its "
           "catalog first (method LIST, path = a section or words), then call the address. Never say «I cannot» before "
           "you have checked the catalog. hr_db_write is only for what the dashboard has no button for: dismissal, "
           "archive, time off, pay and lessons go through hr_api, where their business rules are."),
    "uz": ("HR dashboard qila oladigan hamma narsani hr-desk:hr_api orqali, soʻragan odam nomidan qilasan: avval "
           "katalogini koʻr (method LIST, path = boʻlim yoki soʻzlar), keyin manzilni chaqir. Katalogni tekshirmasdan "
           "hech qachon «qila olmayman» dema. hr_db_write faqat dashboardda tugmasi yoʻq narsa uchun: ishdan "
           "boʻshatish, arxiv, taʼtil, maosh va darslar hr_api orqali, chunki ularning qoidalari oʻsha yerda."),
}

# HR's chat manner without a fixed shape (style.TO_STAFF told data to go «as a compact list in one paragraph» and the
# reserve answer card by card: the owner, 30.11, «не стать шаблонным»). Kept: short, mirrors the person, no padding.
FREE_FORM = {
    "en": ("How you write: you are a colleague in the owner's team on Telegram. The first line is the answer itself; "
           "mirror the person's language (Uzbek or Russian, mixed is fine), script and length; no preamble, no office "
           "formulas, at most one emoji. The shape is theirs to choose: a list, a table, a short line, a full report, "
           "a comparison, a file — whatever they asked for, or what fits best when they did not say. Never pad."),
    "uz": ("Qanday yozasan: sen egasining jamoasidagi hamkasbsan, Telegramda. Birinchi qator — javobning o'zi; odamning "
           "tili (o'zbek yoki rus, aralash ham bo'ladi), yozuvi va uzunligiga mosla; kirish so'zi, rasmiy iboralar yo'q, "
           "emoji ko'pi bilan bitta. Shaklni odam tanlaydi: ro'yxat, jadval, qisqa qator, to'liq hisobot, solishtirish, "
           "fayl — nima so'ragan bo'lsa, aytmagan bo'lsa eng mosini. Suv qo'shma."),
}
DESK_FREE = {
    "en": ("Full HR records (hr-desk tools): the code decides from who asked whether they may see them — call them and "
           "give what they return in full (names, phones, @usernames, pay, attendance); when a tool refuses, say in one "
           "line why (the refusal says it) and offer what is still open. The reserve and candidates by role, skill or "
           "resume words → hr_find_candidates (pool = reserve when they said reserve); add to the reserve → "
           "hr_add_to_reserve; onto a vacancy → hr_add_candidate; from the reserve onto a vacancy → hr_move_to_vacancy; "
           "a known person's card → hr_update_candidate. Put in only what the person said: never invent a resume."),
    "uz": ("To'liq HR ma'lumotlari (hr-desk vositalari): ko'rishga ruxsatni so'ragan odamga qarab kod hal qiladi — "
           "chaqir va qaytganini to'liq ber (ism, telefon, @username, maosh, davomat); vosita rad etsa, bir qatorda "
           "nega (rad javobida yozilgan) va nima ochiq qolganini ayt. Rezerv va nomzodlar lavozim, ko'nikma yoki "
           "rezyume so'zlari bo'yicha → hr_find_candidates (rezerv deyilsa pool = reserve); rezervga qo'shish → "
           "hr_add_to_reserve; vakansiyaga → hr_add_candidate; rezervdan vakansiyaga → hr_move_to_vacancy; ma'lum "
           "odamning kartasi → hr_update_candidate. Faqat odam aytganini yoz: rezyumeni o'ylab topma."),
}


def register(app):
    from hrapp.apps.hr.agents import full, reserve, style
    from hrapp.runtime import acting

    @app.context
    def how_to_write(agent, task):
        """HR's agents: the desk's rules, «suhbat oʻtkaz» = conduct an interview, and the owner's chat style."""
        if agent.get("department") != "hr" or agent.get("id") == "hr.onboarding":
            return None
        lang = str(getattr(app.engine, "lang", "") or "uz")
        lang = "en" if lang == "en" else "uz"
        text = "\n\n".join((DESK_FREE[lang], style.INTERVIEW_WORDS[lang], FREE_FORM[lang]))
        if agent.get("id") in DESK_AGENTS:
            text += "\n\n" + GUIDE[lang]
        if agent.get("id") in DB_AGENTS:
            text += "\n\n" + DB_GUIDE[lang] + "\n\n" + API_RULE[lang]
        return text

    def read(section, fn, **kw):
        acc = full.access(app.engine.asker(), section)
        if isinstance(acc, dict):
            return acc
        with app.store.using():
            return fn(acc, **kw)

    cabinet = _sibling("cabinet")
    sqlro = _sibling("sqlro")
    stat = _sibling("stat")

    # ------------------------------------------------------------------ one search, and what the chat is about (01.12)
    finder = _sibling("find")
    fokus = _sibling("fokus")
    focus = fokus.Focus()
    app.focus = focus                       # for tests and the exam script: the same memory the hooks use

    def _sections(asker):
        """(recruitment Access or None, staff Access or None) for this asker; refusals become None."""
        rec = cabinet.access(asker, "recruitment")
        staff = cabinet.access(asker, "staff")
        return (None if isinstance(rec, dict) else rec), (None if isinstance(staff, dict) else staff)

    def _remember(ref):
        """Put one record (a card's ref: K-196, X-12, S-3, V-2, O-1) at the front of this person's focus."""
        kinds = {"K": "candidate", "X": "employee", "S": "staff", "V": "vacancy", "O": "office"}
        head, _, num = str(ref or "").partition("-")
        if head in kinds and num.isdigit():
            focus.add(fokus.person_key(app.engine.asker()), kinds[head], int(num))

    KINDS = {"candidate": "candidate", "nomzod": "candidate", "kandidat": "candidate", "rezerv": "candidate",
             "employee": "employee", "xodim": "employee", "staff": "employee", "vacancy": "vacancy",
             "vakansiya": "vacancy", "office": "office", "ofis": "office", "filial": "office"}

    @app.tool("hr_find")
    def hr_find(what="", kind="", limit=0):
        asker = app.engine.asker()
        rec, staff = _sections(asker)
        kinds = set()
        if rec is not None:
            kinds |= {"candidate", "vacancy", "office"}
        if staff is not None:
            kinds |= {"employee", "vacancy", "office"}
        if not kinds:
            return cabinet.access(asker, "recruitment")
        want = KINDS.get(str(kind or "").strip().lower())
        if want:
            if want not in kinds:
                return cabinet.access(asker, "staff" if want == "employee" else "recruitment")
            kinds = {want}
        with app.store.using():
            with cabinet.read_only():
                out = finder.search(str(what or ""), kinds, profiles=staff.profiles() if staff is not None else None,
                                    everyone=bool(staff is not None and staff.everyone), limit=limit or finder.LIMIT)
        cards = out.get("cards") or []
        if cards and (out.get("found") == 1 or out.get("by") in ("reference", "username", "phone")):
            _remember(cards[0].get("ref"))
        return out

    TOUCHES = ("hr_candidate", "write_to_candidate", "hr_update_candidate", "hr_move_to_vacancy")
    _REF_IN = __import__("re").compile(r'"(?:ref|candidate)":\s*"K-(\d{1,9})"')

    if hasattr(app, "on"):
        @app.on("tool_call")
        def opened(agent=None, name="", input=None, error=False, depth=0, result="", **_):
            """A card the agent opened or acted on goes to the front of the focus."""
            tool = str(name or "").split("__", 1)[-1]
            if error or not str(name or "").startswith("hr-desk__") or tool not in TOUCHES:
                return
            got = _REF_IN.findall(str(result or "")[:800]) or fokus.k_numbers((input or {}).get("who"))
            if len(set(got)) == 1:
                focus.add(fokus.person_key(app.engine.asker()), "candidate", int(got[0]))

        @app.on("turn_end")
        def said(agent=None, task="", text="", tools=None, depth=0, **_):
            """An HR answer (or the person's own message) that names exactly one K-number: that person is the topic."""
            if depth or not str(agent or "").startswith("hr."):
                return
            for words in (task, text):
                got = set(fokus.k_numbers(words))
                if len(got) == 1:
                    focus.add(fokus.person_key(app.engine.asker()), "candidate", got.pop())
                    return

    @app.context
    def what_we_talk_about(agent, task):
        """«Hozirgi suhbat: K-196 …» before the question, for someone who may still read recruiting."""
        if agent.get("department") != "hr" or agent.get("id") == "hr.onboarding":
            return None
        asker = app.engine.asker()
        items = focus.get(fokus.person_key(asker))
        if not items:
            return None
        rec, staff = _sections(asker)
        if rec is None:
            return None
        with app.store.using():
            described = fokus.describe(items, profiles=staff.profiles() if staff is not None else None)
        masker = getattr(app.engine, "masker", None)
        masker = masker() if callable(masker) else None
        if masker is not None:                 # the names reach the model as the placeholders the tools gave it
            for _, name, _ in described:
                masker.know(name, "PERSON")
        return fokus.line(described)

    def desk(section, fn, **kw):
        """A cabinet read: rights from who asked (cabinet.access), then the page's own function, rolled back."""
        acc = cabinet.access(app.engine.asker(), section)
        if isinstance(acc, dict):
            return acc
        with app.store.using():
            with cabinet.read_only():
                return fn(acc, **kw)

    @app.tool("hr_staff")
    def hr_staff(query="", department="", status="", limit=0, filial="", offset=0):
        return desk("staff", cabinet.staff, query=query, department=department, filial=filial, status=status,
                    offset=offset)

    @app.tool("hr_person")
    def hr_person(who=""):
        return read("staff", full.person, who=str(who or ""))

    @app.tool("hr_payroll")
    def hr_payroll(period="", who="", months=1):
        return read("payroll", full.payroll, period=period, who=who, months=months)

    @app.tool("hr_attendance")
    def hr_attendance(date_from="", date_to="", who="", kind="", filial="", offset=0):
        return desk("attendance", cabinet.attendance, date_from=date_from, date_to=date_to, filial=filial, who=who,
                    kind=kind, offset=offset)

    # ------------------------------------------------------------------ the whole cabinet (2026-11-20)
    @app.tool("hr_pay_sheet")
    def hr_pay_sheet(month="", filial="", bolim="", lavozim="", name="", offset=0, limit=0, rows=True):
        return desk("payroll", cabinet.pay_sheet, month=month, filial=filial, bolim=bolim, lavozim=lavozim, name=name,
                    offset=offset, limit=limit or None, rows=_yes(rows))

    @app.tool("hr_pay_months")
    def hr_pay_months(**_ignored):
        return desk("payroll", cabinet.pay_months)

    @app.tool("hr_pay_person")
    def hr_pay_person(who="", month=""):
        return desk("payroll", cabinet.pay_person, who=str(who or ""), month=month)

    @app.tool("hr_pay_entries")
    def hr_pay_entries(month="", kind="", who="", offset=0):
        return desk("payroll", cabinet.pay_entries, month=month, kind=kind, who=who, offset=offset)

    @app.tool("hr_pay_rules")
    def hr_pay_rules(**_ignored):
        return desk("payroll", cabinet.pay_rules)

    @app.tool("hr_pay_journal")
    def hr_pay_journal(month="", offset=0):
        return desk("payroll", cabinet.pay_journal, month=month, offset=offset)

    @app.tool("hr_employee")
    def hr_employee(who=""):
        return desk("staff", cabinet.employee, who=str(who or ""))

    @app.tool("hr_attendance_report")
    def hr_attendance_report(date_from="", date_to="", filial="", who="", kind="", offset=0):
        return desk("attendance", cabinet.attendance, date_from=date_from, date_to=date_to, filial=filial, who=who,
                    kind=kind, offset=offset)

    @app.tool("hr_checkin_today")
    def hr_checkin_today(filial=""):
        return desk("attendance", cabinet.checkin_today, filial=filial)

    @app.tool("hr_checkin_month")
    def hr_checkin_month(who="", month=""):
        return desk("attendance", cabinet.checkin_month, who=str(who or ""), month=month)

    @app.tool("hr_onboarding")
    def hr_onboarding(status="", offset=0):
        return desk("onboarding", cabinet.onboarding, status=status, offset=offset)

    @app.tool("hr_lesson")
    def hr_lesson(who="", lesson_id=0):
        return desk("onboarding", cabinet.lesson, who=str(who or ""), lesson_id=lesson_id or None)

    @app.tool("hr_recruitment")
    def hr_recruitment(status="", offset=0):
        return desk("recruitment", cabinet.recruitment, status=status, offset=offset)

    @app.tool("hr_recruiter_chats")
    def hr_recruiter_chats(days=30, offset=0):
        return desk("recruitment", cabinet.recruiter_chats, days=days, offset=offset)

    @app.tool("hr_time_off")
    def hr_time_off(date_from="", date_to="", status="", offset=0):
        return desk("time_off", cabinet.time_off, date_from=date_from, date_to=date_to, status=status, offset=offset)

    # ------------------------------------------------------------------ statistics for HR's leadership (2026-11-26)
    @app.tool("hr_stats")
    def hr_stats(section="", period="", date_from="", date_to="", filial="", department="", who=""):
        """Staff / vacancies / lessons in numbers counted here (stat.py); each section on the asker's own right."""
        try:
            days = int(((getattr(app, "config", None) or {}).get("probation_days")) or stat.PROBATION_DAYS)
        except (TypeError, ValueError, AttributeError):
            days = stat.PROBATION_DAYS
        with app.store.using():
            with cabinet.read_only():
                return stat.stats(cabinet, app.engine.asker(), section=section, period=period, date_from=date_from,
                                  date_to=date_to, filial=filial, department=department, who=who,
                                  probation_days=days)

    def whole_db():
        person = app.engine.asker()
        if cabinet.everyone(person):
            return None
        if person and person.get("in_group"):
            return full.refusal("Asked in a group: the HR database is read only in a private chat. Nothing was read.")
        return full.refusal("The whole HR database (hr_db_query) is only for the owner and HR's / finance's approvers: "
                            "a query cannot keep an HR account's scope. Use the cabinet tools. Nothing was read.")

    @app.tool("hr_db_schema")
    def hr_db_schema(table="", offset=0):
        refused = whole_db()
        if refused is not None:
            return refused
        with app.store.using() as alias:
            return sqlro.schema_answer(alias, table=str(table or ""), offset=offset)

    @app.tool("hr_db_query")
    def hr_db_query(sql="", offset=0):
        refused = whole_db()
        if refused is not None:
            return refused
        with app.store.using() as alias:
            return sqlro.query(alias, str(sql or ""), offset=offset)

    # ------------------------------------------------------------------ the write door and files (2026-11-30)
    sqlrw = _sibling("sqlrw")
    files = _sibling("files")
    if hasattr(app, "migrate"):            # the journal; sqlrw.write makes it too (IF NOT EXISTS) before its first row
        app.migrate(sqlrw.SCHEMA)

    def may_write():
        """None when this change may run: an approval a person who may decide pressed (the engine checked who), or
        the owner / an HR or finance approver asking in a private chat. Anybody else — and a run nobody asked — is
        refused here, in the dry run too, so no approval is ever asked for in their name."""
        if (acting.current() or {}).get("approval"):
            return None
        person = app.engine.asker()
        if cabinet.everyone(person):
            return None
        if person and person.get("in_group"):
            return full.refusal("Asked in a group: HR's data is changed only from a private chat. Nothing changed.")
        return full.refusal("Only the owner and HR's / finance's approvers change HR's data through the agent (this "
                            "person's Telegram account is neither). Nothing changed.")

    @app.tool("hr_db_write")
    def hr_db_write(sql="", expect="", dry_run=False):
        refused = may_write()
        if refused is not None:
            return refused
        person = app.engine.asker() or {}
        call = acting.current() or {}
        who = {"name": person.get("name") or call.get("decided_by") or "", "telegram_id": person.get("telegram_id"),
               "agent": call.get("agent") or "", "approval": call.get("approval")}
        with app.store.using() as alias:
            return sqlrw.write(alias, str(sql or ""), dry_run=_yes(dry_run) if dry_run not in (False, None, "") else False,
                               who=who, expect=expect)

    # ------------------------------------------------------------------ the dashboard's own API (2026-12-02)
    _sibling("webapi").register(app)

    @app.tool("hr_make_file")
    def hr_make_file(format="pdf", sql="", title="", text="", name=""):
        refused = whole_db()
        if refused is not None:
            return refused
        with app.store.using() as alias:
            return files.make(sqlro, alias, fmt=str(format or "pdf"), sql=str(sql or ""), title=str(title or ""),
                              text=str(text or ""), name=str(name or ""))

    @app.tool("hr_vacancies")
    def hr_vacancies(status=""):
        return read("recruitment", full.vacancies, status=status)

    @app.tool("hr_candidates")
    def hr_candidates(query="", pool="", stage="", vacancy="", limit=15):
        return read("recruitment", full.candidates, query=query, pool=pool, stage=stage, vacancy=vacancy, limit=limit)

    @app.tool("hr_candidate")
    def hr_candidate(who=""):
        return read("recruitment", full.candidate, who=str(who or ""))

    @app.tool("hr_search")
    def hr_search(words="", limit=10):
        asker = app.engine.asker()
        sections = [s for s in ("recruitment", "staff") if not isinstance(full.access(asker, s), dict)]
        if not sections:
            return full.access(asker, "recruitment")
        acc = full.access(asker, sections[0])
        with app.store.using():
            return full.search(acc, str(words or ""), limit=limit, sections=sections)

    @app.tool("write_to_candidate")
    def write_to_candidate(who=""):
        approval = (acting.current() or {}).get("approval")
        asker = app.engine.asker()
        acc = full.access(asker, "recruitment")
        if isinstance(acc, dict):
            if not approval:                      # nobody asked (an approved call runs without an asker): refused
                return acc
            acc = full.Access(True, name="approval")
        if not approval and not acc.may_decide():
            waiting = app.engine.propose("hr-desk:write_to_candidate", {"who": str(who or "")})
            if waiting is not None:
                return waiting
        with app.store.using():
            return full.write_to_candidate(acc, str(who or ""), approved=bool(approval), model=_model(app))

    # ------------------------------------------------------------------ the reserve (2026-11-20)
    def _lang():
        asker = app.engine.asker() or {}
        call = acting.current() or {}
        return str(call.get("lang") or asker.get("language") or getattr(app.engine, "lang", "") or "uz")

    def _base():
        """The HR cabinet's address for the card links: company.yaml `web.public_url` (else the page's path alone)."""
        try:
            import yaml
            cfg = yaml.safe_load((app.company_dir / "company.yaml").read_text(encoding="utf-8")) or {}
            return str(((cfg.get("web") or {}).get("public_url")) or "")
        except Exception:  # noqa: BLE001 — no file, no address: the path still names the page
            return ""

    def writer():
        """Who may make a reserve change now: the asker with HR's recruiting rights (full.access, from who asked), or —
        with nobody asking — the approval a person gave (the engine runs the approved call). Else the refusal."""
        call = acting.current() or {}
        acc = full.access(app.engine.asker(), "recruitment")
        if isinstance(acc, dict):
            if not call.get("approval"):
                return acc
            acc = full.Access(True, name="approval")
        return acc

    @app.tool("hr_find_candidates")
    def hr_find_candidates(what="", pool="", vacancy="", stage="", limit=10, offset=0):
        return read("recruitment", reserve.find, what=str(what or ""), pool=str(pool or ""), vacancy=str(vacancy or ""),
                    stage=str(stage or ""), limit=limit, base=_base(), offset=offset)

    # «Alisher Karimov degan yangi nomzod yarat … va uni IT mutaxassis boʻyicha suhbat qil» (01.12, approval #11):
    # one approved call now adds the person AND writes to them (`interview`), so nothing waits for an agent nobody
    # wakes after the button; the line the approver reads is HR's words in their language, never a tool's hint.
    SAID = {
        "uz": {"updated": "{name} kartasi oʻzgartirildi ({ref}).",
               "reserve": "{name} rezervga qoʻshildi ({ref}), vakansiyasiz.",
               "candidate": "{name} «{vacancy}» vakansiyasiga nomzod qilib qoʻshildi ({ref}).",
               "moved": "{name} «{vacancy}» vakansiyasiga oʻtkazildi ({ref}).",
               "wrote": " Unga Telegramdan yozildi: javob bersa, suhbatni rekruter oʻzi oʻtkazadi.",
               "draft": " Unga birinchi xabar tayyor, HR tasdigʻini kutyapti.",
               "not_wrote": " Unga yozib boʻlmadi: {why}.",
               "will_write": " Keyin unga Telegramdan yoziladi va suhbat boshlanadi."},
        "ru": {"updated": "Карточка {name} изменена ({ref}).",
               "reserve": "{name} добавлен(а) в резерв ({ref}), без вакансии.",
               "candidate": "{name} добавлен(а) кандидатом на вакансию «{vacancy}» ({ref}).",
               "moved": "{name} переведён(а) на вакансию «{vacancy}» ({ref}).",
               "wrote": " Ему(ей) написали в Telegram: когда ответит, рекрутер сам проведёт собеседование.",
               "draft": " Первое сообщение готово и ждёт подтверждения HR.",
               "not_wrote": " Написать не получилось: {why}.",
               "will_write": " Затем ему(ей) напишут в Telegram и начнут собеседование."},
        "en": {"updated": "{name}'s card was changed ({ref}).",
               "reserve": "{name} was added to the reserve ({ref}), with no vacancy.",
               "candidate": "{name} was added as a candidate for «{vacancy}» ({ref}).",
               "moved": "{name} was moved onto «{vacancy}» ({ref}).",
               "wrote": " They were written to on Telegram: when they answer, the recruiter runs the interview.",
               "draft": " The first message is ready and waits for HR's approval.",
               "not_wrote": " Could not write to them: {why}.",
               "will_write": " Then they are written to on Telegram and the interview starts."},
    }

    def _said_lang():
        lang = _lang()
        return lang if lang in SAID else ("ru" if lang.startswith("ru") else "uz")

    def _focus_key():
        """Whose focus a change belongs to: the asker, or — in an approved call, where nobody asks — who asked for it."""
        key = fokus.person_key(app.engine.asker())
        approval = (acting.current() or {}).get("approval")
        if key is None and approval:
            try:
                from hrapp.apps.operations.models import Approval
                kept = Approval.objects.filter(id=int(approval)).values_list("asked_by", flat=True).first()
            except Exception:  # noqa: BLE001 — no focus is better than a failed change
                kept = None
            if kept and str(kept).startswith("telegram:"):
                key = ("tg", str(kept).split(":", 1)[1])
        return key

    def _after(out, kind, acc, interview):
        """A change that went through: the person becomes the focus, `interview` writes to them, and the message is a
        human line in the reader's language (kind: reserve | candidate | moved | updated)."""
        if not isinstance(out, dict) or not out.get("done"):
            return out
        card = out.get("added") or out.get("moved") or out.get("person") or {}
        ref = str(card.get("ref") or "")
        words = SAID[_said_lang()]
        text = words[kind].format(name=card.get("name") or ref, ref=ref,
                                  vacancy=card.get("vacancy") or card.get("wanted_position") or "")
        if ref.startswith("K-") and ref[2:].isdigit():
            focus.add(_focus_key(), "candidate", int(ref[2:]))
        if _yes(interview) and interview not in (None, "", False) and ref:
            approval = (acting.current() or {}).get("approval")
            wrote = full.write_to_candidate(acc, ref, approved=bool(approval), model=_model(app))
            out["interview"] = wrote
            if wrote.get("done"):
                text += words["wrote"]
            elif wrote.get("draft_id"):
                text += words["draft"]
            else:
                text += words["not_wrote"].format(why=str(wrote.get("error") or "")[:160])
        out["message"] = text
        return out

    def _preview(out, interview):
        """The approver reads what will happen, the interview included."""
        if isinstance(out, dict) and out.get("preview") and _yes(interview) and interview not in (None, "", False):
            out["preview"] = str(out["preview"]) + SAID[_said_lang()]["will_write"]
        return out

    @app.tool("hr_add_to_reserve")
    def hr_add_to_reserve(name="", telegram="", phone="", position="", notes="", dry_run=False, interview=False):
        acc = writer()
        if isinstance(acc, dict):
            return acc
        with app.store.using():
            out = reserve.add_to_reserve(acc, name, telegram, phone, position, notes, dry_run=bool(dry_run),
                                         lang=_lang(), base=_base(), acting_call=acting.current())
            if dry_run and isinstance(out, dict) and out.get("preview") and str(position or "").strip():
                job, _ = reserve.vacancy_of(position)          # an open vacancy fits: the reserve is the wrong place
                if job is not None:
                    out["vacancy_fits"] = job.title
                    out["note"] = (f"An open vacancy fits: «{job.title}». Unless HR said «reserve», put them on it "
                                   f"with hr_add_candidate(vacancy=«{job.title}») instead.")
            return _preview(out, interview) if dry_run else _after(out, "reserve", acc, interview)

    @app.tool("hr_add_candidate")
    def hr_add_candidate(name="", vacancy="", telegram="", phone="", position="", notes="", dry_run=False,
                         interview=False):
        acc = writer()
        if isinstance(acc, dict):
            return acc
        with app.store.using():
            out = reserve.add_candidate(acc, name, vacancy, telegram, phone, position, notes, dry_run=bool(dry_run),
                                        lang=_lang(), base=_base(), acting_call=acting.current())
            return _preview(out, interview) if dry_run else _after(out, "candidate", acc, interview)

    @app.tool("hr_move_to_vacancy")
    def hr_move_to_vacancy(who="", vacancy="", dry_run=False, interview=False):
        acc = writer()
        if isinstance(acc, dict):
            return acc
        with app.store.using():
            out = reserve.move_to_vacancy(acc, who, vacancy, dry_run=bool(dry_run), lang=_lang(), base=_base(),
                                          acting_call=acting.current())
            return _preview(out, interview) if dry_run else _after(out, "moved", acc, interview)

    @app.tool("hr_update_candidate")
    def hr_update_candidate(who="", name="", position="", phone="", notes="", dry_run=False):
        acc = writer()
        if isinstance(acc, dict):
            return acc
        with app.store.using():
            out = reserve.update_person(acc, who, name, position, phone, notes, dry_run=bool(dry_run), lang=_lang(),
                                        base=_base(), acting_call=acting.current())
            return out if dry_run else _after(out, "updated", acc, False)

    # ------------------------------------------------------------------ the invitation to an interview (2026-11-27)
    # The recruiter's conversation is over → HR is told in the HR bot with «Suhbatga taklif qilish» / «Rad etish»;
    # one HR person picks the branch, who meets them and the time with buttons (the rights checked in code on every
    # press, each step kept in hr_interview_invite); the candidate's own door then sends the place, the way and the time.
    from hrapp.apps.hr.recruitment.yollash import meet, meet_review, taklif

    def _meetings():
        """The company's `meetings` capability (Google Meet's connector or its demo), asked when a room is needed;
        None (the built-in demo, said so to HR) while the company names no system for it."""
        impl = getattr(app.engine, "_impl", None)
        return impl("meetings") if callable(impl) else None

    meet.use(_meetings)

    def _company_lang():
        return str(getattr(app.engine, "lang", "") or "uz")

    if hasattr(app, "chat_command") and hasattr(app, "schedule"):   # a test's stand-in app may have neither
        @app.chat_command(taklif.COMMAND, private=True, aliases=("taklif",),
                          help={"uz": "Suhbatga taklif kutayotgan nomzodlar", "ru": "Кандидаты, ждущие приглашения",
                                "en": "Candidates waiting for an interview invitation"})
        def suhbat(ctx):
            with app.store.using():
                return taklif.press(ctx, base=_base(), default_lang=_company_lang())

        @app.schedule("* * * * *")
        def invites(now=None):
            """Each minute: a finished conversation's summary to HR, and to the HR person who sent an invitation whether it
            reached the candidate."""
            api = app.hub.api
            if api is None:
                return
            tell = lambda tid, text, buttons: app.tell(tid, text, buttons, front=taklif.FRONT)   # noqa: E731
            model = _model(app)             # the recruiter's own view (opinion.py) and the online review (meet_review.py)
            with app.store.using():
                taklif.tell_pending(tell, api, base=_base(), default_lang=_company_lang(), model=model)
                meet_review.tick(tell, api, model=model, base=_base(), default_lang=_company_lang())

    # ------------------------------------------------------------------ the reserve digest (2026-12-04)
    # Each company day at 18:00 (RecruitingSettings.digest_at) the best reserve people for the «Zaxira uchun» and the
    # open vacancies go to HR in the HR bot; «Soʻrov oʻtkazish» puts one in the recruiter's queue — only that press
    # (recruitment/zaxira/digest.py). Rights in code on every press.
    from hrapp.apps.hr.recruitment.zaxira import digest as zaxira_digest

    if hasattr(app, "chat_command") and hasattr(app, "schedule"):
        @app.chat_command(zaxira_digest.COMMAND, private=True, aliases=("rezerv",),
                          help={"uz": "Bugungi zaxira taklifi", "ru": "Предложения из резерва на сегодня",
                                "en": "Today's reserve digest"})
        def zaxira(ctx):
            with app.store.using():
                return zaxira_digest.press(ctx, base=_base(), default_lang=_company_lang(), model=_model(app))

        @app.schedule("* * * * *")
        def reserve_digest(now=None):
            """Each minute: the day's digest once it is time, and the presses waiting for a Telegram looked up."""
            api = app.hub.api
            if api is None:
                return
            tell = lambda tid, text, buttons: app.tell(tid, text, buttons, front=zaxira_digest.FRONT)   # noqa: E731
            with app.store.using():
                zaxira_digest.tick(tell, api, base=_base(), default_lang=_company_lang())

    # ------------------------------------------------------------------ leave in the HR bot (2026-12-03)
    # A new request (the Mini App, the cabinet) → the HR people who decide it, with «Tasdiqlash» / «Rad etish»; the
    # decision → the employee. Rights in code on every press (hrapp/apps/hr/time_off/bot.py), never from the words.
    from hrapp.apps.hr.time_off import bot as leave_bot

    if hasattr(app, "chat_command") and hasattr(app, "schedule"):
        @app.chat_command(leave_bot.COMMAND, private=True,
                          help={"uz": "Kutilayotgan taʼtil soʻrovlari", "ru": "Заявки на отпуск, ждущие решения",
                                "en": "Leave requests waiting for a decision"})
        def tatil(ctx):
            with app.store.using():
                return leave_bot.press(ctx, base=_base(), default_lang=_company_lang())

        @app.schedule("* * * * *")
        def leave_requests(now=None):
            """Each minute: a new leave request to whoever decides it, a decision to the employee."""
            if app.hub.api is None:
                return
            tell = lambda tid, text, buttons: app.tell(tid, text, buttons, front=leave_bot.FRONT)   # noqa: E731
            with app.store.using():
                leave_bot.tell_pending(tell, app.hub.api, base=_base(), default_lang=_company_lang())

    # ------------------------------------------------------------------ tasks (Vazifalar, 03.12)
    # A task's assignee is told in the employees' bot with «Bajarildi»; reminded the day before and on the due day;
    # /vazifa lists one's own open tasks. Only the bot, no model (documents/vazifalar.py).
    from hrapp.apps.hr.documents import vazifalar

    def _task_tell():
        def tell(tid, text, buttons):
            from hrapp.groups import employees_front
            first = employees_front(app.engine.org or {})
            if app.tell(tid, text, buttons, front=first):
                return True
            return first != "main" and app.tell(tid, text, buttons, front="main")   # HR people: the main bot
        return tell

    @app.tool("hr_tasks")
    def hr_tasks(action="list", who="", about="", source="", state="", q="", task="", name="", due="", note=""):
        from hrapp.apps.hr.access import HrCaller
        from hrapp.apps.hr.core.models import Scope
        approval = (acting.current() or {}).get("approval")
        asker = app.engine.asker()
        caller, me = None, None
        with app.store.using():
            acc = full.access(asker, "staff")
            if not isinstance(acc, dict):
                if acc.everyone and acc.caller is None:
                    caller = HrCaller(acc.user_id, None, Scope.ALL, True)
                elif acc.principal is None or acc.principal.can("hr.checklists.view"):
                    caller = acc.caller or HrCaller(acc.user_id, None, Scope.ALL, True)
            elif approval:                                  # an approved call runs without an asker
                caller = HrCaller(None, None, Scope.ALL, True)
            if asker and not asker.get("in_group") and asker.get("telegram_id"):
                me = vazifalar.profile_of_telegram(asker.get("telegram_id"))
            agent = app.engine.current_agent() or ""
            if agent == "hr.onboarding":                    # the trainees' bot: only one's own tasks, nothing carried out
                caller = None
            persona = str(((getattr(app.engine, "agents", {}) or {}).get(agent) or {}).get("persona") or agent)
            args = {"action": action, "who": who, "about": about, "source": source, "state": state, "q": q,
                    "task": task, "name": name, "due": due, "note": note}
            return vazifalar.agent_tool(caller, me, args, persona, bool(approval),
                                        lambda summary: app.engine.propose("hr-desk:hr_tasks", args, summary=summary))

    if hasattr(app, "chat_command") and hasattr(app, "schedule"):
        @app.chat_command(vazifalar.COMMAND, private=True, aliases=("vazifalar", "tasks"),
                          help={"uz": "Mening vazifalarim", "ru": "Мои задачи", "en": "My tasks"})
        def vazifa(ctx):
            with app.store.using():
                return vazifalar.press(ctx, default_lang=_company_lang())

        @app.schedule("* * * * *")
        def task_notices(now=None):
            """Each minute: a new task to its assignee, once."""
            if app.hub.api is None:
                return
            with app.store.using():
                vazifalar.notify_new(_task_tell(), lang=_company_lang())

        @app.schedule("daily@09:00")
        def task_reminders(now=None):
            """09:00: «tomorrow» and «today» reminders of the tasks' due dates."""
            if app.hub.api is None:
                return
            with app.store.using():
                vazifalar.remind(_task_tell(), lang=_company_lang())

        @app.schedule("daily@09:00")
        def sheet_close_reminder(now=None):
            """09:00 on days 1–10: last month's salary sheet is still open → the people who may close it are told in
            the HR bot (counts only, no money; payroll/sheet_agent.py). Closing stays with them on the page."""
            api = app.hub.api
            if api is None:
                return
            from hrapp.apps.hr.payroll import sheet_agent
            with app.store.using():
                lang = _company_lang()
                text = sheet_agent.close_reminder(lang=lang, base=_base())
                if not text:
                    return
                for tid in sheet_agent.close_recipients(api, taklif.FRONT):
                    app.tell(tid, text, None, front=taklif.FRONT)

    def _model(app):
        try:
            from hrapp.apps.hr.recruitment.yollash import interview
            return interview.Model.of_engine(app.engine)
        except Exception:  # noqa: BLE001 — the fixed first message goes instead
            return None
