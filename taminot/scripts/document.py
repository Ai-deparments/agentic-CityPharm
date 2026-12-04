"""Собрать заявку на закупку из утреннего расчёта.

Importers: никто. Запускается руками и из src/taminot/web/server.py
по кнопке «Тасдиқлаш»:

    .venv/bin/python scripts/document.py --db data/taminot.db
    .venv/bin/python scripts/document.py --supplier "DJI" --limit 5
    .venv/bin/python scripts/document.py --lang uz
    .venv/bin/python scripts/document.py --postavshik   заказ поставщику

Делает три файла в data/documents/: .html, .pdf, .xlsx.
Наружу ничего не отправляет — закон 3 CLAUDE.md. Файл отдаётся человеку,
он сам решает, что с ним делать.
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.taminot.core.order import terms                   # noqa: E402
from src.taminot.jobs import analyze                       # noqa: E402
from src.taminot.render.document import (Party, build,     # noqa: E402
                                         render_all)
from src.taminot.web.state import settings                 # noqa: E402


def _party(block: dict, fallback_name: str) -> Party:
    block = block or {}
    return Party(name=block.get("name") or fallback_name,
                 inn=block.get("inn") or "",
                 address=block.get("address") or "",
                 phone=block.get("phone") or "")


def make(db: str, client: str = "citypharm", supplier: str = "",
         limit: int = 0, out_dir: str = "", lang: str = "",
         for_supplier: bool = False) -> dict:
    cfg = settings(client)
    doc_cfg = cfg.get("document") or {}
    out_dir = out_dir or os.path.join(ROOT, "data", "documents")
    lang = (lang or doc_cfg.get("lang") or "ru").lower()

    lead, safety, cover = terms(cfg)
    rep = analyze.morning_order(db, lead, safety, cover, limit=limit or 10)
    rows = rep.rows[:limit] if limit else rep.rows
    if not rows:
        return {"rows": 0, "text": rep.text, "files": {}}

    doc = build(
        rows,
        buyer=_party(doc_cfg.get("buyer"), client),
        supplier=_party(doc_cfg.get("default_supplier"),
                        supplier or "________________"),
        out_dir=out_dir,
        lead_days=lead,
        demo=os.path.exists(db + ".demo"),
        lang=lang, for_supplier=for_supplier,
        note=(
            "Miqdorlar partiya kelgandan keyin {} kunga yetishi uchun, "
            "{} kunlik zaxira bilan olingan.".format(
                cover, safety)
            if lang == "uz" else
            "Количества рассчитаны на покрытие {} дн. после прихода "
            "с учётом страхового запаса {} дн.".format(
                cover, safety)))
    if supplier:
        doc.supplier = Party(name=supplier)
    # Шапка и подписи из конфига — только для языка этого конфига.
    # Иначе узбекский бланк вышел бы с русским «ЗАЯВКА НА ЗАКУПКУ»:
    # в конфиге клиента они записаны по-русски, и перебили бы словарь.
    # Заказ поставщику — свой бланк, конфиг внутренней заявки ему не указ.
    svoy = (lang == (doc_cfg.get("lang") or "ru").lower()
            and not for_supplier)
    if svoy and doc_cfg.get("kind"):
        doc.kind = doc_cfg["kind"]
    if svoy and doc_cfg.get("signers"):
        doc.signers = list(doc_cfg["signers"])

    files = render_all(doc, out_dir)
    files["json"] = save_items(out_dir, doc.number, rows, for_supplier)
    return {"rows": len(rows), "number": doc.number, "total": doc.total,
            "files": files, "doc": doc, "text": rep.text, "items": rows}


# Номер бумаги приходит из нажатия кнопки, то есть из Telegram. Без
# проверки «TA-…/../…» открыл бы файл за пределами data/documents/.
NOMER = r"(TA|ZP)-\d{8}-\d{2,3}"


def save_items(out_dir: str, number: str, rows: list, for_supplier: bool) -> str:
    """Состав бумаги рядом с её PDF — для кнопки «Утвердить заявку».

    24.10 заявка, собранная в чате, уходила без кнопки: записать заказ
    умела только кнопка мажлиса, а она собирает бумагу заново. Здесь
    лежит ровно то, что напечатано, чтобы утверждали именно это.
    """
    path = os.path.join(out_dir, number + ".json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"number": number, "day": datetime.date.today().isoformat(),
                   "for_supplier": for_supplier,
                   "items": [{"id": str(r["id"]), "name": r.get("name") or "",
                              "order_qty": int(r["order_qty"]),
                              # цена штуки — та, что напечатана в бланке
                              "price": str(r["price"]) if r.get("price") not in (None, "") else "",
                              "cost_total": str(r["cost_total"])} for r in rows]},
                  fh, ensure_ascii=False, indent=1)
    return path


def load_items(number: str, out_dir: str = "") -> dict | None:
    """Состав бумаги по номеру; None — номер чужой или бумаги нет."""
    if not re.fullmatch(NOMER, number or ""):
        return None
    path = os.path.join(out_dir or os.path.join(ROOT, "data", "documents"), number + ".json")
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=os.path.join(ROOT, "data", "taminot.db"))
    ap.add_argument("--client", default=os.environ.get("CLIENT", "citypharm"))
    ap.add_argument("--supplier", default="")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--out", default="")
    ap.add_argument("--lang", default="", choices=["", "ru", "uz"],
                    help="язык бланка; по умолчанию из конфига клиента")
    ap.add_argument("--postavshik", action="store_true",
                    help="заказ поставщику: без основания расчёта, "
                         "упущенной прибыли и внутренних примечаний")
    a = ap.parse_args()

    r = make(a.db, a.client, a.supplier, a.limit, a.out, a.lang,
             for_supplier=a.postavshik)
    if not r["rows"]:
        print("Заказывать нечего — документ не нужен.")
        print(r["text"])
        sys.exit(0)

    print("{}  —  {} позиций".format(r["number"], r["rows"]))
    for kind, path in r["files"].items():
        print("  {:<5} {}".format(kind, path or "не собрался"))
