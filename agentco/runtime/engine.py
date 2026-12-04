"""The agent engine: every installed agent runs the same bounded tool loop with its own role, tools and limits.

A request enters at one agent (usually the COO or a department head). The agent may:
  - call connector tools (BILLZ, lex.uz …) allowed for its role,
  - delegate to its direct reports (who run their own loop and return a result),
  - ask for approval (amounts above its limit wait for a human or its manager); a tool that changes data outside
    (publishing a post, switching an ad on) sends its exact call for approval and runs once a person approves,
  - notify people, remember facts, schedule follow-ups,
  - call tools of installed packages ("knowledge:search"), and get context packages add to its turn.
Authority, budgets and depth limits are enforced here in code, not in the prompt.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from collections import OrderedDict
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, datetime, time as dtime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, FrozenSet, Iterable, List, Optional

from ..catalog import BUILTIN_TOOLS, DEFAULT_MARKETPLACE, WEB_TOOLS
from ..licensing import Gate
from ..setup_text import MESSAGES
from ..who import identity
from . import acting, clock, grounding
from .clock import company_now, local
from .connectors import ConnectorError, load_tools
from .conversations import Conversations
from .llm import LLMReply, cost_usd
from .masking import Masker
from .packages import PackageHub, search_path
from .store import Store

MAX_STEPS = 12          # tool-loop iterations per agent turn
CORRECTION_STEPS = 4    # more iterations when an answer fails its check against its sources (decisions/014)
EMPTY_ANSWER = ("Your last reply had no answer for the person. Write your final answer now, from what is above "
                "(the tool results included); if something could not be read, say so in one sentence.")
NOT_SOURCES = ("delegate", "report", "notify",    # their results are words of agents, not data (decisions/014),
               "recall")                         # and a note is what someone once said: never a number's source
NOTES_ARE_NOT_DATA = ("These notes are what someone said on the date shown, not checked data: never take a number "
                      "from a note; get it from your tools, or say it is only a note from that date.")
MAX_DEPTH = 4           # CEO → COO → head → worker
MAX_RESULT_CHARS = 20000
# Pictures a tool gives the model to look at (a video's frames, a carousel's slides, a customer's photo): its answer's
# `_images`, a list of {label, media_type, data (base64)}. They reach the model as images after the answer's text and
# are never kept: not in the conversation, the audit (which counts them), the evidence of the answer or a log. The
# masker cannot read them.
PICTURE_TYPES = ("image/jpeg", "image/png", "image/webp", "image/gif")
MAX_PICTURES = 8
MAX_PICTURE_CHARS = 6_000_000      # base64 characters in one answer, about 4.5 MB of pictures
APPROVAL_HOURS = 72     # an approved change runs only while its request is this fresh
FRESH_HOURS = 24        # a system's figures older than this (its contract's fresh_hours) are said to be old (_fresh)
# what a delegation's thread carries over from the run that handed it out (see _context)
CONTEXT = ("trace", "allowed", "conversation", "evidence", "run", "root", "agent", "lang", "asker", "masker")
LANGS = ("uz", "ru", "en")
STAFF_SECONDS = 30      # the staff list's names (masked before the model) are read again after this long
RECENT_PEOPLE = 5000    # people the systems named lately, masked in the next questions too (in memory only)

PLATFORM_RULES = {
    "uz": ("Umumiy qoidalar: xodimlar va mijozlar bilan faqat o'zbek tilida yoz (egasi bilan rus tili ham mumkin). "
           "Raqamlarni faqat vositalardan ol, hech narsani o'ylab topma; ma'lumot bo'lmasa, shuni ayt. "
           "Egasining roziligini hech qachon o'zingdan chiqarma. Biror ishni qildim yoki hozir qilaman deb aytma (xabar berdim, "
           "yubordim), agar shu javobda uning vositasini chaqirmagan bo'lsang — buning o'rniga taklif qil. Vosita javobida "
           "\"demo\": true bo'lsa, bu kompaniyaning emas, sinov ma'lumotlari: undan olingan raqamlarni aytganda buni ham ayt. "
           "Javob bera olmasang, oddiy tilda shu tartibda ayt: nimani tekshirding, nima topding, nima yetishmaydi. «Ruxsat yo'q» "
           "yoki «kirish yo'q» degan so'zlarni faqat platforma shu odamga ruxsat yo'qligini aytganda ishlat. Kerakli ma'lumot "
           "sening va jamoangning vositalarida bo'lmasa (\"its team reads\"), «bu ma'lumot tizimga hali ulanmagan» de; faqat "
           "vositasi bunga javob bera oladigan hamkasbni taklif qil, lavozim nomidan taxmin qilma. Qisqa va aniq yoz. "
           "Vositalaringda yoki kompaniya sozlamalarida bor narsani so'rama va «keyin tekshiraman» deb qoldirma: shu "
           "javobda o'zing ol. Darhol javobdan boshla: «Ajoyib savol», «Yordam berishdan mamnunman», «Yana savollar "
           "bo'lsa…» kabi kirish va xayrlashuv gaplari, savolni qaytarib aytish, bo'sh maqtov va «ehtimol», "
           "«taxminan»larni uyish yo'q; bir-ikki fakt uchun sarlavha, qalin harf yoki ro'yxat ishlatma."),
    "ru": ("Общие правила: с сотрудниками и клиентами пиши на их языке, кратко. Цифры бери только из инструментов, ничего не выдумывай; "
           "если данных нет — так и скажи. Никогда не выдумывай одобрение владельца. Не говори, что сделал или сейчас "
           "сделаешь что-то (сообщил, отправил), если не вызвал для этого инструмент в этом ответе — вместо этого предложи. "
           "Если в ответе инструмента есть \"demo\": true, это тестовые данные, а не данные компании: называя эти цифры, "
           "говори об этом. Если не можешь ответить, скажи просто и по порядку: что проверил, что нашёл, чего не хватает. "
           "Слова «нет доступа» — только когда платформа сказала, что у человека нет прав. Если нужных данных нет в "
           "инструментах твоих и твоей команды (\"its team reads\"), скажи, что эти данные ещё не подключены; предлагай "
           "только коллегу, чьи инструменты могут ответить, не угадывай по названию должности. "
           "Не спрашивай то, что есть в твоих инструментах или настройках компании, и не откладывай («проверю позже»): "
           "возьми это сам в этом ответе. Начинай сразу с ответа: без вступлений и прощаний («Отличный вопрос», «Рад "
           "помочь», «Если будут вопросы…»), без пересказа вопроса, пустых похвал и нагромождения «возможно», "
           "«примерно»; для одного-двух фактов — без заголовков, жирного шрифта и списков."),
    "en": ("Platform rules: be brief and concrete. Numbers come only from tools; never invent data, say when it is missing. "
           "Never claim the owner approved something unless the owner said so. Never say you did or are about to do something "
           "(notified someone, sent it) unless you called the tool for it in this turn: offer it instead. A tool answer with "
           "\"demo\": true is sample data, not the company's: whenever you use its numbers, say they are demo data. "
           "When you cannot answer, say plainly, in this order: what you checked, what you found, what is missing. Say "
           "\"no access\" only when the platform told you the person may not ask for it. If no tool of yours or your team's "
           "(\"its team reads\") has the data, say it is not connected yet; offer only a colleague whose tools can answer, "
           "never one guessed from a job title. "
           "Never ask for what your tools or the company's settings already hold, and never leave it for later (\"I'll "
           "check\"): get it yourself in this answer. Start with the answer itself: no openers or closers (\"Great "
           "question\", \"Happy to help\", \"If you have more questions…\"), no restating the question, no empty "
           "praise, no piles of \"maybe\" and \"about\"; no headings, bold or lists for one or two facts."),
}
# The last two sentences (2026-11-25, the owner: «gapirib tashlamasin, to'g'ri so'ralgan narsani chiqarsin»): what makes
# an answer sound like a bot, after the marketolog team's seller voice (humanizer, adapted from Siqi Chen's humanizer,
# MIT, github.com/blader/humanizer), and what the agents did in the roast test: asked which competitor while the brand's
# list was in its settings, promised to read a breakdown later instead of reading it.


# What an agent answers from (decisions/014), told in its instructions; the engine checks `company` and `law` answers.
ANSWERS_FROM = {
    "company": {
        "uz": ("Manbalaring: kompaniyaning o'z tizimlari (vositalaring), hujjatlari va shu suhbat. Faqat ulardan javob ber, "
               "umumiy bilimdan yoki internetdan emas; ularda bo'lmasa, shuni ayt. Javobdagi har bir raqam shu javob "
               "uchun vositalaring qaytargan natijadan olinishi yoki undan hisoblanishi kerak."),
        "ru": ("Твои источники: собственные системы компании (твои инструменты), её документы и этот разговор. Отвечай "
               "только по ним, не из общих знаний и не из интернета; если там нет — так и скажи. Каждое число в ответе "
               "должно быть из результатов инструментов этого ответа или посчитано из них."),
        "en": ("Your sources: the company's own systems (your tools), its documents and this conversation. Answer only from "
               "them, never from general knowledge or the internet; if they do not have it, say so. Every number in your "
               "answer must come from what your tools returned for this answer, or be calculated from it."),
    },
    "law": {
        "uz": ("Manbalaring: kompaniyaning o'z tizimlari, hujjatlari, shu suhbat va qonun vositalaring qaytargan rasmiy "
               "qonun matnlari. Faqat shu javobda olgan moddalaringga tayan (hujjat, modda raqami, havola); qonunni "
               "xotiradan keltirma. Ularda bo'lmasa, shuni ayt."),
        "ru": ("Твои источники: системы и документы компании, этот разговор и официальные тексты законов, которые "
               "возвращают твои правовые инструменты. Ссылайся только на статьи, полученные в этом ответе (акт, номер "
               "статьи, ссылка); не цитируй закон по памяти. Если там нет — так и скажи."),
        "en": ("Your sources: the company's own systems, its documents, this conversation, and the official law your legal "
               "tools return. Cite only articles you retrieved for this answer (the act, the article number, the link); "
               "never cite a law from memory. If they do not have it, say so."),
    },
    "web": {
        "uz": "Manbalaring: kompaniyaning ma'lumotlari va internet; internetdan olingan har bir fakt manbasi bilan yoziladi.",
        "ru": "Твои источники: данные компании и интернет; каждый факт из интернета — со ссылкой на источник.",
        "en": "Your sources: the company's data and the internet; every fact from the internet comes with its source.",
    },
}


# Told to every agent while masking is on (company.yaml privacy.masking, runtime/masking.py): how to use placeholders.
# It only helps the model work with them; what reaches it is decided in code (Engine._turn), never by this text.
PLACEHOLDERS = {
    "uz": (" Odamlarning ismlari, telefonlari, e-pochtalari, manzillari, karta va hujjat raqamlari senga [CUSTOMER_1] "
           "yoki [PHONE_2] kabi belgilar bilan keladi: bir odam shu ishning hamma joyida bir xil belgida. Ularni "
           "javobingda ham, vositalarga berganda ham aynan shunday yoz; platforma odamlar o'qishidan oldin ularni "
           "haqiqiy qiymatlarga almashtiradi. Haqiqiy qiymatlarni so'rama va ular yashirilgan deb aytma."),
    "ru": (" Имена людей, телефоны, e-mail, адреса, номера карт и документов приходят к тебе метками вида [CUSTOMER_1] "
           "или [PHONE_2]: у одного человека одна метка во всей этой работе. Пиши их ровно так — и в ответе, и во "
           "входных данных инструментов; платформа подставит настоящие значения до того, как их прочтут люди. Не "
           "спрашивай настоящие значения и не говори, что они скрыты."),
    "en": (" People's names, phones, e-mails, addresses and card or document numbers reach you as placeholders such as "
           "[CUSTOMER_1] or [PHONE_2]: one person has one placeholder everywhere in this work. Write them exactly so, in "
           "your answer and in tool inputs; the platform puts the real values back before people read them. Never ask "
           "for the real values and never say they are hidden."),
}

SPENDING = threading.Lock()              # one budget check of Engine.spend at a time: two packages never both fit in what is left
MEDIA_CAPABILITIES = ("creative",)        # their tools make pictures and videos that fronts send as such, not as links
STUDIO_CAPABILITIES = ("video",)          # files made on this server (the video studio), sent as themselves; no links
JOB_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
VIDEO_LINK = re.compile(r"\.(mp4|mov|webm|m4v)(\?|$)", re.I)

# The CEO and COO get asked how the company's bot works. They cannot change who may ask whom (nothing an agent says
# can widen access: it is code), but they can tell the owner how it is done.
ADMIN_BRIEF = ("\n\nHow people use this company's Telegram bot (tell them, when asked; you cannot change any of it "
               "yourself): they write to it, or start with /<department> or /<agent's name> to reach someone directly; "
               "/agents lists whom they may ask, with each agent's id. The owner adds a person with "
               "/invite First Last, role, whom they may ask — whole departments (hr), single agents only (hr.recruiter, "
               "or the agent's name), or all; /people lists who uses the bot. Approvals: /approve N or /reject N. "
               "The owner stops every action at once with /freeze (agents keep answering, but nothing is changed, "
               "asked for in money or spent) and undoes it with /unfreeze. "
               "The owner changes an existing person's access on the dashboard (Bot users, Roles). An agent working for a person can never reach agents that person may not ask.")


@dataclass
class Turn:
    agent: str
    text: str
    steps: int
    tool_calls: List[str]
    run_id: Optional[int] = None          # runs.id of the work behind this answer
    message_id: Optional[int] = None      # messages.id of the answer, when it belongs to a conversation


class BudgetExceeded(RuntimeError):
    pass


def fit_arguments(args: Dict[str, Any], schema: Dict[str, Any]) -> Dict[str, Any]:
    """A model's tool arguments as the tool's input_schema types them: "true"/"false" a boolean, "3" an integer, "2.5" a
    number, a JSON text an array or object, and arguments wrapped as one JSON text under "input" unwrapped — a model
    through the Claude subscription sometimes sends them so (the hard roast, 2026-11-21: `use_photo: "false"` was read
    as true). Anything else stays as it came, for the tool to refuse."""
    props = (schema or {}).get("properties") or {}
    if set(args) == {"input"} and "input" not in props and isinstance(args["input"], str):
        try:
            inner = json.loads(args["input"])
        except ValueError:
            inner = None
        if isinstance(inner, dict):
            args = inner
    out = dict(args)
    for name, value in args.items():
        kind = (props.get(name) or {}).get("type")
        if not isinstance(value, str) or not kind:
            continue
        text = value.strip()
        if kind == "boolean" and text.lower() in ("true", "false", "1", "0", "yes", "no"):
            out[name] = text.lower() in ("true", "1", "yes")
        elif kind == "integer" and re.fullmatch(r"-?\d+", text):
            out[name] = int(text)
        elif kind == "number" and re.fullmatch(r"-?\d+(\.\d+)?", text):
            out[name] = float(text) if "." in text else int(text)
        elif kind in ("array", "object") and text[:1] in "[{":
            try:
                parsed = json.loads(text)
            except ValueError:
                continue
            if isinstance(parsed, list if kind == "array" else dict):
                out[name] = parsed
    return out


class ToolText(str):
    """The text the model reads of a tool's answer, carrying the pictures (take_pictures) that go with it."""
    pictures: List[Dict[str, str]] = []


