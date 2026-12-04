import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { renderMonitor, VIEWER } from "../../../test/monitor";
import type { Call, Routes } from "../../../test/server";
import { contact, EMPTY_PAGE, HIDDEN, member, OWNER_ROW, PAGE, PAGE_UZ, WAITING } from "./fixtures";
import type { BotUsersPage } from "./types";

const page = () => document.getElementById("botusers-page")!;
const rows = () => within(page()).queryAllByRole("article");
const names = () => rows().map((r) => r.querySelector(".bu-name b")!.textContent);
const row = (name: string) => rows().find((r) => r.querySelector(".bu-name b")!.textContent === name)!;
const nav = () => within(document.getElementById("nav")!);
const tabButton = (name: RegExp) => within(page()).getByRole("button", { name });
const searchBox = () => screen.getByRole("searchbox", { name: "Search by @username, name or Telegram ID" });
const dialog = () => screen.getByRole("dialog");
const loads = (calls: Call[]) => calls.filter((c) => c.method === "GET" && c.path === "/api/people");
const posts = (calls: Call[], action: string) => calls.filter((c) => c.method === "POST" && c.path === `/api/people/${action}`);

/** The view open on #botusers, its list shown. */
async function open(routes: Routes = {}, body: BotUsersPage = PAGE) {
  const found = await renderMonitor("#botusers", { "GET /api/people": { body }, ...routes });
  await waitFor(() => expect(page().querySelector("#bu-tabs")).not.toBeNull());
  return found;
}

/** Another address (a nav link, Back). */
function go(hash: string) {
  act(() => {
    window.location.hash = hash;
    window.dispatchEvent(new HashChangeEvent("hashchange"));
  });
}

/** A change's answer: the server's sentence and the page after it. */
const answer = (message: string, next: BotUsersPage = PAGE) => ({ body: { message, page: next } });

/** Holds every request to `path` until `release()` (the rest answer at once); `release` returns once the held
 *  answers have been read by the page. */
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

afterEach(() => {
  vi.useRealTimers();
});

/** The "Whom they may ask" picker of the open dialog (the approvals picker lists the same agents). */
const askSet = () => screen.getByRole("group", { name: "Whom they may ask" });
const approveSet = () => screen.getByRole("group", { name: "Decides approvals for these departments or agents" });

