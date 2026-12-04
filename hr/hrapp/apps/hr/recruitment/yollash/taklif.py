"""The invitation to an interview, after the recruiter's conversation (the owner's words, 2026-11-27: «когда
рекрутер-агент закончит беседу с человеком … в тг-бот HR уйдёт сообщение с краткой сводкой об этом человеке и кнопка
пригласить на собес; после этого надо выбрать филиал, куда позвать, и человека, который за это ответственный; когда всё
это выбрано, человеку уйдёт локация филиала, как туда добраться, фото человека, который его ждёт, и время»).

    the conversation ends (bot._finish) → `queue`: an InterviewInvite NEW
    → the hr-desk package's minute job → `tell_pending`: a short summary to every HR person with the recruiting right,
      privately in the company's HR bot (the main front, packages.App.tell), with «Suhbatga taklif qilish» and «Rad etish»
    → a press is the package's chat command /suhbat <id>.<op>[.<value>] (CompanyAPI.chat_command: a private chat of
      someone who may use that bot) → `press`: the rights checked here in code (agents/full.py access + may_decide),
      the first HR person who presses takes it and only they go on; each step is a row column, never memory:
      the branch (offices with a check-in location, paged) → who meets them (that branch's staff; none there: HR and the
      managers) → the day → the time (09:00–18:00, every 30 min) → «Nomzodga yuborilsinmi?» → SENDING
    → the candidate's own door (bot.deliver_invites: the candidate bot or the recruiter account) sends, in their
      language: the date, time, place and host; the place on the map; how to get there; the branch's picture and video;
      the host's photo — each part once (`sent_parts`) → SENT, and the HR person is told it reached them.

«Rad etish» goes through cards.decide (the cabinet's own rule) with the reason pressed. Nothing here reaches a model.
The HR person's words are buttons only; a phone is never in the summary.
"""

from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from django.db import transaction
from django.db.models import Q

from ..models import ActivityKind, Candidate, JobStage, RecruitmentStage, StageKind, StageRole
from ..yollash_models import (OPEN_INVITE, CandidateCard, Decision, Format, InterviewAnswer, InterviewInvite, InviteStatus,
                              Origin)
from . import meet, meet_review, opinion, records
from . import live            # the cabinet's «Rekruter jonli»
from .privacy import clean

COMMAND = "suhbat"                       # the hr-desk package's chat command (marketplace/packages/hr-desk)
FRONT = "main"                           # the company's HR bot
PAGE = 8                                 # branches / people per page
FIRST_SLOT, LAST_SLOT, STEP_MINUTES = time(9, 0), time(18, 0), 30
DAYS = 7                                 # today (while a slot is left) and the next days
NOT_BEFORE = timedelta(minutes=30)       # today's slots start this long after now
MAX_TRIES = 5
ARG = re.compile(r"^(\d{1,9})\.([a-z]{1,2})(?:\.([0-9a-z]{1,10}))?$")
REASONS = (("exp", {"uz": "Tajribasi yetarli emas", "ru": "Недостаточно опыта", "en": "Not enough experience"}),
           ("fit", {"uz": "Talablarga mos emas", "ru": "Не подходит по требованиям", "en": "Does not meet the requirements"}),
           ("no", {"uz": "Javob bermay qoldi", "ru": "Перестал отвечать", "en": "Stopped answering"}),
           ("other", {"uz": "Boshqa sabab", "ru": "Другая причина", "en": "Another reason"}))

MONTHS = {"uz": ["yanvar", "fevral", "mart", "aprel", "may", "iyun", "iyul", "avgust", "sentabr", "oktabr", "noyabr", "dekabr"],
          "ru": ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря"],
          "en": ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
                 "November", "December"]}
WEEKDAYS = {"uz": ["dushanba", "seshanba", "chorshanba", "payshanba", "juma", "shanba", "yakshanba"],
            "ru": ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"],
            "en": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]}
SHORT_DAYS = {"uz": ["Du", "Se", "Ch", "Pa", "Ju", "Sh", "Ya"], "ru": ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"],
              "en": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]}

