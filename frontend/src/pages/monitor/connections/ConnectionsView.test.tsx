import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { Me } from "../../../lib/api";
import { OPERATOR, OWNER, renderMonitor, VIEWER } from "../../../test/monitor";
import type { Call, Routes } from "../../../test/server";
import { AMO, DIDOX, IIKO, METRICOOL, PAGE, REPORT } from "./fixtures";
import { markConnectionsStale } from "./stale";
import type { ConnectionsPage } from "./types";

const PATH = "/api/data/connections";

async function openConnections(routes: Routes = {}, me: Me = OWNER) {
  const page = await renderMonitor("#connections", { [`GET ${PATH}`]: { body: PAGE }, ...routes }, me);
  await waitFor(() => expect(document.querySelector("#connections-page .page-lead, #connections-page .empty")).not.toBeNull());
  return { ...page, gets: () => readings(page.calls) };
}

const view = () => document.getElementById("view-connections")!;
const card = (id: string) => view().querySelector<HTMLElement>(`.sys[data-id="${id}"]`)!;
const actions = (el: HTMLElement) => Array.from(el.querySelectorAll("footer.sys-actions > a, footer.sys-actions > button"))
  .map((b) => b.textContent);
const navCount = () => document.querySelector('#nav a[data-view="connections"] .count')!;
const readings = (calls: Call[]) => calls.filter((c) => c.method === "GET" && c.path === PATH);
const posts = (calls: Call[], path: string) => calls.filter((c) => c.method === "POST" && c.path === `${PATH}${path}`);

function go(hash: string) {
  act(() => {
    window.history.pushState(null, "", `/${hash}`);
    window.dispatchEvent(new PopStateEvent("popstate"));
  });
}

/** Requests whose address matches wait until the test lets them go. */
function hold(match: (url: string) => boolean) {
  const answer = globalThis.fetch;
  let release: () => void = () => {};
  const gate = new Promise<void>((resolve) => { release = resolve; });
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    if (match(String(input))) await gate;
    return answer(input, init);
  }));
  return async () => {
    await act(async () => { release(); });
  };
}

/** The cards' reading (GET /api/data/connections?lang=…), not a change sent under it. */
const reading = (url: string) => url.startsWith(`${PATH}?`);

/** A request answered with an empty body and no status text (HTTP/2 has none): what a gateway's 502 or 504 gives. */
function emptyAnswer(match: (url: string) => boolean, status: number) {
  const answer = globalThis.fetch;
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) =>
    (match(String(input)) ? new Response("", { status }) : answer(input, init))));
}

const sysName = (id: string) => card(id)?.querySelector(".sys-name > b")?.textContent;

function page(change: (p: ConnectionsPage) => void): ConnectionsPage {
  const copy = structuredClone(PAGE);
  change(copy);
  return copy;
}

