"""Authorization: what a signed-in person may do. Kept apart from authentication (who they are: accounts, sessions),
so the rules can grow without touching sign-in.

The code checks permissions, never roles: a page or an action asks `principal.can("monitor.view")`. Roles are bundles
of permissions kept in the database (web_roles, web_role_permissions: migration 0007), so a new role or a new grant is
a row. Every permission the code checks is listed in PERMISSIONS with what it lets people do; '*' grants every
permission (present and future) and 'area.*' every permission of one area — except the INSTALLER_ONLY ones, which
only a grant of the key itself gives (the built-in role `installer`: our team's accounts, never the client's).

Who is on the other side of a request (a `Principal`):
    staff     a web account (web_users) with its roles: the internal pages
    member    a person who talks to the agents (participants), signed in through Telegram: no staff permissions; what
              they may ask is their company.yaml `can_ask`, checked by CompanyAPI like on every other front
    operator  the one-time key `agentco ui` prints in the server's terminal: everything but web accounts (agents.manage
              too: whoever has the server's terminal is the installer), and only until the company's first web
              account exists (then everyone signs in). Accounts are never made from a page by someone not signed
              in: the first one is seeded (`agentco users seed`, the end of setup)
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, FrozenSet, Optional, Tuple

PERMISSIONS: Dict[str, Dict[str, str]] = {
    "monitor.view": {"en": "See the monitor: every question and answer, people, insights and costs",
                     "uz": "Monitoringni ko'rish: barcha savol-javoblar, xodimlar, tahlil va xarajatlar"},
    "agents.ask": {"en": "Ask the agents test questions from the board (spends the company's budget)",
                   "uz": "Doskadan agentlarga sinov savollari berish (kompaniya byudjetidan sarflanadi)"},
    "agents.manage": {"en": "Change departments and agents", "uz": "Bo'limlar va agentlarni o'zgartirish"},
    "company.edit": {"en": "Change the company's information and the documents the agents read",
                     "uz": "Kompaniya ma'lumotlari va agentlar o'qiydigan hujjatlarni o'zgartirish"},
    "settings.view": {"en": "See the setup page: the checklist, the full check, the log and backups",
                      "uz": "Sozlash sahifasini ko'rish: ro'yxat, to'liq tekshiruv, log va zaxira nusxalar"},
    "settings.manage": {"en": "Change keys, bots and connections; start and stop the company; backups; the license",
                        "uz": "Kalitlar, botlar va ulanishlarni o'zgartirish; kompaniyani ishga tushirish va to'xtatish; "
                              "zaxira nusxalar; litsenziya"},
    "users.manage": {"en": "Add web accounts and change their roles", "uz": "Veb akkauntlar qo'shish va rollarini o'zgartirish"},
    "people.manage": {"en": "Let people use the company's bots, and choose whom each may ask",
                      "uz": "Odamlarga kompaniya botlaridan foydalanishga ruxsat berish va har biri kimdan so'rashini tanlash"},
    "people.owner": {"en": "Choose which Telegram account is the owner in the company's bots",
                     "uz": "Kompaniya botlarida qaysi Telegram akkaunt egasi ekanini tanlash"},
    "business.view": {"en": "See the business page: sales, money, people and what needs attention",
                      "uz": "Biznes sahifasini ko'rish: savdo, pul, odamlar va e'tibor talab qiladiganlar"},
    "staff.view": {"en": "See the staff list: who works at which branch, their phones and whether their Telegram is bound",
                   "uz": "Xodimlar ro'yxatini ko'rish: kim qaysi filialda ishlaydi, telefonlari va Telegrami ulanganmi"},
    "staff.manage": {"en": "Add, change and mark staff as left, import them from Excel, invite them to bind their Telegram, "
                           "and change the branches",
                     "uz": "Xodimlarni qo'shish, o'zgartirish va ketgan deb belgilash, Exceldan yuklash, Telegramini "
                           "ulashga taklif qilish va filiallarni o'zgartirish"},
    "marketing.view": {"en": "See the Marketing pages: each brand's Instagram numbers by day, its best posts and its "
                             "Direct conversations",
                       "uz": "Marketing sahifalarini ko'rish: har brendning Instagram raqamlari kunma-kun, eng yaxshi "
                             "postlari va Direct yozishmalari"},
    "seller.view": {"en": "See the Seller pages: every customer conversation of the seller on Telegram and Instagram, "
                          "its orders, leads and handoffs, what customers asked for, the channels' state",
                    "uz": "Sotuvchi sahifalarini ko'rish: sotuvchining Telegram va Instagram'dagi har bir mijoz bilan "
                          "yozishmasi, buyurtma, lid va uzatishlar, mijozlar so'ragan narsalar, kanallar holati"},
    "seller.answer": {"en": "Answer customers on the Seller pages, take a customer from the AI seller and give them "
                            "back, mark their stage and move orders, leads and handoffs",
                      "uz": "Sotuvchi sahifalarida mijozlarga javob yozish, mijozni AI sotuvchidan olish va qaytarish, "
                            "bosqichini belgilash, buyurtma, lid va uzatishlar holatini o'zgartirish"},
    "seller.manage": {"en": "Stop or start the AI seller on a channel (Telegram, Instagram) and connect its Telegram "
                            "bot (Marketing → Connections)",
                      "uz": "AI sotuvchini kanal bo'yicha (Telegram, Instagram) to'xtatish yoki yoqish va uning Telegram "
                            "botini ulash (Marketing → Ulanishlar)"},
    "backoffice.view": {"en": "Browse every table in the back office (/admin, read-only): messages, people, runs, audit "
                              "and accounts",
                        "uz": "Ichki boshqaruvda (/admin, faqat ko'rish) barcha jadvallarni ko'rish: xabarlar, odamlar, "
                              "ishlar, audit va akkauntlar"},
}

# What only our team may do (the owner's decision, 2026-10-23: which departments and agents a company runs is what
# it bought from us, and licenses are switched off). '*' and 'area.*' never give these: only a grant of the key itself.
INSTALLER_ONLY: FrozenSet[str] = frozenset({"agents.manage"})
# What the client's owner alone may do, whatever any role grants: only the built-in `owner` role, on an account that sees
# every department, holds it; '*', 'area.*' and a grant of the key itself never give it. people.owner: who the owner is
# in the bots (every notice, every approval, the freeze) is the owner's own choice (2026-11-26).
OWNER_ONLY: FrozenSet[str] = frozenset({"people.owner"})

# What each built-in role holds (the migrations that made them are the source; this is for docs and checks only).
BUILTIN_ROLES = {"owner": ("*",),                                       # the client's owner: everything but INSTALLER_ONLY
                 "admin": ("monitor.view", "agents.ask", "company.edit", "settings.view", "settings.manage",
                           "people.manage", "staff.view", "staff.manage", "business.view", "marketing.view",
                           "seller.view", "seller.answer", "seller.manage"),
                 # people.*: 0008; staff.*: staff.0001; business.view: pulse.0001; marketing.view: marketing.0001;
                 # seller.*: seller.0001; agents.manage taken: accounts.0002
                 "viewer": ("monitor.view", "business.view"),
                 "installer": ("*", "agents.manage")}                   # our team (accounts.0002): with it, owner+installer

# Each page of the site and the permission it needs to open.
PAGES = {"/": ("business.view", "monitor.view", "marketing.view", "seller.view"),
         "/board": "agents.ask", "/setup": "settings.view"}   # a tuple: any

# An account limited to some departments (web_users.departments; docs/web-access.md → Departments) keeps of its roles'
# grants only these: the conversations, which the monitor then shows for its departments alone, and the permissions
# of its departments' own pages. Every other permission shows or changes the whole company.
OWN_DEPARTMENTS: FrozenSet[str] = frozenset({"monitor.view"})
# A department's own pages (the menu's panels) and the permission they need: each permission mapped to the
# department id(s) whose pages need it. The Marketing pages (docs/marketing.md) and the seller desk
# (docs/seller-desk.md) are the marketing department's; a company's build that adds a department's pages adds its
# permission here (e.g. "sales.view": ("savdo",), or one permission shared by several departments
# "business.view": ("savdo", "bi")). An account limited to some departments keeps such a permission when it is
# limited to any of that permission's departments.
DEPARTMENT_PAGES: Dict[str, Tuple[str, ...]] = {"marketing.view": ("marketing",), "seller.view": ("marketing",),
                                                "seller.answer": ("marketing",), "seller.manage": ("marketing",)}


@dataclass(frozen=True)
class Principal:
    realm: str                                  # staff | member | operator
    id: Optional[int]                           # web_users.id (staff), participants.id (member)
    name: str
    username: str = ""
    roles: Tuple[str, ...] = ()
    permissions: FrozenSet[str] = frozenset()
    session_id: Optional[int] = None
    must_change_password: bool = False
    departments: Optional[FrozenSet[str]] = None   # None: every department; else only these (`permissions` is within())

    def can(self, permission: str) -> bool:
        if permission in OWNER_ONLY:
            if permission not in PERMISSIONS:
                raise KeyError(permission)
            return "owner" in self.roles and self.departments is None
        return allows(self.permissions, permission)

    def sees(self, agent: Optional[str]) -> bool:
        """Whether this principal may see what this agent did: every agent, or one of its own departments' (an agent's
        department is the part of its id before the dot, as the monitor's department filter reads it)."""
        return self.departments is None or (agent or "").split(".")[0] in self.departments

    def allowed(self) -> Tuple[str, ...]:
        """Every permission this principal has, spelled out (for the page: which menus to show)."""
        return tuple(p for p in PERMISSIONS if self.can(p))

    @property
    def key(self) -> str:
        """Stable within a sign-in: who owns a wizard step started on the setup page."""
        return f"{self.realm}:{self.id}:{self.session_id}"


