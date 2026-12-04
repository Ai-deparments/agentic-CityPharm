/* The top of the Live view: the KPIs, the work in progress, the status tabs and the filters set — what they show for
   the server's numbers, and what each click asks of the server. The list itself: Feed.test.tsx. */
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { navigate } from "../../../lib/navigate";
import { FakeEventSource } from "../../../test/eventsource";
import { card, META, monitorServer, renderMonitor, STATS } from "../../../test/monitor";
import type { Call } from "../../../test/server";
import { MonitorPage } from "../MonitorPage";
import type { Stats } from "../types";
import { ago, feedCalls, holdPath, kpiTiles, statsCalls, work } from "./fixtures";

const LIVE_STATS: Stats = {
  ...STATS, questions: 42, prev_questions: 30, answered: 30, failed: 2, refused: 1, people: 7, prev_people: 3, p50: 4.2,
  p90: 75, spent_today: 1.5, budget: 20, flagged: 3, series: [{ key: "00:00", n: 0, bad: 0 }, { key: "01:00", n: 2, bad: 0 },
    { key: "02:00", n: 1, bad: 1 }],
};

const withStats = (more: Partial<Stats> = {}) => ({ "GET /api/monitor/stats": { body: { ...LIVE_STATS, ...more } } });
const tabs = () => within(document.getElementById("tabs")!);
const pills = () => within(document.getElementById("active")!);
const go = (hash: string) => act(() => {
  window.location.hash = hash;
  window.dispatchEvent(new HashChangeEvent("hashchange"));
});

/** The page at `hash` before it has the company (renderMonitor waits for it). */
function startPage(hash: string, routes: Parameters<typeof monitorServer>[0]) {
  window.history.replaceState(null, "", `/${hash}`);
  FakeEventSource.install();
  vi.spyOn(navigate, "to").mockImplementation(() => {});
  const server = monitorServer(routes);
  const metaHeld = holdPath("/api/monitor/meta");
  render(<MonitorPage />);
  return { ...server, metaHeld };
}

async function tilesShown() {
  await waitFor(() => expect(kpiTiles()).toHaveLength(6));
  await waitFor(() => expect(document.querySelector("#kpis .skel")).toBeNull());
  return kpiTiles();
}

