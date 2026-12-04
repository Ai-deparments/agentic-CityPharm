"""Поставщики, цены и долги для агента — тем же расчётом, что и дашборд.

Importers: scripts/ask.sh (suppliers | prices | debts).

Список поставщиков не зашит: он берётся из справочника Billz и из
приходов последней выгрузки, поэтому новый поставщик появляется сам.
"""
import sys

sys.path.insert(0, ".")
from src.taminot.core.order import terms  # noqa: E402
from src.taminot.jobs import analyze  # noqa: E402
from src.taminot.web import pages  # noqa: E402
from src.taminot.web.state import _date_ru, _m, _n, settings  # noqa: E402

what, db = sys.argv[1], sys.argv[2]
c = settings("citypharm")
order = analyze.morning_order(db, *terms(c))
p = pages.build(db, "ru", _m, _n, _date_ru, order, analyze.abc_report(db), analyze.dead_stock(db), c)
if not p:
    sys.exit("Приходов в базе нет — сначала scripts/ask.sh sync.")

if what == "suppliers":
    s = p["postavshiki"]
    print(s["note"])
    print(s["speed"]["reason"])
    for r in s["rows"]:
        # Два разных числа о цене, и подписаны они так, чтобы их не
        # спутать: 24.10 «подорожало 0» прочитали как «за год не дорожал».
        # Расчёты — после зачёта по поставщику (core/dolg.py): ненулевой
        # бывает только одна сторона.
        we, they = r["unpaid"], r.get("owes_us") or {"raw": 0}
        raschet = ("мы должны {}".format(we["fmt"]) if (we["raw"] or 0) > 0 else
                   "должен нам {}".format(they["fmt"]) if (they["raw"] or 0) > 0 else
                   "квиты" if r.get("orders") else "заказов поставщику в учёте нет, оплат не видно")
        chk = r.get("check") or {"raw": 0}
        if (chk["raw"] or 0) > 0:
            # под вопросом — в «мы должны / должен нам» не входит (core/dolg.py)
            raschet = "{}под вопросом {} — оплатили без приёмки или вернули весь заказ, проверить".format(
                "" if raschet == "квиты" else raschet + "; ещё ", chk["fmt"])
        print("  {:<40} куплено {:>11} ({}%), приходов {}, последний {} ({} дн. назад), раз в {} дн. (по датам приходов), "
              "товаров {}, сам поднимал цену за год на {} тов., в последней партии дороже прошлой {} тов., "
              "расчёты по отметкам учёта: {}".format(
                  r["name"][:40], r["bought"]["fmt"], r["share"]["fmt"], r["deliveries"], r["last_date"],
                  r["days_since"] if r["days_since"] is not None else "—", r["avg_gap"]["fmt"], r["items"],
                  r["price_up_year"], r["price_up"], raschet))
elif what == "prices":
    print(p["qimmat"]["text"])
    # Сверху — где переплатили больше денег; похожие на ошибку прихода в конце.
    for r in p["qimmat"]["rows"][:20]:
        print("  {} ({}): {} → {} (+{}%, на партии сверху {}), {} → {}{}".format(
            r["name"], r["supplier"], r["prev"]["fmt"], r["last"]["fmt"], r["pct"]["fmt"], r["extra"]["fmt"],
            r["prev_date"], r["last_date"], " — похоже на ошибку прихода" if r["suspect"] else ""))
    print(p["ref"]["text"])
    for r in p["ref"]["rows"][:20]:
        print("  {}: мин {} у {}, последняя {} (+{}%), закупок {}".format(
            r["name"], r["min"]["fmt"], r["supplier_min"], r["last"]["fmt"], r["over"]["fmt"], r["n"]))
elif what == "debts" and p["dolgi"].get("empty"):
    # Считать не из чего — note говорит почему (pages.build): пустые
    # «мы должны — и нам должны —» читались бы как «никто не должен».
    print(p["dolgi"]["note"])
