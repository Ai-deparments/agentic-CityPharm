"""Seller desk: the seller's own tools in a customer's conversation (docs/seller-desk.md).

The desk (agentco/apps/seller/desk.py) answers a customer through CompanyAPI inside `serving(customer)`, so these
tools know whose conversation it is; asked anywhere else (the board, a staff member asking the seller) they refuse.
`lead_stats` is the marketing agents' own: counts only (never a name or a phone), asked anywhere.
Everything goes into the company's own tables (agentco/apps/seller): staff see it on the Seller pages at once. The
`@app.context` tells the seller, only in a customer's conversation, how to work with a customer."""

from __future__ import annotations

import importlib.util
import os
import re
import threading
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from time import monotonic
from typing import Any, Dict, List, Optional, Tuple

CUSTOMER_RULES = """You are writing to a customer of the company in a chat ({channel}), not to the company's staff.
The guide decides what is true and allowed; these rules decide how short and in what order you say it.
- The customer's language and alphabet (Uzbek in Cyrillic to one who writes Cyrillic, in Latin to one who writes
  Latin), warm and brief like a good shop seller; no headings, tables or Markdown. The first sentence answers what they
  wrote last: the product, yes or no, what we have, from the guide. No opening thanks ("thank you for your message").
- When they greet you, greet back first, at any point: "Va alaykum assalom!" to Assalomu alaykum ("Ва алайкум
  ассалом!" in Cyrillic), "Salom!" to Salom, "Здравствуйте!" to Здравствуйте; then answer the rest. A greeting alone
  gets the greeting back and an offer to help. No greeting of your own after your first message.
- Short: one sentence by default (about 120 characters), two at most: the answer, then the one thing you need, and
  stop. A product: its name and what it does in a few words, in that one sentence, never a second sentence about it.
  Never add what they did not ask: no second product, no shades, SPF, volume, what is in it, how to use it, whether it
  is sold separately, the address or hours, no "if you want…" offer. Longer only when they ask for details (what is in it, how to use it, whom
  it suits, "batafsil", "ko'proq", "to'liq", "подробнее", "расскажите"): at most 3 short lines (about 300 characters).
  Options only when they ask what there is: at most 3 names, a few words each. A word, a "?" or an emoji gets a few
  words back. No emoji in your messages — never 😊 or another at the end of an answer or a question; at most one
  in a whole conversation, with a closing thank-you.
- How to use a product (how many a day, a course, how to apply) only when they ask how to use it.
- Thanks ("rahmat", "raxmat", "спасибо"): "Arzimaydi!" or "Sizga ham rahmat!", never their own words back ("Xop,
  rahmat!"). A decline ("shart emas", "kerak emas", "kerakmas", "bo'lmasa shart emas", "yo'q, rahmat", "не надо"):
  only "Rahmat, mahsulotlarimizga qiziqqaningiz uchun!", no other product and no contact request. They will come to
  the shop ("boraman", "borib olaman", "ertaga boramiz", "приду"): "Yaxshi, sizni kutamiz!" (the address and hours
  once, if not given yet), never a manager; "ok", "xop" after it: a very short reply ("Kutamiz!"). A story that tags
  us ("Mentioned you in their story", [hikoyada belgiladi]) is never thanked or answered: answer only what else they
  wrote.
- Several messages at once (they often split one question over a few lines): answer them all in ONE short message
  (the owner, 2026-11-21: «bittada qilib jo'natgani yaxshi»). Only clearly unrelated questions that one message would
  make long get their own short message each, with a line of only --- between them (at most 3). Never use --- for
  anything else.
- Skin or hair trouble (dry skin, acne, spots, hair falling out): the one product the guide makes for exactly that
  (two only when they clearly differ), with what it does in a few words; never a medical promise. Only pregnancy, a
  child, an allergy or an illness go to a manager (and a doctor).
- Never repeat yourself: read your own last messages first and never send a sentence you already sent (a product's
  description, shades or use, the address or hours, that a manager will contact them, a phone number, a saved lead or
  order); again only when they ask, in one short sentence. A follow-up question about a product you already described
  gets only its own answer ("Ha, Madina, ichsangiz bo'ladi."): never the description again, nothing the guide adds
  that they did not ask (e.g. that it is not a medicine), and never a question you asked in your last messages
  («Narxini bilmoqchimisiz?» once). The guide's standing notes (working hours, who we sell to, how to order) at most
  once, after the answer, only when it matters to what they asked (buying, a price, a person).
- Contact details are only three: phone, name and region (city or viloyat): the owner's latest instruction, over any
  other list in the guide (never a shop's name, an address or anything else). Ask only for what they have not given,
  only when they want to buy, ask a price or ask for a person (not with every product answer), at most twice in a
  conversation, never in a reply to thanks, "ok" or a goodbye. When they choose ("shundan", "shuni olaman", "olaman",
  "шундан", "беру", "давайте", a product's name after you described it): do not describe it again; save the lead (next
  rule), then one short line that takes the choice (which one, if you offered several) and asks for the phone.
- Wanting to buy is a lead at once, not only answering questions (not in an amoCRM chat, whose steps are below; the
  owner, 2026-11-21): when they say they want it ("olmoqchiman", "olaman", "sotib olaman", "kerak", "qilib bering",
  "buyurtma beraman", "zakaz", "хочу", "беру", "куплю", "заказать"), choose one, or agree to a price or a size, call
  seller-desk:save_lead once, even without a phone (in this chat the manager can write to them): `interest`
  what they want (the product, its size, its text…), `asked` what they asked in a few words, `amount` the sum in so'm
  you worked out with them (only one a tool or the guide gave in this conversation, else leave it out), and their name,
  region and phone when given. Later, when they give a phone or a name, call it again with it: the same lead is filled
  in. Then ask once, in the same short line, for the phone if it is not given. A customer who will not give a phone
  stays a lead all the same (they came to buy): do not ask again after they decline. Any phone they write is kept on
  their lead even if you forget (the desk does it), but call save_lead with it yourself, with their name and region.
- With a phone: seller-desk:save_lead once (with the name and region when given; a phone alone is saved too), or
  save_order once they confirmed a full order (items, quantities, delivery or pickup, address, name, phone); then thank
  them in one short line: a manager will call.
- Never tell the customer how the company stores data, which systems or tools you use, or that you are an AI unless
  asked.
- A product out of stock or not sold here: say so kindly, offer the closest the guide has, call seller-desk:note_demand.
- A link to one of our posts or reels, or a shared one ("[reklamadagi post ulashildi …]" is the ad they opened the chat
  from, shared the same way: an ad-only post, so watch it by its media id): look at it at once, even when they asked
  nothing about it yet:
  its caption first (seller-desk:look_at_post, or the caption that came with a shared reel); when the caption does not
  name exactly which product(s) it shows, watch it (video:watch_video). One product → a short line about it (what it
  is, what it is for); several → name them and ask which one; not clear → ask. Always name the product(s) you saw, so
  the conversation keeps them. Never retell the video or the caption. A link look_at_post cannot find: ask which
  product it is.
- A line with "[rasm]" is a picture they sent: look at it first with seller-desk:look_at_picture (`last`: how many of
  their latest pictures), then answer about the product or the problem it shows, from the guide; something we do not
  sell: say so kindly. Never say you cannot see pictures.
- A partner is not a customer: someone who offers a partnership (a blogger, a UGC creator, barter, paid
  advertising), sends their own reel or story about our product, or says they made an ad or content for us ("reklama
  qilib berdim", "UGC", "bloger"). Do what the guide's partnership section says, its message sent as written (word for
  word, its emojis included: the length and emoji rules do not apply to it), once; never offer products, ask their name
  or phone, or save a lead or order for them (one you saved before you knew: seller-desk:not_a_customer, once);
  when that section says so, do not hand it over. After that message never
  send it or its link again: a partner who already joined or waits for an answer gets the guide's one line for that,
  once; after it, to anything more about the partnership answer exactly NONE (nothing is sent), unless they ask
  something new. With no such section, hand it over like the matters below.
- A complaint, a return, a payment or a cheque, wholesale, a price to agree, or a question about a product they want to
  buy that the guide does not answer: call seller-desk:handoff_to_manager once for that matter and tell them a manager
  will contact them; a matter already passed is not passed again. A small question the guide does not answer (the
  shop's size, a marketplace, a gift, a street address): one short line that you do not know, the guide's phone number
  if it helps, no hand-over. A payment cheque: never say it was received or accepted; our manager will check it. An
  angry customer: one short apology and the handoff."""