describe("the KPIs", () => {
  it("shimmers six empty tiles until the numbers come, and says nothing when they fail with a 500", async () => {
    const { calls } = await renderMonitor("#live", { "GET /api/monitor/stats": { status: 500, body: { error: "boom" } } });
    await waitFor(() => expect(statsCalls(calls)).toHaveLength(1));
    await act(async () => {});
    expect(document.querySelectorAll("#kpis > .kpi.skel")).toHaveLength(6);
    expect(document.querySelectorAll("#kpis .kpi.skel .sk.big")).toHaveLength(6);
    expect(screen.queryByRole("alert")).toBeNull();
    expect(statsCalls(calls)[0].url).toBe("/api/monitor/stats?range=today");
  });

  it("shows the range's numbers: questions with their change and line, people, answer time, answered, needing a look, spending", async () => {
    await renderMonitor("#live", withStats());
    const [questions, people, time, answered, flagged, spent] = await tilesShown();
    expect(questions).toHaveTextContent("Questions42▲ 40% vs yesterday");
    expect(questions.querySelector(".sub .up")).toHaveTextContent("▲ 40%");
    expect(questions.querySelector("svg.spark path.line")).toHaveAttribute("d", "M0.0,24.0L38.0,2.0L76.0,13.0");
    expect(questions.querySelector("svg.spark path.area")).toHaveAttribute("d", "M0.0,24.0L38.0,2.0L76.0,13.0L76,26L0,26Z");
    expect(people).toHaveTextContent("People7/ 2of 2 members");                   // META has two people in company.yaml
    expect(people.querySelector(".value small")).toHaveTextContent("/ 2");
    expect(time).toHaveTextContent("Answer time4.2 s90% within 1 m 15 s");
    expect(answered).toHaveTextContent("Answered71%2 failed · 1 refused");
    expect(flagged.tagName).toBe("BUTTON");
    expect(flagged).toHaveClass("kpi", "alert");
    expect(flagged).toHaveTextContent("Needs a look3suspicious or refused");
    expect(spent).toHaveTextContent("Spent today$1.50of $20 daily budget");
    const meter = spent.querySelector(".meter")!;
    expect(meter.className).toBe("meter");
    expect((meter.querySelector("i") as HTMLElement).style.getPropertyValue("--w")).toBe("7.5");
    for (const tile of kpiTiles()) expect(tile.querySelector(".label svg.i.sm")).not.toBeNull();
  });

  it("says what changed against the period before, and nothing when both are empty", async () => {
    await renderMonitor("#live", {
      "GET /api/monitor/meta": { body: { ...META, people: {} } },
      ...withStats({ questions: 10, prev_questions: 20, people: 4, prev_people: 4, series: [{ key: "00:00", n: 3, bad: 0 }] }),
    });
    const [questions, people] = await tilesShown();
    expect(questions.querySelector(".sub")).toHaveTextContent("▼ 50% vs yesterday");
    expect(questions.querySelector(".sub .down")).toHaveTextContent("▼ 50%");
    expect(questions.querySelector("svg.spark")).toBeNull();                      // one point: no line
    expect(people.querySelector(".value")).toHaveTextContent(/^4$/);              // no company.yaml people: no "/ n"
    expect(people.querySelector(".sub")).toHaveTextContent(/^same as yesterday$/);
  });

  it("marks a rise from nothing, and leaves the line empty when there was nothing either time", async () => {
    await renderMonitor("#live", {
      "GET /api/monitor/meta": { body: { ...META, people: {} } },
      ...withStats({ questions: 3, prev_questions: 0, people: 0, prev_people: 0, answered: 0, p50: null, p90: null, flagged: 0 }),
    });
    const [questions, people, time, answered, flagged] = await tilesShown();
    expect(questions.querySelector(".sub")).toHaveTextContent(/^▲ vs yesterday$/);
    expect(people.querySelector(".sub")).toBeEmptyDOMElement();
    expect(time).toHaveTextContent("Answer time—no answers yet");
    expect(answered).toHaveTextContent("Answered0%");
    expect(flagged).not.toHaveClass("alert");
    expect(flagged).toHaveTextContent("Needs a look0all clear");
  });

  it("compares 7 or 30 days with the period before them", async () => {
    const answer = (call: Call) => ({ body: { ...LIVE_STATS, range: new URL(call.url, "http://test").searchParams.get("range") } });
    const { calls } = await renderMonitor("#live?range=7d", { "GET /api/monitor/stats": answer });
    const [questions] = await tilesShown();
    expect(statsCalls(calls)[0].url).toBe("/api/monitor/stats?range=7d");
    expect(questions.querySelector(".sub")).toHaveTextContent("▲ 40% vs previous period");
  });

  it("labels the numbers by their own range while another range's are still on their way", async () => {
    await renderMonitor("#live", {
      "GET /api/monitor/stats": (call) => (call.url.endsWith("range=today") ? { body: LIVE_STATS } : { status: 500, body: {} }),
    });
    const [questions] = await tilesShown();
    await userEvent.click(screen.getByRole("button", { name: "7 days" }));
    await act(async () => {});
    expect(questions.querySelector(".sub")).toHaveTextContent("vs yesterday");     // still today's numbers
  });

  it("keeps the focus on the tile that needs a look when the numbers come again", async () => {
    let flagged = 3;
    const { calls, stream } = await renderMonitor("#live", { "GET /api/monitor/stats": () => ({ body: { ...LIVE_STATS, flagged } }) });
    const tile = (await tilesShown())[4];
    tile.focus();
    expect(document.activeElement).toBe(tile);
    const asked = statsCalls(calls).length;
    flagged = 4;
    stream().send({ type: "ok" });                                              // the stream is back: the numbers again
    await waitFor(() => expect(kpiTiles()[4]).toHaveTextContent("Needs a look4"));
    expect(statsCalls(calls)).toHaveLength(asked + 1);
    expect(kpiTiles()[4]).toBe(tile);
    expect(document.activeElement).toBe(tile);
  });

  it("warns as the budget runs out", async () => {
    await renderMonitor("#live", withStats({ spent_today: 16 }));
    const spent = (await tilesShown())[5];
    expect(spent.querySelector(".meter")).toHaveClass("meter", "hot");
    expect((spent.querySelector(".meter i") as HTMLElement).style.getPropertyValue("--w")).toBe("80.0");
  });

  it("marks a spent budget", async () => {
    await renderMonitor("#live", withStats({ spent_today: 19.5 }));
    expect((await tilesShown())[5].querySelector(".meter")).toHaveClass("meter", "over");
  });

  it("shows no money on a Claude subscription", async () => {
    await renderMonitor("#live", {
      "GET /api/monitor/meta": { body: { ...META, provider: "claude-code" } },
      ...withStats(),
    });
    const spent = (await tilesShown())[5];
    expect(spent).toHaveTextContent("Subscription—no cost per question");
    expect(spent.querySelector(".meter")).toBeNull();
  });

  it("shows only the questions that need a look from their tile, and all again on a second click", async () => {
    const { calls } = await renderMonitor("#live", withStats());
    const flagged = (await tilesShown())[4];
    await userEvent.click(flagged);
    expect(window.location.hash).toBe("#live?status=flagged");
    await waitFor(() => expect(feedCalls(calls).at(-1)!.url).toBe("/api/monitor/feed?status=flagged&range=today&limit=30"));
    expect(tabs().getByRole("tab", { name: /^Needs a look/ })).toHaveAttribute("aria-selected", "true");
    await userEvent.click(kpiTiles()[4]);
    expect(window.location.hash).toBe("#live");
    await waitFor(() => expect(feedCalls(calls).at(-1)!.url).toBe("/api/monitor/feed?range=today&limit=30"));
    expect(feedCalls(calls).every((c) => c.method === "GET" && c.body === undefined)).toBe(true);
  });
});

