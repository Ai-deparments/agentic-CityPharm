/* A department's own pages in the sidebar (panels.ts, NavDepartments): here HR is given two of the platform's views as
   its panels, the way a company's build gives a sales department its dashboard. */
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { FakeEventSource } from "../../test/eventsource";
import { META, monitorServer, renderMonitor, VIEWER } from "../../test/monitor";
import { ORG } from "./fixtures";
import { MonitorPage } from "./MonitorPage";
import { PANELS_KEY } from "./NavDepartments";

vi.mock("./panels", () => ({ DEPARTMENT_PANELS: { hr: ["staff", "roles"] } }));

const depts = () => [...document.querySelectorAll<HTMLElement>('#nav [aria-labelledby="nav-departments-label"] .nav-dept')];
const dept = (id: string) => depts().find((d) => d.dataset.dept === id)!;
const panels = (id: string) => dept(id).querySelector<HTMLElement>(".nav-panels")!;
const fold = (id: string) => within(dept(id)).getByRole("button");

describe("a department's own pages", () => {
  it("unfold from its name, the arrow and the name one button; one opens, highlighted, its department stays unfolded and is remembered", async () => {
    await renderMonitor("#live", ORG);
    expect(within(dept("bi")).queryByRole("button")).toBeNull();          // no pages of its own: nothing to unfold
    expect(within(dept("bi")).getByRole("link")).toHaveAttribute("href", expect.stringMatching(/^#live\?dept=bi/));
    expect(panels("hr")).not.toBeVisible();
    expect(dept("hr").querySelector('.nav-dept-row > a')).toBeNull();      // its name never opens its conversations
    expect(fold("hr")).toHaveTextContent("HR");
    expect(fold("hr")).toHaveAttribute("title", "HR: its pages");
    expect(fold("hr").querySelector(".chev")).not.toBeNull();            // the arrow is inside the same button
    await userEvent.click(within(fold("hr")).getByText("HR"));           // the name itself unfolds
    expect(panels("hr")).toBeVisible();
    expect(fold("hr")).toHaveAttribute("aria-expanded", "true");
    expect(window.location.hash).toBe("#live");                         // and stays on the page shown
    const links = within(panels("hr")).getAllByRole("link");
    expect(links.map((a) => [a.textContent, a.getAttribute("href")])).toEqual([["Staff", "#staff"], ["Roles", "#roles"]]);
    await userEvent.click(links[0]);
    expect(window.location.hash).toBe("#staff");
    expect(links[0]).toHaveAttribute("aria-current", "page");
    expect(panels("hr")).toBeVisible();
    expect(JSON.parse(window.localStorage.getItem(PANELS_KEY)!)).toEqual(["hr"]);
  });

  it("unfold by themselves on one of them opened from an address, without remembering it", async () => {
    await renderMonitor("#roles", ORG);
    expect(panels("hr")).toBeVisible();
    expect(within(panels("hr")).getByRole("link", { name: "Roles" })).toHaveAttribute("aria-current", "page");
    expect(window.localStorage.getItem(PANELS_KEY)).toBeNull();
  });

  it("are all someone without the conversations sees of the departments, as far as their permissions open them", async () => {
    window.history.replaceState(null, "", "/#staff");             // no stream to wait for: they cannot read conversations
    FakeEventSource.install();
    monitorServer(ORG, { ...VIEWER, permissions: ["staff.view"] });
    render(<MonitorPage />);
    await screen.findByText(META.company);
    await waitFor(() => expect(depts()).toHaveLength(1));
    expect(dept("hr").querySelector(".nav-dept-row > a")).toBeNull();  // no department page: the name only unfolds
    expect(within(panels("hr")).getAllByRole("link").map((a) => a.textContent)).toEqual(["Staff"]);   // Roles: people.manage
    expect(document.getElementById("nav-ai-btn")).toBeNull();
  });
});

describe("a department's panel, for an account limited to it", () => {
  it("lists the department's own page first, then its pages, always shown, with no fold", async () => {
    const hr = { ...VIEWER, departments: ["hr"], permissions: ["monitor.view", "staff.view", "people.manage"] };
    await renderMonitor("#live", { ...ORG, "GET /api/monitor/meta": { body: { ...META,
      departments: META.departments.filter((d) => d.id === "hr") } } }, hr);
    const menu = within(document.getElementById("nav-panel")!);
    expect(menu.getAllByRole("link").map((a) => [(a.querySelector(".name") ?? a).textContent?.trim(),
      a.getAttribute("href")?.split("&")[0]]))
      .toEqual([["HR", "#live?dept=hr"], ["Staff", "#staff"], ["Roles", "#roles"]]);
    expect(menu.queryByRole("button")).toBeNull();
    await userEvent.click(menu.getByRole("link", { name: "Staff" }));
    expect(menu.getByRole("link", { name: "Staff" })).toHaveAttribute("aria-current", "page");
  });
});
