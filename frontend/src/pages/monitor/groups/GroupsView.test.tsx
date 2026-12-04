import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { StrictMode } from "react";
import { describe, expect, it, vi } from "vitest";
import { navigate } from "../../../lib/navigate";
import { FakeEventSource } from "../../../test/eventsource";
import { META, monitorServer, renderMonitor, VIEWER } from "../../../test/monitor";
import type { Call, Routes } from "../../../test/server";
import { MonitorPage } from "../MonitorPage";
import { AGAIN, BOARD, EMPTY_PAGE, group, KITCHEN, NEW_GROUP, OLD, PAGE, PAGE_ATTENDANCE, PAGE_UZ, SPAM } from "./fixtures";
import type { GroupsPage } from "./types";

const page = () => document.getElementById("groups-page")!;
const rows = () => within(page()).queryAllByRole("article");
const names = () => rows().map((r) => r.querySelector(".bu-name b")!.textContent);
const row = (name: string) => rows().find((r) => r.querySelector(".bu-name b")!.textContent === name)!;
const chips = (name: string) => Array.from(row(name).querySelectorAll(".bu-chips .chip")).map((c) => [c.className, c.textContent]);
const buttons = (name: string) => within(row(name)).queryAllByRole("button").map((b) => b.textContent);
const nav = () => within(document.getElementById("nav")!);
const manage = () => nav().getByRole("button", { name: /Manage/ });
const dialog = () => screen.getByRole("dialog");
const radios = () => within(dialog()).queryAllByRole("radio");
const radioNames = () => radios().map((r) => r.closest("label")!.textContent);
const loads = (calls: Call[]) => calls.filter((c) => c.method === "GET" && c.path === "/api/groups");
const posts = (calls: Call[], action: string) => calls.filter((c) => c.method === "POST" && c.path === `/api/groups/${action}`);

/** The view open on #groups, its list (or its empty state) shown. */
async function open(routes: Routes = {}, body: GroupsPage = PAGE) {
  const found = await renderMonitor("#groups", { "GET /api/groups": { body }, ...routes });
  await waitFor(() => expect(page().querySelector(".bu-list, .empty")).not.toBeNull());
  return found;
}

/** A change's answer: the server's sentence and the page after it. */
const answer = (message: string, next: GroupsPage = PAGE) => ({ body: { message, page: next } });

/** Holds every request to `path` until `release()` (the rest answer at once). */
function holdRequests(path: string) {
  const answered = globalThis.fetch;
  let release!: () => void;
  const gate = new Promise<void>((resolve) => { release = resolve; });
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    if (String(input).split("?")[0] === path) await gate;
    return answered(input, init);
  }));
  return () => act(async () => {
    release();
    await gate;
    await new Promise((resolve) => setTimeout(resolve, 30));
  });
}

function go(hash: string) {
  act(() => {
    window.location.hash = hash;
    window.dispatchEvent(new HashChangeEvent("hashchange"));
  });
}