def allows(grants: FrozenSet[str], permission: str) -> bool:
    """Whether these grants give `permission`: '*' gives every permission, 'area.*' every one of its area — but an
    INSTALLER_ONLY permission only its own grant gives."""
    if permission not in PERMISSIONS:          # a misspelt check must fail loudly, not quietly deny or allow
        raise KeyError(f"unknown permission '{permission}' (agentco/apps/accounts/permissions.py)")
    if permission in INSTALLER_ONLY:
        return permission in grants
    if permission in OWNER_ONLY:                # the owner's role alone (Principal.can), never a grant
        return False
    return "*" in grants or permission in grants or f"{permission.split('.')[0]}.*" in grants


def within(grants: FrozenSet[str], departments: Optional[FrozenSet[str]]) -> FrozenSet[str]:
    """What these grants give an account limited to `departments` (None: not limited, the grants as they are):
    OWN_DEPARTMENTS and those departments' pages, spelled out, when the grants give them."""
    if departments is None:
        return grants
    keep = OWN_DEPARTMENTS | {p for p, depts in DEPARTMENT_PAGES.items() if not departments.isdisjoint(depts)}
    return frozenset(p for p in keep if allows(grants, p))


def beyond(have: FrozenSet[str], given: FrozenSet[str]) -> FrozenSet[str]:
    """The INSTALLER_ONLY permissions `given` holds and `have` does not: what someone would hand out (a role) or
    take over (another account) beyond their own reach."""
    return frozenset(p for p in INSTALLER_ONLY if allows(given, p) and not allows(have, p))


def known(permissions) -> FrozenSet[str]:
    """The grants that mean something (a grant for a permission no code checks gives nothing)."""
    return frozenset(p for p in permissions if p and (p == "*" or p in PERMISSIONS
                                                      or (p.endswith(".*") and any(k.startswith(p[:-1]) for k in PERMISSIONS))))


OPERATOR = Principal("operator", None, "operator",
                     permissions=frozenset(p for p in PERMISSIONS if p not in ("users.manage", "backoffice.view")))

