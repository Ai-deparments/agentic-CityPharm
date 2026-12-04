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
    operator  the one-time key `hrapp ui` prints in the server's terminal: everything but web accounts (agents.manage
              too: whoever has the server's terminal is the installer), and only until the company's first web
              account exists (then everyone signs in). Accounts are never made from a page by someone not signed
              in: the first one is seeded (`hrapp users seed`, the end of setup)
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
    "business.view": {"en": "See the business page: sales, money, people and what needs attention",
                      "uz": "Biznes sahifasini ko'rish: savdo, pul, odamlar va e'tibor talab qiladiganlar"},
    "staff.view": {"en": "See the staff list: who works at which branch, their phones and whether their Telegram is bound",
                   "uz": "Xodimlar ro'yxatini ko'rish: kim qaysi filialda ishlaydi, telefonlari va Telegrami ulanganmi"},
    "staff.manage": {"en": "Add, change and mark staff as left, import them from Excel, invite them to bind their Telegram, "
                           "and change the branches",
                     "uz": "Xodimlarni qo'shish, o'zgartirish va ketgan deb belgilash, Exceldan yuklash, Telegramini "
                           "ulashga taklif qilish va filiallarni o'zgartirish"},
    "taminot.view": {"en": "See the procurement pages: what to order, stock and cover, dead stock, ABC, suppliers and "
                           "purchase orders, from the company's stock, sales and purchasing systems",
                     "uz": "Ta'minot sahifalarini ko'rish: nima buyurtma qilish, qoldiq va yetishi, o'lik qoldiq, ABC, "
                           "ta'minotchilar va xarid buyurtmalari — kompaniyaning ombor, savdo va xarid tizimlaridan"},
    "ombor.view": {"en": "See the warehouse pages: what to move to which branch, too little and too much, stock lying "
                         "unsold, ABC of 90 days, the money in the goods and the errors in the accounts",
                   "uz": "Ombor sahifalarini ko'rish: qaysi filialga nima olib borish, kam va ko'p, sotilmay yotgan "
                         "tovar, 90 kunlik ABC, tovardagi pul va hisobdagi xatolar"},
    "backoffice.view": {"en": "Browse every table in the back office (/admin, read-only): messages, people, runs, audit "
                              "and accounts",
                        "uz": "Ichki boshqaruvda (/admin, faqat ko'rish) barcha jadvallarni ko'rish: xabarlar, odamlar, "
                              "ishlar, audit va akkauntlar"},
    # HR module (hrapp/apps/hr; docs/integration/SECURITY_PLAN.md §2): one view/edit pair per blueprint section.
    "hr.pages": {"en": "Open the HR pages (/hr)", "uz": "HR sahifalarini ochish (/hr)"},
    "hr.profile_picture.view": {"en": "HR — see: Profile picture", "uz": "HR — ko'rish: Profil rasmi"},
    "hr.profile_picture.edit": {"en": "HR — change: Profile picture", "uz": "HR — o'zgartirish: Profil rasmi"},
    "hr.personal_info.view": {"en": "HR — see: Personal information", "uz": "HR — ko'rish: Shaxsiy ma'lumotlar"},
    "hr.personal_info.edit": {"en": "HR — change: Personal information", "uz": "HR — o'zgartirish: Shaxsiy ma'lumotlar"},
    "hr.address.view": {"en": "HR — see: Addresses", "uz": "HR — ko'rish: Manzillar"},
    "hr.address.edit": {"en": "HR — change: Addresses", "uz": "HR — o'zgartirish: Manzillar"},
    "hr.emergency_contact.view": {"en": "HR — see: Emergency contacts", "uz": "HR — ko'rish: Favqulodda aloqa"},
    "hr.emergency_contact.edit": {"en": "HR — change: Emergency contacts", "uz": "HR — o'zgartirish: Favqulodda aloqa"},
    "hr.offboarding.view": {"en": "HR — see: Offboarding details", "uz": "HR — ko'rish: Ishdan bo'shatish"},
    "hr.offboarding.edit": {"en": "HR — change: Offboarding details", "uz": "HR — o'zgartirish: Ishdan bo'shatish"},
    "hr.bank_info.view": {"en": "HR — see: Bank details", "uz": "HR — ko'rish: Bank ma'lumotlari"},
    "hr.bank_info.edit": {"en": "HR — change: Bank details", "uz": "HR — o'zgartirish: Bank ma'lumotlari"},
    "hr.job_information.view": {"en": "HR — see: Job information, contracts, create/delete employees", "uz": "HR — ko'rish: Lavozim ma'lumotlari, shartnomalar, xodim qo'shish/o'chirish"},
    "hr.job_information.edit": {"en": "HR — change: Job information, contracts, create/delete employees", "uz": "HR — o'zgartirish: Lavozim ma'lumotlari, shartnomalar, xodim qo'shish/o'chirish"},
    "hr.work_schedule.view": {"en": "HR — see: Work schedule assignments", "uz": "HR — ko'rish: Ish jadvali"},
    "hr.work_schedule.edit": {"en": "HR — change: Work schedule assignments", "uz": "HR — o'zgartirish: Ish jadvali"},
    "hr.time_off.view": {"en": "HR — see: Time-off requests and balances", "uz": "HR — ko'rish: Ta'til so'rovlari va qoldiqlar"},
    "hr.time_off.edit": {"en": "HR — change: Time-off requests and balances", "uz": "HR — o'zgartirish: Ta'til so'rovlari va qoldiqlar"},
    "hr.attendance.view": {"en": "HR — see: Attendance records", "uz": "HR — ko'rish: Davomat yozuvlari"},
    "hr.attendance.edit": {"en": "HR — change: Attendance records", "uz": "HR — o'zgartirish: Davomat yozuvlari"},
    "hr.payroll.view": {"en": "HR — see: Payroll records, compensation, payslips", "uz": "HR — ko'rish: Ish haqi, kompensatsiya, varaqalar"},
    "hr.payroll.edit": {"en": "HR — change: Payroll records, compensation, payslips", "uz": "HR — o'zgartirish: Ish haqi, kompensatsiya, varaqalar"},
    "hr.payroll_finance.view": {"en": "HR — finance: see closed payroll months and edit requests", "uz": "HR — moliya: yopilgan oylar va tahrir soʻrovlarini koʻrish"},
    "hr.payroll_finance.edit": {"en": "HR — finance: approve or reject changes of a closed payroll month", "uz": "HR — moliya: yopilgan oyni tahrirlashni tasdiqlash yoki rad etish"},
    "hr.documents.view": {"en": "HR — see: Employee documents", "uz": "HR — ko'rish: Xodim hujjatlari"},
    "hr.documents.edit": {"en": "HR — change: Employee documents", "uz": "HR — o'zgartirish: Xodim hujjatlari"},
    "hr.recruitment.view": {"en": "HR — see: Recruitment: jobs, candidates, stages", "uz": "HR — ko'rish: Ishga qabul: vakansiyalar, nomzodlar"},
    "hr.recruitment.edit": {"en": "HR — change: Recruitment: jobs, candidates, stages", "uz": "HR — o'zgartirish: Ishga qabul: vakansiyalar, nomzodlar"},
    "hr.checklists.view": {"en": "HR — see: Checklists and templates", "uz": "HR — ko'rish: Nazorat ro'yxatlari"},
    "hr.checklists.edit": {"en": "HR — change: Checklists and templates", "uz": "HR — o'zgartirish: Nazorat ro'yxatlari"},
    "hr.time_off_admin.view": {"en": "HR — see: Leave types, policies, holidays", "uz": "HR — ko'rish: Ta'til turlari, siyosatlar, bayramlar"},
    "hr.time_off_admin.edit": {"en": "HR — change: Leave types, policies, holidays", "uz": "HR — o'zgartirish: Ta'til turlari, siyosatlar, bayramlar"},
    "hr.attendance_admin.view": {"en": "HR — see: Attendance settings, locations, QR", "uz": "HR — ko'rish: Davomat sozlamalari, joylashuvlar, QR"},
    "hr.attendance_admin.edit": {"en": "HR — change: Attendance settings, locations, QR", "uz": "HR — o'zgartirish: Davomat sozlamalari, joylashuvlar, QR"},
    "hr.payroll_admin.view": {"en": "HR — see: Payroll settings, pay cycles, periods", "uz": "HR — ko'rish: Ish haqi sozlamalari, davrlar"},
    "hr.payroll_admin.edit": {"en": "HR — change: Payroll settings, pay cycles, periods", "uz": "HR — o'zgartirish: Ish haqi sozlamalari, davrlar"},
    "hr.documents_module.view": {"en": "HR — see: Shared document folders", "uz": "HR — ko'rish: Umumiy hujjat papkalari"},
    "hr.documents_module.edit": {"en": "HR — change: Shared document folders", "uz": "HR — o'zgartirish: Umumiy hujjat papkalari"},
    "hr.news.view": {"en": "HR — see: Company news", "uz": "HR — ko'rish: Yangiliklar"},
    "hr.news.edit": {"en": "HR — change: Company news", "uz": "HR — o'zgartirish: Yangiliklar"},
    "hr.reports.view": {"en": "HR — see: HR reports and CSV export", "uz": "HR — ko'rish: HR hisobotlari va CSV eksport"},
    "hr.reports.edit": {"en": "HR — change: HR reports and CSV export", "uz": "HR — o'zgartirish: HR hisobotlari va CSV eksport"},
    "hr.settings.view": {"en": "HR — see: HR settings: company, offices, departments, job titles, schedules, roles", "uz": "HR — ko'rish: HR sozlamalari: kompaniya, ofislar, bo'limlar, lavozimlar, jadvallar, rollar"},
    "hr.settings.edit": {"en": "HR — change: HR settings: company, offices, departments, job titles, schedules, roles", "uz": "HR — o'zgartirish: HR sozlamalari: kompaniya, ofislar, bo'limlar, lavozimlar, jadvallar, rollar"},
    "hr.billing.view": {"en": "HR — see: Subscription and billing", "uz": "HR — ko'rish: Obuna va to'lov"},
    "hr.billing.edit": {"en": "HR — change: Subscription and billing", "uz": "HR — o'zgartirish: Obuna va to'lov"},
    "hr.messages.view": {"en": "HR — see: Internal messages", "uz": "HR — ko'rish: Ichki xabarlar"},
    "hr.messages.edit": {"en": "HR — change: Internal messages", "uz": "HR — o'zgartirish: Ichki xabarlar"},
}