describe("the work in progress", () => {
  it("is hidden while nothing is in progress", async () => {
    await renderMonitor();
    expect(document.getElementById("working")).not.toBeVisible();
    expect(document.getElementById("working")).toBeEmptyDOMElement();
  });

  it("shows each question being answered, then the background work, with who works and a running clock", async () => {
    const { stream } = await renderMonitor("#live", {
      "GET /api/monitor/feed": { body: { items: [card(5)], next: null, now: META.now } },
    });
    await screen.findByText("Question 5");
    stream().send({ type: "live", now: META.now, live: [
      work(1, { message: 5, started: ago(65), doing: { agent: "bi.bi", what: "tool", tool: "pos__sales_summary", at: null } }),
      work(2, { message: null, kind: "schedule", agent: "hr.hr" }),
      work(3, { message: null, kind: "console", agent: "leadership.coo", doing: { agent: "leadership.coo", what: "tool", tool: "web_search", at: null } }),
    ] });
    const strip = document.getElementById("working")!;
    expect(strip).toBeVisible();
    const buttons = within(strip).getAllByRole("button");
    expect(buttons).toHaveLength(3);
    expect(buttons[0]).toHaveTextContent(/^ANJasur → AnalystIiko \(restaurant POS\) · sales summary1:0[5-7]$/);
    expect(buttons[0].querySelector(".av.agent.sm")).toHaveAttribute("title", "Analyst · Analytics");
    expect((buttons[0].querySelector(".av") as HTMLElement).style.getPropertyValue("--c")).toBe("#2f8fd8");
    expect(buttons[0]).toHaveAttribute("data-open", "5");
    expect(buttons[1]).toHaveTextContent(/^HMScheduled work → HR manageris thinking0:0[5-7]$/);
    expect(buttons[1]).not.toHaveAttribute("data-open");
    expect(buttons[2]).toHaveTextContent(/Test from this computer → Zarinaweb search/);
  });

  it("opens a question's work with a history entry; background work opens nothing", async () => {
    const { stream } = await renderMonitor();
    stream().send({ type: "live", now: META.now, live: [work(1, { message: 5 }), work(2, { kind: "followup" })] });
    const [question, followup] = within(document.getElementById("working")!).getAllByRole("button");
    expect(followup).toHaveTextContent("Follow-up → HR manager");
    const before = window.history.length;
    await userEvent.click(followup);
    expect(window.location.hash).toBe("#live");
    await userEvent.click(question);
    expect(window.location.hash).toBe("#live?item=5");
    expect(window.history.length).toBe(before + 1);
  });

  it("names who asked as soon as their question is in the list", async () => {
    const { stream } = await renderMonitor();
    stream().send({ type: "live", now: META.now, live: [work(1, { message: 9 })] });
    const strip = document.getElementById("working")!;
    expect(within(strip).getByRole("button")).toHaveTextContent(/^HMHR manageris thinking/);
    stream().send({ type: "item", item: card(9, { status: "answering", person: { id: 4, name: "Dilnoza", kind: "guest", member: null } }) });
    expect(within(strip).getByRole("button")).toHaveTextContent(/^HMDilnoza → HR manageris thinking/);
  });

  it("shows the work that started while another view was shown, back on Live", async () => {
    const { stream } = await renderMonitor();
    go("#people");
    stream().send({ type: "live", now: META.now, live: [work(1, { kind: "schedule" })] });
    go("#live");
    const strip = document.getElementById("working")!;
    expect(strip).toBeVisible();
    expect(within(strip).getByRole("button")).toHaveTextContent(/^HMScheduled work → HR manageris thinking/);
  });

  it("goes when the work is done", async () => {
    const { stream } = await renderMonitor();
    stream().send({ type: "live", now: META.now, live: [work(1)] });
    expect(document.getElementById("working")).toBeVisible();
    stream().send({ type: "live", now: META.now, live: [] });
    expect(document.getElementById("working")).not.toBeVisible();
  });
});

