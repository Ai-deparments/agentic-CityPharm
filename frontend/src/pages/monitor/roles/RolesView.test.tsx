import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { renderMonitor, VIEWER } from "../../../test/monitor";
import type { Call, Routes } from "../../../test/server";
import { EMPTY, PAGE, REKRUTER, XODIM } from "./fixtures";
import type { RolesPage } from "./types";

const page = () => document.getElementById("roles-page")!;
const row = (id: string) => page().querySelector(`[data-role-id="${id}"]`) as HTMLElement;
const chips = (id: string) => Array.from(row(id).querySelectorAll(".bu-chips .chip")).map((c) => c.textContent);
const dialog = () => screen.getByRole("dialog");
const nav = () => within(document.getElementById("nav")!);
const posts = (calls: Call[], action: string) => calls.filter((c) => c.method === "POST" && c.path === `/api/roles/${action}`);

async function open(routes: Routes = {}, body: RolesPage = PAGE) {
  const found = await renderMonitor("#roles", { "GET /api/roles": { body }, ...routes });
  await waitFor(() => expect(page().querySelector("#ro-list, .empty")).not.toBeNull());
  return found;
}

const answer = (message: string, next: RolesPage = PAGE) => ({ body: { message, page: next } });

describe("the Roles view", () => {
  it("lists the roles with what each gives and how many hold it", async () => {
    const { calls } = await open();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Roles");
    expect(calls.filter((c) => c.path === "/api/roles").at(-1)!.url).toBe("/api/roles?lang=en");
    expect(chips("xodim")).toEqual(["No AI agents", "Attendance"]);
    expect(chips("rekruter")).toEqual(["Recruiter · Lola", "Approves: HR", "Attendance", "gone_feature (not installed)"]);
    expect(chips("rahbar")).toEqual(["Asks every agent", "Approves: every department"]);
    expect(row("xodim").querySelector("[data-held]")).toHaveTextContent("12 people hold it");
    expect(row("rekruter").querySelector("[data-held]")).toHaveTextContent("1 person holds it");
    expect(row("rahbar").querySelector("[data-held]")).toHaveTextContent("Nobody holds it yet");
    expect(row("xodim").querySelector(".bu-name small")).toHaveTextContent("Xodim");
    expect(page().querySelector("#ro-starter")).toBeNull();
    expect(nav().getByRole("link", { name: /Roles/ })).toHaveAttribute("aria-current", "page");
  });

  it("offers the usual two roles while there are none, and adds them", async () => {
    const { calls } = await open({ "POST /api/roles/starter": answer("Added: Employee, Manager.") }, EMPTY);
    expect(page().querySelector("#ro-starter")).toHaveTextContent("Employee — No AI agents · Attendance");
    expect(page().querySelector("#ro-starter")).toHaveTextContent("Manager — Asks every agent · Approves: every department");
    await userEvent.click(within(page()).getByRole("button", { name: "Add these two" }));
    await waitFor(() => expect(row("xodim")).not.toBeNull());
    expect(posts(calls, "starter")[0].headers["x-csrf-token"]).toBe("csrf-1");
    expect(screen.getByRole("status")).toHaveTextContent("Added: Employee, Manager.");
  });

  it("makes a role: its names, the agents its holders may ask, approvals and features", async () => {
    const { calls } = await open({ "POST /api/roles/save": answer("Role «Cashier» is made.") });
    await userEvent.click(within(page()).getByRole("button", { name: "Make a role" }));
    const d = within(dialog());
    expect(d.getByRole("radio", { name: /None \(only the features below/ })).toBeChecked();
    await userEvent.type(d.getByLabelText("Name in Uzbek"), "Kassir");
    await userEvent.click(d.getByRole("radio", { name: "Only these" }));
    await userEvent.click(dialog().querySelector("[data-ask-dept='bi']")!);
    await userEvent.click(dialog().querySelector("[data-approve='bi']")!);
    await userEvent.click(dialog().querySelector("[data-approve='hr.recruiter']")!);     // one HR agent's approvals
    await userEvent.click(d.getByRole("checkbox", { name: "Attendance" }));
    await userEvent.click(d.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(posts(calls, "save")[0].body).toEqual({ name: { en: "Kassir", uz: "Kassir" }, can_ask: ["bi"],
      approver_for: ["bi", "hr.recruiter"], features: ["attendance"] });
  });

  it("changes a role starting from what it gives, and refuses one with nothing chosen under “Only these”", async () => {
    const { calls } = await open({ "POST /api/roles/save": answer("Role «Recruiter» is saved.") });
    await userEvent.click(within(row("rekruter")).getByRole("button", { name: "Edit" }));
    const d = within(dialog());
    expect(d.getByLabelText("Name in English")).toHaveValue("Recruiter");
    expect(d.getByRole("radio", { name: "Only these" })).toBeChecked();
    expect(dialog().querySelector("[data-ask-agent='hr.recruiter']")).toBeChecked();
    expect(dialog().querySelector("[data-approve='hr']")).toBeChecked();
    expect(d.getByRole("checkbox", { name: "gone_feature (not installed)" })).toBeChecked();
    await userEvent.click(dialog().querySelector("[data-ask-agent='hr.recruiter']")!);
    await userEvent.click(d.getByRole("button", { name: "Save" }));
    expect(await d.findByRole("alert")).toHaveTextContent("Choose at least one department or agent, or “None”.");
    expect(posts(calls, "save")).toHaveLength(0);
    await userEvent.click(dialog().querySelector("[data-ask-agent='hr.recruiter']")!);
    await userEvent.click(d.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(posts(calls, "save")[0].body).toEqual({ id: "rekruter", name: { en: "Recruiter", uz: "Rekruter" },
      can_ask: ["hr.recruiter"], approver_for: ["hr"], features: ["attendance", "gone_feature"] });
  });

  it("asks before removing a role, saying how many hold it", async () => {
    const next = { ...PAGE, roles: PAGE.roles.filter((r) => r.id !== XODIM.id) };
    const { calls } = await open({ "POST /api/roles/remove": answer("Role «Employee» is gone; 12 people held it.", next) });
    await userEvent.click(within(row("xodim")).getByRole("button", { name: "Remove" }));
    expect(dialog()).toHaveTextContent("12 people hold it: they lose what it gives at once.");
    await userEvent.click(within(dialog()).getByRole("button", { name: "Remove" }));
    await waitFor(() => expect(row("xodim")).toBeNull());
    expect(posts(calls, "remove")[0].body).toEqual({ id: "xodim" });
    expect(row(REKRUTER.id)).not.toBeNull();
  });

  it("is not there for someone who may not manage people: no link, no load, Live instead", async () => {
    const { calls } = await renderMonitor("#roles", {}, VIEWER);
    expect(document.getElementById("roles-page")).toBeNull();
    expect(nav().queryByRole("link", { name: /Roles/ })).toBeNull();
    expect(calls.some((c) => c.path === "/api/roles")).toBe(false);
  });

  it("speaks Uzbek and reads the page again in it", async () => {
    const { calls } = await open();
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    await waitFor(() => expect(within(page()).getByRole("button", { name: "Rol yaratish" })).toBeInTheDocument());
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Rollar");
    expect(chips("xodim")[0]).toBe("AI agentlarsiz");
    expect(row("xodim").querySelector(".bu-name small")).toHaveTextContent("Employee");     // the other language's name
    await waitFor(() => expect(calls.filter((c) => c.path === "/api/roles").map((c) => c.url))
      .toEqual(["/api/roles?lang=en", "/api/roles?lang=uz"]));
  });
});