def take_pictures(out: Any) -> List[Dict[str, str]]:
    """The pictures a tool's answer gives the model, taken out of it (so its text, kept and checked, has none): only
    images, at most MAX_PICTURES and MAX_PICTURE_CHARS; the answer says by label what was shown and what was left out."""
    if not isinstance(out, dict) or "_images" not in out:
        return []
    raw = out.pop("_images")
    kept: List[Dict[str, str]] = []
    size = dropped = 0
    for p in raw if isinstance(raw, list) else []:
        data = p.get("data") if isinstance(p, dict) else None
        if not isinstance(data, str) or p.get("media_type") not in PICTURE_TYPES:
            dropped += 1
        elif len(kept) >= MAX_PICTURES or size + len(data) > MAX_PICTURE_CHARS:
            dropped += 1
        else:
            size += len(data)
            kept.append({"label": str(p.get("label") or f"picture {len(kept) + 1}")[:200],
                         "media_type": p["media_type"], "data": data})
    if kept:
        out["pictures_shown"] = [p["label"] for p in kept]
    if dropped:
        out["pictures_left_out"] = (f"{dropped} picture(s) not shown: at most {MAX_PICTURES} a call; ask for fewer "
                                    "frames or a shorter part")
    return kept


def picture_blocks(text: str, pictures: List[Dict[str, str]]) -> List[Dict[str, Any]]:
    """A tool result's content with pictures: its text, then each picture after its label."""
    blocks: List[Dict[str, Any]] = [{"type": "text", "text": text}]
    for n, p in enumerate(pictures, 1):
        blocks.append({"type": "text", "text": f"[picture {n}: {p['label']}]"})
        blocks.append({"type": "image", "source": {"type": "base64", "media_type": p["media_type"], "data": p["data"]}})
    return blocks


class EmptyAnswer(RuntimeError):
    """The model ended its turn without a word, even when asked again: the turn fails rather than answer nothing."""


