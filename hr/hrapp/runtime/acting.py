"""The write call running now, and on whose word (docs/integrations.md → Rules): the engine sets it around every write
tool it runs — an approved call (Engine.run_approved: the agent that asked, the approval's number, who approved it,
when it was asked on the company's clock, and the language of the person who approved, who reads the outcome) or one an
agent with authority "auto" may make itself — so a connector that writes to the company's own database can record who
made a change (the staff list's working hours: `changed_by`) and refuse what time has overtaken (a change of hours "from
today" approved after that day). Names and numbers only. Outside such a call (a test, `hrapp check`) there is none.
"""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date, datetime
from typing import Any, Dict, Iterator, Optional

_CALL: ContextVar[Optional[Dict[str, Any]]] = ContextVar("hrapp_write_call", default=None)


def current() -> Optional[Dict[str, Any]]:
    """{agent, approval (its id, or None), decided_by, asked (a naive datetime on the company's clock), lang (or
    None each)} of the write call running now, or None."""
    return _CALL.get()


def by(default: str = "agent") -> str:
    """Who a change is made by, as a record keeps it: "agent:hr.head approval #12", "agent:hr.head", or `default`;
    with " по слову <who>" when the call names the person whose word it is (hr-desk:hr_api)."""
    call = current()
    if not call or not call.get("agent"):
        return default
    return (f"agent:{call['agent']}" + (f" approval #{call['approval']}" if call.get("approval") else "")
            + (f" по слову {call['word']}" if call.get("word") else ""))


def asked_on() -> Optional[date]:
    """The company's day the approved call running now was asked for; None outside an approved call."""
    call = current()
    asked = (call or {}).get("asked")
    return asked.date() if isinstance(asked, datetime) else None


def language(default: Optional[str] = None) -> Optional[str]:
    """The language of the person who approved the call running now (what they read of its outcome), else `default`."""
    return (current() or {}).get("lang") or default


@contextmanager
def calling(agent: str, approval: Optional[int] = None, decided_by: Optional[str] = None,
            asked: Optional[datetime] = None, lang: Optional[str] = None, word: Optional[str] = None) -> Iterator[None]:
    """`word`: the person whose request this is (by() names them), when the tool knows it."""
    token = _CALL.set({"agent": str(agent), "approval": approval, "decided_by": decided_by, "asked": asked, "lang": lang,
                       **({"word": str(word)} if word else {})})
    try:
        yield
    finally:
        _CALL.reset(token)
