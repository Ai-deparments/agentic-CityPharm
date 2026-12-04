"""Лимит Claude кончился — отдел говорит группе, а не молчит (scripts/limit.py).

02–03.11 недельный лимит аккаунта положил всех агентов: группа молчала,
сторожа поднимали главного по кругу. Здесь журнал сессий и Telegram
подменены, числа и id выдуманные.
"""
import datetime as dt
import json
import os
import sys

import pytest

sys.path.insert(0, "scripts")
import limit  # noqa: E402

NOW = 1_800_000_000.0                 # выдуманное «сейчас»
CHAT = -100777                        # выдуманная группа
CHEL = 4242                           # выдуманный впущенный человек
CFG = {"chat_id": CHAT, "allow": {CHEL}}


def _zapis(tip="seven_day", sbros=NOW + 3 * 3600, ts="2027-01-15T08:00:00Z", **kw):
    z = {"type": "assistant", "timestamp": ts, "isApiErrorMessage": True,
         "apiError": "usage_limit_reached", "error": "rate_limit",
         "apiErrorStatus": 429,
         "apiErrorParams": {"rate_limit_info": {
             "status": "rejected", "resetsAt": sbros, "rateLimitType": tip}},
         "message": {"model": "<synthetic>",
                     "content": [{"type": "text", "text": "You've hit your limit"}]}}
    z.update(kw)
    return z


def _zhurnal(home, agent, zapisi):
    papka = os.path.join(home, ".claude", "projects",
                         limit._slug(limit.ROOT) + "-agents-" + agent)
    os.makedirs(papka, exist_ok=True)
    with open(os.path.join(papka, "s.jsonl"), "w") as f:
        f.write('{"type":"user","timestamp":"2027-01-15T07:00:00Z"}\n')
        for z in zapisi:
            f.write(json.dumps(z) + "\n")


class FakeTg:
    def __init__(self, updates=()):
        self.sent, self.updates, self.calls = [], list(updates), []

    def shared_token(self):
        return "soxta"

    def send(self, chat_id, text, **kw):
        self.sent.append((chat_id, text, kw))
        return {"message_id": 1}

    def call(self, method, **kw):
        self.calls.append((method, kw))
        return self.updates


@pytest.fixture
def muhit(tmp_path, monkeypatch):
    home = str(tmp_path / "home")
    st = str(tmp_path / "state")
    monkeypatch.setattr(limit, "STATE", st)
    monkeypatch.setattr(limit, "OFFSET_FILE", os.path.join(st, "inbox-offset"))
    monkeypatch.setattr(limit, "OTVET_FILE", os.path.join(st, "limit-otvet.json"))
    os.makedirs(st)
    with open(os.path.join(st, "inbox-offset"), "w") as f:
        f.write("500")
    return home


def test_weekly_limit_is_named_with_reset_time():
    lim = limit.limit_iz(_zapis(), NOW)
    assert lim["tip"] == "seven_day"
    t = limit.obyavlenie(lim, NOW)
    assert "Недельный лимит" in t and "ҳафталик" in t and "по Ташкенту" in t
    chas = dt.datetime.fromtimestamp(NOW + 3 * 3600, limit.TZ).strftime("%H:%M")
    assert chas in t


def test_session_limit_is_called_session():
    t = limit.obyavlenie(limit.limit_iz(_zapis(tip="five_hour"), NOW), NOW)
    assert "Сессионный" in t and "5 соатлик" in t


def test_today_tomorrow_and_date_wording():
    t = dt.datetime.fromtimestamp(NOW, limit.TZ)
    polnoch = dt.datetime(t.year, t.month, t.day, tzinfo=limit.TZ).timestamp()
    segodnya = limit._kogda(int(polnoch + 23 * 3600), polnoch + 3600)
    assert segodnya["ru"] == "сегодня в 23:00" and segodnya["uz"].startswith("бугун")
    zavtra = limit._kogda(int(polnoch + 86400 + 14 * 3600), polnoch + 3600)
    assert zavtra["ru"] == "завтра в 14:00" and zavtra["uz"].startswith("эртага")
    potom = limit._kogda(int(NOW + 5 * 86400), NOW)
    assert " в " in potom["ru"] and "соат" in potom["uz"]


def test_past_reset_or_normal_answer_is_not_a_limit():
    assert limit.limit_iz(_zapis(sbros=NOW - 1), NOW) is None
    assert limit.limit_iz({"type": "assistant", "message": {"content": []}}, NOW) is None
    assert limit.limit_iz(None, NOW) is None


def test_limit_without_reset_time_still_pauses():
    z = _zapis(apiErrorParams={}, ts="2057-01-15T08:00:00Z")
    lim = limit.limit_iz(z, NOW)
    assert lim and lim["bez_vremeni"]
    assert "не сказал" in limit.obyavlenie(lim, NOW)


def test_newest_answer_across_agents_wins(muhit):
    # специалист позже ответил нормально — лимита уже нет
    _zhurnal(muhit, "boshliq", [_zapis(ts="2027-01-15T08:00:00Z")])
    _zhurnal(muhit, "tahlilchi", [{"type": "assistant", "timestamp": "2027-01-15T09:00:00Z",
                                   "message": {"content": [{"type": "text", "text": "ok"}]}}])
    assert limit.limit_iz(limit.posledniy_otvet(limit.ROOT, muhit), NOW) is None


