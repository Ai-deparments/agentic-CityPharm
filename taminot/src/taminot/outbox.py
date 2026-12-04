"""Единственная дверь наружу: письмо поставщику, сообщение в чужой чат.

Importers: scripts/zakaz.py (pismo), tests.

Закон 3: в MVP агент наружу не пишет вообще. Поэтому дверь закрыта
всегда, а разница только в том, что пишется в журнал:

    dry_run (по умолчанию, или DRY_RUN=1) — «отправил бы», текст в журнале
    без dry_run                            — отказ, тоже в журнале

Готовый текст возвращается вызвавшему — его отдают снабженцу, и
отправляет человек. Открыть дверь — отдельное решение заказчика и
отдельный код с отдельным тестом, а не переключатель в настройках.

Тест 20 ТЗ: DRY_RUN=1 → ни одного исходящего, все действия в audit_log.
"""
from __future__ import annotations

import os
from typing import Dict, Optional

from .db.orders import audit


def dry_run(cfg: Dict) -> bool:
    env = os.environ.get("DRY_RUN")
    if env is not None:
        return env.strip() not in ("0", "false", "no", "")
    return bool(cfg.get("dry_run", True))


def send(con, cfg: Dict, channel: str, to: str, subject: str, body: str,
         order_id: Optional[int] = None, actor: Optional[int] = None) -> Dict:
    dry = dry_run(cfg)
    audit(con, "outbox_dry_run" if dry else "outbox_blocked", actor, order_id,
          after={"channel": channel, "to": to, "subject": subject, "body": body[:4000]})
    con.commit()
    return {"sent": False, "dry_run": dry, "text": body,
            "reason": ("черновой режим: ничего не ушло, текст в журнале — отдайте его человеку"
                       if dry else
                       "агент наружу не пишет (закон 3): отправляет человек, текст в журнале")}
