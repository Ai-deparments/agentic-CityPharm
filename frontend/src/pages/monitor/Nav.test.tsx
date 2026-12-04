/* The sidebar as the owner reads the company: the Conversations, what needs attention, every department with its questions
   (unfolding its own pages, when it has some: NavPanels.test.tsx), the AI staff (the structure, folded away: each
   department unfolds its AI staff, each with a page), and Manage — one group for everything else, closed until opened. */
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { renderMonitor, VIEWER } from "../../test/monitor";
import { ORG, ORG_META } from "./fixtures";
import { MANAGE_KEY } from "./Nav";
import { AI_KEY, UNFOLDED_KEY } from "./NavDepartments";

const nav = () => within(document.getElementById("nav")!);
const depts = () => [...document.querySelectorAll<HTMLElement>('#nav [aria-labelledby="nav-departments-label"] .nav-dept')];
const dept = (id: string) => depts().find((d) => d.dataset.dept === id)!;
const deptLink = (id: string) => dept(id).querySelector<HTMLAnchorElement>(".nav-dept-row > a")!;
const ai = () => document.getElementById("nav-ai-btn")!;
const aiDept = (id: string) => document.querySelector<HTMLElement>(`#nav-ai .nav-dept[data-dept="${id}"]`)!;
const fold = (id: string) => within(aiDept(id)).getByRole("button");
const staff = (id: string) => aiDept(id).querySelector<HTMLElement>(".nav-agents")!;
const manage = () => nav().getByRole("button", { name: /Manage/ });
const counts = () => depts().map((d) => d.querySelector(".nav-dept-row .count")!.textContent);

