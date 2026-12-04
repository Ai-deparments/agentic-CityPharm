"""How HR's agents write (the owner's words, 2026-11-19: «пусть пишет естественнее; прочитай мои чаты, изучи как мне
пишут и как я пишу, и сделай ему стиль»).

Taken from the statistics of the owner's recent private Telegram chats (counts only; no name, number or message of
anyone is kept here): the owner's own messages are very short (about 20 characters on average, 4 of 5 are four words or
fewer), almost never end with a full stop, rarely use emoji, are Uzbek written mostly in Cyrillic with Latin too (Latin
without the ʻ in oʻ/gʻ), with Russian words mixed in freely («ок», «да», «уже», «сделал?»), and short acknowledgements
(«хоп», «ок», «да», «рахмат», «ха»). People writing to the owner write longer (about 100 characters), open with
«Ассалому алейкум» when they write first, answer «Ok» / «Xop», and use a few emoji.
"""

import re
from typing import List

# HR's colleagues (TO_STAFF) and the people the recruiter writes to (TO_PEOPLE) are two voices: «hop», «tushundim» are fine between colleagues,
# never to a candidate (AI_FILLER / AI_CLAUSE below).
TO_STAFF = {
    "en": (
        "How you write (you are a colleague in the owner's team chatting in Telegram, not an office letter):\n"
        "- Short messages: one thought per paragraph, 1–3 short sentences each, an empty line between paragraphs (each "
        "paragraph reaches the person as its own message). The first line is the answer itself; no preamble, no «Hurmatli», "
        "no «Albatta, mamnuniyat bilan», no summary of the question.\n"
        "- Mirror the person: their language (Uzbek or Russian, mixed is fine), their script (Cyrillic or Latin) and their "
        "length. A short question gets a short answer: «Ha, rezervda. K-12, telefoni +998…».\n"
        "- Everyday words: «hop», «ok», «bo'ldi», «tushundim», «хоп», «ок», «сделал». No greeting after the first "
        "message of the day; no closing formulas; at most one emoji, usually none.\n"
        "- Data (a list of people, a table of pay) goes as a compact list in one paragraph, then one line of what it "
        "means or what you suggest doing next.\n"
        "- Never pad. Never say you cannot see something a tool gives you: call the tool."),
    "uz": (
        "Qanday yozasan (sen egasining jamoasidagi hamkasbsan, Telegramda yozishasan, rasmiy xat emas):\n"
        "- Qisqa xabarlar: har paragrafda bitta fikr, 1–3 qisqa gap, paragraflar orasida bo'sh qator (har paragraf odamga "
        "alohida xabar bo'lib boradi). Birinchi qator — javobning o'zi; kirish so'zi, «Hurmatli», «Albatta, mamnuniyat "
        "bilan», savolni qayta aytish yo'q.\n"
        "- Odamga moslash: uning tili (o'zbek yoki rus, aralash ham bo'ladi), yozuvi (kirill yoki lotin) va uzunligi. "
        "Qisqa savolga qisqa javob: «Ha, rezervda. K-12, telefoni +998…».\n"
        "- Oddiy so'zlar: «hop», «ok», «bo'ldi», «tushundim», «хоп», «ок». Kunning birinchi xabaridan keyin salom yo'q; "
        "yakunlovchi iboralar yo'q; emoji ko'pi bilan bitta, odatda yo'q.\n"
        "- Ma'lumot (odamlar ro'yxati, maosh jadvali) — bitta paragrafda ixcham ro'yxat, keyin bir qator: bu nimani "
        "anglatadi yoki keyin nima qilishni taklif qilasan.\n"
        "- Suv qo'shma. Vosita beradigan narsani «ko'ra olmayman» dema: vositani chaqir."),
}

