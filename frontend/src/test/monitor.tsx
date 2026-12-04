/* The monitor in a test: the real page (MonitorPage) against a pretend server that already knows who is signed in
   (an owner, unless a test says otherwise), the company (a fictional burger chain), empty KPIs and an empty feed.
   A test adds or replaces answers by "METHOD /path", and drives the live stream with FakeEventSource.last(). */
import { render, screen, waitFor } from "@testing-library/react";
import { vi } from "vitest";
import type { Me } from "../lib/api";
import { navigate } from "../lib/navigate";
import { MonitorPage } from "../pages/monitor/MonitorPage";
import type { Card, Meta, Stats } from "../pages/monitor/types";
import { FakeEventSource } from "./eventsource";
import { fakeServer, type Routes } from "./server";

const ALL = ["business.view", "monitor.view", "agents.ask", "agents.manage", "company.edit", "settings.view", "settings.manage",
  "users.manage", "people.manage", "staff.view", "staff.manage", "backoffice.view", "marketing.view", "seller.view", "seller.answer",
  "seller.manage"];

export const OWNER: Me = { realm: "staff", id: 1, name: "Test Owner", username: "owner", roles: ["owner"], permissions: ALL,
  must_change_password: false, csrf: "csrf-1", local: true };
export const VIEWER: Me = { ...OWNER, id: 2, name: "Test Viewer", username: "viewer", roles: ["viewer"],
  permissions: ["monitor.view"], csrf: "csrf-2" };
export const OPERATOR: Me = { realm: "operator", id: null, name: "operator", username: "", roles: [],
  permissions: ALL.filter((p) => p !== "users.manage" && p !== "backoffice.view"), must_change_password: false, csrf: null,
  local: true };

export const META: Meta = {
  company: "Demo Burger", language: "en", timezone: "Asia/Tashkent", provider: "anthropic", budget: 20,
  agents: {
    "leadership.coo": { name: "COO", persona: "Zarina", role: "", tier: "T3", model: "claude-opus-5-5", department: "leadership", kind: null },
    "bi.bi": { name: "Analyst", persona: null, role: "", tier: "T2", model: "claude-sonnet-5", department: "bi", kind: null },
    "hr.hr": { name: "HR manager", persona: null, role: "", tier: "T1", model: "claude-haiku-4-5", department: "hr", kind: null },
  },
  departments: [
    { id: "leadership", name: "Leadership", color: "#7c5ce0" },
    { id: "bi", name: "Analytics", color: "#2f8fd8" },
    { id: "hr", name: "HR", color: null },
  ],
  fronts: { main: { label: "Main bot", type: "telegram" }, shop: { label: "Shop app", type: "api" } },
  people: { Jasur: { role: "", owner: true, approver_for: [] }, Aziz: { role: "HR manager", owner: false, approver_for: [] } },
  systems: { pos: { connector: "iiko", name: "Iiko (restaurant POS)", mode: "mock" } },
  now: "2026-10-08T09:00:00+00:00",
};

export const STATS: Stats = {
  range: "today", since: "2026-10-07T19:00:00+00:00", now: "2026-10-08T09:00:00+00:00", questions: 0, answered: 0,
  failed: 0, refused: 0, open: 0, people: 0, prev_questions: 0, prev_people: 0, p50: null, p90: null, cost: 0,
  spent_today: 0, budget: 20, flagged: 0, series: [],
};

/** A question as the feed sends it; a test changes what it needs. */
export function card(id: number, more: Partial<Card> = {}): Card {
  return {
    id, at: "2026-10-08T08:30:00+00:00", status: "answered", error: null, why: null, question: `Question ${id}`,
    question_more: false, voice: false, person: { id: 11, name: "Jasur", kind: "member", member: "Jasur" }, front: "main",
    chat: { kind: "private", title: null }, agent: "leadership.coo", answer: `Answer ${id}`, answer_more: false,
    answer_media: false, undelivered: false, answered_at: "2026-10-08T08:30:05+00:00", seconds: 5, run: id * 10,
    chain: ["leadership.coo"], cost: 0.012, steps: 2, sources: [], issues: [], approvals: 0, flag: null, ...more,
  };
}

/** The monitor's usual answers, with a test's own on top. */
export function monitorServer(routes: Routes = {}, me: Me = OWNER) {
  return fakeServer({
    "GET /api/auth/me": { body: me },
    "GET /api/monitor/meta": { body: META },
    "GET /api/monitor/stats": { body: STATS },
    "GET /api/monitor/feed": { body: { items: [], next: null, now: META.now } },
    "GET /api/people": { body: { waiting: [], members: [], hidden: [], counts: { waiting: 0, members: 0, hidden: 0 } } },
    "GET /api/roles": { body: { roles: [], departments: [], features: [], starter: [], counts: { roles: 0 },
      staff_counted: true } },
    "GET /api/groups": { body: { groups: [], departments: [], fronts: [],
      counts: { pending: 0, approved: 0, blocked: 0, left: 0 } } },
    "GET /api/staff": { body: { employees: [], branches: [], departments: [], agents: "real", invite_days: 7,
      counts: { total: 0, active: 0, left: 0, bound: 0, unbound: 0, branches: {}, departments: {} } } },
    ...routes,
  });
}

/** The page at an address ("#people", "#live?status=failed"), once it has the company, has shown its route and has
 *  opened the live stream.
 *  Navigation away (sign-in, sign-out) is caught: `to` holds where the page tried to go. */
export async function renderMonitor(hash = "#live", routes: Routes = {}, me: Me = OWNER) {
  window.history.replaceState(null, "", `/${hash}`);
  FakeEventSource.install();
  const to = vi.spyOn(navigate, "to").mockImplementation(() => {});
  const server = monitorServer(routes, me);
  const view = render(<MonitorPage />);
  await screen.findByText(META.company);
  await waitFor(() => {                                   // the route is shown and the stream is open
    if (!FakeEventSource.opened.length) throw new Error("the page is not up yet");
  });
  return { ...server, to, view, stream: () => FakeEventSource.last() };
}
