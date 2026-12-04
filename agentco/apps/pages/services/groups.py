"""The Groups page (docs/fronts.md → Groups): the Telegram groups the company's bots were added to — waiting for
approval first — and what each may do: approved for one department (optionally one of its agents answers instead of
its head), blocked, or gone (the bot was removed). The bot answers in a group only once it is approved here (or in
Telegram by the owner, or with `agentco groups`), and there everyone, the owner included, may ask only that department.

company.yaml `groups:` is the one source of truth: agentco/groups.py writes it under the same lock as people.py, and the
running bots apply a change at once (they re-read the file). The groups linked in the terminal setup (a department's
`telegram_chat`) show as approved, "linked in setup"; a change made here gives them an entry of their own. Approving
tells the group in Telegram; blocking makes the bot leave it (both through the bot's token in the company's .env, never
shown). The server audits every change (`people.group_*`, views/groups.py). An approved group can also have a
package's feature switched on (`features:`: what that package's chat commands do there — attendance by check-in …):
the page lists the features the installed packages offer, on or off for each group (`people.group_feature`).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from agentco import groups as registry
from agentco.catalog import DEFAULT_MARKETPLACE, load_catalog
from agentco.resolver import _head, resolve
from agentco.schema import CompanyConfig, text_of
from agentco.setup_text import MESSAGES, text
from agentco.switch import read_company

ORDER = {"pending": 0, "approved": 1, "blocked": 2, "left": 3}


class GroupsError(Exception):
    def __init__(self, message: str, code: str, status: int = 400):
        super().__init__(message)
        self.code, self.status = code, status


class Groups:
    def __init__(self, company_dir: Path, marketplace: Path = DEFAULT_MARKETPLACE,
                 telegram: Optional[Callable[..., Any]] = None):
        self.company_dir = Path(company_dir)
        self.marketplace = Path(marketplace)
        self.telegram = telegram                        # tg_call(token, method, **params); tests give a fake

    # ---------------------------------------------------------------- reading
    def _company(self) -> Dict[str, Any]:
        return read_company(self.company_dir / "company.yaml")[1]

    def _plan(self, data: Dict[str, Any]):
        cat = load_catalog(self.marketplace, company_dir=self.company_dir)
        return cat, resolve(cat, CompanyConfig(**data))

    @staticmethod
    def _features(cat, plan, lang: str) -> List[Dict[str, Any]]:
        """The group features the installed packages offer: {id, name (in `lang`), package}."""
        out = []
        for pid in sorted(plan.packages):
            pkg = cat.packages.get(pid)
            for name, said in sorted((pkg.features if pkg else {}).items()):
                out.append({"id": name, "name": text_of(said, lang), "package": pid})
        return out

    def _choices(self, cat, plan, lang: str) -> Dict[str, Any]:
        """The installed departments with their agents (each copy apart: one copy can be a group's agent), and the
        Telegram bots with the departments each one reaches (whose head it reaches)."""
        departments = []
        for dept_id, dept in sorted(plan.departments.items(),
                                    key=lambda kv: (getattr(cat.departments.get(kv[0]), "number", 99), kv[0])):
            spec = cat.departments.get(dept_id)
            agents = [{"id": aid, "name": plan.agents[aid].name, "persona": plan.agents[aid].persona or ""}
                      for aid in dept.agents if plan.agents[aid].kind == "agent"]
            departments.append({"id": dept_id, "name": text_of(spec.name, lang) if spec else dept_id, "agents": agents})
        fronts = []
        for fid, f in plan.fronts.items():
            if f.get("type") != "telegram":
                continue
            reach = f.get("reach") or ["*"]
            fronts.append({"id": fid, "label": f.get("label") or fid,
                           "departments": [d["id"] for d in departments
                                           if self._reaches(plan, reach, d["id"])]})
        return {"departments": departments, "fronts": fronts}

    @staticmethod
    def _reaches(plan, reach: List[str], dept_id: str, agent: Optional[str] = None) -> bool:
        dept = plan.departments.get(dept_id)
        if dept is None or not dept.agents:
            return False
        answers = agent or _head(plan.agents, dept.agents)
        return "*" in reach or answers in reach

    def overview(self, lang: str) -> Dict[str, Any]:
        data = self._company()
        cat, plan = self._plan(data)
        choices = self._choices(cat, plan, lang)
        offered = self._features(cat, plan, lang)
        names = {d["id"]: d["name"] for d in choices["departments"]}
        labels = {f["id"]: f["label"] for f in choices["fronts"]}

        def agent_name(aid: Optional[str]) -> str:
            ra = plan.agents.get(aid or "")
            return (ra.name + (f" · {ra.persona}" if ra.persona and ra.persona != ra.name else "")) if ra else (aid or "")

        rows: List[Dict[str, Any]] = []
        listed = registry.listed(data)
        for g in listed:
            rows.append({"key": f"{g['front']}:{g['chat']}", "chat": g["chat"], "front": g["front"],
                         "front_label": labels.get(g["front"], g["front"]), "title": str(g.get("title") or ""),
                         "status": g["status"] if g["status"] in ORDER else "pending", "source": "groups",
                         "department": g.get("department"), "department_name": names.get(g.get("department") or "", ""),
                         "agent": g.get("agent"), "agent_name": agent_name(g.get("agent")) if g.get("agent") else "",
                         "added_by": str(g.get("added_by") or ""), "added_at": str(g.get("added_at") or ""),
                         "features": {f["id"]: registry.feature_on(g, f["id"]) is not None for f in offered}})
        for link in registry.linked(data):                  # the setup's links, on every bot that reaches them
            if link["department"] not in plan.departments:
                continue
            for f in choices["fronts"]:
                if not self._reaches(plan, plan.fronts[f["id"]].get("reach") or ["*"], link["department"]) \
                        or registry.find(listed, link["chat"], f["id"]):
                    continue
                agent = link["agent"] if link["agent"] in plan.agents else None
                rows.append({"key": f"{f['id']}:{link['chat']}", "chat": link["chat"], "front": f["id"],
                             "front_label": f["label"], "title": "", "status": "approved", "source": "setup",
                             "department": link["department"], "department_name": names.get(link["department"], ""),
                             "agent": agent, "agent_name": agent_name(agent) if agent else "",
                             "added_by": "", "added_at": "", "features": {f["id"]: False for f in offered}})
        rows.sort(key=lambda r: (r["title"] or r["chat"]).lower())
        rows.sort(key=lambda r: r["added_at"] if r["status"] == "pending" else "", reverse=True)   # newest waiting first
        rows.sort(key=lambda r: ORDER[r["status"]])                                                # then by status
        counts = {s: sum(1 for r in rows if r["status"] == s) for s in ORDER}
        return {"groups": rows, **choices, "features": offered, "counts": counts}

    # ---------------------------------------------------------------- changing
    def _target(self, body: Dict[str, Any], lang: str):
        """(chat, front, the group's row as the page shows it, data, cat, plan) for a change; a group that is not on
        the page any more is refused."""
        try:
            chat = registry.chat_id(body.get("chat"))
        except registry.GroupError:
            raise GroupsError(text("groups.chat", lang), "groups.chat") from None
        front = str(body.get("front") or "main")
        page = self.overview(lang)
        row = next((r for r in page["groups"] if r["chat"] == chat and r["front"] == front), None)
        if row is None:
            raise GroupsError(text("groups.missing", lang), "groups.missing", 404)
        data = self._company()
        cat, plan = self._plan(data)
        return chat, front, row, data, cat, plan

    def _title(self, row: Dict[str, Any], lang: str) -> str:
        return row.get("title") or text("groups.untitled", lang, chat=row["chat"])

    def approve(self, body: Dict[str, Any], lang: str) -> Dict[str, Any]:
        """Approve a group for one department (or change it): `agent` optionally one of its agents. The group is told
        in Telegram what it is for."""
        chat, front, row, data, cat, plan = self._target(body, lang)
        department = str(body.get("department") or "").strip()
        agent = str(body.get("agent") or "").strip() or None
        if not department:
            raise GroupsError(text("groups.no_department", lang), "groups.no_department")
        if department not in plan.departments:
            raise GroupsError(text("groups.department", lang), "groups.department")
        if agent and (agent not in plan.departments[department].agents or plan.agents[agent].kind != "agent"):
            raise GroupsError(text("groups.agent", lang), "groups.agent")
        if front not in plan.fronts or plan.fronts[front].get("type") != "telegram":
            raise GroupsError(text("groups.front", lang), "groups.front")
        if not self._reaches(plan, plan.fronts[front].get("reach") or ["*"], department, agent):
            raise GroupsError(text("groups.reach", lang), "groups.reach")
        before = dict(row)
        try:
            done = registry.approve(self.company_dir, chat, department, agent=agent, front=front, title=row.get("title") or None)
        except registry.GroupError as exc:
            raise GroupsError(text(exc.code, lang), exc.code) from None
        dept_name = next((d["name"] for d in self._choices(cat, plan, lang)["departments"] if d["id"] == department), department)
        changed = before["status"] == "approved"
        told = False
        if not changed or before.get("department") != department:
            told = self._tell(front, chat, data, plan, department)
        key = "groups.changed" if changed else ("groups.approved_told" if told else "groups.approved")
        return {"group": done, "before": before, "told": told,
                "message": text(key, lang, title=self._title(row, lang), dept=dept_name)}

    def block(self, body: Dict[str, Any], lang: str) -> Dict[str, Any]:
        """Nothing in the group reaches an agent any more, and the bot leaves it (if Telegram allows)."""
        chat, front, row, *_ = self._target(body, lang)
        try:
            done = registry.block(self.company_dir, chat, front, title=row.get("title") or "")
        except registry.GroupError as exc:
            raise GroupsError(text(exc.code, lang), exc.code) from None
        gone = row["status"] != "left" and registry.bot_call(self.company_dir, front, "leaveChat", self.telegram,
                                                             chat_id=int(chat))
        return {"group": done, "left": gone,
                "message": text("groups.blocked_left" if gone else "groups.blocked", lang, title=self._title(row, lang))}

    def unblock(self, body: Dict[str, Any], lang: str) -> Dict[str, Any]:
        chat, front, row, *_ = self._target(body, lang)
        try:
            done = registry.unblock(self.company_dir, chat, front)
        except registry.GroupError as exc:
            raise GroupsError(text(exc.code, lang), exc.code, 409) from None
        return {"group": done, "message": text("groups.unblocked", lang, title=self._title(row, lang))}

    def remove(self, body: Dict[str, Any], lang: str) -> Dict[str, Any]:
        chat, front, row, *_ = self._target(body, lang)
        if row["source"] == "setup":
            raise GroupsError(text("groups.linked", lang), "groups.linked", 409)
        try:
            done = registry.remove(self.company_dir, chat, front)
        except registry.GroupError as exc:
            raise GroupsError(text(exc.code, lang), exc.code, 404) from None
        return {"group": done, "message": text("groups.removed", lang, title=self._title(row, lang))}

    def feature(self, body: Dict[str, Any], lang: str) -> Dict[str, Any]:
        """Switch a package's feature on or off in an approved group (`on`: true | false); its settings (a branch …)
        stay as company.yaml has them. The running bot applies it at once."""
        chat, front, row, data, cat, plan = self._target(body, lang)
        name = str(body.get("feature") or "").strip()
        offered = {f["id"]: f for f in self._features(cat, plan, lang)}
        if name not in offered:
            raise GroupsError(text("groups.feature", lang), "groups.feature")
        if row["status"] != "approved":
            raise GroupsError(text("groups.feature_approve", lang), "groups.feature_approve", 409)
        on = body.get("on") is True
        try:
            done = registry.set_feature(self.company_dir, chat, name, on, front=front)
        except registry.GroupError as exc:
            raise GroupsError(text(exc.code, lang), exc.code) from None
        return {"group": done, "feature": name, "on": on,
                "message": text("groups.feature_on" if on else "groups.feature_off", lang, title=self._title(row, lang),
                                feature=offered[name]["name"])}

    # ---------------------------------------------------------------- telling the group
    def _tell(self, front: str, chat: str, data: Dict[str, Any], plan, department: str) -> bool:
        """The bot says in the group, in the company's language, which department answers there now."""
        lang = str((data.get("company") or {}).get("language") or "uz")
        words = MESSAGES["group_approved"].get(lang, MESSAGES["group_approved"]["en"])
        return registry.bot_call(self.company_dir, front, "sendMessage", self.telegram, chat_id=int(chat),
                                 text=words.format(department=plan.departments[department].name))