describe("the status tabs", () => {
  it("counts for the range, and the questions being answered now", async () => {
    const { stream } = await renderMonitor("#live", withStats());
    await tilesShown();
    const all = tabs().getAllByRole("tab");
    expect(all.map((tab) => tab.textContent)).toEqual(["All", "Answering", "Answered", "Needs a look3", "Refused1", "Failed2"]);
    expect(all[0]).toHaveAttribute("aria-selected", "true");
    expect(all[0]).toHaveClass("tab", "on");
    expect(within(all[3]).getByText("3")).toHaveClass("n", "hot");
    expect(within(all[4]).getByText("1")).toHaveClass("n");
    expect(within(all[4]).getByText("1")).not.toHaveClass("hot");
    stream().send({ type: "live", now: META.now, live: [work(1, { message: 5 }), work(2, { message: 6 }), work(3)] });
    expect(tabs().getByRole("tab", { name: /^Answering/ })).toHaveTextContent("Answering2");
  });

  it("shows only one status, and all again with the same tab or All", async () => {
    const { calls } = await renderMonitor();
    await userEvent.click(tabs().getByRole("tab", { name: "Failed" }));
    expect(window.location.hash).toBe("#live?status=failed");
    await waitFor(() => expect(feedCalls(calls).at(-1)!.url).toBe("/api/monitor/feed?status=failed&range=today&limit=30"));
    expect(tabs().getByRole("tab", { name: "Failed" })).toHaveAttribute("aria-selected", "true");
    expect(tabs().getByRole("tab", { name: "All" })).toHaveAttribute("aria-selected", "false");
    await userEvent.click(tabs().getByRole("tab", { name: "Failed" }));
    expect(window.location.hash).toBe("#live");
    await userEvent.click(tabs().getByRole("tab", { name: "Answering" }));
    expect(window.location.hash).toBe("#live?status=answering");
    await userEvent.click(tabs().getByRole("tab", { name: "All" }));
    expect(window.location.hash).toBe("#live");
    await waitFor(() => expect(feedCalls(calls).at(-1)!.url).toBe("/api/monitor/feed?range=today&limit=30"));
  });

  it("are drawn only once the page has the company: in its language, with the address's tab on", async () => {
    const { metaHeld } = startPage("#live?status=failed&person=11&name=Jasur", {
      "GET /api/monitor/meta": { body: { ...META, language: "uz" } },
    });
    await waitFor(() => expect(document.getElementById("tabs")).not.toBeNull());
    expect(document.querySelector(".filters > #tabs")).toBeEmptyDOMElement();
    expect(document.getElementById("tabs")).toHaveAttribute("role", "tablist");
    expect(document.querySelector(".filters > #active")).toBeEmptyDOMElement();
    expect(document.querySelectorAll("#kpis > .kpi.skel")).toHaveLength(6);
    await metaHeld();
    await screen.findByText(META.company);
    expect(tabs().getAllByRole("tab").map((tab) => tab.textContent))
      .toEqual(["Hammasi", "Javob berilmoqda", "Javob berilgan", "Ko‘rib chiqing", "Rad etilgan", "Xatolar"]);
    expect(tabs().getByRole("tab", { name: "Xatolar" })).toHaveAttribute("aria-selected", "true");
    expect(tabs().getByRole("tab", { name: "Hammasi" })).toHaveAttribute("aria-selected", "false");
    expect(document.getElementById("active")).toHaveTextContent("Xodim: Jasur");
  });

  it("are not drawn when the company cannot be read", async () => {
    const { metaHeld } = startPage("#live", { "GET /api/monitor/meta": { status: 500, body: { error: "the server broke" } } });
    await metaHeld();
    expect(await screen.findByRole("alert")).toHaveTextContent("the server broke");
    expect(document.getElementById("tabs")).toBeEmptyDOMElement();
    expect(document.getElementById("active")).toBeEmptyDOMElement();
  });

  it("keeps the range when a status is chosen (the list of questions needing a look follows it)", async () => {
    const { calls } = await renderMonitor("#live?range=30d");
    await userEvent.click(tabs().getByRole("tab", { name: "Needs a look" }));
    expect(window.location.hash).toBe("#live?status=flagged&range=30d");
    await waitFor(() => expect(feedCalls(calls).at(-1)!.url).toBe("/api/monitor/feed?status=flagged&range=30d&limit=30"));
  });
});

