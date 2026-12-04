"""What this conversation is about (2026-12-01): the people and things HR's agent just opened, so «unga eslatib qoʻy»,
«unga yoz», «rad et» right after «Jasur Pulatov bilan suhbat nima boʻldi?» mean Jasur (K-196) — on 01.12 the agent
answered «bitta eslatib qoʻychi» with «Nimani eslatay?».

Each time an hr-desk tool opens one record (hr_find with one match, hr_candidate, write_to_candidate, a card update,
an employee's page) or the agent's answer names a K-number, that record goes to the front of this person's focus. The
package's context hook puts one line before every question of theirs:

    Hozirgi suhbat: K-196 Jasur Pulatov — nomzod, «IT texnik yordam», bosqich Ariza, xabar yuborilgan, javob yoʻq.

Kept in this process's memory, not in a table, for three reasons: the focus is about the last minutes of one chat,
like the router's own memory of a chat's last exchanges (runtime/routing.py), and a restart forgetting it costs one
extra «kimni?»; a name of a person would otherwise be written to one more table with its own retention; and the
runtime is one process per company, the only one that runs the tools and the context hook. Kept per PERSON, because
HR records are opened only in a private chat (full.access refuses a group), and a private chat is one person; at most
FOCUS records each, forgotten after TTL seconds without a mention.

The line is built fresh from the database each time (the stage may have changed), only for someone who may still read
recruiting (full.access): for anybody else the line is never made. Names in it are given to the question's masker
(Engine.masker) first, so the model sees the same placeholder the tool answers gave it.
"""

from __future__ import annotations

import re
import threading
import time
from typing import Any, Dict, Hashable, List, Optional, Tuple

TTL = 2 * 3600               # seconds without a mention, then the record is forgotten
FOCUS = 3                    # records kept per person; the first is «the one» a bare «unga» means
_K = re.compile(r"(?<![\w])[KК]\s*-\s*(\d{1,9})(?![\w])")


class Focus:
    """Each person's last opened records: [(kind, id, when)], newest first. Thread-safe; in memory only."""

    def __init__(self, ttl: float = TTL, size: int = FOCUS) -> None:
        self.ttl, self.size = ttl, size
        self._lock = threading.Lock()
        self._people: Dict[Hashable, List[Tuple[str, int, float]]] = {}

    def add(self, key: Optional[Hashable], kind: str, rid: Any, now: Optional[float] = None) -> None:
        try:
            rid = int(rid)
        except (TypeError, ValueError):
            return
        if key is None or kind not in ("candidate", "employee", "staff", "vacancy", "office"):
            return
        now = time.time() if now is None else now
        with self._lock:
            kept = [x for x in self._people.get(key, []) if (x[0], x[1]) != (kind, rid) and now - x[2] <= self.ttl]
            self._people[key] = [(kind, rid, now)] + kept[: self.size - 1]
            if len(self._people) > 2000:                       # a bound: the oldest person goes
                self._people.pop(next(iter(self._people)))

    def get(self, key: Optional[Hashable], now: Optional[float] = None) -> List[Tuple[str, int]]:
        if key is None:
            return []
        now = time.time() if now is None else now
        with self._lock:
            kept = [x for x in self._people.get(key, []) if now - x[2] <= self.ttl]
            if kept:
                self._people[key] = kept
            else:
                self._people.pop(key, None)
            return [(k, i) for k, i, _ in kept]

    def forget(self, key: Optional[Hashable]) -> None:
        with self._lock:
            self._people.pop(key, None)


def person_key(asker: Optional[Dict[str, Any]]) -> Optional[Hashable]:
    """Whose focus: a person asking in a private chat (a group never opens HR records, so it keeps no focus)."""
    if not asker or asker.get("in_group"):
        return None
    tid = asker.get("telegram_id")
    if tid:
        return ("tg", str(tid))
    name = str(asker.get("name") or "").strip()
    return ("name", name) if name else None


def k_numbers(text: Any) -> List[int]:
    return [int(m) for m in _K.findall(str(text or ""))]