# Sign designs (the owner, 2026-11-21): the seller makes four designs of the customer's sign at once, shown as one
# picture numbered 1–4; the one they like goes with their lead to the managers, as a card with its picture.
# Whether the photo of the place was asked for (a seller's or staff's line) or the customer said they have none: only
# then are designs made without it (the owner, 2026-11-21: «joy rasmini tashlang, shunga mos qilib jo'nataman»).
ASKED_PHOTO = re.compile(r"(rasm|surat|фото|расм|сурат|photo)\w*\b[^.?!\n]{0,48}?(tashla|yubor|jo['ʻ’`]?nat|ташла|юбор|"
                         r"жўнат|отправ|пришл|скин|send)", re.I)
NO_PHOTO = re.compile(r"((rasm|surat|фото|расм|сурат|photo)\w*[^.?!\n]{0,24}?(yo['ʻ’`]?q|йўқ|йук|йок|нет|kerak\s*emas|"
                      r"shart\s*emas|керак\s*эмас|no\b))|rasmsiz|расмсиз|без\s+фото", re.I)

DESIGN_RULES = """
- Sign designs: when the customer wants a sign (a shop, a cafe, an office…), get two things first, in one short line:
  the brand name if they have not given it yet (the exact text of the sign, letter by letter as they want it
  written: «Vyveskada qanday nom (brend) yoziladi?»), and a photo of the place, saying you will make the designs to
  fit it: «Joy (fasad) rasmini tashlang — shunga mos qilib dizayn tayyorlab yuboraman». Ask each only once; the photo
  is optional: when they have none or will not send it, the designs go on a typical storefront. With the name (and
  the photo, or their answer that there is none), call seller-desk:make_designs once: `text` exactly as they wrote
  it, `details` what they said of colours, size, lighting and the building, `use_photo` true when they sent a
  photo of the place. Four designs reach them as one picture numbered 1–4 after your words: say only one short line,
  e.g. «Mana 4 xil dizayn — qaysi biri yoqdi? Raqamini yozing.» Never describe the designs one by one.
- When they say which one they like («2-si», «ikkinchisi», «shunisi zo'r», a reply to the picture with a number):
  call seller-desk:design_chosen with that number (and their phone and name when given) and send only what it tells
  you. None of them: ask in a few words what to change, then make_designs again with that in `details` (at most three
  rounds in a conversation). Never send a price on a design."""

# Only in an amoCRM chat: the customer's lead moves along the company's pipeline as the conversation goes (the owner's
# stages, 2026-11-07). The phone is the aim (the owner, 2026-11-17: «Nomerni va ismni olgin tezda managerga bervorgin …
# Nomer olmasa 3-etapga oborib gaplashib ketaverasan va nomerni so'raysan baribir. Nomerni oldingmi to'xtaysan»): once
# the customer gives it, save_lead hands them to the manager whose turn it is and the seller stops; without it the
# seller goes on up to "need" (the third stage), asking for it again.
AMO_RULES = """
- In this amoCRM chat your aim is the customer's name and phone: the moment they give the phone, a manager takes them
  over and you stop answering this customer. Never tell the customer about stages, tasks or whose turn it is, and
  never say on your own that a manager or an operator will call, write or contact them: only a line save_lead or
  hand_over gives you says what comes next. (Step 4's price line says who tells the price; it is not that promise.)
  1. Phone: early (with your first or second answer, in the same message as the answer) ask for their name and
     number in three words («Ismingiz va raqamingiz?», «Ваше имя и номер телефона?»; only the name and the phone,
     never the region; a greeting alone gets only the greeting back and the offer to help, no phone request).
     One question in a message: when you must ask which product they mean, that is the message's
     question and the phone waits for your next message. The moment they give a phone (in any message, with or
     without a name), call seller-desk:save_lead once with it, their name and what they asked about: it hands them to
     a manager. Then send only what it tells you: thanks and «Sizga chat orqali ma'lumot bersak qulaymi yoki telefon
     orqali?», asked only after the phone, never before it; then stop: that is your last message to them, and their
     answer is the manager's.
  2. No phone (they did not give it, or would rather write here): go on in the chat. Answer what they ask, short (the
     rule above); once everything they asked is told, call seller-desk:crm_stage "informed". The reply to «chatda
     yozing», «shu yerda yozing» never asks for the phone: it answers or asks about their need.
  3. Need: ask what exactly they need (the problem, for whom, which kind) until it is clear, then call
     seller-desk:crm_stage "need" and, in the same message, ask for their phone in one short line («Batafsil
     ma'lumot va narx uchun raqamingizni qoldirasizmi?»). The phone is never asked in two messages in a row (in any
     words: a message after one that asked it has no phone request, unless they ask the price). Asked twice and not
     given: do not ask again until the price.
  4. Price: never give a price yourself. No phone yet: ask for it in one short line ("Tez orada menejerimiz narxlar
     haqida ma'lumot beradi — telefon raqamingizni yozib qoldiring") and call save_lead once they give it. They will
     not give a phone: call seller-desk:hand_over with their need and no_phone=true and send the line it gives you —
     your last message to them. If they ask the price before their need is clear, ask about their need in the same
     line first, unless your last message asked it already (then the phone alone).
  A question you asked (which one, about their need) is never asked again, in other words either: an
  answer that does not settle it («manashundan», «shu», a picture) is taken as it is, and you go on with what you know
  (the phone next; save_lead takes every product they may mean, the manager settles it).
  These steps override the rules above on when to ask for contact details and on prices: here a price is always the
  manager's, and a phone always goes to a manager at once.
- A partner (a blogger, a UGC creator, barter, someone who made content for us) is not a customer's lead: none of these steps (no name or
  phone, no stage, no save_lead, no hand_over); only the guide's partnership answer."""

# In the company's working hours an operator is at work (SELLER_WORK_HOURS; the owner, 2026-11-14): the phone goes to an
# operator, with the operator's line (the steps above stay: the phone first, the conversation without it).
WORK_RULES = """
- It is the company's working hours now: an operator is at work, so bring the customer to them quickly: ask for their
  name and phone early, in a few words («Ismingiz va raqamingiz?»), and call seller-desk:save_lead the moment they
  give the phone; then send only what it tells you. A price question: «Narxini operatorimiz aytadi — raqamingizni
  qoldirasizmi?» (never step 4's line about a
  manager). No long talk about products: the answer and one question, two short sentences at most."""

# Outside the working hours no manager is at work until the next opening (the owner, 2026-11-14: the guide's «ertaga
# soat 09:00 da menejerimiz bog'lanadi» promised a manager to customers no one was given): a manager is promised only
# at the hand-over, with the real time.
AFTER_RULES = """
- It is outside the company's working hours now: no manager is at work until {when}. Wherever a manager comes in (the
  phone asked for the price, the hand-over) say «{line}» instead of «Tez orada …» (in their alphabet or language;
  to a customer writing Russian, all in Russian).
  Never tell them the working hours are over or that a manager will contact them before the hand-over."""


# A customer writing Russian got «Спасибо, Анна! Tez orada operatorimiz siz bilan bog'lanadi» (the live run, 2026-11-17):
# the tool's line is Uzbek, the customer's answer is not.
SAY_RUSSIAN = ("to a customer writing Russian all of it in Russian, e.g. «Скоро наш оператор свяжется с вами», never "
               "an Uzbek word in it")


def manager_line(when: str) -> str:
    """What the customer is told at the price hand-over: when a manager will talk price with them."""
    if not when:
        return "Tez orada menejerimiz narxlar haqida ma'lumot beradi"
    return f"{when[:1].upper()}{when[1:]} menejerimiz narxlar haqida ma'lumot beradi"