# what HR reads in the HR bot (uz first, then ru; en for a company that speaks it)
HR = {
    "new": {"uz": "Nomzod suhbatdan oʻtdi", "ru": "Кандидат прошёл беседу", "en": "A candidate finished the conversation"},
    "new.who": {"uz": "{who} suhbatni tugatdi", "ru": "{who} закончил беседу", "en": "{who} finished the conversation"},
    "who": {"uz": "Nomzod", "ru": "Кандидат", "en": "Candidate"},
    "job": {"uz": "Vakansiya", "ru": "Вакансия", "en": "Vacancy"},
    "score": {"uz": "AI baho (faqat maslahat)", "ru": "Оценка AI (только подсказка)", "en": "AI score (a hint only)"},
    "age": {"uz": "Yosh", "ru": "Возраст", "en": "How old"},
    "city": {"uz": "Hudud", "ru": "Район", "en": "Area"},
    "lives": {"uz": "Yashaydi", "ru": "Живёт", "en": "Lives in"},
    "prefers": {"uz": "afzal koʻradi", "ru": "предпочитает", "en": "prefers"},
    "prefers.ONLINE": {"uz": "onlayn", "ru": "онлайн", "en": "online"},
    "prefers.OFFICE": {"uz": "ofisga kelish", "ru": "прийти в офис", "en": "the office"},
    "lang": {"uz": "Suhbat tili", "ru": "Язык беседы", "en": "Language"},
    "lang.uz": {"uz": "oʻzbek", "ru": "узбекский", "en": "Uzbek"},
    "lang.ru": {"uz": "rus", "ru": "русский", "en": "Russian"},
    "answers": {"uz": "Javoblari", "ru": "Ответы", "en": "Answers"},
    "from": {"uz": "Qayerdan", "ru": "Откуда", "en": "Came from"},
    "from.BOT": {"uz": "nomzodlar boti", "ru": "бот для кандидатов", "en": "the candidate bot"},
    "from.TELEGRAM": {"uz": "Telegram (rekruter akkaunti)", "ru": "Telegram (аккаунт рекрутера)", "en": "Telegram (the recruiter account)"},
    "from.HH": {"uz": "hh.uz", "ru": "hh.uz", "en": "hh.uz"},
    "from.MANUAL": {"uz": "HR qoʻshgan", "ru": "добавил HR", "en": "added by HR"},
    "card": {"uz": "Kartochka", "ru": "Карточка", "en": "Card"},
    # the owner 04.12: three buttons under the summary — online, the office, a polite no
    "b.invite": {"uz": "Ofisga chaqirish", "ru": "Позвать в офис", "en": "Invite to the office"},
    "b.reject": {"uz": "Muloyim rad etish", "ru": "Вежливо отказать", "en": "Politely decline"},
    "b.back": {"uz": "Orqaga", "ru": "Назад", "en": "Back"},
    "b.cancel": {"uz": "Bekor qilish", "ru": "Отмена", "en": "Cancel"},
    "b.send": {"uz": "Yuborish", "ru": "Отправить", "en": "Send"},
    "b.open": {"uz": "Ochish", "ru": "Открыть", "en": "Open"},
    "office": {"uz": "{who}: qaysi filialga chaqiramiz?", "ru": "{who}: в какой филиал позвать?",
               "en": "{who}: which branch?"},
    "office.none": {"uz": "Lokatsiyasi bor filial yoʻq. Kabinetda Davomat → Lokatsiyalar boʻlimida filialga joy qoʻshing.",
                    "ru": "Нет филиала с локацией. Добавьте место филиалу в кабинете: Посещаемость → Локации.",
                    "en": "No branch has a location. Add one in the cabinet: Attendance → Locations."},
    "host": {"uz": "{who}, {office}: kim kutib oladi?", "ru": "{who}, {office}: кто встретит?",
             "en": "{who}, {office}: who meets them?"},
    "host.others": {"uz": "Bu filialda xodim yoʻq — HR va rahbarlar roʻyxati:",
                    "ru": "В этом филиале нет сотрудников — список HR и руководителей:",
                    "en": "Nobody works at this branch — HR and the managers:"},
    "host.default": {"uz": "Vakansiya boʻyicha kutib oluvchi: {host} (✓ belgili tugma).",
                     "ru": "По вакансии встречает: {host} (кнопка с ✓).",
                     "en": "The vacancy's interviewer: {host} (the ✓ button)."},
    "host.none": {"uz": "Kutib oladigan odam topilmadi: kabinetda xodimni filialga biriktiring.",
                  "ru": "Некому встретить: привяжите сотрудника к филиалу в кабинете.",
                  "en": "Nobody to meet them: put an employee on this branch in the cabinet."},
    "day": {"uz": "{who}: qaysi kuni?", "ru": "{who}: в какой день?", "en": "{who}: which day?"},
    "time": {"uz": "{who}, {day}: soat nechada?", "ru": "{who}, {day}: во сколько?", "en": "{who}, {day}: what time?"},
    "today": {"uz": "Bugun", "ru": "Сегодня", "en": "Today"},
    "tomorrow": {"uz": "Ertaga", "ru": "Завтра", "en": "Tomorrow"},
    "after": {"uz": "Indinga", "ru": "Послезавтра", "en": "In two days"},
    "confirm": {"uz": "Nomzodga yuborilsinmi?\n\n{who}\nFilial: {office}\nManzil: {address}\nKutib oladi: {host}\nVaqt: {day}, soat {time}",
                "ru": "Отправить кандидату?\n\n{who}\nФилиал: {office}\nАдрес: {address}\nВстретит: {host}\nВремя: {day}, в {time}",
                "en": "Send it to the candidate?\n\n{who}\nBranch: {office}\nAddress: {address}\nMeets them: {host}\nTime: {day}, {time}"},
    "sending": {"uz": "Yuborilyapti: {who} — {office}, {day}, soat {time}. Yetib borgach shu yerga yozaman.",
                "ru": "Отправляю: {who} — {office}, {day}, в {time}. Когда дойдёт, напишу сюда.",
                "en": "Sending: {who} — {office}, {day}, {time}. I will write here once it arrives."},
    "sent": {"uz": "{who}ga taklif yetib bordi: {office}, {day}, soat {time}.",
             "ru": "Кандидат {who} получил приглашение: {office}, {day}, в {time}.",
             "en": "{who} got the invitation: {office}, {day}, {time}."},
    "failed": {"uz": "{who}ga taklif yetmadi (Telegram qabul qilmadi). Kabinetdan bogʻlaning.",
               "ru": "Приглашение для {who} не дошло (Telegram не принял). Свяжитесь через кабинет.",
               "en": "The invitation to {who} did not arrive (Telegram refused it). Reach them from the cabinet."},
    "reason": {"uz": "{who}: rad etish sababi?", "ru": "{who}: причина отказа?", "en": "{who}: the reason?"},
    "rejected": {"uz": "{who} rad etildi: {reason}. Rekruter unga muloyim qilib yozadi.",
                 "ru": "{who}: отказ ({reason}). Рекрутер вежливо напишет ему.",
                 "en": "{who} rejected: {reason}. The recruiter will tell them politely."},
    "cancelled": {"uz": "Bekor qilindi. Keyinroq /suhbat orqali qaytish mumkin.",
                  "ru": "Отменено. Вернуться можно через /suhbat.", "en": "Cancelled. /suhbat brings it back."},
    "taken": {"uz": "Bu nomzod bilan {name} shugʻullanyapti.", "ru": "Этим кандидатом уже занимается {name}.",
              "en": "{name} is handling this candidate."},
    "done.SENT": {"uz": "Bu nomzod suhbatga taklif qilingan.", "ru": "Этот кандидат уже приглашён.",
                  "en": "This candidate is invited already."},
    "done.SENDING": {"uz": "Taklif nomzodga yuborilyapti.", "ru": "Приглашение отправляется кандидату.",
                     "en": "The invitation is on its way."},
    "done.REJECTED": {"uz": "Bu nomzod rad etilgan.", "ru": "Этому кандидату отказано.", "en": "This candidate was rejected."},
    "done.CANCELLED": {"uz": "Bu nomzod boʻyicha qaror kabinetda qilingan.", "ru": "По кандидату уже решили в кабинете.",
                       "en": "This candidate was decided in the cabinet."},
    "done.FAILED": {"uz": "Nomzodga yetkazib boʻlmadi.", "ru": "Кандидату не удалось доставить.",
                    "en": "It could not reach the candidate."},
    "gone": {"uz": "Bu nomzod endi yoʻq.", "ru": "Этого кандидата больше нет.", "en": "This candidate is gone."},
    "decided": {"uz": "Bu nomzod boʻyicha qaror qilingan.", "ru": "По этому кандидату уже есть решение.",
                "en": "This candidate is decided already."},
    "no.rights": {"uz": "Nomzodlarni taklif qilish yoki rad etish huquqingiz yoʻq.",
                  "ru": "У вас нет права приглашать или отклонять кандидатов.",
                  "en": "You may not invite or reject candidates."},
    "private": {"uz": "Bu faqat bot bilan shaxsiy chatda.", "ru": "Только в личном чате с ботом.", "en": "Only in a private chat with the bot."},
    "past": {"uz": "Bu vaqt oʻtib ketdi, boshqasini tanlang.", "ru": "Это время уже прошло, выберите другое.",
             "en": "That time has passed: pick another."},
    "stale": {"uz": "Bu tugma eskirgan. /suhbat", "ru": "Эта кнопка устарела. /suhbat", "en": "That button is old. /suhbat"},
    "list": {"uz": "Suhbatga taklif kutayotgan nomzodlar:", "ru": "Кандидаты, ждущие приглашения:",
             "en": "Candidates waiting for an invitation:"},
    "list.none": {"uz": "Hozir taklif kutayotgan nomzod yoʻq.", "ru": "Сейчас никто не ждёт приглашения.",
                  "en": "Nobody is waiting for an invitation now."},
    "noname": {"uz": "Nomzod", "ru": "Кандидат", "en": "Candidate"},
    # the candidate asks for another day (kochirish.py, the owner 01.12): told to the HR person who sent it
    "move": {"uz": "{who} suhbat kunini oʻzgartirishni soʻrayapti.", "ru": "{who} просит перенести собеседование.",
             "en": "{who} asks to move the interview."},
    "move.was": {"uz": "Taklif qilingan: {when}", "ru": "Приглашали на: {when}", "en": "Invited for: {when}"},
    "move.said": {"uz": "Nomzod yozdi: «{words}»", "ru": "Кандидат написал: «{words}»", "en": "They wrote: «{words}»"},
    "move.no": {"uz": "{day} unga toʻgʻri kelmaydi.", "ru": "{day} ему не подходит.", "en": "{day} does not suit them."},
    "move.wish": {"uz": "Soʻragan kuni: {day}", "ru": "Просит: {day}", "en": "Asks for: {day}"},
    "move.wish.at": {"uz": "Soʻragan vaqti: {day}, soat {time}", "ru": "Просит: {day}, в {time}",
                     "en": "Asks for: {day}, {time}"},
    "move.notime": {"uz": "(vaqtini aytmadi)", "ru": "(время не назвал)", "en": "(no time said)"},
    "move.note": {"uz": "Nomzod soʻragan: {day}", "ru": "Кандидат просит: {day}", "en": "The candidate asks for: {day}"},
    "move.gone": {"uz": "Soʻralgan kun ({day}) endi tanlab boʻlmaydi — boshqa kunni tanlang.",
                  "ru": "Запрошенный день ({day}) уже не выбрать — выберите другой.",
                  "en": "The day asked for ({day}) cannot be picked any more: choose another."},
    # online, in Google Meet (meet.py; the owner 01.12)
    "b.online": {"uz": "Onlayn uchrashuvga chaqirish", "ru": "Позвать на онлайн-встречу", "en": "Invite to an online meeting"},
    "ohost": {"uz": "{who}, onlayn suhbat{via}: kim oʻtkazadi?", "ru": "{who}, онлайн{via}: кто проводит?",
              "en": "{who}, online{via}: who conducts it?"},
    "confirm.online": {"uz": "Nomzodga yuborilsinmi?\n\n{who}\nOnlayn: {via}\nOʻtkazadi: {host}\nVaqt: {day}, soat {time}",
                       "ru": "Отправить кандидату?\n\n{who}\nОнлайн: {via}\nПроводит: {host}\nВремя: {day}, в {time}",
                       "en": "Send it to the candidate?\n\n{who}\nOnline: {via}\nConducts it: {host}\nTime: {day}, {time}"},
    "online.demo": {"uz": "Diqqat: Google Meet ulanmagan — havola DEMO, haqiqiy xona emas. Ulash: kabinet → Ulanishlar → "
                          "Google Meet.",
                    "ru": "Внимание: Google Meet не подключён — ссылка ДЕМО, настоящей комнаты нет. Подключить: кабинет → "
                          "Подключения → Google Meet.",
                    "en": "Note: Google Meet is not connected — the link is a DEMO, no real room. Connect it: Connections → "
                          "Google Meet."},
    "online.where": {"uz": "onlayn{via}", "ru": "онлайн{via}", "en": "online{via}"},
    "link.word": {"uz": "Havola", "ru": "Ссылка", "en": "Link"},
    "meet.failed": {"uz": "Google Meet xonasi ochilmadi ({error}). Qayta «Yuborish»ni bosing yoki ofisga chaqiring.",
                    "ru": "Комната Google Meet не создалась ({error}). Нажмите «Отправить» ещё раз или позовите в офис.",
                    "en": "The Google Meet room was not made ({error}). Press «Send» again or invite them to a branch."},
    "link": {"uz": "Havola", "ru": "Ссылка", "en": "Link"},
    "host.meet": {"uz": "Siz onlayn suhbat oʻtkazasiz: {who} ({job}), {day}, soat {time}.\n{via}: {link}",
                  "ru": "Вы проводите онлайн-собеседование: {who} ({job}), {day}, в {time}.\n{via}: {link}",
                  "en": "You conduct an online interview: {who} ({job}), {day}, {time}.\n{via}: {link}"},
    "b.move.as": {"uz": "Nomzod aytgan vaqtga qoʻyish", "ru": "Поставить на его время", "en": "Use the time they asked"},
    "b.move.other": {"uz": "Boshqa kun tanlash", "ru": "Выбрать другой день", "en": "Choose another day"},
    "b.move.online": {"uz": "Onlayn oʻtkazish", "ru": "Провести онлайн", "en": "Hold it online"},
    "done.MOVE": {"uz": "Nomzod boshqa kun soʻrayapti.", "ru": "Кандидат просит другой день.",
                  "en": "The candidate asks for another day."},
}

# what the candidate gets (their language: uz or ru)
TO = {
    "intro": {"uz": "{hi}sizni suhbatga taklif qilamiz.\n\nSana: {day}, soat {time}\nManzil: {office}{address}\n"
                    "Sizni {host} kutib oladi.\n\nVaqt toʻgʻri kelmasa, shu yerga yozing.",
              "ru": "{hi}приглашаем вас на собеседование.\n\nДата: {day}, в {time}\nАдрес: {office}{address}\n"
                    "Вас встретит {host}.\n\nЕсли время не подходит, напишите сюда."},
    "intro.nohost": {"uz": "{hi}sizni suhbatga taklif qilamiz.\n\nSana: {day}, soat {time}\nManzil: {office}{address}\n\n"
                           "Vaqt toʻgʻri kelmasa, shu yerga yozing.",
                     "ru": "{hi}приглашаем вас на собеседование.\n\nДата: {day}, в {time}\nАдрес: {office}{address}\n\n"
                           "Если время не подходит, напишите сюда."},
    "intro.online": {"uz": "{hi}sizni onlayn suhbatga taklif qilamiz{via}.\n\nSana: {day}, soat {time}\n"
                           "Havola: {link}\n{host_line}\nVaqt toʻgʻri kelmasa, shu yerga yozing.",
                     "ru": "{hi}приглашаем вас на онлайн-собеседование{via}.\n\nДата: {day}, в {time}\n"
                           "Ссылка: {link}\n{host_line}\nЕсли время не подходит, напишите сюда."},
    "online.host": {"uz": "Suhbatni {host} oʻtkazadi.\n", "ru": "Собеседование проводит {host}.\n"},
    "online.photo": {"uz": "Suhbatni shu odam oʻtkazadi: {host}", "ru": "Собеседование проводит: {host}"},
    "way": {"uz": "Qanday yetib kelish:\n{text}", "ru": "Как добраться:\n{text}"},
    "moved": {"uz": "Suhbat vaqti oʻzgardi.", "ru": "Время собеседования изменилось."},
    "image": {"uz": "Yoʻl koʻrsatma", "ru": "Схема проезда"},
    "video": {"uz": "Video: ofisgacha yoʻl", "ru": "Видео: как пройти к офису"},
    "host": {"uz": "Sizni shu odam kutib oladi: {host}", "ru": "Вас встретит: {host}"},
}