# ------------------------------------------------------------------------------------------------- the line
STAGE_WORDS = {"uz": {"candidate": "nomzod", "reserve": "rezervda", "employee": "xodim", "vacancy": "vakansiya",
                      "office": "ofis", "stage": "bosqich", "sent": "xabar yuborilgan", "draft": "xabar tasdiq kutyapti",
                      "none": "unga hali yozilmagan", "answered": "javob bergan", "silent": "javob yoʻq",
                      "score": "ball", "invite": "taklif"}}


def _candidate_bits(c: Any) -> Tuple[str, str]:
    """(name, what) of a candidate for the line."""
    w = STAGE_WORDS["uz"]
    card = getattr(c, "card", None) if hasattr(c, "card") else None
    name = f"{c.first_name} {c.last_name}".strip()
    bits = [w["candidate"] if c.job_id else w["reserve"]]
    vac = c.job.title if c.job_id else (card.vacancy.title if card is not None and card.vacancy_id else "")
    if vac:
        bits.append(f"«{vac}»")
    if c.stage_id:
        bits.append(f"{w['stage']} {c.stage.name}")
    msgs = list(c.outreach.select_related("contact").order_by("-created_at")[:5])
    if any(m.sent_at for m in msgs):
        bits.append(w["sent"])
        bits.append(w["answered"] if any(m.contact_id and m.contact.replied_at for m in msgs) else w["silent"])
    elif msgs:
        bits.append(w["draft"])
    else:
        bits.append(w["none"])
    if card is not None and card.score is not None:
        bits.append(f"{w['score']} {card.score:g}/{card.score_max}")
    if card is not None and card.decision:
        bits.append(card.decision)
    return name, ", ".join(bits)


def describe(items: List[Tuple[str, int]], profiles: Any = None) -> List[Tuple[str, str, str]]:
    """[(ref, name, what)] of the focus's records that still exist (and that this asker may see: `profiles` for
    employees)."""
    from django.db.models import Count

    from hrapp.apps.hr.core.models import Office
    from hrapp.apps.hr.recruitment.models import Candidate, Job
    from hrapp.apps.staff.models import Employee
    w = STAGE_WORDS["uz"]
    out = []
    for kind, rid in items:
        if kind == "candidate":
            c = Candidate.objects.select_related("job", "stage", "card", "card__vacancy").filter(id=rid).first()
            if c is not None:
                name, what = _candidate_bits(c)
                out.append((f"K-{c.id}", name, what))
        elif kind == "employee" and profiles is not None:
            p = profiles.select_related("job_title", "department").filter(id=rid).first()
            if p is not None:
                job = p.job_title.name if p.job_title_id else ""
                out.append((f"X-{p.id}", f"{p.first_name} {p.last_name}".strip(),
                            ", ".join(x for x in (w["employee"], job, p.department.name if p.department_id else "") if x)))
        elif kind == "staff" and profiles is not None:
            e = Employee.objects.filter(id=rid).first()
            if e is not None:
                out.append((f"S-{e.id}", e.full_name, ", ".join(x for x in (w["employee"], e.position or "") if x)))
        elif kind == "vacancy":
            j = Job.objects.filter(id=rid).annotate(n=Count("candidates")).first()
            if j is not None:
                out.append((f"V-{j.id}", j.title, f"{w['vacancy']}, {j.status}, {j.n} nomzod"))
        elif kind == "office":
            o = Office.objects.filter(id=rid).first()
            if o is not None:
                out.append((f"O-{o.id}", o.name, w["office"]))
    return out


def line(described: List[Tuple[str, str, str]]) -> Optional[str]:
    """The context line: the first record is the one «u / unga / uni / eslatib qoʻy / rad et» means."""
    if not described:
        return None
    ref, name, what = described[0]
    text = f"Hozirgi suhbat: {ref} {name} — {what}."
    if len(described) > 1:
        text += " Undan oldin: " + "; ".join(f"{r} {n} ({w.split(',')[0]})" for r, n, w in described[1:]) + "."
    text += (" «u», «unga», «uni», «eslatib qoʻy», «yoz», «rad et», «ha» kabi qisqa xabar — boshqasi aytilmasa, shu "
             f"{ref} haqida: qayta soʻrama, shu bilan ishla.")
    return text
