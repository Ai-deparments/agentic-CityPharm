"""The data the agents work with, managed on the web pages (docs/data.md): connections and documents.

Connections. company.yaml `connectors:` says which system answers each kind of question (a capability: sales, stock,
speech …) and how: `real` (the system's API with the company's keys), `mock` (the capability's demo data) or `off`.
The page shows that per system, with the keys it needs (labels and where to find them come from the connector's
`env_help`; whether each is set, never its value). A key can be tried before it is saved: `agentco check --json
--env-stdin` runs in a separate process with the keys on its standard input, so they never touch the disk or this
process until the person saves them — then into the company's .env (mode 600). Switching a system to real data, demo
or off, or choosing another system for a capability, rewrites company.yaml (under its lock) and restarts the running
company so it applies at once. A system the plan uses without company.yaml naming it (a pack's choice, the only one that
can do something, the voice systems) is listed too, and named in company.yaml from its first change; a department's page
(Marketing → Connections) lists only the systems that department alone uses: one other departments use too (a sales
system, the voice systems) is set once, on Connections. The spreadsheet system is always listed, used or not: its one key is a Google service
account's JSON key (pasted, or its .json file), checked and saved on one line (`clean_value`) without changing how the
system answers (`save_keys`); the page then shows the account's e-mail, which Google sheets are shared with. A system
in OFFERED (OpenAI's pictures) is listed too while nothing uses it, when the company has agents asking a kind of question
it answers (creative): its own card with its key, so it is connected straight away; Connect saves the key and switches
those kinds of questions to it, with its real data. A system that is signed in to (connector.yaml `signin: true`, a
Higgsfield subscription) is signed in on its card: services/signin.py.

Documents. Files in the company's knowledge/ folder (knowledge/<department>/ for one department only) are read by the
knowledge package into its tables, within the hour or at once ("read now": the package's own ingest command, in a
separate process). The page lists them with what was read, and shows what an agent would find for a question — the
same search the agents use.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from agentco import service, sheets
from agentco.catalog import DEFAULT_MARKETPLACE, load_catalog
from agentco.envfile import read_env, write_env
from agentco.files import DOCUMENT_TYPES
from agentco.resolver import SPEECH, TTS, voice_systems
from agentco.switch import locked, read_company, write_company
from agentco.setup_text import capability, text

CHECK_SECONDS = 180                  # a company with many brands: each brand's questions are asked
READ_SECONDS = 150                     # agentco read: several brands, a few Meta reads each
SHEETS = "sheets"                                        # the spreadsheet system (the spreadsheets package, apps/pages/services/sheets.py)
GOOGLE_KEY = "GOOGLE_SERVICE_ACCOUNT_JSON"               # its one key: a Google service account's JSON key (gsheets.py)
BRANDS_KEY = "META_BRANDS"                               # the brands' accounts: a form of its own (services/brands.py)
# systems with a card of their own before anything uses them (when the company asks what they answer): connecting one
# saves its key and makes it answer those kinds of questions
OFFERED = ("openai-images", "higgsfield-mcp")


class DataError(Exception):
    def __init__(self, message: str, status: int = 400, code: str = ""):
        super().__init__(message)
        self.status, self.code = status, code


def _tx(value: Any, lang: str) -> str:
    if isinstance(value, dict):
        return value.get(lang) or value.get("en") or next(iter(value.values()), "")
    return value or ""


def clean_value(var: str, value: Any, lang: str, marketplace: Path = DEFAULT_MARKETPLACE) -> str:
    """A key as typed: one line of printable text. A line break would add a line of its own to .env. A Google service
    account's key comes as its JSON file has it (several lines): checked, then kept as that JSON on one line."""
    if var == GOOGLE_KEY:
        return google_key(value, lang, marketplace)[0]
    value = str(value or "").strip()
    if not value:
        return ""
    if len(value) > 4096 or re.search(r"[\x00-\x1f\x7f]", value) or ("'" in value and '"' in value):
        raise DataError(text("data.value_bad", lang, var=var), 400, "data.value_bad")
    return value