# What only our team may do (the owner's decision, 2026-10-23: which departments and agents a company runs is what
# it bought from us, and licenses are switched off). '*' and 'area.*' never give these: only a grant of the key itself.
INSTALLER_ONLY: FrozenSet[str] = frozenset({"agents.manage"})

# What each built-in role holds (the migrations that made them are the source; this is for docs and checks only).
BUILTIN_ROLES = {"owner": ("*",),                                       # the client's owner: everything but INSTALLER_ONLY
                 "admin": ("monitor.view", "agents.ask", "company.edit", "settings.view", "settings.manage",
                           "people.manage", "staff.view", "staff.manage"),
                 # people.*: 0008; staff.*: staff.0001; agents.manage taken: accounts.0002
                 "viewer": ("monitor.view",),
                 "installer": ("*", "agents.manage")}                   # our team (accounts.0002): with it, owner+installer

# Each page of the site and the permission it needs to open.
PAGES = {"/": ("business.view", "monitor.view", "taminot.view", "ombor.view"), "/board": "agents.ask", "/setup": "settings.view",
         "/hr": "hr.pages"}   # a tuple: any

# An account limited to some departments (web_users.departments; docs/web-access.md → Departments) keeps of its roles'
# grants only these: the conversations, which the monitor then shows for its departments alone, and the permissions
# of its departments' own pages. Every other permission shows or changes the whole company.
OWN_DEPARTMENTS: FrozenSet[str] = frozenset({"monitor.view"})
# A department's own pages (the menu's panels) and the permission they need: each permission mapped to the
# department id(s) whose pages need it. An account limited to some departments keeps such a permission when it is
# limited to any of that permission's departments (business.view is shared by the BI and Savdo dashboards).
DEPARTMENT_PAGES: Dict[str, Tuple[str, ...]] = {
    "hr.pages": ("hr",),
    "ombor.view": ("ombor",),
    "taminot.view": ("taminot",),
    "business.view": ("bi", "savdo"),
}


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
        raise KeyError(f"unknown permission '{permission}' (hrapp/apps/accounts/permissions.py)")
    if permission in INSTALLER_ONLY:
        return permission in grants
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

