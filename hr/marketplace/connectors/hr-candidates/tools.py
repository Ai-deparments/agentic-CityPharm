"""HR module — candidates: answers the candidates contract (marketplace/capabilities/candidates.yaml) from the HR
module's own recruiting tables in the company's database, only through hrapp/apps/hr/recruitment/yollash/agent_view.py
(decisions/018).

HR_CANDIDATES_MODE=mock   the contract's demo answers, marked "demo": true.
HR_CANDIDATES_MODE=real   the company's own tables: the engine binds this connector to the company's database (bind).
                          Outside the running company: "unavailable" — never demo data.

A candidate is a reference (K-12): never a name, a contact, an age, a sex or the candidate's own words. Only reads:
hiring and rejecting are a person's button on the web.
"""

from __future__ import annotations

import os
from typing import Any, Dict, Optional

from hrapp import contracts
from hrapp.apps.hr.recruitment.yollash import agent_view

MODE = os.environ.get("HR_CANDIDATES_MODE", "mock")


def bind(store, company_dir=None) -> None:
    """The engine's call (runtime/connectors.py): the company's database."""
    agent_view.bind(store)


def pipeline_summary(vacancy: str = "") -> Dict[str, Any]:
    if MODE != "real":
        return contracts.demo("candidates", "pipeline_summary")
    return agent_view.pipeline_summary(vacancy)


def candidate_list(vacancy: str = "", pool: str = "", min_score: Optional[float] = None, limit: int = 10) -> Dict[str, Any]:
    if MODE != "real":
        return contracts.demo("candidates", "candidate_list")
    return agent_view.candidate_list(vacancy, pool, min_score, limit)


def candidate_detail(ref: str = "") -> Dict[str, Any]:
    if MODE != "real":
        return contracts.demo("candidates", "candidate_detail")
    return agent_view.candidate_detail(ref)


TOOLS: Dict[str, Any] = {"pipeline_summary": pipeline_summary, "candidate_list": candidate_list,
                         "candidate_detail": candidate_detail}
