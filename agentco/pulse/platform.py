"""The platform's own blocks on the owner's page (docs/business-home.md): what the AI cost today against the daily
budget, approvals waiting more than a day in some department (for the owner to know, not to decide), and answers the
platform could not verify today. Read from the company's database, never from an outside system."""

from __future__ import annotations

import time
from datetime import datetime
from typing import Any, Dict, List, Tuple

from ..schema import PulseBlock

DAY = 86400

PLATFORM_BLOCKS: List[PulseBlock] = [
    PulseBlock(id="platform.ai_cost_today", name={"en": "AI cost today", "uz": "Bugungi AI xarajati"}, tool="platform",
               unit="money", good="none", slot="second", every=15),
    PulseBlock(id="platform.approvals_waiting", tool="platform", good="down", slot="attention", attention_when="> 0",
               name={"en": "Approvals waiting over a day", "uz": "Bir kundan ortiq kutayotgan tasdiqlar"}, every=30),
    PulseBlock(id="platform.unverified_answers", tool="platform", good="down", slot="attention", attention_when="> 0",
               name={"en": "Answers that could not be checked", "uz": "Tekshirib bo'lmagan javoblar"}, every=15),
]


def _counts(labels: List[str]) -> List[Dict[str, Any]]:
    tally: Dict[str, int] = {}
    for label in labels:
        tally[label] = tally.get(label, 0) + 1
    return [{"label": k, "value": float(v)} for k, v in sorted(tally.items(), key=lambda kv: -kv[1])]


def platform_value(engine, block_id: str, now: datetime) -> Tuple[Any, List[Dict[str, Any]]]:
    """(value, breakdown) of one platform block."""
    store = engine.store
    if block_id == "platform.ai_cost_today":
        return ({"USD": round(float(store.spent_today()), 4)},
                [{"label": "budget", "value": {"USD": float(engine.budget)}}])
    if block_id == "platform.approvals_waiting":
        old = [a for a in store.pending_approvals() if time.time() - float(a.get("ts") or time.time()) > DAY]
        departments = [str((engine.agents.get(a.get("agent")) or {}).get("department") or a.get("agent") or "") for a in old]
        return float(len(old)), _counts(departments)
    if block_id == "platform.unverified_answers":
        from ..apps.monitor.models import QuestionAnswer
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        with store.using():
            rows = store.manager(QuestionAnswer).flagged_per_agent(start)
        names = {a: str((engine.agents.get(a) or {}).get("name") or a) for a in (r["agent"] for r in rows)}
        breakdown = [{"label": names[r["agent"]], "value": float(r["n"])} for r in sorted(rows, key=lambda r: -r["n"])]
        return float(sum(r["n"] for r in rows)), breakdown
    raise KeyError(block_id)