def google_key(value: Any, lang: str, marketplace: Path = DEFAULT_MARKETPLACE) -> Tuple[str, str]:
    """A Google service account's key as pasted or uploaded → (its JSON on one line, the account's e-mail); ("", "") when
    nothing was given. Refused, saying why, when it is not such a key — never with anything of what was sent."""
    value = str(value or "").strip()
    if not value:
        return "", ""
    gs = sheets.google(str(marketplace))
    try:
        return gs.clean_key(value)
    except gs.GoogleError as exc:
        raise DataError(key_problem(exc, lang), 400, "data.google_key") from None


def key_problem(exc: Any, lang: str) -> str:
    """Why a Google key is not a service account's key (gsheets.GoogleError "bad_key"), in the page's words."""
    why = text("data.google_key." + str(exc.values.get("reason") or "json"), lang, n=8192)
    return text("data.google_key", lang, why=why)


class Data:
    def __init__(self, company_dir: Path, marketplace: Path = DEFAULT_MARKETPLACE,
                 run: Callable[..., Any] = subprocess.run, restart: Optional[Callable[[Path], Any]] = None):
        self.company_dir = Path(company_dir)
        self.marketplace = Path(marketplace)
        self.run = run
        self.restart = restart or self._restart

    # ---------------------------------------------------------------- helpers
    def _catalog(self):
        return load_catalog(self.marketplace, company_dir=self.company_dir)

    def _config(self) -> Dict[str, Any]:
        """company.yaml, its connectors with every system the plan uses without their being named there (the voice
        systems every company has, a pack's choice, the only system that can do something): so each can be seen,
        given its keys and switched here, and is named in company.yaml from its first change on."""
        cfg = read_company(self.company_dir / "company.yaml")[1]
        cfg["connectors"] = {**self._resolved(), **voice_systems(cfg), **(cfg.get("connectors") or {})}
        return cfg

    def _resolved(self) -> Dict[str, Dict[str, str]]:
        """The plan's system for each capability it needs, {cap: {use, mode}}; nothing when the plan does not build."""
        try:
            org = self._org()
        except Exception:  # noqa: BLE001 — a plan with errors: the page still shows what company.yaml names
            return {}
        return {cap: {"use": str(c["connector"]), "mode": str(c.get("mode") or "mock")}
                for cap, c in (org.get("connectors") or {}).items() if isinstance(c, dict) and c.get("connector")}

    def _org(self) -> Dict[str, Any]:
        return json.loads(service.ensure_build(self.company_dir).read_text(encoding="utf-8"))

    def _last_checks(self) -> Dict[str, Any]:
        f = self.company_dir / "run" / "connections.json"
        try:
            return json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _remember_check(self, cid: str, report: Dict[str, Any]) -> None:
        """When each system was last checked and how it went — never what it answered."""
        f = self.company_dir / "run" / "connections.json"
        f.parent.mkdir(exist_ok=True)
        checks = self._last_checks()
        rows = [t for t in report.get("tools", []) if t.get("ok") is not None]
        checks[cid] = {"at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "mode": report.get("mode"), "ok": bool(report.get("ok")),
                       "passed": sum(1 for t in rows if t.get("ok")), "total": len(rows)}
        f.write_text(json.dumps(checks, indent=1), encoding="utf-8")

    @staticmethod
    def _restart(company_dir: Path) -> bool:
        """Apply a change: restart the company when it runs (a stopped one reads it at its next start)."""
        running, _ = service.is_running(company_dir)
        if running:
            service.restart(company_dir)
        return running

    # ---------------------------------------------------------------- connections
    def connections(self, lang: str, department: Optional[str] = None) -> Dict[str, Any]:
        """Every system the company uses; `department`: only those that department alone uses (Marketing → Connections)."""
        cfg, cat, env, org = self._config(), self._catalog(), read_env(self.company_dir / ".env"), self._org()
        used: Dict[str, Dict[str, Any]] = {}                 # capability → the agents and departments asking it
        for aid, agent in org["agents"].items():
            for tool in agent.get("tools") or []:
                if ":" in tool and not tool.startswith("builtin:"):
                    u = used.setdefault(tool.split(":", 1)[0], {"agents": set(), "departments": set()})
                    u["agents"].add(aid)
                    u["departments"].add(agent.get("department"))
        voice = org.get("voice") or {}                       # who takes voice messages hears them through speech (and answers through tts)
        for aid in voice.get("agents") or []:
            for cap in (SPEECH, TTS) if voice.get("answer") == "voice" else (SPEECH,):
                u = used.setdefault(cap, {"agents": set(), "departments": set()})
                u["agents"].add(aid)
                u["departments"].add((org["agents"].get(aid) or {}).get("department"))
        groups: Dict[str, List[str]] = {}
        for cap, choice in sorted((cfg.get("connectors") or {}).items()):
            groups.setdefault(choice.get("use"), []).append(cap)
        if SHEETS in cat.connectors:
            groups.setdefault(SHEETS, [])                    # not used yet: listed for its Google key and its page
        for cid in OFFERED:                                  # not used yet: listed when something asks what it answers
            if cid in cat.connectors and cid not in groups and any(c in used for c in cat.connectors[cid].capabilities):
                groups[cid] = []
        departments = {d: v.get("name", d) for d, v in org["departments"].items()}
        last = self._last_checks()
        systems = []
        for cid, caps in groups.items():
            conn = cat.connectors.get(cid)
            if conn is None:
                continue
            modes = sorted({(cfg["connectors"][c].get("mode") or "mock") for c in caps})
            mode = "unused" if not caps else modes[0] if len(modes) == 1 else "mixed"
            keys = [{"var": var, "set": bool(env.get(var)), "label": _tx(h.label, lang) if h else "",
                     "where": _tx(h.where, lang) if h else "", "secret": h.secret if h else True,
                     "example": h.example if h else "", "optional": var not in conn.env, "typed": h.typed if h else True,
                     **({"file": h.file} if h and h.file else {}), **self._account(var, env.get(var), lang),
                     **({"brands": True} if var == BRANDS_KEY else {})}   # typed on Marketing → Connections → Brands
                    for var, h in ((v, conn.env_help.get(v)) for v in conn.keys())]
            missing = [k["var"] for k in keys if not k["set"] and not k["optional"]]
            unmapped = self._unmapped(cfg, conn.id, caps)
            if mode == "unused":
                state = "unused"
            elif mode == "off":
                state = "off"
            elif mode == "real" and missing:
                state = "keys"
            elif mode == "real" and unmapped:
                state = "sheet"
            elif mode == "real":
                state = "real"
            else:
                state = "demo"
            offer = [c for c in conn.capabilities if c in used] if not caps and cid in OFFERED else []
            reach = caps or offer                             # an offered system: who would ask it once connected
            agents = set().union(*[used.get(c, {}).get("agents", set()) for c in reach]) if reach else set()
            depts = set().union(*[used.get(c, {}).get("departments", set()) for c in reach]) if reach else set()
            if department and depts - {None} != {department}:   # a department's page: only what it alone uses; shared ones stay on Connections
                continue
            systems.append({
                "id": cid, "name": conn.name, "status": conn.status, "can_real": "real" in conn.modes, "mode": mode,
                "state": state, "keys": keys, "missing": missing, "docs": conn.docs, "notes": _tx(conn.notes, lang),
                "sheets": cid == SHEETS, "unmapped": [capability(c, lang) for c in unmapped],
                "offer": [capability(c, lang) for c in offer], "replaces": self._replaced(cfg, cat, offer),
                **({"signin": {"signed_in": not missing}} if conn.signin else {}),
                "copies": _tx(conn.data_policy.copies, lang), "personal_data": conn.data_policy.personal_data,
                "capabilities": [{"id": c, "name": capability(c, lang),
                                  "others": [{"id": o.id, "name": o.name, "status": o.status, "can_real": "real" in o.modes}
                                             for o in sorted(cat.connectors.values(), key=lambda x: x.name.lower())
                                             if c in o.capabilities and o.id != cid and o.modes]} for c in caps],
                "agents": len(agents), "departments": sorted(departments.get(d, d) for d in depts if d),
                "last_check": last.get(cid)})
        order = {"keys": 0, "sheet": 0, "demo": 1, "off": 2, "mixed": 1, "real": 3, "unused": 4}
        systems.sort(key=lambda s: (order.get(s["state"], 1), s["name"].lower()))
        summary = {k: sum(1 for s in systems if s["state"] == k) for k in ("real", "demo", "off", "keys", "sheet")}
        return {"systems": systems, "summary": summary}

    def _connector(self, cid: str, lang: str, unused: bool = False):
        """A system this company uses; `unused`: the spreadsheet system too before it is used (its Google key comes
        first, then a Google sheet on the Spreadsheets page). An offered system (OFFERED) is taken before it is used
        when the company has a kind of question it answers."""
        conn = self._catalog().connectors.get(str(cid or ""))
        cfg = self._config()
        if conn is None or not (self._used(cfg, conn.id) or (unused and conn.id == SHEETS) or self._offered(cfg, conn)):
            raise DataError(text("data.no_system", lang, id=cid), 404, "data.no_system")
        return conn

    def _offered(self, cfg: Dict[str, Any], conn: Any) -> List[str]:
        """The kinds of questions an offered system would take over: those of its capabilities the company's agents
        ask (as on its card); none for any other system."""
        if conn.id not in OFFERED:
            return []
        asked = self._asked()
        return [c for c in conn.capabilities if c in (cfg.get("connectors") or {}) and c in asked]

    @staticmethod
    def _replaced(cfg: Dict[str, Any], cat: Any, offer: List[str]) -> List[str]:
        """The systems answering for real, now, what an offered one would take over: said on its card before it does."""
        now = [(cfg.get("connectors") or {}).get(c) or {} for c in offer]
        return sorted({cat.connectors[ch["use"]].name for ch in now if ch.get("use") in cat.connectors and ch.get("mode") == "real"})

    def _asked(self) -> set:
        """The kinds of questions the company's agents ask (their tools' capabilities); none when the plan does not
        build."""
        try:
            org = self._org()
        except Exception:  # noqa: BLE001 — a plan with errors offers nothing
            return set()
        return {t.split(":", 1)[0] for a in org["agents"].values() for t in a.get("tools") or []
                if ":" in t and not t.startswith("builtin:")}

    @staticmethod
    def _used(cfg: Dict[str, Any], cid: str) -> bool:
        return any(c.get("use") == cid for c in (cfg.get("connectors") or {}).values())

    def _account(self, var: str, value: Optional[str], lang: str) -> Dict[str, Any]:
        """What the page may show of a saved key besides "set": a Google service account's e-mail (the sheets are shared
        with it), or why the saved value is not such a key. Never the key."""
        if var != GOOGLE_KEY or not value:
            return {}
        gs = sheets.google(str(self.marketplace))
        try:
            return {"account": gs.email_of(value)}
        except gs.GoogleError as exc:
            return {"problem": key_problem(exc, lang)}

    def _given(self, conn: Any, values: Optional[Dict[str, Any]], lang: str) -> Dict[str, str]:
        """The keys typed for this system, each checked (`clean_value`); the empty ones left out."""
        given = {var: clean_value(var, (values or {}).get(var), lang, self.marketplace) for var in conn.keys()}
        for var, value in given.items():
            h = conn.env_help.get(var)
            if value and h and h.starts and not value.startswith(h.starts):
                raise DataError(text("data.value_starts", lang, label=_tx(h.label, lang) or var, starts=h.starts), 400,
                                "data.value_starts")
        return {k: v for k, v in given.items() if v}

    def check(self, cid: str, values: Optional[Dict[str, Any]], lang: str) -> Dict[str, Any]:
        """Ask the system each of its questions that only read, with the keys typed (not saved) or the saved ones."""
        conn = self._connector(cid, lang)
        given = self._given(conn, values, lang)
        real = "real" in conn.modes
        cfg = self._config()
        used = [c for c, choice in (cfg.get("connectors") or {}).items() if choice.get("use") == conn.id] \
            or self._offered(cfg, conn)                      # an offered system: what it would answer
        cmd = [sys.executable, "-m", "agentco", "--marketplace", str(self.marketplace), "check", conn.id, "--json",
               "--company", str(self.company_dir)] + (["--real"] if real else []) + (["--env-stdin"] if given else []) \
            + [x for c in used for x in ("--capability", c)]
        try:
            done = self.run(cmd, input=json.dumps(given), capture_output=True, text=True, timeout=CHECK_SECONDS)
        except subprocess.TimeoutExpired:
            raise DataError(text("data.check_slow", lang, s=CHECK_SECONDS), 504, "data.check_slow") from None
        lines = [line for line in (done.stdout or "").splitlines() if line.startswith("{")]
        if not lines:
            raise DataError(text("data.check_failed", lang, detail=(done.stderr or "").strip().splitlines()[-1:] or ""), 500,
                            "data.check_failed")
        report = json.loads(lines[-1])
        if report.get("tools"):                              # it asked the system something (not: a key is missing)
            self._remember_check(conn.id, report)
        report["tried"] = bool(given)
        report["name"] = conn.name
        return report

    def read(self, what: str, args: Optional[Dict[str, Any]] = None, tried: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
        """One question that only reads ("ads:readiness"), asked by `agentco read` in a process of its own with the
        company's keys, so no key enters this server; its whole answer, or {"error", "code"}. `tried`: settings and keys
        typed on a page and not saved (a brand), given on its standard input, never on its command line."""
        cmd = [sys.executable, "-m", "agentco", "--marketplace", str(self.marketplace), "read", what,
               "--company", str(self.company_dir)] + (["--args", json.dumps(args)] if args else []) \
            + (["--env-stdin"] if tried else [])
        try:
            done = self.run(cmd, input=json.dumps(tried) if tried else None, capture_output=True, text=True,
                            timeout=READ_SECONDS)
        except subprocess.TimeoutExpired:
            return {"error": f"no answer in {READ_SECONDS} s", "code": "slow"}
        lines = [line for line in (done.stdout or "").splitlines() if line.startswith("{")]
        if not lines:
            last = (done.stderr or "").strip().splitlines()[-1:] or [""]
            return {"error": last[0][:300], "code": "failed"}
        return json.loads(lines[-1])

    def readiness(self, run: bool = False) -> Dict[str, Any]:
        """Marketing → Connections' readiness: each brand's ids and tokens (social:account_check), what it lacks to
        launch ads (ads:readiness) and to post on Instagram (social:publish_readiness). Opening the page reads the last check (run/readiness.json: states and
        names, never a key); `run` asks Meta again, only reading."""
        f = self.company_dir / "run" / "readiness.json"
        if not run:
            try:
                return json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return {"checked_at": None}
        out = {"checked_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "accounts": self.read("social:account_check"),
               "ads": self.read("ads:readiness"), "posts": self.read("social:publish_readiness"),
               "direct": self.read("social:direct_readiness")}
        f.parent.mkdir(exist_ok=True)
        f.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
        return out

    def connect(self, cid: str, values: Dict[str, Any], lang: str) -> Dict[str, Any]:
        """Save the keys typed (only those given; the others stay) and use the system's real data. An offered system
        nothing uses yet then answers the kinds of questions it was offered for (in company.yaml from now on)."""
        conn = self._connector(cid, lang)
        if "real" not in conn.modes:
            raise DataError(text("data.demo_only", lang, name=conn.name), 409, "data.demo_only")
        cfg = self._config()
        takes = [] if self._used(cfg, conn.id) else self._offered(cfg, conn)
        unmapped = self._unmapped(cfg, conn.id, [c for c, ch in (cfg.get("connectors") or {}).items() if ch.get("use") == conn.id])
        if unmapped:
            raise DataError(text("sheet.pick", lang, cap=capability(unmapped[0], lang)), 409, "sheet.pick")
        unknown = [k for k in (values or {}) if k not in conn.keys()]
        if unknown:
            raise DataError(text("data.no_key", lang, var=unknown[0]), 400, "data.no_key")
        given = self._given(conn, values, lang)
        env = read_env(self.company_dir / ".env")
        missing = [v for v in conn.env if not (given.get(v) or env.get(v))]        # the optional ones may stay empty
        if missing and conn.signin:                          # nobody types those: the sign-in on the same card makes them
            raise DataError(text("signin.first.web", lang, name=conn.name), 409, "signin.first")
        if missing:
            raise DataError(text("data.keys_missing", lang, vars=", ".join(missing)), 400, "data.keys_missing")
        if given:
            write_env(self.company_dir / ".env", given)
        for cap in takes:                                    # an offered system: it answers these from now on
            self._set_one(cap, use=conn.id, mode="real")
        if not takes:
            self._set(conn.id, mode="real")
        restarted = self.restart(self.company_dir)
        return {"message": text("data.connected", lang, name=conn.name), "restarted": bool(restarted)}

    def save_keys(self, cid: str, values: Dict[str, Any], lang: str) -> Dict[str, Any]:
        """Save the keys typed (only those given; the others stay) without changing how the system answers: the
        spreadsheet system's Google key, which its page needs before a Google sheet can be chosen there. A running
        company restarts when it uses the system, so its tables read with the new key."""
        conn = self._connector(cid, lang, unused=True)
        unknown = [k for k in (values or {}) if k not in conn.keys()]
        if unknown:
            raise DataError(text("data.no_key", lang, var=unknown[0]), 400, "data.no_key")
        given = self._given(conn, values, lang)
        if not given:
            raise DataError(text("data.keys_missing", lang, vars=", ".join(conn.keys())), 400, "data.keys_missing")
        write_env(self.company_dir / ".env", given)
        restarted = self.restart(self.company_dir) if self._used(self._config(), conn.id) else False
        out: Dict[str, Any] = {"message": text("data.keys_saved", lang, name=conn.name), "restarted": bool(restarted)}
        if GOOGLE_KEY in given:
            gs = sheets.google(str(self.marketplace))
            gs.forget()                                  # tokens and rows read with the old key: read again
            out["account"] = gs.email_of(given[GOOGLE_KEY])
            out["message"] = text("data.google_saved", lang, email=out["account"])
        return out

    def set_mode(self, cid: str, mode: str, lang: str) -> Dict[str, Any]:
        conn = self._connector(cid, lang)
        if mode not in ("mock", "real", "off"):
            raise DataError("mode: mock, real or off", 400)
        if mode == "real":
            return self.connect(cid, {}, lang)
        self._set(conn.id, mode=mode)
        restarted = self.restart(self.company_dir)
        return {"message": text("data.mode_" + mode, lang, name=conn.name), "restarted": bool(restarted)}

    def switch(self, cap: str, cid: str, lang: str) -> Dict[str, Any]:
        """Another system answers this kind of question: its real data when its keys are saved, else its demo."""
        cat, cfg = self._catalog(), self._config()
        conn = cat.connectors.get(str(cid or ""))
        if cap not in (cfg.get("connectors") or {}) or conn is None or cap not in conn.capabilities or not conn.modes:
            raise DataError(text("data.no_system", lang, id=cid), 404, "data.no_system")
        if self._unmapped(cfg, conn.id, [cap]):                # a spreadsheet: its table is chosen on its own page
            raise DataError(text("sheet.pick", lang, cap=capability(cap, lang)), 409, "sheet.pick")
        env = read_env(self.company_dir / ".env")
        mode = "real" if "real" in conn.modes and all(env.get(v) for v in conn.env) else "mock"
        self._set_one(cap, use=conn.id, mode=mode)
        restarted = self.restart(self.company_dir)
        return {"message": text("data.switched", lang, cap=capability(cap, lang), name=conn.name), "mode": mode,
                "restarted": bool(restarted)}

    def _unmapped(self, cfg: Dict[str, Any], cid: str, caps: List[str]) -> List[str]:
        """For the spreadsheet system: the capabilities whose main table is not chosen yet (apps/pages/services/sheets.py)."""
        if cid != SHEETS:
            return []
        from .sheets import Sheets
        tables = Sheets.tables(cfg)
        mains = {s.get("capability"): k for k, s in sheets.kinds(str(self.marketplace)).items() if s.get("main")}
        return [c for c in caps if c in mains and not tables.get(mains[c])]

    def _set(self, cid: str, mode: str) -> None:
        resolved = self._resolved()

        @locked
        def change(company_dir: Path) -> None:
            header, data = read_company(company_dir / "company.yaml")
            named = data.setdefault("connectors", {})
            for cap, choice in {**resolved, **voice_systems(data), **named}.items():   # the plan's own choice: named from now on
                if choice.get("use") == cid:
                    named[cap] = {**choice, "mode": mode}
            write_company(company_dir / "company.yaml", header, data)
        change(self.company_dir)

    def _set_one(self, cap: str, use: str, mode: str) -> None:
        @locked
        def change(company_dir: Path) -> None:
            header, data = read_company(company_dir / "company.yaml")
            data.setdefault("connectors", {})[cap] = {"use": use, "mode": mode}
            write_company(company_dir / "company.yaml", header, data)
        change(self.company_dir)

    # ---------------------------------------------------------------- documents
    def _store(self):
        try:
            return service.company_store(self.company_dir, migrate=False)
        except service.ServiceError:
            return None

    def documents(self, lang: str) -> Dict[str, Any]:
        kdir = self.company_dir / "knowledge"
        org = self._org()
        depts = {d: v.get("name", d) for d, v in org["departments"].items()}
        read: Dict[str, Dict[str, Any]] = {}
        passages = 0
        store = self._store()
        if store is not None:
            try:
                for r in store.query("SELECT * FROM knowledge_files"):
                    read[r["path"]] = r
                    passages += int(r.get("chunks") or 0)
            except Exception:  # noqa: BLE001 — the knowledge package has not run here yet: nothing read
                pass
            finally:
                store.close()
        files = []
        if kdir.exists():
            for p in sorted(kdir.rglob("*")):
                if not p.is_file() or p.name.startswith(".") or p.name.lower() == "readme.md":
                    continue
                rel = p.relative_to(kdir).as_posix()
                first = rel.split("/", 1)[0] if "/" in rel else ""
                known = read.get(rel)
                readable = p.suffix.lower() in DOCUMENT_TYPES
                if not readable:
                    state = "unreadable"
                elif known is None or abs(float(known["mtime"] or 0) - p.stat().st_mtime) > 0.001:
                    state = "waiting"
                elif known.get("problem"):
                    state = "problem"
                else:
                    state = "read" if known.get("chunks") else "empty"
                law = first == "law"                      # knowledge/law/: the law texts the legal tools read
                files.append({"path": rel, "name": p.name, "size": p.stat().st_size, "modified": p.stat().st_mtime,
                              "department": "law" if law else first if first in depts else "",
                              "department_name": text("kn.law", lang) if law else depts.get(first, ""),
                              "state": state, "passages": int((known or {}).get("chunks") or 0),
                              "problem": text(known["problem"], lang) if known and known.get("problem") else None})
        return {"documents": files, "passages": passages, "types": list(DOCUMENT_TYPES),
                "departments": [{"id": d, "name": n} for d, n in sorted(depts.items(), key=lambda kv: kv[1].lower())]
                + [{"id": "law", "name": text("kn.law", lang)}]}

    def read_now(self, lang: str) -> Dict[str, Any]:
        """Read new and changed documents now (the knowledge package's own ingest, as the running company does it)."""
        org_path = service.ensure_build(self.company_dir)
        cmd = [sys.executable, "-m", "agentco.runtime", "--org", str(org_path), "--run", "knowledge:ingest"]
        try:
            done = self.run(cmd, capture_output=True, text=True, timeout=600, env=service.runtime_env(self.company_dir))
        except subprocess.TimeoutExpired:
            raise DataError(text("data.read_slow", lang), 504, "data.read_slow") from None
        if done.returncode != 0:
            raise DataError(text("data.read_failed", lang, detail=((done.stderr or "").strip().splitlines() or [""])[-1][:300]),
                            500, "data.read_failed")
        return {"message": text("data.read_done", lang), "detail": (done.stdout or "").strip().splitlines()[-1:]}

    def search(self, words: str, dept: str, lang: str) -> Dict[str, Any]:
        """What an agent of `dept` (none: leadership, which reads everything) gets for a question: the knowledge
        package's own query and ranking."""
        from importlib import util
        spec = util.spec_from_file_location("agentco_knowledge_provider", self.marketplace / "packages" / "knowledge" / "provider.py")
        provider = util.module_from_spec(spec)
        spec.loader.exec_module(provider)
        query = provider.fts_query(words or "")
        if not query:
            return {"results": [], "query": ""}
        org = self._org()
        every = list(org["departments"])
        mine = [dept] if dept in every and dept != "leadership" else every
        top = int(((org.get("packages") or {}).get("knowledge") or {}).get("config", {}).get("top_k") or 3)
        store = self._store()
        if store is None:
            raise DataError(text("auth.no_db", lang), 409, "auth.no_db")
        try:
            rows = store.query("SELECT source, title, body, ts_rank(tsv, q) AS score FROM knowledge_chunks, "
                               "to_tsquery('simple', %s) AS q WHERE tsv @@ q AND (split_part(source, '/', 1) <> ALL(%s::text[]) "
                               "OR split_part(source, '/', 1) = ANY(%s::text[])) ORDER BY score DESC, id LIMIT %s",
                               (query, every, mine, max(top, 5)))
        except Exception:  # noqa: BLE001 — nothing read yet
            rows = []
        finally:
            store.close()
        return {"query": query, "top": top,
                "results": [{"source": r["source"], "title": r["title"], "text": (r["body"] or "")[:1500],
                             "score": round(float(r["score"]), 4), "used": i < top} for i, r in enumerate(rows)]}