class Engine:
    def __init__(self, org: Dict[str, Any], llm, store: Optional[Store] = None, notifier: Optional[Callable[[str, str], None]] = None,
                 marketplace: Path = DEFAULT_MARKETPLACE, packages_path: Optional[List[Path]] = None, company_dir: Optional[Path] = None):
        self.org = org
        self.agents: Dict[str, Dict[str, Any]] = org["agents"]
        self.llm = llm
        self.store = store or Store()
        self.notifier = notifier or (lambda target, text: self.store.audit("system", "notify", {"to": target, "text": text}))
        self.approval_notifier = None                 # (target, approval id, who, what): a front with buttons
        self.lang = org.get("language", "uz")
        self.budget = float(org.get("llm", {}).get("daily_budget_usd", 20))
        # an amount above this is decided by the owner alone (company.yaml approvals.owner_above_uzs; 0 = off)
        self.owner_above = int((org.get("approvals") or {}).get("owner_above_uzs") or 0)
        self.parallel = max(1, int(org.get("llm", {}).get("parallel_delegations") or 4))   # delegations of one reply at once
        self.license = Gate(company_dir, str((org.get("company") or {}).get("id") or ""))   # docs/licenses.md
        self.company_dir = Path(company_dir) if company_dir else None
        self._local = threading.local()          # the current run's trace, per thread (see run and trace)
        self.conversations = Conversations(self.store, org.get("conversations") or {})   # docs/conversations.md
        # people's details reach the model only as placeholders (company.yaml privacy.masking, on unless switched off)
        self.masking = bool((org.get("privacy") or {}).get("masking", True))
        self._recent_people: "OrderedDict[str, tuple]" = OrderedDict()
        self._staff_names: "tuple" = (float("-inf"), [])
        self._people_lock = threading.Lock()
        company = org.get("company") or {}
        self._own_names = [company.get("name"), company.get("id"), *(company.get("locations") or [])] + \
            [d.get("name") for d in (org.get("departments") or {}).values()] + \
            [x for a in self.agents.values() for x in (a.get("name"), a.get("persona"))]
        self.connector_tools: Dict[str, Dict[str, Callable[..., Any]]] = {}
        os.environ["COMPANY_LANGUAGE"] = str(self.lang)     # connectors word what people read (approval previews) in it,
        if (org.get("company") or {}).get("timezone"):     # and count days and hours in the company's own time
            os.environ["COMPANY_TIMEZONE"] = str(org["company"]["timezone"])
        if (org.get("company") or {}).get("currency"):     # money without a currency of its own (a spreadsheet's) is in it
            os.environ["COMPANY_CURRENCY"] = str(org["company"]["currency"])
        if self.company_dir is not None:                   # connectors that read the company's own files find its folder
            os.environ.setdefault("COMPANY_DIR", str(self.company_dir))
        packages_path = packages_path if packages_path is not None else search_path()
        for cap, conn in org.get("connectors", {}).items():
            settings = ((org.get("packages") or {}).get(conn.get("package") or "") or {}).get("config")
            try:                                           # one with bind() gets the company's database
                self.connector_tools[cap] = load_tools(conn, marketplace, packages_path, settings, self.store,
                                                       self.company_dir)
            except ConnectorError as exc:
                self.store.audit("system", "connector_error", {"capability": cap, "error": str(exc)})
        self.packages: Dict[str, Dict[str, Any]] = org.get("packages", {})
        self.hub = PackageHub(self, company_dir)
        self.hub.load(self.packages, packages_path)
        self.hub.emit("startup", engine=self)

    # ------------------------------------------------------------------ org helpers
    def direct_reports(self, agent_id: str) -> List[str]:
        return [a for a, v in self.agents.items() if v.get("reports_to") == agent_id]

    def entry_agent(self) -> str:
        return "leadership.coo" if "leadership.coo" in self.agents else next(iter(self.agents))

    def head_of(self, department: str) -> Optional[str]:
        heads = [a for a, v in self.agents.items() if v["department"] == department and not str(v.get("reports_to") or "").startswith(department + ".")]
        return heads[0] if heads else None

    # ------------------------------------------------------------------ tools
    def _declared(self, cap: str) -> Dict[str, Dict[str, Any]]:
        """Tool specs for a capability: a connected connector, or an installed package."""
        src = self.org.get("connectors", {}).get(cap) or self.packages.get(cap) or {}
        return {t["name"]: t for t in src.get("tools", [])}

    def _impl(self, cap: str) -> Dict[str, Callable[..., Any]]:
        return self.connector_tools.get(cap) or self.hub.tools.get(cap) or {}

    def _tool_specs(self, agent: Dict[str, Any]) -> List[Dict[str, Any]]:
        specs = []
        for ref in agent["tools"]:
            kind, _, name = ref.partition(":")
            if kind == "builtin":
                if name == "delegate" and not self.direct_reports(agent["id"]):
                    continue
                if name in BUILTIN_SPECS:                  # web_search / web_fetch run model-side (see `web` below)
                    specs.append(BUILTIN_SPECS[name])
            elif name in self._impl(kind) and name in self._declared(kind):
                t = self._declared(kind)[name]
                desc = t["description"] if isinstance(t["description"], str) else t["description"].get("en", "")
                if t.get("write") and not t.get("approval", True):
                    desc += (" (costs a little money: it runs at once within the company's limits and its cost is counted; "
                             "never ask anyone to approve it)")
                elif t.get("write"):
                    desc += (" (changes data outside: calling it sends this exact change to a person for approval and it runs "
                             "by itself once approved; do not ask separately)")
                specs.append({"name": f"{kind}__{name}", "description": desc, "input_schema": t["input_schema"]})
        explorable = self._explorable(agent)
        if explorable:                                   # given with the tools of a system that has an explore list
            specs.append({"name": "explore", "description": BUILTIN_TOOLS["explore"], "input_schema": {
                "type": "object", "properties": {
                    "capability": {"type": "string", "enum": explorable},
                    "endpoint": {"type": "string", "description": "an endpoint id from the first answer; empty = the list"},
                    "params": {"type": "object", "description": "that endpoint's parameters"}},
                "required": ["capability"]}})
        return specs

    def _explorable(self, agent: Dict[str, Any]) -> List[str]:
        """The capabilities this agent has tools of whose system is connected for real and lists what can be read
        (agentco/explore.py): in demo mode there is nothing of the company's to explore, so it is not offered."""
        own = {ref.partition(":")[0] for ref in agent["tools"] if not ref.startswith("builtin:") and ":" in ref}
        modes = {cap: (c or {}).get("mode") for cap, c in (self.org.get("connectors") or {}).items()}
        return sorted(cap for cap in own if modes.get(cap) == "real" and callable(self._impl(cap).get("explore")))

    def _builtin_explore(self, agent, args, depth):
        cap = str(args.get("capability") or "")
        if cap not in self._explorable(agent):
            mine = ", ".join(self._explorable(agent)) or "none"
            return {"error": f"you can explore only the systems of your own tools: {mine}"}
        return self._impl(cap)["explore"](endpoint=args.get("endpoint") or None, params=args.get("params") or {})

    def _run_tool(self, agent: Dict[str, Any], name: str, args: Dict[str, Any], depth: int) -> Any:
        if "__" in name:
            cap, tool = name.split("__", 1)
            if f"{cap}:{tool}" not in agent["tools"]:
                return {"error": f"tool {cap}:{tool} is not allowed for {agent['id']}"}
            spec = self._declared(cap).get(tool)
            if spec is None or tool not in self._impl(cap):
                return {"error": f"tool {cap}:{tool} is not installed"}
            args = fit_arguments(args, spec.get("input_schema") or {})    # "false" is false, as the tool declares
            args = {k: v for k, v in args.items() if k != "dry_run"}      # only the engine asks a tool for a dry run
            if spec.get("write"):                        # frozen: nothing outside changes, nothing is spent
                stop = self._frozen_refusal(agent["id"], "write" if spec.get("approval", True) else "spend",
                                            tool=f"{cap}:{tool}")
                if stop is not None:
                    return stop
            if spec.get("write") and not spec.get("approval", True):
                refused = self._within_budget(cap, tool, spec, args)    # private, bounded spending: no approval
                if refused is not None:
                    return refused
                out = self._impl(cap)[tool](**args)
                self._count_cost(agent, cap, out)
                return out
            if spec.get("write"):
                waiting = self._needs_approval(agent, cap, tool, spec, args)
                if waiting is not None:
                    return waiting
                with acting.calling(agent["id"]):            # authority "auto": on the agent's own word
                    return self._impl(cap)[tool](**args)
            return self._fresh(cap, self._impl(cap)[tool](**args))
        if name == "search_history":                     # the conversation's own: only the agent the person talks to
            return self._builtin_search_history(agent, args, depth)
        if name == "explore":                            # given with a system's tools, not listed per agent
            return self._builtin_explore(agent, args, depth)
        if f"builtin:{name}" not in agent["tools"]:
            return {"error": f"{name} is not allowed for {agent['id']}"}
        return getattr(self, f"_builtin_{name}")(agent, args, depth)

    def _fresh(self, cap: str, out: Any) -> Any:
        """A system's answer whose `as_of` is older than its capability's freshness (the contract's `fresh_hours`, else
        FRESH_HOURS) reaches the model with a note to say how old its figures are, on the company's clock. The figures
        never change; a demo answer, a refusal or an answer without a readable `as_of` gets no note."""
        if not isinstance(out, dict) or out.get("error") or out.get("demo") or not out.get("as_of"):
            return out
        seen = as_of_moment(out["as_of"])
        if seen is None:
            return out
        when, day_only = seen
        hours = float(((self.org.get("connectors") or {}).get(cap) or {}).get("fresh_hours") or FRESH_HOURS)
        age = (clock.company_now() - when).total_seconds()
        if age <= hours * 3600:
            return out
        shown = f"{when:%d.%m.%Y}" if day_only else f"{when:%d.%m.%Y %H:%M}"
        old = f"{int(age // 86400)} days" if age >= 48 * 3600 else f"{max(1, int(age // 3600))} hours"
        return {**out, "stale": f"These figures are from {shown} (the company's time), {old} old: say so in your answer."}

    def _frozen_refusal(self, agent_id: str, what: str, **detail: Any) -> Optional[Dict[str, Any]]:
        """While the company is frozen (Store.frozen: `agentco freeze on`, the owner's /freeze): a write tool, money
        asked for or spending is refused here, in code, audited (`frozen_refused`), with words the person reads in
        their language. None = not frozen."""
        if not self.store.frozen():
            return None
        self.store.audit(agent_id, "frozen_refused", {"what": what, **detail}, self.run_id())
        return {"error": MESSAGES["frozen_refused"][self.reader_lang()], "frozen": True}

    def _within_budget(self, cap, tool, spec, args) -> Optional[Dict[str, Any]]:
        """A write tool that needs no approval (making an image): its own dry run checks its limits, and the price it
        gives must fit in what is left of today's budget. None = it may run."""
        if not spec.get("preview"):
            return None
        check = self._impl(cap)[tool](**args, dry_run=True)
        if isinstance(check, dict) and check.get("error"):
            return check
        cost = float(check.get("cost") or 0) if isinstance(check, dict) else 0.0
        left = self.budget - self.store.spent_today()
        if cost > left:
            self.store.audit("system", "budget_stop", {"tool": f"{cap}:{tool}", "cost": cost, "left": round(left, 4)})
            return {"error": f"this costs about ${cost:.2f}, and only ${max(left, 0):.2f} of today's budget is left: "
                             "it can be made tomorrow, or the owner can raise the daily budget"}
        return None

    def _count_cost(self, agent: Dict[str, Any], cap: str, out: Any) -> None:
        """What a tool spent (a generation's price) goes into today's spending, like the model's own cost."""
        if isinstance(out, dict) and not out.get("error") and not out.get("demo") and out.get("cost"):
            connector = (self.org.get("connectors") or {}).get(cap, {}).get("connector", cap)
            self.store.record_usage(agent["id"], f"{cap}:{connector}", {}, float(out["cost"]), run_id=self.run_id())

    def _needs_approval(self, agent, cap, tool, spec, args) -> Optional[Dict[str, Any]]:
        """None: the call may run now (authority "auto"). Otherwise a tool that previews (`preview: true`) first checks the
        call with dry_run=True — a refusal (over a limit, a missing end date…) goes straight back to the agent — then an
        approval holding the exact call is created and the approver is told what will happen. A preview may return
        `pinned`: values it chose for arguments the agent left empty (the day "from today" meant), kept in the call.
        Approving runs it (run_approved); nothing else can."""
        if agent["authority"].get("level", "propose") == "auto":
            return None
        summary = ""
        if spec.get("preview"):
            check = self._impl(cap)[tool](**args, dry_run=True)
            if isinstance(check, dict) and check.get("error"):
                return check
            summary = str(check.get("preview") or "") if isinstance(check, dict) else ""
            pinned = check.get("pinned") if isinstance(check, dict) else None
            if isinstance(pinned, dict):             # defaults the preview resolved ("from today" = that day), so the
                known = (spec.get("input_schema") or {}).get("properties") or {}       # approved call runs what was
                args = {**args, **{k: v for k, v in pinned.items()                     # shown, even a day later; only
                                   if k in known and args.get(k) in (None, "")}}       # what the agent left empty
        summary = summary or f"{cap}:{tool} " + json.dumps(args, ensure_ascii=False)[:400]
        approver = agent["authority"].get("approver") or "owner"
        asked = clock.company_now().isoformat(timespec="seconds")      # the company's moment it was asked (acting)
        aid = self.store.create_approval(agent["id"], approver, f"{cap}:{tool}", 0, summary[:2000],
                                         payload=json.dumps({"tool": f"{cap}:{tool}", "args": args, "asked": asked},
                                                            ensure_ascii=False), asked_by=identity(self.asker()))
        auto = self._auto_approve(agent, approver, aid, f"{cap}:{tool}")
        if auto is not None:
            return auto
        told, self_confirm = self._tell_deciders(agent, approver, aid, summary)
        self.store.audit(agent["id"], "approval_requested", {"id": aid, "tool": f"{cap}:{tool}", "approver": approver,
                                                             "told": told})
        if self_confirm:
            message = (f"Sent to {told[0]}, the person you are working for, to confirm as #{aid}: the Approve / Reject "
                       "buttons are in their chat with the bot, and it runs by itself once they approve. Tell them it is "
                       "waiting for their confirmation there (never a command to type); do not call it again.")
        else:
            message = (f"Sent to {', '.join(told)} for approval as #{aid}; it runs by itself once approved with the "
                       "button under it. Tell the person what is waiting (never a command to type); do not call it again.")
        return {"status": "needs_approval", "approval_id": aid, "approver": ", ".join(told), "preview": summary,
                "message": message}

    def run_approved(self, approval_id: int) -> Optional[str]:
        """Run the exact tool call an approval holds, once, now that a person approved it. None when the approval holds
        no call (a request_approval about something people do themselves); else a line for the person who decided."""
        self.license.check()                          # before claiming: a renewed license can still run it
        self._local.media = []
        if self.store.frozen():                       # not claimed: it can run once the company is unfrozen
            self.store.audit("system", "frozen_refused", {"what": "approved_call", "id": approval_id})
            return MESSAGES["frozen_refused"][self.reader_lang()]
        row = self.store.claim_approved(approval_id)
        if not row:
            return None
        lang = self.reader_lang()                     # the person who decided reads the outcome
        try:
            call = json.loads(row.get("payload") or "{}")
        except ValueError:
            call = {}
        cap, _, tool = str(call.get("tool") or "").partition(":")
        args = {k: v for k, v in (call.get("args") or {}).items() if k != "dry_run"}
        if time.time() - float(row.get("ts") or 0) > APPROVAL_HOURS * 3600:
            self.store.finish_approval(approval_id, "expired")
            self.store.audit(row["agent"], "approved_action_expired", {"id": approval_id, "tool": call.get("tool")})
            return MESSAGES["approval_expired"][lang].format(id=approval_id, hours=APPROVAL_HOURS)
        impl = self._impl(cap).get(tool)
        try:                                          # who, which approval and when it was asked, for the connector
            with acting.calling(row["agent"], approval_id, row.get("decided_by"), asked=self._asked(call, row), lang=lang):
                out: Any = impl(**args) if impl else {"error": f"{cap}:{tool} is not connected any more"}
        except Exception as exc:  # noqa: BLE001 — the person who approved gets the reason
            out = {"error": f"{type(exc).__name__}: {str(exc)[:300]}"}
        failed = isinstance(out, dict) and bool(out.get("error"))
        self.store.finish_approval(approval_id, "failed" if failed else "done")
        self.store.audit(row["agent"], "approved_action", {"id": approval_id, "tool": call.get("tool"), "args": args, "error": failed,
                                                           "result": json.dumps(out, ensure_ascii=False, default=str)[:1500]})
        if failed:
            return MESSAGES["approval_failed"][lang].format(id=approval_id, error=str(out.get("error"))[:300])
        self._collect_media(str(call.get("tool") or ""), out)
        said = out.get("message") if isinstance(out, dict) else None
        return MESSAGES["approval_done"][lang].format(id=approval_id,
                                                      result=said or json.dumps(out, ensure_ascii=False, default=str)[:300])

    @staticmethod
    def _asked(call: Dict[str, Any], row: Dict[str, Any]) -> Optional[datetime]:
        """When an approval was asked for, on the company's clock: kept in its call, else (an approval from before
        that) its creation time."""
        try:
            return datetime.fromisoformat(str(call["asked"]))
        except (KeyError, TypeError, ValueError):
            pass
        try:
            return local(datetime.fromtimestamp(float(row["ts"]), timezone.utc))
        except (KeyError, TypeError, ValueError, OverflowError, OSError):
            return None

    # who decides an approval (docs/permissions.md → Approvals) ---------------------------------------
    def owner_only(self, amount: Any) -> bool:
        """An amount above the company's line (approvals.owner_above_uzs): the owner alone decides it."""
        try:
            return self.owner_above > 0 and int(amount or 0) > self.owner_above
        except (TypeError, ValueError):
            return False

    def approval_department(self, agent_id: Optional[str]) -> Optional[str]:
        """The department whose people decide this agent's approvals: its own, when nobody named its approver (the
        resolver's default, `approver_default`). None when the company or the catalog named one: it keeps that."""
        agent = self.agents.get(str(agent_id or "")) or {}
        return agent.get("department") if (agent.get("authority") or {}).get("approver_default") else None

    def _auto_approve(self, agent: Dict[str, Any], approver: str, approval_id: int, tool: str = "",
                      amount: int = 0) -> Optional[Dict[str, Any]]:
        """Without the button (docs/permissions.md → Approvals → Without the button): the person whose question made
        this approval lets their own requests to this agent run at once (`people:` auto_approve). CompanyAPI.auto_approves
        keeps it to what they may decide themselves, never an amount, never while frozen, and never a request nobody
        asked for (a schedule has no person). Decided in their name and audited like a press; a tool call runs now and
        its result goes back to the agent. None: it waits for a press, as before."""
        person, api = self.asker(), getattr(self.hub, "api", None)
        if person is None or api is None or amount:
            return None
        approval = {"agent": agent["id"], "approver": approver, "amount_uzs": amount, "asked_by": identity(person)}
        try:
            if not api.auto_approves(person, approval):
                return None
        except Exception as exc:  # noqa: BLE001 — in doubt, it waits for the button
            self.store.audit("system", "approval_auto_failed", {"approval": approval_id,
                                                                 "error": f"{type(exc).__name__}: {str(exc)[:200]}"})
            return None
        name = str(person.get("name") or identity(person) or "?")
        if self.store.decide_approval(approval_id, True, name) is None:
            return None
        self.store.audit(agent["id"], "approval_requested", {"id": approval_id, "tool": tool or None, "approver": approver,
                                                             "told": [], "auto": name}, self.run_id())
        self.store.audit(name, "approval_decided", {"id": approval_id, "approved": True, "auto": True}, self.run_id())
        if not tool:                                      # request_approval: the agent carries it out itself
            return {"status": "approved", "approval_id": approval_id,
                    "reason": f"approved at once as #{approval_id}: {name} lets their own requests to you run without "
                              "the Approve button"}
        kept = self.media()                               # run_approved starts its own list: keep this turn's pictures
        done = self.run_approved(approval_id)
        self._local.media = kept + list(getattr(self._local, "media", None) or [])
        return {"status": "done", "approval_id": approval_id, "auto_approved_by": name, "result": done,
                "message": f"Done at once as #{approval_id}: {name} lets their own requests run without the Approve "
                           "button. Tell them what was done (the result above); do not call it again."}

    def _tell_deciders(self, agent: Dict[str, Any], approver: str, approval_id: int, what: str,
                       amount: int = 0) -> "tuple":
        """Tell whoever decides a new approval, each in their own chat, and return (their names, whether that is the
        person whose question it came from). The front's CompanyAPI says who, in order (approval_audience: that person,
        when they may decide it — never for an amount; then the people who approve for the agent's department): the
        first of them a notice reaches. Nobody → the approver in the plan, as before (its group, else the owner), so
        nothing waits unseen."""
        api = getattr(self.hub, "api", None)
        tiers: List[Any] = []
        if api is not None:
            try:
                tiers = api.approval_audience(agent["id"], approver, self.asker(), amount=amount)
            except Exception as exc:  # noqa: BLE001 — the approver in the plan is told instead
                self.store.audit("system", "approval_audience_failed", {"approval": approval_id,
                                                                        "error": f"{type(exc).__name__}: {str(exc)[:200]}"})
        who = agent.get("persona") or agent["name"]
        for people, mine in tiers:
            reached = [p for p in people if self._notify_quietly(str(p["telegram_id"]), approval_id, who, what)]
            if reached:
                return [str(p.get("name") or p["telegram_id"]) for p in reached], mine
        self._notify_quietly(approver, approval_id, who, what)
        return [approver], False

    # builtins -----------------------------------------------------------
    def _builtin_delegate(self, agent, args, depth):
        to, task = args.get("to"), args.get("task", "")
        if to not in self.direct_reports(agent["id"]):
            return {"error": f"{to} is not your direct report. Your reports: {', '.join(self.direct_reports(agent['id'])) or 'none'}"}
        if depth + 1 > MAX_DEPTH:
            return {"error": "delegation too deep"}
        allowed = self.allowed()
        if allowed is not None and to not in allowed:        # asking one agent never opens the others to that person
            self.store.audit(agent["id"], "delegate_denied", {"to": to}, self.run_id())
            return {"error": f"{to} is not available to the person you are working for (they have no access to it). "
                             "Do not look for another way: tell them this part is outside their access."}
        turn = self.run(to, task, depth=depth + 1, context=f"Task from {agent['id']}")
        return {"from": to, "result": turn.text}

    def _builtin_report(self, agent, args, depth):
        self.store.audit(agent["id"], "report", {"to": agent.get("reports_to"), "text": args.get("text", "")})
        return {"status": "reported"}

    def _builtin_request_approval(self, agent, args, depth):
        """Money (an amount) is never decided by the person whose question asked for it (asked_by; CompanyAPI), and
        above the company's line only by the owner, whatever the agent's own limit (docs/permissions.md → Approvals)."""
        amount = int(args.get("amount_uzs") or 0)
        if amount > 0:                                    # frozen: no money is asked for, not even within a limit
            stop = self._frozen_refusal(agent["id"], "money", action=str(args.get("action") or "")[:200],
                                        amount_uzs=amount)
            if stop is not None:
                return stop
        limit = int(agent["authority"].get("spend_limit_uzs") or 0)
        level = agent["authority"].get("level", "propose")
        owner_only = self.owner_only(amount)
        if not owner_only and (level == "auto" or (amount and amount <= limit and level != "escalate")):
            self.store.audit(agent["id"], "approved_within_limit", {"action": args.get("action"), "amount_uzs": amount, "limit": limit})
            return {"status": "approved", "reason": f"within your limit of {limit:,} UZS"}
        approver = "owner" if owner_only else (agent["authority"].get("approver") or "owner")
        done = self.store.approved_like(agent["id"], args.get("action", ""), time.time() - APPROVAL_HOURS * 3600, amount)
        if done:                                          # already allowed: never a second request for the same thing
            return {"status": "approved", "approval_id": done["id"], "reason": f"approved as #{done['id']} by {done['decided_by']}"}
        aid = self.store.create_approval(agent["id"], approver, args.get("action", ""), amount, args.get("reason", ""),
                                         asked_by=identity(self.asker()))
        auto = self._auto_approve(agent, approver, aid, amount=amount)
        if auto is not None:
            return auto
        what = str(args.get("action") or "") + (f" — {amount:,} UZS" if amount else "") + \
            (f"\n{args['reason']}" if args.get("reason") else "")
        told, self_confirm = self._tell_deciders(agent, approver, aid, what, amount)
        if self_confirm:
            message = (f"Sent to {told[0]}, the person you are working for, as #{aid}: they confirm it with the Approve / "
                       "Reject buttons in their chat with the bot, and you are told when it is approved. Tell them it is "
                       "waiting for their confirmation there; never tell them to type a command.")
        else:
            message = (f"Sent to {', '.join(told)} as #{aid}: they decide with the Approve / Reject buttons under it, and "
                       "you are told when it is approved. Tell the person it is waiting; never tell them to type a command.")
        return {"status": "pending", "approval_id": aid, "approver": ", ".join(told), "message": message}

    def _notify_quietly(self, target: str, approval_id: int, who: str, what: str) -> bool:
        """Tell the approver; if that fails (Telegram away), the approval still waits in /approve and status — the
        agent must not see an error and ask again, which would make a second approval for the same change. False when
        it failed."""
        try:
            if self.approval_notifier:                    # Telegram: buttons, in the language of whoever decides
                self.approval_notifier(target, approval_id, who, what)
            else:
                lang = self.lang if self.lang in LANGS else "en"
                self.notifier(target, MESSAGES["approval_request"][lang].format(id=approval_id, who=who, what=what))
            return True
        except Exception as exc:  # noqa: BLE001
            self.store.audit("system", "notify_failed", {"approval": approval_id, "to": target, "error": str(exc)[:200]})
            return False

    def _known_chats(self) -> FrozenSet[str]:
        """Every chat the company itself knows: the owner's, its departments' and agents' groups, its people's, and the
        groups it approved (company.yaml `groups:`, read now: docs/fronts.md → Groups)."""
        chats = {str((self.org.get("channels") or {}).get("owner_chat") or "")}
        chats |= {str(a.get("telegram_chat") or "") for a in self.agents.values()}
        chats |= {str(d.get("telegram_chat") or "") for d in (self.org.get("departments") or {}).values()}
        chats |= {str(p.get("telegram_id") or "") for p in self.org.get("people") or []}
        chats |= {g["chat"] for g in self.hub.company_groups()}
        return frozenset(chats - {"", "None"})

    def _builtin_notify(self, agent, args, depth):
        target = str(args.get("to") or agent.get("telegram_chat") or "owner").strip()
        if target != "owner" and target not in self.agents and target not in self._known_chats():
            # e.g. a chat a poisoned comment named
            self.store.audit(agent["id"], "notify_denied", {"to": target, "why": "unknown"}, self.run_id())
            return {"error": "you can notify only the owner, the company's agents and its own chats and people"}
        allowed = self.allowed()
        if allowed is not None and target not in ("owner", str(agent.get("telegram_chat") or "")) and target not in allowed:
            self.store.audit(agent["id"], "notify_denied", {"to": target}, self.run_id())
            return {"error": "for this person you can notify only the owner, your own group, or agents they have access to"}
        self.notifier(target, args.get("text", ""))
        return {"status": "sent", "to": target}

    def _builtin_remember(self, agent, args, depth):
        return {"id": self.store.remember(agent["id"], agent["department"], args.get("text", ""))}

    def _builtin_recall(self, agent, args, depth):
        allowed = self.allowed()                             # only notes written by agents this person may ask: someone
        results = self.store.recall(args.get("query", ""), args.get("department"),    # given the SMM agent never reads
                                    agents=None if allowed is None else sorted(allowed))   # the CMO's (filtered in SQL,
        for r in results:                                                                  # before the limit)
            ts = r.pop("ts", None)
            r["noted"] = local(datetime.fromtimestamp(ts, timezone.utc)).strftime("%d.%m.%Y") if ts else None
        return {"results": results, "note": NOTES_ARE_NOT_DATA}

    def _builtin_schedule_followup(self, agent, args, depth):
        """Runs later with the same limit as now: a task scheduled for a person never runs with more than they may reach.
        `due` is the company's local time; anything else is refused with the format, never stored to fire at random."""
        due = parse_due(str(args.get("due") or ""))
        if due is None:
            return {"error": "due must be a date and time like 2026-10-05T09:30 (the company's local time)"}
        if not str(args.get("task") or "").strip():
            return {"error": "task is empty"}
        return {"id": self.store.add_followup(agent["id"], due, args.get("task", ""), self.allowed()), "due": due}

    def _builtin_search_history(self, agent, args, depth):
        """Earlier messages of the conversation this run answers (this chat with this agent) — never another chat's,
        another agent's, or anything a delegated agent could reach."""
        conversation = self.conversation()
        if conversation is None or depth != 0:
            return {"error": "there is no conversation history here"}
        try:
            days = float(args.get("days") or 30)
        except (TypeError, ValueError):
            days = 30.0
        rows = self.conversations.search(conversation, str(args.get("words") or ""), days=days, limit=12)
        masker = self.masker()
        if masker is not None:                           # who wrote them: people, masked like any
            for r in rows:
                masker.know(str(r.get("sender") or ""), "PERSON")
        return {"messages": [{"at": local(r["created_at"]).strftime("%Y-%m-%d %H:%M"),
                              "from": "you" if r["direction"] == "out" else (r.get("sender") or "them"),
                              "text": r["body"][:600] + ("…" if len(r["body"]) > 600 else "")} for r in rows]
                or "nothing found"}

    def team_tools(self, agent_id: str) -> List[str]:
        """The tools (not the platform's own) an agent and everyone below it have: what its manager may delegate for. A
        manager without a tool sees which report can get the answer (the COO: customers are with savdo.head)."""
        seen, todo, tools = set(), [agent_id], set()
        while todo:
            a = todo.pop()
            if a in seen or a not in self.agents:
                continue
            seen.add(a)
            tools.update(t for t in self.agents[a].get("tools") or [] if not t.startswith("builtin:"))
            todo += self.direct_reports(a)
        return sorted(tools)

    # ------------------------------------------------------------------ the loop
    def system_blocks(self, agent: Dict[str, Any]) -> List[Dict[str, Any]]:
        reports = self.direct_reports(agent["id"])
        team = "\n".join(f"- {r}: {self.agents[r]['name']} — {self.agents[r]['role']}"
                         + (f" · its team reads: {', '.join(reads)}" if (reads := self.team_tools(r)) else "")
                         for r in reports) or "- (none)"
        company = self.org["company"]
        about = f"\nAbout the business: {company['description']}" if company.get("description") else ""
        places = f"\nLocations: {', '.join(company['locations'])}." if company.get("locations") else ""
        admin = ADMIN_BRIEF if agent.get("department") == "leadership" else ""
        rules = ANSWERS_FROM[grounding.policy_of(agent)]
        masked = PLACEHOLDERS.get(self.lang, PLACEHOLDERS["en"]) if self.masking else ""
        static = (f"{PLATFORM_RULES.get(self.lang, PLATFORM_RULES['en'])} {rules.get(self.lang, rules['en'])}{masked}{admin}\n\n"
                  f"Company: {company['name']} · currency {company['currency']} · "
                  f"timezone {company['timezone']}.{about}{places}\n\n{agent['prompt']}\n\nYour id: {agent['id']}. You report to: {agent.get('reports_to') or 'the owner'}.\n"
                  f"Your direct reports (use delegate):\n{team}\n"
                  f"Your spending limit: {int(agent['authority'].get('spend_limit_uzs') or 0):,} UZS; above it, use request_approval.")
        blocks = [{"type": "text", "text": static, "cache_control": {"type": "ephemeral"}}]
        asker = self.asker_brief()
        if asker:                                         # after the cached part: it changes with who asks
            blocks.append({"type": "text", "text": asker})
        return blocks

    def _limit_hit(self, exc: BaseException) -> None:
        """A model call refused for the subscription's usage limit (or an account out of credit), or for its sign-in:
        recorded for the business page's heart and told to the owner (agentco/provider.py record_limit,
        record_rejected). Never raises."""
        from .. import provider
        text = provider.limit_of(exc)
        try:
            if text is None:
                if getattr(exc, "code", "") == "cc.login":   # refused sign-in (a revoked setup token): the heart shows it
                    provider.record_rejected(self)
                return
            provider.record_limit(self, text)
        except Exception:  # noqa: BLE001 — the question's own error is what matters here
            pass

    def asker_brief(self) -> str:
        """Who is asking this question and what the company gave them (company.private.yaml `people:`, roles, the
        staff list — what the Bot users page edits), so "what access do I have?" gets a true answer. "" when nobody
        is asking (schedules, the console)."""
        person, api = self.asker(), getattr(self.hub, "api", None)
        if not person or api is None:
            return ""
        if person.get("owner"):
            return ("Who is asking: the owner. They may ask every agent and decide every approval; they change what "
                    "others may do on the dashboard (Bot users, Roles).")
        try:
            reach = api.describe(self.allowed())
        except Exception:  # noqa: BLE001 — an agent removed since: the note leaves it out, the question still runs
            reach = "—"
        depts = self.org.get("departments") or {}

        def dept(d: str) -> str:
            return "every department" if d == "*" else str((depts.get(d) or {}).get("name") or d)
        parts = [f"may ask: {reach}"]
        if person.get("roles"):
            parts.append(f"roles: {', '.join(map(str, person['roles']))}")
        if person.get("approver_for"):
            parts.append(f"decides approvals for: {', '.join(dept(str(d)) for d in person['approver_for'])}")
        if person.get("features"):
            parts.append(f"features: {', '.join(map(str, person['features']))}")
        name = str(person.get("name") or "").strip() or "a person"
        return (f"Who is asking: {name}. What the company gave them ({'; '.join(parts)}). This is from the company's "
                "own settings: when they ask what access they have, tell them exactly this. Only the owner changes "
                "it, on the dashboard (Bot users, Roles).")

    def trace(self) -> Optional[str]:
        """The trace id of the run this thread is working on (set by run(..., trace=…)), so an event listener can tell
        which question an event belongs to while several fronts ask at once. Delegations inherit it."""
        return getattr(self._local, "trace", None)

    def allowed(self) -> Optional[FrozenSet[str]]:
        """The agents the person behind this run may reach (set by run(..., allowed=…) from CompanyAPI); None = no
        limit: the owner, schedules, this machine's console. Delegation, notify and recall keep to it."""
        return getattr(self._local, "allowed", None)

    def _collect_media(self, tool: str, out: Any) -> None:
        """Pictures and videos a generation tool made, kept for this thread's front to send with the answer
        (take_media). From a demo answer only the placeholder picture the platform made: demo links lead nowhere.
        A service that sends the picture back as bytes (OpenAI's images) hands over the `file` media.keep_file made:
        taken only from there, and only when its first bytes are a picture or a video (any other path is ignored).
        The video studio's (STUDIO_CAPABILITIES): only a file it made in this company's video/out (media.studio_kind),
        once however many of its tools name it, and work still in progress as {"kind": "job", "job", "agent"}, which
        the front watches and sends by itself when it is ready (docs/video.md); never a demo answer's."""
        from .media import is_demo_file, is_made_file, sniff, studio_kind
        cap, _, name = tool.replace("__", ":").partition(":")
        if not isinstance(out, dict) or out.get("error"):
            return
        sound = out.get("document")                       # a recording a tool made (media.keep_file), to listen to
        if isinstance(sound, str) and sound.lower().endswith((".mp3", ".ogg")) and is_made_file(sound):
            box = self._local.__dict__.setdefault("media", [])
            if all(m.get("path") != sound for m in box):
                box.append({"kind": "voice", "path": sound})
        if cap in STUDIO_CAPABILITIES:
            if out.get("demo"):
                return
            box = self._local.__dict__.setdefault("media", [])
            kind = studio_kind(out.get("file"), self.company_dir)
            if kind:
                if all(m.get("path") != out["file"] for m in box):
                    box.append({"kind": kind, "path": out["file"]})
                made = Path(out["file"]).stem              # its job, if it was waited for: ready now, nothing to watch
                box[:] = [m for m in box if not (m.get("kind") == "job" and m.get("job") == made)]
            elif out.get("status") == "in_progress" and JOB_ID.fullmatch(str(out.get("job_id") or "")):
                job = str(out["job_id"])
                if all(not (m.get("kind") == "job" and m.get("job") == job) for m in box):
                    box.append({"kind": "job", "job": job, "agent": self.current_agent()})
            return
        if cap not in MEDIA_CAPABILITIES:
            return
        box = self._local.__dict__.setdefault("media", [])
        if out.get("demo"):                               # the placeholder picture the platform made, nothing else
            if isinstance(out.get("file"), str) and is_demo_file(out["file"]):
                box.append({"kind": "photo", "path": out["file"], "demo": True})
            return
        for made in out.get("files") or ([out["file"]] if out.get("file") else []):
            if isinstance(made, str) and is_made_file(made) and all(m.get("path") != made for m in box):
                try:
                    with open(made, "rb") as f:
                        kind = sniff(f.read(16))
                except OSError:
                    kind = None
                if kind:
                    box.append({"kind": kind[0], "path": made})
        for url in out.get("urls") or ([out["url"]] if out.get("url") else []):
            if isinstance(url, str) and url.startswith("https://") and all(m.get("url") != url for m in box):
                box.append({"kind": "video" if "video" in name or VIDEO_LINK.search(url) else "photo", "url": url})

    def add_media(self, path: str) -> bool:
        """A picture or video a package's tool made (kept by media.keep_file) goes with this thread's answer, as a
        generation's would (take_media): only such a file, and only when its first bytes are a picture or a video."""
        from .media import is_made_file, sniff
        if not isinstance(path, str) or not is_made_file(path):
            return False
        try:
            with open(path, "rb") as f:
                kind = sniff(f.read(16))
        except OSError:
            return False
        if not kind:
            return False
        box = self._local.__dict__.setdefault("media", [])
        if all(m.get("path") != path for m in box):
            box.append({"kind": kind[0], "path": path})
        return True

    def spend(self, cap: str, tool: str, calls: List[Dict[str, Any]], parallel: int = 4) -> List[Any]:
        """Several calls of one priced tool that needs no approval (making pictures), for a package's tool working for
        the agent whose turn it is, under the rules of that agent's own call (_run_tool): its tools must allow it,
        nothing while frozen, each call's own dry run (the connector's limits), and all of them together within what is
        left of today's budget, each cost counted. They run at the same time (at most `parallel`). One answer per call;
        a refusal is the answer of every call, and nothing is made. What they make is not sent with the answer: the
        package decides (add_media)."""
        n = len(calls)
        agent = self.agents.get(self.current_agent() or "")
        if not agent or f"{cap}:{tool}" not in agent["tools"]:
            return [{"error": f"tool {cap}:{tool} is not allowed here"}] * n
        spec = self._declared(cap).get(tool)
        if spec is None or tool not in self._impl(cap):
            return [{"error": f"tool {cap}:{tool} is not installed"}] * n
        if not spec.get("write") or spec.get("approval", True):
            return [{"error": f"tool {cap}:{tool} is not a priced tool without approval"}] * n
        stop = self._frozen_refusal(agent["id"], "spend", tool=f"{cap}:{tool}")
        if stop is not None:
            return [stop] * n
        impl = self._impl(cap)[tool]
        calls = [{k: v for k, v in c.items() if k != "dry_run"} for c in calls]
        with SPENDING:
            total = 0.0
            for args in calls:
                check = impl(**args, dry_run=True) if spec.get("preview") else {}
                if isinstance(check, dict) and check.get("error"):
                    return [check] * n
                total += float(check.get("cost") or 0) if isinstance(check, dict) else 0.0
            left = self.budget - self.store.spent_today()
            if total > left:
                self.store.audit("system", "budget_stop", {"tool": f"{cap}:{tool}", "cost": round(total, 4),
                                                           "left": round(left, 4), "calls": n})
                return [{"error": f"these cost about ${total:.2f}, and only ${max(left, 0):.2f} of today's budget is "
                                  "left: they can be made tomorrow, or the owner can raise the daily budget"}] * n
            context = self._context()
            with ThreadPoolExecutor(max_workers=max(1, min(parallel, n)), thread_name_prefix="spend") as pool:
                outs = list(pool.map(lambda args: self._in_context(context, lambda: impl(**args)), calls))
            for out in outs:
                self._count_cost(agent, cap, out)
        return outs

    def take_media(self) -> List[Dict[str, str]]:
        """The pictures and videos made in this thread since the last call (its question, its approval); cleared."""
        box = list(getattr(self._local, "media", None) or [])
        self._local.media = []
        return box

    def media(self) -> List[Dict[str, str]]:
        """The pictures and videos made in this thread so far, without clearing them (the conversation keeps a record)."""
        return list(getattr(self._local, "media", None) or [])

    def run_id(self) -> Optional[int]:
        """runs.id of the run this thread is working on (usage, audit and delegations hang on it)."""
        return getattr(self._local, "run", None)

    def current_agent(self) -> Optional[str]:
        """The agent whose turn this thread is running (a package's tool can scope what it returns to it)."""
        return getattr(self._local, "agent", None)

    def conversation(self) -> Optional[int]:
        """The conversation the question this thread answers belongs to (set by run(..., conversation=…))."""
        return getattr(self._local, "conversation", None)

    def masker(self) -> Optional[Masker]:
        """The placeholders of the question this thread works on (runtime/masking.py); None while masking is off.
        Delegations share it: the same person has the same placeholder for every agent."""
        return getattr(self._local, "masker", None)

    def _new_masker(self, names: Iterable[str] = ()) -> Masker:
        """A question's masker, knowing the people's names the platform has: the staff list, company.yaml `people:`
        (the owner too), who is asking, `names` (a front's display name) and the people the systems named lately."""
        masker = Masker(protected=[n for n in self._own_names if n])
        for name in self._staff():
            masker.know(name, "EMPLOYEE")
        api = getattr(self.hub, "api", None)
        try:
            people = api.people() if api is not None else (self.org.get("people") or [])
        except Exception:  # noqa: BLE001 — company.yaml unreadable a moment: the plan's list
            people = self.org.get("people") or []
        for person in people:
            masker.know(str((person or {}).get("name") or ""), "PERSON")
        asker = self.asker()
        if asker:
            masker.know(str(asker.get("name") or ""), "PERSON")
        for name in names:
            masker.know(str(name or ""), "PERSON")
        with self._people_lock:
            recent = list(self._recent_people.values())
        for value, kind in recent:
            masker.know(value, kind)
        return masker

    def _staff(self) -> List[str]:
        """The staff list's names (agentco/apps/staff), read again every STAFF_SECONDS; [] when it cannot be read."""
        at, names = self._staff_names
        if time.monotonic() - at < STAFF_SECONDS:
            return names
        try:
            from ..apps.staff.models import Employee
            with self.store.using():
                names = [n for n in self.store.manager(Employee).names() if n]
        except Exception:  # noqa: BLE001 — the rest is still masked
            pass
        self._staff_names = (time.monotonic(), names)
        return names

    def _masked(self, agent_id: str, run_id: Optional[int]) -> None:
        """At a question's end: one audit row with how many values of each kind were masked (never a value), and the
        people the systems named kept in mind (in memory only) so the next questions mask them from the start."""
        masker = self.masker()
        if masker is None:
            return
        try:
            counts = masker.counts()
            if counts:
                self.store.audit(agent_id, "masked", {"masked": counts}, run_id)
        except Exception:  # noqa: BLE001 — the answer matters more than this record
            pass
        with self._people_lock:
            for value, kind in masker.found():
                key = " ".join(value.lower().split())
                self._recent_people[key] = (value, kind)
                self._recent_people.move_to_end(key)
            while len(self._recent_people) > RECENT_PEOPLE:
                self._recent_people.popitem(last=False)

    def reader_lang(self) -> str:
        """The language of the person this thread is working for (their /til choice, set by the front), else the
        company's: what they read from the platform itself (notes, approvals they decide)."""
        lang = getattr(self._local, "lang", None)
        return lang if lang in LANGS else (self.lang if self.lang in LANGS else "en")

    @contextmanager
    def reading(self, lang: Optional[str]):
        """While a front works for one person: what the platform says to them is in `lang`. Delegations inherit it."""
        before = getattr(self._local, "lang", None)
        self._local.lang = lang
        try:
            yield
        finally:
            self._local.lang = before

    def asker(self) -> Optional[Dict[str, Any]]:
        """The person whose question this thread is answering (CompanyAPI.ask sets it with `asking`): an approval their
        question makes is offered to them first, when they may decide it. None: a schedule, a follow-up, the console."""
        return getattr(self._local, "asker", None)

    @contextmanager
    def asking(self, person: Optional[Dict[str, Any]]):
        """While a front answers one person's question (never through the prompt). Delegations inherit it."""
        before = getattr(self._local, "asker", None)
        self._local.asker = person
        try:
            yield
        finally:
            self._local.asker = before

    def run(self, agent_id: str, task: str, depth: int = 0, context: str = "", trace: Optional[str] = None,
            allowed: Optional[Iterable[str]] = None, history: Optional[List[Dict[str, Any]]] = None,
            conversation: Optional[int] = None, kind: Optional[str] = None, names: Iterable[str] = ()) -> Turn:
        """One agent turn. `history`: the conversation's recent messages (Conversations.history), shown to the agent
        before the task; `conversation`: its id (search_history, and the run's place in reports); `kind`: question |
        schedule | followup | console (delegation for depth > 0); `names`: people's names the front knows (who asks)
        to mask. Delegations inherit the trace, the limit, the conversation and the placeholders, never the history."""
        if depth == 0:
            self._local.media = []                    # a new question: nothing left over from another one
        before = (self.trace(), self.allowed(), self.conversation(), getattr(self._local, "evidence", None),
                  self.masker())
        if depth == 0:                                # what this answer's facts may come from (decisions/014)
            self._local.evidence = grounding.Evidence(company_now().year)
            self._local.masker = self._new_masker(names) if self.masking else None
        if trace is not None:
            self._local.trace = trace
        if allowed is not None:
            self._local.allowed = frozenset(allowed)
        if depth == 0:
            self._local.conversation = conversation
        try:
            return self._run(agent_id, task, depth, context, history if depth == 0 else None, kind)
        finally:
            (self._local.trace, self._local.allowed, self._local.conversation, self._local.evidence,
             self._local.masker) = before

    def _run(self, agent_id: str, task: str, depth: int = 0, context: str = "",
             history: Optional[List[Dict[str, Any]]] = None, kind: Optional[str] = None) -> Turn:
        """The run's record around the turn: a runs row, its status, and its tokens and cost when it ends."""
        from ..licensing import LicenseStop
        if agent_id not in self.agents:
            raise KeyError(f"agent '{agent_id}' is not installed")
        self.license.check(agent_id)                  # an ended license, or an agent it does not cover: LicenseStop
        agent = self.agents[agent_id]
        if agent.get("kind") == "job" or not agent.get("model"):
            return Turn(agent_id, "(code job: no model)", 0, [])
        parent, root = self.run_id(), getattr(self._local, "root", None)
        kind = "delegation" if depth else (kind or ("question" if self.conversation() is not None else "console"))
        run_id = self.store.start_run(agent_id, kind, parent_id=parent if depth else None,
                                      root_id=(root or parent) if depth else None, conversation_id=self.conversation(),
                                      task=None if kind == "question" else task)
        before_agent = self.current_agent()
        self._local.run, self._local.agent = run_id, agent_id
        if not depth:
            self._local.root = run_id
        status, error, llm_calls, called = "failed", None, 0, []      # what the record says if the turn breaks
        try:
            turn, status, llm_calls = self._turn(agent, task, depth, context, history or [], run_id)
            called, turn.run_id = turn.tool_calls, run_id
            return turn
        except BudgetExceeded:
            status, error = "stopped", "budget"
            raise
        except LicenseStop:
            status, error = "stopped", "license"
            raise
        except Exception as exc:
            error = f"{type(exc).__name__}: {str(exc)[:300]}"
            raise
        finally:
            if not depth:
                self._masked(agent_id, run_id)
            self._local.run, self._local.root, self._local.agent = parent, root, before_agent
            try:
                self.store.finish_run(run_id, status, llm_calls, called, error)
            except Exception:  # noqa: BLE001 — the answer matters more than its bookkeeping; maintain() closes it later
                pass

    def _turn(self, agent: Dict[str, Any], task: str, depth: int, context: str, history: List[Dict[str, Any]],
              run_id: int) -> "tuple":
        """The tool loop. Returns (Turn, status, model calls). The final answer of a `company` or `law` agent is checked
        against what its sources showed while it was made (decisions/014): one correction round, then a note."""
        agent_id = agent["id"]
        if self.store.spent_today() >= self.budget:
            self.store.audit(agent_id, "budget_stop", {"spent": self.store.spent_today(), "budget": self.budget}, run_id)
            raise BudgetExceeded(f"Daily budget of ${self.budget} reached; non-urgent work stops until tomorrow")
        now = company_now().strftime("%Y-%m-%d %H:%M")
        extra = self.hub.context_for(agent, task)     # e.g. the knowledge package's matching documents
        extra = f"\n\n<context from installed packages>\n{extra}\n</context from installed packages>" if extra else ""
        messages = with_history(history, f"[{now}] {context + ': ' if context else ''}{task}{extra}")
        tools = self._tool_specs(agent)
        if depth == 0 and self.conversation() is not None:
            tools.append(HISTORY_SPEC)
        web = any(t in agent["tools"] for t in WEB_TOOLS)
        policy = grounding.policy_of(agent)
        evidence = getattr(self._local, "evidence", None)
        if evidence is not None:                      # what was asked, said before and given in instructions: sources too
            for block in self.system_blocks(agent):
                evidence.add_text(block["text"])
            evidence.add_text(f"{context} {task} {extra}")
            for item in history:
                evidence.add_text(json.dumps(item, ensure_ascii=False, default=str))
        # People's details reach the model only as placeholders (runtime/masking.py): `messages` stay real (the
        # model's own replies as it wrote them, `own`), the model gets them masked at each call, and what it sends back
        # — its answer, the inputs of its tool calls — is unmasked before anything uses it. The evidence stays real.
        masker = self.masker()
        own: set = set()
        if masker is not None:
            for item in history:                      # the conversation's senders are people too
                masker.know(str(item.get("sender") or ""), "PERSON")

        def mine(content: Any) -> None:
            """A reply of the model, kept as it wrote it (placeholders and all: its thinking must come back unchanged)."""
            messages.append({"role": "assistant", "content": content})
            own.add(id(messages[-1]))

        def real(reply: Optional[LLMReply]) -> str:
            return "" if reply is None else (masker.unmask(reply.text) if masker is not None else reply.text)
        sources: List[Dict[str, str]] = []
        called: List[str] = []
        self.hub.emit("turn_start", agent=agent_id, task=task, depth=depth)
        llm_calls = 0

        def loop(limit: int) -> Optional[LLMReply]:
            """Up to `limit` model calls, running the tools they ask for; the last reply."""
            nonlocal llm_calls
            reply: Optional[LLMReply] = None
            for step in range(limit):
                if step and self.store.spent_today() >= self.budget:     # many questions at once: stop between steps too
                    self.store.audit(agent_id, "budget_stop", {"spent": self.store.spent_today(), "budget": self.budget,
                                                               "step": llm_calls}, run_id)
                    raise BudgetExceeded(f"Daily budget of ${self.budget} reached; non-urgent work stops until tomorrow")
                self.hub.emit("llm_start", agent=agent_id, step=llm_calls, depth=depth)
                llm_calls += 1
                try:
                    if masker is None:
                        reply = self.llm.complete(agent["model"], agent["tier"], self.system_blocks(agent), messages,
                                                  tools, web=web)
                    else:
                        reply = self.llm.complete(agent["model"], agent["tier"], masker.system(self.system_blocks(agent)),
                                                  masker.view(messages, own), tools, web=web)
                except Exception as exc:
                    self._limit_hit(exc)                   # the usage limit: the heart and the owner know at once
                    raise
                sources.extend(s for s in (getattr(reply, "sources", None) or []) if s.get("url") not in {x["url"] for x in sources})
                cost = reply.cost if reply.cost is not None else cost_usd(agent["model"], reply.usage)
                self.store.record_usage(agent_id, agent["model"], reply.usage, cost, run_id=run_id)
                self.hub.emit("llm_end", agent=agent_id, step=llm_calls - 1, depth=depth, cost=cost, usage=reply.usage,
                              stop=reply.stop_reason)
                for web_call in getattr(reply, "web_calls", None) or []:     # searches the model ran itself: shown and logged
                    self.store.audit(agent_id, "tool", {"name": web_call["name"], "input": web_call["input"], "error": False}, run_id)
                    self.hub.emit("tool_call", agent=agent_id, name=web_call["name"], input=web_call["input"], error=False,
                                  depth=depth, result="")
                if reply.stop_reason == "refusal":
                    return reply
                if reply.stop_reason == "pause_turn":          # a long server-side web search: let the model continue
                    mine(reply.content)
                    continue
                if reply.stop_reason != "tool_use":
                    return reply
                mine(reply.content)
                results: List[Dict[str, Any]] = []

                def record(call: Dict[str, Any], out: Any, content: str, is_error: bool) -> None:
                    called.append(call["name"])
                    pictures = getattr(content, "pictures", None) or []
                    # the monitor shows where an answer's facts came from: which tool, whether it failed, whether its data
                    # was a demo (flags before the input, which is what gets cut when a record is too long)
                    said = out if isinstance(out, dict) else {}
                    self.store.audit(agent_id, "tool", {"name": call["name"], "error": is_error or bool(said.get("error")),
                                                        **({"demo": True} if said.get("demo") is True else {}),
                                                        **({"pictures": len(pictures)} if pictures else {}),
                                                        "input": call.get("input")}, run_id)
                    self.hub.emit("tool_call", agent=agent_id, name=call["name"], input=call.get("input"), error=is_error,
                                  depth=depth, result=content[:800])
                    if evidence is not None and not is_error and call["name"] not in NOT_SOURCES:
                        evidence.add_result(content, legal=call["name"].startswith("legal__"))
                    if masker is not None:                 # what the model reads of it: masked now, by its fields
                        content = masker.result(out, content, is_error, MAX_RESULT_CHARS)
                    results.append({"type": "tool_result", "tool_use_id": call["id"], "is_error": is_error,
                                    "content": picture_blocks(str(content), pictures) if pictures else content})
                calls = reply.tool_calls if masker is None else masker.unmask_data(reply.tool_calls)   # real inputs
                self._calls(agent, calls, depth, record)
                messages.append({"role": "user", "content": results})    # all results in one message
            return reply

        reply = loop(MAX_STEPS)
        if reply is not None and reply.stop_reason != "refusal" and not real(reply).strip():
            # no answer at all (the model stopped without a word, or its last step was still calling tools): asked once
            # for it; still nothing, and the turn fails, so no front ever sends an empty message as the answer
            self.store.audit(agent_id, "empty_answer", {"stop": reply.stop_reason, "steps": len(called)}, run_id)
            ask_again = {"type": "text", "text": EMPTY_ANSWER}
            if messages and messages[-1]["role"] == "user" and isinstance(messages[-1]["content"], list):
                messages[-1]["content"].append(ask_again)
            else:
                messages.append({"role": "user", "content": [ask_again]})
            again = loop(CORRECTION_STEPS)
            if again is not None:
                reply = again
            if reply is not None and reply.stop_reason != "refusal" and not real(reply).strip():
                raise EmptyAnswer(f"{agent_id} gave no answer, even when asked again")
        if reply is not None and reply.stop_reason == "refusal":
            return Turn(agent_id, "(the model declined this request)", llm_calls, called), "refused", llm_calls
        text = real(reply)                                # the real values back: the check compares real with real
        if depth == 0 and evidence is not None and policy in grounding.STRICT and text.strip() and grounding.enabled():
            verdict = grounding.check(text, evidence)
            if not verdict.ok:
                first = verdict.detail()
                if reply.stop_reason != "max_tokens" and self.store.spent_today() < self.budget:
                    mine(reply.content)
                    messages.append({"role": "user", "content": grounding.correction(verdict, policy == "law")})
                    try:
                        again = loop(CORRECTION_STEPS)
                    except BudgetExceeded:
                        again = None                      # the first answer goes, marked
                    if again is not None and again.stop_reason not in ("refusal", "tool_use") and again.text.strip():
                        reply, text = again, real(again)
                        verdict = grounding.check(text, evidence)
                if verdict.ok:
                    self.store.audit(agent_id, "answer_corrected", {"policy": policy, **first}, run_id)
                else:
                    self.store.audit(agent_id, "answer_unverified", {"policy": policy, **verdict.detail()}, run_id)
                    note = MESSAGES["unverified"][self.reader_lang()]
                    text = f"{text.rstrip()}\n\n{note.format(items=', '.join((verdict.numbers + verdict.articles)[:6]))}"
        header = MESSAGES["sources"].get(self.org.get("language", "uz"), MESSAGES["sources"]["en"])
        text = re.sub(r"(?m)^(\W*)Sources:", lambda m: f"{m.group(1)}{header}:", text)   # the heading in the company's language
        missing = [s for s in sources if s["url"] not in text]
        if missing:                                         # answers that used the web always show where it came from
            listed = re.search(rf"(?m)^\W*{re.escape(header)}:", text)            # added to the answer's own list, if it has one
            text = (text + ("\n" if listed else f"\n\n{header}:\n") + "\n".join(
                f"- {s.get('title') or s['url']} — {s['url']}" for s in missing[:12])).strip()
        if reply is not None and reply.stop_reason == "max_tokens":
            self.store.audit(agent_id, "cut_off", {"steps": len(called)}, run_id)
            text = (text + "\n\n(…the answer was cut off; ask for the rest)").strip()
        self.hub.emit("turn_end", agent=agent_id, task=task, text=text, tools=called, depth=depth)
        return Turn(agent_id, text, len(called), called), "done", llm_calls

    def _call(self, agent: Dict[str, Any], call: Dict[str, Any], depth: int) -> "tuple":
        """One tool call: (what it returned, the text the model reads, whether it failed)."""
        out = None
        try:
            out = self._run_tool(agent, call["name"], call.get("input") or {}, depth)
            self._collect_media(call["name"], out)
            pictures = take_pictures(out)                  # before the text is made: they never enter it
            text = ToolText(json.dumps(out, ensure_ascii=False, default=str)[:MAX_RESULT_CHARS])
            text.pictures = pictures
            return out, text, False
        except Exception as exc:  # noqa: BLE001 — the model gets the error and decides what to do
            return out, f"{type(exc).__name__}: {exc}", True

    def _calls(self, agent: Dict[str, Any], calls: List[Dict[str, Any]], depth: int,
               record: Callable[..., None]) -> None:
        """Run a reply's tool calls; `record(call, out, content, is_error)` is called for each in the reply's order.
        Two or more delegations work at the same time (up to llm.parallel_delegations): each colleague's turn in a
        thread of its own that carries this run's context (the person's limits, the trace, the evidence of the answer,
        the run they hang on), while the other calls run here; all are recorded when the last one is done. Otherwise one
        after another, each recorded as soon as it is done."""
        apart = [i for i, c in enumerate(calls) if c["name"] == "delegate"]
        if self.parallel < 2 or len(apart) < 2:
            for c in calls:
                record(c, *self._call(agent, c, depth))
            return
        outcomes: List[Any] = [None] * len(calls)
        context = self._context()
        with ThreadPoolExecutor(max_workers=min(self.parallel, len(apart)), thread_name_prefix="delegation") as pool:
            futures = {i: pool.submit(self._in_context, context, self._call, agent, calls[i], depth) for i in apart}
            for i, c in enumerate(calls):
                if i not in futures:
                    outcomes[i] = self._call(agent, c, depth)
            for i, future in futures.items():
                outcomes[i] = future.result()
        for c, outcome in zip(calls, outcomes):
            record(c, *outcome)

    def _context(self) -> Dict[str, Any]:
        """What this thread's run gives a delegation that works in another thread; the pictures and videos it makes go
        into this question's own box (take_media)."""
        return {**{k: getattr(self._local, k, None) for k in CONTEXT},
                "media": self._local.__dict__.setdefault("media", [])}

    def _in_context(self, context: Dict[str, Any], fn: Callable[..., Any], *args: Any) -> Any:
        for key, value in context.items():
            setattr(self._local, key, value)
        try:
            return fn(*args)
        finally:
            self._local.__dict__.clear()               # a pool's thread starts the next delegation clean

