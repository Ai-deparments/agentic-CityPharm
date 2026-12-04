"""Разделы дашборда про то, что после «да»: Сегодня, Заказы, Платежи, Польза.

Importers: taminot.web.state.collect.

«Сегодня» — стартовый экран, как у Cogsy, Netstock, Prediko: не десять
страниц, а четыре вопроса, на которые закупщик отвечает утром:
заказать сейчас, заказать скоро, что под риском, что платить.
Числа — из jobs/zakazy.py и утреннего расчёта; здесь только подписи.
"""
from __future__ import annotations

from datetime import date
from typing import Callable, Dict, Optional

from ..core import budget as B
from ..core import dolg as DL
from ..core import lifecycle as L
from ..core.money import ZERO, money, plural, uz_units
from ..jobs import zakazy as Z


def build(db_path: str, lang: str, m, n, D, order, cfg: Dict,
          budget: Optional[float] = None) -> Dict:
    t: Callable[[str, str], str] = (lambda ru, uz: uz) if lang == "uz" else (lambda ru, uz: ru)
    U = uz_units if lang == "uz" else (lambda x: x)      # «млн» → «mln» в готовых фразах
    names = L.NAMES_UZ if lang == "uz" else L.NAMES_RU
    Dd = lambda d: D(d.isoformat()) if d else "—"
    w = Z.watch(db_path, cfg)
    p = Z.payments(db_path, cfg)
    s = Z.soon(db_path, cfg)
    u = Z.usefulness(db_path)
    st = Z.stages(db_path)
    srz = Z.sroki(db_path, cfg)
    out: Dict = {}

    # ── сейчас ──
    rows = order.rows
    now = {"count": len(rows),
           "total": m(sum((money(r["cost_total"]) for r in rows), ZERO)),
           "lost": m(sum((money(r["lost_profit"]) for r in rows), ZERO)),
           "rows": [{"name": r["name"], "qty": n(r["order_qty"], 0), "cost": m(r["cost_total"]),
                     "days_left": n(r["days_left"], 1), "lost": m(r["lost_profit"]),
                     "in_transit": n(r.get("in_transit") or 0, 0)} for r in rows[:8]],
           "budget": None}
    if budget and rows:
        f = B.fit(rows, budget)
        now["budget"] = {
            "budget": m(f.budget), "spent": m(f.spent), "take": len(f.take), "partial": f.partial,
            "cut": len(f.cut), "cut_cost": m(f.cut_cost), "cut_lost": m(f.cut_lost),
            "rows": [{"name": r["name"], "qty": n(r["take_qty"], 0), "of": n(r["order_qty"], 0),
                      "cost": m(r["take_cost"]), "partial": r["partial"]} for r in f.take],
            "text": U(t("В {} помещается {} из {} позиций{} — {}. Не вошли {} на {}: по ним потеряем около {}.",
                      "{0} ga {2} ta pozitsiyadan {1} tasi sigʻadi{3} — {4}. {5} tasi kirmadi, {6}: ular boʻyicha taxminan {7} yoʻqotamiz.")
            .format(m(f.budget)["fmt"], len(f.take), len(rows),
                    t(" (одна частично)", " (bittasi qisman)") if f.partial == 1 else
                    (t(" ({} частично)", " ({} tasi qisman)").format(f.partial) if f.partial else ""),
                    m(f.spent)["fmt"], len(f.cut), m(f.cut_cost)["fmt"], m(f.cut_lost)["fmt"])
              # потерю по недобранному остатку частичной строки не считаем
              # (budget.py), поэтому прямо говорим, что её в сумме нет
              + (t(" Недобор по частичной позиции сюда не входит.",
                   " Qisman olingan pozitsiya kamomadi bunga kirmagan.") if f.partial else ""))
            if f.cut else
            U(t("В {} помещается всё{} — {}.", "{} ga hammasi sigʻadi{} — {}.")
            .format(m(f.budget)["fmt"],
                    t(", одна позиция частично", ", bitta pozitsiya qisman") if f.partial else "",
                    m(f.spent)["fmt"]))}

    # ── скоро ──
    soon_rows = [{"name": r["name"], "days_left": n(r["days_left"], 1), "spare": n(r["spare"], 0),
                  "order_by": Dd(r["order_by"]), "in_transit": n(r["in_transit"], 0)} for r in s]

    # ── под риском ──
    risk_rows = []
    for o in w["orders"]:
        if not (o["late"] or o["risk"]):
            continue
        txt = t("ждём {} ({})", "{} kutilmoqda ({})").format(
            Dd(o["expected"]), t("обещали", "vaʼda qilingan") if o["basis"] == "promised"
            else t("по сроку", "muddat boʻyicha"))
        if o["late"]:
            txt += t(", опаздывает на {} дн.", ", {} kun kechikmoqda").format(o["late"])
        if o["risk"]:
            txt += t(" · кончится до прихода: {}", " · kelguncha tugaydi: {}").format(
                ", ".join(r["name"][:28] for r in o["risk"][:3]))
        risk_rows.append({"id": o["id"], "status": names[o["status"]], "supplier": o["supplier"],
                          "text": txt, "risk_n": len(o["risk"]),
                          "extra": [{"name": r["name"], "qty": n(r["extra_qty"], 0),
                                     "alt": (r["alternative"] or {}).get("name") or "",
                                     "alt_days": (r["alternative"] or {}).get("lead_days")}
                                    for r in o["risk"]]})
    drafts = [{"id": d["id"], "supplier": d["supplier"], "total": m(d["total"]), "age": d["age"]}
              for d in w["drafts"]]

    out["bugun"] = {
        "now": now, "soon": {"count": len(soon_rows), "rows": soon_rows[:8], "all": soon_rows, "horizon": 7},
        "risk": {"count": len(risk_rows), "rows": risk_rows, "drafts": drafts,
                 "open": len(w["orders"])},
        "pay": {"overdue": m(p["sum_overdue"]), "soon": m(p["sum_soon"]), "nodate": m(p["sum_nodate"]),
                "n_overdue": len(p["overdue"]), "n_soon": len(p["soon"]), "n_nodate": len(p["nodate"]),
                # как на странице долгов: после зачёта, число — поставщиков
                "owed": m(p["owed_net"]), "n_owed": p["n_owed_net"],
                "horizon": p["horizon"]},
        # Сроки оплаты, которые назначил человек: прошли, сегодня или близко.
        "sroki": [{"supplier": k, "date": D(v["srok"].srok), "dney": v["dney"], "stadiya": v["stadiya"],
                   "ostalos": m(v["ostalos"]), "oplacheno": m(v["oplacheno"])}
                  for k, v in sorted(srz.items(), key=lambda kv: (kv[1]["srok"].srok, kv[0]))
                  if v["stadiya"] in DL.BLIZKO],
    }

    # ── заказы ──
    lt = w["lead"]
    if lt.n == 0:
        lead_text = t("Закрытых заказов ещё нет — срок берём из настроек: {} дн. Настоящий посчитается "
                      "сам, когда первые заказы придут на склад.",
                      "Yopilgan buyurtmalar hali yoʻq — muddat sozlamalardan: {} kun. Haqiqiysi birinchi "
                      "buyurtmalar omborga kelganda oʻzi hisoblanadi.").format(lt.by_tz)
    else:
        lead_text = t("По {} закрытым заказам: обычно {} дн., 4 из 5 — не дольше {} дн., худший {} дн. "
                      "В расчёт идёт {} дн. — {}.",
                      "{} ta yopilgan buyurtma boʻyicha: odatda {} kun, 5 tadan 4 tasi — {} kundan oshmaydi, "
                      "eng yomoni {} kun. Hisobga {} kun olinadi — {}.").format(
            lt.n, lt.p50, lt.p80, lt.worst, lt.by_tz,
            t("из настроек, истории мало", "sozlamalardan, tarix kam") if lt.from_settings
            else t("худший из последних, так велит ТЗ", "oxirgilarning eng yomoni, TTga koʻra"))
    # key — шаг как в базе: по нему «Путь заказа» ставит дату под точку.
    ev = lambda o: [{"key": e["status"], "date": D(e["event_date"]) if e["event_date"] else "—",
                     "status": names.get(e["status"], e["status"]),
                     "actor": e["actor"] or "", "doc": e["doc"] or "",
                     "note": e["note"] or ""} for e in o["events"]]
    con_rows = []
    for o in w["orders"]:
        con_rows.append({"id": o["id"], "status": o["status"], "status_t": names[o["status"]],
                         "supplier": o["supplier"], "total": m(o["total"]), "approved": Dd(o["approved"]),
                         "expected": Dd(o["expected"]), "promised": o["basis"] == "promised",
                         "late": o["late"], "qty": n(o["qty"], 0), "got": n(o["received_qty"], 0),
                         "lines": len(o["lines"]), "events": ev(o)})
    stage_names = {"approved→sent": t("подтвердили → отправили", "tasdiq → yuborildi"),
                   "sent→confirmed": t("отправили → поставщик подтвердил", "yuborildi → tasdiqladi"),
                   "confirmed→shipped": t("подтвердил → отгрузил", "tasdiqladi → joʻnatdi"),
                   "shipped→received": t("отгрузил → пришло", "joʻnatdi → keldi"),
                   "approved→received": t("весь путь", "butun yoʻl")}
    arrived = [{"id": o["id"], "status": o["status"], "status_t": names[o["status"]],
                "supplier": o["supplier"], "total": m(o["total"]), "approved": Dd(o["approved"]),
                "received": Dd(o["received"]), "qty": n(o["qty"], 0), "got": n(o["received_qty"], 0),
                "events": ev(o)} for o in w.get("arrived", [])]
    out["zakazy"] = {
        "rows": con_rows, "drafts": drafts, "arrived": arrived,
        # в пути — то, что ещё не приехало, а не сумма заказов целиком
        "transit_total": m(sum((o["left_sum"] for o in w["orders"]), ZERO)),
        "lead": {"n": lt.n, "p50": lt.p50, "p80": lt.p80, "worst": lt.worst, "by_tz": lt.by_tz,
                 "from_settings": lt.from_settings, "text": lead_text},
        "stages": [{"name": stage_names.get(k, k), "p50": v["p50"], "worst": v["worst"], "n": v["n"]}
                   for k, v in st.items()],
        "note": t("Подтверждает заказ человек кнопкой в группе. Шаги «отправлен», «подтвердил», «в дороге» "
                  "агент отмечает, когда снабженец перешлёт инвойс или накладную. «Пришёл» ставится сам — "
                  "по приходу в учёте.",
                  "Buyurtmani inson guruhdagi tugma bilan tasdiqlaydi. «Yuborildi», «tasdiqladi», «yoʻlda» "
                  "bosqichlarini agent taʼminotchi invoys yoki yuk xatini yuborganda belgilaydi. «Keldi» oʻzi "
                  "qoʻyiladi — hisob tizimidagi kirim boʻyicha."),
    }

    # ── платежи ──
    lab = {"billz": t("дата в учёте", "Hisob tizimidagi sana"),
           "billz_nodate": t("в учёте принят, оплата не отмечена", "Hisob tizimida qabul qilingan, toʻlov belgilanmagan"),
           "terms": t("по условиям", "shartlar boʻyicha"), "estimate": t("оценка", "taxmin"),
           "ox_overdue": t("OX: просрочено, дата — старейшая неоплаченная накладная",
                           "OX: muddati oʻtgan, sana — eng eski toʻlanmagan yukxat"),
           "ox_due": t("OX: ближайший срок оплаты, сумма — весь непросроченный долг",
                       "OX: eng yaqin toʻlov muddati, summa — muddati oʻtmagan butun qarz"),
           "ox_nodate": t("OX: срок оплаты не задан", "OX: toʻlov muddati belgilanmagan"),
           # обратная сторона — поставщик должен нам; дата — с какого дня
           "overpaid": t("переплатили", "ortiqcha toʻlangan"),
           "returned": t("вернули товар после оплаты", "toʻlovdan keyin tovar qaytarilgan"),
           "returned_all": t("вернули весь заказ после оплаты — проверить, не исправление ли в учёте",
                             "butun buyurtma toʻlovdan keyin qaytarilgan — hisob tizimidagi tuzatish emasligini tekshiring"),
           "advance": t("оплатили, а товар не принят — едет или принят другим заказом: проверить",
                        "toʻlangan, tovar qabul qilinmagan — yoʻlda yoki boshqa buyurtma bilan qabul qilingan: "
                        "tekshiring"),
           "ox_advance": t("OX: наш аванс", "OX: bizning avansimiz"),
           "srok": t("срок назначен в дашборде", "muddat dashboardda belgilangan")}
    pr = lambda r: {"date": Dd(r["date"]), "supplier": r["supplier"], "doc": r["doc"], "sum": m(r["sum"]),
                    "basis": r["basis"], "basis_t": lab.get(r["basis"], r["basis"]),
                    **({"zachet": m(r["zachet"])} if r.get("zachet") else {})}
    out["tolov"] = {
        "groups": [{"key": k, "title": title, "sum": m(p["sum_" + k]), "rows": [pr(r) for r in p[k]]}
                   for k, title in (("overdue", t("Просрочено", "Muddati oʻtgan")),
                                    ("soon", t("На {} дн.", "{} kun ichida").format(p["horizon"])),
                                    ("later", t("Позже", "Keyinroq")),
                                    ("nodate", t("Без даты", "Sanasiz")))],
        "no_terms": [{"id": x["id"], "supplier": x["supplier"], "total": m(x["total"])} for x in p["no_terms"]],
        # По заказам, до зачёта. Итог после зачёта — в note и на странице долгов.
        "owed": {"title": t("По заказам: поставщик должен нам", "Buyurtmalar boʻyicha: yetkazib beruvchi bizga qarzdor"),
                 "sum": m(p["sum_owed"]), "rows": [pr(r) for r in p["owed"]]},
        # Под вопросом: ни в платежи, ни в зачёт — сначала проверить.
        "check": {"title": t("Под вопросом — проверить", "Shubhali — tekshirish"),
                  "sum": m(p["sum_check"]), "rows": [pr(r) for r in p["check"]]},
        "zachet": [{"supplier": z["supplier"], "pay": m(z["pay"]), "owed": m(z["owed"]),
                    "net": m(abs(z["net"])), "side": "we" if z["net"] > 0 else ("they" if z["net"] < 0 else "")}
                   for z in p["zachet"]],
        "note": t("У каждой даты — откуда она. «В учёте принят, оплата не отмечена» — не обязательно долг: "
                  "за границу платят банком мимо учёта. Условия оплаты наших заказов (предоплата, остаток) "
                  "задаются в настройках payment_terms — без них сумму не планируем.",
                  "Har bir sananing manbasi koʻrsatilgan. «hisob tizimida qabul qilingan, toʻlov belgilanmagan» — "
                  "albatta qarz emas: chet elga bank orqali hisob tizimidan tashqari toʻlanadi. Buyurtmalarimizning "
                  "toʻlov shartlari (oldindan toʻlov, qoldiq) payment_terms sozlamasida — ularsiz summa "
                  "rejalashtirilmaydi.")
        + (t(" По {} {} поставщики должны нам {}: переплатили или вернули товар после оплаты. После зачёта "
             "с тем, что мы должны им, остаётся {} — как на странице долгов.",
             " {} ta{} buyurtma boʻyicha yetkazib beruvchilar bizga {} qarzdor: ortiqcha toʻlangan yoki toʻlovdan "
             "keyin tovar qaytarilgan. Biz ularga qarzimiz bilan oʻzaro hisobdan keyin {} qoladi — qarzlar "
             "sahifasidagidek.")
           .format(len(p["owed"]), t(plural(len(p["owed"]), "заказу", "заказам", "заказам"), ""),
                   m(p["sum_owed"])["fmt"], m(p["owed_net"])["fmt"]) if p["owed"] else "")
        + (t(" У {} {} долги в обе стороны: перед оплатой смотрите «Зачёт» — суммы групп выше даны без него.",
             " {} ta{} yetkazib beruvchida qarz ikki tomonlama: toʻlashdan oldin «Oʻzaro hisob»ga qarang — "
             "yuqoridagi guruh summalari usiz berilgan.")
           .format(len(p["zachet"]), t(plural(len(p["zachet"]), "поставщика", "поставщиков", "поставщиков"), ""))
           if p["zachet"] else "")
        + (t(" Ещё {} {} на {} под вопросом: оплатили без приёмки или вернули целиком после оплаты. В платежи "
             "и зачёт они не входят — сначала проверить.",
             " Yana {} ta{} buyurtma ({}) shubhali: qabulsiz toʻlangan yoki toʻlovdan keyin toʻliq qaytarilgan. "
             "Toʻlov va oʻzaro hisobga kirmaydi — avval tekshiring.")
           .format(len(p["check"]), t(plural(len(p["check"]), "заказ", "заказа", "заказов"), ""),
                   m(p["sum_check"])["fmt"]) if p["check"] else ""),
    }

    # ── польза ──
    b = u["bias"]
    bias = None
    if b:
        up = b["pct"] > 0
        bias = {"pct": n(b["pct"], 1), "weeks": b["weeks"], "forecast": n(b["forecast"], 0),
                "actual": n(b["actual"], 0),
                "text": t("Прогноз за {w} нед.: ждали {f}, продали {a} — {how} на {p}%.",
                          "{w} haftalik prognoz: {f} kutilgan, {a} sotilgan — {p}% {how}.").format(
                    w=b["weeks"], f=n(b["forecast"], 0)["fmt"], a=n(b["actual"], 0)["fmt"],
                    p=n(abs(b["pct"]), 1)["fmt"],
                    how=(t("завышает", "oshirib koʻrsatadi") if up
                         else t("занижает", "kamaytirib koʻrsatadi")))}
    out["foyda"] = {
        "snap_days": u["snap_days"], "window": u["window"], "since": D(u["since"]) if u["since"] else "—",
        "stockout": [{"name": r["name"], "days": r["days"]} for r in u["stockout"][:12]],
        "top": u["top"],
        "bias": bias,
        "bias_wait": t("Точность прогноза появится через неделю записей — прогноз пишется при каждой выгрузке.",
                       "Prognoz aniqligi bir haftalik yozuvdan keyin chiqadi — prognoz har yuklamada yoziladi."),
        "on_time": u["on_time"],
        "fill_note": t("Долю спроса, отданного с полки, не считаем: у нас продажи, а не спрос — когда полка "
                       "пустая, ушедшего покупателя не видно.",
                       "Javondan berilgan talab ulushini hisoblamaymiz: bizda sotuv bor, talab emas — javon "
                       "boʻsh boʻlsa, ketgan xaridor koʻrinmaydi."),
    }
    return out
