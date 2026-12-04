/* A Staff page as the server sends it, for the tests (the fictional burger chain of test/monitor.tsx; the clock is
   META.now, 2026-10-08 09:00 UTC). Three people work there — one with Telegram bound, one invited, one with neither —
   and one left; three branches: one with a position, one from company.yaml locations, one closed with nobody. */
import type { ImportPreview, StBranch, StEmployee, StaffPage } from "./types";

export function person(id: number, more: Partial<StEmployee> = {}): StEmployee {
  return {
    id, full_name: `Person ${id}`, position: "", department: null, department_name: "", branch: null, branch_name: "",
    phone: null, start_date: null, end_date: null, status: "active", bound: false, telegram_name: "", invited: false,
    invite_expires: null, schedule: null, notes: "", updated_at: "2026-10-08T08:00:00+00:00", ...more,
  };
}

export const AZIZ = person(1, {
  full_name: "Aziz Karimov", position: "Sotuvchi", department: "hr", department_name: "HR", branch: "chilonzor",
  branch_name: "Chilonzor", phone: "+998901234567", start_date: "2025-03-01", bound: true, telegram_name: "Aziz (@aziz_k)",
  schedule: { start: "09:00", end: "18:00", days_off: ["sat", "sun"] },
});
export const LOLA = person(2, {
  full_name: "Lola Saidova", position: "Kassir", department: "bi", department_name: "Analytics", branch: "yunusobod",
  branch_name: "Yunusobod", invited: true, invite_expires: "2026-10-15T08:00:00+00:00",
});
export const SARDOR = person(3, { full_name: "Sardor Aliyev", position: "Omborchi", phone: "+998935556677" });
export const BOBUR = person(4, {
  full_name: "Bobur Rahimov", position: "Kassir", branch: "chilonzor", branch_name: "Chilonzor", status: "left",
  end_date: "2026-09-30",
});

export const CHILONZOR: StBranch = {
  id: "chilonzor", name: "Chilonzor", address: "Chilonzor 9-kvartal", lat: 41.2995, lon: 69.2401, radius_m: 80,
  active: true, source: "branches", employees: 1, listed: 2,
};
export const YUNUSOBOD: StBranch = {
  id: "yunusobod", name: "Yunusobod", address: "", lat: null, lon: null, radius_m: 50, active: true, source: "locations",
  employees: 1, listed: 1,
};
export const SERGELI: StBranch = {
  id: "sergeli", name: "Sergeli", address: "", lat: 41.22, lon: 69.22, radius_m: 50, active: false, source: "branches",
  employees: 0, listed: 0,
};

export const PAGE: StaffPage = {
  employees: [AZIZ, LOLA, SARDOR, BOBUR],
  branches: [CHILONZOR, SERGELI, YUNUSOBOD],
  departments: [{ id: "leadership", name: "Leadership" }, { id: "bi", name: "Analytics" }, { id: "hr", name: "HR" }],
  counts: {
    total: 4, active: 3, left: 1, bound: 1, unbound: 2,
    branches: { chilonzor: 1, yunusobod: 1, "": 1 }, departments: { hr: 1, bi: 1, "": 1 },
  },
  agents: "real",
  invite_days: 7,
};

const UZ: Record<string, string> = { leadership: "Rahbariyat", bi: "Tahlil", hr: "Kadrlar" };

/** The same page as the server sends it in Uzbek (?lang=uz): the departments' names change. */
export const PAGE_UZ: StaffPage = {
  ...PAGE,
  employees: PAGE.employees.map((e) => (e.department ? { ...e, department_name: UZ[e.department] } : e)),
  departments: PAGE.departments.map((d) => ({ ...d, name: UZ[d.id] })),
};

export const EMPTY: StaffPage = {
  ...PAGE, employees: [], counts: { total: 0, active: 0, left: 0, bound: 0, unbound: 0, branches: {}, departments: {} },
};

/** A file as the server reads it: a header in row 2, a personal column left out, the columns guessed. */
export const PREVIEW: ImportPreview = {
  file: "xodimlar.xlsx", sheets: ["Xodimlar", "Eslatma"], sheet: "Xodimlar", header_row: 2,
  headers: ["№", "F.I.Sh", "Telefon", "Lavozim", "Filial"], personal: ["Pasport raqami"],
  guess: { full_name: "F.I.Sh", phone: "Telefon", position: "Lavozim", branch: "Filial" },
  columns: { full_name: "F.I.Sh", phone: "Telefon", position: "Lavozim", branch: "Filial" },
  rows: [[1, "Aziz Karimov", "90 123 45 67", "Katta sotuvchi", "Chilonzor"]], total: 3,
  plan: {
    add: 1, update: 1, same: 0, skipped: [{ row: 5, name: "", why: "no name" }], skipped_count: 1,
    notes: [{ row: 4, name: "Malika", what: "phone 'x' unreadable: left out" }], notes_count: 1,
    new_branches: ["Sergeli"], adding: [{ row: 4, name: "Malika" }],
    updating: [{ row: 3, name: "Aziz Karimov", id: 1, fields: ["position"] }],
  },
  problem: null, code: null,
};
