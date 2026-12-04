import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { Me } from "../../../lib/api";
import { OWNER, renderMonitor, VIEWER } from "../../../test/monitor";
import type { Call, Routes } from "../../../test/server";
import { AZIZ, EMPTY, LOLA, PAGE, PAGE_UZ, PREVIEW, SARDOR } from "./fixtures";
import type { StaffPage } from "./types";

const page = () => document.getElementById("staff-page")!;
const byId = (id: string) => document.getElementById(id)!;
const list = () => document.getElementById("st-list");
const names = () => Array.from(list()?.querySelectorAll(".bu-name b") ?? []).map((b) => b.textContent);
const row = (id: number) => page().querySelector(`[data-staff-id="${id}"]`) as HTMLElement;
const chips = (id: number) => Array.from(row(id).querySelectorAll(".bu-chips .chip")).map((c) => [c.className, c.textContent]);
const buttons = (id: number) => within(row(id)).queryAllByRole("button").map((b) => b.textContent);
const dialog = () => screen.getByRole("dialog");
const posts = (calls: Call[], path: string) => calls.filter((c) => c.method === "POST" && c.path === path);
const nav = () => within(document.getElementById("nav")!);
const READER: Me = { ...VIEWER, id: 5, username: "reader", permissions: ["monitor.view", "staff.view"] };

/** The view open on #staff, its list (or its empty state) shown. */
async function open(routes: Routes = {}, body: StaffPage = PAGE, me: Me = OWNER) {
  const found = await renderMonitor("#staff", { "GET /api/staff": { body }, ...routes }, me);
  await waitFor(() => expect(page().querySelector("#st-list, .empty")).not.toBeNull());
  return found;
}

const answer = (message: string, next: StaffPage = PAGE, more: object = {}) => ({ body: { message, page: next, ...more } });