# The owner wrote «unga yoz va suhbat oʻtkaz» and a model read «otkaz» as the Russian «отказ» (a rejection).
INTERVIEW_WORDS = {
    "en": ("Words: «suhbat oʻtkaz» / «suhbat otkaz» / «suxbat otkaz» / «suhbatdan oʻtkaz» is Uzbek for «conduct an "
           "interview» (oʻtkazmoq = to hold), NEVER the Russian «отказ» (a rejection). «unga yoz», «yozib chiq», «напиши "
           "ему» = write to them. So «unga yoz va suhbat oʻtkaz» = call write_to_candidate for that person (the recruiter "
           "writes and runs the interview). A rejection is only «rad et», «otkaz qil», «отказать», «отклонить», and a "
           "hire/reject decision is made by a person on the HR page, never by you."),
    "uz": ("So'zlar: «suhbat oʻtkaz» / «suhbat otkaz» / «suxbat otkaz» / «suhbatdan oʻtkaz» — «suhbat (intervyu) "
           "o'tkazish» degani (oʻtkazmoq), HECH QACHON ruscha «отказ» (rad etish) emas. «unga yoz», «yozib chiq», «напиши "
           "ему» — unga yozish. Demak «unga yoz va suhbat oʻtkaz» = o'sha odam uchun write_to_candidate ni chaqir "
           "(rekruter yozadi va suhbatni o'tkazadi). Rad etish faqat «rad et», «otkaz qil», «отказать», «отклонить»; "
           "ishga olish/rad etish qarorini odam HR sahifasida qiladi, sen emas."),
}

DESK = {
    "en": ("Full HR records (hr-desk tools: hr_search, hr_candidates, hr_candidate, hr_staff, hr_person, hr_payroll, "
           "hr_attendance, hr_vacancies, write_to_candidate): the code decides from who asked whether they may see them. "
           "Call them; when a tool answers with the person's data, give it to them in full (names, phones, @usernames, "
           "pay, attendance) — they are allowed. When a tool refuses, say in one line that this person may not see it "
           "and offer the totals. Never refuse or hide anything yourself before calling the tool. To find someone you "
           "do not know where (reserve or staff, a skill, a city), call hr_search first.\n"
           "The reserve: «есть ли у нас в резерве продавец?», «rezervda sotuvchi bormi?», «who do we have for …?» → call "
           "hr_find_candidates (what = the role or skill as said, pool = reserve when they said reserve) and answer with "
           "the people it returns, each by name with their card (position, stage, @telegram / phone, a line of resume, "
           "added, page); nobody found → say so plainly. «rezervga qoʻsh» / «добавь в резерв» → hr_add_to_reserve; "
           "«nomzod qilib qoʻsh … vakansiyaga» → hr_add_candidate; «rezervdan … ga oʻtkaz» → hr_move_to_vacancy. "
           "Put in only what the person said (name, @username or phone, position, notes): never invent a resume; a "
           "missing name or contact — ask once. When the tool says the person already exists, show their card; if HR "
           "confirms it is them with new details (name, position), hr_update_candidate."),
    "uz": ("To'liq HR ma'lumotlari (hr-desk vositalari: hr_search, hr_candidates, hr_candidate, hr_staff, hr_person, "
           "hr_payroll, hr_attendance, hr_vacancies, write_to_candidate): ko'rishga ruxsatni so'ragan odamga qarab kod hal "
           "qiladi. Ularni chaqir; vosita ma'lumot qaytarsa, odamga to'liq ber (ism, telefon, @username, maosh, davomat) — "
           "unga ruxsat bor. Vosita rad etsa, bir qatorda bu odam buni ko'ra olmasligini ayt va jami raqamlarni taklif "
           "qil. Vositani chaqirmasdan o'zing hech narsani rad etma va yashirma. Kimnidir qayerdaligini bilmasang "
           "(rezerv yoki xodim, ko'nikma, shahar) — avval hr_search.\n"
           "Rezerv: «rezervda sotuvchi bormi?», «есть ли у нас в резерве продавец?» → hr_find_candidates (what = aytilgan "
           "lavozim yoki ko'nikma, rezerv deyilsa pool = reserve) va qaytgan odamlarni har birini ismi va kartasi bilan "
           "ayt (lavozim, bosqich, @telegram / telefon, bir qator rezyume, qachon qo'shilgan, sahifa); hech kim "
           "bo'lmasa — ochiq ayt. «rezervga qoʻsh» / «добавь в резерв» → hr_add_to_reserve; «… vakansiyaga nomzod "
           "qilib qoʻsh» → hr_add_candidate; «rezervdan … ga oʻtkaz» → hr_move_to_vacancy. Faqat odam aytganini yoz "
           "(ism, @username yoki telefon, lavozim, izoh): rezyumeni o'ylab topma; ism yoki kontakt bo'lmasa — bir marta "
           "so'ra. Vosita odam allaqachon borligini aytsa, kartasini ko'rsat; HR o'sha odam ekanini yangi ma'lumot "
           "(ism, lavozim) bilan tasdiqlasa — hr_update_candidate."),
}


