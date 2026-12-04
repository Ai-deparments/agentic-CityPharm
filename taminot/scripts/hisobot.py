#!/usr/bin/env python
"""Расписание отчётов из группы: что уходит, во сколько, включить, выключить.

Importers: никто. Зовёт главный агент через ask.sh hisobot, когда человек
в группе просит поменять отчёты. Просьба клиента 27.10: «во сколько какой
отчёт будет приходить, какой отчёт присылать — не через дашборд, а через
группу».

    ask.sh hisobot                         что и во сколько уходит
    ask.sh hisobot set ertalab 08:30 --kto "Ism"   поменять время
    ask.sh hisobot off tushlik --kto "Ism"         не присылать (время остаётся своё)
    ask.sh hisobot on tushlik --kto "Ism"          снова присылать в своё время
    ask.sh hisobot reset kechki --kto "Ism"        вернуть время из файла настроек

ask.sh jadval … — то же самое (просьба 28.10: «чтобы агент тоже мог менять»).
Вкл/выкл — флаг рядом со временем (web/nastroyki.py vklyuchen): тот же
переключатель, что в дашборде «Правила» → «Jadval».

Свои отчёты (scripts/hisobotlar.py) — состав, время, дни, формат:

    ask.sh hisobot bloklar                         из каких разделов можно собрать
    ask.sh hisobot yangi --nom "ABC" --vaqt 13:00 --bloklar abc --format excel --kto "Ism"
           [--kunlar du,chor,ju | ish-kunlari] [--top 20] [--til ru] [--kim tahlilchi] [--sarlavha "..."]
    ask.sh hisobot ozgartir abc --vaqt 14:00 --bloklar abc,dead --kto "Ism"
    ask.sh hisobot off abc --kto "Ism" / on abc / set abc 15:00
    ask.sh hisobot ochir abc --kto "Ism"           удалить
    ask.sh hisobot korish abc                      собрать и показать, НЕ отправляя
    ask.sh hisobot yubor abc                       отправить в группу сейчас

Пишет туда же, куда раздел «Правила» дашборда (web/nastroyki.py izmenit):
те же границы, тот же журнал logs/settings_changes.jsonl с именем того,
кто попросил. scripts/raspisanie.py читает время на каждом запуске —
поменяли здесь, следующая минута уже по-новому.
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

sys.path.insert(0, os.path.join(ROOT, "scripts"))

import hisobotlar as HB                                # noqa: E402
from src.taminot.web import nastroyki as N            # noqa: E402
from src.taminot.web.state import settings            # noqa: E402

# ключ настройки, кто пишет, слова, по которым человек его называет
PUNKTY = (
    ("report_morning", "Tahlilchi", ("ertalab", "ertalabki", "utro", "utrenniy", "morning")),
    ("report_noon", "Kuzatuvchi", ("tushlik", "obed", "obedenniy", "noon")),
    ("report_evening", "Boshliq", ("kechki", "kechqurun", "vecher", "vecherniy", "evening")),
    ("majlis_time", "Boshliq", ("majlis", "mazhlis")),
    ("napominanie_time", "Narxchi", ("tolov", "to'lov", "muddat", "sroki", "napominanie", "eslatma")),
    ("sync_time", "—", ("sync", "yuklash", "vygruzka")),
)
SLOVA = {w: k for k, _, ws in PUNKTY for w in ws + (k,)}


def klyuch(slovo: str) -> str:
    k = SLOVA.get(slovo.strip().lower())
    if not k:
        raise SystemExit("Не понял, какой отчёт: «{}». Есть: {}".format(
            slovo, ", ".join(ws[0] for _, _, ws in PUNKTY)))
    return k


def vklyucheno():
    """Включено ли само расписание (raspisanie.sh --on). Выключено — время
    можно менять, но в группу ничего не уйдёт: включает только человек."""
    import subprocess
    try:
        if sys.platform.startswith("linux"):
            r = subprocess.run(["systemctl", "--user", "is-active", "taminot-raspisanie.timer"],
                               capture_output=True, text=True, timeout=10)
            return r.stdout.strip() == "active"
        r = subprocess.run(["launchctl", "list", "uz.citypharm.taminot.raspisanie"],
                           capture_output=True, text=True, timeout=10)
        return r.returncode == 0
    except Exception:
        return None


def spisok(client: str, root=None) -> str:
    base = settings(client, override=False, root=root)
    cfg = settings(client, root=root)
    stroki = []
    for k, kto, ws in PUNKTY:
        if k == "sync_time" and cfg.get("source") != "ox":
            continue          # Billz выгружается своим таймером раз в 2 часа, не по расписанию
        lab = N.TEKST[k][0]
        cur = N.bazovoe(cfg, k)
        po_umolch = N.bazovoe(base, k)
        if not cur or cur == N.VYKL:
            sost = "o'chiq / выкл."
        elif not N.vklyuchen(cfg, k):
            sost = "o'chiq / выкл. ({})".format(cur)
        else:
            sost = str(cur)
        hvost = "" if cur == po_umolch else "  (в файле настроек {})".format(po_umolch or "—")
        stroki.append("{:<8} {:<34} {:<15} пишет {}{}".format(ws[0], lab[0] + " / " + lab[1], sost, kto, hvost))
    svoi = HB.chitat(client, root)
    stroki.append("")
    stroki.append("O'z hisobotlari / свои отчёты:" if svoi else
                  "O'z hisobotlari yo'q / своих отчётов нет (hisobot yangi ...)")
    stroki += ["  " + HB.opisanie(r) for r in svoi]
    v = vklyucheno()
    if v is False:
        stroki.append("")
        stroki.append("ВНИМАНИЕ: расписание сейчас выключено — по времени ничего не уходит. "
                      "Включает только ответственный (raspisanie.sh --on). / Jadval o'chiq.")
    return "\n".join(stroki)


def _polya(a) -> dict:
    return {"nom": a.nom, "vaqt": a.vaqt, "bloklar": a.bloklar, "kunlar": a.kunlar, "format": a.format,
            "top": a.top, "til": a.til, "kim": a.kim, "sarlavha": a.sarlavha}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("deystvie", nargs="?", default="list",
                    choices=("list", "set", "time", "off", "on", "reset", "bloklar", "yangi", "ozgartir",
                             "ochir", "korish", "yubor"))
    ap.add_argument("otchet", nargs="?")
    ap.add_argument("vremya", nargs="?")
    ap.add_argument("--kto", default="", help="кто в группе попросил — в журнал")
    for k in ("nom", "vaqt", "bloklar", "kunlar", "format", "top", "til", "kim", "sarlavha"):
        ap.add_argument("--" + k, default=None)
    ap.add_argument("--client", default=os.environ.get("CLIENT", "citypharm"))
    ap.add_argument("--db", default=os.environ.get("TAMINOT_DB") or os.path.join(ROOT, "data", "taminot.db"))
    ap.add_argument("--root", default=None, help=argparse.SUPPRESS)   # тесты: чужая папка настроек
    a = ap.parse_args(argv)
    if a.deystvie == "time":          # ask.sh jadval time ОТЧЁТ ЧЧ:ММ
        a.deystvie = "set"
    if a.deystvie == "list":
        print(spisok(a.client, a.root))
        return 0
    if a.deystvie == "bloklar":
        for k, (ru, uz, xl) in HB.BLOKLAR.items():
            print("{:<10} {} / {}{}".format(k, uz, ru, "  [excel ham bo'ladi]" if xl else ""))
        print("\nformat: matn | excel | ikkalasi;  kunlar: har-kuni | ish-kunlari | du,se,chor,pay,ju,sha,yak;"
              "  kim: " + ", ".join(HB.AGENTY))
        return 0
    try:
        if a.deystvie in ("korish", "yubor"):
            r = HB.nayti(a.client, a.otchet, a.root)
            cfg = settings(a.client, root=a.root)
            if a.deystvie == "korish":
                tekst, fayly = HB.sobrat(r, a.db, cfg)
                print(tekst or "Hozir aytadigan narsa yo'q — hisobot bo'sh, yuborilmaydi.")
                for p, podp in fayly:
                    print("fayl: {} — {}".format(os.path.relpath(p, ROOT), podp))
                return 0
            chat = (cfg.get("majlis") or {}).get("chat_id")
            if not chat:
                raise SystemExit("Нет majlis.chat_id в настройках — некуда слать")
            print(HB.otpravit(r, a.db, cfg, chat))
            return 0
        if not a.kto.strip():
            raise SystemExit("Нужно --kto «имя того, кто попросил»: правка идёт в журнал с именем")
        kto = "{} (guruh)".format(a.kto.strip()[:60])
        if a.deystvie == "yangi":
            r = HB.yangi(a.client, _polya(a), kto, a.root)
            print("OK, yangi hisobot: " + HB.opisanie(r))
        elif a.deystvie == "ozgartir":
            r = HB.ozgartir(a.client, a.otchet, _polya(a), kto, a.root)
            print("OK: " + HB.opisanie(r))
        elif a.deystvie == "ochir":
            r = HB.ochir(a.client, a.otchet, kto, a.root)
            print("OK, o'chirildi / удалён: " + r["id"])
        elif a.otchet and a.otchet.strip().lower() not in SLOVA:
            # set / off / on у своего отчёта
            if a.deystvie == "set":
                r = HB.ozgartir(a.client, a.otchet, {"vaqt": a.vremya}, kto, a.root)
            elif a.deystvie in ("off", "on"):
                r = HB.ozgartir(a.client, a.otchet, {"yoqilgan": a.deystvie == "on"}, kto, a.root)
            else:
                raise SystemExit("reset — только у встроенных отчётов; свой: hisobot ozgartir")
            print("OK: " + HB.opisanie(r))
        else:
            if not a.otchet:
                raise SystemExit("Какой отчёт? Например: hisobot {} ertalab ...".format(a.deystvie))
            k = klyuch(a.otchet)
            if a.deystvie == "set":
                if not a.vremya:
                    raise SystemExit("Во сколько? Например: hisobot set {} 08:30".format(a.otchet))
                r = N.izmenit(a.client, k, a.vremya, kto, root=a.root)
            elif a.deystvie in ("off", "on"):
                # флаг, а не время «off»: включили снова — уходит в своё время
                N.izmenit(a.client, k + N.VKL, a.deystvie == "on", kto, root=a.root)
            else:   # reset — вернуть время из файла настроек
                N.izmenit(a.client, k, None, kto, root=a.root)
            cfg = settings(a.client, root=a.root)
            v = N.bazovoe(cfg, k)
            on = N.vklyuchen(cfg, k)
            print("OK: {} → {}{}".format(N.TEKST[k][0][0], "вкл." if on else "выкл.",
                                         ", " + v if v and v != N.VYKL else ""))
            if a.deystvie == "on" and not on:
                print("В файле настроек у этого отчёта времени нет — задай: hisobot set {} ЧЧ:ММ".format(a.otchet))
    except (N.Otkaz, HB.Otkaz) as e:
        raise SystemExit("Не принято: {} / {}".format(e.ru, e.uz))
    print()
    print(spisok(a.client, a.root))
    return 0


if __name__ == "__main__":
    sys.exit(main())