describe("the Bot users view", () => {
  it("loads the page in the page's language and opens on Waiting when anyone waits", async () => {
    const { calls } = await open();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Bot users");
    const load = loads(calls).at(-1)!;
    expect(load.url).toBe("/api/people?lang=en");
    expect(load.headers["x-csrf-token"]).toBeUndefined();                    // a read carries no CSRF value
    expect(screen.getByText(/Everyone who has written to the company's bots/)).toHaveClass("page-lead");
    expect(tabButton(/Waiting/)).toHaveTextContent("Waiting 3");
    expect(tabButton(/Waiting/)).toHaveClass("on");
    expect(tabButton(/Waiting/)).toHaveAttribute("aria-pressed", "true");
    expect(tabButton(/With access/)).toHaveTextContent("With access 3");
    expect(tabButton(/With access/)).not.toHaveClass("on");
    expect(tabButton(/Hidden/)).toHaveTextContent("Hidden 1");
    expect(within(nav().getByRole("link", { name: /Bot users/ })).getByText("3")).toHaveClass("count");
    expect(page().querySelector(".hint-box.bu-tip")).toHaveTextContent(/Adding someone\? Ask them to press Start/);
    expect(page().querySelector(".bu-tip svg")).toHaveClass("i", "sm");
    expect(page().querySelector(".panel.bu-list")).not.toBeNull();
    expect(names()).toEqual(["Aziz Karimov", "Aziz K", "@nodir"]);
  });

  it("is not there for someone who may not manage people: no link, no load, Live instead", async () => {
    const { calls } = await renderMonitor("#botusers", {}, VIEWER);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Questions and answers");
    expect(nav().queryByRole("link", { name: /Bot users/ })).toBeNull();
    expect(document.getElementById("botusers-page")).toBeNull();
    expect(loads(calls)).toHaveLength(0);
  });

  it("shows each waiting account's Telegram identity, how it wrote, and its buttons", async () => {
    await open();
    const aziz = within(row("Aziz Karimov"));
    expect(aziz.getByText("@aziz_karimov")).toHaveClass("bu-handle");
    expect(aziz.getByText("ID 502")).toHaveClass("bu-id");
    expect(aziz.getByText("Same name as someone else: check the @username")).toHaveClass("mini", "err");
    expect(aziz.getByText("wrote 3 times · last 5 min ago · via Main bot")).toHaveClass("bu-meta");
    expect(aziz.getByText("AK")).toHaveClass("av");
    expect(aziz.getByRole("button", { name: "Give access" })).toHaveClass("btn", "small", "primary");
    expect(aziz.getByRole("button", { name: "Give access" }).querySelector("svg")).toHaveClass("i", "sm");
    expect(aziz.getByRole("button", { name: "Hide" })).toHaveClass("btn", "small");
    expect(within(row("Aziz K")).getByText("wrote once · last 2 h ago · via HR bot")).toBeInTheDocument();
    expect(within(row("Aziz K")).queryByText(/Same name/)).toBeNull();
    const nodir = within(row("@nodir"));
    expect(nodir.getByText("wrote 1,234 times · last 3 d ago · via Main bot")).toBeInTheDocument();
    expect(row("@nodir")).toHaveAttribute("data-bu-key", "503");
    expect(row("@nodir")).toHaveClass("bu-row");
    expect(Array.from(row("@nodir").children).map((c) => c.className)).toEqual(["av", "bu-main", "row-actions"]);
  });

  it("opens on With access when nobody waits, and shows whom each member may ask", async () => {
    await open({}, { ...PAGE, waiting: [], counts: { ...PAGE.counts, waiting: 0 } });
    expect(tabButton(/With access/)).toHaveClass("on");
    expect(page().querySelector(".bu-tip")).toBeNull();
    expect(names()).toEqual(["Jasur", "Dilnoza", "Malika"]);

    const owner = within(row("Jasur"));
    expect(owner.getByText("Jasur Tursunov")).toBeInTheDocument();           // the Telegram name beside the company's
    expect(owner.getByText("Owner · everything")).toHaveClass("chip", "owner");
    expect(owner.getByText("@jasur_t")).toBeInTheDocument();
    expect(owner.getByText("wrote 12 times · last 3 h ago · via Main bot")).toBeInTheDocument();
    expect(owner.getAllByRole("button").map((b) => b.textContent)).toEqual(["Auto-approve"]);   // their one setting

    const dilnoza = within(row("Dilnoza"));
    expect(dilnoza.getByText("Accountant · Dilya")).toBeInTheDocument();
    expect(dilnoza.getByText("no @username")).toHaveClass("bu-handle", "none");
    expect(dilnoza.getByText("ID 200")).toBeInTheDocument();
    expect(row("Dilnoza").querySelector(".bu-meta")).toBeNull();               // never wrote
    const chips = Array.from(row("Dilnoza").querySelectorAll(".bu-chips .chip")).map((c) => [c.className, c.textContent]);
    expect(chips).toEqual([
      ["chip", "Analytics"], ["chip", "Recruiter · Lola"], ["chip", "not installed: legal"],
      ["chip appr", "Approves: Analytics, gone"], ["chip", "Bots: HR bot"],
    ]);
    expect(dilnoza.getByRole("button", { name: "Change" })).toHaveClass("btn", "small");
    expect(dilnoza.getByRole("button", { name: "Remove access" })).toHaveClass("btn", "small", "danger");

    const malika = within(row("Malika"));
    expect(malika.getByText("no Telegram account")).toHaveClass("bu-handle", "none");
    expect(malika.queryByText(/^ID/)).toBeNull();
    expect(malika.getByText("Everyone (not set yet)")).toHaveClass("chip");
  });

  it("shows the Bots chip for the owner too, and an empty one for an empty list, as the old page did", async () => {
    const owner = { ...OWNER_ROW, fronts: ["hr"] };
    const none = member("Bekzod", { fronts: [] });
    await open({}, { ...PAGE, waiting: [], members: [owner, none], counts: { waiting: 0, members: 2, hidden: 1 } });
    const chips = (name: string) => Array.from(row(name).querySelectorAll(".bu-chips .chip")).map((c) => c.textContent);
    expect(chips("Jasur")).toEqual(["Owner · everything", "Bots: HR bot"]);
    expect(chips("Bekzod")).toEqual(["Everyone", "Bots: "]);
  });

  it("acts on the row clicked when two members share a key (no Telegram ID, the same name)", async () => {
    const errors = vi.spyOn(console, "error");
    const twins = [OWNER_ROW, member("Aziz", { role: "Cook" }), member("Aziz", { role: "Cashier" })];
    const { calls } = await open({ "POST /api/people/change": answer("Aziz: saved.") },
      { ...PAGE, waiting: [], members: twins, counts: { waiting: 0, members: 3, hidden: 1 } });
    const both = rows().filter((r) => r.querySelector(".bu-name b")!.textContent === "Aziz");
    expect(both.map((r) => r.getAttribute("data-bu-key"))).toEqual(["Aziz", "Aziz"]);
    expect(both.map((r) => r.querySelector(".bu-name small")!.textContent)).toEqual(["Cook", "Cashier"]);
    await userEvent.click(within(both[1]).getByRole("button", { name: "Change" }));
    expect(within(dialog()).getByLabelText("Role (optional)")).toHaveValue("Cashier");
    await userEvent.click(within(dialog()).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(posts(calls, "change")).toHaveLength(1));
    expect(posts(calls, "change")[0].body).toMatchObject({ key: "Aziz", role: "Cashier" });    // which one is the server's matter
    expect(errors.mock.calls.filter((c) => c.some((a) => String(a).includes("same key")))).toEqual([]);
  });

  it("shows who hid an account and when, and puts it back on Waiting", async () => {
    const back = { ...PAGE, waiting: [...WAITING, HIDDEN[0]], hidden: [], counts: { waiting: 4, members: 3, hidden: 0 } };
    const { calls } = await open({ "POST /api/people/show": answer("Back on the waiting list.", back) });
    await userEvent.click(tabButton(/Hidden/));
    expect(page().querySelector(".bu-tip")).toBeNull();
    const spam = within(row("Spam Bot"));
    expect(spam.getByText("hidden by owner, 1 d ago")).toHaveClass("bu-meta");
    await userEvent.click(spam.getByRole("button", { name: "Show again" }));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Back on the waiting list."));
    const sent = posts(calls, "show")[0];
    expect(sent.url).toBe("/api/people/show?lang=en");
    expect(sent.body).toEqual({ telegram_id: 601 });
    expect(sent.headers["x-csrf-token"]).toBe("csrf-1");
    expect(sent.headers["content-type"]).toBe("application/json");
    expect(tabButton(/Hidden/)).toHaveClass("on");                              // the tab stays
    expect(within(page()).getByText("Nobody is hidden.")).toBeInTheDocument();
    expect(tabButton(/Waiting/)).toHaveTextContent("Waiting 4");
    expect(within(nav().getByRole("link", { name: /Bot users/ })).getByText("4")).toBeInTheDocument();
  });

  it("puts a dash for who hid an account when nobody is known", async () => {
    const hidden = [...HIDDEN, contact(602, { tg_name: "Old Spam", hidden_at: "2026-10-08T08:00:00+00:00", hidden_by: null })];
    await open({}, { ...PAGE, hidden, counts: { ...PAGE.counts, hidden: 2 } });
    await userEvent.click(tabButton(/Hidden/));
    expect(within(row("Old Spam")).getByText("hidden by —, 1 h ago")).toHaveClass("bu-meta");
  });

  it("says when a tab is empty, and the waiting tip stays", async () => {
    await open({}, EMPTY_PAGE);
    expect(tabButton(/With access/)).toHaveClass("on");
    expect(within(page()).getByText("Nobody has access yet.")).toBeInTheDocument();
    expect(page().querySelector(".empty .art svg")).not.toBeNull();
    await userEvent.click(tabButton(/Waiting/));
    expect(within(page()).getByText(/Nobody is waiting\. When someone presses Start/)).toBeInTheDocument();
    expect(page().querySelector(".bu-tip")).not.toBeNull();
    expect(tabButton(/Waiting/)).toHaveTextContent("Waiting 0");
    expect(within(nav().getByRole("link", { name: /Bot users/ })).getByText("", { selector: ".count" })).toBeEmptyDOMElement();
    await userEvent.type(searchBox(), "@");
    expect(within(page()).getByText("No one matches “@”.")).toBeInTheDocument();
  });

  it("searches by @username, name or ID, the exact @username or ID first, on every tab", async () => {
    await open();
    await userEvent.type(searchBox(), "@aziz");
    expect(names()).toEqual(["Aziz K", "Aziz Karimov"]);                  // @Aziz is exactly Aziz K's username
    await userEvent.clear(searchBox());
    await userEvent.type(searchBox(), "nodir");
    expect(names()).toEqual(["@nodir"]);
    await userEvent.clear(searchBox());
    await userEvent.type(searchBox(), " 501 ");
    expect(names()).toEqual(["Aziz K"]);
    expect(tabButton(/Waiting/)).toHaveTextContent("Waiting 3");             // the counts are the server's
    await userEvent.click(tabButton(/With access/));
    expect(tabButton(/With access/)).toHaveFocus();                          // the tab pressed keeps the focus
    expect(tabButton(/With access/)).toHaveAttribute("aria-pressed", "true");
    expect(tabButton(/Waiting/)).toHaveAttribute("aria-pressed", "false");
    expect(within(page()).getByText("No one matches “501”.")).toBeInTheDocument();
    expect(page().querySelector(".empty .art")).toBeNull();
    await userEvent.clear(searchBox());
    await userEvent.type(searchBox(), "ACCOUNTANT");
    expect(names()).toEqual(["Dilnoza"]);
    expect(searchBox()).toHaveFocus();
  });

  it("keeps the tab and the search, and loads again, each time the view is opened", async () => {
    const { calls } = await open();
    await userEvent.click(tabButton(/With access/));
    await userEvent.type(searchBox(), "dil");
    const before = loads(calls).length;
    go("#people");
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("People");
    go("#botusers");
    await waitFor(() => expect(loads(calls).length).toBe(before + 1));
    expect(tabButton(/With access/)).toHaveClass("on");
    expect(searchBox()).toHaveValue("dil");
    expect(names()).toEqual(["Dilnoza"]);
  });

  it("keeps how long ago someone wrote true while the view is open", async () => {
    await renderMonitor("#live", { "GET /api/people": { body: PAGE } });
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval", "Date"], shouldAdvanceTime: true });
    go("#botusers");
    await waitFor(() => expect(names()).toEqual(["Aziz Karimov", "Aziz K", "@nodir"]));
    expect(row("Aziz Karimov").querySelector(".bu-meta")).toHaveTextContent("wrote 3 times · last 5 min ago · via Main bot");
    act(() => { vi.advanceTimersByTime(60000); });
    expect(row("Aziz Karimov").querySelector(".bu-meta")).toHaveTextContent("wrote 3 times · last 6 min ago · via Main bot");
  });

  it("gives a waiting account access to chosen departments and agents, some bots and approvals", async () => {
    const after = { ...PAGE, waiting: [WAITING[0], WAITING[2]], counts: { waiting: 2, members: 4, hidden: 1 } };
    const { calls } = await open({ "POST /api/people/grant": answer("Aziz K can use the bots now.", after) });
    await userEvent.click(within(row("Aziz K")).getByRole("button", { name: "Give access" }));
    const d = within(dialog());
    expect(dialog().parentElement).toHaveClass("modal-back");
    expect(dialog()).toHaveClass("modal", "wide");
    expect(d.getByRole("heading", { level: 3 })).toHaveTextContent("Give access");
    expect(dialog().querySelector(".bu-card")).toHaveTextContent("Aziz K@AzizID 501wrote once · last 2 h ago · via HR bot");
    expect(dialog().querySelector(".hint-box")).toHaveTextContent(/Check this is the right person/);
    expect(dialog().querySelector(".modal-error")).not.toBeVisible();
    const name = d.getByLabelText("Name in the company");
    expect(name).toHaveValue("Aziz K");                                    // the Telegram name
    expect(name).toHaveFocus();
    expect(name).toBeRequired();
    expect(name).toHaveAttribute("maxlength", "100");
    expect(name).toHaveAttribute("autocomplete", "off");
    expect(d.getByLabelText("Role (optional)")).not.toBeRequired();
    expect(d.getByRole("radio", { name: "Only the departments or agents chosen below" })).toBeChecked();
    expect(dialog().querySelector(".bu-depts")).toBeVisible();
    expect(d.getByRole("checkbox", { name: "Main bot" })).toBeChecked();
    expect(d.getByRole("checkbox", { name: "HR bot" })).toBeChecked();
    expect(dialog().querySelector("details.bu-more")).not.toHaveAttribute("open");
    expect(d.getByRole("checkbox", { name: "Tell them in Telegram that they have access" })).toBeChecked();

    await userEvent.click(d.getByRole("button", { name: "Give access" }));    // nothing chosen: refused here
    expect(d.getByRole("alert")).toHaveTextContent("Choose at least one department or agent.");
    expect(posts(calls, "grant")).toHaveLength(0);

    const hr = d.getByRole("checkbox", { name: "HR 2 AI staff" });
    await userEvent.click(hr);                                             // a department ticks and locks its agents
    expect(within(askSet()).getByRole("checkbox", { name: "HR manager" })).toBeChecked();
    expect(within(askSet()).getByRole("checkbox", { name: "Recruiter Lola" })).toBeDisabled();
    await userEvent.click(hr);                                             // and unticks them
    expect(within(askSet()).getByRole("checkbox", { name: "HR manager" })).not.toBeChecked();
    expect(within(askSet()).getByRole("checkbox", { name: "Recruiter Lola" })).toBeEnabled();
    expect(d.queryByRole("checkbox", { name: /^COO/ })).toBeNull();        // one agent: no list
    await userEvent.click(d.getByRole("checkbox", { name: "Analytics 1 AI staff" }));
    await userEvent.click(within(dialog().querySelector(".bu-dept:nth-child(3)") as HTMLElement).getByText("Only some of its AI staff"));
    await userEvent.click(within(askSet()).getByRole("checkbox", { name: "Recruiter Lola" }));
    await userEvent.click(d.getByRole("checkbox", { name: "HR bot" }));
    await userEvent.click(d.getByText("Approvals"));
    await userEvent.click(within(approveSet()).getByRole("checkbox", { name: "Analytics" }));
    await userEvent.click(d.getByRole("checkbox", { name: "Tell them in Telegram that they have access" }));
    await userEvent.type(d.getByLabelText("Role (optional)"), "Cashier");
    await userEvent.clear(name);
    await userEvent.type(name, "Aziz Karimov (shop)");
    await userEvent.click(d.getByRole("button", { name: "Give access" }));

    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    const sent = posts(calls, "grant")[0];
    expect(posts(calls, "grant")).toHaveLength(1);
    expect(sent.url).toBe("/api/people/grant?lang=en");
    expect(sent.headers["x-csrf-token"]).toBe("csrf-1");
    expect(sent.headers["content-type"]).toBe("application/json");
    expect(sent.body).toEqual({ can_ask: ["bi", "hr.recruiter"], fronts: ["main"], role: "Cashier", approver_for: ["bi"], auto_approve: [],
      telegram_id: 501, name: "Aziz Karimov (shop)", notify: false });
    expect(screen.getByRole("status")).toHaveTextContent("Aziz K can use the bots now.");
    expect(tabButton(/Waiting/)).toHaveClass("on");                          // the tab stays on Waiting
    expect(names()).toEqual(["Aziz Karimov", "@nodir"]);
    expect(tabButton(/With access/)).toHaveTextContent("With access 4");
    expect(within(nav().getByRole("link", { name: /Bot users/ })).getByText("2")).toBeInTheDocument();
  });

  it("gives access to everyone with every bot: '*' and no bot list; the department ticks are ignored", async () => {
    const { calls } = await open({ "POST /api/people/grant": answer("Nodir can use the bots now, and was told in Telegram.") });
    await userEvent.click(within(row("@nodir")).getByRole("button", { name: "Give access" }));
    const d = within(dialog());
    expect(d.getByLabelText("Name in the company")).toHaveValue("");          // no Telegram name
    await userEvent.click(d.getByRole("checkbox", { name: "Leadership 1 AI staff" }));
    await userEvent.click(d.getByRole("radio", { name: "Everyone: every department and agent" }));
    expect(dialog().querySelector(".bu-depts")).not.toBeVisible();
    await userEvent.click(d.getByRole("radio", { name: "Only the departments or agents chosen below" }));
    expect(d.getByRole("checkbox", { name: "Leadership 1 AI staff" })).toBeChecked();    // kept while hidden
    await userEvent.click(d.getByRole("radio", { name: "Everyone: every department and agent" }));
    await userEvent.type(d.getByLabelText("Name in the company"), "Nodir{Enter}");      // Enter sends it
    await waitFor(() => expect(posts(calls, "grant")).toHaveLength(1));
    expect(posts(calls, "grant")[0].body).toEqual({ can_ask: "*", fronts: null, role: "", approver_for: [], auto_approve: [],
      telegram_id: 503, name: "Nodir", notify: true });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(screen.getByRole("status")).toHaveTextContent("Nodir can use the bots now, and was told in Telegram.");
  });

  it("shows the server's refusal in the dialog and keeps what was typed", async () => {
    const refusal = "Someone is already called “Aziz K”: add something to tell them apart, such as their role.";
    const { calls } = await open({ "POST /api/people/grant": { status: 409, body: { error: refusal, code: "people.name_taken" } } });
    await userEvent.click(within(row("Aziz K")).getByRole("button", { name: "Give access" }));
    const d = within(dialog());
    await userEvent.click(d.getByRole("radio", { name: "Everyone: every department and agent" }));
    await userEvent.click(d.getByRole("button", { name: "Give access" }));
    await waitFor(() => expect(d.getByRole("alert")).toHaveTextContent(refusal));
    expect(dialog().querySelector(".modal-error")).toHaveClass("banner", "bad");
    expect(dialog().querySelector(".modal-error svg")).not.toBeNull();
    expect(d.getByLabelText("Name in the company")).toHaveValue("Aziz K");
    expect(d.getByRole("button", { name: "Give access" })).toBeEnabled();
    expect(posts(calls, "grant")).toHaveLength(1);
    expect(names()).toEqual(["Aziz Karimov", "Aziz K", "@nodir"]);               // nothing changed on the page
  });

  it("leaves an empty name to the browser's own check: nothing is sent", async () => {
    const { calls } = await open({ "POST /api/people/grant": answer("…") });
    await userEvent.click(within(row("Aziz K")).getByRole("button", { name: "Give access" }));
    const d = within(dialog());
    await userEvent.click(d.getByRole("radio", { name: "Everyone: every department and agent" }));
    await userEvent.clear(d.getByLabelText("Name in the company"));
    await userEvent.click(d.getByRole("button", { name: "Give access" }));
    expect(d.getByLabelText("Name in the company")).toBeInvalid();
    expect(posts(calls, "grant")).toHaveLength(0);
    expect(screen.getByRole("dialog")).toBeInTheDocument();
  });

  it("does not close another dialog when a cancelled one's answer comes", async () => {
    const after = { ...PAGE, waiting: WAITING.slice(0, 1).concat(WAITING[2]), counts: { waiting: 2, members: 4, hidden: 1 } };
    const { calls } = await open({ "POST /api/people/grant": answer("Aziz K can use the bots now.", after) });
    const release = holdRequests("/api/people/grant");
    await userEvent.click(within(row("Aziz K")).getByRole("button", { name: "Give access" }));
    await userEvent.click(within(dialog()).getByRole("radio", { name: "Everyone: every department and agent" }));
    await userEvent.click(within(dialog()).getByRole("button", { name: "Give access" }));
    expect(within(dialog()).getByRole("button", { name: "Give access" })).toBeDisabled();
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).toBeNull();
    await userEvent.click(within(row("@nodir")).getByRole("button", { name: "Give access" }));
    await release();
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Aziz K can use the bots now."));
    expect(posts(calls, "grant")).toHaveLength(1);
    expect(within(dialog()).getByRole("heading", { level: 3 })).toHaveTextContent("Give access");    // nodir's, still open
    expect(dialog().querySelector(".bu-card")).toHaveTextContent("@nodir");
    expect(names()).toEqual(["Aziz Karimov", "@nodir"]);
  });

  it("changes a member's access, starting from what they have", async () => {
    const { calls } = await open({ "POST /api/people/change": answer("Dilnoza: saved.") });
    await userEvent.click(tabButton(/With access/));
    await userEvent.click(within(row("Dilnoza")).getByRole("button", { name: "Change" }));
    const d = within(dialog());
    expect(dialog()).toHaveClass("modal", "wide");
    expect(d.getByRole("heading", { level: 3 })).toHaveTextContent("Access: Dilnoza");
    expect(d.queryByLabelText("Name in the company")).toBeNull();
    expect(dialog().querySelector(".hint-box")).toBeNull();
    expect(dialog().querySelector(".bu-card")).toHaveTextContent("Dilnozano @usernameID 200");
    const role = d.getByLabelText("Role (optional)");
    expect(role).toHaveValue("Accountant");
    expect(role).toHaveFocus();
    expect(d.getByRole("radio", { name: "Only the departments or agents chosen below" })).toBeChecked();
    expect(d.getByRole("checkbox", { name: "Analytics 1 AI staff" })).toBeChecked();
    expect(d.getByRole("checkbox", { name: "HR 2 AI staff" })).not.toBeChecked();
    expect(dialog().querySelector(".bu-dept:nth-child(3) details")).toHaveAttribute("open");   // an agent picked alone
    expect(within(askSet()).getByRole("checkbox", { name: "Recruiter Lola" })).toBeChecked();
    expect(within(askSet()).getByRole("checkbox", { name: "HR manager" })).not.toBeChecked();
    expect(d.getByRole("checkbox", { name: "Main bot" })).not.toBeChecked();
    expect(d.getByRole("checkbox", { name: "HR bot" })).toBeChecked();
    expect(dialog().querySelector("details.bu-more")).toHaveAttribute("open");
    expect(within(approveSet()).getByRole("checkbox", { name: "Analytics" })).toBeChecked();
    await userEvent.click(d.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    const sent = posts(calls, "change")[0];
    expect(posts(calls, "change")).toHaveLength(1);
    expect(sent.url).toBe("/api/people/change?lang=en");
    expect(sent.headers["x-csrf-token"]).toBe("csrf-1");
    // what the dialog does not show (an item not installed, a department no longer there) is not sent
    expect(sent.body).toEqual({ can_ask: ["bi", "hr.recruiter"], fronts: ["hr"], role: "Accountant", approver_for: ["bi"], auto_approve: [],
      key: "200" });
    expect(screen.getByRole("status")).toHaveTextContent("Dilnoza: saved.");
    expect(tabButton(/With access/)).toHaveClass("on");
  });

  it("gives approvals for one agent, and lets what they ask for themselves run without the button", async () => {
    const { calls } = await open({ "POST /api/people/change": answer("Dilnoza: saved.") });
    await userEvent.click(tabButton(/With access/));
    await userEvent.click(within(row("Dilnoza")).getByRole("button", { name: "Change" }));
    const approve = within(approveSet());
    const auto = () => within(screen.getByRole("group", { name: "Runs at once, without the Approve button" }));
    expect(auto().getAllByRole("checkbox").map((c) => c.getAttribute("data-auto"))).toEqual(["bi"]);   // what they approve
    await userEvent.click(within(approveSet().querySelector(".bu-dept:nth-child(3)") as HTMLElement)
      .getByText("Only some of its AI staff"));
    await userEvent.click(approve.getByRole("checkbox", { name: "Recruiter Lola" }));   // one HR agent's approvals
    expect(auto().getAllByRole("checkbox").map((c) => c.getAttribute("data-auto"))).toEqual(["bi", "hr.recruiter"]);
    await userEvent.click(auto().getByRole("checkbox", { name: "Recruiter · Lola" }));
    await userEvent.click(within(dialog()).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(posts(calls, "change")).toHaveLength(1));
    expect(posts(calls, "change")[0].body).toMatchObject({ approver_for: ["bi", "hr.recruiter"],
      auto_approve: ["hr.recruiter"], key: "200" });
  });

  it("a department unticked takes its agents' approvals and their at-once boxes with it", async () => {
    const withAuto = { ...PAGE, members: PAGE.members.map((m) => (m.key === "200"
      ? { ...m, approver_for: ["hr"], auto_approve: ["hr"] } : m)) };
    const { calls } = await open({ "POST /api/people/change": answer("Dilnoza: saved.", withAuto) }, withAuto);
    await userEvent.click(tabButton(/With access/));
    expect(within(row("Dilnoza")).getByText("At once: HR")).toBeInTheDocument();
    await userEvent.click(within(row("Dilnoza")).getByRole("button", { name: "Change" }));
    await userEvent.click(within(approveSet()).getByRole("checkbox", { name: "HR" }));
    expect(screen.getByText("Tick a department or an agent above first.")).toBeInTheDocument();
    await userEvent.click(within(dialog()).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(posts(calls, "change")).toHaveLength(1));
    expect(posts(calls, "change")[0].body).toMatchObject({ approver_for: [], auto_approve: [] });
  });

  it("lets the owner choose their own requests that run without the button", async () => {
    const { calls } = await open({ "POST /api/people/auto": answer("Jasur: saved.") });
    await userEvent.click(tabButton(/With access/));
    await userEvent.click(within(row("Jasur")).getByRole("button", { name: "Auto-approve" }));
    const d = within(dialog());
    expect(d.getByRole("heading", { level: 3 })).toHaveTextContent("Your requests without the Approve button");
    await userEvent.click(d.getByRole("checkbox", { name: "HR 2 AI staff" }));
    await userEvent.click(d.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(posts(calls, "auto")).toHaveLength(1));
    expect(posts(calls, "auto")[0].body).toEqual({ key: "100", auto_approve: ["hr"] });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    await userEvent.click(within(row("Jasur")).getByRole("button", { name: "Auto-approve" }));
    await userEvent.click(within(dialog()).getByRole("checkbox", { name: "Everything (every department and agent)" }));
    expect(dialog().querySelector(".bu-depts")).not.toBeVisible();
    await userEvent.click(within(dialog()).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(posts(calls, "auto")).toHaveLength(2));
    expect(posts(calls, "auto")[1].body).toEqual({ key: "100", auto_approve: ["*"] });
  });

  it("lets the dashboard's owner make another account that wrote to the bot the owner", async () => {
    const { calls } = await open({ "POST /api/people/owner": answer("Aziz K is now the owner in the bots.") },
                                 { ...PAGE, can_owner: true });
    await userEvent.click(tabButton(/With access/));
    const owner = within(row("Jasur"));
    expect(owner.getAllByRole("button").map((b) => b.textContent)).toEqual(["Auto-approve", "Change owner"]);
    await userEvent.click(owner.getByRole("button", { name: "Change owner" }));
    const d = within(dialog());
    expect(d.getByRole("heading", { level: 3 })).toHaveTextContent("Who is the owner in the bots");
    const pick = d.getByRole("combobox", { name: "The new owner's Telegram account" }) as HTMLSelectElement;
    expect([...pick.options].map((o) => o.value)).toEqual(["502", "501", "503"]);    // who wrote: Dilnoza never did
    expect(d.getByRole("textbox", { name: "Their name in the company" })).toHaveValue("Aziz Karimov");
    await userEvent.selectOptions(pick, "501");
    expect(d.getByRole("textbox", { name: "Their name in the company" })).toHaveValue("Aziz K");
    await userEvent.click(d.getByRole("checkbox", { name: "Keep Jasur with access to every agent" }));
    await userEvent.click(d.getByRole("button", { name: "Make owner" }));
    await waitFor(() => expect(posts(calls, "owner")).toHaveLength(1));
    expect(posts(calls, "owner")[0].body).toEqual({ telegram_id: 501, name: "Aziz K", keep_previous: false });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("says to write to the bot first when nobody else has, and offers no owner change without the right", async () => {
    await open({}, { ...PAGE, waiting: [], members: [OWNER_ROW], can_owner: true, counts: { waiting: 0, members: 1, hidden: 1 } });
    await userEvent.click(within(row("Jasur")).getByRole("button", { name: "Change owner" }));
    expect(within(dialog()).getByText(/Nobody else has written to the bot yet/)).toBeInTheDocument();
    expect(within(dialog()).queryByRole("button", { name: "Make owner" })).toBeNull();
  });

  it("shows the roles a member holds, and lists staff with roles without buttons", async () => {
    const roles = [{ id: "xodim", name: "Employee" }, { id: "rekruter", name: "Recruiter" }];
    const staffOnly = member("Lola Saidova", { key: "staff:7", telegram_id: 700, roles: ["xodim"], source: "staff",
      ask: { everyone: false, unset: false, departments: [], agents: [], unknown: [] } });
    const body: BotUsersPage = { ...PAGE, roles, waiting: [], counts: { ...PAGE.counts, waiting: 0, members: 4 },
      members: [...PAGE.members.map((m) => (m.name === "Dilnoza" ? { ...m, roles: ["rekruter"] } : m)), staffOnly] };
    const { calls } = await open({ "POST /api/people/change": answer("Dilnoza: saved.", body) }, body);
    const chipsOf = (name: string) => Array.from(row(name).querySelectorAll(".bu-chips .chip")).map((c) => c.textContent);
    expect(chipsOf("Dilnoza").slice(0, 2)).toEqual(["Recruiter", "Analytics"]);
    expect(chipsOf("Lola Saidova")).toEqual(["Employee", "From the staff list: change it on the Staff page"]);
    expect(within(row("Lola Saidova")).queryAllByRole("button")).toHaveLength(0);
    await userEvent.click(within(row("Dilnoza")).getByRole("button", { name: "Change" }));
    const d = within(dialog());
    expect(d.getByRole("checkbox", { name: "Recruiter" })).toBeChecked();
    await userEvent.click(d.getByRole("checkbox", { name: "Employee" }));
    await userEvent.click(d.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(posts(calls, "change")[0].body).toMatchObject({ key: "200", roles: ["xodim", "rekruter"] });
  });

  it("gives access through roles alone: nothing ticked under “only these” is fine with a role", async () => {
    const roles = [{ id: "xodim", name: "Employee" }];
    const { calls } = await open({ "POST /api/people/grant": answer("Aziz Karimov can use the bots now.") }, { ...PAGE, roles });
    await userEvent.click(within(row("Aziz Karimov")).getByRole("button", { name: /Give access/ }));
    const d = within(dialog());
    await userEvent.click(d.getByRole("button", { name: "Give access" }));
    expect(await d.findByRole("alert")).toHaveTextContent("Choose at least one department or agent.");
    await userEvent.click(d.getByRole("checkbox", { name: "Employee" }));
    await userEvent.click(d.getByRole("button", { name: "Give access" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(posts(calls, "grant")[0].body).toMatchObject({ can_ask: [], roles: ["xodim"], telegram_id: 502 });
  });

  it("opens a member whose access is not set on Everyone, and saves it as everyone", async () => {
    const { calls } = await open({ "POST /api/people/change": answer("Malika: saved.") });
    await userEvent.click(tabButton(/With access/));
    await userEvent.click(within(row("Malika")).getByRole("button", { name: "Change" }));
    const d = within(dialog());
    expect(d.getByRole("radio", { name: "Everyone: every department and agent" })).toBeChecked();
    expect(dialog().querySelector(".bu-depts")).not.toBeVisible();
    expect(dialog().querySelector(".bu-card")).toHaveTextContent("Malikano Telegram account");
    expect(dialog().querySelector("details.bu-more")).not.toHaveAttribute("open");
    await userEvent.click(d.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(posts(calls, "change")).toHaveLength(1));
    expect(posts(calls, "change")[0].body).toEqual({ can_ask: "*", fronts: null, role: "", approver_for: [], auto_approve: [], key: "Malika" });
  });

  it("sends an empty bot list when every bot is unticked, and brings the refusal into view", async () => {
    const refusal = "Choose at least one bot they may use.";
    const { calls } = await open({ "POST /api/people/change": { status: 400, body: { error: refusal, code: "people.front_empty" } } });
    await userEvent.click(tabButton(/With access/));
    await userEvent.click(within(row("Dilnoza")).getByRole("button", { name: "Change" }));
    await userEvent.click(within(dialog()).getByRole("checkbox", { name: "HR bot" }));
    const box = dialog();
    box.scrollTop = 300;                                                       // scrolled down to the buttons
    await userEvent.click(within(box).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(within(box).getByRole("alert")).toHaveTextContent(refusal));
    expect(box.scrollTop).toBe(0);                                             // the red box is at the top
    expect(posts(calls, "change")[0].body).toMatchObject({ fronts: [] });
    expect(screen.getByRole("dialog")).toBe(box);
  });

  it("offers no choice of bots when people use only one, and then sends no bot list", async () => {
    const one = { ...PAGE, fronts: [PAGE.fronts[0]] };
    const { calls } = await open({ "POST /api/people/change": answer("Dilnoza: saved.", one) }, one);
    await userEvent.click(tabButton(/With access/));
    expect(within(row("Dilnoza")).getByText("Bots: hr")).toHaveClass("chip");     // not a bot for members any more
    await userEvent.click(within(row("Dilnoza")).getByRole("button", { name: "Change" }));
    expect(within(dialog()).queryByText("Which bots they may use")).toBeNull();
    expect(within(dialog()).queryByRole("checkbox", { name: "Main bot" })).toBeNull();
    await userEvent.click(within(dialog()).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(posts(calls, "change")).toHaveLength(1));
    expect(posts(calls, "change")[0].body).toMatchObject({ fronts: null });        // as before: no restriction is kept
  });

  it("asks before taking access away, then takes it", async () => {
    const after = { ...PAGE, members: [PAGE.members[0], PAGE.members[2]], counts: { waiting: 3, members: 2, hidden: 1 } };
    const removed = "Dilnoza cannot use the bots any more. Their messages stay in the company's records.";
    const { calls } = await open({ "POST /api/people/remove": answer(removed, after) });
    await userEvent.click(tabButton(/With access/));
    await userEvent.click(within(row("Dilnoza")).getByRole("button", { name: "Remove access" }));
    const d = within(dialog());
    expect(dialog()).not.toHaveClass("wide");
    expect(d.getByRole("heading", { level: 3 })).toHaveTextContent("Remove access for Dilnoza?");
    expect(d.getByText(/The company's bots will not answer them any more/)).toHaveClass("lead");
    expect(d.getByRole("button", { name: "Remove access" })).toHaveClass("btn", "danger");
    expect(d.getByRole("button", { name: "Remove access" })).not.toHaveFocus();     // nothing is chosen for them
    await userEvent.click(d.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(posts(calls, "remove")).toHaveLength(0);

    await userEvent.click(within(row("Dilnoza")).getByRole("button", { name: "Remove access" }));
    await userEvent.click(within(dialog()).getByRole("button", { name: "Remove access" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    const sent = posts(calls, "remove")[0];
    expect(posts(calls, "remove")).toHaveLength(1);
    expect(sent.url).toBe("/api/people/remove?lang=en");
    expect(sent.body).toEqual({ key: "200" });
    expect(sent.headers["x-csrf-token"]).toBe("csrf-1");
    expect(screen.getByRole("status")).toHaveTextContent(removed);
    expect(names()).toEqual(["Jasur", "Malika"]);
    expect(tabButton(/With access/)).toHaveTextContent("With access 2");
  });

  it("shows why taking access away was refused in the dialog, and changes nothing", async () => {
    const missing = "This person is not in the company's list any more: reload the page.";
    const { calls } = await open({ "POST /api/people/remove": { status: 404, body: { error: missing, code: "people.missing" } } });
    await userEvent.click(tabButton(/With access/));
    await userEvent.click(within(row("Dilnoza")).getByRole("button", { name: "Remove access" }));
    await userEvent.click(within(dialog()).getByRole("button", { name: "Remove access" }));
    await waitFor(() => expect(within(dialog()).getByRole("alert")).toHaveTextContent(missing));
    expect(posts(calls, "remove")).toHaveLength(1);
    expect(within(dialog()).getByRole("button", { name: "Remove access" })).toBeEnabled();
    expect(names()).toEqual(["Jasur", "Dilnoza", "Malika"]);
    expect(screen.getByRole("status")).toBeEmptyDOMElement();
  });

  it("hides a waiting account, its buttons waiting meanwhile, without closing a dialog opened since", async () => {
    const after = { ...PAGE, waiting: WAITING.slice(1), hidden: [...HIDDEN, WAITING[0]], counts: { waiting: 2, members: 3, hidden: 2 } };
    const { calls } = await open({ "POST /api/people/hide": answer("Hidden: they stay off the waiting list.", after) });
    const release = holdRequests("/api/people/hide");
    await userEvent.click(within(row("Aziz Karimov")).getByRole("button", { name: "Hide" }));
    expect(within(row("Aziz Karimov")).getByRole("button", { name: "Hide" })).toBeDisabled();
    expect(within(row("Aziz Karimov")).getByRole("button", { name: "Give access" })).toBeDisabled();
    expect(within(row("Aziz K")).getByRole("button", { name: "Hide" })).toBeEnabled();      // only that row waits
    await userEvent.click(within(row("Aziz Karimov")).getByRole("button", { name: "Hide" }));   // no second request
    await userEvent.click(within(row("Aziz K")).getByRole("button", { name: "Give access" }));
    await release();
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Hidden: they stay off the waiting list."));
    expect(posts(calls, "hide")).toHaveLength(1);
    const sent = posts(calls, "hide")[0];
    expect(sent.url).toBe("/api/people/hide?lang=en");
    expect(sent.body).toEqual({ telegram_id: 502 });
    expect(sent.headers["x-csrf-token"]).toBe("csrf-1");
    expect(screen.getByRole("dialog")).toBeInTheDocument();                  // Aziz K's dialog stays open
    expect(names()).toEqual(["Aziz K", "@nodir"]);
    expect(tabButton(/Hidden/)).toHaveTextContent("Hidden 2");
    expect(within(nav().getByRole("link", { name: /Bot users/ })).getByText("2")).toBeInTheDocument();
  });

  it("says why a hide was refused, in the toast", async () => {
    await open({ "POST /api/people/hide": { status: 409, body: { error: "This person has access: remove the access first.",
      code: "people.hide_member" } } });
    await userEvent.click(within(row("Aziz K")).getByRole("button", { name: "Hide" }));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("This person has access: remove the access first."));
    expect(within(row("Aziz K")).getByRole("button", { name: "Hide" })).toBeEnabled();
    expect(names()).toEqual(["Aziz Karimov", "Aziz K", "@nodir"]);
  });

  it("says in the page's words when the server cannot be reached", async () => {
    await open();
    const answered = globalThis.fetch;
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      if (String(input).startsWith("/api/people/hide")) throw new TypeError("Failed to fetch");
      return answered(input, init);
    }));
    await userEvent.click(within(row("Aziz K")).getByRole("button", { name: "Hide" }));
    await waitFor(() => expect(screen.getByRole("status"))
      .toHaveTextContent("The server did not answer. Check the connection, then try again."));
    expect(within(row("Aziz K")).getByRole("button", { name: "Hide" })).toBeEnabled();
  });

  it("keeps the page a change answered with when an older load answers after it", async () => {
    const after = { ...PAGE, waiting: WAITING.slice(1), counts: { waiting: 2, members: 3, hidden: 1 } };
    const { calls } = await open({ "POST /api/people/hide": answer("Hidden: they stay off the waiting list.", after) });
    const before = loads(calls).length;
    const release = holdRequests("/api/people");
    go("#people");
    go("#botusers");                                                          // a load, held
    await userEvent.click(within(row("Aziz Karimov")).getByRole("button", { name: "Hide" }));
    await waitFor(() => expect(names()).toEqual(["Aziz K", "@nodir"]));
    await release();                                                          // the older page arrives, and is dropped
    expect(loads(calls)).toHaveLength(before + 1);
    expect(names()).toEqual(["Aziz K", "@nodir"]);
    expect(tabButton(/Waiting/)).toHaveTextContent("Waiting 2");
    expect(within(nav().getByRole("link", { name: /Bot users/ })).getByText("2")).toBeInTheDocument();
  });

  it("clears its problem when a load answers after a change, the change's page staying", async () => {
    let fail = false;
    const after = { ...PAGE, waiting: WAITING.slice(1), counts: { waiting: 2, members: 3, hidden: 1 } };
    const { calls } = await open({
      "GET /api/people": () => (fail ? { status: 500, body: { error: "the server could not answer" } } : { body: PAGE }),
      "POST /api/people/hide": answer("Hidden: they stay off the waiting list.", after),
    });
    fail = true;
    go("#people");
    go("#botusers");
    expect(await screen.findByRole("alert")).toHaveTextContent("the server could not answer");
    expect(names()).toEqual(["Aziz Karimov", "Aziz K", "@nodir"]);              // the list stays
    fail = false;
    const before = loads(calls).length;
    const release = holdRequests("/api/people");
    go("#people");
    go("#botusers");                                                          // a load, held: older than the hide
    await userEvent.click(within(row("Aziz Karimov")).getByRole("button", { name: "Hide" }));
    await waitFor(() => expect(names()).toEqual(["Aziz K", "@nodir"]));
    expect(screen.getByRole("alert")).toBeInTheDocument();
    await release();                                                          // the server answered: the banner goes
    expect(loads(calls)).toHaveLength(before + 1);
    expect(screen.queryByRole("alert")).toBeNull();
    expect(names()).toEqual(["Aziz K", "@nodir"]);                            // its older page is not shown
  });

  it("shows the page in a language chosen while a change was on its way, the change answering first", async () => {
    const after = { ...PAGE, waiting: WAITING.slice(1), hidden: [...HIDDEN, WAITING[0]], counts: { waiting: 2, members: 3, hidden: 2 } };
    const { calls } = await open({
      "GET /api/people": (call) => ({ body: call.url.includes("lang=uz") ? { ...after, departments: PAGE_UZ.departments } : PAGE }),
      "POST /api/people/hide": answer("Hidden: they stay off the waiting list.", after),
    });
    const before = loads(calls).length;
    const releaseHide = holdRequests("/api/people/hide");
    const releaseLoad = holdRequests("/api/people");
    await userEvent.click(within(row("Aziz Karimov")).getByRole("button", { name: "Hide" }));
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));     // a load in Uzbek, held
    await releaseHide();                                                       // the hide's page, made in English
    expect(screen.getByRole("status")).toHaveTextContent("Hidden: they stay off the waiting list.");
    expect(names()).toEqual(["Aziz K", "@nodir"]);
    await releaseLoad();                                                       // then the Uzbek one: it is newer
    await userEvent.click(tabButton(/Ruxsati borlar/));
    expect(within(row("Dilnoza")).getByText("Tahlil")).toHaveClass("chip");
    expect(within(row("Dilnoza")).getByText("Tasdiqlaydi: Tahlil, gone")).toBeInTheDocument();
    expect(posts(calls, "hide")[0].url).toBe("/api/people/hide?lang=en");
    expect(loads(calls)).toHaveLength(before + 1);                             // nothing more was needed
    expect(loads(calls).at(-1)!.url).toBe("/api/people?lang=uz");
  });

  it("loads again in a language chosen while a change was on its way, the change answering last", async () => {
    const after = { ...PAGE, waiting: WAITING.slice(1), hidden: [...HIDDEN, WAITING[0]], counts: { waiting: 2, members: 3, hidden: 2 } };
    let hidden = false;
    const { calls } = await open({
      "GET /api/people": (call) => ({ body: call.url.includes("lang=uz")
        ? { ...(hidden ? after : PAGE), departments: PAGE_UZ.departments } : PAGE }),
      "POST /api/people/hide": () => {
        hidden = true;
        return answer("Hidden: they stay off the waiting list.", after);
      },
    });
    const before = loads(calls).length;
    const releaseHide = holdRequests("/api/people/hide");
    const releaseLoad = holdRequests("/api/people");
    await userEvent.click(within(row("Aziz Karimov")).getByRole("button", { name: "Hide" }));
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    await releaseLoad();                                                       // read before the hide was made
    expect(names()).toEqual(["Aziz Karimov", "Aziz K", "@nodir"]);
    await releaseHide();                                                       // its page, in English: loaded again
    await waitFor(() => expect(loads(calls)).toHaveLength(before + 2));
    expect(loads(calls).at(-1)!.url).toBe("/api/people?lang=uz");
    await waitFor(() => expect(names()).toEqual(["Aziz K", "@nodir"]));
    await userEvent.click(tabButton(/Ruxsati borlar/));
    await waitFor(() => expect(within(row("Dilnoza")).getByText("Tahlil")).toHaveClass("chip"));
  });

  it("after a failed first load, loads once in a language chosen meanwhile", async () => {
    const down = "The company's database is not reachable, so the bots' users cannot be shown.";
    let fail = true;
    const { calls } = await renderMonitor("#botusers", { "GET /api/people": (call) => (fail
      ? { status: 503, body: { error: down, code: "people.no_db" } } : { body: call.url.includes("lang=uz") ? PAGE_UZ : PAGE }) });
    expect(await screen.findByRole("alert")).toHaveTextContent(down);
    const before = loads(calls).length;
    fail = false;
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    await waitFor(() => expect(names()).toEqual(["Aziz Karimov", "Aziz K", "@nodir"]));
    expect(loads(calls)).toHaveLength(before + 1);                             // one load (the old page sent two)
    expect(loads(calls).at(-1)!.url).toBe("/api/people?lang=uz");
    expect(screen.queryByRole("alert")).toBeNull();
    expect(tabButton(/Kutayotganlar/)).toHaveClass("on");
  });

  it("shows the server's problem on this view only, the loading panel staying", async () => {
    const down = "The company's database is not reachable, so the bots' users cannot be shown.";
    await renderMonitor("#botusers", { "GET /api/people": { status: 503, body: { error: down, code: "people.no_db" } } });
    const banner = await screen.findByRole("alert");
    expect(banner).toHaveTextContent("The monitor can’t read the company’s data right now");
    expect(banner).toHaveTextContent(down);
    expect(page().querySelector(".panel .sk.l1")).not.toBeNull();
    expect(page().querySelector("#bu-tabs")).toBeNull();
    go("#live");
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("clears its problem when a later load works", async () => {
    let fail = true;
    await renderMonitor("#botusers", { "GET /api/people": () => (fail
      ? { status: 500, body: { error: "the server could not answer" } } : { body: PAGE }) });
    expect(await screen.findByRole("alert")).toHaveTextContent("the server could not answer");
    fail = false;
    go("#live");
    go("#botusers");
    await waitFor(() => expect(names()).toEqual(["Aziz Karimov", "Aziz K", "@nodir"]));
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("sends someone whose session ended to sign in, without a banner", async () => {
    const { to } = await renderMonitor("#botusers", { "GET /api/people": { status: 401, body: { error: "Sign in first.",
      code: "auth.required" } } });
    await waitFor(() => expect(to).toHaveBeenCalled());
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("switches the language at once, then loads the server's names in it", async () => {
    const { calls } = await open({
      "GET /api/people": (call) => ({ body: call.url.includes("lang=uz") ? PAGE_UZ : PAGE }),
      "POST /api/people/change": answer("Dilnoza: saqlandi.", PAGE_UZ),
    });
    await userEvent.click(tabButton(/With access/));
    await userEvent.type(searchBox(), "dil");
    expect(within(row("Dilnoza")).getByText("Analytics")).toHaveClass("chip");
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    expect(screen.getByText(/Kompaniya botlariga yozgan hamma/)).toBeInTheDocument();
    expect(tabButton(/Ruxsati borlar/)).toHaveClass("on");
    await waitFor(() => expect(loads(calls).at(-1)!.url).toBe("/api/people?lang=uz"));
    await waitFor(() => expect(within(row("Dilnoza")).getByText("Tahlil")).toHaveClass("chip"));
    expect(within(row("Dilnoza")).getByText("Tasdiqlaydi: Tahlil, gone")).toBeInTheDocument();
    expect(screen.getByRole("searchbox", { name: "@username, ism yoki Telegram ID bo‘yicha qidirish" })).toHaveValue("dil");
    expect(within(row("Dilnoza")).getByRole("button", { name: "O‘zgartirish" })).toBeInTheDocument();
    await userEvent.click(within(row("Dilnoza")).getByRole("button", { name: "O‘zgartirish" }));
    expect(within(dialog()).getByRole("checkbox", { name: "Tahlil 1 AI xodim" })).toBeChecked();
    await userEvent.click(within(dialog()).getByRole("button", { name: "Saqlash" }));
    await waitFor(() => expect(posts(calls, "change")).toHaveLength(1));
    expect(posts(calls, "change")[0].url).toBe("/api/people/change?lang=uz");
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Dilnoza: saqlandi."));
  });

  it("loads in a language chosen elsewhere only once it is opened again", async () => {
    const { calls } = await open({ "GET /api/people": (call) => ({ body: call.url.includes("lang=uz") ? PAGE_UZ : PAGE }) });
    go("#people");
    const before = loads(calls).length;
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    expect(loads(calls)).toHaveLength(before);                                // not open: nothing to load
    go("#botusers");
    await waitFor(() => expect(loads(calls)).toHaveLength(before + 1));
    expect(loads(calls).at(-1)!.url).toBe("/api/people?lang=uz");
    await userEvent.click(tabButton(/Ruxsati borlar/));
    await waitFor(() => expect(within(row("Dilnoza")).getByText("Tahlil")).toHaveClass("chip"));
  });
});