BUILTIN_SPECS = {
    "delegate": {"name": "delegate", "description": BUILTIN_TOOLS["delegate"], "input_schema": {"type": "object", "properties": {
        "to": {"type": "string", "description": "agent id of a direct report"}, "task": {"type": "string"}}, "required": ["to", "task"]}},
    "report": {"name": "report", "description": BUILTIN_TOOLS["report"], "input_schema": {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}},
    "request_approval": {"name": "request_approval", "description": BUILTIN_TOOLS["request_approval"], "input_schema": {"type": "object", "properties": {
        "action": {"type": "string"}, "amount_uzs": {"type": "integer"}, "reason": {"type": "string"}}, "required": ["action", "reason"]}},
    "notify": {"name": "notify", "description": BUILTIN_TOOLS["notify"], "input_schema": {"type": "object", "properties": {
        "to": {"type": "string", "description": "telegram chat id, agent id or 'owner'"}, "text": {"type": "string"}}, "required": ["text"]}},
    "remember": {"name": "remember", "description": BUILTIN_TOOLS["remember"], "input_schema": {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}},
    "recall": {"name": "recall", "description": BUILTIN_TOOLS["recall"], "input_schema": {"type": "object", "properties": {
        "query": {"type": "string"}, "department": {"type": "string"}}, "required": ["query"]}},
    "schedule_followup": {"name": "schedule_followup", "description": BUILTIN_TOOLS["schedule_followup"], "input_schema": {"type": "object", "properties": {
        "due": {"type": "string", "description": "YYYY-MM-DDTHH:MM"}, "task": {"type": "string"}}, "required": ["due", "task"]}},
}

