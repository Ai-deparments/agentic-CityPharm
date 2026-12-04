/* A Bot users page as the server sends it, for the tests (a fictional burger chain; the clock is META.now, 09:00 UTC). */
import type { BotUsersPage, BuContact, BuMember } from "./types";

const NO_ACCOUNT = { username: null, tg_name: "", front: null, front_label: "", messages: 0, first_seen: null, last_seen: null };

export function contact(id: number, more: Partial<BuContact> = {}): BuContact {
  return {
    key: String(id), telegram_id: id, username: null, tg_name: "", front: "main", front_label: "Main bot", messages: 1,
    first_seen: "2026-10-01T09:00:00+00:00", last_seen: "2026-10-08T08:55:00+00:00", language: "uz", same_name: false,
    hidden_at: null, hidden_by: null, ...more,
  };
}

export function member(name: string, more: Partial<BuMember> = {}): BuMember {
  return {
    key: name, telegram_id: null, name, role: "", owner: false,
    ask: { everyone: true, unset: false, departments: [], agents: [], unknown: [] }, fronts: null, approver_for: [],
    ...NO_ACCOUNT, ...more,
  };
}

export const OWNER_ROW = member("Jasur", {
  key: "100", telegram_id: 100, owner: true, username: "jasur_t", tg_name: "Jasur Tursunov", front: "main",
  front_label: "Main bot", messages: 12, first_seen: "2026-09-01T09:00:00+00:00", last_seen: "2026-10-08T06:00:00+00:00",
  language: "uz",
});

export const DILNOZA = member("Dilnoza", {
  key: "200", telegram_id: 200, role: "Accountant", tg_name: "Dilya",
  ask: { everyone: false, unset: false, departments: ["bi"], agents: ["hr.recruiter"], unknown: ["legal"] },
  fronts: ["hr"], approver_for: ["bi", "gone"],
});

export const MALIKA = member("Malika", {
  ask: { everyone: true, unset: true, departments: [], agents: [], unknown: [] },
});

/** Newest first: Aziz Karimov (no exact username), then Aziz K (@Aziz), then someone with only a username. */
export const WAITING: BuContact[] = [
  contact(502, { username: "aziz_karimov", tg_name: "Aziz Karimov", messages: 3, same_name: true }),
  contact(501, { username: "Aziz", tg_name: "Aziz K", front: "hr", front_label: "HR bot",
    last_seen: "2026-10-08T07:00:00+00:00" }),
  contact(503, { username: "nodir", tg_name: "", messages: 1234, last_seen: "2026-10-05T09:00:00+00:00" }),
];

export const HIDDEN: BuContact[] = [
  contact(601, { username: "spam", tg_name: "Spam Bot", hidden_at: "2026-10-07T09:00:00+00:00", hidden_by: "owner" }),
];

export const PAGE: BotUsersPage = {
  waiting: WAITING,
  members: [OWNER_ROW, DILNOZA, MALIKA],
  hidden: HIDDEN,
  departments: [
    { id: "leadership", name: "Leadership", agents: [{ id: "leadership.coo", name: "COO", persona: "Zarina" }] },
    { id: "bi", name: "Analytics", agents: [{ id: "bi.bi", name: "Analyst", persona: "" }] },
    { id: "hr", name: "HR", agents: [{ id: "hr.hr", name: "HR manager", persona: "" }, { id: "hr.recruiter", name: "Recruiter", persona: "Lola" }] },
  ],
  fronts: [{ id: "main", label: "Main bot", type: "telegram" }, { id: "hr", label: "HR bot", type: "telegram" }],
  counts: { waiting: 3, members: 3, hidden: 1 },
};

/** The same page as the server sends it in Uzbek (?lang=uz): the departments' names change. */
export const PAGE_UZ: BotUsersPage = {
  ...PAGE,
  departments: PAGE.departments.map((d) => ({ ...d, name: { leadership: "Rahbariyat", bi: "Tahlil", hr: "Kadrlar" }[d.id]! })),
};

export const EMPTY_PAGE: BotUsersPage = {
  ...PAGE, waiting: [], members: [], hidden: [], counts: { waiting: 0, members: 0, hidden: 0 },
};