describe("the Staff view", () => {
  it("loads the list in the page's language: the people working here, their chips, and the counts on top", async () => {
    const { calls } = await open();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Staff");
    expect(document.title).toBe("Demo Burger — Staff");
    const load = calls.filter((c) => c.path === "/api/staff").at(-1)!;
    expect(load.url).toBe("/api/staff?lang=en");
    expect(load.headers["x-csrf-token"]).toBeUndefined();
    expect(names()).toEqual(["Aziz Karimov", "Lola Saidova", "Sardor Aliyev"]);       // the one who left: not by default
    expect(chips(AZIZ.id)).toEqual([["chip", "Chilonzor"], ["chip", "HR"], ["chip ok", "Telegram: Aziz (@aziz_k)"]]);
    expect(chips(LOLA.id)).toEqual([["chip", "Yunusobod"], ["chip", "Analytics"], ["chip appr", "Link sent, works until 2026-10-15"]]);
    expect(chips(SARDOR.id)).toEqual([["chip", "Telegram not bound"]]);
    expect(row(AZIZ.id).querySelector(".bu-meta")).toHaveTextContent("+998901234567 · since 2025-03-01 · 09:00–18:00 · off: Sat, Sun");
    expect(buttons(AZIZ.id)).toEqual(["Edit", "Unbind Telegram", "Mark as left"]);
    expect(buttons(LOLA.id)).toEqual(["Edit", "New link", "Mark as left"]);
    expect(buttons(SARDOR.id)).toEqual(["Edit", "Invite to Telegram", "Mark as left"]);
    expect(page().querySelector(".st-sum")).toHaveTextContent("3 working1 with Telegram1 left");
    const branchChips = within(page().querySelector(".st-tally")!).getAllByRole("button").map((b) => b.textContent);
    expect(branchChips).toEqual(["Chilonzor · 1", "Yunusobod · 1", "No branch · 1", "Analytics · 1", "HR · 1",
      "No department · 1"]);
    expect(page().querySelector(".st-demo")).toBeNull();                               // the agents read it for real
    const link = nav().getByRole("link", { name: /Staff/ });
    expect(link).toHaveAttribute("href", "#staff");
    expect(link).toHaveAttribute("aria-current", "page");
  });

  it("filters by branch, department, status and Telegram, and searches", async () => {
    await open();
    await userEvent.click(within(page().querySelector(".st-tally")!).getByRole("button", { name: "Chilonzor · 1" }));
    expect(names()).toEqual(["Aziz Karimov"]);
    await userEvent.click(within(page().querySelector(".st-tally")!).getByRole("button", { name: "Chilonzor · 1" }));
    expect(names()).toHaveLength(3);
    await userEvent.selectOptions(byId("st-f-status"), "left");
    expect(names()).toEqual(["Bobur Rahimov"]);
    expect(chips(4)).toEqual([["chip off", "Left 2026-09-30"], ["chip", "Chilonzor"]]);
    expect(buttons(4)).toEqual(["Edit", "Working again"]);
    await userEvent.selectOptions(byId("st-f-status"), "active");
    await userEvent.selectOptions(byId("st-f-telegram"), "unbound");
    expect(names()).toEqual(["Lola Saidova", "Sardor Aliyev"]);
    await userEvent.selectOptions(byId("st-f-dept"), "-");
    expect(names()).toEqual(["Sardor Aliyev"]);
    await userEvent.selectOptions(byId("st-f-dept"), "");
    await userEvent.selectOptions(byId("st-f-telegram"), "all");
    await userEvent.type(byId("st-q"), "93 555");
    expect(names()).toEqual(["Sardor Aliyev"]);
    await userEvent.type(byId("st-q"), "zzz");
    expect(page().querySelector(".empty")).toHaveTextContent("No one matches these filters.");
  });

  it("shows only the list to someone who may see but not change it", async () => {
    await open({}, PAGE, READER);
    expect(names()).toHaveLength(3);
    expect(buttons(AZIZ.id)).toEqual([]);
    expect(page().querySelector("[data-st='add'], [data-st='import'], [data-st='add-branch'], [data-st='edit-branch']")).toBeNull();
  });

  it("is not there for someone who may not see the staff list: no link, no load, Live instead", async () => {
    const { calls } = await renderMonitor("#staff", {}, VIEWER);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Questions and answers");
    expect(nav().queryByRole("link", { name: /Staff/ })).toBeNull();
    expect(calls.filter((c) => c.path === "/api/staff")).toHaveLength(0);
  });

  it("says when nobody is on the list yet, and when the agents still read demo staff", async () => {
    await open({}, { ...EMPTY, agents: "demo" });
    expect(page().querySelector(".empty")).toHaveTextContent("Nobody is on the list yet. Add people one by one, or import your Excel list.");
    expect(page().querySelector(".st-demo")).toHaveTextContent("The agents still read demo staff.");
    expect(within(page().querySelector(".st-demo")!).getByRole("link", { name: "Open Connections" })).toHaveAttribute("href", "#connections");
  });

  it("adds a person with their own hours: the change carries the CSRF value and the page comes back with it", async () => {
    const added = { ...PAGE, employees: [...PAGE.employees, { ...SARDOR, id: 9, full_name: "Malika Yusupova" }] };
    const { calls } = await open({ "POST /api/staff/add": answer("Malika Yusupova is on the staff list.", added) });
    await userEvent.click(within(page()).getByRole("button", { name: "Add a person" }));
    expect(within(dialog()).getByRole("heading")).toHaveTextContent("Add a person");
    await userEvent.type(byId("st-name"), "Malika Yusupova");
    await userEvent.type(byId("st-position"), "Kassir");
    await userEvent.selectOptions(byId("st-branch"), "chilonzor");
    expect(within(byId("st-branch")).queryByRole("option", { name: "Sergeli" })).toBeNull();     // closed: not offered
    await userEvent.selectOptions(byId("st-dept"), "hr");
    await userEvent.type(byId("st-phone"), "90 111 22 33");
    await userEvent.type(byId("st-from"), "08:00");
    await userEvent.type(byId("st-to"), "17:00");
    expect(dialog().querySelector("[data-hint='night']")).toBeNull();
    await userEvent.click(dialog().querySelector("[data-day='sun']")!);
    await userEvent.click(within(dialog()).getByRole("button", { name: "Add a person" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    const [sent] = posts(calls, "/api/staff/add");
    expect(sent.url).toBe("/api/staff/add?lang=en");
    expect(sent.headers["x-csrf-token"]).toBe("csrf-1");
    expect(sent.body).toEqual({ full_name: "Malika Yusupova", position: "Kassir", department: "hr", branch: "chilonzor",
      phone: "90 111 22 33", start_date: "", notes: "", schedule: { start: "08:00", end: "17:00", days_off: ["sun"] },
      language: "" });
    expect(await screen.findByText("Malika Yusupova is on the staff list.")).toBeInTheDocument();
    expect(names()).toContain("Malika Yusupova");
  });

  it("says hours that end before they start are a night shift ending the next morning", async () => {
    await open({});
    await userEvent.click(within(page()).getByRole("button", { name: "Add a person" }));
    await userEvent.type(byId("st-from"), "22:00");
    await userEvent.type(byId("st-to"), "06:00");
    expect(dialog().querySelector("[data-hint='night']")).toHaveTextContent("Ends the next morning: a night shift");
  });

  it("gives a person roles in the edit dialog, and shows them on their row", async () => {
    const roles = [{ id: "xodim", name: "Employee", features: ["attendance"] }, { id: "rahbar", name: "Manager", features: [] }];
    const withRoles: StaffPage = { ...PAGE, roles, employees: PAGE.employees.map((e) => (e.id === AZIZ.id ? { ...e, roles: ["xodim"] } : e)) };
    const after: StaffPage = { ...withRoles, employees: withRoles.employees.map((e) => (e.id === SARDOR.id ? { ...e, roles: ["rahbar"] } : e)) };
    const { calls } = await open({ "POST /api/staff/change": answer("Sardor Aliyev: saved.", after) }, withRoles);
    expect(chips(AZIZ.id)).toContainEqual(["chip ok", "Employee"]);
    await userEvent.click(within(row(SARDOR.id)).getByRole("button", { name: "Edit" }));
    const box = byId("st-roles");
    expect(within(box).getByRole("checkbox", { name: "Employee" })).not.toBeChecked();
    await userEvent.click(within(box).getByRole("checkbox", { name: "Manager" }));
    await userEvent.click(within(dialog()).getByRole("button", { name: "Done" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(posts(calls, "/api/staff/change")[0].body).toMatchObject({ id: SARDOR.id, roles: ["rahbar"] });
    expect(chips(SARDOR.id)).toContainEqual(["chip ok", "Manager"]);
  });

  it("sets the bot's language for a person in the edit dialog (empty: the company's)", async () => {
    const withLang: StaffPage = { ...PAGE, employees: PAGE.employees.map((e) => (e.id === AZIZ.id ? { ...e, language: "ru" as const } : e)) };
    const { calls } = await open({ "POST /api/staff/change": answer("Aziz Karimov: saved.", withLang) }, withLang);
    await userEvent.click(within(row(AZIZ.id)).getByRole("button", { name: "Edit" }));
    expect(byId("st-lang")).toHaveValue("ru");
    expect(within(byId("st-lang")).getAllByRole("option").map((o) => o.textContent)).toEqual(
      ["The company's", "O‘zbekcha", "Русский", "English"]);
    await userEvent.selectOptions(byId("st-lang"), "en");
    await userEvent.click(within(dialog()).getByRole("button", { name: "Done" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(posts(calls, "/api/staff/change")[0].body).toMatchObject({ id: AZIZ.id, language: "en" });
  });

  it("says where roles are made when the company has none, and sends none", async () => {
    const { calls } = await open({ "POST /api/staff/change": answer("Sardor Aliyev: saved.") });
    await userEvent.click(within(row(SARDOR.id)).getByRole("button", { name: "Edit" }));
    expect(byId("st-roles")).toHaveTextContent("The company has no roles yet");
    expect(within(byId("st-roles")).getByRole("link", { name: "Open Roles" })).toHaveAttribute("href", "#roles");
    await userEvent.click(within(dialog()).getByRole("button", { name: "Done" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(posts(calls, "/api/staff/change")[0].body).not.toHaveProperty("roles");
  });

  it("shows a change of hours ahead on the row and in the dialog, where it can be cancelled", async () => {
    const ten = { start: "10:00", end: "18:00", days_off: ["sun"] };
    const withNext: StaffPage = { ...PAGE, employees: PAGE.employees.map((e) => (e.id === AZIZ.id ? { ...e,
      hours_next: [{ from: "2026-10-20", schedule: ten, by: "web:admin" }],
      hours_before: [{ from: "2026-09-01", until: "2026-09-30", schedule: { start: "08:00", end: "17:00", days_off: [] }, by: "web:admin" },
        { from: null, until: "2026-08-31", schedule: null, by: "migration 0003" }] } : e)) };
    const cancelled = { ...AZIZ, hours_next: [] };
    const { calls } = await open({ "POST /api/staff/hours_cancel": answer("Aziz Karimov: the change of hours from 20.10.2026 is cancelled.",
      PAGE, { employee: cancelled }) }, withNext);
    expect(chips(AZIZ.id)).toContainEqual(["chip appr", "From 20.10: 10:00–18:00 · off: Sun"]);
    await userEvent.click(within(row(AZIZ.id)).getByRole("button", { name: "Edit" }));
    expect(byId("st-hours-from")).toHaveValue("2026-10-08");                          // today, on the company's clock
    expect(byId("st-hours-from")).toHaveAttribute("min", "2026-08-07");               // 62 days back at most
    expect(dialog().querySelector("[data-hint='today']")).toHaveTextContent("Earlier days keep the hours they were worked under");
    const next = dialog().querySelector("[data-hours='next']")!;
    expect(next).toHaveTextContent("UpcomingFrom 20.10: 10:00–18:00 · off: Sun");
    expect(Array.from(dialog().querySelectorAll("[data-hours='before'] li")).map((li) => li.textContent)).toEqual([
      "01.09–30.09: 08:00–17:00", "until 31.08: the company's hours"]);
    await userEvent.click(within(next as HTMLElement).getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(dialog().querySelector("[data-hours='next']")).toBeNull());
    expect(posts(calls, "/api/staff/hours_cancel")[0].body).toEqual({ id: AZIZ.id, from: "2026-10-20" });
    expect(await screen.findByText("Aziz Karimov: the change of hours from 20.10.2026 is cancelled.")).toBeInTheDocument();
  });

  it("sends the day new hours apply from, and says a past day recounts lateness", async () => {
    const { calls } = await open({ "POST /api/staff/change": answer("Aziz Karimov: saved.") });
    await userEvent.click(within(row(AZIZ.id)).getByRole("button", { name: "Edit" }));
    await userEvent.clear(byId("st-from"));
    await userEvent.type(byId("st-from"), "10:00");
    await userEvent.clear(byId("st-hours-from"));
    await userEvent.type(byId("st-hours-from"), "2026-10-12");
    expect(dialog().querySelector("[data-hint='ahead']")).toHaveTextContent("Until then their current hours stay");
    await userEvent.clear(byId("st-hours-from"));
    await userEvent.type(byId("st-hours-from"), "2026-10-01");
    expect(dialog().querySelector("[data-hint='recount']")).toHaveTextContent(
      "A past date: lateness from 01.10 will be recounted with these hours.");
    await userEvent.click(within(dialog()).getByRole("button", { name: "Done" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(posts(calls, "/api/staff/change")[0].body).toMatchObject({ id: AZIZ.id, hours_from: "2026-10-01",
      schedule: { start: "10:00", end: "18:00", days_off: ["sat", "sun"] } });
  });

  it("asks no day for a new person's hours: they are their first", async () => {
    await open({});
    await userEvent.click(within(page()).getByRole("button", { name: "Add a person" }));
    expect(document.getElementById("st-hours-from")).toBeNull();
  });

  it("shows the server's refusal in the dialog, which stays open", async () => {
    await open({ "POST /api/staff/change": { status: 409, body: { error: "Aziz Karimov is on the list already (same phone): change that entry instead.",
      code: "staff.duplicate" } } });
    await userEvent.click(within(row(SARDOR.id)).getByRole("button", { name: "Edit" }));
    expect(byId("st-name")).toHaveValue("Sardor Aliyev");
    await userEvent.click(within(dialog()).getByRole("button", { name: "Done" }));
    expect(await within(dialog()).findByRole("alert")).toHaveTextContent("Aziz Karimov is on the list already");
  });

  it("makes a person's one-time Telegram link and shows it once", async () => {
    const link = "https://t.me/demo_bot?start=emp_abcdefghijklmnopqrstuvwxyz012345";
    const invited = { ...PAGE, employees: PAGE.employees.map((e) => (e.id === SARDOR.id ? { ...e, invited: true,
      invite_expires: "2026-10-15T09:00:00+00:00" } : e)) };
    const { calls } = await open({ "POST /api/staff/invite": answer("A link for Sardor Aliyev, valid for 7 days.", invited,
      { link, days: 7 }) });
    await userEvent.click(within(row(SARDOR.id)).getByRole("button", { name: "Invite to Telegram" }));
    expect(await within(dialog()).findByRole("heading")).toHaveTextContent("Telegram link for Sardor Aliyev");
    expect(byId("st-link")).toHaveValue(link);
    expect(dialog()).toHaveTextContent("It works once, for 7 days, and is shown only now.");
    expect(posts(calls, "/api/staff/invite")[0].body).toEqual({ id: SARDOR.id });
    const write = vi.fn(async () => undefined);
    Object.defineProperty(navigator, "clipboard", { value: { writeText: write }, configurable: true });
    await userEvent.click(within(dialog()).getByRole("button", { name: "Copy" }));
    expect(write).toHaveBeenCalledWith(link);
    await userEvent.click(within(dialog()).getByRole("button", { name: "Done" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(chips(SARDOR.id)).toEqual([["chip appr", "Link sent, works until 2026-10-15"]]);
    expect(page().textContent).not.toContain("emp_abcdef");                          // never shown again
  });

  it("unbinds a Telegram account and marks someone as left, each after asking", async () => {
    const { calls } = await open({ "POST /api/staff/unbind": answer("Aziz Karimov's Telegram account is let go."),
      "POST /api/staff/leave": answer("Sardor Aliyev is marked as left.") });
    await userEvent.click(within(row(AZIZ.id)).getByRole("button", { name: "Unbind Telegram" }));
    expect(within(dialog()).getByRole("heading")).toHaveTextContent("Unbind Aziz Karimov's Telegram?");
    await userEvent.click(within(dialog()).getByRole("button", { name: "Unbind Telegram" }));
    await waitFor(() => expect(posts(calls, "/api/staff/unbind")).toHaveLength(1));
    expect(posts(calls, "/api/staff/unbind")[0].body).toEqual({ id: AZIZ.id });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    await userEvent.click(within(row(SARDOR.id)).getByRole("button", { name: "Mark as left" }));
    expect(byId("st-end")).toHaveValue("2026-10-08");                                 // today, on the company's clock
    await userEvent.clear(byId("st-end"));
    await userEvent.type(byId("st-end"), "2026-10-01");
    await userEvent.click(within(dialog()).getByRole("button", { name: "Mark as left" }));
    await waitFor(() => expect(posts(calls, "/api/staff/leave")).toHaveLength(1));
    expect(posts(calls, "/api/staff/leave")[0].body).toEqual({ id: SARDOR.id, end_date: "2026-10-01" });
  });

  it("lists the branches with their position and radius, and adds, edits and removes them", async () => {
    const { calls } = await open({ "POST /api/staff/branches/add": answer("Branch «Olmazor» added."),
      "POST /api/staff/branches/change": answer("Branch «Yunusobod» saved."),
      "POST /api/staff/branches/remove": answer("Branch «Sergeli» removed.") });
    const branches = byId("st-branches");
    const branch = (id: string) => branches.querySelector(`[data-branch-id="${id}"]`) as HTMLElement;
    const branchChips = (id: string) => Array.from(branch(id).querySelectorAll(".chip")).map((c) => c.textContent);
    expect(branchChips("chilonzor")).toEqual(["41.2995, 69.2401 · within 80 m", "1 working"]);
    expect(within(branch("chilonzor")).getByRole("link", { name: /Map/ })).toHaveAttribute("href",
      "https://www.google.com/maps?q=41.2995,69.2401");
    expect(branchChips("yunusobod")).toEqual(["No position yet", "1 working", "From company.yaml"]);
    expect(branchChips("sergeli")).toEqual(["Inactive", "41.22, 69.22 · within 50 m", "0 working"]);
    expect(within(branch("chilonzor")).queryByRole("button", { name: "Remove" })).toBeNull();   // people name it
    expect(within(branch("yunusobod")).queryByRole("button", { name: "Remove" })).toBeNull();   // a location
    await userEvent.click(within(page()).getByRole("button", { name: "Add a branch" }));
    await userEvent.type(byId("br-name"), "Olmazor");
    await userEvent.type(byId("br-position"), "https://yandex.uz/maps/?pt=69.21,41.35");
    await userEvent.clear(byId("br-radius"));
    await userEvent.type(byId("br-radius"), "120");
    await userEvent.click(within(dialog()).getByRole("button", { name: "Add a branch" }));
    await waitFor(() => expect(posts(calls, "/api/staff/branches/add")).toHaveLength(1));
    expect(posts(calls, "/api/staff/branches/add")[0].body).toEqual({ name: "Olmazor", address: "",
      position: "https://yandex.uz/maps/?pt=69.21,41.35", radius_m: "120", active: true });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    await userEvent.click(within(branch("yunusobod")).getByRole("button", { name: "Edit" }));
    expect(byId("br-position")).toHaveValue("");
    await userEvent.type(byId("br-position"), "41.36, 69.28");
    await userEvent.click(within(dialog()).getByRole("button", { name: "Done" }));
    await waitFor(() => expect(posts(calls, "/api/staff/branches/change")).toHaveLength(1));
    expect(posts(calls, "/api/staff/branches/change")[0].body).toMatchObject({ id: "yunusobod", position: "41.36, 69.28",
      radius_m: "50", active: true });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    await userEvent.click(within(branch("sergeli")).getByRole("button", { name: "Remove" }));
    await userEvent.click(within(dialog()).getByRole("button", { name: "Remove" }));
    await waitFor(() => expect(posts(calls, "/api/staff/branches/remove")).toHaveLength(1));
    expect(posts(calls, "/api/staff/branches/remove")[0].body).toEqual({ id: "sergeli" });
  });

  it("imports a file: the server reads it, the columns can be changed, and only then is it imported", async () => {
    const imported = { ...PAGE, counts: { ...PAGE.counts, active: 4 } };
    const { calls } = await open({
      "POST /api/staff/import/preview": (call) => {
        const asked = new URL(call.url, "http://x").searchParams.get("columns");
        return { body: asked ? { ...PREVIEW, columns: JSON.parse(asked), plan: { ...PREVIEW.plan!, update: 0, add: 2 } } : PREVIEW };
      },
      "POST /api/staff/import/apply": { body: { added: 2, updated: 0, same: 0, skipped: 1, skipped_rows: [], new_branches: ["Sergeli"],
        message: "Imported: 2 added, 0 updated, 1 skipped.", page: imported } },
    });
    await userEvent.click(within(page()).getByRole("button", { name: "Import from Excel" }));
    await userEvent.click(within(dialog()).getByRole("button", { name: "Import" }));
    expect(await within(dialog()).findByRole("alert")).toHaveTextContent("Choose the file first.");
    const file = new File(["xlsx"], "xodimlar.xlsx");
    await userEvent.upload(byId("st-file"), file);
    await waitFor(() => expect(dialog().querySelector(".st-plan")).not.toBeNull());
    const [first] = posts(calls, "/api/staff/import/preview");
    expect(first.url).toBe("/api/staff/import/preview?name=xodimlar.xlsx&lang=en");
    expect(first.body).toEqual({ file: "xodimlar.xlsx", size: 4 });
    expect(first.headers["x-csrf-token"]).toBe("csrf-1");
    expect(byId("st-col-full_name")).toHaveValue("F.I.Sh");
    expect(byId("st-col-department")).toHaveValue("");
    expect(within(byId("st-col-full_name")).queryByRole("option", { name: "Pasport raqami" })).toBeNull();   // never offered
    expect(dialog().querySelector(".st-personal")).toHaveTextContent("Never imported (personal data): Pasport raqami");
    expect(Array.from(dialog().querySelectorAll(".st-plan .chip")).map((c) => c.textContent))
      .toEqual(["1 to add", "1 to update", "0 already up to date", "1 skipped"]);
    expect(dialog().querySelector(".st-plan")).toHaveTextContent("New branches: Sergeli");
    expect(dialog().querySelector(".st-lines")).toHaveTextContent("row 5 : no name");
    await userEvent.selectOptions(byId("st-col-phone"), "");
    await waitFor(() => expect(posts(calls, "/api/staff/import/preview")).toHaveLength(2));
    const again = new URL(posts(calls, "/api/staff/import/preview")[1].url, "http://x").searchParams;
    expect([again.get("sheet"), again.get("header_row")]).toEqual(["Xodimlar", "2"]);
    expect(JSON.parse(again.get("columns")!)).toEqual({ full_name: "F.I.Sh", position: "Lavozim", branch: "Filial" });
    await waitFor(() => expect(dialog().querySelector("[data-plan='add']")).toHaveTextContent("2 to add"));
    await userEvent.click(within(dialog()).getByRole("button", { name: "Import" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    const [applied] = posts(calls, "/api/staff/import/apply");
    const p = new URL(applied.url, "http://x").searchParams;
    expect([p.get("name"), p.get("sheet"), p.get("header_row"), p.get("lang")]).toEqual(["xodimlar.xlsx", "Xodimlar", "2", "en"]);
    expect(JSON.parse(p.get("columns")!)).toEqual({ full_name: "F.I.Sh", position: "Lavozim", branch: "Filial" });
    expect(await screen.findByText("Imported: 2 added, 0 updated, 1 skipped.")).toBeInTheDocument();
    expect(page().querySelector(".st-sum")).toHaveTextContent("4 working");
  });

  it("speaks Uzbek and reads the list again in it", async () => {
    const { calls } = await open({ "GET /api/staff": (call) => ({ body: call.url.endsWith("lang=uz") ? PAGE_UZ : PAGE }) });
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    await waitFor(() => expect(chips(AZIZ.id)).toContainEqual(["chip", "Kadrlar"]));
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Xodimlar");
    expect(calls.filter((c) => c.path === "/api/staff").map((c) => c.url)).toEqual(["/api/staff?lang=en", "/api/staff?lang=uz"]);
    expect(buttons(SARDOR.id)).toEqual(["Tahrirlash", "Telegramga taklif", "Ketgan deb belgilash"]);
    expect(page().querySelector(".st-sum")).toHaveTextContent("3 ta ishlayapti");
  });
});
