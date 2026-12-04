"""Data model of the marketplace catalog and of one company's install file (company.yaml).

Everything a client gets is described as data:
  marketplace/departments/<dept>/department.yaml + agents/<agent>.yaml   what CAN be installed
  marketplace/connectors/<id>/connector.yaml                             outside systems (BILLZ, 1C, …)
  marketplace/packs/<industry>.yaml                                      industry defaults and vocabulary
  marketplace/packages/<id>/package.yaml (+ provider.py)                 features that snap into the kernel (knowledge/RAG, …)
  client-<company>/packages/<id>/                                        that company's private packages (its own business logic)
  client-<company>/company.yaml (that company's own private repo)          what IS installed for one company
"""

from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# Text that exists in several languages: {"en": "...", "uz": "..."}; a plain string is used for every language.
Text = Union[str, Dict[str, str]]

Tier = Literal["T0", "T1", "T2", "T3"]
CoverageStatus = Literal["live", "deployed", "pilot", "partial", "outside", "none"]
Readiness = Literal["core", "ready", "adapt", "build", "adopt"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


_CYRILLIC = dict(zip("абвгдеёжзийклмнопрстуфхцчшщъыьэюяўқғҳ",
                     ["a", "b", "v", "g", "d", "e", "yo", "j", "z", "i", "y", "k", "l", "m", "n", "o", "p", "r", "s", "t",
                      "u", "f", "x", "ts", "ch", "sh", "sh", "", "i", "", "e", "yu", "ya", "o", "q", "g", "h"]))


def slug(value: str, fallback: str = "company") -> str:
    """Folder- and id-safe name: "Shifo Dorixona" → shifo-dorixona, "Аптека Шифо" → apteka-shifo, "O'zbek" → ozbek."""
    import re
    s = "".join(_CYRILLIC.get(ch, ch) for ch in str(value).lower())
    s = re.sub(r"[ʻʼ’'`]", "", s)
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-") or fallback


def text_of(value: Optional[Text], lang: str = "en") -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return value.get(lang) or value.get("en") or next(iter(value.values()), "")


# ------------------------------------------------------------------ catalog: agents and departments

class Authority(Strict):
    """What an agent may do alone. Enforced in code by the runtime, never only in the prompt."""
    level: Literal["auto", "propose", "escalate"] = "propose"
    spend_limit_uzs: int = 0          # largest amount it may commit without approval
    approver: Optional[str] = None     # agent id ("dept.agent") or "owner"; default = the agent it reports to


class Schedule(Strict):
    cron: str                          # "hourly", "daily@09:00", "weekly@MON@09:00" or a 5-field cron
    task: Text

    @field_validator("cron")
    @classmethod
    def _readable(cls, value: str) -> str:
        """Refused when the plan is made, not found out at run time: "daily@09.00" or "0 9 * * MON-FRI" never fire."""
        from datetime import datetime
        from .runtime.scheduler import is_due
        try:
            is_due(value, datetime(2026, 1, 5, 9, 0))
        except (ValueError, IndexError):
            raise ValueError(f"unreadable schedule {value!r}: use hourly, daily@HH:MM, weekly@MON@HH:MM or a 5-field "
                             "cron with numbers (0 9 * * 1-5)") from None
        return value


class Usage(Strict):
    """Workload profile used for the monthly cost estimate."""
    tasks_per_day: float = 20
    steps_per_task: float = 6
    context_tokens: int = 20000
    output_tokens: int = 600
    cache_hit: float = 0.9
    days_per_month: int = 26


class AgentDef(Strict):
    id: str                                    # local id inside the department: "head", "kassir"
    order: int = 0                             # position inside the department (head first)
    name: Text                                 # role name shown to people
    persona: Optional[str] = None              # default persona name from the reference architecture
    role: Text = ""                            # one line: what it is responsible for
    reports_to: Optional[str] = None           # local id of its manager; None = the department head (head → COO)
    kind: Literal["agent", "job"] = "agent"    # job = code on a schedule, no LLM
    scope: Literal["company", "location", "category"] = "company"   # location/category = one copy per branch/category
    tier: Tier = "T2"
    model: Optional[str] = None                # overrides the tier default
    default: bool = True                       # switched on when its department is switched on
    prompt: Text = ""                          # role instructions; {{company.name}}, {{vocab.item}} … are filled at install
    tools: List[str] = Field(default_factory=list)      # "builtin:delegate", "pos:sales_summary"
    needs: List[str] = Field(default_factory=list)      # capabilities that must be connected: "pos", "bank"
    authority: Authority = Field(default_factory=Authority)
    schedules: List[Schedule] = Field(default_factory=list)
    usage: Optional[Usage] = None
    status: CoverageStatus = "none"            # how much of it exists in our code today
    sources: List[str] = Field(default_factory=list)    # repository paths it is built from
    notes: Text = ""
    answers_from: Optional[Literal["company", "law", "web"]] = None   # decisions/014; empty = what its tools say
    routed: bool = True     # false: the router never picks it; it is reached by name, a bound chat or delegation


class DepartmentDef(Strict):
    id: str
    number: int = 0
    name: Text
    description: Text = ""
    color: str = "#586072"
    category: Literal["leadership", "department", "ai-service", "platform"] = "department"
    always_on: bool = False                    # leadership: every install has it
    default_enabled: bool = False
    readiness: Readiness = "build"
    director: Optional[Dict[str, Any]] = None  # {"persona": "Zakiy", "title": "Bosh Moliyachi · CFO AI"}
    sources: List[str] = Field(default_factory=list)
    notes: Text = ""
    package: Optional[str] = None              # set by the loader when a package ships this department
    agents: List[AgentDef] = Field(default_factory=list)   # filled from agents/*.yaml


# ------------------------------------------------------------------ catalog: connectors and packs

class ConnectorTool(Strict):
    name: str
    description: Text
    input_schema: Dict[str, Any] = Field(default_factory=lambda: {"type": "object", "properties": {}})
    write: bool = False                         # changes data in the outside system → needs authority
    preview: bool = False                       # write tools: takes dry_run=True, checks the call and says what it would do
                                                # (shown to the approver), changing nothing
    approval: bool = True                       # write tools: False = no person approves each call: private, bounded
                                                # spending (making an image) kept within its own limits and the company's
                                                # daily budget; the cost it reports is counted


class ContractTool(ConnectorTool):
    """One question of a capability contract (marketplace/capabilities/*.yaml): how it is asked, and the shape every
    connector's answer has (docs/integrations.md)."""
    returns: Dict[str, Any] = Field(default_factory=dict)      # a JSON-schema subset: type, required, properties, items, enum
    demo: Any = None                                            # an example answer: demo mode of generated connectors
    sample: Dict[str, Any] = Field(default_factory=dict)        # arguments `hrapp check` and the contract tests call it with
    optional: bool = False                                      # a connector for this capability may leave it out


class PulseBreakdown(Strict):
    """What is behind a block's number: `rows` (a path to a list in the answer), each row's `label` field and `value`
    path (hrapp/pulse/blocks.py)."""
    rows: str
    label: str
    value: str


class PulseBlock(Strict):
    """One block of the owner's business page (docs/business-home.md): a question of this capability read without the
    model — `value` is a path to the headline number in its answer (hrapp/pulse/blocks.py: `a.b`, `list[].x` summed,
    `list[].x@field` summed per field, `count(list[k=v])`); `args` may hold {today}, {yesterday}, {days_ago:N},
    {month}."""
    id: str
    name: Text
    tool: str
    args: Dict[str, Any] = Field(default_factory=dict)
    value: str = ""
    unit: Literal["money", "count", "text"] = "count"
    good: Literal["up", "down", "none"] = "up"
    compare: Literal["same_time_last_week", "yesterday_close", "none"] = "none"
    slot: Literal["sales", "money", "people", "attention", "second"]
    rank: int = 0                               # lower = preferred within its slot
    every: int = Field(15, ge=1, le=1440)       # minutes between collections
    breakdown: Optional[PulseBreakdown] = None
    attention_when: Optional[str] = None        # "> 0", "< 0": shown under "needs attention" only then
    kind: Literal["read", "stock_cover"] = "read"
    currency: Optional[str] = None              # a path to the answer's one currency (crm, accounting, ads): the amount
                                                # is kept as {currency: amount}


class CapabilityDef(Strict):
    """What a department may ask any system of one kind (sales, stock, bank…), whichever vendor answers."""
    id: str
    name: Text
    description: Text = ""
    tools: List[ContractTool] = Field(default_factory=list)
    pulse: List[PulseBlock] = Field(default_factory=list)   # the owner's business page (docs/business-home.md)
    # how old an answer's `as_of` may be before the agent must say how old it is (Engine._fresh); None = 24 hours
    fresh_hours: Optional[float] = Field(None, gt=0)


class DataPolicy(Strict):
    copies: Text = "nothing"                    # what is copied into our database
    personal_data: bool = False
    retention_days: Optional[int] = None


class EnvHelp(Strict):
    """What one key a connector needs is, for the person connecting it on the web page (apps/pages/services/data.py)."""
    label: Text = ""                            # "Integration key"
    where: Text = ""                            # where to find it in that system: "BILLZ → Settings → Integrations"
    secret: bool = True                         # hidden while typed and never shown back; False: an id, an address
    example: str = ""                           # what a value looks like (never a real one)
    file: str = ""                              # the key is a file's content (".json": a service account's key), pasted
                                                # or uploaded on the page, checked and saved on one line (data.clean_value)


class ConnectorDef(Strict):
    id: str
    name: str
    capabilities: List[str]                     # what it provides: "pos", "bank", "crm", "legal-sources"
    transport: Literal["python", "mcp_stdio", "mcp_http"] = "python"
    entry: str = ""                             # python module path, command, or URL
    modes: List[Literal["mock", "real"]] = Field(default_factory=lambda: ["mock"])
    status: Literal["ready", "mock-only", "stub", "planned"] = "planned"
    env: List[str] = Field(default_factory=list)            # environment variable NAMES it needs in real mode
    env_optional: List[str] = Field(default_factory=list)   # names it uses when given and works out otherwise (Odoo's database)
    env_help: Dict[str, EnvHelp] = Field(default_factory=dict)   # per name in env or env_optional: label, where, secret or not
    docs: str = ""                              # the system's own API documentation (a link for the person connecting)
    tools: List[Union[str, ConnectorTool]] = Field(default_factory=list)   # a name = that tool of its capabilities' contract
    data_policy: DataPolicy = Field(default_factory=DataPolicy)
    sources: List[str] = Field(default_factory=list)
    notes: Text = ""
    package: Optional[str] = None               # set by the loader when a package ships this connector
    default_mode: Optional[Literal["mock", "real", "off"]] = None   # the mode when company.yaml does not choose one: only
                                                # for the platform's own data (`registry`: the staff list), never a vendor

    def keys(self) -> List[str]:
        """Every key a person may give it: the needed ones first, then the optional ones."""
        return list(self.env) + [v for v in self.env_optional if v not in self.env]

    def first_mode(self) -> str:
        """The mode a company gets when it names no mode: `default_mode` when the connector has it, else demo data when
        there is any, else off (install now, connect later)."""
        if self.default_mode and (self.default_mode == "off" or self.default_mode in self.modes):
            return self.default_mode
        return "mock" if "mock" in self.modes else "off"


class PackageDef(Strict):
    """A feature that snaps into the kernel: tools, prompt context, events, commands, schedules, tables,
    and optionally its own departments/, connectors/ and packs/ folders. Like a Laravel/composer package."""
    id: str
    version: str = "0.1.0"
    name: Text
    description: Text = ""
    category: Literal["feature", "department", "integration", "client"] = "feature"
    requires: List[str] = Field(default_factory=list)          # other package ids
    core: str = ">=0.1"                                        # kernel versions it works with
    provider: Optional[str] = "provider.py"                    # python file with register(app); None = data only
    tools: List[ConnectorTool] = Field(default_factory=list)   # agents call them as "<package id>:<tool>"
    grants: Dict[str, List[str]] = Field(default_factory=dict) # who gets the tools: "*", a department id or an agent id → tool names
    features: Dict[str, Text] = Field(default_factory=dict)   # group features its chat commands work in (company.yaml
                                                               # groups: features:): name → what it does there
    config: Dict[str, Any] = Field(default_factory=dict)       # defaults; each company can override in company.yaml
    env: List[str] = Field(default_factory=list)               # environment variable NAMES it may need
    data_policy: DataPolicy = Field(default_factory=DataPolicy)
    notes: Text = ""
    path: Optional[str] = None                                 # set by the loader
    origin: Literal["platform", "client"] = "platform"         # set by the loader: marketplace or the client's own repo


# ------------------------------------------------------------------ one company's install file

class AgentOverride(Strict):
    enabled: bool = True
    persona: Optional[str] = None
    copies: List[str] = Field(default_factory=list)          # run several copies: ["chilonzor", "yunusobod"]
    authority: Optional[Authority] = None
    model: Optional[str] = None
    telegram_chat: Optional[str] = None
    schedules: Optional[List[Schedule]] = None
    prompt_extra: Text = ""                                   # company-specific instructions added to the role prompt
    answers_from: Optional[Literal["company", "law", "web"]] = None   # company | law | web (decisions/014)


class DepartmentToggle(Strict):
    enabled: bool = True
    agents: Dict[str, Union[bool, AgentOverride]] = Field(default_factory=dict)
    telegram_chat: Optional[str] = None
    answers_from: Optional[Literal["company", "law", "web"]] = None   # for all its agents; an agent's own setting wins
    # the department's own calculation settings (numbers within the bounds its pages state, e.g. taminot's lead and
    # safety days: docs/taminot.md → Settings); a value out of bounds keeps the default and the page says so; a list
    # names things, e.g. taminot's brands ({name, words, codes}: docs/taminot.md → Brands)
    settings: Dict[str, Union[int, float, str, bool, List[Union[str, Dict[str, Union[str, List[Union[str, int]]]]]]]] = (
        Field(default_factory=dict))


class PackDef(Strict):
    id: str
    name: Text
    industry: Text = ""
    departments: Dict[str, bool] = Field(default_factory=dict)       # suggested on/off
    connectors: Dict[str, str] = Field(default_factory=dict)         # capability → default connector id
    packages: List[str] = Field(default_factory=list)                # packages this template brings (a company can switch them off)
    vocabulary: Dict[str, Text] = Field(default_factory=dict)        # {{vocab.item}} → "ingredient"
    agents: Dict[str, "AgentOverride"] = Field(default_factory=dict)  # "taminot.category-buyer": {copies: [...]}
    kpis: List[Text] = Field(default_factory=list)
    notes: Text = ""



class ConnectorChoice(Strict):
    use: str                                  # connector id
    mode: Literal["mock", "real", "off"] = "mock"   # off = install now, connect later: its tools are removed

    @field_validator("mode", mode="before")
    @classmethod
    def _yaml_off(cls, v):  # YAML reads a bare `off` as False
        return "off" if v is False else v


class PackageChoice(Strict):
    enabled: bool = True
    config: Dict[str, Any] = Field(default_factory=dict)             # merged over the package defaults
    grants: Optional[Dict[str, List[str]]] = None                    # replaces the package's default grants


class Person(Strict):
    name: str
    telegram_id: Optional[int] = None
    role: str = ""
    owner: bool = False
    approver_for: List[str] = Field(default_factory=list)   # department ids, or one agent's ("marketing.ads"); "*" = all
    auto_approve: List[str] = Field(default_factory=list)   # departments / agents / "*" whose approvals of their OWN
                                                            # requests run at once, without the button (never an amount,
                                                            # only what they may decide; docs/permissions.md → Approvals)
    fronts: Optional[List[str]] = None                      # the fronts this person may use; None = every `members` front
    can_ask: Optional[Union[str, List[str]]] = None         # whom they may ask: "*" or departments / agents / personas (a
                                                            # manager includes their team); None = everyone (plan warns)
    language: Optional[Literal["uz", "ru", "en"]] = None    # the bot's language for them (/til in the bot); None = the company's
    roles: List[str] = Field(default_factory=list)          # company.yaml `roles:` ids: their rights add to can_ask and
                                                            # approver_for (hrapp/roles.py); with roles, no can_ask = nothing more


ROLE_ID = r"^[a-z0-9][a-z0-9_-]{0,31}$"


class Role(Strict):
    """A bundle of rights the owner makes (docs/permissions.md → Roles): whom its holders may ask (\"*\", departments,
    agents or personas, or nobody), which departments' (or single agents') approvals they decide (\"*\" = every one), and which features of
    the installed packages apply to them (`attendance`: they are expected at work and check in). A person holds roles
    through the staff list (employees.roles) or `people:` (`roles:`); their rights are the union (hrapp/roles.py)."""
    name: Text                                                # {en: Employee, uz: Xodim}
    can_ask: Union[str, List[str]] = Field(default_factory=list)
    approver_for: Union[str, List[str]] = Field(default_factory=list)
    features: List[str] = Field(default_factory=list)

    @field_validator("can_ask", "approver_for", mode="before")
    @classmethod
    def _none_is_nobody(cls, value: Any) -> Any:
        return [] if value is None else value

    @field_validator("features", mode="before")
    @classmethod
    def _features(cls, value: Any) -> Any:
        return [] if value is None else ([value] if isinstance(value, str) else value)


class CompanyInfo(Strict):
    id: str
    name: str
    industry_pack: str
    language: Literal["uz", "ru", "en"] = "uz"
    timezone: str = "Asia/Tashkent"
    currency: str = "UZS"
    description: str = ""                                    # a few lines about the business, given to every agent
    locations: List[str] = Field(default_factory=list)       # branches, stores, sites → copies of location agents
    categories: List[str] = Field(default_factory=list)      # product categories → copies of category agents


class LLMSettings(Strict):
    # anthropic = the company's API key (every real install); claude-code = the Claude subscription signed in on this
    # computer, through `claude -p` — for testing on your own machine only
    provider: Literal["anthropic", "claude-code"] = "anthropic"
    api_key_env: str = "ANTHROPIC_API_KEY"
    daily_budget_usd: float = 20.0            # the runtime stops non-urgent work above this
    # the delegations one reply of an agent hands out that work at the same time (1 = one after another)
    parallel_delegations: int = Field(4, ge=1, le=16)


class Channels(Strict):
    telegram_bot_env: str = "TELEGRAM_BOT_TOKEN"   # the main bot (the front called "main")
    owner_chat: Optional[str] = None


class Front(Strict):
    """A door into the company: a Telegram bot, or an HTTP API for the client's own app, website or other bot.
    Each front has its own entry (who answers by default) and reach (who can be asked through it); access and reach
    are enforced in code (runtime/api.py), so a front only translates messages."""
    type: Literal["telegram", "api"] = "telegram"
    label: str = ""                                    # how people see it: "HR bot", "CEO bot", "Website"
    entry: Optional[str] = None                        # a department, agent id or persona; default: the COO
    reach: Union[Literal["*"], List[str]] = "*"        # departments or agent ids that can be asked here; the entry always can
    access: Literal["members", "owner"] = "members"    # members: people in `people:` (a person's `fronts` can narrow it)
    customers: Optional[str] = None                    # telegram: the one agent (or department head) anyone else writing in
                                                       # a private chat reaches, as a customer: a shop's seller. None: they
                                                       # are refused, as before (docs/fronts.md → Customers)
    token_env: Optional[str] = None                    # telegram: the .env variable with its bot token (default <ID>_BOT_TOKEN)
    candidates: bool = False                           # telegram: a stranger writing in private gets HR's job interview
                                                       # (the candidate bot's code, decisions/018) instead of the access note;
                                                       # people, invites and /start emp_ links stay this front's
    key_env: Optional[str] = None                      # api: the .env variable with its key (default <ID>_API_KEY)
    host: str = "127.0.0.1"                            # api: stays local; the internet reaches it through public_url
    port: int = 8300                                   # api
    public_url: str = ""                               # api: its HTTPS address (`hrapp front public`), e.g.
                                                       # https://api.client.uz; Caddy on this server passes it to host:port
    acts_for: Union[str, List[str]] = Field(default_factory=list)   # api: the people the app may name as `user`
                                                       # ("*" = everyone who may use this front); none = only itself
    as_owner: bool = False                             # api: the app may act for the owner (off: never, even if listed)
    approvals: bool = False                            # api: approvals may be seen and decided through the app
    bubbles: bool = True                               # telegram: an agent's answer in a private chat as several short
                                                       # messages (runtime/bubbles.py), not one wall of text
    concurrency: Optional[int] = Field(None, ge=1, le=128)   # questions answered at once (other chats wait in line; an
                                                       # API answers 429 "busy, retry"); default: runtime.DEFAULT_CONCURRENCY


GROUP_STATUSES = ("pending", "approved", "blocked", "left")


class Group(Strict):
    """A Telegram group a company bot is in (docs/fronts.md → Groups). The bot answers there only once the group is
    approved, and then only with the department it was given: everyone in it, the owner included, may ask only that
    department there (runtime/api.py CompanyAPI.group_scope). Written by hrapp/groups.py (the Groups page, `hrapp
    groups`, the owner's buttons in Telegram); a group the bot is added to is listed as pending by itself."""
    chat: str                                          # the Telegram chat id, as text ("-1001234567890")
    title: str = ""                                    # the group's name in Telegram
    front: str = "main"                                # the bot that is in it
    status: Literal["pending", "approved", "blocked", "left"] = "pending"
    department: Optional[str] = None                   # approved: the one department this group works with
    agent: Optional[str] = None                        # one agent of that department instead of its head
    added_by: str = ""                                 # who added the bot: Telegram name and id
    added_at: str = ""                                 # when, on the company's clock (ISO)
    features: Dict[str, Any] = Field(default_factory=dict)   # what else the group does (attendance …): carried as is

    @field_validator("chat", mode="before")
    @classmethod
    def _chat_id(cls, value: Any) -> str:
        import re
        text = str(value).strip() if value is not None and not isinstance(value, bool) else ""
        if not re.fullmatch(r"-?\d{1,20}", text):
            raise ValueError(f"group chat {value!r}: a Telegram chat id is a number, like -1001234567890")
        return text

    @field_validator("features", mode="before")
    @classmethod
    def _mapping(cls, value: Any) -> Dict[str, Any]:
        if value is None:
            return {}
        if not isinstance(value, dict):
            raise ValueError("group features must be a mapping (name: settings)")
        return value

    @model_validator(mode="after")
    def _department(self) -> "Group":
        if self.status == "approved" and not self.department:
            raise ValueError(f"group {self.chat}: an approved group needs its department")
        if self.agent and not (self.department and self.agent.startswith(self.department + ".")):
            raise ValueError(f"group {self.chat}: agent '{self.agent}' is not in its department '{self.department}'")
        return self


BRANCH_ID = r"^[a-z0-9][a-z0-9-]{0,39}$"


class Branch(Strict):
    """A place the company works at: a store, an office, a warehouse (docs/staff.md). Its people are on the Staff page
    (employees.branch is this id); its position and radius are where staff check in from (the next step: attendance
    with live location). Written by hrapp/branches.py (the Staff page, under the company.yaml lock). A name in
    `company.locations` without an entry here is a branch without a position."""
    id: str = Field(pattern=BRANCH_ID)                 # "chilonzor": made from the name, never changed
    name: str = Field(min_length=1, max_length=100)
    address: str = Field("", max_length=200)
    lat: Optional[float] = Field(None, ge=-90, le=90)
    lon: Optional[float] = Field(None, ge=-180, le=180)
    radius_m: int = Field(50, ge=10, le=1000)          # how far from the position still counts as being there
    active: bool = True                                # a closed branch stays listed (its people's records name it)

    @model_validator(mode="after")
    def _both(self) -> "Branch":
        if (self.lat is None) != (self.lon is None):
            raise ValueError(f"branch {self.id}: a position needs both lat and lon")
        return self


class Web(Strict):
    """The web pages (`hrapp ui`: the monitor and the setup page). They run always with the company's auto-start, on
    this computer only (127.0.0.1:`port`), and on the internet at `public_url` when the company wants
    (`hrapp ui public --domain …`: Caddy with a Let's Encrypt certificate in front, decisions/013). Everyone signs in
    with a web account there; the setup page and the one-time key stay on this computer."""
    port: int = Field(8200, ge=1024, le=65535)
    public_url: str = ""                                # https://admin.client.uz; empty = through an SSH tunnel only
    language: Literal["", "ru", "uz", "en"] = ""        # the pages' language before a person picks one; "" = the company's


class Brand(Strict):
    """How the HR app shows itself for this company (set at install from deploy/kompaniyalar/<company>.yaml): the name
    on the pages and in the browser's tab, the letters of the square logo when there is no picture, the picture itself
    (a file in the company's folder, e.g. brand/logo.svg), a photo beside the sign-in form (brand/photo.webp), the main
    colour, and the languages the pages offer."""
    name: str = "HR"                                    # "<Company> HR" on the pages
    short: str = "HR"                                   # 1–3 letters in the logo square
    logo: str = ""                                      # a file inside the company's folder (svg, png, webp); "" = letters
    photo: str = ""                                     # the sign-in page's photo, a file in the company's folder; "" = none
    color: str = Field("#2D4BD8", pattern=r"^#[0-9A-Fa-f]{6}$")
    languages: List[Literal["uz", "ru", "en"]] = Field(default_factory=lambda: ["uz", "ru"])
    support_email: str = ""                             # shown in the help centre; "" = the form only


class Backup(Strict):
    """Daily backups of the company's database and folder (docs/backups.md). On unless switched off."""
    enabled: bool = True
    time: str = Field("03:30", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")   # every day from this time (the company's timezone)
    keep: int = Field(14, ge=1, le=365)                # backups kept; older ones go once a new one is made
    folder: str = ""                                   # default: <company folder>/backups
    copy_command: str = ""                             # off the server after each one: "rclone copy {file} remote:backups"


class Conversations(Strict):
    """What agents remember of a conversation (docs/conversations.md). Every message is kept in the company's
    database; an agent sees the recent ones of its conversation with a chat, and searches older ones itself."""
    enabled: bool = True
    context_messages: int = Field(20, ge=0, le=200)       # recent messages an agent sees (0 = none) …
    context_days: float = Field(7, gt=0, le=365)          # … from at most this far back …
    context_chars: int = Field(24000, ge=1000, le=400000)  # … and at most this much text
    people_can_delete: bool = False                       # /forget and the API's DELETE for everyone; off: nobody
                                                          # (the company deletes on the server: retention, the CLI)


class Retention(Strict):
    """How long the company's records are kept, in days (0 = forever). Deleted every night (docs/conversations.md)."""
    messages: int = Field(365, ge=0, le=36500)            # conversations, and the runs behind the answers
    audit: int = Field(730, ge=0, le=36500)               # the audit log (tool calls, approvals, refusals)
    memory: int = Field(90, ge=0, le=36500)               # agents' notes (`remember`): old ones are forgotten, not repeated


class Approvals(Strict):
    """Approvals that spend money (docs/permissions.md → Approvals). An amount is never decided by the person whose
    question asked for it; above `owner_above_uzs` it is decided by the owner alone, whatever the department's
    approvers and the agent's own spending limit (0 = off)."""
    owner_above_uzs: int = Field(0, ge=0)


class Privacy(Strict):
    """People's personal details and the model (docs/data-and-security.md → What the model never sees). `masking`:
    names, phones, e-mails, addresses, card and document numbers reach the model only as placeholders ([CUSTOMER_1],
    [PHONE_2]) and go back to their real values in what people read and in what tools receive (runtime/masking.py).
    `file_images`: a photo people send an agent reaches the model as it is, names and faces on it included, because a
    picture cannot be masked; off unless the company says yes (docs/files.md)."""
    masking: bool = True
    file_images: bool = False


class Voice(Strict):
    """Voice messages to agents (docs/voice.md). A front turns the speech into text with the company's `speech`
    connector, then asks exactly as with a typed message. Every agent takes voice unless company.yaml lists fewer (the
    owner's decision, 2026-11-02); `agents: []` switches it off."""
    agents: Union[str, List[str]] = "*"                 # departments, agents or personas ("ceo", "hr"); "*" = all; [] = off
    language: Optional[Literal["uz", "ru", "en"]] = None          # a hint for the transcription; empty = detect (mixed uz/ru)
    terms: List[str] = Field(default_factory=list)      # names and words the company says a lot ("QQS", brand names):
                                                        # they help the transcription and the agent reading it
    max_seconds: int = 300                              # longer voice messages are refused before they cost anything
    show_transcript: bool = True                        # the answer starts with what was heard, so a mishearing shows
    answer: Literal["text", "voice"] = "voice"          # a voice message is answered with a voice message too (and its
                                                        # text), through the company's `tts` connector; "text": text only
    answer_max_chars: int = 1200                        # a longer answer is spoken up to here (about 90 s); the text has it all
    speaker: Optional[str] = None                       # the voice that speaks (the tts connector's names, e.g. Kore); empty = its default


class Executive(Strict):
    """The CEO layer. 'openexecutive' runs the Open Executive service; 'builtin' uses our own CEO agent."""
    provider: Literal["openexecutive", "builtin"] = "builtin"


class CompanyConfig(Strict):
    company: CompanyInfo
    llm: LLMSettings = Field(default_factory=LLMSettings)
    executive: Executive = Field(default_factory=Executive)
    departments: Dict[str, Union[bool, DepartmentToggle]] = Field(default_factory=dict)
    connectors: Dict[str, ConnectorChoice] = Field(default_factory=dict)
    packages: Dict[str, Union[bool, PackageChoice]] = Field(default_factory=dict)   # installed packages
    people: List[Person] = Field(default_factory=list)
    roles: Dict[str, Role] = Field(default_factory=dict)        # bundles of rights people hold (see Role, hrapp/roles.py)
    channels: Channels = Field(default_factory=Channels)
    fronts: Dict[str, Front] = Field(default_factory=dict)      # more bots and APIs besides the main bot (see Front)
    groups: List[Group] = Field(default_factory=list)           # Telegram groups: approved, each with its department (see Group)
    branches: List[Branch] = Field(default_factory=list)        # stores, offices: their position and radius (see Branch)
    voice: Voice = Field(default_factory=Voice)                 # voice messages: which agents take them (see Voice)
    backup: Backup = Field(default_factory=Backup)              # daily backups (see Backup)
    web: Web = Field(default_factory=Web)                       # the web pages: always on, and their HTTPS address (see Web)
    brand: Brand = Field(default_factory=Brand)                 # the name, logo and languages on the pages (see Brand)
    conversations: Conversations = Field(default_factory=Conversations)   # what agents remember (see Conversations)
    retention: Retention = Field(default_factory=Retention)     # how long records are kept (see Retention)
    approvals: Approvals = Field(default_factory=Approvals)     # money: who decides it (see Approvals)
    privacy: Privacy = Field(default_factory=Privacy)           # people's details reach the model masked (see Privacy)
    vocabulary: Dict[str, Text] = Field(default_factory=dict)   # overrides the pack vocabulary

    @field_validator("roles", mode="before")
    @classmethod
    def _role_ids(cls, value: Any) -> Any:
        import re
        if value is None:
            return {}
        if not isinstance(value, dict):
            raise ValueError("roles must be a mapping: <id>: {name, can_ask, approver_for, features}")
        for rid in value:
            if not re.fullmatch(ROLE_ID, str(rid)):
                raise ValueError(f"role id '{rid}': small letters, digits, - and _ (at most 32), like xodim or rekruter")
        return value