function go(hash: string) {
  act(() => {
    window.history.pushState(null, "", `/${hash}`);
    window.dispatchEvent(new PopStateEvent("popstate"));
  });
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe("the sidebar's departments", () => {
  it("lists every department in the company's order, with its colour and its questions in the range", async () => {
    await renderMonitor("#live", ORG);
    expect(depts().map((d) => d.dataset.dept)).toEqual(["leadership", "bi", "hr"]);
    expect(nav().getByText("Departments")).toHaveClass("nav-label");
    await waitFor(() => expect(counts()).toEqual(["4 questions", "", "5 questions"]));
    expect(deptLink("leadership")).toHaveAccessibleName("Leadership 4 questions");
    expect(deptLink("leadership").querySelector(".dept-dot")).toHaveStyle({ "--c": "#7c5ce0" });
    expect(deptLink("hr").querySelector(".dept-dot")!.getAttribute("style")).toMatch(/--c: #/);   // none set: one made up
    expect(nav().getByRole("link", { name: /Conversations/ })).toHaveAttribute("aria-current", "page");
    for (const d of depts()) expect(within(d).queryByRole("button")).toBeNull();   // no pages of their own here
  });

  it("opens a department's page, highlighted, in the range shown", async () => {
    const { calls } = await renderMonitor("#live?range=7d", ORG);
    expect(deptLink("hr")).toHaveAttribute("href", "#live?dept=hr&range=7d");
    await userEvent.click(deptLink("hr"));
    expect(window.location.hash).toBe("#live?dept=hr&range=7d");
    await waitFor(() => expect(calls.at(-1)!.url).toBe("/api/monitor/feed?dept=hr&range=7d&limit=30"));
    expect(deptLink("hr")).toHaveAttribute("aria-current", "page");
    expect(nav().getByRole("link", { name: /Conversations/ })).not.toHaveAttribute("aria-current");
  });

  it("shows no counts when the server sends no agents' numbers", async () => {
    await renderMonitor("#live", { "GET /api/monitor/meta": { body: ORG_META } });
    await waitFor(() => expect(depts()).toHaveLength(3));
    expect(counts()).toEqual(["", "", ""]);
  });
});

describe("the sidebar's AI staff", () => {
  it("is closed until opened; a department unfolds its AI staff; an agent opens theirs, highlighted, in the range shown", async () => {
    await renderMonitor("#live?range=7d", ORG);
    expect(ai()).toHaveAttribute("aria-expanded", "false");
    expect(document.getElementById("nav-ai")).not.toBeVisible();
    await userEvent.click(ai());
    expect(window.localStorage.getItem(AI_KEY)).toBe("open");
    for (const id of ["leadership", "bi", "hr"]) expect(staff(id)).not.toBeVisible();
    await userEvent.click(fold("hr"));
    expect(staff("hr")).toBeVisible();
    const people = within(staff("hr")).getAllByRole("link");
    expect(people.map((a) => a.textContent)).toEqual(["HR manager 3 questions", "Rauf · Finds and screens candidates 2 questions"]);
    expect(people[1]).toHaveAttribute("title", "Rauf · Finds and screens candidates");
    await userEvent.click(people[1]);
    expect(window.location.hash).toBe("#live?agent=hr.recruiter&range=7d");
    expect(people[1]).toHaveAttribute("aria-current", "page");
    expect(deptLink("hr")).not.toHaveAttribute("aria-current");
    expect(JSON.parse(window.localStorage.getItem(UNFOLDED_KEY)!)).toEqual(["hr"]);
  });

  it("opens by itself on an agent's page from an address, unfolds its department, keeps the others as this browser left them", async () => {
    window.localStorage.setItem(UNFOLDED_KEY, JSON.stringify(["bi"]));
    await renderMonitor("#live?agent=leadership.coo", ORG);
    expect(ai()).toHaveAttribute("aria-expanded", "true");
    expect(staff("leadership")).toBeVisible();
    expect(staff("bi")).toBeVisible();
    expect(staff("hr")).not.toBeVisible();
    expect(within(staff("leadership")).getByRole("link", { name: /Zarina/ })).toHaveAttribute("aria-current", "page");
    expect(JSON.parse(window.localStorage.getItem(UNFOLDED_KEY)!)).toEqual(["bi"]);   // what it opened by itself: not kept
    expect(window.localStorage.getItem(AI_KEY)).toBeNull();
  });

  it("folds and unfolds a department without leaving the page, and remembers it", async () => {
    window.localStorage.setItem(AI_KEY, "open");
    await renderMonitor("#live", ORG);
    await userEvent.click(fold("bi"));
    expect(staff("bi")).toBeVisible();
    expect(fold("bi")).toHaveAttribute("aria-expanded", "true");
    expect(fold("bi")).toHaveAccessibleName("Analytics: AI staff");
    expect(fold("bi")).toHaveAttribute("aria-controls", staff("bi").id);
    expect(window.location.hash).toBe("#live");
    expect(JSON.parse(window.localStorage.getItem(UNFOLDED_KEY)!)).toEqual(["bi"]);
    await userEvent.click(fold("bi"));
    expect(staff("bi")).not.toBeVisible();
    expect(JSON.parse(window.localStorage.getItem(UNFOLDED_KEY)!)).toEqual([]);
  });
});

describe("the sidebar's Manage group", () => {
  it("is closed until opened, holds every other view, and remembers being opened", async () => {
    await renderMonitor("#live", ORG);
    expect(manage()).toHaveAttribute("aria-expanded", "false");
    expect(manage()).toHaveAttribute("aria-controls", "nav-manage");
    expect(document.getElementById("nav-manage")).not.toBeVisible();
    expect(nav().queryByRole("link", { name: /People/ })).toBeNull();
    await userEvent.click(manage());
    expect(manage()).toHaveAttribute("aria-expanded", "true");
    const names = within(document.getElementById("nav-manage")!).getAllByRole("link").map((a) => a.textContent);
    expect(names).toEqual(["Business", "People", "Bot users", "Groups", "Roles", "Staff", "Insights", "Costs", "Structure", "Accounts",
      "Connections", "Spreadsheets", "Knowledge"]);
    expect(nav().getByRole("link", { name: "Structure" })).toHaveAttribute("href", "#departments");
    expect(window.localStorage.getItem(MANAGE_KEY)).toBe("open");
    await userEvent.click(manage());
    expect(nav().queryByRole("link", { name: /People/ })).toBeNull();
    expect(window.localStorage.getItem(MANAGE_KEY)).toBe("closed");
  });

  it("opens by itself on one of its views (without remembering it), and stays open where it was opened", async () => {
    await renderMonitor("#costs", ORG);
    expect(manage()).toHaveAttribute("aria-expanded", "true");
    expect(nav().getByRole("link", { name: "Costs" })).toHaveAttribute("aria-current", "page");
    expect(window.localStorage.getItem(MANAGE_KEY)).toBeNull();
    go("#live?dept=bi");
    expect(manage()).toHaveAttribute("aria-expanded", "true");
    expect(deptLink("bi")).toHaveAttribute("aria-current", "page");
  });

  it("opens as this browser left it", async () => {
    window.localStorage.setItem(MANAGE_KEY, "open");
    await renderMonitor("#live", ORG);
    expect(manage()).toHaveAttribute("aria-expanded", "true");
    expect(nav().getByRole("link", { name: "People" })).toBeVisible();
  });

  it("shows a viewer only what a viewer may open", async () => {
    await renderMonitor("#live", ORG, VIEWER);
    await userEvent.click(manage());
    const names = within(document.getElementById("nav-manage")!).getAllByRole("link").map((a) => a.textContent);
    expect(names).toEqual(["People", "Insights", "Costs"]);
    expect(nav().queryByText("Data")).toBeNull();
    expect(manage().querySelector(".attn")).toBeNull();
    expect(depts()).toHaveLength(3);                                          // the departments are for everyone
  });

  it("says when something inside needs attention: people waiting at the bots", async () => {
    await renderMonitor("#live", { ...ORG, "GET /api/people": { body: { waiting: [], members: [], hidden: [],
      counts: { waiting: 2, members: 0, hidden: 0 } } } });
    await waitFor(() => expect(manage().querySelector(".attn")).not.toBeNull());
    expect(manage()).toHaveAccessibleName("Manage Something here needs attention");
    await userEvent.click(manage());
    expect(within(nav().getByRole("link", { name: /Bot users/ })).getByText("2")).toHaveClass("count");
  });

  it("says when something inside needs attention: groups waiting for approval", async () => {
    await renderMonitor("#live", { ...ORG, "GET /api/groups": { body: { groups: [], departments: [], fronts: [],
      counts: { pending: 3, approved: 1, blocked: 0, left: 0 } } } });
    await waitFor(() => expect(manage().querySelector(".attn")).not.toBeNull());
    await userEvent.click(manage());
    expect(within(nav().getByRole("link", { name: /Groups/ })).getByText("3")).toHaveClass("count");
    expect(within(nav().getByRole("link", { name: /Bot users/ })).getByText("", { selector: ".count" })).toBeEmptyDOMElement();
  });

  it("has no dot when nothing waits", async () => {
    await renderMonitor("#live", ORG);
    await waitFor(() => expect(counts()).toEqual(["4 questions", "", "5 questions"]));
    expect(manage().querySelector(".attn")).toBeNull();
    expect(manage()).toHaveAccessibleName("Manage");
  });
});

describe("the sidebar when this browser keeps nothing", () => {
  it("still works: closed by default, opens and unfolds, nothing kept", async () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new DOMException("blocked", "SecurityError");
    });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new DOMException("blocked", "SecurityError");
    });
    await renderMonitor("#live", ORG);
    expect(manage()).toHaveAttribute("aria-expanded", "false");
    await userEvent.click(manage());
    expect(nav().getByRole("link", { name: "People" })).toBeVisible();
    await userEvent.click(ai());
    await userEvent.click(fold("hr"));
    expect(staff("hr")).toBeVisible();
    await userEvent.click(deptLink("bi"));
    expect(window.location.hash).toBe("#live?dept=bi");
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("ignores what it kept when it is not a list of names", async () => {
    window.localStorage.setItem(UNFOLDED_KEY, "{not json");
    window.localStorage.setItem(AI_KEY, "open");
    await renderMonitor("#live", ORG);
    expect(staff("hr")).not.toBeVisible();
    window.localStorage.setItem(UNFOLDED_KEY, JSON.stringify({ hr: true }));
    await userEvent.click(fold("bi"));
    expect(JSON.parse(window.localStorage.getItem(UNFOLDED_KEY)!)).toEqual(["bi"]);
  });
});