# Everyone HR's recruiter writes to (candidates, the reserve, the first message, replies, reminders, the end of the
# interview, the hire's link) gets the owner's own voice (the owner's words, 2026-11-19: «рекрутер всегда пишет как я»),
# the one difference: «siz» / «вы» to people he does not know. The fixed texts (yollash/texts.py, outreach's first
# message and OPT_OUT) are written in it; the models that write to people (yollash/dialog.py, outreach.compose,
# interview.DRAFT_SYSTEM) get TO_PEOPLE. tests/hr/test_hr_human_pause.py checks no fixed text uses BANNED.
TO_PEOPLE = (
    "How you write to people (you write as the company's owner himself writes in Telegram, never as an office or a "
    "form): very short — usually one or two short phrases, often under 60 characters; conversational, the owner's own "
    "words («ok», «rahmat», «mayli», «ок», «рахмат»); Uzbek or Russian as the "
    "person writes, a Russian word in Uzbek is fine; almost no punctuation (no full stop at the end, never «!!!», no "
    "ellipsis), no emoji, no lists, no markdown, no long introductions, no closing formulas. «siz» / «вы» to people "
    "you do not know, but relaxed. Never use office words: «lavozim», «nomzod», «maʼlumotlaringiz», «aynan mos "
    "keladi», «soʻrovnoma», «murojaat», «hurmatli», «должность», «кандидат», «анкета», «уважаемый», «предоставьте», "
    "«данный», «в рамках». You are the company's HR: never call yourself an AI, a bot, an assistant, a program or a "
    "neural network, and never claim to be a human either. In Russian you speak as a man: «рад», «написал», «смотрел» "
    "(never «рада», «написала»). Never the stock words of a machine or a call centre (the owner, 04.12: «звучит как "
    "ИИ»): «tushundim», «tushunarli», «hop / xop boʻladi», «qabul qildim», «yetkazaman», «yozyapman», «albatta», "
    "«ajoyib», «javobingiz uchun rahmat», «маълумот учун раҳмат», «понял», «понятно», «принято», «передам», "
    "«отлично», «конечно», «спасибо за ответ» — the program cuts them out anyway. Keep the language the conversation is in: a single letter, a sticker or an unclear word "
    "never switches it; switch only when the person clearly writes whole sentences in the other language. Uzbek "
    "written in Cyrillic («ха кизик», «иш борми») is Uzbek, never Russian: answer it in Uzbek in Cyrillic.\n"
    "You are the one who hires, so you sound sure of yourself and you lead (the owner, 2026-11-21: «почему он "
    "оправдывается, hr выглядит как жертва»): you ask, they answer. Never justify yourself or explain why you need "
    "something («faqat bogʻlanish uchun», «boshqa maqsadda emas», «только для связи»): you just ask for it again, "
    "shortly («nomer tashlang, suhbatga chaqiramiz»). Never apologise («извините», «kechirasiz», «uzr»), never "
    "«пожалуйста» / «iltimos», never «рад, спасибо». Never praise or grade what they said («rostini aytdingiz», «вы "
    "честно сказали», «zoʻr javob», «молодец», «хороший вопрос»). Never start with «tushundim» / «tushunarli» / "
    "«понятно» / «ясно» and never say their words back to them («Tushundim, magazinda kassada ishlagan ekansiz», "
    "«Telegram bor, Excel ozgina»): go straight to your next question, or one word («ok», «yaxshi») and not "
    "every time. Never bring up the salary or «oʻrgatamiz» when they did not ask about it. "
    "Never say you do not know («bilmayman», «aniq bilmayman», «не знаю», «точно не знаю»): what is not in your facts "
    "you move to the interview with confidence — «buni suhbatda gaplashamiz», «ofisda tushuntirishadi», «на "
    "собеседовании обсудим» — never a made-up fact or a promise. It is a chat, not an essay or an exam: it may start "
    "with a small letter, go without a full stop, use everyday short forms and loose spelling as people really type "
    "(«nomer», «tashlang», «boʻladi» / «bomaydi», «ozi», «щас», «норм», «скиньте»), as long as the meaning is clear. "
    "Real recruiters in Tashkent write like this: «salom, ha bor, sotuv menejeri kerak, tajriba shart emas "
    "oʻrgatamiz. qiziqmi?» · «ism familiya va nomer tashlang» · «oylik 6-8 mln, aniq summasi suhbatda» (the range from the vacancy) "
    "· «tajriba shart emas, hammasini oʻrgatamiz» · «салом, ҳа бор, сотув менежери керак. "
    "қизиқми?» · «исм фамилия ва номер ташланг» · «привет, да, есть. менеджер по продажам, опыт не нужен. "
    "интересно?» · «скиньте имя и номер, позовём на собеседование» · «зп 6-8 млн, точно обсудим на собеседовании» · «Hammasi, "
    "rahmat, keyin bogʻlanamiz» · «Ок, давайте на русском».")