def hr(key: str, lang: str, **kw: Any) -> str:
    row = HR[key]
    text = row.get(lang) or row["uz"]
    return text.format(**kw) if kw else text


def to(key: str, lang: str, **kw: Any) -> str:
    row = TO[key]
    text = row.get(lang if lang in ("uz", "ru") else "uz") or row["uz"]
    return text.format(**kw) if kw else text


def lang_of(person: Optional[Dict[str, Any]], default: str = "uz") -> str:
    lang = str((person or {}).get("language") or default or "uz")
    return lang if lang in ("uz", "ru", "en") else "uz"


# ------------------------------------------------------------------ the end of the conversation

def queue(candidate: Candidate) -> Optional[InterviewInvite]:
    """The conversation is over (bot._finish): HR is to be told, once. Nothing for a candidate already decided, with no
    vacancy, or with an invitation already open."""
    if candidate.job_id is None:
        return None
    card = CandidateCard.objects.filter(candidate=candidate).first()
    if card is None or card.decision:
        return None
    found = InterviewInvite.objects.filter(candidate=candidate, status__in=OPEN_INVITE).first()
    if found is not None:
        return found
    with transaction.atomic():
        invite = InterviewInvite.objects.create(candidate=candidate)
        records.event("invite.queued", candidate=candidate, detail=f"invite {invite.id}")
        to_screening(Candidate.objects.select_related("job", "stage").get(id=candidate.id))
    return invite


def ask_move(candidate_id: int, day: date, at: Optional[time], note: str) -> InterviewInvite:
    """The candidate asks for another day (kochirish.py): the open invitation (not on its way) waits as MOVE with that
    day; after one was sent, a new row does, with the branch, host and format of the sent one and the HR person who
    sent it (they are told first). HR's choice then goes out as a new invitation, marked «the time changed»."""
    note = clean(note, 300)
    with transaction.atomic():
        row = (InterviewInvite.objects.select_for_update(of=("self",))
               .filter(candidate_id=candidate_id, status__in=OPEN_INVITE).first())
        if row is not None and row.status == InviteStatus.SENDING:
            return row
        if row is None:
            last = sent_last(candidate_id)
            row = InterviewInvite(candidate_id=candidate_id)
            if last is not None:
                row.mode, row.office, row.host = last.mode, last.office, last.host
                row.by_telegram_id, row.by_name = last.by_telegram_id, last.by_name
        row.status, row.step, row.page, row.tries, row.told_at = InviteStatus.MOVE, "", 0, 0, None
        row.wish_day, row.wish_at, row.wish_note = day, at, note
        row.save()
        cand = Candidate.objects.get(id=candidate_id)
        records.event("invite.move_asked", candidate=cand,
                      detail=f"{day.isoformat()}" + (f" {at.strftime('%H:%M')}" if at else ""))
    return row


# ------------------------------------------------------------------ who may (code, never the words)

def rights(person: Optional[Dict[str, Any]], telegram_id: Any, private: bool = True):
    """The recruiting rights of the person pressing (agents/full.py: the owner, HR's approvers, an HR web account with
    the recruitment permission): an Access that may decide (hr.recruitment.edit), else None."""
    from ...agents import full
    if person is None or telegram_id is None:
        return None
    asker = {**person, "telegram_id": telegram_id, "in_group": not private}
    acc = full.access(asker, "recruitment")
    if isinstance(acc, dict) or not acc.may_decide():
        return None
    return acc


def recipients(api: Any) -> List[Tuple[int, Dict[str, Any]]]:
    """Everyone who may decide on candidates and can be reached privately in the HR bot: the people of company.yaml and
    the staff list's bound accounts, each checked by `rights` and the bot's own rule (CompanyAPI.may_use)."""
    from hrapp.apps.staff.models import Employee
    ids: List[int] = []
    for p in api.people() or []:
        key = str(p.get("telegram_id") or "").strip()
        if key.isdigit():
            ids.append(int(key))
    ids += [int(t) for t in Employee.objects.filter(status="active", telegram_id__isnull=False)
            .values_list("telegram_id", flat=True)]
    out: List[Tuple[int, Dict[str, Any]]] = []
    for tid in dict.fromkeys(ids):
        person = api.person_on(FRONT, tid)
        if person is None or not api.may_use(FRONT, person):
            continue
        if rights(person, tid) is not None:
            out.append((tid, person))
    return out


# ------------------------------------------------------------------ the summary for HR

def _name(c: Candidate, lang: str) -> str:
    return clean(c.full_name, 80) or hr("noname", lang)


def link(candidate_id: int, base: str) -> str:
    """The candidate's page in HR's cabinet (frontend-hr: /hr/recruitment/card/<id>)."""
    return f"{str(base or '').rstrip('/')}/hr/recruitment/card/{int(candidate_id)}"


def summary(invite: InterviewInvite, lang: str, base: str = "") -> str:
    """Short, as a colleague would say it (the owner, 04.12): who and for which vacancy, the experience — in all, the
    official and the informal apart —, where they worked and whether at a competitor (tajriba.py: read and checked by
    code), the score and the recruiter's view as before, where they live, the card's link. Never a phone, a Telegram
    account or an e-mail; the answers themselves are on the card."""
    from . import tajriba
    c = invite.candidate
    card = getattr(c, "card", None)
    job = c.job
    branch = (job.office_ref.name if job is not None and job.office_ref_id else (job.office if job is not None else "")) or ""
    lines = [hr("new.who", lang, who=_name(c, lang))]
    if job is not None:
        lines.append(f"{hr('job', lang)}: {clean(job.title, 120)}" + (f" ({clean(branch, 80)})" if branch else ""))
    lines += tajriba.lines(tajriba.of(c), lang)
    if card is not None:
        if card.score is not None:
            lines.append(f"{hr('score', lang)}: {card.score}/100")
        lines += opinion.lines(card.opinion, lang)              # the recruiter's own view (opinion.py)
        lines += meet_review.lines(card.meet_opinion, lang)     # the online interview's review (meet_review.py)
        if card.home_area or card.prefers:
            bits = [f"{hr('lives', lang)}: {clean(card.home_area, 80) or '—'}"]
            if card.prefers in ("ONLINE", "OFFICE"):
                bits.append(f"{hr('prefers', lang)}: {hr('prefers.' + card.prefers, lang)}")
            lines += ["", ", ".join(bits)]
    lines.append(f"{hr('card', lang)}: {link(c.id, base)}")
    return "\n".join(lines)[:3800]


def own_link() -> str:
    """The company's own online-meeting link (RecruitingSettings.meet_link), or "" (then a Google Meet room is made)."""
    try:
        return str(records.settings().meet_link or "").strip()
    except Exception:  # noqa: BLE001
        return ""


def platform(link: str) -> str:
    """What the link opens, as people call it («Google Meet», «Zoom», «Telegram», «Teams»), or ""."""
    low = str(link or "").lower()
    for key, name in (("meet.google", "Google Meet"), ("zoom.us", "Zoom"), ("t.me", "Telegram"),
                      ("teams.microsoft", "Teams"), ("teams.live", "Teams")):
        if key in low:
            return name
    return ""


def meet_name(invite: Any = None) -> str:
    """What the online interview happens in, for the words around the link: the sent invitation's own link (a room made
    through `meetings` is Google Meet), else the company's link, else Google Meet (a room will be made); "" when the
    company's link is something unknown — then the texts say «onlayn» and «havola» only."""
    link = str(getattr(invite, "meet_link", "") or "")
    if link:
        return platform(link) or ("Google Meet" if getattr(invite, "meet_space", "") else "")
    own = own_link()
    return platform(own) if own else "Google Meet"


def _b(text: str, invite_id: int, op: str, value: Any = None) -> Dict[str, str]:
    arg = f"{invite_id}.{op}" + (f".{value}" if value is not None and value != "" else "")
    return {"text": text[:64], "command": COMMAND, "arg": arg}


def summary_buttons(invite: InterviewInvite, lang: str) -> List[List[Dict[str, str]]]:
    """«Onlayn uchrashuvga chaqirish» / «Ofisga chaqirish» / «Muloyim rad etish» (the owner, 04.12), one a row."""
    return [[_b(hr("b.online", lang), invite.id, "n")], [_b(hr("b.invite", lang), invite.id, "i")],
            [_b(hr("b.reject", lang), invite.id, "r")]]


def move_text(invite: InterviewInvite, lang: str, base: str = "") -> str:
    """For HR: who asks, when they were invited, what they wrote (trimmed) and the day (and time) they ask for."""
    c = invite.candidate
    last = sent_last(c.id)
    if last is None:                    # not invited yet: the whole summary, with the day they ask for under it
        wish = ""
        if invite.wish_day:
            day = nice_day(invite.wish_day, lang)
            wish = (hr("move.wish.at", lang, day=day, time=invite.wish_at.strftime("%H:%M")) if invite.wish_at
                    else f"{hr('move.wish', lang, day=day)} {hr('move.notime', lang)}")
        said = hr("move.said", lang, words=clean(invite.wish_note, 200)) if invite.wish_note else ""
        return "\n".join(x for x in (summary(invite, lang, base), "", wish, said) if x is not None)[:3800].rstrip()
    lines = [hr("move", lang, who=_name(c, lang))]
    if c.job is not None:
        lines.append(f"{hr('job', lang)}: {clean(c.job.title, 120)}")
    if last is not None and last.day and last.at:
        where = clean(last.office.name, 80) if last.office is not None else ""
        lines.append(hr("move.was", lang, when=f"{nice_day(last.day, lang)}, {last.at.strftime('%H:%M')}"
                                             + (f" ({where})" if where else "")))
    if invite.wish_note:
        lines.append(hr("move.said", lang, words=clean(invite.wish_note, 200)))
    if invite.wish_day:
        day = nice_day(invite.wish_day, lang)
        lines.append(hr("move.wish.at", lang, day=day, time=invite.wish_at.strftime("%H:%M")) if invite.wish_at
                     else f"{hr('move.wish', lang, day=day)} {hr('move.notime', lang)}")
    lines.append(f"{hr('card', lang)}: {link(c.id, base)}")
    return "\n".join(lines)[:3800]