elif what == "debts":
    d = p["dolgi"]
    print(d["note"])
    print("Итог после зачёта: мы должны {} ({} пост.), поставщики должны нам {} ({} пост.).".format(
        d["unpaid_total"]["fmt"] if d.get("kind") != "ox" else d["billz_total"]["fmt"],
        d.get("we_n", 0), d["owed_total"]["fmt"], d.get("owed_n", 0)))
    if d.get("check_n"):
        print("Под вопросом — {} ({} зак.), в итоги и зачёт не входит: оплатили без приёмки или вернули весь "
              "заказ после оплаты. Долгом поставщика это не называй — сначала проверить.".format(
                  d["check_total"]["fmt"], d["check_n"]))
    if d.get("kind") != "ox" and d["by_supplier"]:
        # По поставщику обе стороны и итог: «мы должны 30 и он нам 50» —
        # это «он должен нам 20». Говори итог, стороны — если спросят.
        print("По поставщикам:")
        for r in d["by_supplier"]:
            itog = {"we": "мы должны {}", "they": "он должен нам {}"}.get(r["side"], "квиты{}")
            chk = (r.get("check") or {}).get("raw") or 0
            print("  {}: по заказам мы должны {}, он нам {} → итог: {}{}".format(
                r["supplier"], r["we"]["fmt"], r["they"]["fmt"],
                itog.format(r["net"]["fmt"] if r["side"] else "") if r["side"] or not chk else "точных долгов нет",
                "; под вопросом {}".format(r["check"]["fmt"]) if chk else ""))
    print("По заказам:" if d.get("kind") != "ox" else "По поставщикам:")
    # У OX поля строки те же, что у учёта, а смысл другой (pages.build):
    # paid — просрочено, left — старше 90 дней, order — число накладных.
    # Здесь база из учёта, ветка ox — на случай базы из OX.
    for r in d["rows"]:
        if d.get("kind") == "ox":
            print("  {}: долг {}, накладных {}, самая старая с {} ({} дн.), просрочено {}, старше 90 дн. {}".format(
                r["supplier"], r["sum"]["fmt"], r["order"], r["date"], r["days"], r["paid"]["fmt"], r["left"]["fmt"]))
        else:
            print("  {} · {} · {}: сумма {}{}, оплачено {}, {} {} — {}, {} дн.".format(
                r["supplier"], r["date"], r["order"], r["sum"]["fmt"],
                ", вернули товаром {}".format(r["returned"]["fmt"]) if (r["returned"]["raw"] or 0) > 0 else "",
                r["paid"]["fmt"], "под вопросом" if r.get("vopros") else
                "он должен нам" if r["side"] == "they" else "мы должны", r["left"]["fmt"],
                r["why_t"], r["days"]))
    # Сроки оплаты назначает человек в дашборде (db/sroki.py), агент — нет.
    sroki = d.get("sroki") or {}
    if sroki:
        print("Сроки оплаты — назначил человек в дашборде, напоминание в группу за {} дн. до срока:".format(
            d.get("za_dney")))
        for name, s in sorted(sroki.items(), key=lambda kv: (kv[1]["iso"], kv[0])):
            print("  {}: до {} — {}; осталось заплатить {} из {}{}{}".format(
                name, s["date"], s["stadiya_t"], s["ostalos"]["fmt"], s["summa"]["fmt"],
                ", после назначения закрыли {}".format(s["oplacheno"]["fmt"]) if (s["oplacheno"]["raw"] or 0) > 0 else "",
                " — {}".format(s["primechanie"]) if s["primechanie"] else ""))
    else:
        print("Сроков оплаты никто не назначал. Назначает человек в дашборде: «Долги» → карточка поставщика.")
    opl = sorted(((name, x) for name, xs in (d.get("oplaty") or {}).items() for x in xs),
                 key=lambda nx: nx[1]["iso"], reverse=True)
    if opl:
        print("Последние оплаты:")
        for name, x in opl[:15]:
            print("  {} · {}: {} {}{}".format(x["date"], name, x["kak_t"], x["summa"]["fmt"],
                                             ", накладная {} от {}".format(x["doc"], x["doc_date"]) if x["doc"] else ""))
    if d.get("oplaty_note"):
        print(d["oplaty_note"])
    if d.get("kind") == "ox":
        for r in d["by_supplier"]:
            if r["side"] == "they":
                print("  {}: наш аванс {} — он должен нам".format(r["supplier"], r["they"]["fmt"]))