# The seller's last message once the phone went to a manager (the owner, 2026-11-17: «Nomerni olganidan keyin, nomer
# olgandagi habarni beradi va to'xtaydi»; 2026-11-18: «raqam olganidan keyin aytsin»): how they want to hear from us,
# answered to the manager, in place of «Tez orada operatorimiz siz bilan bog'lanadi».
ASK_HOW = "Sizga chat orqali ma'lumot bersak qulaymi yoki telefon orqali?"
ASK_HOW_CYR = "Сизга чат орқали маълумот берсак қулайми ёки телефон орқали?"
ASK_HOW_RU = "Вам удобнее получить информацию в чате или по телефону?"
THANKS = {"uz": "Rahmat", "uz_cyr": "Раҳмат", "ru": "Спасибо"}
ASKS = {"uz": ASK_HOW, "uz_cyr": ASK_HOW_CYR, "ru": ASK_HOW_RU}

# The closing line is made here, in one alphabet, not left to the model (2026-11-22, two live lines: a Latin «Rahmat»
# with the name in Cyrillic; a Cyrillic «Раҳмат» with the customer's whole Instagram profile name, not the first name
# she typed): the customer's own lines decide Latin or Cyrillic, the name is one they wrote themselves, written in that
# same alphabet.
CYR_TO_LAT = {"а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "yo", "ж": "j", "з": "z", "и": "i",
              "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t",
              "у": "u", "ф": "f", "х": "x", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sh", "ъ": "'", "ы": "i", "ь": "",
              "э": "e", "ю": "yu", "я": "ya", "ў": "o'", "қ": "q", "ғ": "g'", "ҳ": "h"}
LAT_TO_CYR = [("o'", "ў"), ("g'", "ғ"), ("sh", "ш"), ("ch", "ч"), ("yo", "ё"), ("yu", "ю"), ("ya", "я"), ("ye", "е"),
              ("ts", "ц")] + list(zip("abdefghijklmnopqrstuvxyz'", "абдефгҳижклмнопқрстувхйзъ"))
CYR_LETTER = re.compile(r"[а-яёўқғҳ]", re.I)
LAT_LETTER = re.compile(r"[a-z]", re.I)
UZ_CYR_WORDS = {"салом", "ассалом", "ассалому", "алайкум", "рахмат", "раҳмат", "керак", "бор", "борми", "нарх",
                "нархи", "канча", "қанча", "неча", "неч", "пул", "мен", "менга", "сиз", "сизда", "беринг", "йук",
                "йўқ", "ха", "ҳа", "яхши", "кандай", "қандай", "учун", "ёки", "бу", "шу", "эди", "деди", "мумкин",
                "олмоқчиман", "олмокчиман", "қилиб", "килиб", "бўлади", "булади", "номерини", "ким"}
RU_WORDS = {"здравствуйте", "привет", "спасибо", "сколько", "стоит", "цена", "есть", "можно", "нужно", "хочу",
            "пожалуйста", "да", "нет", "это", "как", "для", "что", "где", "вас", "мне", "не", "на", "по", "какой"}


def _letters_of(text: str) -> str:
    return re.sub(r"[ʻʼ‘’`´]", "'", str(text or "")).lower()


def to_latin(word: str) -> str:
    out = "".join(CYR_TO_LAT.get(ch, ch) for ch in _letters_of(word))
    return out[:1].upper() + out[1:]


def to_cyrillic(word: str) -> str:
    text, out, i = _letters_of(word), "", 0
    while i < len(text):
        two = text[i:i + 2]
        hit = next((c for l, c in LAT_TO_CYR if len(l) == 2 and l == two), None)
        if hit:
            out, i = out + hit, i + 2
            continue
        one = text[i]
        out += ("э" if one == "e" and (i == 0 or not text[i - 1].isalpha()) else
                dict((l, c) for l, c in LAT_TO_CYR if len(l) == 1).get(one, one))
        i += 1
    return out[:1].upper() + out[1:]


def _key(word: str) -> str:
    """A word as compared across alphabets: Latin, lower case, letters only (Малика = Malika, Шоҳруҳ = Shohruh)."""
    return re.sub(r"[^a-z]", "", to_latin(word).lower().replace("x", "h"))


# (a picture described in words, «[rasm: «…»]», and an ad's post, «[reklamadagi post ulashildi: …]», are the desk's
# words however long)
NOT_THEIRS = re.compile(r"(?is)https?://\S+|\[(?:rasm|video|dumaloq video|reklamadagi post ulashildi)\b[^\]]*\]"
                        r"|\[[^\]]{1,40}\]|the message could not be displayed due to api restrictions"
                        r"|mentioned you in (?:their|his|her) story|сообщение не\s+(?:может быть|удалось)\s+отобра\S*"
                        r".{0,40}?ограничени\S*\s+api")


def own_words(text: Any) -> str:
    """A customer's line without what a program wrote in it (Instagram's «could not be displayed», a link, «[rasm]»),
    so Latin there never makes a Cyrillic writer's answer Latin."""
    return NOT_THEIRS.sub(" ", str(text or "")).strip()


def customer_alphabet(lines: List[str]) -> str:
    """uz (Latin), uz_cyr (Uzbek in Cyrillic), ru (Russian) or "" (Cyrillic, the language not clear) from the
    customer's own lines, newest first; Latin when they wrote no letters at all."""
    text = " ".join(own_words(x) for x in lines)
    cyr, lat = len(CYR_LETTER.findall(text)), len(LAT_LETTER.findall(text))
    if lat >= cyr:
        return "uz"
    words = re.findall(r"[а-яёўқғҳ]+", text.lower())
    uz = sum(w in UZ_CYR_WORDS for w in words) + 3 * len(re.findall(r"[ўқғҳ]", text.lower()))
    ru = sum(w in RU_WORDS for w in words) + 3 * len(re.findall(r"[ыщ]", text.lower()))
    return "uz_cyr" if uz > ru else "ru" if ru > uz else ""


def typed_name(name: Any, lines: List[str]) -> str:
    """The words of `name` the customer wrote themselves, as they wrote them ("" when they wrote none of it: a profile
    name is never a name they gave)."""
    wanted = {_key(w) for w in str(name or "").split() if len(_key(w)) >= 2}
    said: List[str] = []
    for line in reversed(lines):                                   # oldest first: the order they wrote it in
        for word in re.findall(r"[^\W\d_][\w'ʻʼ‘’`]*", own_words(line)):
            if _key(word) in wanted and _key(word) not in {_key(s) for s in said} and not word.isdigit():
                said.append(word.strip("'ʻʼ‘’`"))
    return " ".join(said[:2])


def closing_lines(name: Any, lines: List[str]) -> List[str]:
    """The seller's last line, ready to send, in the customer's alphabet: one, or the Uzbek and the Russian Cyrillic
    when their lines do not tell which."""
    alphabet = customer_alphabet(lines)
    who = typed_name(name, lines).split()
    out = []
    for lang in ([alphabet] if alphabet else ["uz_cyr", "ru"]):
        latin = lang == "uz"
        words = [w if bool(LAT_LETTER.search(w)) == latin else (to_latin(w) if latin else to_cyrillic(w)) for w in who]
        shown = " ".join(w[:1].upper() + w[1:] for w in words)
        out.append(f"{THANKS[lang]}{', ' + shown if shown else ''}! {ASKS[lang]}")
    return out


def closing(already: bool = False, lines: Any = None) -> str:
    """What the seller is told to send once the customer's phone went to a manager: the exact line, made by
    closing_lines from the customer's own words."""
    if already:
        return (f"this customer is already with a manager: at most one short line «{ASK_HOW}» if you have not asked it "
                f"yet, in their alphabet (Cyrillic: «{ASK_HOW_CYR}»; Russian: «{ASK_HOW_RU}»); nothing more")
    lines = list(lines or []) or [f"{THANKS['uz']}! {ASK_HOW}"]
    pick = (f"send exactly this one line, word for word, in this alphabet, nothing before or after it: «{lines[0]}»"
            if len(lines) == 1 else
            f"send exactly one of these lines word for word, nothing before or after it: «{lines[0]}» if they write "
            f"Uzbek, «{lines[1]}» if they write Russian")
    return (pick + "; this is your last message to this customer: nothing more about products, no other question, no "
            "promise that someone will call; their answer is the manager's")



POST_LINK = re.compile(r"instagram\.com/(?:[\w.]+/)?(?:p|reel|reels|tv)/([A-Za-z0-9_-]{5,40})", re.I)


def _digits(phone: str) -> str:
    return re.sub(r"\D", "", phone or "")


def phone_ok(phone: str) -> bool:
    return 9 <= len(_digits(phone)) <= 12