def move_buttons(invite: InterviewInvite, lang: str) -> List[List[Dict[str, str]]]:
    rows = [[_b(hr("b.move.as", lang), invite.id, "m")], [_b(hr("b.move.other", lang), invite.id, "k")],
            [_b(hr("b.move.online", lang), invite.id, "n")]]
    if sent_last(invite.candidate_id) is None:                  # not invited yet: HR may still say no
        rows.append([_b(hr("b.reject", lang), invite.id, "r")])
    return rows


def tell_pending(tell: Callable[..., bool], api: Any, base: str = "", default_lang: str = "uz",
                 model: Any = None) -> int:
    """The minute job (hr-desk): every NEW invitation's summary to every HR person who may decide, privately in the HR
    bot; then what reached the candidate (or not) to the HR person who sent it. Returns how many messages went."""
    went = 0
    with transaction.atomic():
        fresh = list(InterviewInvite.objects.select_for_update(skip_locked=True, of=("self",)).filter(status=InviteStatus.NEW)
                     .select_related("candidate__job__office_ref", "candidate__card").order_by("id")[:10])
        if fresh:
            people = recipients(api)
            for invite in fresh:
                if _answering_place(invite):
                    continue                            # «where do you live?» is open: a few minutes for the answer
                if invite.candidate.card.decision if hasattr(invite.candidate, "card") else False:
                    invite.status = InviteStatus.CANCELLED
                    invite.save(update_fields=["status", "updated_at"])
                    continue
                if model is not None and hasattr(invite.candidate, "card"):
                    try:
                        opinion.form(invite.candidate.card, model, default_lang)
                    except Exception as exc:  # noqa: BLE001 — the summary goes without the view
                        records.event("opinion.error", candidate=invite.candidate, detail=type(exc).__name__)
                told = 0
                for tid, person in people:
                    lang = lang_of(person, default_lang)
                    if tell(tid, summary(invite, lang, base), summary_buttons(invite, lang)):
                        told += 1
                invite.tries += 1
                if told or invite.tries >= MAX_TRIES * 2:   # nobody reachable for ~10 min: the cabinet and /suhbat still have it
                    invite.status, invite.told_at = InviteStatus.TOLD, records.now()
                    invite.error = "" if told else "no HR person could be told in the bot"
                    invite.tries = 0
                    records.event("invite.told", candidate=invite.candidate, detail=f"{told} HR person(s)")
                    live.emit("hr", candidate=invite.candidate_id if told else None)
                invite.save(update_fields=["status", "told_at", "error", "tries", "updated_at"])
                went += told
    went += _tell_moves(tell, api, base, default_lang)
    with transaction.atomic():
        done = list(InterviewInvite.objects.select_for_update(skip_locked=True, of=("self",))
                    .filter(status__in=[InviteStatus.SENT, InviteStatus.FAILED], reported_at__isnull=True,
                            by_telegram_id__isnull=False)
                    .select_related("candidate", "office").order_by("id")[:20])
        for invite in done:
            person = api.person_on(FRONT, invite.by_telegram_id)
            lang = lang_of(person, default_lang)
            key = "sent" if invite.status == InviteStatus.SENT else "failed"
            text = hr(key, lang, **_facts(invite, lang))
            online = invite.mode == Format.ONLINE and invite.status == InviteStatus.SENT and invite.meet_link
            if online:
                text += f"\n{hr('link', lang)}: {invite.meet_link}"
                if invite.meet_demo:
                    text += "\n\n" + hr("online.demo", lang)
            if tell(invite.by_telegram_id, text, None) or invite.tries >= MAX_TRIES:
                invite.reported_at = records.now()
                went += 1
                if online:
                    went += _tell_host(tell, api, invite, default_lang)
            else:
                invite.tries += 1
            invite.save(update_fields=["reported_at", "tries", "updated_at"])
    return went


PLACE_WAIT = timedelta(minutes=10)


def _answering_place(invite: InterviewInvite) -> bool:
    from ..yollash_models import BotChat
    if invite.created_at is None or records.now() - invite.created_at > PLACE_WAIT:
        return False
    return BotChat.objects.filter(candidate_id=invite.candidate_id, data__place__in=["ask", "format"]).exists()


def _tell_host(tell: Callable[..., bool], api: Any, invite: InterviewInvite, default_lang: str) -> int:
    """The person who conducts an online interview gets its link privately in the HR bot (when they use it)."""
    host = invite.host
    staff = getattr(host, "employee", None) if host is not None else None
    tid = getattr(staff, "telegram_id", None)
    if not tid or int(tid) == int(invite.by_telegram_id or 0):
        return 0
    person = api.person_on(FRONT, tid)
    lang = lang_of(person, getattr(staff, "language", "") or default_lang)
    job = invite.candidate.job
    text = hr("host.meet", lang, who=_name(invite.candidate, lang), job=clean(job.title, 80) if job else "—",
              day=nice_day(invite.day, lang), time=invite.at.strftime("%H:%M"), link=invite.meet_link,
              via=meet_name(invite) or hr("link.word", lang))
    if invite.meet_demo:
        text += "\n\n" + hr("online.demo", lang)
    return 1 if tell(int(tid), text, None) else 0


def _tell_moves(tell: Callable[..., bool], api: Any, base: str, default_lang: str) -> int:
    """A candidate asked for another day (MOVE, not told yet): the HR person who sent the invitation, when they still
    may decide; else everyone who may — with «Nomzod aytgan vaqtga qoʻyish», «Boshqa kun tanlash», «Onlayn oʻtkazish»."""
    went = 0
    with transaction.atomic():
        rows = list(InterviewInvite.objects.select_for_update(skip_locked=True, of=("self",))
                    .filter(status=InviteStatus.MOVE, told_at__isnull=True)
                    .select_related("candidate__job", "candidate__card").order_by("id")[:10])
        if not rows:
            return 0
        everyone = recipients(api)
        for invite in rows:
            card = getattr(invite.candidate, "card", None)
            if card is not None and card.decision:
                invite.status = InviteStatus.CANCELLED
                invite.save(update_fields=["status", "updated_at"])
                continue
            people = [(t, p) for t, p in everyone if t == invite.by_telegram_id] or everyone
            told = 0
            for tid, person in people:
                lang = lang_of(person, default_lang)
                if tell(tid, move_text(invite, lang, base), move_buttons(invite, lang)):
                    told += 1
            invite.tries += 1
            if told or invite.tries >= MAX_TRIES * 2:
                invite.told_at, invite.tries = records.now(), 0
                invite.error = "" if told else "no HR person could be told in the bot"
                records.event("invite.move_told", candidate=invite.candidate, detail=f"{told} HR person(s)")
            invite.save(update_fields=["told_at", "tries", "error", "updated_at"])
            went += told
    return went


# ------------------------------------------------------------------ the dates and the slots

def nice_day(day: date, lang: str) -> str:
    lang = lang if lang in MONTHS else "uz"
    if lang == "uz":
        return f"{day.day}-{MONTHS['uz'][day.month - 1]}, {WEEKDAYS['uz'][day.weekday()]}"
    if lang == "ru":
        return f"{day.day} {MONTHS['ru'][day.month - 1]}, {WEEKDAYS['ru'][day.weekday()]}"
    return f"{WEEKDAYS['en'][day.weekday()]}, {MONTHS['en'][day.month - 1]} {day.day}"


SHORT = {"uz": ("bugun", "ertaga", "indinga"), "ru": ("сегодня", "завтра", "послезавтра"),
         "en": ("today", "tomorrow", "the day after tomorrow")}


def short_day(day: date, lang: str, now: Optional[datetime] = None) -> str:
    """A day as a person says it: «ertaga», «indinga», else «4-dekabr» / «4 декабря» / «December 4»."""
    lang = lang if lang in SHORT else "uz"
    gap = (day - (now or _now()).date()).days
    if 0 <= gap <= 2:
        return SHORT[lang][gap]
    if lang == "uz":
        return f"{day.day}-{MONTHS['uz'][day.month - 1]}"
    if lang == "ru":
        return f"{day.day} {MONTHS['ru'][day.month - 1]}"
    return f"{MONTHS['en'][day.month - 1]} {day.day}"


def when_words(day: date, at: time, lang: str) -> str:
    """«3-dekabr soat 11:30» / «3 декабря в 11:30» (the candidate's own words about their invitation)."""
    hhmm = at.strftime("%H:%M")
    if lang == "ru":
        return f"{short_day(day, 'ru')} в {hhmm}"
    return f"{short_day(day, 'uz')} soat {hhmm}"


def _now() -> datetime:
    from hrapp.runtime.clock import company_now
    return company_now()


def slots(day: date, now: Optional[datetime] = None) -> List[time]:
    now = now or _now()
    out, at = [], datetime.combine(day, FIRST_SLOT)
    while at.time() <= LAST_SLOT:
        if at >= now + NOT_BEFORE:
            out.append(at.time())
        at += timedelta(minutes=STEP_MINUTES)
    return out


def days(now: Optional[datetime] = None) -> List[date]:
    now = now or _now()
    first = now.date() if slots(now.date(), now) else now.date() + timedelta(days=1)
    return [first + timedelta(days=i) for i in range(DAYS)]


def day_label(day: date, lang: str, now: Optional[datetime] = None) -> str:
    today = (now or _now()).date()
    gap = (day - today).days
    if gap == 0:
        return hr("today", lang)
    if gap == 1:
        return hr("tomorrow", lang)
    if gap == 2:
        return hr("after", lang)
    short = SHORT_DAYS.get(lang, SHORT_DAYS["uz"])[day.weekday()]
    return f"{short} {day.day:02d}.{day.month:02d}"


# ------------------------------------------------------------------ the branches and the people

