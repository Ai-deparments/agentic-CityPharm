/* What a pretend server answers for the Departments view's tests (GET /api/data/departments, POST …/apply): a
   fictional burger chain whose names come in the language asked, as agentco/apps/pages/services/org.py sends them. */
import type { Call } from "../../../test/server";
import type { OrgAgent, OrgApplied, OrgDept, OrgPage } from "./types";

export const GET = "GET /api/data/departments";
export const APPLY = "POST /api/data/departments/apply";

export function agent(id: string, name: string, more: Partial<OrgAgent> = {}): OrgAgent {
  return { id, name, persona: null, role: "", kind: "agent", tier: "T1", copies: 1, per: null, on: true, running: true,
    covered: true, cost: 0, needs: [], ...more };
}

export function dept(id: string, name: string, agents: OrgAgent[], more: Partial<OrgDept> = {}): OrgDept {
  return { id, number: 1, name, color: "#586072", persona: null, title: null, always_on: false, on: true, running: true,
    covered: true, agents, cost: 0, ...more };
}

/** Leadership (always on), Sales (on: a manager per branch, a scheduled report, an upsell helper switched off),
 *  Marketing (on, nobody running), HR (off: a recruiter switched on, a trainer off) and Finance (on, not in the
 *  license); a valid license; totals counting copies. */
export function orgPage(lang: "en" | "uz" = "en"): OrgPage {
  const uz = lang === "uz";
  return {
    departments: [
      dept("leadership", uz ? "Rahbariyat" : "Leadership", [
        agent("leadership.coo", uz ? "Bosh operatsion direktor" : "Chief operating officer", {
          persona: "Zarina", role: uz ? "Kompaniyani boshqaradi" : "Runs the company day to day", tier: "T3", cost: 12.6 }),
      ], { color: "#7c5ce0", persona: "Zarina", title: "COO AI", always_on: true }),
      dept("sales", uz ? "Savdo" : "Sales", [
        agent("sales.manager", uz ? "Filial menejeri" : "Branch manager", { copies: 3, per: "location", cost: 30.4,
          role: uz ? "Bitta filial savdosi" : "Sales of one branch",
          needs: [{ id: "pos", name: uz ? "Kassa" : "Point of sale", mode: "mock" },
            { id: "crm", name: "CRM", mode: "none" }] }),
        agent("sales.report", uz ? "Kunlik hisobot" : "Daily report", { kind: "job", cost: 0.4,
          needs: [{ id: "pos", name: uz ? "Kassa" : "Point of sale", mode: "real" }] }),
        agent("sales.upsell", uz ? "Qo‘shimcha savdo" : "Upsell helper", { on: false, copies: 0, running: false }),
      ], { color: "#e07b39" }),
      dept("marketing", uz ? "Marketing" : "Marketing", [
        agent("marketing.writer", uz ? "Matn yozuvchi" : "Copywriter", { on: false, copies: 0, running: false }),
      ], { running: false }),
      dept("hr", uz ? "Kadrlar" : "HR", [
        agent("hr.recruiter", uz ? "Ishga oluvchi" : "Recruiter", { cost: 5, running: false }),
        agent("hr.trainer", uz ? "Murabbiy" : "Trainer", { on: false, copies: 0, running: false }),
      ], { on: false, running: false }),
      dept("finance", uz ? "Moliya" : "Finance", [
        agent("finance.cashier", uz ? "Kassir" : "Cashier", { covered: false, cost: 8, running: false }),
      ], { covered: false, running: false }),
    ],
    license: { state: "valid", id: "lic-1", customer: "Demo Burger", contact: "Acme Support", valid_until: "2027-01-31",
      stops_on: "2027-02-14", days_left: 115 },
    contact: "Acme Support",
    total: { departments: 4, agents: 7, running: 5, cost: 1234.4 },
  };
}

/** The page after HR came on. */
export function hrOn(lang: "en" | "uz" = "en"): OrgPage {
  const page = orgPage(lang);
  page.departments = page.departments.map((d) => (d.id === "hr" ? { ...d, on: true, running: true } : d));
  page.total = { ...page.total, departments: 5, agents: 8, running: 6 };
  return page;
}

/** The departments answer in the language asked (?lang=). */
export const byLang = (call: Call) => ({ body: orgPage(call.url.includes("lang=uz") ? "uz" : "en") });

export function applied(page: OrgPage, message: string, licenseOff: string[] = []): OrgApplied {
  return { message, restarted: true, changed: [{ id: "hr", on: true }], license_off: licenseOff, page };
}

export const SAVED = "Saved: the company restarted with the changes.";