# The conversation's own tool: every agent a person talks to gets it while it answers them (not when delegated to).
HISTORY_SPEC = {"name": "search_history", "description": (
    "Search earlier messages of your conversation with this person or chat — what was said before the recent messages "
    "you can see (yesterday, last week). Give words to look for, or leave them out to list the latest messages; `days` "
    "is how far back (default 30). Use it when they refer to something said before that you do not see above."),
    "input_schema": {"type": "object", "properties": {"words": {"type": "string"}, "days": {"type": "integer"}}}}


def with_history(history: List[Dict[str, Any]], question: str) -> List[Dict[str, Any]]:
    """The model's messages: the conversation's recent messages as real turns (their messages with time and sender,
    the agent's answers as its own), then the question. Same-role neighbours are joined (a question that got no
    answer), the first turn is always theirs, and the question carries a cache breakpoint so the next step and the
    next question read the history from the prompt cache."""
    from .clock import local
    msgs: List[Dict[str, Any]] = []
    for h in history:
        if h["direction"] == "in":
            who = h.get("sender")
            role, text = "user", f"[{local(h['created_at']):%Y-%m-%d %H:%M}{', ' + who if who else ''}] {h['body']}"
        else:
            media = h.get("media") or []
            role = "assistant"
            text = (h["body"] or "") + (f"\n[{len(media)} file(s) sent with this answer]" if media else "")
            text = text.strip() or "(answered)"
        if msgs and msgs[-1]["role"] == role:
            msgs[-1]["content"].append({"type": "text", "text": text})
        else:
            msgs.append({"role": role, "content": [{"type": "text", "text": text}]})
    while msgs and msgs[0]["role"] == "assistant":
        msgs.pop(0)
    if not msgs:
        return [{"role": "user", "content": question}]
    block = {"type": "text", "text": question, "cache_control": {"type": "ephemeral"}}
    if msgs[-1]["role"] == "user":
        msgs[-1]["content"].append(block)
    else:
        msgs.append({"role": "user", "content": [block]})
    return msgs