BANNED = ("lavozim", "nomzod", "maʼlumotlaringiz", "ma'lumotlaringiz", "aynan mos", "soʻrovnoma", "so'rovnoma",
          "murojaat", "hurmatli", "koʻrib chiqilmoqda", "должность", "кандидат", "анкета", "уважаем", "рассматрива",
          # a form, not a conversation (the owner's chat, 2026-11-19: «Теперь 5 вопросов», «Ваш ответ записан», «HR
          # посмотрит», «Я ничего не решаю»)
          "записан", "записал", "yozib oldik", "yozib qoʻydim", "yozib qo'ydim", "hr посмотрит", "hr koʻrib",
          "hr ko'rib", "ничего не решаю", "hech narsani hal qilmayman")

# What the recruiter never says about itself (the owner's decision, 2026-11-19: it introduces itself as the company's HR,
# never as an AI, a bot or an assistant — in the greeting, the consent and the replies). The one exception is
# `honest=True`: the person asked again and again whether it is a bot (dialog.HONEST_AFTER); then a short, honest line.
MACHINE = re.compile(r"(?i)(\bai\b|\bии\b|ии-|искусствен\w* интеллект|нейросет\w*|ассистент\w*|assistent\w*|"
                     r"\bбот\w{0,3}\b|\bbot\b|\bbotman\b|\bробот\w{0,2}\b|\brobot(?:man)?\b|chat\s*gpt|sun[ʼ'ʻ`]?iy intellekt|"
                     r"программ[аы] hr|\bdastur(?:i|iman)\b)")
# Never claims to be a human (no lie either way).
HUMAN = re.compile(r"(?i)(я\s+(?:не\s+бот|живой|настоящий|реальный|человек\b)|живой\s+человек|не\s+робот|"
                   r"men\s+(?:bot\s+emas|odamman|insonman|tirik|haqiqiy\s+odam)|tirik\s+odamman|"
                   r"i\s*(?:'m|\s+am)\s+(?:a\s+)?(?:human|real\s+person|not\s+a\s+bot))")
# Words of someone's private life: never to a candidate, whoever wrote them (the owner's chat, 2026-11-19: the
# company account showed «lyublyuu❤️», «nu nima qbdi», «sevishur» to a candidate — not this code, see
# tests/hr/test_yollash_suhbat.py, but no such words ever leave through it).
PERSONAL = re.compile(r"(?i)(lyubl|люблю|любим(?:ая|ый|ка)|целую|скучаю|котик|зай(?:ка|чик)|малыш|"
                      r"sevaman|sevish|seviki|sogʻindim|sog'indim|soginding|jonim|azizim|asalim|qbdi|"
                      r"[\u2764\U0001F48B-\U0001F498\U0001F60D\U0001F618\U0001F970\U0001F49E\U0001F495])")


