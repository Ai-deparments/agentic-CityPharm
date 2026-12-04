"""Where the payroll sheet's "Kartada" (paid to the bank card) comes from: a 1C adapter.

There is no 1C connection yet (owner 20.11: "доступа к 1С нет"), so the source in force is `DemoOneC`: a plausible,
repeatable card amount per person and month (the official part of the pay, a stable share of what the person gets,
rounded to 10 000 so'm, never more than it), marked `source: "1c_demo"` everywhere it is shown — the page says
"1C: demo", the finance API carries the source. A real adapter replaces `source()` (same `card_amounts` call), and a
value typed or imported on the page (SheetCell, source "manual" / "1c") always wins over the adapter.

Set `HR_ONEC_MODE=off` in the environment to show "no 1C data" instead of demo amounts.
"""

from __future__ import annotations

import hashlib
import os
from datetime import date
from typing import Dict, Iterable, Optional, Tuple


class OneCSource:
    name = "1c"

    def card_amounts(self, month: date, people: Iterable[Tuple[int, int]]) -> Dict[int, Optional[int]]:
        """{employee id: whole so'm paid to the card, or None when 1C has nothing} for (employee id, qoʻlga) pairs."""
        raise NotImplementedError


class NoOneC(OneCSource):
    name = "none"

    def card_amounts(self, month, people):
        return {emp_id: None for emp_id, _ in people}


class DemoOneC(OneCSource):
    """Demo: 55–75 % of the person's total (a share fixed per person), rounded down to 10 000 so'm."""
    name = "1c_demo"

    def card_amounts(self, month, people):
        out: Dict[int, Optional[int]] = {}
        for emp_id, total in people:
            if total <= 0:
                out[emp_id] = 0
                continue
            seed = int(hashlib.sha256(f"age-1c:{emp_id}".encode()).hexdigest()[:8], 16)
            share = 55 + seed % 21                                   # 55..75 %, the same every month
            out[emp_id] = min(total, (total * share // 100) // 10_000 * 10_000)
        return out


def source() -> OneCSource:
    mode = os.environ.get("HR_ONEC_MODE", "demo").strip().lower()
    return NoOneC() if mode == "off" else DemoOneC()