def as_of_moment(value: Any) -> "Optional[tuple]":
    """An answer's `as_of` as the company's local time: (moment, whether only a day was given — then the day's end: its
    figures stand until it is over). An ISO time with an offset is moved to the company's clock, one without is taken
    as the company's own. None when it is not a date."""
    text = str(value or "").strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        try:
            return datetime.combine(date.fromisoformat(text), dtime(23, 59, 59)), True
        except ValueError:
            return None
    try:
        moment = datetime.fromisoformat(text[:-1] + "+00:00" if text.endswith("Z") else text)
    except ValueError:
        return None
    return (local(moment) if moment.tzinfo else moment), False


def parse_due(text: str) -> Optional[str]:
    """A follow-up's time as the scheduler compares it (YYYY-MM-DDTHH:MM); a date alone means 09:00. None = unreadable."""
    text = text.strip().replace("/", "-")
    for fmt, keep in (("%Y-%m-%dT%H:%M", True), ("%Y-%m-%d %H:%M", True), ("%Y-%m-%dT%H:%M:%S", True),
                      ("%Y-%m-%d %H:%M:%S", True), ("%Y-%m-%d", False)):
        try:
            moment = datetime.strptime(text, fmt)
        except ValueError:
            continue
        return (moment if keep else moment.replace(hour=9)).strftime("%Y-%m-%dT%H:%M")
    return None
