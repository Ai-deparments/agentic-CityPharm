/* A Groups page as the server sends it, for the tests (a fictional burger chain with two Telegram bots; the clock is
   META.now, 09:00 UTC). The main bot reaches HR and Leadership (listed in that order: the dialog shows the company's
   order), the HR bot only HR; Analytics is reached by neither. */
import type { GrGroup, GroupsPage } from "./types";

export function group(chat: string, more: Partial<GrGroup> = {}): GrGroup {
  const front = more.front ?? "main";
  return {
    key: `${front}:${chat}`, chat, front, front_label: "Main bot", title: "", status: "pending", source: "groups",
    department: null, department_name: "", agent: null, agent_name: "", added_by: "", added_at: "", features: {},
    ...more,
  };
}

/** Waiting, newest first: a new group, then one without a title that waits again with its department remembered. */
export const NEW_GROUP = group("-1001", {
  title: "HR jamoasi", added_by: "Jasur Tursunov (@jasur_t) · 100", added_at: "2026-10-08T08:55:00+00:00",
});
export const AGAIN = group("-1005", {
  front: "hr", front_label: "HR bot", department: "hr", department_name: "HR", agent: "hr.recruiter",
  agent_name: "Recruiter · Rauf",
});
export const KITCHEN = group("-1002", {
  title: "Oshxona", status: "approved", department: "hr", department_name: "HR", agent: "hr.recruiter",
  agent_name: "Recruiter · Rauf", added_by: "Dilnoza", added_at: "2026-10-07T09:00:00+00:00",
});
export const BOARD = group("-1003", {
  title: "Rahbariyat", status: "approved", source: "setup", department: "leadership", department_name: "Leadership",
});
export const SPAM = group("-1004", { title: "Spam guruh", status: "blocked", added_at: "2026-10-08T07:00:00+00:00" });
export const OLD = group("-1006", { title: "Eski filial", status: "left", department: "hr", department_name: "HR" });

export const PAGE: GroupsPage = {
  groups: [NEW_GROUP, AGAIN, KITCHEN, BOARD, SPAM, OLD],
  departments: [
    { id: "leadership", name: "Leadership", agents: [{ id: "leadership.coo", name: "COO", persona: "Zarina" }] },
    { id: "bi", name: "Analytics", agents: [{ id: "bi.bi", name: "Analyst", persona: "" }] },
    { id: "hr", name: "HR", agents: [{ id: "hr.head", name: "HR head", persona: "Hamza" },
      { id: "hr.recruiter", name: "Recruiter", persona: "Rauf" }] },
  ],
  fronts: [
    { id: "main", label: "Main bot", departments: ["hr", "leadership"] },
    { id: "hr", label: "HR bot", departments: ["hr"] },
  ],
  features: [],
  counts: { pending: 2, approved: 2, blocked: 1, left: 1 },
};

const UZ_NAMES: Record<string, string> = { leadership: "Rahbariyat", bi: "Tahlil", hr: "Kadrlar" };

/** The same page as the server sends it in Uzbek (?lang=uz): the departments' names change. */
export const PAGE_UZ: GroupsPage = {
  ...PAGE,
  groups: PAGE.groups.map((g) => (g.department ? { ...g, department_name: UZ_NAMES[g.department] } : g)),
  departments: PAGE.departments.map((d) => ({ ...d, name: UZ_NAMES[d.id] })),
};

export const EMPTY_PAGE: GroupsPage = { ...PAGE, groups: [], counts: { pending: 0, approved: 0, blocked: 0, left: 0 } };

/** The same company with the attendance-checkin package installed: its feature is on in Oshxona, off elsewhere. */
export const PAGE_ATTENDANCE: GroupsPage = {
  ...PAGE,
  groups: PAGE.groups.map((g) => ({ ...g, features: { attendance: g.chat === KITCHEN.chat } })),
  features: [{ id: "attendance", name: "Attendance", package: "attendance-checkin" }],
};