describe("the Connections view", () => {
  it("shows each system as the server sends it: its state, who asks it, its keys and its last check", async () => {
    const { gets } = await openConnections();
    expect(gets().map((c) => c.url)).toEqual(["/api/data/connections?lang=en"]);
    expect(gets()[0].headers["x-csrf-token"]).toBeUndefined();          // a reading needs no CSRF value
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Connections");
    expect(view().querySelector(":scope > #connections-page > p.page-lead")).toHaveTextContent(
      "Where the agents get their facts. Real data comes from the company's own systems; demo data is sample data, and the agents say so when they use it.");

    const chips = Array.from(view().querySelector(".sumchips")!.children).map((el) => `${el.tagName} ${el.className}: ${el.textContent}`);
    expect(chips).toEqual(["SPAN src real: Real data", "B : 1", "SPAN src demo: Demo data", "B : 1", "SPAN src err: Needs keys",
      "B : 1", "SPAN src err: Needs a spreadsheet", "B : 1", "SPAN src none: Off", "B : 1"]);
    expect(Array.from(view().querySelectorAll(".systems > article")).map((a) => `${a.getAttribute("data-id")} ${a.className}`))
      .toEqual(["iiko sys st-keys", "sheets sys st-sheet", "amocrm sys st-demo", "metricool sys st-off", "didox sys st-real"]);

    const iiko = card("iiko");
    expect(iiko.querySelector("header > .sys-ico > svg.i")).not.toBeNull();
    expect(iiko.querySelector(".sys-name > b")).toHaveTextContent("Iiko");
    expect(iiko.querySelector(".sys-name > small")).toHaveTextContent("sales · stock");
    expect(iiko.querySelector("header > span.src.err")).toHaveTextContent("Needs keys");
    expect(iiko.querySelector(".sys-body > .note")).toHaveTextContent("4 agents · Analytics, Finance, HR …");
    expect(Array.from(iiko.querySelectorAll(".keys > .key")).map((k) => [k.className, k.getAttribute("title"), k.textContent]))
      .toEqual([["key ok", "IIKO_LOGIN", "API login · saved"], ["key no", "IIKO_PASSWORD", "IIKO_PASSWORD · missing"]]);
    expect(iiko.querySelector(".hint-box")).toBeNull();
    expect(iiko.querySelector(".sys-check > span.note")).toHaveTextContent("Not checked yet");
    expect(actions(iiko)).toEqual(["Connect", "Check", "Switch off", "Change system"]);
    expect(within(iiko).getByRole("button", { name: "Connect" })).toHaveClass("btn", "small", "primary");

    const sheets = card("sheets");
    expect(sheets.querySelector(".sys-body > .note")).toHaveTextContent(/^1 agents · Analytics$/);  // the old words, no singular
    expect(sheets.querySelector(".keys")).toBeNull();
    expect(sheets.querySelector(".hint-box.bad")).toHaveTextContent("Choose the spreadsheet for: stock, sales.");
    expect(sheets.querySelector(".sys-check > span")).toHaveClass("note", "bad-text");
    expect(sheets.querySelector(".sys-check")).toHaveTextContent("Checked 2 h ago: 1 of 2 answered");
    expect(actions(sheets)).toEqual(["Spreadsheets page", "Check", "Switch off"]);
    const link = within(sheets).getByRole("link", { name: "Spreadsheets page" });
    expect(link).toHaveAttribute("href", "#sheets");
    expect(link).toHaveClass("btn", "small", "primary");

    const amo = card("amocrm");
    expect(amo.querySelector(".sys-body > .note")).toHaveTextContent("No agent asks it yet");
    expect(amo.querySelector(".hint-box:not(.bad)")).toHaveTextContent(
      "A real connection to this system isn't built yet: the agents get demo data. Choose another system, or ask us to build it.");
    expect(actions(amo)).toEqual(["Check", "Switch off"]);

    const metricool = card("metricool");
    expect(metricool.querySelector("header > span.src.none")).toHaveTextContent("Off");
    expect(metricool.querySelector(".key")).toHaveClass("key", "ok");
    expect(actions(metricool)).toEqual(["Connect", "Check", "Switch on"]);

    const didox = card("didox");
    expect(didox.querySelector(".sys-check > span")).toHaveAttribute("class", "note");
    expect(didox.querySelector(".sys-check")).toHaveTextContent("Checked 5 min ago: 3 of 3 questions answered");
    expect(actions(didox)).toEqual(["Change keys", "Check", "Use demo data", "Switch off"]);
    expect(within(didox).getByRole("button", { name: "Change keys" })).toHaveAttribute("class", "btn small");

    expect(navCount()).toHaveTextContent("2");                          // waiting for keys + for a spreadsheet
    expect(navCount()).toHaveClass("count", "hot");
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("shows no buttons to someone who may only look", async () => {
    await openConnections({}, { ...OWNER, permissions: ["monitor.view", "settings.view"] });
    expect(view().querySelectorAll(".sys")).toHaveLength(5);
    expect(view().querySelector("footer")).toBeNull();
    expect(within(view()).queryAllByRole("button")).toHaveLength(0);
  });

  it("greys a missing key the system does not wait for, and shows a state it does not know as demo", async () => {
    await openConnections({ [`GET ${PATH}`]: { body: { systems: [
      { ...IIKO, state: "demo", mode: "mock" },
      { ...AMO, id: "mixed", state: "mixed" },
      { ...AMO, id: "later", state: "later" },
      { ...DIDOX, agents: 1, departments: [], last_check: { ...DIDOX.last_check!, passed: 1, total: 1 } },
    ], summary: { real: 1, demo: 3, off: 0, keys: 0, sheet: 0 } } } });
    expect(Array.from(card("iiko").querySelectorAll(".key")).map((k) => `${k.className}: ${k.textContent}`))
      .toEqual(["key ok: API login · saved", "key unset: IIKO_PASSWORD · missing"]);
    expect(card("mixed").querySelector("header > .src")).toHaveAttribute("class", "src demo");
    expect(card("mixed").querySelector("header > .src")).toHaveTextContent("Mixed");
    expect(card("later")).toHaveClass("sys", "st-later");
    expect(card("later").querySelector("header > .src")).toHaveAttribute("class", "src demo");
    expect(card("later").querySelector("header > .src")).toHaveTextContent("Demo data");
    expect(card("didox").querySelector(".sys-body > .note")).toHaveTextContent(/^1 agents ·$/);     // as before: no names
    expect(card("didox").querySelector(".sys-check")).toHaveTextContent(/^Checked 5 min ago: 1 of 1 questions answered$/);
    expect(navCount()).toHaveTextContent("");
  });

  it("lists only the states some system is in, always in the same order", async () => {
    await openConnections({ [`GET ${PATH}`]: { body: page((p) => { p.summary = { real: 3, demo: 0, off: 2, keys: 0, sheet: 4 }; }) } });
    expect(Array.from(view().querySelector(".sumchips")!.children).map((el) => el.textContent))
      .toEqual(["Real data", "3", "Needs a spreadsheet", "4", "Off", "2"]);
    expect(navCount()).toHaveTextContent("4");
  });

  it("says the server did not answer when it cannot be reached", async () => {
    await renderMonitor("#live", { [`GET ${PATH}`]: { body: PAGE } });
    const answer = globalThis.fetch;
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      if (String(input).startsWith(PATH)) throw new TypeError("Failed to fetch");
      return answer(input, init);
    }));
    go("#connections");
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("The monitor can’t read the company’s data right now");
    expect(alert).toHaveTextContent("The server did not answer. Check the connection, then try again.");
    expect(view().querySelector(".panel > .sk")).not.toBeNull();
  });

  it("is not shown, nor asked for, to someone without settings.view", async () => {
    const { calls } = await renderMonitor("#connections", { [`GET ${PATH}`]: { body: PAGE } }, VIEWER);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Questions and answers");
    expect(calls.some((c) => c.path === PATH)).toBe(false);
    expect(document.getElementById("view-connections")).toBeEmptyDOMElement();
  });

  it("says when the company uses no outside system", async () => {
    await openConnections({ [`GET ${PATH}`]: { body: { systems: [], summary: { real: 0, demo: 0, off: 0, keys: 0, sheet: 0 } } } });
    expect(view().querySelector(".sumchips")).toBeEmptyDOMElement();
    expect(view().querySelector(".systems")).toBeNull();
    expect(view().querySelector(".empty > .art > svg.i")).not.toBeNull();
    expect(view().querySelector(".empty > p")).toHaveTextContent("This company uses no outside systems.");
    expect(navCount()).toHaveTextContent("");
    expect(navCount()).not.toHaveClass("hot");
  });

  it("reads them again on every visit, keeping the cards it has meanwhile; the nav's count stays after leaving", async () => {
    const { calls } = await renderMonitor("#live", { [`GET ${PATH}`]: { body: PAGE } });
    const gets = () => readings(calls);
    expect(navCount()).toHaveTextContent("");                            // not known before the first visit
    expect(gets()).toHaveLength(0);
    go("#connections");
    expect(view().querySelector(".panel > .sk.l1")).not.toBeNull();      // nothing yet: the skeleton
    await waitFor(() => expect(card("iiko")).not.toBeNull());
    expect(navCount()).toHaveTextContent("2");
    go("#people");
    expect(navCount()).toHaveTextContent("2");
    const release = hold((url) => url.startsWith(PATH));
    go("#connections");
    expect(card("iiko")).not.toBeNull();                                // the old cards while it reads
    expect(view().querySelector(".sk")).toBeNull();
    await release();
    await waitFor(() => expect(gets()).toHaveLength(2));
    go("#connections");                                                 // the same address again: nothing new
    expect(gets()).toHaveLength(2);
  });

  it("updates the nav's count with each answer", async () => {
    let n = 0;
    await openConnections({ [`GET ${PATH}`]: () => ({ body: n++ ? page((p) => { p.summary = { real: 2, demo: 1, off: 1, keys: 0, sheet: 0 }; }) : PAGE }),
      [`POST ${PATH}/mode`]: { body: { message: "ok", restarted: false } } });
    expect(navCount()).toHaveTextContent("2");
    await userEvent.click(within(card("didox")).getByRole("button", { name: "Use demo data" }));
    await waitFor(() => expect(navCount()).toHaveTextContent(""));
    expect(navCount()).not.toHaveClass("hot");
  });

  it("shows the skeleton and the problem when it cannot read them, and clears the problem once it can", async () => {
    let fail = true;
    const { calls } = await renderMonitor("#connections", {
      [`GET ${PATH}`]: () => (fail ? { status: 503, body: { error: "The company's settings could not be read.", code: "service" } } : { body: PAGE }),
    });
    const gets = () => readings(calls);
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("The monitor can’t read the company’s data right now");
    expect(alert).toHaveTextContent("The company's settings could not be read.");
    expect(view().querySelector(".panel > .sk.l1 + .sk.l3 + .sk.l3")).not.toBeNull();
    go("#people");                                                     // the banner is this view's
    expect(screen.queryByRole("alert")).toBeNull();
    fail = false;
    go("#connections");
    await waitFor(() => expect(card("iiko")).not.toBeNull());
    expect(gets()).toHaveLength(2);
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("sends someone whose session ended to sign in, without a problem banner", async () => {
    const { to } = await renderMonitor("#connections", { [`GET ${PATH}`]: { status: 401, body: { error: "Sign in first.", code: "auth.required" } } });
    await waitFor(() => expect(to).toHaveBeenCalledWith("/login?next=%2F"));
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("checks a system with its saved keys: asking, then the report, kept until the next reading", async () => {
    const { calls, gets } = await openConnections({ [`POST ${PATH}/check`]: { body: REPORT } });
    const release = hold((url) => url.includes("/check"));
    const check = within(card("didox")).getByRole("button", { name: "Check" });
    await userEvent.click(check);
    expect(check).toBeDisabled();
    const box = card("didox").querySelector(".sys-check")!;
    expect(box.querySelector(".check > .typing")).not.toBeNull();
    expect(box).toHaveTextContent("Asking Didox…");
    expect(within(card("iiko")).getByRole("button", { name: "Check" })).toBeEnabled();     // only this card's
    await release();
    await waitFor(() => expect(gets()).toHaveLength(2));               // the cards read again after a check
    const sent = posts(calls, "/check");
    expect(sent).toHaveLength(1);
    expect(sent[0].url).toBe("/api/data/connections/check?lang=en");
    expect(sent[0].body).toEqual({ connector: "didox", values: {} });
    expect(sent[0].headers["content-type"]).toBe("application/json");
    expect(sent[0].headers["x-csrf-token"]).toBe("csrf-1");
    await waitFor(() => expect(within(card("didox")).getByRole("button", { name: "Check" })).toBeEnabled());
    expect(card("didox").querySelector(".sys-check > .check.bad > b")).toHaveTextContent(/^1 questions failed\.$/);
    expect(card("didox").querySelectorAll(".check-list li")).toHaveLength(5);
    expect(card("didox").querySelector(".mini-table")).not.toBeNull();
    // the next reading (here: the language switched) shows the remembered line again
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    await waitFor(() => expect(gets()).toHaveLength(3));
    await waitFor(() => expect(card("didox").querySelector(".check")).toBeNull());
    expect(card("didox").querySelector(".sys-check")).toHaveTextContent("Tekshirildi 5 daqiqa oldin: 3 ta savoldan 3 tasiga javob");
  });

  it("shows why a check could not run, and what is missing", async () => {
    let n = 0;
    await openConnections({ [`POST ${PATH}/check`]: () => (n++
      ? { body: { connector: "iiko", ok: false, problem: "missing", tools: [], missing: ["IIKO_PASSWORD"], tried: false, name: "Iiko" } }
      : { status: 504, body: { error: "The system did not answer within 120 seconds.", code: "data.check_slow" } }) });
    await userEvent.click(within(card("didox")).getByRole("button", { name: "Check" }));
    await waitFor(() => expect(card("didox").querySelector(".check.bad > b")).toHaveTextContent("The system did not answer within 120 seconds."));
    await userEvent.click(within(card("iiko")).getByRole("button", { name: "Check" }));
    await waitFor(() => expect(card("iiko").querySelector(".check.bad > p.bad-text")).toHaveTextContent("Fill in: IIKO_PASSWORD"));
    expect(card("iiko").querySelector(".check.bad > b")).toBeNull();
  });

  it("keeps a card's check asking while another action reads the cards again", async () => {
    const { calls } = await openConnections({
      [`POST ${PATH}/check`]: { body: REPORT },
      [`POST ${PATH}/mode`]: { body: { message: "Iiko is switched off: the agents do not ask it.", restarted: false } },
    });
    const release = hold((url) => url.includes("/check"));
    await userEvent.click(within(card("didox")).getByRole("button", { name: "Check" }));
    await userEvent.click(within(card("iiko")).getByRole("button", { name: "Switch off" }));
    await waitFor(() => expect(posts(calls, "/mode")).toHaveLength(1));
    await waitFor(() => expect(readings(calls)).toHaveLength(2));
    expect(card("didox").querySelector(".typing")).not.toBeNull();
    expect(within(card("didox")).getByRole("button", { name: "Check" })).toBeDisabled();
    await release();
    await waitFor(() => expect(card("didox").querySelector(".check-list")).not.toBeNull());
  });

  it("switches a system to demo data, off and on, and says what happened", async () => {
    const { calls, gets } = await openConnections({
      [`POST ${PATH}/mode`]: (call) => {
        const { connector, mode } = call.body as { connector: string; mode: string };
        return { body: { message: `${connector} → ${mode}`, restarted: mode === "off" } };
      },
    });
    await userEvent.click(within(card("didox")).getByRole("button", { name: "Use demo data" }));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("didox → mock"));
    expect(screen.getByRole("status")).toHaveTextContent(/^didox → mock$/);
    await waitFor(() => expect(gets()).toHaveLength(2));
    await userEvent.click(within(card("iiko")).getByRole("button", { name: "Switch off" }));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("iiko → off The company was restarted to apply it."));
    await userEvent.click(within(card("metricool")).getByRole("button", { name: "Switch on" }));   // can be real, no key missing
    await waitFor(() => expect(posts(calls, "/mode")).toHaveLength(3));
    const sent = posts(calls, "/mode");
    expect(sent.map((c) => c.body)).toEqual([
      { connector: "didox", mode: "mock" }, { connector: "iiko", mode: "off" }, { connector: "metricool", mode: "real" }]);
    expect(sent.every((c) => c.url === "/api/data/connections/mode?lang=en" && c.headers["x-csrf-token"] === "csrf-1")).toBe(true);
    await waitFor(() => expect(gets()).toHaveLength(4));
  });

  it("switches on with demo data a system that lacks a key or has no real connection", async () => {
    const { calls } = await openConnections({
      [`GET ${PATH}`]: { body: { systems: [
        { ...METRICOOL, id: "a", missing: ["METRICOOL_TOKEN"] },
        { ...METRICOOL, id: "b", can_real: false },
      ], summary: { real: 0, demo: 0, off: 2, keys: 0, sheet: 0 } } },
      [`POST ${PATH}/mode`]: { body: { message: "done", restarted: false } },
    });
    await userEvent.click(within(card("a")).getByRole("button", { name: "Switch on" }));
    await userEvent.click(within(card("b")).getByRole("button", { name: "Switch on" }));
    await waitFor(() => expect(posts(calls, "/mode").map((c) => c.body)).toEqual([
      { connector: "a", mode: "mock" }, { connector: "b", mode: "mock" }]));
    expect(actions(card("b"))).toEqual(["Check", "Switch on"]);          // demo only: nothing to connect
  });

  it("says a refused change in the toast, reads the cards again, and waits while a change is on its way", async () => {
    const { calls, gets } = await openConnections({
      [`POST ${PATH}/mode`]: { status: 409, body: { error: "Choose the spreadsheet for stock on the Spreadsheets page.", code: "sheet.pick" } },
    });
    const release = hold((url) => url.includes("/mode"));
    const off = within(card("sheets")).getByRole("button", { name: "Switch off" });
    await userEvent.click(off);
    expect(off).toBeDisabled();
    await userEvent.click(off);                                          // a second click sends nothing more
    await release();
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Choose the spreadsheet for stock on the Spreadsheets page."));
    await waitFor(() => expect(gets()).toHaveLength(2));
    await waitFor(() => expect(off).toBeEnabled());
    expect(posts(calls, "/mode")).toHaveLength(1);
    expect(window.location.hash).toBe("#connections");
  });

  it("keeps the newest reading when an older one answers after it", async () => {
    let n = 0;
    const answers = [
      PAGE,
      page((p) => { p.systems[4].name = "Didox (newer)"; p.summary = { real: 1, demo: 1, off: 1, keys: 0, sheet: 0 }; }),
      page((p) => { p.systems[4].name = "Didox (older)"; p.summary = { real: 1, demo: 1, off: 1, keys: 5, sheet: 0 }; }),
    ];
    const { calls } = await openConnections({
      [`GET ${PATH}`]: () => ({ body: answers[n++] }),
      [`POST ${PATH}/mode`]: { body: { message: "ok", restarted: false } },
    });
    let first = true;
    const release = hold((url) => reading(url) && first && !(first = false));      // only the next reading waits
    await userEvent.click(within(card("didox")).getByRole("button", { name: "Use demo data" }));
    await waitFor(() => expect(first).toBe(false));                    // its reading is asked, and waits
    await userEvent.click(within(card("iiko")).getByRole("button", { name: "Switch off" }));
    await waitFor(() => expect(sysName("didox")).toBe("Didox (newer)"));   // the later reading answers first
    expect(navCount()).toHaveTextContent("");
    await release();                                                     // then the older one
    await waitFor(() => expect(readings(calls)).toHaveLength(3));
    await waitFor(() => expect(within(card("didox")).getByRole("button", { name: "Use demo data" })).toBeEnabled());
    expect(sysName("didox")).toBe("Didox (newer)");
    expect(navCount()).toHaveTextContent("");
    expect(posts(calls, "/mode")).toHaveLength(2);
  });

  it("starts again from the skeleton after a change on another page (the old state.connections = null)", async () => {
    const { gets } = await openConnections();
    go("#people");
    act(() => markConnectionsStale());                                 // e.g. a spreadsheet saved on #sheets
    expect(navCount()).toHaveTextContent("2");                          // the count stays until the next reading
    const release = hold(reading);
    go("#connections");
    expect(view().querySelector("#connections-page > .panel > .sk.l1")).not.toBeNull();
    expect(card("iiko")).toBeNull();
    await release();
    await waitFor(() => expect(card("iiko")).not.toBeNull());
    expect(gets()).toHaveLength(2);
  });

  it("does not show a reading asked before a change elsewhere, and reads at once when it is shown", async () => {
    let n = 0;
    const answers = [PAGE, page((p) => { p.systems[4].name = "Didox (after)"; }), page((p) => { p.systems[4].name = "Didox (before)"; })];
    const { calls } = await openConnections({
      [`GET ${PATH}`]: () => ({ body: answers[n++] }),
      [`POST ${PATH}/mode`]: { body: { message: "ok", restarted: false } },
    });
    let first = true;
    const release = hold((url) => reading(url) && first && !(first = false));
    await userEvent.click(within(card("didox")).getByRole("button", { name: "Use demo data" }));
    await waitFor(() => expect(first).toBe(false));                    // this reading waits
    act(() => markConnectionsStale());                                 // a Departments change that answered late
    expect(view().querySelector("#connections-page > .panel > .sk.l1")).not.toBeNull();
    await waitFor(() => expect(sysName("didox")).toBe("Didox (after)"));
    await release();
    await waitFor(() => expect(readings(calls)).toHaveLength(3));
    await waitFor(() => expect(within(card("didox")).getByRole("button", { name: "Use demo data" })).toBeEnabled());
    expect(sysName("didox")).toBe("Didox (after)");
  });

  it("keeps the focus on a card's button when the cards are read again", async () => {
    const { gets } = await openConnections();
    const change = within(card("iiko")).getByRole("button", { name: "Change system" });
    await userEvent.click(change);
    await userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Save" }));   // nothing chosen
    await waitFor(() => expect(gets()).toHaveLength(2));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(card("iiko").querySelector('[data-sys="switch"]')).toBe(change);   // the same button, not a new one
    expect(change).toHaveFocus();
  });

  it("goes to the Spreadsheets page by a real link", async () => {
    await openConnections();
    await userEvent.click(within(card("sheets")).getByRole("link", { name: "Spreadsheets page" }));
    await waitFor(() => expect(window.location.hash).toBe("#sheets"));
    await waitFor(() => expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Spreadsheets"));
  });

  it("speaks the page's language, and reads the server's labels again in it", async () => {
    const { gets } = await openConnections({
      [`GET ${PATH}`]: (call) => ({ body: call.url.endsWith("lang=uz")
        ? page((p) => { p.systems[0].capabilities[0].name = "savdo"; p.systems[0].capabilities[1].name = "ombor"; p.systems[0].keys[0].label = "API login (uz)"; })
        : PAGE }),
    });
    expect(card("iiko").querySelector(".sys-name small")).toHaveTextContent("sales · stock");
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    await waitFor(() => expect(gets().map((c) => c.url)).toEqual([`${PATH}?lang=en`, `${PATH}?lang=uz`]));
    await waitFor(() => expect(card("iiko").querySelector(".sys-name small")).toHaveTextContent("savdo · ombor"));
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Ulanishlar");
    expect(view().querySelector(".page-lead")).toHaveTextContent(/^Agentlar faktlarni qayerdan oladi\./);
    expect(view().querySelector(".sumchips")).toHaveTextContent("Haqiqiy ma’lumot1Demo ma’lumot1Kalit kerak1Jadval kerak1O‘chirilgan1");
    expect(card("iiko").querySelector(".sys-body > .note")).toHaveTextContent("4 ta agent · Analytics, Finance, HR …");
    expect(card("iiko").querySelector(".key")).toHaveTextContent("API login (uz) · saqlangan");
    expect(actions(card("iiko"))).toEqual(["Ulash", "Tekshirish", "O‘chirish", "Tizimni almashtirish"]);
    expect(actions(card("didox"))).toEqual(["Kalitlarni o‘zgartirish", "Tekshirish", "Demo ma’lumotga o‘tish", "O‘chirish"]);
    expect(actions(card("sheets"))[0]).toBe("Jadvallar sahifasi");
    expect(card("sheets").querySelector(".sys-check")).toHaveTextContent("Tekshirildi 2 soat oldin: 2 tadan 1 tasiga javob");
    expect(card("amocrm").querySelector(".sys-body > .note")).toHaveTextContent("Hali hech bir agent so‘ramaydi");
  });

  it("asks a system with the page's language, without a CSRF value for the one-time key's holder", async () => {
    const { calls } = await openConnections({ [`POST ${PATH}/mode`]: { body: { message: "ok", restarted: false } } }, OPERATOR);
    await userEvent.click(within(card("didox")).getByRole("button", { name: "Use demo data" }));
    await waitFor(() => expect(posts(calls, "/mode")).toHaveLength(1));
    expect(posts(calls, "/mode")[0].headers["x-csrf-token"]).toBeUndefined();
    expect(posts(calls, "/mode")[0].headers["content-type"]).toBe("application/json");
  });
});

describe("the Connect dialog", () => {
  it("asks for each key as the system describes it, never with a value", async () => {
    await openConnections();
    await userEvent.click(within(card("iiko")).getByRole("button", { name: "Connect" }));
    const dialog = screen.getByRole("dialog");
    expect(dialog).toHaveClass("modal");
    expect(dialog).not.toHaveClass("wide");
    expect(within(dialog).getByRole("heading", { level: 3 })).toHaveTextContent("Connect Iiko");
    expect(dialog.querySelector("h3 + p.lead")).toHaveTextContent("The agents will answer sales, stock questions with real data from Iiko.");
    expect(dialog.querySelector("p.lead + .banner.bad.modal-error")).not.toBeVisible();

    const login = dialog.querySelector<HTMLInputElement>("#key-IIKO_LOGIN")!;
    const password = dialog.querySelector<HTMLInputElement>("#key-IIKO_PASSWORD")!;
    expect(login).toHaveFocus();
    expect(login).toHaveValue("");
    expect(password).toHaveValue("");
    expect(login).toHaveAttribute("type", "text");
    expect(login).toHaveAttribute("placeholder", "Saved — leave empty to keep it");
    expect(login).toHaveAttribute("autocomplete", "off");
    expect(login).toHaveAttribute("spellcheck", "false");
    expect(login).toHaveAttribute("data-var", "IIKO_LOGIN");
    expect(login).toHaveClass("input");
    expect(password).toHaveAttribute("type", "password");
    expect(password).toHaveAttribute("placeholder", "");
    expect(password).toHaveAttribute("autocomplete", "new-password");
    expect(login.previousElementSibling).toBeNull();                    // the shield only before a secret
    expect(password.previousElementSibling).toHaveClass("i");
    const loginRow = dialog.querySelector('label.field-row[for="key-IIKO_LOGIN"]')!;
    expect(loginRow.querySelector(":scope > span")).toHaveTextContent("API login IIKO_LOGIN");
    expect(loginRow.querySelector(":scope > span > code")).toHaveTextContent("IIKO_LOGIN");
    expect(loginRow.querySelector(":scope > span.input-wrap > input")).toBe(login);
    expect(loginRow.querySelector("small.hint")).toHaveTextContent("Where: iikoOffice → Settings → API");
    expect(dialog.querySelector('label[for="key-IIKO_PASSWORD"] > span')).toHaveTextContent("IIKO_PASSWORD IIKO_PASSWORD");
    expect(dialog.querySelector('label[for="key-IIKO_PASSWORD"] small.hint')).toBeNull();

    const docs = within(dialog).getByRole("link", { name: "Iiko API documentation" });
    expect(docs).toHaveAttribute("href", "https://api-ru.iiko.services/docs");
    expect(docs).toHaveAttribute("target", "_blank");
    expect(docs).toHaveAttribute("rel", "noopener noreferrer");
    expect(docs).toHaveClass("linky", "small-link");
    expect(dialog.querySelector("form > p.note")).toHaveTextContent("Copied into the company's database: nothing · Personal data: no");
    expect(dialog.querySelector("#check-out")).toBeEmptyDOMElement();
    expect(Array.from(dialog.querySelectorAll(".actions > button")).map((b) => `${b.getAttribute("type")} ${b.className} ${b.textContent}`))
      .toEqual(["button btn Cancel", "button btn Check", "submit btn primary Save and use real data"]);
    expect(dialog.querySelector(".actions > #try-keys")).toHaveTextContent("Check");

    await userEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("tries the keys typed without saving them, then saves them", async () => {
    const { calls, gets } = await openConnections({
      [`POST ${PATH}/check`]: { body: { ...REPORT, ok: true, name: "Iiko", tools: [REPORT.tools![0]] } },
      [`POST ${PATH}/connect`]: { body: { message: "Iiko is connected: the agents now answer with its real data.", restarted: true } },
    });
    await userEvent.click(within(card("iiko")).getByRole("button", { name: "Connect" }));
    const dialog = screen.getByRole("dialog");
    await userEvent.type(dialog.querySelector("#key-IIKO_PASSWORD")!, "  s3cret-key  ");
    const release = hold((url) => url.includes("/check"));
    await userEvent.click(within(dialog).getByRole("button", { name: "Check" }));
    expect(dialog.querySelector("#check-out > .check > .typing")).not.toBeNull();
    expect(dialog.querySelector("#check-out")).toHaveTextContent("Asking Iiko…");
    await release();
    await waitFor(() => expect(dialog.querySelector("#check-out > .check.good > b")).toHaveTextContent("Iiko answered every question."));
    expect(dialog.querySelector("#check-out .mini-table")).not.toBeNull();
    expect(posts(calls, "/check")[0].body).toEqual({ connector: "iiko", values: { IIKO_PASSWORD: "s3cret-key" } });
    expect(posts(calls, "/connect")).toHaveLength(0);
    expect(gets()).toHaveLength(1);                                      // a dialog's check does not read the cards again

    await userEvent.click(within(dialog).getByRole("button", { name: "Save and use real data" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    const saved = posts(calls, "/connect");
    expect(saved).toHaveLength(1);
    expect(saved[0].url).toBe("/api/data/connections/connect?lang=en");
    expect(saved[0].body).toEqual({ connector: "iiko", values: { IIKO_PASSWORD: "s3cret-key" } });
    expect(saved[0].headers["x-csrf-token"]).toBe("csrf-1");
    expect(screen.getByRole("status")).toHaveTextContent(
      "Iiko is connected: the agents now answer with its real data. The company was restarted to apply it.");
    await waitFor(() => expect(gets()).toHaveLength(2));
  });

  it("shows only the newest of several checks, whichever answers last", async () => {
    await openConnections({ [`POST ${PATH}/check`]: (call) => {
      const typed = (call.body as { values: Record<string, string> }).values.IIKO_PASSWORD;
      return { body: { ok: true, name: `Iiko with ${typed}`, tools: [] } };
    } });
    await userEvent.click(within(card("iiko")).getByRole("button", { name: "Connect" }));
    const dialog = screen.getByRole("dialog");
    const field = dialog.querySelector<HTMLInputElement>("#key-IIKO_PASSWORD")!;
    let first = true;
    const release = hold((url) => url.includes("/check") && first && !(first = false));     // only the first waits
    await userEvent.type(field, "old");
    await userEvent.click(within(dialog).getByRole("button", { name: "Check" }));
    await userEvent.clear(field);
    await userEvent.type(field, "new");
    await userEvent.click(within(dialog).getByRole("button", { name: "Check" }));
    await waitFor(() => expect(dialog.querySelector("#check-out")).toHaveTextContent("Iiko with new answered every question."));
    await release();                                                     // the older check answers last
    expect(dialog.querySelector("#check-out")).toHaveTextContent("Iiko with new answered every question.");
  });

  it("keeps the dialog open with the server's refusal, and saves with Enter", async () => {
    let n = 0;
    const { calls, gets } = await openConnections({
      [`POST ${PATH}/connect`]: () => (n++
        ? { body: { message: "Iiko is connected: the agents now answer with its real data.", restarted: false } }
        : { status: 400, body: { error: "Fill in: IIKO_PASSWORD.", code: "data.keys_missing" } }),
    });
    await userEvent.click(within(card("iiko")).getByRole("button", { name: "Connect" }));
    const dialog = screen.getByRole("dialog");
    const save = within(dialog).getByRole("button", { name: "Save and use real data" });
    await userEvent.click(save);
    await waitFor(() => expect(within(dialog).getByRole("alert")).toHaveTextContent("Fill in: IIKO_PASSWORD."));
    expect(posts(calls, "/connect")[0].body).toEqual({ connector: "iiko", values: {} });
    expect(save).toBeEnabled();
    expect(gets()).toHaveLength(1);
    await userEvent.type(dialog.querySelector("#key-IIKO_PASSWORD")!, "pw{Enter}");
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(posts(calls, "/connect")[1].body).toEqual({ connector: "iiko", values: { IIKO_PASSWORD: "pw" } });
    expect(screen.getByRole("status")).toHaveTextContent(/^Iiko is connected: the agents now answer with its real data\.$/);
    await waitFor(() => expect(gets()).toHaveLength(2));
  });

  it("waits on Save while it saves; closed meanwhile, it leaves the next dialog open", async () => {
    const { calls, gets } = await openConnections({
      [`POST ${PATH}/connect`]: { body: { message: "Didox is connected: the agents now answer with its real data.", restarted: false } },
    });
    await userEvent.click(within(card("didox")).getByRole("button", { name: "Change keys" }));
    let dialog = screen.getByRole("dialog");
    expect(within(dialog).getByRole("heading", { level: 3 })).toHaveTextContent("Connect Didox");
    expect(dialog.querySelector("form > p.note")).toHaveTextContent("Copied into the company's database: invoices · Personal data: yes");
    expect(within(dialog).queryByRole("link")).toBeNull();               // no documentation address
    const release = hold((url) => url.includes("/connect"));
    const save = within(dialog).getByRole("button", { name: "Save and use real data" });
    await userEvent.click(save);
    expect(save).toBeDisabled();
    expect(within(dialog).getByRole("button", { name: "Cancel" })).toBeEnabled();
    await userEvent.keyboard("{Escape}");
    await userEvent.click(within(card("iiko")).getByRole("button", { name: "Change system" }));
    await release();
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Didox is connected"));
    dialog = screen.getByRole("dialog");
    expect(within(dialog).getByRole("heading", { level: 3 })).toHaveTextContent("Change system");
    expect(posts(calls, "/connect")).toHaveLength(1);
    await waitFor(() => expect(gets()).toHaveLength(2));
  });

  it("shows a refused check in its own box, not in the dialog's banner", async () => {
    const { calls } = await openConnections({
      [`POST ${PATH}/check`]: { status: 400, body: { error: "IIKO_PASSWORD must be one line of text.", code: "data.value_bad" } },
    });
    await userEvent.click(within(card("iiko")).getByRole("button", { name: "Connect" }));
    const dialog = screen.getByRole("dialog");
    await userEvent.type(dialog.querySelector("#key-IIKO_LOGIN")!, "login");
    await userEvent.click(within(dialog).getByRole("button", { name: "Check" }));
    await waitFor(() => expect(dialog.querySelector("#check-out > .check.bad > b")).toHaveTextContent("IIKO_PASSWORD must be one line of text."));
    expect(dialog.querySelector(".modal-error")).not.toBeVisible();
    expect(posts(calls, "/check")[0].body).toEqual({ connector: "iiko", values: { IIKO_LOGIN: "login" } });
    expect(posts(calls, "/check")[0].url).toBe("/api/data/connections/check?lang=en");
    expect(posts(calls, "/check")[0].headers["x-csrf-token"]).toBe("csrf-1");
  });

  it("speaks the page's language", async () => {
    const { gets } = await openConnections();
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    await waitFor(() => expect(gets()).toHaveLength(2));
    await userEvent.click(within(card("iiko")).getByRole("button", { name: "Ulash" }));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByRole("heading", { level: 3 })).toHaveTextContent("Iikoni ulash");
    expect(dialog.querySelector(".lead")).toHaveTextContent(
      "Agentlar sales, stock savollariga Iiko tizimidagi haqiqiy ma’lumotlar bilan javob beradi.");
    expect(dialog.querySelector("#key-IIKO_LOGIN")).toHaveAttribute("placeholder", "Saqlangan — o‘zgartirmaslik uchun bo‘sh qoldiring");
    expect(dialog.querySelector(".hint")).toHaveTextContent("Qayerda: iikoOffice → Settings → API");
    expect(within(dialog).getByRole("link")).toHaveTextContent("Iiko API hujjatlari");
    expect(dialog.querySelector("form > p.note")).toHaveTextContent("Kompaniya bazasiga nusxalanadi: nothing · Shaxsiy ma’lumot: yo‘q");
    expect(Array.from(dialog.querySelectorAll(".actions > button")).map((b) => b.textContent))
      .toEqual(["Bekor qilish", "Tekshirish", "Saqlash va haqiqiy ma’lumotga o‘tish"]);
  });

  it("shows the spreadsheet's refusal in its banner and stays (only Change system goes to the Spreadsheets page)", async () => {
    const { calls, gets } = await openConnections({
      [`POST ${PATH}/connect`]: { status: 409, body: { error: "Choose the spreadsheet for stock on the Spreadsheets page.", code: "sheet.pick" } },
    });
    await userEvent.click(within(card("iiko")).getByRole("button", { name: "Connect" }));
    const dialog = screen.getByRole("dialog");
    const save = within(dialog).getByRole("button", { name: "Save and use real data" });
    await userEvent.click(save);
    await waitFor(() => expect(within(dialog).getByRole("alert")).toHaveTextContent("Choose the spreadsheet for stock on the Spreadsheets page."));
    expect(screen.getByRole("dialog")).toBe(dialog);
    expect(save).toBeEnabled();
    expect(window.location.hash).toBe("#connections");
    expect(screen.getByRole("status")).toBeEmptyDOMElement();           // no toast
    expect(posts(calls, "/connect")).toHaveLength(1);
    expect(gets()).toHaveLength(1);
  });

  it("shows the red box for a failed save even when the answer says nothing", async () => {
    await openConnections();
    emptyAnswer((url) => url.includes("/connect"), 502);
    await userEvent.click(within(card("iiko")).getByRole("button", { name: "Connect" }));
    const dialog = screen.getByRole("dialog");
    const save = within(dialog).getByRole("button", { name: "Save and use real data" });
    await userEvent.click(save);
    const box = await within(dialog).findByRole("alert");
    expect(box).toHaveClass("banner", "bad", "modal-error");
    expect(box).toBeVisible();
    expect(box.querySelector(":scope > svg.i")).not.toBeNull();
    expect(box.querySelector(":scope > div")).toBeEmptyDOMElement();
    expect(save).toBeEnabled();
    expect(screen.getByRole("dialog")).toBe(dialog);
  });

  it("follows a language switch while it is open, keeping what was typed", async () => {
    const { gets } = await openConnections();
    await userEvent.click(within(card("iiko")).getByRole("button", { name: "Connect" }));
    const dialog = screen.getByRole("dialog");
    await userEvent.type(dialog.querySelector("#key-IIKO_PASSWORD")!, "typed");
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    await waitFor(() => expect(within(dialog).getByRole("heading", { level: 3 })).toHaveTextContent("Iikoni ulash"));
    expect(screen.getByRole("dialog")).toBe(dialog);
    expect(dialog.querySelector("#key-IIKO_PASSWORD")).toHaveValue("typed");
    expect(Array.from(dialog.querySelectorAll(".actions > button")).map((b) => b.textContent))
      .toEqual(["Bekor qilish", "Tekshirish", "Saqlash va haqiqiy ma’lumotga o‘tish"]);
    // the server's labels stay as they were when it opened (the system it was opened for)
    expect(dialog.querySelector(".lead")).toHaveTextContent("Agentlar sales, stock savollariga Iiko tizimidagi");
    await waitFor(() => expect(gets()).toHaveLength(2));
  });

  it("opens a documentation link only when it is a web address, and focuses Save when there is no key", async () => {
    await openConnections({ [`GET ${PATH}`]: { body: { ...PAGE, systems: [{ ...METRICOOL, keys: [], docs: "javascript:alert(1)" }] } } });
    await userEvent.click(within(card("metricool")).getByRole("button", { name: "Connect" }));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).queryByRole("link")).toBeNull();
    expect(dialog.querySelector("input")).toBeNull();
    expect(within(dialog).getByRole("button", { name: "Save and use real data" })).toHaveFocus();
  });
});

describe("the Change system dialog", () => {
  it("offers the other systems for each kind of question, this one checked", async () => {
    await openConnections();
    await userEvent.click(within(card("iiko")).getByRole("button", { name: "Change system" }));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByRole("heading", { level: 3 })).toHaveTextContent("Change system");
    expect(dialog.querySelector(".lead")).toBeNull();
    expect(dialog.querySelector("h3 + .banner.bad.modal-error + form")).not.toBeNull();
    const blocks = Array.from(dialog.querySelectorAll("form > .field-row"));
    expect(blocks.map((b) => b.querySelector(":scope > span")!.textContent)).toEqual(["Who answers sales questions?", "Who answers stock questions?"]);
    const options = (block: Element) => Array.from(block.querySelectorAll(".roles-pick > label.role-opt")).map((l) => {
      const radio = l.querySelector("input")!;
      return `${radio.name}=${radio.value}${radio.checked ? "*" : ""} ${l.querySelector("b")!.textContent}/${l.querySelector("small")!.textContent}`;
    });
    expect(options(blocks[0])).toEqual(["sw-pos=iiko* Iiko/now", "sw-pos=billz Billz/real data available", "sw-pos=poster Poster/planned"]);
    expect(options(blocks[1])).toEqual(["sw-stock=iiko* Iiko/now", "sw-stock=moysklad MoySklad/demo only"]);
    expect(within(dialog).getByRole("button", { name: "Save" })).toHaveFocus();
    expect(card("didox").querySelector('[data-sys="switch"]')).toBeNull();   // nothing else answers its questions
  });

  it("sends one change per kind of question, in order, then reads the cards again", async () => {
    const { calls, gets } = await openConnections({
      [`POST ${PATH}/switch`]: (call) => {
        const { capability, connector } = call.body as { capability: string; connector: string };
        return { body: { message: `${capability}: the agents now ask ${connector}.`, mode: "mock", restarted: true } };
      },
    });
    await userEvent.click(within(card("iiko")).getByRole("button", { name: "Change system" }));
    const dialog = screen.getByRole("dialog");
    await userEvent.click(within(dialog).getByRole("radio", { name: /Billz/ }));
    await userEvent.click(within(dialog).getByRole("radio", { name: /MoySklad/ }));
    await userEvent.click(within(dialog).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    const sent = posts(calls, "/switch");
    expect(sent.map((c) => c.body)).toEqual([{ capability: "pos", connector: "billz" }, { capability: "stock", connector: "moysklad" }]);
    expect(sent.every((c) => c.url === "/api/data/connections/switch?lang=en" && c.headers["x-csrf-token"] === "csrf-1")).toBe(true);
    expect(screen.getByRole("status")).toHaveTextContent(/^stock: the agents now ask moysklad\.$/);
    await waitFor(() => expect(gets()).toHaveLength(2));
  });

  it("changes nothing when nothing was chosen, and still reads the cards again", async () => {
    const { calls, gets } = await openConnections();
    await userEvent.click(within(card("iiko")).getByRole("button", { name: "Change system" }));
    await userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(posts(calls, "/switch")).toHaveLength(0);
    await waitFor(() => expect(gets()).toHaveLength(2));
  });

  it("sends the person to the Spreadsheets page when the spreadsheet's table is not chosen yet", async () => {
    const { calls, gets } = await openConnections({
      [`POST ${PATH}/switch`]: { status: 409, body: { error: "Choose the spreadsheet for stock on the Spreadsheets page.", code: "sheet.pick" } },
    });
    await userEvent.click(within(card("iiko")).getByRole("button", { name: "Change system" }));
    const dialog = screen.getByRole("dialog");
    await userEvent.click(within(dialog).getByRole("radio", { name: /Billz/ }));
    await userEvent.click(within(dialog).getByRole("radio", { name: /MoySklad/ }));
    await userEvent.click(within(dialog).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(screen.getByRole("status")).toHaveTextContent("Choose the spreadsheet for stock on the Spreadsheets page.");
    await waitFor(() => expect(window.location.hash).toBe("#sheets"));
    expect(posts(calls, "/switch")).toHaveLength(1);                     // it stops at the refusal
    expect(gets()).toHaveLength(1);
  });

  it("reads the cards again when a change is refused after an earlier one was made", async () => {
    let n = 0;
    const { calls, gets } = await openConnections({
      [`POST ${PATH}/switch`]: () => (n++
        ? { status: 404, body: { error: "This company does not use the system 'moysklad'.", code: "data.no_system" } }
        : { body: { message: "sales: the agents now ask Billz.", mode: "real", restarted: true } }),
    });
    await userEvent.click(within(card("iiko")).getByRole("button", { name: "Change system" }));
    const dialog = screen.getByRole("dialog");
    await userEvent.click(within(dialog).getByRole("radio", { name: /Billz/ }));
    await userEvent.click(within(dialog).getByRole("radio", { name: /MoySklad/ }));
    await userEvent.click(within(dialog).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(within(dialog).getByRole("alert")).toHaveTextContent("This company does not use the system 'moysklad'."));
    expect(posts(calls, "/switch").map((c) => c.body)).toEqual([
      { capability: "pos", connector: "billz" }, { capability: "stock", connector: "moysklad" }]);
    expect(screen.getByRole("status")).toHaveTextContent("sales: the agents now ask Billz.");
    await waitFor(() => expect(gets()).toHaveLength(2));               // the first change shows behind the dialog
    expect(screen.getByRole("dialog")).toBe(dialog);
    expect(within(dialog).getByRole("button", { name: "Save" })).toBeEnabled();
  });

  it("shows the red box for a refusal that says nothing, and lets Save be pressed again", async () => {
    await openConnections();
    emptyAnswer((url) => url.includes("/switch"), 504);
    await userEvent.click(within(card("iiko")).getByRole("button", { name: "Change system" }));
    const dialog = screen.getByRole("dialog");
    await userEvent.click(within(dialog).getByRole("radio", { name: /Billz/ }));
    const save = within(dialog).getByRole("button", { name: "Save" });
    await userEvent.click(save);
    const box = await within(dialog).findByRole("alert");
    expect(box).toBeVisible();
    expect(box.querySelector(":scope > svg.i")).not.toBeNull();
    expect(box.querySelector(":scope > div")).toBeEmptyDOMElement();
    expect(save).toBeEnabled();
    expect(screen.getByRole("dialog")).toBe(dialog);
  });

  it("keeps the dialog open with any other refusal", async () => {
    const { gets } = await openConnections({
      [`POST ${PATH}/switch`]: { status: 404, body: { error: "This company does not use the system 'billz'.", code: "data.no_system" } },
    });
    await userEvent.click(within(card("iiko")).getByRole("button", { name: "Change system" }));
    const dialog = screen.getByRole("dialog");
    await userEvent.click(within(dialog).getByRole("radio", { name: /Billz/ }));
    await userEvent.click(within(dialog).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(within(dialog).getByRole("alert")).toHaveTextContent("This company does not use the system 'billz'."));
    expect(screen.getByRole("dialog")).toBe(dialog);
    expect(gets()).toHaveLength(1);
  });
});
