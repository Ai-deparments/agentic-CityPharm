/* A department's and an agent's page: the card above their questions (who it is, its numbers for the range, a
   department's AI staff with their own), the way back to the Overview, and the tabs and the work in progress of that
   page alone. */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { META, renderMonitor, STATS } from "../../../test/monitor";
import { ORG, ORG_META, ORG_STATS } from "../fixtures";
import { feedCalls, kpiTiles, work } from "./fixtures";

const card = () => document.getElementById("org-summary")!;
const tile = (n: string) => card().querySelector<HTMLElement>(`.os-nums [data-n="${n}"]`)!;
const value = (n: string) => tile(n).querySelector(".value")!.textContent;
const rows = () => [...card().querySelectorAll<HTMLAnchorElement>("a.os-row")];
const cells = (row: HTMLElement) => [...row.querySelectorAll(".os-n")].map((c) => c.lastChild!.textContent);
const tabs = () => within(document.getElementById("tabs")!);

async function shown(hash: string, routes = {}) {
  const page = await renderMonitor(hash, { ...ORG, ...routes });
  await waitFor(() => expect(card().querySelector(".os-nums .kpi.skel")).toBeNull());
  return page;
}

describe("a department's page", () => {
  it("shows the department and its numbers for the range instead of the company's KPIs, its questions below", async () => {
    const { calls } = await shown("#live?dept=hr");
    expect(kpiTiles()).toHaveLength(0);
    expect(within(card()).getByRole("heading", { level: 2, name: "HR" })).toBeInTheDocument();
    expect(card()).toHaveAttribute("data-dept", "hr");
    expect(card().getAttribute("style")).toMatch(/--c: #/);
    expect(card().querySelector(".os-sub")).toHaveTextContent("2 AI staff");
    expect(card().querySelector(".os-range")).toHaveTextContent("Today");
    expect([value("questions"), value("answered"), value("failed"), value("flagged"), value("cost")])
      .toEqual(["5", "4", "1", "1", "$0.050"]);
    expect(tile("answered")).toHaveTextContent("80% of questions");
    expect(tile("failed")).toHaveTextContent("1 refused");
    expect(tile("flagged")).toHaveClass("alert");
    expect(tile("cost")).toHaveTextContent("its AI work, scheduled tasks included");
    expect(feedCalls(calls).at(-1)!.url).toBe("/api/monitor/feed?dept=hr&range=today&limit=30");
    expect(document.title).toBe("Demo Burger — HR");
  });

  it("lists its AI staff with their own numbers; a row opens the agent's page", async () => {
    await shown("#live?dept=hr&range=7d");
    expect(within(card()).getByRole("heading", { level: 3, name: "AI staff" })).toBeInTheDocument();
    const [hr, rauf] = rows();
    expect(hr).toHaveAttribute("href", "#live?agent=hr.hr&range=7d");
    expect(hr.querySelector(".os-name")).toHaveTextContent("HR manager");
    expect(cells(hr)).toEqual(["3", "2", "1", "1", "$0.050"]);
    expect(rauf.querySelector(".os-name b")).toHaveTextContent("Rauf");
    expect(rauf.querySelector(".os-name small")).toHaveTextContent("Finds and screens candidates");
    expect(cells(rauf)).toEqual(["2", "2", "0", "0", "$0"]);
    expect(within(rauf).getByText("Questions", { selector: ".os-l" })).toBeInTheDocument();   // each number is named
    await userEvent.click(rauf);
    expect(window.location.hash).toBe("#live?agent=hr.recruiter&range=7d");
    expect(card()).toHaveAttribute("data-agent", "hr.recruiter");
  });

  it("takes the way back to the Overview, and the company's KPIs come back", async () => {
    await shown("#live?dept=bi");
    expect(value("questions")).toBe("0");
    expect(tile("questions")).toHaveTextContent("no questions yet");
    expect(value("cost")).toBe("$0.020");                                  // it only worked for others
    await userEvent.click(within(card()).getByRole("link", { name: "Back to Overview" }));
    expect(window.location.hash).toBe("#live");
    expect(document.getElementById("org-summary")).toBeNull();
    await waitFor(() => expect(kpiTiles()).toHaveLength(6));
  });

  it("shows only its failed or flagged questions from those numbers (again: all of them), with its own tab counts", async () => {
    const { calls } = await shown("#live?dept=hr");
    expect(tabs().getByRole("tab", { name: /Needs a look/ })).toHaveTextContent("Needs a look1");
    expect(tabs().getByRole("tab", { name: /Refused/ })).toHaveTextContent("Refused1");
    expect(tabs().getByRole("tab", { name: /Failed/ })).toHaveTextContent("Failed1");
    await userEvent.click(tile("failed"));
    expect(window.location.hash).toBe("#live?status=failed&dept=hr");
    await waitFor(() => expect(feedCalls(calls).at(-1)!.url).toBe("/api/monitor/feed?status=failed&dept=hr&range=today&limit=30"));
    expect(tile("failed")).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(tile("failed"));
    expect(window.location.hash).toBe("#live?dept=hr");
    await userEvent.click(tile("flagged"));
    expect(window.location.hash).toBe("#live?status=flagged&dept=hr");
  });

  it("shows only its own work in progress", async () => {
    const { stream } = await shown("#live?dept=hr");
    stream().send({ type: "live", now: META.now, live: [
      work(1, { message: 50, agent: "hr.hr" }),
      work(2, { message: 51, agent: "bi.bi", doing: { agent: "bi.bi", what: "thinking" } }),
      work(3, { kind: "schedule", agent: "leadership.coo", steps: [
        { run: 3, agent: "leadership.coo", status: "running", started: META.now, parent: null },
        { run: 4, agent: "hr.recruiter", status: "running", started: META.now, parent: 3 }] }),
    ] });
    await waitFor(() => expect(document.querySelectorAll("#working .work")).toHaveLength(2));
    expect(tabs().getByRole("tab", { name: /Answering/ })).toHaveTextContent("Answering1");
  });

  it("names a department the company does not have by its id, with no AI staff", async () => {
    await shown("#live?dept=ops");
    expect(within(card()).getByRole("heading", { level: 2, name: "ops" })).toBeInTheDocument();
    expect(card()).toHaveTextContent("No AI staff in this department.");
    expect(value("questions")).toBe("0");
  });
});

describe("an agent's page", () => {
  it("shows the agent — persona, name, department, role — its numbers, and the way back to its department", async () => {
    await shown("#live?agent=leadership.coo");
    expect(within(card()).getByRole("heading", { level: 2, name: "Zarina" })).toBeInTheDocument();
    expect(card().querySelector(".os-sub")).toHaveTextContent("COO · Leadership");
    expect(card().querySelector(".os-role")).toHaveTextContent("Runs the company day to day");
    expect(card().querySelector(".os-mark")).toHaveTextContent("ZA");
    expect([value("questions"), value("answered"), value("failed"), value("flagged"), value("cost")])
      .toEqual(["4", "3", "0", "1", "$0.100"]);
    expect(card().querySelector(".os-staff")).toBeNull();
    expect(document.title).toBe("Demo Burger — Zarina");
    await userEvent.click(within(card()).getByRole("link", { name: "Leadership" }));
    expect(window.location.hash).toBe("#live?dept=leadership");
    expect(card()).toHaveAttribute("data-dept", "leadership");
  });

  it("wins over a department in the same address, as the list does", async () => {
    await shown("#live?dept=bi&agent=hr.hr");
    expect(card()).toHaveAttribute("data-agent", "hr.hr");
    expect(within(card()).getByRole("heading", { level: 2, name: "HR manager" })).toBeInTheDocument();
    expect(card().querySelector(".os-role")).toBeNull();                // no role but its name
  });
});

describe("the card's numbers", () => {
  it("shimmer until the KPIs come", async () => {
    await renderMonitor("#live?dept=hr", { ...ORG, "GET /api/monitor/stats": { status: 500, body: { error: "boom" } } });
    expect(card().querySelectorAll(".os-nums .kpi.skel")).toHaveLength(5);
    expect(within(card()).getByRole("heading", { level: 2, name: "HR" })).toBeInTheDocument();
  });

  it("are a dash from a server that sends no agents' numbers", async () => {
    await shown("#live?dept=hr", { "GET /api/monitor/stats": { body: STATS } });
    expect([value("questions"), value("failed"), value("cost")]).toEqual(["—", "—", "—"]);
    expect(cells(rows()[0])).toEqual(["—", "—", "—", "—", "—"]);
  });

  it("show no money on a Claude subscription", async () => {
    await shown("#live?dept=hr", { "GET /api/monitor/meta": { body: { ...ORG_META, provider: "claude-code" } } });
    expect(value("cost")).toBe("—");
    expect(tile("cost")).toHaveTextContent("Subscription");
    expect(cells(rows()[0]).at(-1)).toBe("—");
  });

  it("follow the range", async () => {
    const { calls } = await shown("#live?dept=hr", {
      "GET /api/monitor/stats": (call: { url: string }) => ({ body: call.url.endsWith("7d")
        ? { ...ORG_STATS, range: "7d", agents: [{ ...ORG_STATS.agents![1], questions: 30 }] } : ORG_STATS }),
    });
    await userEvent.click(screen.getByRole("button", { name: "7 days" }));
    await waitFor(() => expect(value("questions")).toBe("30"));
    expect(card().querySelector(".os-range")).toHaveTextContent("7 days");
    expect(calls.some((c) => c.url === "/api/monitor/stats?range=7d")).toBe(true);
    expect(rows()[0]).toHaveAttribute("href", "#live?agent=hr.hr&range=7d");
  });

  it("speak Uzbek", async () => {
    window.localStorage.setItem("agentco-lang", "uz");
    await shown("#live?dept=hr");
    expect(within(card()).getByRole("link", { name: "Umumiy holatga qaytish" })).toBeInTheDocument();
    expect(card().querySelector(".os-sub")).toHaveTextContent("2 ta AI xodim");
    expect(tile("cost")).toHaveTextContent("Sarflandi");
    expect(tile("answered")).toHaveTextContent("savollarning 80%");
    expect(within(card()).getByRole("heading", { level: 3, name: "AI xodimlar" })).toBeInTheDocument();
    expect(card().querySelector(".os-range")).toHaveTextContent("Bugun");
  });
});