describe("the Groups view", () => {
  it("loads the page in the page's language, the groups waiting for approval first", async () => {
    const { calls } = await open();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Telegram groups");
    expect(document.title).toBe("Demo Burger — Groups");
    const load = loads(calls).at(-1)!;
    expect(load.url).toBe("/api/groups?lang=en");
    expect(load.headers["x-csrf-token"]).toBeUndefined();                    // a read carries no CSRF value
    expect(screen.getByText(/Telegram groups the company's bots were added to/)).toHaveClass("page-lead");
    expect(page().querySelector(".hint-box.bu-tip")).toHaveTextContent(/Add the company's bot to it in Telegram/);
    expect(page().querySelector(".panel.bu-list")).not.toBeNull();
    expect(names()).toEqual(["HR jamoasi", "Group -1005", "Oshxona", "Rahbariyat", "Spam guruh", "Eski filial"]);
    expect(rows().map((r) => r.getAttribute("data-group-key")))
      .toEqual(["main:-1001", "hr:-1005", "main:-1002", "main:-1003", "main:-1004", "main:-1006"]);
    const link = nav().getByRole("link", { name: /Groups/ });
    expect(link).toHaveAttribute("href", "#groups");
    expect(link).toHaveAttribute("aria-current", "page");
    expect(within(link).getByText("2")).toHaveClass("count");
  });

  it("shows a waiting group's bot, who added it and when, and its buttons", async () => {
    await open();
    const r = row("HR jamoasi");
    expect(r).toHaveClass("bu-row");
    expect(Array.from(r.children).map((c) => c.className)).toEqual(["av", "bu-main", "row-actions"]);
    expect(within(r).getByText("HJ")).toHaveClass("av");
    expect(within(r).getByText("ID -1001")).toHaveClass("bu-id");
    expect(chips("HR jamoasi")).toEqual([["chip appr", "Waiting for approval"], ["chip", "Bot: Main bot"]]);
    expect(within(r).getByText("Added by Jasur Tursunov (@jasur_t) · 100, 5 min ago")).toHaveClass("bu-meta");
    expect(buttons("HR jamoasi")).toEqual(["Approve", "Block"]);
    expect(within(r).getByRole("button", { name: "Approve" })).toHaveClass("btn", "small", "primary");
    expect(within(r).getByRole("button", { name: "Approve" })).toHaveAttribute("data-gr", "approve");
    expect(within(r).getByRole("button", { name: "Block" })).toHaveClass("btn", "small");
    expect(chips("Group -1005")).toEqual([["chip appr", "Waiting for approval"], ["chip", "Bot: HR bot"]]);
    expect(row("Group -1005").querySelector(".bu-meta")).toBeNull();          // nobody known, no time
  });

  it("shows whom an approved group answers with, and offers Remove only for groups not linked in setup", async () => {
    await open();
    expect(chips("Oshxona")).toEqual([["chip ok", "Approved"], ["chip", "Bot: Main bot"],
      ["chip", "Answers: HR · Recruiter · Rauf"]]);
    expect(within(row("Oshxona")).getByText("Added by Dilnoza, 1 d ago")).toHaveClass("bu-meta");
    expect(buttons("Oshxona")).toEqual(["Change", "Block", "Remove"]);
    expect(within(row("Oshxona")).getByRole("button", { name: "Remove" })).toHaveClass("btn", "small", "danger");
    expect(chips("Rahbariyat")).toEqual([["chip ok", "Approved"], ["chip", "Linked in setup"], ["chip", "Bot: Main bot"],
      ["chip", "Answers: Leadership"]]);
    expect(buttons("Rahbariyat")).toEqual(["Change", "Block"]);
    expect(chips("Spam guruh")).toEqual([["chip off", "Blocked"], ["chip", "Bot: Main bot"]]);
    expect(within(row("Spam guruh")).getByText("Added 2 h ago")).toHaveClass("bu-meta");
    expect(buttons("Spam guruh")).toEqual(["Unblock", "Remove"]);
    expect(chips("Eski filial")).toEqual([["chip", "Bot removed"], ["chip", "Bot: Main bot"]]);   // its department: not shown
    expect(buttons("Eski filial")).toEqual(["Remove"]);
  });

  it("offers no Remove for blocked or left groups linked in setup, and names no bot when there is one", async () => {
    const setupBlocked = group("-2001", { title: "Kassa", status: "blocked", source: "setup" });
    const setupLeft = group("-2002", { title: "Ombor", status: "left", source: "setup" });
    await open({}, { ...PAGE, groups: [setupBlocked, setupLeft], fronts: [PAGE.fronts[0]] });
    expect(buttons("Kassa")).toEqual(["Unblock"]);
    expect(buttons("Ombor")).toEqual([]);
    expect(row("Ombor").querySelector(".row-actions")).toBeEmptyDOMElement();
    expect(chips("Kassa")).toEqual([["chip off", "Blocked"], ["chip", "Linked in setup"]]);
  });

  it("is not there for someone who may not manage people: no link, no load, Live instead", async () => {
    const { calls } = await renderMonitor("#groups", {}, VIEWER);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Questions and answers");
    expect(nav().queryByRole("link", { name: /Groups/ })).toBeNull();
    expect(document.getElementById("groups-page")).toBeNull();
    expect(loads(calls)).toHaveLength(0);
  });

  it("says when there are no groups yet", async () => {
    await open({}, EMPTY_PAGE);
    expect(within(page()).getByText(/No groups yet\. Add the company's bot to a Telegram group/)).toBeInTheDocument();
    expect(page().querySelector(".empty .art svg")).not.toBeNull();
    expect(page().querySelector(".bu-tip")).toBeNull();
    expect(page().querySelector(".bu-list")).toBeNull();
    expect(within(nav().getByRole("link", { name: /Groups/ })).getByText("", { selector: ".count" })).toBeEmptyDOMElement();
  });

  it("approves a group for a department its bot reaches, and the agent chosen in it", async () => {
    const approved = { ...NEW_GROUP, status: "approved" as const, department: "hr", department_name: "HR",
      agent: "hr.recruiter", agent_name: "Recruiter · Rauf" };
    const after = { ...PAGE, groups: [AGAIN, approved, KITCHEN, BOARD, SPAM, OLD],
      counts: { pending: 1, approved: 3, blocked: 1, left: 1 } };
    const { calls } = await open({ "POST /api/groups/approve": answer("HR jamoasi works with HR now.", after) });
    await userEvent.click(within(row("HR jamoasi")).getByRole("button", { name: "Approve" }));
    const d = within(dialog());
    expect(dialog()).toHaveClass("modal", "wide");
    expect(d.getByRole("heading", { level: 3 })).toHaveTextContent("Approve «HR jamoasi»");
    expect(d.getByText(/the owner included, can ask only this department there/)).toHaveClass("lead");
    expect(dialog().querySelector(".modal-error")).not.toBeVisible();
    expect(radioNames()).toEqual(["Leadership", "HR"]);                       // the bot's, in the company's order
    expect(radios().some((r) => r.matches(":checked"))).toBe(false);
    expect(d.queryByText("Who answers")).toBeNull();

    await userEvent.click(d.getByRole("button", { name: "Approve" }));       // nothing chosen: refused here
    expect(d.getByRole("alert")).toHaveTextContent("Choose a department.");
    expect(posts(calls, "approve")).toHaveLength(0);

    await userEvent.click(d.getByRole("radio", { name: "Leadership" }));
    expect(d.queryByText("Who answers")).toBeNull();                          // one agent: nothing to choose
    await userEvent.click(d.getByRole("radio", { name: "HR" }));
    expect(d.getByText("Who answers")).toBeInTheDocument();
    expect(radioNames()).toEqual(["Leadership", "HR", "The department's head (default)", "HR head · Hamza",
      "Recruiter · Rauf"]);
    expect(d.getByRole("radio", { name: "The department's head (default)" })).toBeChecked();
    await userEvent.click(d.getByRole("radio", { name: "Recruiter · Rauf" }));
    await userEvent.click(d.getByRole("radio", { name: "Leadership" }));    // another department: its head again
    await userEvent.click(d.getByRole("radio", { name: "HR" }));
    expect(d.getByRole("radio", { name: "The department's head (default)" })).toBeChecked();
    await userEvent.click(d.getByRole("radio", { name: "Recruiter · Rauf" }));
    await userEvent.click(d.getByRole("button", { name: "Approve" }));

    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(posts(calls, "approve")).toHaveLength(1);
    const sent = posts(calls, "approve")[0];
    expect(sent.url).toBe("/api/groups/approve?lang=en");
    expect(sent.headers["x-csrf-token"]).toBe("csrf-1");
    expect(sent.headers["content-type"]).toBe("application/json");
    expect(sent.body).toEqual({ chat: "-1001", front: "main", department: "hr", agent: "hr.recruiter" });
    expect(screen.getByRole("status")).toHaveTextContent("HR jamoasi works with HR now.");
    expect(names()).toEqual(["Group -1005", "HR jamoasi", "Oshxona", "Rahbariyat", "Spam guruh", "Eski filial"]);
    expect(chips("HR jamoasi")).toContainEqual(["chip ok", "Approved"]);
    expect(within(nav().getByRole("link", { name: /Groups/ })).getByText("1")).toHaveClass("count");
  });

  it("opens a group waiting again on its remembered department and agent, and sends its head when chosen", async () => {
    const { calls } = await open({ "POST /api/groups/approve": answer("Approved.") });
    await userEvent.click(within(row("Group -1005")).getByRole("button", { name: "Approve" }));
    const d = within(dialog());
    expect(d.getByRole("heading", { level: 3 })).toHaveTextContent("Approve «Group -1005»");
    expect(radioNames()).toEqual(["HR", "The department's head (default)", "HR head · Hamza", "Recruiter · Rauf"]);
    expect(d.getByRole("radio", { name: "HR" })).toBeChecked();
    expect(d.getByRole("radio", { name: "Recruiter · Rauf" })).toBeChecked();
    await userEvent.click(d.getByRole("radio", { name: "The department's head (default)" }));
    await userEvent.click(d.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(posts(calls, "approve")).toHaveLength(1));
    expect(posts(calls, "approve")[0].body).toEqual({ chat: "-1005", front: "hr", department: "hr", agent: null });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("changes an approved group, starting from its department and agent", async () => {
    const { calls } = await open({ "POST /api/groups/approve": answer("Oshxona: saved.") });
    await userEvent.click(within(row("Oshxona")).getByRole("button", { name: "Change" }));
    const d = within(dialog());
    expect(d.getByRole("heading", { level: 3 })).toHaveTextContent("Change «Oshxona»");
    expect(d.getByRole("radio", { name: "HR" })).toBeChecked();
    expect(d.getByRole("radio", { name: "Recruiter · Rauf" })).toBeChecked();
    await userEvent.click(d.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(posts(calls, "approve")[0].body).toEqual({ chat: "-1002", front: "main", department: "hr", agent: "hr.recruiter" });
    expect(screen.getByRole("status")).toHaveTextContent("Oshxona: saved.");

    await userEvent.click(within(row("Rahbariyat")).getByRole("button", { name: "Change" }));
    expect(within(dialog()).getByRole("radio", { name: "Leadership" })).toBeChecked();
    expect(within(dialog()).queryByText("Who answers")).toBeNull();
  });

  it("shows the server's refusal in the dialog, its button usable again, and changes nothing", async () => {
    const refusal = "The main bot cannot reach Analytics: choose one of its departments.";
    const { calls } = await open({ "POST /api/groups/approve": { status: 409,
      body: { error: refusal, code: "groups.department_unreachable" } } });
    await userEvent.click(within(row("HR jamoasi")).getByRole("button", { name: "Approve" }));
    const box = dialog();
    await userEvent.click(within(box).getByRole("radio", { name: "Leadership" }));
    box.scrollTop = 300;                                                       // scrolled down to the buttons
    await userEvent.click(within(box).getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(within(box).getByRole("alert")).toHaveTextContent(refusal));
    expect(box.scrollTop).toBe(0);                                             // the red box is at the top
    expect(within(box).getByRole("button", { name: "Approve" })).toBeEnabled();
    expect(within(box).getByRole("radio", { name: "Leadership" })).toBeChecked();
    expect(posts(calls, "approve")).toHaveLength(1);
    expect(screen.getByRole("status")).toBeEmptyDOMElement();
    expect(chips("HR jamoasi")[0]).toEqual(["chip appr", "Waiting for approval"]);
  });

  it("says when a group's bot reaches no department", async () => {
    const lost = group("-3001", { title: "Yo‘qolgan", front: "gone", front_label: "Old bot" });
    const { calls } = await open({}, { ...PAGE, groups: [lost] });
    await userEvent.click(within(row("Yo‘qolgan")).getByRole("button", { name: "Approve" }));
    expect(radios()).toEqual([]);
    expect(within(dialog()).getByText("This bot reaches no department, so the group cannot be approved."))
      .toBeInTheDocument();
    await userEvent.click(within(dialog()).getByRole("button", { name: "Approve" }));
    expect(within(dialog()).getByRole("alert")).toHaveTextContent("Choose a department.");
    expect(posts(calls, "approve")).toHaveLength(0);
  });

  it("asks before blocking a group, then blocks it", async () => {
    const blocked = { ...NEW_GROUP, status: "blocked" as const };
    const after = { ...PAGE, groups: [AGAIN, KITCHEN, BOARD, SPAM, blocked, OLD],
      counts: { pending: 1, approved: 2, blocked: 2, left: 1 } };
    const { calls } = await open({ "POST /api/groups/block": answer("Blocked: the bot left HR jamoasi.", after) });
    await userEvent.click(within(row("HR jamoasi")).getByRole("button", { name: "Block" }));
    const d = within(dialog());
    expect(dialog()).not.toHaveClass("wide");
    expect(d.getByRole("heading", { level: 3 })).toHaveTextContent("Block «HR jamoasi»?");
    expect(d.getByText(/The bot leaves the group and answers nothing there/)).toHaveClass("lead");
    expect(d.getByRole("button", { name: "Block" })).toHaveClass("btn", "danger");
    await userEvent.click(d.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(posts(calls, "block")).toHaveLength(0);

    await userEvent.click(within(row("HR jamoasi")).getByRole("button", { name: "Block" }));
    await userEvent.click(within(dialog()).getByRole("button", { name: "Block" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    const sent = posts(calls, "block")[0];
    expect(posts(calls, "block")).toHaveLength(1);
    expect(sent.url).toBe("/api/groups/block?lang=en");
    expect(sent.headers["x-csrf-token"]).toBe("csrf-1");
    expect(sent.body).toEqual({ chat: "-1001", front: "main" });
    expect(screen.getByRole("status")).toHaveTextContent("Blocked: the bot left HR jamoasi.");
    expect(buttons("HR jamoasi")).toEqual(["Unblock", "Remove"]);
    expect(within(nav().getByRole("link", { name: /Groups/ })).getByText("1")).toBeInTheDocument();
  });

  it("unblocks at once, the row's buttons waiting meanwhile", async () => {
    const after = { ...PAGE, groups: [NEW_GROUP, AGAIN, { ...SPAM, status: "pending" as const }, KITCHEN, BOARD, OLD],
      counts: { pending: 3, approved: 2, blocked: 0, left: 1 } };
    const { calls } = await open({ "POST /api/groups/unblock": answer("Spam guruh waits for approval again.", after) });
    const release = holdRequests("/api/groups/unblock");
    await userEvent.click(within(row("Spam guruh")).getByRole("button", { name: "Unblock" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(within(row("Spam guruh")).getByRole("button", { name: "Unblock" })).toBeDisabled();
    expect(within(row("Spam guruh")).getByRole("button", { name: "Remove" })).toBeDisabled();
    expect(within(row("Eski filial")).getByRole("button", { name: "Remove" })).toBeEnabled();   // only that row waits
    await userEvent.click(within(row("Spam guruh")).getByRole("button", { name: "Unblock" }));  // no second request
    await release();
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Spam guruh waits for approval again."));
    expect(posts(calls, "unblock")).toHaveLength(1);
    const sent = posts(calls, "unblock")[0];
    expect(sent.url).toBe("/api/groups/unblock?lang=en");
    expect(sent.headers["x-csrf-token"]).toBe("csrf-1");
    expect(sent.body).toEqual({ chat: "-1004", front: "main" });
    expect(chips("Spam guruh")[0]).toEqual(["chip appr", "Waiting for approval"]);
    expect(within(nav().getByRole("link", { name: /Groups/ })).getByText("3")).toBeInTheDocument();
  });

  it("switches an installed package's feature on or off in an approved group, at once", async () => {
    const after = { ...PAGE_ATTENDANCE,
      groups: PAGE_ATTENDANCE.groups.map((g) => (g.chat === KITCHEN.chat ? { ...g, features: { attendance: false } } : g)) };
    const { calls } = await open({ "POST /api/groups/feature": answer("Attendance is off in «Oshxona».", after) },
      PAGE_ATTENDANCE);
    expect(buttons("Oshxona")).toEqual(["Turn off: Attendance", "Change", "Block", "Remove"]);
    expect(buttons("Rahbariyat")).toEqual(["Turn on: Attendance", "Change", "Block"]);
    expect(buttons("HR jamoasi")).toEqual(["Approve", "Block"]);                    // waiting: nothing to switch yet
    expect(chips("Oshxona")).toContainEqual(["chip ok", "Attendance: on"]);
    const off = within(row("Oshxona")).getByRole("button", { name: "Turn off: Attendance" });
    expect(off).toHaveAttribute("aria-pressed", "true");
    expect(off).toHaveAttribute("data-gr", "feature");
    await userEvent.click(off);
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Attendance is off in «Oshxona»."));
    expect(posts(calls, "feature")).toHaveLength(1);
    const sent = posts(calls, "feature")[0];
    expect(sent.url).toBe("/api/groups/feature?lang=en");
    expect(sent.headers["x-csrf-token"]).toBe("csrf-1");
    expect(sent.body).toEqual({ chat: "-1002", front: "main", feature: "attendance", on: false });
    expect(buttons("Oshxona")).toEqual(["Turn on: Attendance", "Change", "Block", "Remove"]);
    expect(chips("Oshxona").map((c) => c[1])).not.toContain("Attendance: on");
  });

  it("shows no feature buttons while no installed package offers one", async () => {
    await open();
    expect(document.querySelector("[data-gr=feature]")).toBeNull();
  });

  it("says why an unblock was refused, in the toast", async () => {
    await open({ "POST /api/groups/unblock": { status: 404, body: { error: "This group is not in the list any more.",
      code: "groups.missing" } } });
    await userEvent.click(within(row("Spam guruh")).getByRole("button", { name: "Unblock" }));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("This group is not in the list any more."));
    expect(within(row("Spam guruh")).getByRole("button", { name: "Unblock" })).toBeEnabled();
  });

  it("asks before removing a group from the list, then removes it", async () => {
    const after = { ...PAGE, groups: PAGE.groups.slice(0, 5), counts: { pending: 2, approved: 2, blocked: 1, left: 0 } };
    const { calls } = await open({ "POST /api/groups/remove": answer("Eski filial was removed from the list.", after) });
    await userEvent.click(within(row("Eski filial")).getByRole("button", { name: "Remove" }));
    const d = within(dialog());
    expect(d.getByRole("heading", { level: 3 })).toHaveTextContent("Remove «Eski filial» from the list?");
    expect(d.getByText(/The company forgets this group/)).toHaveClass("lead");
    expect(d.getByRole("button", { name: "Remove" })).toHaveClass("btn", "danger");
    await userEvent.click(d.getByRole("button", { name: "Remove" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(posts(calls, "remove")).toHaveLength(1);
    expect(posts(calls, "remove")[0].url).toBe("/api/groups/remove?lang=en");
    expect(posts(calls, "remove")[0].headers["x-csrf-token"]).toBe("csrf-1");
    expect(posts(calls, "remove")[0].body).toEqual({ chat: "-1006", front: "main" });
    expect(screen.getByRole("status")).toHaveTextContent("Eski filial was removed from the list.");
    expect(names()).not.toContain("Eski filial");
  });

  it("shows why a removal was refused in its dialog", async () => {
    const refusal = "This group was linked in setup: it stays.";
    await open({ "POST /api/groups/remove": { status: 409, body: { error: refusal, code: "groups.setup" } } });
    await userEvent.click(within(row("Oshxona")).getByRole("button", { name: "Remove" }));
    await userEvent.click(within(dialog()).getByRole("button", { name: "Remove" }));
    await waitFor(() => expect(within(dialog()).getByRole("alert")).toHaveTextContent(refusal));
    expect(within(dialog()).getByRole("button", { name: "Remove" })).toBeEnabled();
    expect(names()).toContain("Oshxona");
  });

  it("shows the Uzbek words, and loads the server's names in Uzbek", async () => {
    const { calls } = await open({ "GET /api/groups": (call) => ({ body: call.url.includes("lang=uz") ? PAGE_UZ : PAGE }) });
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Telegram guruhlar");
    expect(screen.getByText(/Kompaniya botlari qo‘shilgan Telegram guruhlar/)).toHaveClass("page-lead");
    expect(nav().getByRole("link", { name: /Guruhlar/ })).toBeInTheDocument();
    await waitFor(() => expect(loads(calls).at(-1)!.url).toBe("/api/groups?lang=uz"));
    await waitFor(() => expect(chips("Oshxona")).toContainEqual(["chip", "Javob beradi: Kadrlar · Recruiter · Rauf"]));
    expect(chips("HR jamoasi")).toEqual([["chip appr", "Tasdiq kutilmoqda"], ["chip", "Bot: Main bot"]]);
    expect(names()).toContain("Guruh -1005");
    expect(buttons("HR jamoasi")).toEqual(["Tasdiqlash", "Bloklash"]);
    expect(buttons("Spam guruh")).toEqual(["Blokdan chiqarish", "O‘chirish"]);
    expect(chips("Rahbariyat")).toContainEqual(["chip", "Sozlashda ulangan"]);
    await userEvent.click(within(row("HR jamoasi")).getByRole("button", { name: "Tasdiqlash" }));
    expect(radioNames()).toEqual(["Rahbariyat", "Kadrlar"]);
    expect(within(dialog()).getByRole("heading", { level: 3 })).toHaveTextContent("«HR jamoasi» ni tasdiqlash");
  });

  it("loads again each time it is opened", async () => {
    const { calls } = await open();
    const before = loads(calls).length;
    go("#botusers");
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Bot users");
    go("#groups");
    await waitFor(() => expect(loads(calls).length).toBe(before + 1));
    expect(names()).toHaveLength(6);
  });

  it("shows the server's problem on this view only, the loading panel staying", async () => {
    const down = "The company's database is not reachable, so the groups cannot be shown.";
    await renderMonitor("#groups", { "GET /api/groups": { status: 503, body: { error: down, code: "groups.no_db" } } });
    const banner = await screen.findByRole("alert");
    expect(banner).toHaveTextContent(down);
    expect(page().querySelector(".panel .sk.l1")).not.toBeNull();
    expect(page().querySelector(".bu-list")).toBeNull();
    go("#live");
    expect(screen.queryByRole("alert")).toBeNull();
  });
});

describe("the nav's Groups link", () => {
  it("shows the groups waiting for approval, and the Manage dot, from any view", async () => {
    await renderMonitor("#live", { "GET /api/groups": { body: PAGE } });
    await waitFor(() => expect(manage().querySelector(".attn")).not.toBeNull());
    expect(manage()).toHaveAccessibleName("Manage Something here needs attention");
    await userEvent.click(manage());
    const names = within(document.getElementById("nav-manage")!).getAllByRole("link").map((a) => a.getAttribute("href"));
    expect(names.slice(0, 4)).toEqual(["#home", "#people", "#botusers", "#groups"]);   // City Pharm: the business page leads Manage
    expect(within(nav().getByRole("link", { name: /Groups/ })).getByText("2")).toHaveClass("count");
  });

  it("has no dot when no group waits", async () => {
    await renderMonitor("#live", { "GET /api/groups": { body: { ...PAGE, groups: [KITCHEN], counts: { pending: 0,
      approved: 1, blocked: 0, left: 0 } } } });
    await userEvent.click(manage());
    expect(nav().getByRole("link", { name: "Groups" })).toBeInTheDocument();
    expect(manage().querySelector(".attn")).toBeNull();
  });
});

describe("the Groups view under StrictMode", () => {
  // Under StrictMode every component mounts twice: a dialog's refusal must still show, with its button usable again.
  it("loads, and shows a dialog's refusal in its red box", async () => {
    window.history.replaceState(null, "", "/#groups");
    FakeEventSource.install();
    vi.spyOn(navigate, "to").mockImplementation(() => {});
    const refusal = "This group is not in the list any more.";
    monitorServer({ "GET /api/groups": { body: PAGE },
      "POST /api/groups/block": { status: 404, body: { error: refusal, code: "groups.missing" } } });
    render(<StrictMode><MonitorPage /></StrictMode>);
    await screen.findByText(META.company);
    await waitFor(() => expect(names()).toHaveLength(6));
    await userEvent.click(within(row("HR jamoasi")).getByRole("button", { name: "Block" }));
    await userEvent.click(within(dialog()).getByRole("button", { name: "Block" }));
    await waitFor(() => expect(within(dialog()).getByRole("alert")).toHaveTextContent(refusal));
    expect(within(dialog()).getByRole("button", { name: "Block" })).toBeEnabled();
  });
});