def test_announces_once_per_window(muhit):
    _zhurnal(muhit, "boshliq", [_zapis()])
    tg = FakeTg()
    assert limit.tekshir("x", tg=tg, now=NOW, home=muhit, cfg=CFG) == limit.KOD_LIMIT
    assert limit.tekshir("x", tg=tg, now=NOW + 60, home=muhit, cfg=CFG) == limit.KOD_LIMIT
    elan = [s for s in tg.sent if "закончился" in s[1]]
    assert len(elan) == 1 and elan[0][0] == CHAT


def test_new_window_gets_new_announcement(muhit):
    _zhurnal(muhit, "boshliq", [_zapis()])
    tg = FakeTg()
    limit.tekshir("x", tg=tg, now=NOW, home=muhit, cfg=CFG)
    _zhurnal(muhit, "boshliq", [_zapis(tip="five_hour", sbros=NOW + 7 * 3600,
                                       ts="2027-01-15T09:00:00Z")])
    limit.tekshir("x", tg=tg, now=NOW, home=muhit, cfg=CFG)
    assert len([s for s in tg.sent if "закончился" in s[1]]) == 2


def test_no_limit_sends_nothing(muhit):
    _zhurnal(muhit, "boshliq", [_zapis(sbros=NOW - 10)])
    tg = FakeTg()
    assert limit.tekshir("x", tg=tg, now=NOW, home=muhit, cfg=CFG) == 0
    assert tg.sent == [] and tg.calls == []


def test_failed_send_is_retried_next_round(muhit):
    _zhurnal(muhit, "boshliq", [_zapis()])

    class Lomaetsya(FakeTg):
        def send(self, *a, **kw):
            raise RuntimeError("сеть")
    limit.tekshir("x", tg=Lomaetsya(), now=NOW, home=muhit, cfg=CFG)
    tg = FakeTg()
    limit.tekshir("x", tg=tg, now=NOW + 45, home=muhit, cfg=CFG)
    assert len(tg.sent) == 1


def _upd(uid, kto=CHEL, chat=CHAT, bot=False, mid=None):
    return {"update_id": uid, "message": {
        "message_id": mid or uid, "chat": {"id": chat},
        "from": {"id": kto, "is_bot": bot}, "text": "salom"}}


def test_people_writing_during_pause_get_one_short_reply(muhit):
    _zhurnal(muhit, "boshliq", [_zapis()])
    limit.tekshir("x", tg=FakeTg(), now=NOW, home=muhit, cfg=CFG)   # объявление
    tg = FakeTg([_upd(501), _upd(502, mid=77)])
    limit.tekshir("x", tg=tg, now=NOW + 60, home=muhit, cfg=CFG)
    assert len(tg.sent) == 1
    assert "на паузе" in tg.sent[0][1] and tg.sent[0][2]["reply_to"] == 77
    # смещение inbox не двигается: главный после сброса получит те же сообщения
    meth, kw = tg.calls[0]
    assert meth == "getUpdates" and kw["offset"] == 500 and kw["timeout"] == 0
    assert open(limit.OFFSET_FILE).read() == "500"
    # новое через 10 минут — не отвечаем
    tg2 = FakeTg([_upd(501), _upd(502), _upd(503)])
    limit.tekshir("x", tg=tg2, now=NOW + 600, home=muhit, cfg=CFG)
    assert tg2.sent == []
    # новое через полчаса — отвечаем; уже виденное — нет
    tg3 = FakeTg([_upd(503), _upd(504)])
    limit.tekshir("x", tg=tg3, now=NOW + 60 + limit.OTVET_RAZ_V, home=muhit, cfg=CFG)
    assert len(tg3.sent) == 1 and tg3.sent[0][2]["reply_to"] == 504
    tg4 = FakeTg([_upd(503), _upd(504)])
    limit.tekshir("x", tg=tg4, now=NOW + 120 + 2 * limit.OTVET_RAZ_V, home=muhit, cfg=CFG)
    assert tg4.sent == []


def test_strangers_bots_and_other_chats_get_no_reply(muhit):
    _zhurnal(muhit, "boshliq", [_zapis()])
    limit.tekshir("x", tg=FakeTg(), now=NOW, home=muhit, cfg=CFG)
    tg = FakeTg([_upd(601, kto=999), _upd(602, bot=True), _upd(603, chat=-1)])
    limit.tekshir("x", tg=tg, now=NOW + 60, home=muhit, cfg=CFG)
    assert tg.sent == []


def test_no_peeking_right_before_reset(muhit):
    # за минуту до сброса главный встанет на inbox — второй getUpdates не нужен
    _zhurnal(muhit, "boshliq", [_zapis(sbros=NOW + 30)])
    limit.tekshir("x", tg=FakeTg(), now=NOW, home=muhit, cfg=CFG)
    tg = FakeTg([_upd(701)])
    limit.tekshir("x", tg=tg, now=NOW + 1, home=muhit, cfg=CFG)
    assert tg.calls == [] and tg.sent == []


def test_texts_have_no_tech_names_or_ids():
    lim = limit.limit_iz(_zapis(), NOW)
    for t in (limit.obyavlenie(lim, NOW), limit.korotko(lim, NOW)):
        assert "seven_day" not in t and str(int(NOW)) not in t and "@" not in t