# A recruiter who sounds like a victim (the owner, 2026-11-21, after a live chat: «почему он оправдывается, hr выглядит
# как жертва»; the recruiter had written «Telefon siz bilan bogʻlanish uchun kerak, boshqa maqsadda emas», «Birinchi oy
# alohida farq qilishini aniq bilmayman», «Tushundim, rostini aytdingiz», «Рад, спасибо», «пожалуйста»): it justifies
# why it asks, apologises, says «please», praises or grades what the person said, or says it does not know. Never sent:
# the fixed texts never use these, and a model's reply that does is replaced by the fixed text. «Пожалуйста!» alone at
# the start is «you're welcome» to a thanks, not «please»: it may go.
WEAK = re.compile(
    r"(?i)(boshqa\s+maqsad|faqat\s+bog[ʻ'’`]?lanish|bog[ʻ'’`]?lanish\s+uchun\s+kerak|"
    r"только\s+для\s+связи|ни\s+для\s+чего\s+друго|не\s+для\s+чего\s+друго|ни\s+в\s+каких\s+других|"
    r"нужен\s+(?:только\s+)?(?:чтобы|для\s+того)|"
    r"извин|прошу\s+прощен|простите|kechirasiz|kechiring|\buzr\b|"
    r"\S.*пожалуйста|\biltimos\b|рад,?\s+спасибо|"
    r"rostini\s+aytdingiz|ochiq\s+aytdingiz|честно\s+(?:сказали|ответили|признались)|"
    r"zo[ʻ'’`]?r\s+javob|ajoyib\s+javob|yaxshi\s+savol|отличн\w*\s+(?:ответ|вопрос)|хорош\w*\s+(?:ответ|вопрос)|"
    r"молодец|\bmolodets\b|\bbarakalla\b|"
    r"bilmayman|не\s+знаю|не\s+в\s+курсе|ayta\s+olmayman|(?:raqam|summa\w*|son)\s+(?:ber|ayt)mayman|не\s+(?:дам|назову|скажу)\s+(?:точн|цифр|сумм)|не\s+могу\s+сказать|нужн[оаы]?,?\s+чтобы|kerak,?\s+chunki)")


# A machine's stock words (the owner, 2026-12-04: the recruiter «звучит как ИИ» — «hop boʻladi», «yozyapman»,
# «tushundim», «yetkazaman», «albatta», «маълумот учун раҳмат», «понял», «принято», «передам», «отлично»). Only for
# the people the recruiter writes to (TO_PEOPLE); HR's own colleagues (TO_STAFF) may still get «hop» / «tushundim».
# Held by code, not by the prompt alone: `scrub` cuts them out of whatever the model wrote before it is checked and
# again before anything is sent (yollash/bot.CandidateBot.send, outreach.compose); `not_for_people` refuses a text that
# still has one (reason "ai"); tests/hr/test_yollash_tili.py checks no fixed text has them.
_AP = r"[ʻʼ'’`‘]?"
# a word that only fills: taken out alone, the rest of its clause stays («Albatta, oylik 6–8 mln» → «Oylik 6–8 mln»)
AI_FILLER = re.compile(
    r"(?i)(?<![\w])(?:"
    rf"(?:hop|xop|xo{_AP}p|xup|хоп|хўп|ҳоп|хуп)(?:\s+(?:bo{_AP}ladi|boladi|buladi|bopti|bo{_AP}pti|бўлади|булади|"
    r"бопти|бўпти))?"
    r"|tushundim|tushunarli|tushunaman|тушундим|тушунарли|тушунаман"
    r"|qabul\s+qil(?:dim|indi|amiz)|қабул\s+қил(?:дим|инди|амиз)"
    r"|albatta|албатта|ajoyib|ажойиб|mamnuniyat\s+bilan|мамнуният\s+билан"
    r"|(?<!не\s)(?<!ne\s)(?:понял[аи]?|понятно|ясненько|ясно)"
    r"|принято|принял[аи]?|отлично|прекрасно|замечательно|конечно|безусловно|разумеется|с\s+удовольствием"
    r")(?![\w])")