def offices() -> List[Any]:
    """The branches a candidate can be sent to: those with a check-in location that has a position on the map."""
    from hrapp.apps.hr.core.models import Office
    from hrapp.apps.hr.attendance.models import AttendanceLocation
    with_place = set(AttendanceLocation.objects.filter(deleted_at__isnull=True, latitude__isnull=False,
                                                       longitude__isnull=False, office__isnull=False)
                     .values_list("office_id", flat=True))
    return [o for o in Office.objects.filter(id__in=with_place).order_by("name")]


def place_of(office: Any) -> Optional[Any]:
    """The branch's check-in location with a position (the first live one)."""
    from hrapp.apps.hr.attendance.models import AttendanceLocation
    return (AttendanceLocation.objects.filter(office=office, deleted_at__isnull=True, latitude__isnull=False,
                                              longitude__isnull=False).order_by("id").first())


LIVE = ("ACTIVE", "PROBATION", "ONBOARDING", "ON_LEAVE")


def default_host(job: Any) -> Optional[Any]:
    """Who meets a vacancy's candidates unless HR picks someone else (01.12): the first of its hiring team (Job.hiring_team,
    in the order people were added) who still works here; None when the team is empty — then nobody is preselected.
    The hiring team is made of employee records (EmployeeProfile): an HR person meets candidates once their web account
    has one (the same record `hosts`' fallback reads), whichever branch they sit in."""
    from hrapp.apps.hr.core.models import EmployeeProfile
    if job is None:
        return None
    link = (job.team_links.filter(employee__status__in=LIVE).select_related("employee").order_by("id").first()
            if getattr(job, "pk", None) else None)
    return link.employee if link is not None else None


def hosts(office: Any, job: Any = None) -> Tuple[List[Any], bool]:
    """Who can meet the candidate: the branch's own staff; nobody there → the people with the recruiting right on the
    web, the department heads and the managers (True: that fallback). With the vacancy (`job`) its default host
    (`default_host`: the first of its hiring team) comes first wherever the meeting is, so HR finds them preselected."""
    lead = default_host(job)
    people, others = _hosts(office)
    if lead is None:
        return people, others
    return [lead] + [p for p in people if p.id != lead.id], others


def online_hosts(job: Any) -> List[Any]:
    """Who can conduct an online interview: the vacancy's default host, the staff of its branch, then the people with
    the recruiting right, the department heads and the managers."""
    lead = default_host(job)
    office = job.office_ref if job is not None and getattr(job, "office_ref_id", None) else None
    here = _hosts(office)[0] if office is not None else []
    out: List[Any] = []
    for p in ([lead] if lead is not None else []) + here + _deciders():
        if p.id not in {q.id for q in out}:
            out.append(p)
    return out


def _hosts(office: Any) -> Tuple[List[Any], bool]:
    from hrapp.apps.hr.core.models import EmployeeProfile
    here = list(EmployeeProfile.objects.filter(office=office, status__in=LIVE).order_by("first_name", "last_name"))
    if here:
        return here, False
    return _deciders(), True


def _deciders() -> List[Any]:
    from hrapp.apps.accounts.permissions import allows
    from hrapp.apps.hr.core.models import Department, EmployeeProfile
    ids = set(Department.objects.filter(head__isnull=False).values_list("head_id", flat=True))
    ids |= set(EmployeeProfile.objects.filter(reports__isnull=False).values_list("id", flat=True))
    for p in EmployeeProfile.objects.filter(web_user__isnull=False, status__in=LIVE).select_related("web_user"):
        try:
            if p.web_user.status == "active" and allows(p.web_user.principal().permissions, "hr.recruitment.edit"):
                ids.add(p.id)
        except Exception:  # noqa: BLE001 — an account that cannot say: not listed
            continue
    return list(EmployeeProfile.objects.filter(id__in=ids, status__in=LIVE).order_by("first_name", "last_name"))


