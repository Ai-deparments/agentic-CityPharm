"""No licenses: the HR app is the company's own install. The engine still asks the same questions (Gate.check before a
run, the daily reminder), and every answer is "open" — kept so the engine's code stays as it was."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

STOP_CODES = {"ended": "license_ended", "not_covered": "license_not_covered", "missing": "license_invalid",
              "invalid": "license_invalid"}


class LicenseError(ValueError):
    def __init__(self, message: str, code: str):
        super().__init__(message)
        self.code = code


class LicenseStop(RuntimeError):
    """Never raised here (no licenses); kept for the engine's and the fronts' `except` clauses."""

    def __init__(self, code: str, **values: Any):
        super().__init__(f"not allowed ({code})")
        self.code, self.values = code, values


def enforced() -> bool:
    return False


def for_company(company_dir: Path, company_id: str) -> Tuple[Optional[Any], Dict[str, Any]]:
    """(None, {}): no license applies to the plan."""
    return None, {}


def message(key: str, lang: str, values: Dict[str, Any]) -> str:
    return key


class Gate:
    """Always open."""

    def __init__(self, company_dir: Optional[Path], company_id: str):
        self.license = None
        self.error = None
        self.contact = ""

    @property
    def on(self) -> bool:
        return False

    def refresh(self) -> None:
        return None

    def check(self, agent_id: Optional[str] = None, today: Optional[date] = None) -> None:
        return None

    def stopped(self, today: Optional[date] = None) -> bool:
        return False

    def reminder(self, today: Optional[date] = None) -> Optional[Tuple[str, Dict[str, Any]]]:
        return None