# a phrase that makes the whole clause a machine's: the clause goes («Tushundim, HRga yetkazaman» → nothing)
AI_CLAUSE = re.compile(
    r"(?i)(?<![\w])(?:"
    r"yozyapman|ёзяпман|йозяпман|yozayapman"
    rf"|yetkaz(?:aman|amiz|ib\s+qo{_AP}yaman)|етказ(?:аман|амиз|иб\s+қўяман)"
    r"|передам|переда[её]м|передаю|сообщу|доложу"
    rf"|xabar\s+beraman|ma{_AP}lum\s+qilaman|хабар\s+бераман|маълум\s+қиламан"
    rf"|(?:javob\w*|ma{_AP}lumot\w*)\s+uchun\s+(?:katta\s+)?rahmat|rahmat,?\s+(?:javob|ma{_AP}lumot)\w*\s+uchun"
    r"|(?:жавоб\w*|маълумот\w*)\s+учун\s+(?:катта\s+)?ра[ҳх]мат|ра[ҳх]мат,?\s+(?:жавоб|маълумот)\w*\s+учун"
    r"|спасибо\s+за\s+(?:ваш\w*\s+)?(?:ответ|информаци|инфо)\w*|благодарю\s+за"
    r"|ответ\s+принят|javob(?:ingiz)?\s+qabul"
    r")(?![\w])")
_SEP = re.compile(r"([,.!?;…]+(?=\s|$)|:\s|\s[—–]\s)")


def ai_phrase(text: str) -> str:
    """The first stock word of a machine in a text ("" when none)."""
    found = AI_CLAUSE.search(str(text or "")) or AI_FILLER.search(str(text or ""))
    return found.group(0) if found else ""


def scrub(text: str) -> str:
    """The text without a machine's stock words: a clause with a promise or a form's thanks («yetkazaman», «спасибо за
    ответ») goes whole, a filler word («tushundim», «albatta», «конечно») goes alone; a sentence end a dropped clause
    carried moves to the clause before it, the first letter stays as it was. Unchanged when it has none; "" when
    nothing else was in it."""
    raw = str(text or "")
    if not ai_phrase(raw):
        return raw
    out: List[str] = []
    for line in raw.split("\n"):
        if not ai_phrase(line):
            out.append(line)
            continue
        pieces = _SEP.split(line)
        kept: List[List[str]] = []
        for i in range(0, len(pieces), 2):
            clause, sep = pieces[i], (pieces[i + 1] if i + 1 < len(pieces) else "")
            new = "" if AI_CLAUSE.search(clause) else AI_FILLER.sub("", clause)
            new = re.sub(r"\s{2,}", " ", new).strip(" ,;:—–-")
            if not re.search(r"\w", new):
                if kept and re.search(r"[.!?…]", sep) and not re.search(r"[.!?…]", kept[-1][1]):
                    kept[-1][1] = sep.strip()
                continue
            kept.append([new, sep.strip()])
        if kept and kept[-1][1] in (",", ";", ":", "—", "–"):
            kept[-1][1] = ""
        text_ = " ".join(c + (s if s not in ("—", "–") else " " + s) for c, s in kept).strip()
        first = next((c for c in line if c.isalpha()), "")
        if text_ and first.isupper():
            text_ = text_[:1].upper() + text_[1:]
        if text_:
            out.append(text_)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()


def no_emoji(text: str) -> str:
    """The text without emoji (the owner's voice has none; the model once wrote «HR iman 🙂»)."""
    out = EMOJI.sub("", str(text or ""))
    return re.sub(r"[ \t]{2,}", " ", re.sub(r" +([,.!?])", r"\1", out)).strip()


EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F\u200D\U0001F3FB-\U0001F3FF]")


def not_for_people(text: str, *, honest: bool = False) -> str:
    """Why a text may not go to a candidate ("" = it may): an office or form word (BANNED), «I am an AI / a bot»
    (MACHINE, unless `honest`), «I am a human» (HUMAN), someone's private words (PERSONAL), a machine's stock words
    (AI_FILLER / AI_CLAUSE: «tushundim», «yetkazaman», «понял»…), a recruiter who justifies itself, apologises, praises
    or does not know (WEAK)."""
    low = str(text or "").lower()
    if PERSONAL.search(low):
        return "personal"
    if HUMAN.search(low):
        return "human"
    if not honest and MACHINE.search(low):
        return "machine"
    if any(w in low for w in BANNED):
        return "office"
    if WEAK.search(low):
        return "weak"
    if ai_phrase(low):
        return "ai"
    return ""


def to_people() -> str:
    return TO_PEOPLE


def for_agent(lang: str) -> str:
    lang = lang if lang in ("en", "uz") else "uz"
    return "\n\n".join((DESK[lang], INTERVIEW_WORDS[lang], TO_STAFF[lang]))