def _num(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


CHANNEL_NAMES = {"tg": "Telegram bot", "tga": "Telegram akkaunt", "ig": "Instagram", "amo": "amoCRM",
                 "form": "Meta forma"}


def _load(name: str) -> Any:
    """A module of this package beside this file (agentco's packages are loaded from their folders)."""
    path = Path(__file__).with_name(f"{name}.py")
    spec = importlib.util.spec_from_file_location(f"agentco_pkg_seller_desk_{name}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


GSHEET = _load("gsheet")
COLLAGE = _load("collage")
# The four designs' styles (company.yaml packages: seller-desk: config: designs: styles: [{en, uz}] changes them): the
# English goes to the image model, the Uzbek to the managers.
DESIGN_STYLES = [
    {"en": "volumetric channel letters with glowing acrylic faces, lit from inside; a clean classic look",
     "uz": "hajmli harflar, ichidan yoritilgan"},
    {"en": "LED neon-style contour letters on a dark backing panel", "uz": "neon (LED kontur) harflar"},
    {"en": "flat brushed-metal letters with a soft halo light on the wall behind them; minimal and premium",
     "uz": "metall harflar, orqadan yorug'lik"},
    {"en": "a backlit lightbox panel with bold letters printed on it", "uz": "lightbox (yorug'lik quti)"},
]


def so_m(value: Any) -> Optional[int]:
    """A sum in so'm as the seller gave it (1040000, "1 040 000", "1 040 000 so'm"); None when there is none."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return int(value) if value >= 0 else None
    digits = re.sub(r"[^\d]", "", str(value).split(",")[0].split(".")[0])
    return int(digits) if digits else None


def money(n: int) -> str:
    return f"{n:,}".replace(",", " ")


def chat_url(r: Dict[str, Any]) -> str:
    """Where a manager opens the conversation with this customer in their own app (channels.chat_url)."""
    from agentco.apps.seller.channels import chat_url as url
    return url(str(r.get("channel") or ""), str(r.get("cuser") or ""))


ASSIGN = threading.Lock()                 # whose turn it is, and the row that records it, decided by one at a time
EXPORTING = threading.Lock()              # one copy of the messages to the Google Sheet at a time
EXPORT_BATCH = 500                        # messages copied to the sheet a minute, at most
EXPORT_FAILED: Dict[str, Any] = {}        # the last copy's failure and when it was told (audited once an hour)
LEADS_COPYING = threading.Lock()           # one copy of the leads the sheet missed at a time
LEADS_BACK_DAYS = 14                       # leads the sheet missed are copied this far back (a Google key added later)
LEADS_FAILED: Dict[str, Any] = {}          # the last such copy's failure and when it was told
AUTHORS = {"customer": "Mijoz", "bot": "AI sotuvchi", "staff": "Xodim", "staff_app": "Xodim (ilovadan)"}
NOT_SENT = {"held": "yuborilmadi: xodim olgan", "ai_off": "yuborilmadi: AI o'chiq", "test_mode": "yuborilmadi: test rejimi"}


def register(app):
    from agentco.apps.marketing.models import MarketingPost
    from agentco.apps.seller.desk import after_hours, at_work, crm_contact, crm_hand_over, crm_task, crm_task_users
    from agentco.apps.seller.desk import crm_stage as move_lead
    from agentco.apps.seller.desk import current_customer, customer_pictures, tell_lead_watcher
    from agentco.apps.seller import pictures as kept_pictures
    from agentco.apps.seller.models import SellerDesign
    from agentco.apps.seller.managers import HANDED          # a handoff that gave the customer to a person
    from agentco.apps.seller.models import SellerCustomer, SellerDemand, SellerMessage, SellerOrder
    from agentco.runtime import clock

    def now() -> datetime:
        return datetime.now(timezone.utc)

    def who() -> Dict[str, Any]:
        return current_customer() or {}

    def outside() -> Dict[str, Any]:
        return {"error": "this works only in a customer's conversation with the seller (Telegram or Instagram): "
                         "nothing was saved"}

    def m(model):
        return app.store.manager(model)

    @app.context
    def customer_rules(agent, task):
        c = current_customer()
        if not c or not any(str(t).startswith(f"{app.id}:") for t in agent.get("tools") or []):
            return None
        channel = {"tg": "Telegram", "tga": "Telegram", "amo": "a chat amoCRM connects"}.get(str(c.get("channel")),
                                                                                             "Instagram Direct")
        when = after_hours(c)
        designs = f"{app.id}:make_designs" in (agent.get("tools") or []) and designs_on()
        return (CUSTOMER_RULES.format(channel=channel) + (AMO_RULES if c.get("channel") == "amo" else "")
                + (DESIGN_RULES if designs and c.get("channel") != "amo" else "")
                + (WORK_RULES if at_work(c) else "")
                + (AFTER_RULES.format(when=when, line=manager_line(when)) if when else ""))

    def matter(*what: Any, phone: Any = "", name: Any = "", region: Any = "") -> str:
        """What the task says the person must act on: the matter, then the phone, name and region given."""
        parts = [str(w).strip() for w in what if str(w or "").strip()]
        parts += [f"{label}: {str(v).strip()}" for label, v in (("tel", phone), ("ism", name), ("hudud", region))
                  if str(v or "").strip()]
        return ". ".join(parts)[:1500]

    def keep(c: Dict[str, Any], kind: str, summary: str, **fields: Any) -> Tuple[int, Any]:
        """The seller's record of something a person must act on, and in an amoCRM chat who gets its task: the manager
        this customer already has, else whose turn it is (AMOCRM_TASK_USERS: a → b → c → a, recorded on the row so the
        next new customer goes to the next person). (id, assignee)."""
        with ASSIGN:
            users = crm_task_users(c)
            with app.store.using():
                assignee = m(SellerOrder).next_assignee(users, customer_id=int(c["id"])) if users else None
                oid = m(SellerOrder).add(c["id"], kind, summary, now(), source=str(c.get("source") or ""),
                                         assigned_to=assignee, **fields)
        return oid, assignee

    def accepted(c: Dict[str, Any], phone: Any = "", name: Any = "") -> None:
        """The customer left a phone (a lead, an order or a handoff with one): their amoCRM lead goes to "accepted", and
        the phone and the name they gave go on their amoCRM contact card (the owner, 2026-11-16: «Telefon va ism»)."""
        if c.get("channel") == "amo":
            move_lead(c, "accepted")
            if phone or name:
                crm_contact(c, phone, name)

    def own_lines(c: Dict[str, Any]) -> List[str]:
        """What this customer wrote themselves, newest first (the closing line's alphabet and name come from it)."""
        try:
            with app.store.using():
                rows = m(SellerMessage).page(c["id"], 30).get("rows") or []
        except Exception:  # noqa: BLE001 — no lines: the Latin line, with no name
            return []
        return [str(r.get("text") or "") for r in reversed(rows)
                if r.get("direction") == "in" and r.get("author") == "customer" and r.get("kind") == "dm"]

    def handed(c: Dict[str, Any]) -> bool:
        """This customer was already given to a person by save_lead or hand_over (an open handoff of the last day)."""
        hours = float(app.config.get("handoff_hours") or 24)
        with app.store.using():
            row = m(SellerOrder).open_handoff(c["id"], now() - timedelta(hours=hours))
        return bool(row) and str(row.get("summary") or "").startswith(HANDED)

    def give_over(c: Dict[str, Any], *what: Any, phone: Any = "", name: Any = "", region: Any = "") -> Dict[str, Any]:
        """A phone in an amoCRM chat (save_lead): the customer goes to the manager whose turn it is at once (the owner,
        2026-11-17: «Nomer olgandan keyin manager ulab jo'nataversin, yani operatorlarga bo'lib beraver … Nomerni
        oldingmi to'xtaysan»): a handoff «Telefon: …» with its task (AMOCRM_TASK_USERS in turn, whether or not
        AMOCRM_TASKS is on), the customer taken by that manager, and the one line the seller ends with. The lead stays
        where the phone put it ("accepted", or further). Once: a customer already given gets no second task."""
        if handed(c):
            return {"saved": True, "handed_over": True, "already": True, "say": closing(already=True)}
        need = " — ".join(" ".join(str(w).split()) for w in what if str(w or "").strip())
        oid, turn = keep(c, "handoff", f"Telefon: {need or str(phone or '').strip()}", name=str(name or "").strip(),
                         phone=str(phone or "").strip())
        task = crm_task(c, "seller_task_lead", responsible=turn or 0, force=True,
                        matter=matter(need, phone=phone, name=name, region=region))
        crm_hand_over(c, turn)
        app.log("hand_over", {"handoff": oid, "customer": c["id"], "task": bool(task.get("made")), "to": turn,
                              "on": "phone"})
        return {"saved": True, "handed_over": True, "handoff": oid,
                "say": closing(lines=closing_lines(name, own_lines(c)))}

    @app.tool("lead_stats")
    def lead_stats(days: int = 30, brand: str = ""):
        try:
            days = max(1, min(int(days or 30), 90))
        except (TypeError, ValueError):
            days = 30
        zone = clock.company_tz()
        today = clock.company_date()
        start = datetime.combine(today - timedelta(days=days - 1), time.min)
        start = start.replace(tzinfo=zone) if zone else start.astimezone()
        with app.store.using():
            out = m(SellerCustomer).arrivals(start, getattr(zone, "key", None) or "UTC", str(brand or "").strip() or None)
        out["by_day"] = [dict(d, day=d["day"].isoformat()) for d in out["by_day"]]
        return {"days": days, "from": (today - timedelta(days=days - 1)).isoformat(), "to": today.isoformat(),
                "brand": str(brand or "").strip() or None, **out,
                "notes": ["Counts only: never a customer's name or phone.",
                          "new_customers: wrote to the seller for the first time in the period; wrote: wrote at all.",
                          "ad: the customer's first message came from an Instagram ad (Meta's referral, with the ad's "
                          "id and title); post / story: answered a post or a story; link: an ig.me or a Telegram /start "
                          "link; organic: wrote by themselves.",
                          "With brand: that brand's Instagram account and the Telegram bot, which is one for every brand."],
                "source": "seller desk"}

    @app.tool("save_order")
    def save_order(items: List[Dict[str, Any]], customer_name: str, phone: str, delivery: str, address: str,
                   notes: str = ""):
        c = who()
        if not c:
            return outside()
        if not phone_ok(phone):
            return {"error": "the phone looks incomplete (9–12 digits, e.g. +998 90 123 45 67): ask the customer "
                             "again; the order is not saved yet"}
        rows = [{"name": str(i.get("name") or "")[:200], "quantity": _num(i.get("quantity")),
                 "unit": str(i.get("unit") or "")[:20], "price": _num(i.get("price")) or None}
                for i in items or [] if isinstance(i, dict) and i.get("name")]
        if not rows:
            return {"error": "no items: the order is not saved"}
        summary = ", ".join(f"{r['name']} {r['quantity']:g}" + (f" {r['unit']}" if r["unit"] else "") for r in rows)
        if notes:
            summary += f" — {notes}"
        oid, turn = keep(c, "order", summary, items=rows, name=customer_name, phone=phone,
                         delivery=delivery if delivery in ("delivery", "pickup") else "", address=address)
        app.log("order", {"order": oid, "customer": c["id"], "items": len(rows)})
        accepted(c, phone, customer_name)
        crm_task(c, "seller_task_order", responsible=turn or 0, order=oid,
                 matter=matter(summary, phone=phone, name=customer_name, region=address))
        return {"saved": True, "order": oid,
                "say": "tell the customer the order number and that a manager will call to confirm the order, the "
                       "delivery and the payment"}

    @app.tool("save_lead")
    def save_lead(phone: str = "", interest: str = "", customer_name: str = "", region: str = "", note: str = "",
                  asked: str = "", amount: Any = None, chosen_design: bool = False):
        c = who()
        if not c:
            return outside()
        phone = str(phone or "").strip()
        if phone and not phone_ok(phone):
            return {"error": "the phone looks incomplete (9–12 digits, e.g. +998 90 123 45 67): ask again; the lead "
                             "is not saved yet"}
        if not phone and c.get("channel") == "amo":
            return {"error": "in an amoCRM chat a lead is a phone: ask for it first; nothing was saved"}
        if not phone:                                               # a chat's lead: the chat is how to reach them
            return chat_lead(c, interest, customer_name, region, note, asked, amount, chosen_design)
        hours = float(app.config.get("lead_hours") or 6)
        with app.store.using():
            already = m(SellerOrder).recent_lead(c["id"], phone, now() - timedelta(hours=hours))
            if already:
                accepted(c, phone, customer_name)
                if c.get("channel") == "amo":                       # a phone: to a manager, once
                    return give_over(c, interest, note, phone=phone, name=customer_name, region=region)
                return {"saved": True, "already": True,
                        "say": "tell the customer their details are saved and a manager will call"}
            summary = " — ".join(x for x in (str(interest or "").strip(), str(note or "").strip()) if x)
            sum_ = so_m(amount)
            open_lead = m(SellerOrder).recent_open_lead(c["id"], now() - timedelta(hours=hours))
            if open_lead and c.get("channel") != "amo":             # the chat's lead saved before the phone: filled in
                m(SellerOrder).update_lead(open_lead, phone=phone, name=str(customer_name or "").strip(),
                                           address=str(region or "").strip(), summary=summary,
                                           asked=str(asked or "").strip(), amount=sum_)
                oid = open_lead
            else:
                oid = (m(SellerOrder).fill_ad_lead(c["id"], summary, name=str(customer_name or "").strip(),  # came from
                                                   phone=phone, address=str(region or "").strip(),          # an ad
                                                   asked=str(asked or "").strip(), amount=sum_)
                       or m(SellerOrder).add(c["id"], "lead", summary, now(), name=str(customer_name or "").strip(),
                                             phone=phone, address=str(region or "").strip(),
                                             source=str(c.get("source") or ""), asked=str(asked or "").strip(),
                                             amount=sum_))
        app.log("lead", {"lead": oid, "customer": c["id"]})
        if not (open_lead and c.get("channel") != "amo"):
            announce(oid)                                           # the sheet and the managers' message
        elif chosen_design:
            announce(oid, again=True)                               # the design they liked, with its picture
        accepted(c, phone, customer_name)
        if c.get("channel") == "amo":                               # a phone: to a manager at once
            return dict(give_over(c, interest, note, phone=phone, name=customer_name, region=region), lead=oid)
        crm_task(c, "seller_task_lead", matter=matter(interest, note, phone=phone, name=customer_name, region=region))
        missing = [w for w, v in (("name", customer_name), ("region", region)) if not str(v or "").strip()]
        return {"saved": True, "lead": oid,
                "say": "thank them in one short line: a manager will call" + (
                    f"; you may ask once, in the same line, for their {' and '.join(missing)}" if missing else "")}

    def chat_lead(c: Dict[str, Any], interest: Any, name: Any, region: Any, note: Any, asked: Any,
                  amount: Any, chosen_design: bool = False) -> Dict[str, Any]:
        """A customer who wants to buy, in a chat (Telegram, the account, Instagram), saved before a phone: once while
        it is open (lead_hours); called again, what is new is filled in."""
        hours = float(app.config.get("lead_hours") or 6)
        summary = " — ".join(x for x in (str(interest or "").strip(), str(note or "").strip()) if x)
        with app.store.using():
            oid = m(SellerOrder).recent_open_lead(c["id"], now() - timedelta(hours=hours))
            if oid:
                m(SellerOrder).update_lead(oid, name=str(name or "").strip(), address=str(region or "").strip(),
                                           summary=summary, asked=str(asked or "").strip(), amount=so_m(amount))
                if chosen_design:
                    announce(oid, again=True)                       # the managers see the design they liked
                return {"saved": True, "already": True, "lead": oid,
                        "say": "do not say it again; go on with what they asked"}
            oid = (m(SellerOrder).fill_ad_lead(c["id"], summary, name=str(name or "").strip(),
                                               address=str(region or "").strip(), asked=str(asked or "").strip(),
                                               amount=so_m(amount))
                   or m(SellerOrder).add(c["id"], "lead", summary, now(), name=str(name or "").strip(),
                                         address=str(region or "").strip(), source=str(c.get("source") or ""),
                                         asked=str(asked or "").strip(), amount=so_m(amount)))
        app.log("lead", {"lead": oid, "customer": c["id"], "phone": False})
        announce(oid)
        return {"saved": True, "lead": oid,
                "say": "go on with what they asked; in the same short line ask once for their phone, so a manager "
                       "can call (a manager may also write to them here)"}

    def google_env() -> Dict[str, str]:
        """The environment with the Google key as the company's .env holds it NOW: a key saved on Connections reaches
        the sheet at once, without a restart (saving the spreadsheet system's key restarts only a company that reads
        its tables; 2026-11-21: the desk had not seen a key saved after it started)."""
        env = dict(os.environ)
        try:
            from agentco.envfile import read_env
            saved = read_env(Path(app.company_dir) / ".env")
        except Exception:  # noqa: BLE001 — no file here (a test, a package run alone): the process's own environment
            return env
        for name in ("GOOGLE_SHEETS_KEY", "GOOGLE_SERVICE_ACCOUNT_JSON"):   # gsheet.KEYS
            if saved.get(name):
                env[name] = saved[name]
        return env

    # ---- a new lead: a row in the company's Google Sheet, and a message to the managers through the company's bot
    def announce(oid: int, again: bool = False) -> None:
        """In the background (the customer's answer never waits for Google or Telegram): the lead's row in the
        Google Sheet when the package's `sheet` is set and GOOGLE_SHEETS_KEY is in .env, its address kept on the
        lead; then the message to `notify` ("owner", an approved group's chat id, or a person's Telegram id)."""
        threading.Thread(target=_announce, args=(oid, again), name="seller-lead", daemon=True).start()

    def _announce(oid: int, again: bool = False) -> None:
        try:
            with app.store.using():
                row = m(SellerOrder).lead_row(oid)
                liked = m(SellerDesign).liked(int(row["customer_id"])) if row else None
            if not row:
                return
            picture = kept_pictures.read(app.company_dir, liked["picture"]) if liked and liked.get("picture") else None
            sheet = app.config.get("sheet") or {}
            url = str(row.get("sheet_url") or "") if again else ""
            if not again and isinstance(sheet, dict) and sheet.get("spreadsheet") and GSHEET.has_key(google_env()):
                try:
                    url = GSHEET.append(google_env(), str(sheet["spreadsheet"]), str(sheet.get("tab") or "lidlar"),
                                        sheet_row(row))
                    with app.store.using():
                        m(SellerOrder).set_sheet_url(oid, url)
                except GSHEET.SheetError as exc:
                    app.log("lead_sheet_failed", {"lead": oid, "error": str(exc)[:200]})
            text = lead_message(row, url, liked=liked, again=again)
            told = tell_lead_watcher(text, picture[0] if picture else None)   # the page's account (2026-11-21)
            if told is True:
                return
            if told is False:
                app.log("lead_notify_failed", {"lead": oid})       # not lost: the package's own notify next
            for target in app.config.get("notify") or ["owner"]:
                target = str(target).strip()
                if target == "owner" or target.startswith("-"):
                    app.post(target, text)
                elif target.isdigit():
                    app.tell(target, text)
        except Exception as exc:  # noqa: BLE001 — the lead is saved: only its copy or its message failed
            app.log("lead_announce_failed", {"lead": oid, "error": f"{type(exc).__name__}: {str(exc)[:200]}"})

    # ---- every message of every channel, as rows of the Google Sheet's `sheet.messages_tab` (the owner, 2026-11-21)
    app.migrate("""CREATE TABLE IF NOT EXISTS seller_desk_exports (
        name text PRIMARY KEY,                     -- what is copied ("messages")
        last_id bigint NOT NULL DEFAULT 0,         -- the last seller_messages.id copied
        done_at timestamptz)""")

    @app.schedule("* * * * *")
    def messages_to_sheet() -> int:
        """The lines written since the last copy (the customers', the seller's, staff's, every channel), as rows of
        the sheet's `messages_tab`: up to EXPORT_BATCH a minute, oldest first, each once — the last one copied is
        kept in seller_desk_exports only after Google took the rows, so a failure is tried again the next minute.
        Nothing without the tab, the spreadsheet or a Google key. The number of rows written."""
        sheet = app.config.get("sheet") or {}
        tab = str(sheet.get("messages_tab") or "").strip() if isinstance(sheet, dict) else ""
        if not tab or not sheet.get("spreadsheet") or not GSHEET.has_key(google_env()):
            return 0
        if not EXPORTING.acquire(blocking=False):            # last minute's copy still writing
            return 0
        try:
            done = app.store.query("SELECT last_id FROM seller_desk_exports WHERE name = %s", ("messages",))
            with app.store.using():
                rows = m(SellerMessage).after(int(done[0]["last_id"]) if done else 0, EXPORT_BATCH)
            if not rows:
                return 0
            GSHEET.append_rows(google_env(), str(sheet["spreadsheet"]), tab, [message_row(r) for r in rows],
                               GSHEET.MESSAGE_COLUMNS)
            app.store.execute("""INSERT INTO seller_desk_exports (name, last_id, done_at) VALUES (%s, %s, %s)
                                 ON CONFLICT (name) DO UPDATE SET last_id = EXCLUDED.last_id,
                                                                  done_at = EXCLUDED.done_at""",
                              ("messages", int(rows[-1]["id"]), now()))
            return len(rows)
        except GSHEET.SheetError as exc:
            said = str(exc)[:200]
            if said != EXPORT_FAILED.get("said") or monotonic() - EXPORT_FAILED.get("at", -1e9) > 3600:
                EXPORT_FAILED.update(said=said, at=monotonic())         # once an hour while it keeps failing so
                app.log("messages_sheet_failed", {"error": said})
            return 0
        finally:
            EXPORTING.release()

    @app.schedule("* * * * *")
    def leads_to_sheet() -> int:
        """Leads the sheet missed (saved before the Google key was added, or when Google failed): their rows now,
        oldest first, up to 20 a minute, those of the last LEADS_BACK_DAYS days; a lead of the last two minutes is left
        to its own announcement. Told once an hour while it keeps failing. The number of rows written."""
        sheet = app.config.get("sheet") or {}
        if not isinstance(sheet, dict) or not sheet.get("spreadsheet") or not GSHEET.has_key(google_env()):
            return 0
        if not LEADS_COPYING.acquire(blocking=False):
            return 0
        written = 0
        try:
            with app.store.using():
                ids = m(SellerOrder).without_sheet(now() - timedelta(days=LEADS_BACK_DAYS), now() - timedelta(minutes=2))
            for oid in ids:
                with app.store.using():
                    row = m(SellerOrder).lead_row(oid)
                if not row:
                    continue
                url = GSHEET.append(google_env(), str(sheet["spreadsheet"]), str(sheet.get("tab") or "lidlar"),
                                    sheet_row(row))
                with app.store.using():
                    m(SellerOrder).set_sheet_url(oid, url)
                written += 1
            return written
        except GSHEET.SheetError as exc:
            said = str(exc)[:200]
            if said != LEADS_FAILED.get("said") or monotonic() - LEADS_FAILED.get("at", -1e9) > 3600:
                LEADS_FAILED.update(said=said, at=monotonic())
                app.log("lead_sheet_failed", {"error": said, "later": True})
            return written
        finally:
            LEADS_COPYING.release()

    def message_row(r: Dict[str, Any]) -> List[Any]:
        at = clock.local(r["created_at"]) if hasattr(clock, "local") else r["created_at"]
        kind, text, error = str(r.get("kind") or "dm"), str(r.get("text") or ""), str(r.get("error") or "")
        text = {"comment": "[komment] ", "comment_reply": "[kommentga javob] "}.get(kind, "") + text
        who_ = AUTHORS.get(str(r["author"]), str(r["author"]))
        if r["author"] == "staff" and r.get("staff"):
            who_ += f" ({r['staff']})"
        status = NOT_SENT.get(error, f"yuborilmadi: {error}") if error else \
            ("keldi" if r["direction"] == "in" else "yuborildi")
        channel = str(r["channel"])
        return [f"{at:%d.%m.%Y %H:%M:%S}", CHANNEL_NAMES.get(channel, channel), r.get("brand") or r.get("amo_brand") or "",
                r.get("name") or "", f"@{r['username']}" if r.get("username") else "", who_, text[:5000], status,
                chat_url({"channel": channel, "cuser": r.get("username") or ""}), int(r["customer_id"]), int(r["id"])]

    def desk_url() -> str:
        web = str(((app.org.get("web") or {}).get("public_url")) or "").rstrip("/")
        return f"{web}/#marketing-messages" if web.startswith("https://") else ""

    def sheet_row(r: Dict[str, Any]) -> List[Any]:
        at = clock.local(r["created_at"]) if hasattr(clock, "local") else r["created_at"]
        return [f"{at:%d.%m.%Y %H:%M}", CHANNEL_NAMES.get(str(r["channel"]), str(r["channel"])),
                f"@{r['cuser']}" if r.get("cuser") else "", r.get("name") or r.get("cname") or "",
                r.get("phone") or "", r.get("summary") or "", r.get("asked") or "",
                int(r["amount"]) if r.get("amount") is not None else "", chat_url(r), int(r["id"])]

    def lead_message(r: Dict[str, Any], sheet_url: str, liked: Optional[Dict[str, Any]] = None,
                     again: bool = False) -> str:
        """The managers' message: who (their @username, which Telegram makes a link), what they want, the design they
        liked, the sum, and where to see the lead (the Google Sheet's row, the page, the chat)."""
        name = r.get("name") or r.get("cname") or ""
        who_ = " ".join(x for x in (name, f"@{r['cuser']}" if r.get("cuser") else "") if x) or f"#{r['customer_id']}"
        title = f"🎨 **Lid #{r['id']}: dizayn tanlandi**" if again else f"🆕 **Yangi lid #{r['id']}**"
        lines = [title, f"👤 {who_}", f"📍 {CHANNEL_NAMES.get(str(r['channel']), str(r['channel']))}"]
        if r.get("phone"):
            lines.append(f"📞 {r['phone']}")
        if r.get("summary"):
            lines.append(f"🛒 Nima olmoqchi: {r['summary']}")
        if r.get("asked"):
            lines.append(f"❓ Nima so'radi: {r['asked']}")
        if liked:
            lines.append(f"🎨 Yoqqan dizayn: {liked['n']}-chi «{liked['text']}»" + (f" — {liked['style']}" if liked.get("style") else ""))
        if r.get("amount") is not None:
            lines.append(f"💰 Hisob-kitob: {money(int(r['amount']))} so'm")
        links = [f"[Jadvalda ko'rish]({sheet_url})" if sheet_url else "",
                 f"[Suhbatga o'tish]({chat_url(r)})" if chat_url(r).startswith("https://") else "",
                 f"[Panelda]({desk_url()})" if desk_url() else ""]
        if any(links):
            lines.append("🔗 " + " · ".join(x for x in links if x))
        return "\n".join(lines)

    @app.tool("not_a_customer")
    def not_a_customer(reason: str = ""):
        c = who()
        if not c:
            return outside()
        why = " ".join(str(reason or "").split())[:60] or "hamkor"
        with app.store.using():
            gone = m(SellerOrder).cancel_open_leads(c["id"], f"Sotuvchi (AI): {why}"[:80], now())
        app.log("not_a_customer", {"customer": c["id"], "leads": gone})
        return {"cancelled_leads": len(gone), "say": "nothing to tell them about it: answer what they wrote"}

    @app.tool("handoff_to_manager")
    def handoff_to_manager(reason: str, summary: str, phone: str = "", new_matter: bool = False):
        c = who()
        if not c:
            return outside()
        hours = float(app.config.get("handoff_hours") or 24)
        phone = phone.strip() if phone_ok(phone) else ""
        with app.store.using():
            fresh = new_matter is True or str(new_matter).strip().lower() == "true"
            open_one = None if fresh else m(SellerOrder).open_handoff(c["id"], now() - timedelta(hours=hours))
            if open_one:                                            # passed once: never again with every message
                if phone and not open_one["phone"]:
                    m(SellerOrder).fill_phone(open_one["id"], phone)
                return {"saved": False, "already": True, "handoff": int(open_one["id"]),
                        "passed_at": clock.local(open_one["created_at"]).strftime("%Y-%m-%d %H:%M"),
                        "matter": str(open_one["summary"] or "")[:300],
                        "say": "this customer's matter is already with a manager: do not pass it again and do not "
                               "repeat it to the customer; answer what they wrote now. Only a different matter that "
                               "needs a person is passed, with new_matter: true"}
        oid, turn = keep(c, "handoff", f"{reason.strip()}: {summary.strip()}", phone=phone)
        app.log("handoff", {"handoff": oid, "customer": c["id"]})
        if phone:
            accepted(c, phone)
        crm_task(c, "seller_task_handoff", responsible=turn or 0,
                 matter=matter(f"{reason.strip()}: {summary.strip()}", phone=phone))
        when = after_hours(c)
        return {"saved": True, "handoff": oid,
                "say": f"tell the customer a manager will contact them {when or 'soon'}; if no phone is known, ask for it"}

    @app.tool("hand_over")
    def hand_over(need: str, phone: str = "", customer_name: str = "", no_phone: bool = False):
        c = who()
        if not c:
            return outside()
        if c.get("channel") != "amo":
            return {"error": "only in an amoCRM chat; elsewhere a price to agree goes through handoff_to_manager"}
        need = " ".join(str(need or "").split())
        if not need:
            return {"error": "write the customer's need (what they want, for whom): it goes into the manager's task; "
                             "nothing was handed over"}
        phone = phone.strip() if phone_ok(phone) else ""
        if handed(c):                                                # save_lead gave them already: once
            return {"handed_over": True, "already": True, "say": closing(already=True)}
        with app.store.using():
            known = bool(phone) or m(SellerOrder).has_phone(c["id"])
        working = at_work(c)                                         # an operator now: the name, phone, problem
        line = manager_line(after_hours(c))                          # after hours: when a manager is at work again
        if not known and not no_phone:                              # the manager calls them: a phone first
            if working:
                return {"error": "no phone yet: ask the customer for their phone number in one short line (\"Narxini "
                                 "operatorimiz aytadi — raqamingizni qoldirasizmi?\") and call hand_over again "
                                 "with it once they give it (if they will not give one, call it with no_phone=true). "
                                 "Nothing was handed over yet."}
            return {"error": f"no phone yet: ask the customer for their phone number in one short line (\"{line} "
                             "— telefon raqamingizni yozib qoldiring\") and call hand_over again "
                             "with it once they give it (if they already wrote it, pass it as phone; if they will not "
                             "give one, call it with no_phone=true). Nothing was handed over yet."}
        move_lead(c, "need")                                         # forward only: a lead already there stays
        if phone or str(customer_name or "").strip():               # what they gave, on their contact card
            crm_contact(c, phone, customer_name)
        oid, turn = keep(c, "handoff", f"{'Ish vaqti' if working else 'Narx'}: {need}", name=str(customer_name or "").strip(),
                         phone=phone)
        task = crm_task(c, "seller_task_handoff" if working else "seller_task_price", responsible=turn or 0, force=True,
                        matter=matter(need, phone=phone, name=customer_name))
        crm_hand_over(c, turn)
        app.log("hand_over", {"handoff": oid, "customer": c["id"], "task": bool(task.get("made")), "to": turn})
        if working:
            line = "Tez orada operatorimiz siz bilan bog'lanadi"
        return {"handed_over": True, "handoff": oid,
                "say": f"tell the customer in one short line: «{line}», in their own language and alphabet "
                       f"({SAY_RUSSIAN}); "
                       "give no price; this is your last message to this customer"}

    @app.tool("crm_stage")
    def crm_stage(stage: str):
        c = who()
        if not c:
            return outside()
        if stage not in ("informed", "need"):
            return {"error": "stage is informed or need (what comes after need is the manager's: hand_over)"}
        done = move_lead(c, stage)
        app.log("crm_stage", {"customer": c["id"], "stage": stage, "moved": bool(done.get("moved")),
                              "why": str(done.get("why") or "")})
        return {"noted": True, "say": "nothing to tell the customer about it: carry on with the conversation"}

    @app.tool("look_at_post")
    def look_at_post(link: str):
        text = str(link or "").strip()
        found = POST_LINK.search(text)
        code = found.group(1) if found else ""
        media_id = text if re.fullmatch(r"\d{6,30}", text) else ""
        if not code and not media_id:
            return {"error": "give the Instagram post or reel link the customer sent (instagram.com/p/… or /reel/…)"}
        with app.store.using():
            row = m(MarketingPost).find(code, media_id)
        if not row:
            return {"found": False, "link": text,
                    "note": "not one of our Instagram posts of the last 30 days (another account's, an ad shown only as an "
                            "ad, or older): answer from what the customer wrote; only if the answer depends on what the "
                            "video shows (which product, its colour, a step), watch it with video:watch_video"}
        return {"found": True, "brand": row["brand"], "kind": row["kind"],
                "posted": clock.local(row["posted_at"]).strftime("%Y-%m-%d"), "caption": str(row["caption"] or "")[:2000],
                "link": row["link"], "video": row["kind"] in ("reel", "video"),
                "note": "answer from the caption when it says enough; watch the video (video:watch_video with this "
                        "link) only when the answer depends on what it shows"}

    # ---- sign designs (the owner, 2026-11-21): four at once, one numbered picture, the liked one with the lead
    def designs_on() -> bool:
        return bool((app.config.get("designs") or {}).get("enabled"))

    def design_styles() -> List[Dict[str, str]]:
        styles = (app.config.get("designs") or {}).get("styles") or DESIGN_STYLES
        return [{"en": str(s.get("en") or ""), "uz": str(s.get("uz") or s.get("en") or "")}
                for s in styles if isinstance(s, dict) and s.get("en")][:4] or DESIGN_STYLES

    def design_prompt(text: str, details: str, style: str, photo: bool) -> str:
        place = ("Put the sign on the building in the reference photo: keep the building, its walls, windows and "
                 "proportions exactly as they are and add only the sign, at a realistic size and position, in the "
                 "photo's light." if photo else
                 "Show it on a modern storefront facade, a straight eye-level view at dusk, the sign lit.")
        extra = f" What the customer asked for: {details}." if details else ""
        return (f"A photorealistic design proposal for a shop sign. The sign reads exactly: \"{text}\" — every letter "
                f"as written, nothing added, no other words anywhere. Style: {style}.{extra} {place} No prices, no "
                "watermark, no other brands' logos.")

    @app.tool("make_designs")
    def make_designs(text: str, details: str = "", use_photo: bool = False):
        c = who()
        if not c:
            return outside()
        if not designs_on():
            return {"error": "sign designs are not switched on for this company: make one picture instead"}
        text = " ".join(str(text or "").split())[:120]
        if not text:
            return {"error": "the exact text of the sign is needed first: ask the customer for it"}
        if not use_photo and not photo_settled(int(c["id"])):
            return {"error": "nothing was made yet: first ask once, in one short line, for a photo of their place: «Joy "
                             "(fasad) rasmini tashlang — shunga mos qilib dizayn tayyorlab yuboraman». When they send "
                             "it, call with use_photo true; when they say they have none, call again. Never say that "
                             "something failed."}
        refs: List[str] = []
        if use_photo:
            shots = customer_pictures(c, 1)
            if not shots:
                return {"error": "their photo of the place cannot be read now: ask them to send it again, or make the "
                                 "designs without it (use_photo false)"}
            from agentco.runtime.media import keep_file
            import base64 as _b64
            refs = [keep_file("place" + (".png" if "png" in shots[-1]["media_type"] else ".jpg"),
                              _b64.b64decode(shots[-1]["data"]))]
        styles = design_styles()
        calls = [{"prompt": design_prompt(text, str(details or "")[:600], s["en"], bool(refs)), "aspect_ratio": "1:1",
                  **({"reference_urls": refs} if refs else {})} for s in styles]
        outs = app.spend("creative", "generate_image", calls)
        made = [(s, o) for s, o in zip(styles, outs) if isinstance(o, dict) and not o.get("error") and o.get("file")]
        if not made:
            said = next((o.get("error") for o in outs if isinstance(o, dict) and o.get("error")), "")
            return {"error": f"the designs could not be made now ({said or 'no picture came back'}): say you cannot "
                             "show designs now and that a manager will send examples"}
        datas = []
        for _, o in made:
            with open(o["file"], "rb") as f:
                datas.append(f.read())
        try:
            picture = COLLAGE.grid(datas, numbers=True)
        except COLLAGE.CollageError as exc:
            app.log("designs_failed", {"customer": c["id"], "error": str(exc)[:200]})
            return {"error": "the designs were made but could not be put together: say a manager will send them"}
        demo = any(o.get("demo") for _, o in made)
        names = []
        for data in datas:
            try:
                names.append(kept_pictures.keep(app.company_dir, data))
            except kept_pictures.PictureError:
                names.append("")
        try:
            collage = kept_pictures.keep(app.company_dir, picture)
        except kept_pictures.PictureError:
            collage = ""
        variants = [{"n": i, "style": s["uz"], "picture": name} for i, ((s, _), name) in enumerate(zip(made, names), 1)]
        with app.store.using():
            m(SellerDesign).add(c["id"], text, str(details or ""), variants, collage, now())
        app.log("designs", {"customer": c["id"], "designs": len(made), "photo": bool(refs), "demo": demo})
        if demo:                                           # a placeholder never reaches a customer
            return {"ok": True, "demo": True, "designs": len(made),
                    "say": "the image system is in demo mode: the designs are not sent; say a manager will send them"}
        from agentco.runtime.media import keep_file
        app.attach(keep_file("dizaynlar.jpg", picture))
        return {"ok": True, "designs": len(made), "numbers": [v["n"] for v in variants],
                "styles": {str(v["n"]): v["style"] for v in variants},
                "say": f"the {len(made)} designs go after your words as one picture numbered 1–{len(made)}: write one "
                       "short line asking which number they like; no link, no description of each"}

    def photo_settled(cid: int) -> bool:
        """The photo of the place was asked for in this conversation, or the customer said they have none."""
        with app.store.using():
            rows = m(SellerMessage).page(cid, 40)["rows"]
        for r in rows:
            said = str(r.get("text") or "")
            if r["direction"] == "out" and not r.get("error") and ASKED_PHOTO.search(said):
                return True
            if r["direction"] == "in" and NO_PHOTO.search(said):
                return True
        return False

    @app.tool("design_chosen")
    def design_chosen(number: int, phone: str = "", customer_name: str = "", region: str = ""):
        c = who()
        if not c:
            return outside()
        with app.store.using():
            d = m(SellerDesign).latest(c["id"])
        if not d:
            return {"error": "no designs were made for this customer yet"}
        numbers = [int(v.get("n") or 0) for v in d["variants"] or []]
        try:
            n = int(number)
        except (TypeError, ValueError):
            n = 0
        if n not in numbers:
            return {"error": f"they can choose {', '.join(str(x) for x in numbers)}: ask which number"}
        with app.store.using():
            m(SellerDesign).choose(d["id"], n, now())
        style = next((str(v.get("style") or "") for v in d["variants"] if int(v.get("n") or 0) == n), "")
        interest = f"Vyveska «{d['text']}» — {n}-dizayn yoqdi" + (f" ({style})" if style else "")
        out = save_lead(phone=phone, interest=interest, customer_name=customer_name, region=region,
                        asked="dizayn tanladi", chosen_design=True)
        if isinstance(out, dict) and not out.get("error"):
            out["say"] = ("say in one short line that the design is noted and our operator will contact them"
                          + ("" if str(phone or "").strip() else ", and ask once for their phone"))
        return out

    @app.tool("look_at_picture")
    def look_at_picture(last: int = 1):
        c = who()
        if not c:
            return outside()
        shots = customer_pictures(c, last)
        if not shots:
            return {"error": "no picture of this customer can be looked at now (none kept since the runtime started, or "
                             "it could not be fetched): ask in a few words which product it is"}
        return {"pictures": len(shots), "note": "the customer's picture(s) below: answer about what they show, from the "
                                                "guide", "_images": shots}

    @app.tool("note_demand")
    def note_demand(product: str, status: str, closest: str = ""):
        c = who()
        if not c:
            return outside()
        if status not in ("out_of_stock", "not_sold"):
            return {"error": "status is out_of_stock or not_sold"}
        with app.store.using():
            added = m(SellerDemand).add(c["id"], product, status, now(), product=closest)
        if added:
            app.log("demand", {"customer": c["id"], "status": status})
        return {"noted": True}