describe("the sidebar of an account limited to some departments: a department's panel", () => {
  const hr = { ...VIEWER, departments: ["hr"] };
  const theirs = { ...ORG, "GET /api/monitor/meta": { body: { ...ORG_META,
    departments: ORG_META.departments.filter((d) => d.id === "hr") } } };

  it("says whose panel it is, opens on its department's page, and shows nothing of the whole company", async () => {
    await renderMonitor("#people", theirs, hr);
    expect(document.querySelector(".brand small")).toHaveTextContent("HR panel");
    expect(document.querySelector(".brand .brand-logo")).not.toBeNull();             // City Pharm: its white logo on the green menu
    const page = nav().getByRole("link", { name: /HR/ });
    expect(page).toHaveAttribute("href", expect.stringMatching(/^#live\?dept=hr/));
    expect(page).toHaveAttribute("aria-current", "page");                    // #people is the whole company's: its page
    for (const name of ["Conversations", /People/, /Insights/, /Costs/]) expect(nav().queryByRole("link", { name })).toBeNull();
    expect(nav().queryByText("Needs attention")).toBeNull();
    expect(nav().queryByText("Departments")).toBeNull();
    expect(nav().queryByRole("button", { name: /Manage/ })).toBeNull();
    expect(nav().queryByRole("button", { name: /AI staff/ })).toBeNull();
    expect(screen.queryByRole("link", { name: "Back to Overview" })).toBeNull();
    expect(document.getElementById("active")?.textContent ?? "").not.toMatch(/Department/);   // no way out of theirs
    go("#costs");
    expect(page).toHaveAttribute("aria-current", "page");
    expect(document.getElementById("costs-page")).toBeNull();
  });

  it("keeps the owner's menu for everyone who sees every department", async () => {
    await renderMonitor("#live", ORG, VIEWER);
    expect(document.querySelector(".brand small")).toHaveTextContent("Control panel");
    expect(nav().getByRole("link", { name: "Conversations" })).toBeInTheDocument();
    expect(nav().getByText("Departments")).toBeInTheDocument();
  });
});