def _paged(rows: Sequence[Any], page: int) -> Tuple[List[Any], int, int]:
    pages = max(1, -(-len(rows) // PAGE))
    page = min(max(0, page), pages - 1)
    return list(rows[page * PAGE:(page + 1) * PAGE]), page, pages


def _nav(invite_id: int, op: str, page: int, pages: int) -> List[Dict[str, str]]:
    if pages <= 1:
        return []
    row = []
    if page > 0:
        row.append(_b("‹", invite_id, op, page - 1))
    row.append(_b(f"{page + 1}/{pages}", invite_id, op, page))
    if page < pages - 1:
        row.append(_b("›", invite_id, op, page + 1))
    return row


def _pairs(buttons: List[Dict[str, str]], width: int = 2) -> List[List[Dict[str, str]]]:
    return [buttons[i:i + width] for i in range(0, len(buttons), width)]


# ------------------------------------------------------------------ the screens

def _facts(invite: InterviewInvite, lang: str) -> Dict[str, str]:
    office = invite.office
    place = place_of(office) if office is not None else None
    host = invite.host
    if invite.mode == Format.ONLINE:
        name = meet_name(invite)
        return {"who": _name(invite.candidate, lang), "office": hr("online.where", lang, via=f" ({name})" if name else ""),
                "address": "—",
                "host": clean(host.full_name, 80) if host else "—",
                "day": nice_day(invite.day, lang) if invite.day else "",
                "time": invite.at.strftime("%H:%M") if invite.at else ""}
    return {"who": _name(invite.candidate, lang), "office": clean(office.name, 80) if office else "",
            "address": clean((office.address if office else "") or (place.address if place else ""), 200) or "—",
            "host": clean(host.full_name, 80) if host else "—",
            "day": nice_day(invite.day, lang) if invite.day else "", "time": invite.at.strftime("%H:%M") if invite.at else ""}


def _screen(invite: InterviewInvite, lang: str) -> Dict[str, Any]:
    """The step the invitation is on, as one message with its buttons (it replaces the pressed one)."""
    who = _name(invite.candidate, lang)
    back, cancel = _b(hr("b.back", lang), invite.id, "b"), _b(hr("b.cancel", lang), invite.id, "x")
    if invite.step == "OFFICE":
        rows = offices()
        job = invite.candidate.job
        if job is not None and job.office_ref_id:            # the vacancy's own branch first
            rows.sort(key=lambda o: 0 if o.id == job.office_ref_id else 1)
        if not rows:
            return {"text": hr("office.none", lang), "buttons": [[cancel]]}
        shown, page, pages = _paged(rows, invite.page)
        buttons = _pairs([_b(clean(o.name, 40), invite.id, "o", o.id) for o in shown])
        nav = _nav(invite.id, "op", page, pages)
        return {"text": hr("office", lang, who=who), "buttons": buttons + ([nav] if nav else []) + [[cancel]]}
    if invite.step == "HOST":
        lead = default_host(invite.candidate.job)
        people, others = hosts(invite.office, invite.candidate.job)
        if not people:
            return {"text": hr("host.none", lang), "buttons": [[back, cancel]]}
        shown, page, pages = _paged(people, invite.page)
        buttons = _pairs([_b(("✓ " if lead is not None and p.id == lead.id else "") + clean(p.full_name, 40), invite.id, "h", p.id)
                          for p in shown])
        nav = _nav(invite.id, "hp", page, pages)
        text = hr("host", lang, who=who, office=clean(invite.office.name, 80))
        if lead is not None:
            text += "\n" + hr("host.default", lang, host=clean(lead.full_name, 80))
        if others:
            text += "\n" + hr("host.others", lang)
        return {"text": text, "buttons": buttons + ([nav] if nav else []) + [[back, cancel]]}
    if invite.step == "OHOST":
        lead = default_host(invite.candidate.job)
        people = online_hosts(invite.candidate.job)
        if not people:
            return {"text": hr("host.none", lang), "buttons": [[cancel]]}
        shown, page, pages = _paged(people, invite.page)
        buttons = _pairs([_b(("✓ " if lead is not None and p.id == lead.id else "") + clean(p.full_name, 40), invite.id,
                             "h", p.id) for p in shown])
        nav = _nav(invite.id, "hp", page, pages)
        name = meet_name(invite)
        text = hr("ohost", lang, who=who, via=f" ({name})" if name else "")
        if lead is not None:
            text += "\n" + hr("host.default", lang, host=clean(lead.full_name, 80))
        return {"text": text + _wish_line(invite, lang), "buttons": buttons + ([nav] if nav else []) + [[cancel]]}
    if invite.step == "DAY":
        now = _now()
        buttons = _pairs([_b(("✓ " if d == invite.wish_day else "") + day_label(d, lang, now), invite.id, "d",
                             d.strftime("%Y%m%d")) for d in days(now)], 3)
        return {"text": hr("day", lang, who=who) + _wish_line(invite, lang), "buttons": buttons + [[back, cancel]]}
    if invite.step == "TIME":
        free = slots(invite.day) if invite.day else []
        mark = invite.wish_at if invite.day == invite.wish_day else None
        buttons = _pairs([_b(("✓ " if s == mark else "") + s.strftime("%H:%M"), invite.id, "t", s.strftime("%H%M"))
                          for s in free], 4)
        return {"text": hr("time", lang, who=who, day=nice_day(invite.day, lang)) + _wish_line(invite, lang),
                "buttons": buttons + [[back, cancel]]}
    if invite.step == "CONFIRM" and invite.mode == Format.ONLINE:
        own = own_link()
        text = hr("confirm.online", lang, **_facts(invite, lang), via=meet_name(invite) or hr("link.word", lang))
        if own:
            text += f"\n{hr('link', lang)}: {own}"
        elif invite.day and invite.at:
            seen = meet.preview(invite.day, invite.at, _meet_title(invite))
            if seen.get("error"):
                text += "\n\n" + hr("meet.failed", lang, error=clean(str(seen["error"]), 120))
            elif seen.get("preview"):
                text += "\n\n" + clean(str(seen["preview"]), 400)
        return {"text": text, "buttons": [[_b(hr("b.send", lang), invite.id, "ok")], [back, cancel]]}
    if invite.step == "CONFIRM":
        return {"text": hr("confirm", lang, **_facts(invite, lang)),
                "buttons": [[_b(hr("b.send", lang), invite.id, "ok")], [back, cancel]]}
    if invite.step == "REASON":
        buttons = [[_b(words.get(lang) or words["uz"], invite.id, "rr", i)] for i, (_, words) in enumerate(REASONS)]
        return {"text": hr("reason", lang, who=who), "buttons": buttons + [[cancel]]}
    return {"text": summary(invite, lang), "buttons": summary_buttons(invite, lang)}


BACK = {"HOST": "OFFICE", "DAY": "HOST", "TIME": "DAY", "CONFIRM": "TIME"}


def _meet_title(invite: InterviewInvite) -> str:
    """The room's name in Google: the vacancy only, never the candidate's name or contacts."""
    job = invite.candidate.job
    return ("Suhbat: " + clean(job.title, 80)) if job is not None else "Suhbat"


def _wish_line(invite: InterviewInvite, lang: str) -> str:
    """Under the day and time screens: what the candidate asked for (the ✓ buttons)."""
    if not invite.wish_day:
        return ""
    day = nice_day(invite.wish_day, lang) + (f", {invite.wish_at.strftime('%H:%M')}" if invite.wish_at else "")
    return "\n" + hr("move.note", lang, day=day)


def _place_ready(invite: InterviewInvite) -> bool:
    """Where and who are chosen: a branch and a host (at a branch), a host (online)."""
    if invite.mode == Format.ONLINE:
        return invite.host is not None
    return invite.office is not None and invite.host is not None


def _first_step(invite: InterviewInvite) -> str:
    return "OHOST" if invite.mode == Format.ONLINE else "OFFICE"


def _after_host(invite: InterviewInvite) -> str:
    """After who meets them: the day — unless the day is chosen already (the candidate's, «Nomzod aytgan vaqtga
    qoʻyish»): then its time, or the confirmation when that time is free too."""
    if invite.day and invite.day in days():
        return "CONFIRM" if invite.at and invite.at in slots(invite.day) else "TIME"
    invite.day, invite.at = None, None
    return "DAY"


def _to_wish(invite: InterviewInvite, lang: str) -> Dict[str, Any]:
    """«Nomzod aytgan vaqtga qoʻyish»: the day they asked (and its time when they said one and it is free); where and
    who first when not chosen yet. A day that cannot be picked any more: the day screen, said so."""
    if invite.wish_day is None or invite.wish_day not in days():
        invite.day, invite.at = None, None
        invite.step = "DAY" if _place_ready(invite) else _first_step(invite)
        invite.save(update_fields=["day", "at", "step", "page", "updated_at"])
        out = _screen(invite, lang)
        if invite.wish_day is None:
            return out
        return {**out, "text": hr("move.gone", lang, day=nice_day(invite.wish_day, lang)) + "\n\n" + out["text"]}
    invite.day = invite.wish_day
    invite.at = invite.wish_at if invite.wish_at and invite.wish_at in slots(invite.day) else None
    invite.step = _after_host(invite) if _place_ready(invite) else _first_step(invite)
    invite.save(update_fields=["day", "at", "step", "page", "updated_at"])
    return _screen(invite, lang)


def _reply(out: Dict[str, Any]) -> Dict[str, Any]:
    return {**out, "replace": True}


def _say(text: str) -> Dict[str, Any]:
    return {"text": text, "buttons": [], "replace": True}


def waiting(lang: str, telegram_id: int) -> Dict[str, Any]:
    """/suhbat typed: the candidates waiting for an invitation (and the one this person is choosing for)."""
    rows = list(InterviewInvite.objects.filter(Q(status=InviteStatus.TOLD) | Q(status=InviteStatus.NEW) |
                                               Q(status=InviteStatus.MOVE) |
                                               Q(status=InviteStatus.PICKING, by_telegram_id=telegram_id))
                .select_related("candidate__job").order_by("created_at")[:20])
    if not rows:
        return {"text": hr("list.none", lang), "buttons": []}
    buttons = [[_b(f"{_name(i.candidate, lang)} — {clean(i.candidate.job.title if i.candidate.job else '', 30)}"[:60],
                   i.id, "v")] for i in rows]
    return {"text": hr("list", lang), "buttons": buttons}


def press(ctx: Dict[str, Any], base: str = "", default_lang: str = "uz") -> Dict[str, Any]:
    """/suhbat [<invite>.<op>[.<value>]] from the HR bot (a button or typed): the step, checked and kept in the row."""
    person, tid = ctx.get("person"), ctx.get("telegram_id")
    lang = lang_of(person, ctx.get("lang") or default_lang)
    if ctx.get("chat_kind") != "private":
        return {"text": hr("private", lang), "buttons": []}
    acc = rights(person, tid)
    if acc is None:
        return {"text": hr("no.rights", lang), "buttons": []}
    tid = int(tid)
    arg = str(ctx.get("arg") or "").strip()
    if not arg:
        return waiting(lang, tid)
    m = ARG.match(arg)
    if not m:
        return _say(hr("stale", lang))
    invite_id, op, value = int(m.group(1)), m.group(2), m.group(3) or ""
    with transaction.atomic():
        invite = (InterviewInvite.objects.select_for_update(of=("self",)).select_related("candidate__job", "office", "host")
                  .filter(id=invite_id).first())
        if invite is None:
            return _say(hr("gone", lang))
        # every press in the log (the owner, 04.12): who pressed what, whatever comes of it — a press that comes again
        # changes nothing (the row's status decides; a sent invitation or a rejection never goes twice)
        records.event("invite.press", candidate=invite.candidate,
                      detail=f"{op}{('.' + value) if value else ''} by tg {tid}; status {invite.status}")
        card = CandidateCard.objects.filter(candidate=invite.candidate).first()
        if invite.status in OPEN_INVITE and invite.status != InviteStatus.SENDING and card is not None and card.decision:
            invite.status, invite.step = InviteStatus.CANCELLED, ""
            invite.save(update_fields=["status", "step", "updated_at"])
        if invite.status not in (InviteStatus.NEW, InviteStatus.TOLD, InviteStatus.PICKING, InviteStatus.MOVE):
            return _say(hr("done." + invite.status, lang))
        mine = invite.by_telegram_id == tid
        if invite.status == InviteStatus.PICKING and not mine:
            return _say(hr("taken", lang, name=clean(invite.by_name, 60) or "HR"))
        if op == "v":
            if invite.status == InviteStatus.MOVE:
                return _reply({"text": move_text(invite, lang, base), "buttons": move_buttons(invite, lang)})
            return _reply(_screen(invite, lang) if mine and invite.status == InviteStatus.PICKING else
                          {"text": summary(invite, lang, base), "buttons": summary_buttons(invite, lang)})
        if op in ("i", "r", "m", "k", "n"):                     # takes it: from now on only this person goes on
            if op in ("m", "k") and invite.status != InviteStatus.MOVE:
                return _say(hr("stale", lang))
            invite.status, invite.by_telegram_id = InviteStatus.PICKING, tid
            invite.by_name = clean(str((person or {}).get("name") or acc.name or ""), 80)
            invite.page = 0
            if op == "n":                                       # online: who conducts it is chosen again
                invite.mode, invite.office, invite.host = Format.ONLINE, None, None
            elif op == "i":
                invite.mode = Format.OFFICE
            invite.save(update_fields=["status", "by_telegram_id", "by_name", "page", "mode", "office", "host",
                                       "updated_at"])
            records.event("invite.taken", candidate=invite.candidate,
                          detail={"i": "invite", "r": "reject", "m": "the candidate's day", "k": "another day",
                                  "n": "online"}[op] + " by HR")
            if op == "m" or (op == "n" and invite.wish_day):
                return _reply(_to_wish(invite, lang))
            if op == "k" and _place_ready(invite):
                invite.day, invite.at, invite.step = None, None, "DAY"
            else:
                invite.step = {"i": "OFFICE", "r": "REASON"}.get(op) or _first_step(invite)
                if op != "r":
                    invite.day, invite.at = None, None
            invite.save(update_fields=["step", "day", "at", "updated_at"])
            return _reply(_screen(invite, lang))
        if invite.status != InviteStatus.PICKING:
            return _say(hr("stale", lang))
        return _reply(_step(invite, op, value, lang, acc, base))


def _step(invite: InterviewInvite, op: str, value: str, lang: str, acc: Any, base: str) -> Dict[str, Any]:
    from hrapp.apps.hr.core.models import EmployeeProfile, Office
    fields = ["step", "page", "updated_at"]
    if op == "x":                                           # cancel: back to the summary, for anyone to take
        moved = invite.wish_day is not None
        last = sent_last(invite.candidate_id) if moved else None
        invite.mode = last.mode if last is not None else Format.OFFICE
        invite.status, invite.step, invite.page = (InviteStatus.MOVE if moved else InviteStatus.TOLD), "", 0
        if not moved:
            invite.by_telegram_id, invite.by_name = None, ""
        invite.save(update_fields=["status", "step", "page", "by_telegram_id", "by_name", "mode", "updated_at"])
        return {"text": hr("cancelled", lang),
                "buttons": move_buttons(invite, lang) if moved else summary_buttons(invite, lang)}
    if op == "b":
        back = BACK.get(invite.step)
        if back == "HOST" and invite.mode == Format.ONLINE:
            back = "OHOST"
        if back:
            invite.step, invite.page = back, 0
            if back in ("HOST", "OHOST", "OFFICE", "DAY"):
                invite.at = None
                if back != "DAY":
                    invite.day = None
            invite.save(update_fields=fields + ["day", "at"])
        return _screen(invite, lang)
    if op in ("op", "hp") and value.isdigit():
        invite.page = int(value)
        invite.save(update_fields=["page", "updated_at"])
        return _screen(invite, lang)
    if op == "o" and invite.step == "OFFICE" and value.isdigit():
        office = Office.objects.filter(id=int(value)).first()
        if office is None or office.id not in {o.id for o in offices()}:
            return _screen(invite, lang)
        invite.office, invite.host, invite.step, invite.page = office, None, "HOST", 0      # (a preset day stays)
        invite.save(update_fields=fields + ["office", "host"])
        return _screen(invite, lang)
    if op == "h" and invite.step in ("HOST", "OHOST") and value.isdigit():
        people = (online_hosts(invite.candidate.job) if invite.step == "OHOST"
                  else hosts(invite.office, invite.candidate.job)[0])
        host = next((p for p in people if p.id == int(value)), None)
        if host is None:
            return _screen(invite, lang)
        invite.host, invite.page = host, 0
        invite.step = _after_host(invite)
        invite.save(update_fields=fields + ["host", "day", "at"])
        return _screen(invite, lang)
    if op == "d" and invite.step == "DAY" and re.fullmatch(r"\d{8}", value):
        try:
            day = datetime.strptime(value, "%Y%m%d").date()
        except ValueError:
            return _screen(invite, lang)
        if day not in days():
            return _screen(invite, lang)
        invite.day, invite.at, invite.step = day, None, "TIME"
        invite.save(update_fields=fields + ["day", "at"])
        return _screen(invite, lang)
    if op == "t" and invite.step == "TIME" and re.fullmatch(r"\d{4}", value) and invite.day:
        try:
            at = time(int(value[:2]), int(value[2:]))
        except ValueError:
            return _screen(invite, lang)
        if at not in slots(invite.day):
            out = _screen(invite, lang)
            return {**out, "text": hr("past", lang) + "\n\n" + out["text"]}
        invite.at, invite.step = at, "CONFIRM"
        invite.save(update_fields=fields + ["at"])
        return _screen(invite, lang)
    if op == "ok" and invite.step == "CONFIRM":
        return _confirm(invite, lang, acc)
    if op == "rr" and invite.step == "REASON" and value.isdigit() and int(value) < len(REASONS):
        return _reject(invite, lang, acc, REASONS[int(value)][1])
    return _screen(invite, lang)


def _caller(acc: Any):
    """The HrCaller a decision is made as: the web account behind the person, else the owner/approver acting for the
    company (decided_by stays empty; the log says it came from the bot)."""
    from hrapp.apps.hr.access import HrCaller
    from hrapp.apps.hr.core.models import Scope
    if getattr(acc, "caller", None) is not None and getattr(acc, "user_id", None):
        return acc.caller
    return HrCaller(getattr(acc, "user_id", None), None, Scope.ALL, getattr(acc, "user_id", None) is None)


def _confirm(invite: InterviewInvite, lang: str, acc: Any) -> Dict[str, Any]:
    """HR's «send»: checked once more (the slot not past, the branch still on the map), the candidate moved to the
    interview stage when the vacancy has one, the timeline and the log written; the door sends it on its next beat."""
    from .. import services as rs
    from ...access import HrError
    if invite.mode == Format.ONLINE:
        return _confirm_online(invite, lang, acc)
    if invite.office is None or invite.host is None or invite.day is None or invite.at is None or \
            invite.office.id not in {o.id for o in offices()}:
        invite.step = "OFFICE"
        invite.save(update_fields=["step", "updated_at"])
        return _screen(invite, lang)
    if invite.at not in slots(invite.day):
        invite.step = "TIME"
        invite.save(update_fields=["step", "updated_at"])
        out = _screen(invite, lang)
        return {**out, "text": hr("past", lang) + "\n\n" + out["text"]}
    send_now(invite, _caller(acc), "HR bot")
    return {"text": hr("sending", lang, **_facts(invite, lang)), "buttons": []}


def _confirm_online(invite: InterviewInvite, lang: str, acc: Any) -> Dict[str, Any]:
    """«Send» of an online interview: the room is made now (meetings capability: Google Meet with transcription on, or
    its demo), kept on the invitation, then it goes like any other."""
    if invite.host is None or invite.day is None or invite.at is None:
        invite.step = "OHOST" if invite.host is None else "DAY"
        invite.save(update_fields=["step", "updated_at"])
        return _screen(invite, lang)
    if invite.at not in slots(invite.day):
        invite.step = "TIME"
        invite.save(update_fields=["step", "updated_at"])
        out = _screen(invite, lang)
        return {**out, "text": hr("past", lang) + "\n\n" + out["text"]}
    own = own_link()                    # the company's own meeting link (settings) first: nothing to make, never a demo
    room = {"link": own, "space": "", "demo": False} if own else meet.create(invite.day, invite.at, _meet_title(invite))
    if room.get("error"):
        out = _screen(invite, lang)
        return {**out, "text": hr("meet.failed", lang, error=clean(str(room["error"]), 120))}
    invite.meet_space, invite.meet_link = clean(str(room.get("space") or ""), 200), str(room.get("link") or "")[:300]
    invite.meet_demo, invite.meet_state = bool(room.get("demo")), ("" if own else "WAIT")   # no room: no transcript
    invite.save(update_fields=["meet_space", "meet_link", "meet_demo", "meet_state", "updated_at"])
    send_now(invite, _caller(acc), "HR bot")
    text = hr("sending", lang, **_facts(invite, lang)) + f"\n{hr('link', lang)}: {invite.meet_link}"
    if invite.meet_demo:
        text += "\n\n" + hr("online.demo", lang)
    return {"text": text, "buttons": []}


def send_now(invite: InterviewInvite, caller: Any, where: str) -> None:
    """The one «send» of an invitation, from the HR bot or the cabinet: the candidate moved to the interview stage
    when the vacancy has one, the timeline and the log written, the row SENDING — the candidate's door sends it on its
    next beat (bot.deliver_invites). The branch, host, day and time are checked by the caller."""
    from .. import services as rs
    from ...access import HrError
    c = Candidate.objects.select_related("job", "stage").get(id=invite.candidate_id)
    stage = _interview_stage(c)
    if stage is not None:
        try:
            rs.transition(caller, c, stage)
        except HrError:
            pass                                        # the stage stays; the invitation goes anyway
    facts = _facts(invite, "uz")
    detail = f"{facts['office']}; {facts['host']}; {invite.day.isoformat()} {invite.at.strftime('%H:%M')}"
    again = InterviewInvite.objects.filter(candidate_id=c.id, status=InviteStatus.SENT).exclude(id=invite.id).exists()
    records.activity(c, ActivityKind.INVITED, ("Suhbat koʻchirildi: " if again else "Suhbatga taklif: ") + detail)
    records.event("invite.confirmed", candidate=c, detail=f"{detail}; from {where}" + ("; moved" if again else ""))
    invite.status, invite.step, invite.sent_parts, invite.tries, invite.error = InviteStatus.SENDING, "", [], 0, ""
    invite.save()


def _role_stage(c: Candidate, role: str) -> Optional[RecruitmentStage]:
    """The first custom stage with this role (Tanlov bosqichlari: «Saralash» = screening, «Suhbat» = interview — the
    role, never the name, so a renamed stage keeps working) after where the candidate is; None when the company has none
    or they are past it. The vacancy's pipeline gets it if it lacks it."""
    if c.job is None:
        return None
    here = c.stage.sort_order if c.stage_id else -1
    stage = (RecruitmentStage.objects.filter(kind=StageKind.CUSTOM, role=role, sort_order__gt=here)
             .order_by("sort_order", "id").first())
    if stage is not None:
        JobStage.objects.get_or_create(job=c.job, stage=stage, defaults={"sort_order": stage.sort_order})
    return stage


def _interview_stage(c: Candidate) -> Optional[RecruitmentStage]:
    return _role_stage(c, StageRole.INTERVIEW)


def to_screening(c: Candidate) -> Optional[RecruitmentStage]:
    """The recruiter finished the conversation and scored them (queue): the candidate goes to the screening stage, so
    «Saralash» is where HR finds the ones ready for a decision. Nothing when the company has no such stage."""
    from .. import services as rs
    from ...access import HrCaller, HrError
    from ...core.models import Scope
    stage = _role_stage(c, StageRole.SCREENING)
    if stage is None or c.stage.kind != StageKind.APPLIED:
        return None
    try:
        rs.transition(HrCaller(None, None, Scope.ALL, True), c, stage)
    except HrError:
        return None
    return stage


def _reject(invite: InterviewInvite, lang: str, acc: Any, words: Dict[str, str]) -> Dict[str, Any]:
    from ...access import HrError
    from . import cards
    reason = words.get("uz") or ""
    try:
        cards.decide(_caller(acc), invite.candidate_id, {"decision": "reject", "reason": reason})
    except HrError:
        invite.status, invite.step = InviteStatus.CANCELLED, ""
        invite.save(update_fields=["status", "step", "updated_at"])
        return {"text": hr("decided", lang), "buttons": []}
    invite.status, invite.step = InviteStatus.REJECTED, ""
    invite.save(update_fields=["status", "step", "updated_at"])
    records.event("invite.rejected", candidate=invite.candidate, detail="from the HR bot")
    return {"text": hr("rejected", lang, who=_name(invite.candidate, lang), reason=words.get(lang) or reason), "buttons": []}


# ------------------------------------------------------------------ what the candidate gets

def parts(invite: InterviewInvite, lang: str) -> List[Tuple[str, str, Dict[str, Any]]]:
    """The candidate's messages, in order: (key, Bot API method, params). Files are local paths under hr/files.py's
    folder (`local_file`); a part whose file is gone is left out. Their language (uz / ru)."""
    from hrapp.apps.hr import files as hr_files
    lang = lang if lang in ("uz", "ru") else "uz"
    office, host, c = invite.office, invite.host, invite.candidate
    place = place_of(office) if office is not None else None
    first = str(c.first_name or "").split(" ")[0]
    hi = f"{first}, " if first.isalpha() and first.lower() not in ("nomzod", "кандидат") else ""
    if invite.mode == Format.ONLINE:
        return _online_parts(invite, lang, hi)
    address = clean(office.address or (place.address if place else ""), 200) if office else ""
    kw = {"hi": hi, "day": nice_day(invite.day, lang), "time": invite.at.strftime("%H:%M"),
          "office": clean(office.name, 80) if office else "", "address": f", {address}" if address else "",
          "host": clean(host.full_name, 80) if host else ""}
    text = to("intro" if host else "intro.nohost", lang, **kw)
    if InterviewInvite.objects.filter(candidate_id=c.id, status=InviteStatus.SENT).exclude(id=invite.id).exists():
        text = to("moved", lang) + "\n\n" + text              # a second invitation is a new time, said plainly
    out: List[Tuple[str, str, Dict[str, Any]]] = [("intro", "sendMessage", {"text": text[:1:].upper() + text[1:]})]
    if place is not None:
        out.append(("place", "sendVenue", {"latitude": float(place.latitude), "longitude": float(place.longitude),
                                           "title": clean(office.name, 80), "address": address or clean(office.name, 80)}))
    if office is not None and str(office.directions or "").strip():
        out.append(("way", "sendMessage", {"text": to("way", lang, text=str(office.directions).strip()[:3500])}))

    def file(stored: str) -> Optional[Path]:
        try:
            return hr_files.path_of(stored) if stored else None
        except Exception:  # noqa: BLE001 — the bytes are gone: that part is left out
            return None
    image = file(office.guide_image) if office is not None else None
    if image is not None:
        out.append(("image", "sendPhoto", {"local_file": str(image), "caption": to("image", lang)}))
    video = file(office.guide_video) if office is not None else None
    if video is not None:
        out.append(("video", "sendVideo", {"local_file": str(video), "caption": to("video", lang),
                                           "supports_streaming": True}))
    photo = file(host.photo) if host is not None else None
    if photo is not None:
        out.append(("host", "sendPhoto", {"local_file": str(photo), "caption": to("host", lang, host=kw["host"])}))
    return out


def _online_parts(invite: InterviewInvite, lang: str, hi: str) -> List[Tuple[str, str, Dict[str, Any]]]:
    """An online interview: the link, the day and time, who conducts it (and their photo) — no place, no way."""
    from hrapp.apps.hr import files as hr_files
    host = invite.host
    name = clean(host.full_name, 80) if host else ""
    via = meet_name(invite)
    text = to("intro.online", lang, hi=hi, day=nice_day(invite.day, lang), time=invite.at.strftime("%H:%M"),
              link=invite.meet_link, host_line=to("online.host", lang, host=name) if name else "",
              via=f" ({via})" if via else "")
    if InterviewInvite.objects.filter(candidate_id=invite.candidate_id, status=InviteStatus.SENT) \
            .exclude(id=invite.id).exists():
        text = to("moved", lang) + "\n\n" + text
    out: List[Tuple[str, str, Dict[str, Any]]] = [("intro", "sendMessage", {"text": text[:1].upper() + text[1:]})]
    try:
        photo = hr_files.path_of(host.photo) if host is not None and host.photo else None
    except Exception:  # noqa: BLE001
        photo = None
    if photo is not None:
        out.append(("host", "sendPhoto", {"local_file": str(photo), "caption": to("online.photo", lang, host=name)}))
    return out


def for_door(origins: Sequence[str]) -> List[InterviewInvite]:
    """The invitations HR confirmed whose candidate talks through this door (its card's origin) in Telegram."""
    return list(InterviewInvite.objects.filter(status=InviteStatus.SENDING, candidate__card__origin__in=list(origins),
                                               candidate__card__telegram_user_id__isnull=False)
                .select_related("candidate__card", "office", "host").order_by("updated_at", "id")[:10])


def claim(invite_id: int) -> Optional[InterviewInvite]:
    """The invitation locked for one door's thread (inside its transaction); None when another has it or it is done."""
    return (InterviewInvite.objects.select_for_update(skip_locked=True, of=("self",))
            .select_related("candidate__card", "office", "host")
            .filter(id=invite_id, status=InviteStatus.SENDING).first())


def finished(invite: InterviewInvite, ok: bool, error: str = "") -> None:
    invite.status = InviteStatus.SENT if ok else InviteStatus.FAILED
    invite.sent_at = records.now() if ok else None
    invite.error, invite.tries = (error or "")[:200], 0
    invite.save(update_fields=["status", "sent_at", "error", "tries", "sent_parts", "updated_at"])
    records.event("invite.sent" if ok else "invite.failed", candidate=invite.candidate,
                  detail=f"{len(invite.sent_parts)} part(s)" + (f"; {error[:80]}" if error else ""))
    live.emit("invited" if ok else "invite_failed", candidate=invite.candidate_id)
    if ok:                                      # a talk about another day (kochirish.py) is over: the new time went
        from ..yollash_models import BotChat
        for chat in BotChat.objects.filter(candidate_id=invite.candidate_id, data__has_key="move"):
            chat.data = {k: v for k, v in (chat.data or {}).items() if k != "move"}
            chat.save(update_fields=["data", "updated_at"])


def sent_last(candidate_id: int) -> Optional[InterviewInvite]:
    """The invitation that reached this candidate last (the bot's answers after the conversation mention it)."""
    return (InterviewInvite.objects.filter(candidate_id=candidate_id, status=InviteStatus.SENT)
            .select_related("office").order_by("-sent_at", "-id").first())


# ------------------------------------------------------------------ the same invitation from the cabinet (2026-11-27)

def _profile_photo(p: Any) -> bool:
    return bool(getattr(p, "photo", ""))


def options(candidate_id: int) -> Dict[str, Any]:
    """What the cabinet's «Suhbatga taklif qilish» window offers: the branches with a map point (the vacancy's first),
    who can meet the candidate at each, the days and the free times, and the invitation already open or sent."""
    c = Candidate.objects.select_related("job").filter(id=int(candidate_id)).first()
    if c is None:
        raise _not_found()
    rows = offices()
    if c.job is not None and c.job.office_ref_id:
        rows.sort(key=lambda o: 0 if o.id == c.job.office_ref_id else 1)
    out_offices = []
    lead = default_host(c.job)
    for o in rows:
        place = place_of(o)
        people, others = hosts(o, c.job)
        out_offices.append({"id": o.id, "name": o.name, "address": o.address or (place.address if place else ""),
                            "latitude": float(place.latitude) if place else None,
                            "longitude": float(place.longitude) if place else None,
                            "directions": o.directions, "hasImage": bool(o.guide_image), "hasVideo": bool(o.guide_video),
                            "hostsAreFallback": others,
                            "hosts": [{"id": p.id, "name": p.full_name, "hasPhoto": _profile_photo(p)} for p in people]})
    now = _now()
    out_days = [{"date": d.isoformat(), "uz": day_label(d, "uz", now), "ru": day_label(d, "ru", now),
                 "slots": [x.strftime("%H:%M") for x in slots(d, now)]} for d in days(now)]
    last = sent_last(c.id)
    open_one = InterviewInvite.objects.filter(candidate_id=c.id, status__in=OPEN_INVITE).first()
    return {"offices": out_offices, "days": out_days,
            "open": {"status": open_one.status, "by": open_one.by_name} if open_one else None,
            "sent": _brief(last) if last else None, "defaultHostId": lead.id if lead is not None else None}


def _brief(invite: InterviewInvite) -> Dict[str, Any]:
    return {"id": invite.id, "status": invite.status, "office": invite.office.name if invite.office else "",
            "host": invite.host.full_name if invite.host else "", "date": invite.day.isoformat() if invite.day else None,
            "time": invite.at.strftime("%H:%M") if invite.at else None}


def _not_found():
    from ...access import HrError
    return HrError("candidate not found", "not_found", 404)


def from_cabinet(caller: Any, by_name: str, candidate_id: Any, body: Dict[str, Any]) -> Dict[str, Any]:
    """POST recruitment/cards/<id>/invite: the same invitation as the HR bot's buttons, from the cabinet.
    {officeId, hostId, date "YYYY-MM-DD", time "HH:MM", reschedule?, preview?}: `preview` answers what the candidate
    would get and changes nothing; else it is sent (send_now). Once invited, another invitation needs `reschedule`."""
    from hrapp.apps.hr.core.models import Office
    from ...access import HrError
    if not str(candidate_id).isdigit():
        raise _not_found()
    c = Candidate.objects.select_related("job").filter(id=int(candidate_id)).first()
    if c is None:
        raise _not_found()
    card = CandidateCard.objects.filter(candidate=c).first()
    if card is not None and card.decision:
        raise HrError("this candidate is decided already", "state", 409)
    if c.job is None:
        raise HrError("put the candidate on a vacancy first", "state", 409)

    def number(key: str) -> int:
        value = body.get(key)
        if not str(value or "").isdigit():
            raise HrError(f"{key} is required", "validation", 400, {key: "required"})
        return int(value)
    office = Office.objects.filter(id=number("officeId")).first()
    if office is None or office.id not in {o.id for o in offices()}:
        raise HrError("that branch has no point on the map", "validation", 400, {"officeId": "no_location"})
    people, _ = hosts(office, c.job)
    host = next((p for p in people if p.id == number("hostId")), None)
    if host is None:
        raise HrError("that person cannot meet the candidate here", "validation", 400, {"hostId": "invalid"})
    try:
        day = date.fromisoformat(str(body.get("date") or ""))
        hh, mm = str(body.get("time") or "").split(":")
        at = time(int(hh), int(mm))
    except (ValueError, TypeError):
        raise HrError("date and time", "validation", 400, {"date": "YYYY-MM-DD", "time": "HH:MM"}) from None
    if day not in days() or at not in slots(day):
        raise HrError("that time is not free or has passed", "validation", 400, {"time": "not_free"})
    lang = card.language if card is not None and card.language in ("uz", "ru") else "uz"
    with transaction.atomic():
        invite = (InterviewInvite.objects.select_for_update(of=("self",)).filter(candidate=c, status__in=OPEN_INVITE)
                  .first())
        if invite is not None and invite.status == InviteStatus.SENDING:
            raise HrError("the invitation is being sent now", "state", 409)
        already = sent_last(c.id)
        if invite is None and already is not None and not body.get("reschedule"):
            raise HrError("already invited: send it as a new time (reschedule)", "state", 409,
                          {"reschedule": "required", "sent": _brief(already)})
        draft = invite or InterviewInvite(candidate=c)
        draft.office, draft.host, draft.day, draft.at = office, host, day, at
        draft.mode = Format.OFFICE                        # the cabinet invites to a branch (online: the HR bot)
        shown = [{"kind": key, "method": method, **{k: v for k, v in params.items() if k != "local_file"}}
                 for key, method, params in parts(draft, lang)]
        if body.get("preview"):
            transaction.set_rollback(True)
            return {"preview": shown, "language": lang}
        draft.by_telegram_id, draft.by_name = None, clean(by_name, 80) or "HR"
        draft.reported_at = records.now()                 # nobody in the HR bot waits for its report
        if draft.pk is None:
            draft.save()
        send_now(draft, caller, "the cabinet")
    return {"invite": _brief(draft), "preview": shown, "language": lang}


__all__ = ["COMMAND", "options", "from_cabinet", "send_now", "queue", "rights", "recipients", "summary", "tell_pending", "press", "parts", "for_door",
           "claim", "finished", "sent_last", "Origin", "Decision"]
