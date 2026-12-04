import { act, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { Me } from "../../../lib/api";
import { META, OPERATOR, OWNER, renderMonitor } from "../../../test/monitor";
import { hue } from "../format";
import { go, hold, unreachable } from "../people/testing";
import type { Bucket, InsightsResponse } from "./insights";

const hours = (at: Record<number, [number, number]>): Bucket[] =>
  Array.from({ length: 24 }, (_, h) => ({ key: `${String(h).padStart(2, "0")}:00`, n: at[h]?.[0] ?? 0, bad: at[h]?.[1] ?? 0 }));

const INSIGHTS: InsightsResponse = {
  range: "today",
  since: "2026-10-07T19:00:00+00:00",
  series: hours({ 8: [3, 1], 9: [4, 0] }),
  agents: [
    { agent: "bi.bi", questions: 4, failed: 0, refused: 0 },
    { agent: "leadership.coo", questions: 2, failed: 1, refused: 0 },
    { agent: "hr.hr", questions: 1, failed: 0, refused: 0 },
    { agent: "hr.payroll", questions: 2, failed: 0, refused: 0 },        // not in meta: HR, from its id
    { agent: "sales.rep", questions: 0, failed: 0, refused: 3 },         // nothing but refusals: no bar
  ],
  fronts: [
    { front: "main", questions: 6, people: 4 },
    { front: "shop", questions: 3, people: 1 },
    { front: "old", questions: 0, people: 2 },
  ],
  work: [
    { agent: "leadership.coo", runs: 12, delegations: 3, scheduled: 1, failed: 2, seconds: 42.4, steps: 40, cost: 0.734 },
    { agent: "bi.bi", runs: 1234, delegations: 0, scheduled: 0, failed: 0, seconds: null, steps: 5, cost: 0.004 },
  ],
  tools: [
    { name: "delegate", calls: 9, demo: 0, errors: 0, system: null },
    { name: "pos__sales_summary", calls: 8, demo: 2, errors: 1, system: "Iiko" },
    { name: "web_search", calls: 4, demo: 0, errors: 0, system: null },
    { name: "report", calls: 3, demo: 0, errors: 0, system: null },
    { name: "custom_tool", calls: 1, demo: 0, errors: 2, system: null },
  ],
  models: [
    { model: "claude-opus-5-5", calls: 10, input: 1000, output: 500, cache_read: 2500, cost: 1.25 },
    { model: "speech:groq", calls: 2, input: 0, output: 0, cache_read: 0, cost: 0.003 },
    { model: null, calls: 1, input: 5, output: 1, cache_read: 0, cost: 0 },
  ],
  hours: [{ d: 1, h: 9, n: 4 }, { d: 3, h: 14, n: 1 }, { d: 7, h: 0, n: 2 }],
};

const WEEK: Bucket[] = ["02", "03", "04", "05", "06", "07", "08"].map((d, i) => ({ key: `2026-10-${d}`, n: i, bad: 0 }));

const page = () => document.getElementById("insights-page")!;
const panel = (title: string) => Array.from(page().querySelectorAll<HTMLElement>(".panel"))
  .find((p) => p.querySelector("h3")!.textContent === title)!;
const chart = () => document.querySelector<SVGSVGElement>("#chart svg.chart")!;
const columns = () => Array.from(chart().querySelectorAll("g.col"));
const ticks = () => Array.from(chart().querySelectorAll(":scope > text.axis")).map((x) => x.textContent);
const xLabels = () => Array.from(chart().querySelectorAll("g.col text.axis")).map((x) => x.textContent);
const rows = (title: string) => Array.from(panel(title).querySelectorAll("tbody tr"))
  .map((tr) => Array.from(tr.querySelectorAll("td")).map((td) => td.textContent));
const heads = (title: string) => Array.from(panel(title).querySelectorAll("thead th")).map((th) => th.textContent);
const bars = (title: string) => Array.from(panel(title).querySelectorAll(".hbar")).map((b) => ({
  label: b.querySelector(".lbl span[title]")!.textContent,
  title: b.querySelector(".lbl span[title]")!.getAttribute("title"),
  dot: b.querySelector(".dot")!.getAttribute("style"),
  bar: b.querySelector(".track i")!.getAttribute("style"),
  v: b.querySelector(".v")!.textContent,
  tip: b.getAttribute("data-tip"),
}));
const cell = (row: number, h: number) => page().querySelectorAll(".heat > *")[25 + row * 25 + 1 + h];

/** The chart box's width (jsdom lays nothing out: 0 means "not measured", as in a hidden view). */
function chartWidth(initial: number) {
  const box = { width: initial };
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockImplementation(function (this: HTMLElement) {
    return this.id === "chart" ? box.width : 0;
  });
  return box;
}

/** The Insights view with these answers, once its panels are there. */
async function openInsights(routes: Parameters<typeof renderMonitor>[1] = {}, hash = "#insights", me: Me = OWNER) {
  const shown = await renderMonitor(hash, { "GET /api/monitor/insights": { body: INSIGHTS }, ...routes }, me);
  await waitFor(() => expect(page().querySelector(".grid2")).not.toBeNull());
  return shown;
}

describe("the Insights view", () => {
  it("asks for the range's numbers when it opens: a GET, no language, no body, no CSRF value", async () => {
    const { calls } = await openInsights();
    const asked = calls.filter((c) => c.path === "/api/monitor/insights");
    expect(asked).toHaveLength(1);
    expect(asked[0].method).toBe("GET");
    expect(asked[0].url).toBe("/api/monitor/insights?range=today");
    expect(asked[0].body).toBeUndefined();
    expect(asked[0].headers["x-csrf-token"]).toBeUndefined();
    expect(asked[0].headers["x-agentco-token"]).toBeUndefined();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Insights");
  });

  it("asks for the range in the address, and sends the one-time key when this tab holds one", async () => {
    window.sessionStorage.setItem("agentco-token", "key-1");
    const { calls } = await openInsights({}, "#insights?range=7d", OPERATOR);
    const asked = calls.filter((c) => c.path === "/api/monitor/insights");
    expect(asked.map((c) => c.url)).toEqual(["/api/monitor/insights?range=7d"]);
    expect(asked[0].headers["x-agentco-token"]).toBe("key-1");
    expect(asked[0].headers["x-csrf-token"]).toBeUndefined();
  });

  it("shows a skeleton panel until the first answer", async () => {
    await renderMonitor("#live", { "GET /api/monitor/insights": { body: INSIGHTS } });
    const held = hold("/api/monitor/insights");
    await go("#insights");
    await waitFor(() => expect(held).toHaveLength(1));
    expect(page().querySelectorAll(".panel")).toHaveLength(1);
    expect(page().querySelectorAll(".panel .sk.l1, .panel .sk.l3")).toHaveLength(3);
    await held[0].release();
    await waitFor(() => expect(page().querySelectorAll(".panel")).toHaveLength(7));
    expect(page().querySelector(".sk")).toBeNull();
  });

  it("puts the panels in the old order", async () => {
    await openInsights();
    expect(Array.from(page().querySelectorAll(".panel h3")).map((h) => h.textContent)).toEqual([
      "Questions over time", "Departments asked", "Channels", "Agents at work", "Systems and tools", "Models and cost",
      "Busiest hours"]);
    expect(page().querySelectorAll(":scope > .grid2")).toHaveLength(2);
    expect(panel("Questions over time").querySelector(".lead"))
      .toHaveTextContent("Questions per hour; the part that failed or was refused in red.");
  });

  it("draws today's questions per hour, as wide as its box, the failed part in red", async () => {
    chartWidth(1000);
    await openInsights();
    expect(chart()).toHaveAttribute("viewBox", "0 0 1000 190");
    expect(chart()).toHaveAttribute("role", "img");
    expect(chart()).toHaveAccessibleName("Questions over time");
    expect(columns()).toHaveLength(24);
    expect(ticks()).toEqual(["0", "2", "4"]);
    expect(Array.from(chart().querySelectorAll(":scope > line.grid")).map((l) => l.getAttribute("y1"))).toEqual(["168", "88", "8"]);
    expect(xLabels()).toEqual(["00", "02", "04", "06", "08", "10", "12", "14", "16", "18", "20", "22"]);   // every second
    expect(columns()[8]).toHaveAttribute("data-tip", "08:00 · 3 questions · 1 failed or refused");
    expect(columns()[9]).toHaveAttribute("data-tip", "09:00 · 4 questions");
    expect(columns()[0]).toHaveAttribute("data-tip", "00:00 · 0 questions");
    const hit = columns()[8].querySelector("rect.hit")!;
    const step = (1000 - 30) / 24;
    expect(Number(hit.getAttribute("x"))).toBeCloseTo(30 + 8 * step);
    expect(hit).toHaveAttribute("y", "8");
    expect(hit).toHaveAttribute("height", "160");
    expect(Number(hit.getAttribute("width"))).toBeCloseTo(step);
    const blue = columns()[8].querySelector("rect.bar:not(.bad)")!;
    expect(blue).toHaveAttribute("y", "48");
    expect(blue).toHaveAttribute("height", "120");
    expect(Number(blue.getAttribute("width"))).toBeCloseTo(step * 0.62);
    expect(Number(blue.getAttribute("rx"))).toBe(4);
    const red = columns()[8].querySelector("rect.bar.bad")!;
    expect(red).toHaveAttribute("y", "128");
    expect(red).toHaveAttribute("height", "40");
    expect(columns()[0].querySelector("rect.bar")).toBeNull();
    expect(columns()[9].querySelector("rect.bar.bad")).toBeNull();
  });

  it("draws 600 wide when the box cannot be measured, and never under 280", async () => {
    await openInsights();
    expect(chart()).toHaveAttribute("viewBox", "0 0 600 190");
    expect(xLabels()).toEqual(["00", "03", "06", "09", "12", "15", "18", "21"]);
  });

  it("keeps the chart at least 280 wide", async () => {
    chartWidth(200);
    await openInsights();
    expect(chart()).toHaveAttribute("viewBox", "0 0 280 190");
  });

  it("draws 7 days per day, with the company's dates", async () => {
    await openInsights({ "GET /api/monitor/insights": { body: { ...INSIGHTS, range: "7d", series: WEEK } } }, "#insights?range=7d");
    expect(panel("Questions over time").querySelector(".lead")).toHaveTextContent("Questions per day;");
    expect(xLabels()).toEqual(["2 Oct", "3 Oct", "4 Oct", "5 Oct", "6 Oct", "7 Oct", "8 Oct"]);
    expect(columns()[6]).toHaveAttribute("data-tip", "8 Oct · 6 questions");
    expect(ticks()).toEqual(["0", "3", "6"]);
  });

  it("keeps the questions' scale when a day has more failed or refused, the red bar on its baseline, inside the plot", async () => {
    await openInsights({ "GET /api/monitor/insights": { body: { ...INSIGHTS, range: "7d",
      series: [{ key: "2026-10-06", n: 2, bad: 0 }, { key: "2026-10-07", n: 1, bad: 3 }, { key: "2026-10-08", n: 0, bad: 5 }] } } });
    expect(ticks()).toEqual(["0", "1", "2"]);                               // n only, as the old page
    const blue = (i: number) => columns()[i].querySelector("rect.bar:not(.bad)");
    const red = (i: number) => columns()[i].querySelector("rect.bar.bad")!;
    expect(blue(0)).toHaveAttribute("y", "8");
    expect(blue(0)).toHaveAttribute("height", "160");
    expect(blue(1)).toHaveAttribute("y", "88");
    expect(red(1)).toHaveAttribute("y", "88");                              // no taller than the blue one
    expect(red(1)).toHaveAttribute("height", "80");
    expect(blue(2)).toBeNull();
    expect(red(2)).toHaveAttribute("y", "8");                               // only red: the whole plot, not above it
    expect(red(2)).toHaveAttribute("height", "160");
    expect(columns()[1]).toHaveAttribute("data-tip", "7 Oct · 1 questions · 3 failed or refused");
  });

  it("draws an empty period with one tick per value", async () => {
    await openInsights({ "GET /api/monitor/insights": { body: { ...INSIGHTS, series: hours({}) } } });
    expect(ticks()).toEqual(["0", "1"]);
    expect(chart().querySelector("rect.bar")).toBeNull();
    expect(columns()).toHaveLength(24);
  });

  it("draws the chart again when the window's size changes, only while the view is shown", async () => {
    const box = chartWidth(1000);
    const { calls } = await openInsights();
    box.width = 700;
    act(() => {
      window.dispatchEvent(new Event("resize"));
    });
    expect(chart()).toHaveAttribute("viewBox", "0 0 1000 190");             // 150 ms later
    await waitFor(() => expect(chart()).toHaveAttribute("viewBox", "0 0 700 190"));
    expect(calls.filter((c) => c.path === "/api/monitor/insights")).toHaveLength(1);
    await go("#people");
    box.width = 500;
    act(() => {
      window.dispatchEvent(new Event("resize"));
    });
    await new Promise((r) => setTimeout(r, 200));
    expect(chart()).toHaveAttribute("viewBox", "0 0 700 190");
    const held = hold("/api/monitor/insights");
    await go("#insights");                                                  // shown again: measured again at once
    expect(chart()).toHaveAttribute("viewBox", "0 0 500 190");
    await waitFor(() => expect(held).toHaveLength(1));
    await held[0].release();
  });

  it("draws an answer that lands while the view is hidden 600 wide, and measures it when shown", async () => {
    chartWidth(1000);
    await renderMonitor("#live", { "GET /api/monitor/insights": { body: INSIGHTS } });
    const held = hold("/api/monitor/insights");
    await go("#insights");
    await waitFor(() => expect(held).toHaveLength(1));
    await go("#live");
    await held[0].release();
    await waitFor(() => expect(chart()).toHaveAttribute("viewBox", "0 0 600 190"));
    await go("#insights");
    expect(chart()).toHaveAttribute("viewBox", "0 0 1000 190");
    await waitFor(() => expect(held).toHaveLength(2));
    await held[1].release();
  });

  it("draws the chart again at its box's width when the language changes, as the old page did", async () => {
    const box = chartWidth(1000);
    const { calls } = await openInsights();
    box.width = 820;                                     // the column got narrower without a window resize
    expect(chart()).toHaveAttribute("viewBox", "0 0 1000 190");
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    expect(chart()).toHaveAttribute("viewBox", "0 0 820 190");
    expect(calls.filter((c) => c.path === "/api/monitor/insights")).toHaveLength(1);
  });

  it("draws hours or days by the range the server answered for", async () => {
    await openInsights({ "GET /api/monitor/insights": { body: { ...INSIGHTS, range: "30d", series: WEEK } } });
    expect(panel("Questions over time").querySelector(".lead")).toHaveTextContent("Questions per day;");
    expect(xLabels()[0]).toBe("2 Oct");
  });

  it("shows the departments asked, the most first, without the empty ones", async () => {
    await openInsights();
    expect(bars("Departments asked")).toEqual([
      { label: "Analytics", title: "Analytics", dot: "--c: #2f8fd8;", bar: "--c: #2f8fd8; --w: 100.0;", v: "4", tip: null },
      { label: "HR", title: "HR", dot: `--c: ${hue("hr")};`, bar: `--c: ${hue("hr")}; --w: 75.0;`, v: "3", tip: null },
      { label: "Leadership", title: "Leadership", dot: "--c: #7c5ce0;", bar: "--c: #7c5ce0; --w: 50.0;", v: "2", tip: null },
    ]);
  });

  it("shows the channels in the server's order, apps in teal, how many people on hover", async () => {
    await openInsights();
    expect(bars("Channels")).toEqual([
      { label: "Main bot", title: "Main bot", dot: "--c: #2f8fd8;", bar: "--c: #2f8fd8; --w: 100.0;", v: "6", tip: "People: 4" },
      { label: "Shop app", title: "Shop app", dot: "--c: #0e9f8e;", bar: "--c: #0e9f8e; --w: 50.0;", v: "3", tip: "People: 1" },
      { label: "old", title: "old", dot: "--c: #2f8fd8;", bar: "--c: #2f8fd8; --w: 0.0;", v: "0", tip: "People: 2" },
    ]);
  });

  it("shows the agents' work: turns, delegations, time, steps, failures, cost", async () => {
    await openInsights();
    const agents = panel("Agents at work");
    expect(agents.querySelector(".scroll-x > table.table")).not.toBeNull();
    expect(heads("Agents at work")).toEqual(["Agent", "Turns", "Delegated", "Avg time", "Steps", "Failed", "Cost"]);
    expect(rows("Agents at work")).toEqual([
      ["ZAZarinaCOO", "12", "3", "42 s", "40", "2", "$0.734"],
      ["ANAnalystAnalytics", "1,234", "0", "—", "5", "0", "$0.0040"],
    ]);
    const avatar = agents.querySelector(".agent-cell .av.agent.sm")!;
    expect(avatar).toHaveAttribute("title", "Zarina · COO");
    expect(avatar.getAttribute("style")).toBe("--c: #7c5ce0;");
    expect(agents.querySelector("tbody tr td:nth-child(6) .mini.err")).toHaveTextContent("2");
    expect(agents.querySelectorAll("tbody tr")[1].querySelector(".mini")).toBeNull();
  });

  it("shows the systems and tools the agents used, without their own delegate and report", async () => {
    await openInsights();
    const tools = panel("Systems and tools");
    expect(tools.querySelector("thead")).toBeNull();
    expect(tools.querySelector(":scope > table.table")).not.toBeNull();        // straight in its panel, as the old page
    expect(rows("Systems and tools")).toEqual([
      ["Iiko (restaurant POS) · sales summary", "8", "Demo 25% 1 failed"],
      ["web search", "4", ""],
      ["custom tool", "1", " 2 failed"],
    ]);
    expect(tools.querySelector(".mini.demo")).toHaveTextContent("Demo 25%");
    expect(tools.querySelectorAll(".mini.err")).toHaveLength(2);
  });

  it("shows the models and their cost, tokens in with what was read from the cache", async () => {
    await openInsights();
    expect(heads("Models and cost")).toEqual(["Model", "Calls", "Tokens in", "Tokens out", "Cost"]);
    expect(panel("Models and cost").querySelector(":scope > table.table")).not.toBeNull();
    expect(rows("Models and cost")).toEqual([
      ["Opus 5.5", "10", "3,500", "500", "$1.25"],
      ["speech:groq", "2", "0", "0", "$0.0030"],
      ["", "1", "5", "1", "$0"],
    ]);
  });

  it("shows no money on the subscription", async () => {
    await openInsights({ "GET /api/monitor/meta": { body: { ...META, provider: "claude-code" } } });
    expect(heads("Agents at work")).toEqual(["Agent", "Turns", "Delegated", "Avg time", "Steps", "Failed"]);
    expect(heads("Models and cost")).toEqual(["Model", "Calls", "Tokens in", "Tokens out"]);
    expect(rows("Agents at work")[0]).toHaveLength(6);
    expect(rows("Models and cost")[0]).toHaveLength(4);
  });

  it("shows the busiest hours by weekday, the busiest cell full colour, each with its count on hover", async () => {
    await openInsights();
    const heat = page().querySelector(".heat")!;
    expect(heat.children).toHaveLength(25 * 8);
    const head = Array.from(heat.children).slice(0, 25).map((x) => x.textContent);
    expect(head).toEqual(["", "0", "", "", "3", "", "", "6", "", "", "9", "", "", "12", "", "", "15", "", "", "18", "", "", "21", "", ""]);
    expect(Array.from(heat.children).slice(1, 25).every((x) => x.classList.contains("hh"))).toBe(true);
    expect(Array.from(heat.children).filter((_, i) => i % 25 === 0).slice(1).map((x) => x.textContent))
      .toEqual(["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]);
    expect(cell(0, 9)).toHaveClass("cell");
    expect(cell(0, 9).getAttribute("style")).toBe("--w: 100;");
    expect(cell(0, 9)).toHaveAttribute("data-tip", "Mon 09:00 · 4 questions");
    expect(cell(2, 14).getAttribute("style")).toBe("--w: 25;");
    expect(cell(6, 0).getAttribute("style")).toBe("--w: 50;");
    expect(cell(1, 5).getAttribute("style")).toBe("--w: 0;");
    expect(cell(1, 5)).toHaveAttribute("data-tip", "Tue 05:00 · 0 questions");
  });

  it("gives a quiet hour at least a trace of colour", async () => {
    await openInsights({ "GET /api/monitor/insights": { body: { ...INSIGHTS, hours: [{ d: 2, h: 10, n: 100 }, { d: 2, h: 11, n: 1 }] } } });
    expect(cell(1, 11).getAttribute("style")).toBe("--w: 12;");
  });

  it("says nothing happened yet where the period has nothing", async () => {
    await openInsights({ "GET /api/monitor/insights": { body: { ...INSIGHTS, series: hours({}), agents: [{ agent: "bi.bi", questions: 0, failed: 0, refused: 1 }],
      fronts: [], work: [], tools: [{ name: "delegate", calls: 3, demo: 0, errors: 0, system: null }], models: [], hours: [] } } });
    for (const title of ["Departments asked", "Channels", "Agents at work", "Systems and tools", "Models and cost"]) {
      expect(panel(title).querySelector("p.note")).toHaveTextContent("Nothing in this period yet.");
      expect(panel(title).querySelector("table, .hbars")).toBeNull();
    }
    expect(page().querySelectorAll(".heat .cell")).toHaveLength(7 * 24);
    expect(chart()).not.toBeNull();
  });

  it("keeps what it shows while it asks again, and shows the skeleton for another range", async () => {
    await openInsights();
    await go("#live");
    const held = hold("/api/monitor/insights");
    await go("#insights");
    await waitFor(() => expect(held).toHaveLength(1));
    expect(page().querySelectorAll(".panel")).toHaveLength(7);
    await held[0].release();
    await userEvent.click(screen.getByRole("button", { name: "30 days" }));
    await waitFor(() => expect(held).toHaveLength(2));
    expect(held[1].url).toBe("/api/monitor/insights?range=30d");
    expect(page().querySelectorAll(".panel")).toHaveLength(1);
    expect(page().querySelector(".sk")).not.toBeNull();
    await held[1].release();
    await waitFor(() => expect(page().querySelectorAll(".panel")).toHaveLength(7));
  });

  it("drops what it holds when the range is changed on another view, and asks for that range on the next visit", async () => {
    const { calls } = await openInsights({ "GET /api/monitor/people": { body: { range: "today", since: INSIGHTS.since, people: [] } } });
    await go("#people");
    await userEvent.click(screen.getByRole("button", { name: "7 days" }));
    expect(calls.filter((c) => c.path === "/api/monitor/insights")).toHaveLength(1);    // not while it is hidden
    const held = hold("/api/monitor/insights");
    await go("#insights");
    await waitFor(() => expect(held).toHaveLength(1));
    expect(held[0].url).toBe("/api/monitor/insights?range=7d");
    expect(page().querySelectorAll(".panel")).toHaveLength(1);                          // the skeleton
    expect(page().querySelector(".sk")).not.toBeNull();
    await held[0].release();
    await waitFor(() => expect(page().querySelectorAll(".panel")).toHaveLength(7));
  });

  it("explains a database it cannot read, on this view only, and shows nothing", async () => {
    await renderMonitor("#insights", { "GET /api/monitor/insights": { status: 503, body: { error: "company.yaml has errors:\n  agents.x: unknown", code: "plan" } } });
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("The monitor can’t read the company’s data right now");
    expect(alert).toHaveTextContent("company.yaml has errors: agents.x: unknown");
    expect(page()).toBeEmptyDOMElement();
    await go("#people");
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("takes the banner off once the numbers can be read again", async () => {
    let down = true;
    await renderMonitor("#insights", { "GET /api/monitor/insights": () => (down ? { status: 503, body: { error: "db is down", code: "db" } } : { body: INSIGHTS }) });
    await screen.findByRole("alert");
    down = false;
    await go("#live");
    await go("#insights");
    await waitFor(() => expect(page().querySelectorAll(".panel")).toHaveLength(7));
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("asks again on Back or Forward over a question after a failed load (as the old page: nothing held)", async () => {
    let down = true;
    const { calls } = await renderMonitor("#insights", { "GET /api/monitor/insights": () => (down ? { status: 503, body: { error: "db is down", code: "db" } } : { body: INSIGHTS }) });
    await screen.findByRole("alert");
    expect(page()).toBeEmptyDOMElement();
    down = false;
    await go("#insights?item=7");
    await waitFor(() => expect(page().querySelectorAll(".panel")).toHaveLength(7));
    await go("#insights");                                    // held now: not asked again
    await new Promise((r) => setTimeout(r, 20));
    expect(calls.filter((c) => c.path === "/api/monitor/insights")).toHaveLength(2);
  });

  it("shows nothing, and no banner, when the server refuses", async () => {
    const { calls } = await renderMonitor("#insights", { "GET /api/monitor/insights": { status: 403, body: { error: "Not allowed.", code: "auth.forbidden", permission: "monitor.view" } } });
    await waitFor(() => expect(calls.some((c) => c.path === "/api/monitor/insights")).toBe(true));
    await waitFor(() => expect(page()).toBeEmptyDOMElement());
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("shows nothing, and no banner, when the server cannot be reached (as the old page did)", async () => {
    await renderMonitor("#live", { "GET /api/monitor/insights": { body: INSIGHTS } });
    unreachable("/api/monitor/insights");
    await go("#insights");
    await waitFor(() => expect(page()).toBeEmptyDOMElement());                // the skeleton, then nothing
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("does not break on a resize after a failed load", async () => {
    let down = false;
    chartWidth(900);
    await openInsights({ "GET /api/monitor/insights": () => (down ? { status: 500, body: { error: "boom" } } : { body: INSIGHTS }) });
    down = true;
    await go("#live");
    await go("#insights");
    expect(await screen.findByRole("alert")).toHaveTextContent("boom");
    expect(page()).toBeEmptyDOMElement();
    act(() => {
      window.dispatchEvent(new Event("resize"));
    });
    await new Promise((r) => setTimeout(r, 200));
    expect(page()).toBeEmptyDOMElement();
  });

  it("speaks Uzbek without asking the server again", async () => {
    const { calls } = await openInsights({ "GET /api/monitor/insights": { body: { ...INSIGHTS, range: "7d", series: WEEK } } }, "#insights?range=7d");
    const asked = calls.filter((c) => c.path === "/api/monitor/insights").length;
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    expect(Array.from(page().querySelectorAll(".panel h3")).map((h) => h.textContent)).toEqual([
      "Savollar dinamikasi", "Qaysi bo‘limlardan so‘rashdi", "Kanallar", "Agentlar ishi", "Tizimlar va vositalar",
      "Modellar va narx", "Eng band soatlar"]);
    expect(panel("Savollar dinamikasi").querySelector(".lead"))
      .toHaveTextContent("Har kundagi savollar; xato yoki rad etilgan qismi qizilda.");
    expect(xLabels()).toEqual(["2-okt", "3-okt", "4-okt", "5-okt", "6-okt", "7-okt", "8-okt"]);
    expect(columns()[6]).toHaveAttribute("data-tip", "8-okt · 6 ta savol");
    expect(heads("Agentlar ishi")).toEqual(["Agent", "Ishlar", "Topshiriq", "O‘rtacha", "Qadam", "Xato", "Narx"]);
    expect(rows("Agentlar ishi")[1][1]).toBe((1234).toLocaleString("uz-Latn-UZ"));
    expect(rows("Tizimlar va vositalar").map((r) => r[0])).toEqual(["Iiko (restaurant POS) · sales summary", "internetdan qidiruv", "custom tool"]);
    expect(rows("Tizimlar va vositalar")[0][2]).toBe("Demo 25% 1 xato");
    expect(heads("Modellar va narx")).toEqual(["Model", "Chaqiruv", "Kirish token", "Chiqish token", "Narx"]);
    expect(bars("Kanallar")[0].tip).toBe("Odamlar: 4");
    const heat = page().querySelector(".heat")!;
    expect(Array.from(heat.children).filter((_, i) => i % 25 === 0).slice(1).map((x) => x.textContent))
      .toEqual(["Du", "Se", "Ch", "Pa", "Ju", "Sh", "Ya"]);
    expect(cell(0, 9)).toHaveAttribute("data-tip", "Du 09:00 · 4 ta savol");
    expect(calls.filter((c) => c.path === "/api/monitor/insights")).toHaveLength(asked);
  });

  it("shows a column's numbers in the tooltip under the pointer", async () => {
    await openInsights();
    const tip = document.getElementById("tip")!;
    act(() => {
      columns()[8].querySelector("rect.hit")!.dispatchEvent(new MouseEvent("mousemove", { bubbles: true, clientX: 50, clientY: 60 }));
    });
    expect(tip).toBeVisible();
    expect(tip).toHaveTextContent("08:00 · 3 questions · 1 failed or refused");
    act(() => {
      cell(0, 9).dispatchEvent(new MouseEvent("mousemove", { bubbles: true }));
    });
    expect(tip).toHaveTextContent("Mon 09:00 · 4 questions");
    act(() => {
      panel("Channels").querySelector(".hbar .v")!.dispatchEvent(new MouseEvent("mousemove", { bubbles: true }));
    });
    expect(tip).toHaveTextContent("People: 4");
    act(() => {
      panel("Departments asked").querySelector(".hbar .v")!.dispatchEvent(new MouseEvent("mousemove", { bubbles: true }));
    });
    expect(tip).not.toBeVisible();
  });
});
