"""Telegram bots on Data → Connections (docs/data.md → Telegram bots, docs/fronts.md): the company's Telegram fronts —
the main bot and every other bot, each answering as one agent — and the seller desk's own bot for customers
(docs/seller-desk.md). Read without asking Telegram anything; a token never leaves the company's .env (only whether it
is set). The bot's @name, as Telegram gave it when the bot was added here, is remembered in run/bots.json (names only).

    overview(lang)                   the bots, and the company's agents by department (whom a new bot may answer as)
    add(label, agent, token, lang)   a new bot: its token checked (its form, not another bot's, then getMe), then added
                                     as `agentco front add <id> --entry <agent> --reach <agent and the team under it>`
                                     does (agentco/fronts.py), the token in .env as <ID>_BOT_TOKEN; the company restarts
    remove(id, lang)                 a bot taken away with its token (never the main one); the company restarts

The seller (marketing.seller, or SELLER_AGENT) answers customers, who are not in `people:`, only through the desk's
own bot (SELLER_BOT_TOKEN): a bot added for the seller while the desk has none becomes that bot, through the Marketing
page's own code (Seller.set_bot_token: checked with Telegram, saved in .env), and its conversations are on Marketing →
Messages. With the desk's bot already set, a bot for the seller is an ordinary front, for the company's own people.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from agentco import checks, service
from agentco.envfile import read_env
from agentco.fronts import FrontAdminError, add_front, remove_front, who
from agentco.resolver import FRONT_ID
from agentco.schema import slug
from agentco.setup_text import text

from .data import DataError

TOKEN = re.compile(r"\d{5,15}:[A-Za-z0-9_-]{30,60}")      # what @BotFather gives
LABEL_MAX = 60
SELLER_ENV = "SELLER_BOT_TOKEN"                            # the seller desk's own bot (agentco/apps/seller/channels.py)
SELLER_AGENT = "marketing.seller"                          # the desk's agent unless SELLER_AGENT names another
SELLER_ID = "@seller"                                      # the desk's bot in this list: never a front's id (FRONT_ID)
SELLER_CODES = {"tg_token_format": "bots.token_format", "tg_token_front": "bots.front_token",
                "tg_token_bad": "tg.bad", "tg_unreachable": "tg.network", "tg_webhook_set": "tg.webhook"}


class Bots:
    def __init__(self, company_dir: Path, restart: Callable[[Path], Any], tg: Optional[Callable[..., Any]] = None):
        self.company_dir = Path(company_dir)
        self.restart = restart
        self.tg = tg                                       # the Bot API call (tests); None: runtime/telegram.py's

    # ---------------------------------------------------------------- helpers
    def _org(self) -> Dict[str, Any]:
        return json.loads(service.ensure_build(self.company_dir).read_text(encoding="utf-8"))

    def _env(self) -> Dict[str, str]:
        return read_env(self.company_dir / ".env")

    def _names_file(self) -> Path:
        return self.company_dir / "run" / "bots.json"

    def _names(self) -> Dict[str, str]:
        try:
            names = json.loads(self._names_file().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return {str(k): str(v) for k, v in names.items()} if isinstance(names, dict) else {}

    def _name(self, bid: str, username: Optional[str]) -> None:
        """Remember a bot's @name (None: forget it). Never a token."""
        names = self._names()
        if username:
            names[bid] = username
        else:
            names.pop(bid, None)
        f = self._names_file()
        f.parent.mkdir(exist_ok=True)
        f.write_text(json.dumps(names, ensure_ascii=False, indent=1), encoding="utf-8")

    @staticmethod
    def seller_agent(env: Dict[str, str]) -> str:
        return str(env.get("SELLER_AGENT") or SELLER_AGENT).strip()

    @staticmethod
    def _team(org: Dict[str, Any], agent: str) -> Any:
        """Whom a bot answering as `agent` may reach: the agent and everyone under it in the org tree, so a head still
        hands work to its team (a leaf agent: itself alone). The whole company is "*", a whole department its id."""
        agents = org["agents"]
        team, i = [agent], 0
        while i < len(team):                               # breadth first, each agent once
            team += [a for a, v in agents.items() if v.get("reports_to") == team[i] and a not in team]
            i += 1
        if set(team) == set(agents):
            return "*"
        dept = agents[agent].get("department")
        if set(team) == {a for a, v in agents.items() if v.get("department") == dept}:
            return [dept]
        return team

    def _new_id(self, label: str, org: Dict[str, Any], env: Dict[str, str]) -> str:
        """A front id from the bot's name ("HR bot" → hr-bot), free in company.yaml and with a .env name no other key
        uses (a bot called "Seller" never takes SELLER_BOT_TOKEN, the desk's)."""
        from agentco.switch import read_company
        named = set((read_company(self.company_dir / "company.yaml")[1].get("fronts") or {}))
        taken = named | set(org.get("fronts") or {}) | {"main"}
        used = set(env) | {str(f.get("token_env") or f.get("key_env") or "") for f in (org.get("fronts") or {}).values()}
        base = slug(label, "bot")
        if not base[0].isalpha():
            base = "bot-" + base
        base = base[:32].strip("-")
        for n in range(1, 100):
            fid = base if n == 1 else f"{base[:28].strip('-')}-{n}"
            var = f"{fid.upper().replace('-', '_')}_BOT_TOKEN"
            if FRONT_ID.match(fid) and fid not in taken and var not in used:
                return fid
        raise DataError("no free name", 409, "bots.no_name")

    # ---------------------------------------------------------------- reading
    def overview(self, lang: str) -> Dict[str, Any]:
        """The company's Telegram bots (the main one first), and its agents by department for a new bot."""
        org, env, names = self._org(), self._env(), self._names()
        agents, departments = org["agents"], org["departments"]

        def answers(aid: str) -> Dict[str, Any]:
            a = agents.get(aid) or {}
            dept = a.get("department")
            return {"agent": aid, "agent_name": who(org, aid) if aid in agents else aid,
                    "department": (departments.get(dept) or {}).get("name", dept or "")}
        bots: List[Dict[str, Any]] = []
        for fid, fr in (org.get("fronts") or {}).items():
            if fr.get("type") != "telegram":
                continue
            bots.append({"id": fid, "kind": "main" if fid == "main" else "front", "label": fr.get("label") or fid,
                         **answers(str(fr.get("entry") or "")), "access": fr.get("access") or "members",
                         "set": bool(env.get(fr.get("token_env") or "")), "env": fr.get("token_env") or "",
                         "username": names.get(fid, "")})
        seller = self.seller_agent(env)
        if env.get(SELLER_ENV):
            bots.append({"id": SELLER_ID, "kind": "seller", "label": text("bots.seller_label", lang), **answers(seller),
                         "access": "customers", "set": True, "env": SELLER_ENV, "username": names.get(SELLER_ID, "")})
        groups = []
        for did, d in departments.items():
            members = [a for a in d.get("agents") or [] if a in agents]
            if members:
                groups.append({"id": did, "name": d.get("name", did),
                               "agents": [{"id": a, "name": who(org, a), "seller": a == seller} for a in members]})
        return {"bots": bots, "departments": groups,
                "seller": {"agent": seller if seller in agents else None, "bot": bool(env.get(SELLER_ENV))}}

    # ---------------------------------------------------------------- changes
    def _token(self, value: Any, lang: str, org: Dict[str, Any], env: Dict[str, str]) -> str:
        """A token as typed: @BotFather's form, and not one of the company's bots already."""
        token = str(value or "").strip()
        if not TOKEN.fullmatch(token):
            raise DataError(text("bots.token_format", lang), 400, "bots.token_format")
        for fid, fr in (org.get("fronts") or {}).items():
            if fr.get("token_env") and env.get(fr["token_env"]) == token:
                raise DataError(text("bots.same_token", lang, label=fr.get("label") or fid), 409, "bots.same_token")
        if env.get(SELLER_ENV) == token:
            raise DataError(text("bots.seller_token", lang), 409, "bots.seller_token")
        return token

    def add(self, label: Any, agent: Any, token: Any, lang: str,
            seller: Optional[Callable[[], Any]] = None) -> Dict[str, Any]:
        """A new bot answering as `agent`. `seller`: the Marketing page's seller service (Site.seller), given only to
        those who may connect the seller's bot (seller.manage)."""
        label = str(label or "").strip()
        if not label:
            raise DataError(text("bots.no_label", lang), 400, "bots.no_label")
        if len(label) > LABEL_MAX or re.search(r"[\x00-\x1f\x7f]", label):
            raise DataError(text("bots.label_bad", lang, n=LABEL_MAX), 400, "bots.label_bad")
        org, env = self._org(), self._env()
        agent = str(agent or "").strip()
        if agent not in org["agents"]:
            raise DataError(text("bots.no_agent", lang), 400, "bots.no_agent")
        token = self._token(token, lang, org, env)
        if agent == self.seller_agent(env) and not env.get(SELLER_ENV):
            return self._add_seller(token, lang, seller)
        res, me = checks.telegram_bot(token, call=self.tg)
        if not res.ok:
            detail = str(res.detail or "").replace(token, "…")[:200]         # Telegram's words, never the token
            raise DataError(text(res.code, lang, detail=detail), 400, res.code)
        username = str((me or {}).get("username") or "")
        fid = self._new_id(label, org, env)
        try:
            front = add_front(self.company_dir, fid, "telegram", entry=agent, reach=self._team(org, agent), label=label,
                              secret=token)
        except FrontAdminError as exc:
            raise DataError(text(exc.code, lang, **exc.params), 409 if exc.code in ("fr.exists", "fr.same_token") else 400,
                            exc.code) from None
        self._name(fid, username)
        restarted = self.restart(self.company_dir)
        return {"message": text("bots.added", lang, label=label, bot=username or "?", agent=who(org, agent)),
                "id": fid, "kind": "front", "bot": username, "agent": agent, "env": front.get("token_env"),
                "restarted": bool(restarted)}

    def _add_seller(self, token: str, lang: str, seller: Optional[Callable[[], Any]]) -> Dict[str, Any]:
        """The seller's customers' bot, saved as the Marketing page saves it (Seller.set_bot_token)."""
        if seller is None:
            raise DataError(text("bots.seller_forbidden", lang), 403, "bots.seller_forbidden")
        from agentco.apps.pages.services.seller import SellerError
        try:
            done = seller().set_bot_token(token)
        except SellerError as exc:
            code = SELLER_CODES.get(exc.code, "tg.status")
            raise DataError(text(code, lang, detail=exc.code), 409 if code == "tg.webhook" else 400, code) from None
        self._name(SELLER_ID, done.get("bot") or None)
        restarted = self.restart(self.company_dir)
        return {"message": text("bots.seller_added", lang, bot=done.get("bot") or "?"), "id": SELLER_ID, "kind": "seller",
                "bot": done.get("bot") or "", "agent": self.seller_agent(self._env()), "env": SELLER_ENV,
                "restarted": bool(restarted)}

    def remove(self, bid: Any, lang: str, seller: Optional[Callable[[], Any]] = None) -> Dict[str, Any]:
        """A bot and its token taken away. People who could use only that bot are left with none (fronts.py)."""
        bid = str(bid or "")
        if bid == "main":
            raise DataError(text("bots.main", lang), 400, "fr.main")
        if bid == SELLER_ID:
            if seller is None:
                raise DataError(text("bots.seller_forbidden", lang), 403, "bots.seller_forbidden")
            done = seller().remove_bot_token()
            self._name(SELLER_ID, None)
            restarted = self.restart(self.company_dir) if done.get("removed") else False
            return {"message": text("bots.seller_removed", lang), "id": SELLER_ID, "kind": "seller", "label": "",
                    "stranded": [], "restarted": bool(restarted)}
        front = (self._org().get("fronts") or {}).get(bid)
        if not front or front.get("type") != "telegram":
            raise DataError(text("bots.missing", lang), 404, "bots.missing")
        try:
            out = remove_front(self.company_dir, bid)
        except FrontAdminError as exc:
            raise DataError(text(exc.code, lang, **exc.params), 400, exc.code) from None
        self._name(bid, None)
        restarted = self.restart(self.company_dir)
        label = front.get("label") or bid
        message = text("bots.removed", lang, label=label)
        if out["stranded"]:
            message += " " + text("bots.stranded", lang, names=", ".join(out["stranded"]))
        return {"message": message, "id": bid, "kind": "front", "label": label, "stranded": out["stranded"],
                "restarted": bool(restarted)}