describe("the filters set", () => {
  it("shows a pill for each, by name, and takes one off with its ×", async () => {
    const { calls } = await renderMonitor("#live?person=11&name=Jasur&front=shop&dept=bi&agent=hr.hr&q=un+narxi");
    expect([...document.querySelectorAll("#active .pill")].map((p) => p.textContent)).toEqual([
      "Person: Jasur", "Channel: Shop app", "Department: Analytics", "Agent: HR manager", "“un narxi”"]);
    await waitFor(() => expect(feedCalls(calls)).toHaveLength(1));
    expect(feedCalls(calls)[0].url)
      .toBe("/api/monitor/feed?person=11&front=shop&dept=bi&agent=hr.hr&q=un+narxi&range=today&limit=30");
    await userEvent.click(pills().getByRole("button", { name: "Close · Person: Jasur" }));
    expect(window.location.hash).toBe("#live?front=shop&dept=bi&agent=hr.hr&q=un+narxi");
    await waitFor(() => expect(feedCalls(calls).at(-1)!.url)
      .toBe("/api/monitor/feed?front=shop&dept=bi&agent=hr.hr&q=un+narxi&range=today&limit=30"));
    expect(screen.getByRole("searchbox")).toHaveValue("un narxi");
    await userEvent.click(pills().getByRole("button", { name: "Close · “un narxi”" }));
    expect(window.location.hash).toBe("#live?front=shop&dept=bi&agent=hr.hr");
    expect(screen.getByRole("searchbox")).toHaveValue("");
    expect(pills().queryByText("“un narxi”")).toBeNull();
  });

  it("names what the company does not know by its id", async () => {
    await renderMonitor("#live?person=42&front=web&dept=ops&agent=ops.lead%232");
    expect(document.getElementById("active")).toHaveTextContent("Person: #42Channel: webDepartment: opsAgent: ops.lead#2 · 2");
  });

  it("shows none without filters, and the status only as a tab", async () => {
    await renderMonitor("#live?status=refused");
    expect(document.getElementById("active")).toBeEmptyDOMElement();
    expect(tabs().getByRole("tab", { name: "Refused" })).toHaveClass("on");
  });
});

describe("the top of the view in Uzbek", () => {
  it("switches the KPIs, the work in progress, the tabs and the pills", async () => {
    const { stream } = await renderMonitor("#live?person=11&name=Jasur", withStats());
    await tilesShown();
    stream().send({ type: "live", now: META.now, live: [work(1, { kind: "schedule" })] });
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    const [questions, people, time, answered, flagged, spent] = kpiTiles();
    expect(questions).toHaveTextContent("Savollar42▲ 40% kechaga nisbatan");
    expect(people).toHaveTextContent("Odamlar7/ 22 ta a’zodan");
    expect(time).toHaveTextContent("Javob vaqti4.2 s90 foizi 1 m 15 s ichida");
    expect(answered).toHaveTextContent("Javob berildi71%2 xato · 1 rad etilgan");
    expect(flagged).toHaveTextContent("Ko‘rib chiqing3shubhali so‘rovlar");
    expect(spent).toHaveTextContent("Bugungi xarajat$1.50kunlik $20 byudjetdan");
    expect(tabs().getAllByRole("tab").map((tab) => tab.textContent))
      .toEqual(["Hammasi", "Javob berilmoqda", "Javob berilgan", "Ko‘rib chiqing3", "Rad etilgan1", "Xatolar2"]);
    expect(document.getElementById("active")).toHaveTextContent("Xodim: Jasur");
    expect(pills().getByRole("button", { name: "Yopish · Xodim: Jasur" })).toBeInTheDocument();
    expect(document.getElementById("working")).toHaveTextContent("Rejadagi ish → HR managero‘ylayapti");
  });
});
