import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { META, renderMonitor } from "../../../test/monitor";
import { go, hold } from "../people/testing";
import type { CostsResponse } from "./costs";

const COSTS: CostsResponse = {
  range: "7d",
  since: "2026-10-02T19:00:00+00:00",
  now: "2026-10-08T09:00:00+00:00",
  series: ["02", "03", "04", "05", "06", "07", "08"].map((d, i) => ({ key: `2026-10-${d}`, usd: i === 6 ? 0.8 : i * 0.1 })),
  total: { calls: 40, input: 2000, output: 3000, cache_read: 6000, cache_write: 2000, cost: 2.1 },
  prev_cost: 1.4,
  spent_today: 0.8,
  budget: 10,
  kinds: [
    { kind: "schedule", calls: 24, cost: 1.26, delegated: 0.4, started: 30 },
    { kind: "question", calls: 14, cost: 0.6, delegated: 0.2, started: 4 },
    { kind: "voice", calls: 2, cost: 0.24, delegated: 0, started: 0 },
  ],
  agents: [
    { agent: "leadership.coo", calls: 20, input: 1000, output: 2000, cache_read: 3000, cache_write: 1000, cost: 1.5,
      models: ["claude-sonnet-5-5", "tts:openrouter-tts"] },
    { agent: "bi.bi", calls: 20, input: 1000, output: 1000, cache_read: 3000, cache_write: 1000, cost: 0.6,
      models: ["claude-haiku-4-5"] },
  ],
  models: [
    { model: "claude-sonnet-5-5", calls: 30, input: 1500, output: 2500, cache_read: 5000, cache_write: 1500, cost: 1.8 },
    { model: "tts:openrouter-tts", calls: 2, input: 0, output: 0, cache_read: 0, cache_write: 0, cost: 0.24 },
  ],
  dearest: [
    { run: 70, agent: "leadership.coo", kind: "question", at: "2026-10-08T08:30:00+00:00", cost: 0.42, runs: 9, agents: 7,
      steps: 20, message: 7, text: "Bugungi savdo qancha?" },
    { run: 71, agent: "bi.bi", kind: "schedule", at: "2026-10-08T04:00:00+00:00", cost: 0.05, runs: 1, agents: 1, steps: 2,
      message: null, text: "Kunlik ogohlantirishlar" },
  ],
  schedules: [{ agent: "bi.bi", kind: "schedule", task: "Kunlik ogohlantirishlar", times: 24, runs: 24, cost: 1.2 }],
};

const page = () => document.getElementById("costs-page")!;
const tile = (label: string) => Array.from(page().querySelectorAll<HTMLElement>("#cost-kpis .kpi"))
  .find((k) => k.querySelector(".label")!.textContent === label)!;
const value = (label: string) => tile(label).querySelector(".value")!.textContent;
const sub = (label: string) => tile(label).querySelector(".sub")!.textContent;
const rows = (id: string) => Array.from(page().querySelectorAll(`#${id} tbody tr`))
  .map((tr) => Array.from(tr.querySelectorAll("td")).map((td) => td.textContent));

async function openCosts(routes: Parameters<typeof renderMonitor>[1] = {}, hash = "#costs?range=7d") {
  const shown = await renderMonitor(hash, { "GET /api/monitor/costs": { body: COSTS }, ...routes });
  await waitFor(() => expect(page().querySelector("#cost-kpis")).not.toBeNull());
  return shown;
}

describe("the Costs view", () => {
  it("is in the menu after Insights and asks for the range's costs: a GET, no body, no CSRF value", async () => {
    const { calls } = await openCosts();
    const links = Array.from(document.querySelectorAll("#nav a[data-view]")).map((a) => a.getAttribute("data-view"));
    expect(links.indexOf("costs")).toBe(links.indexOf("insights") + 1);
    const asked = calls.filter((c) => c.path === "/api/monitor/costs");
    expect(asked.map((c) => c.url)).toEqual(["/api/monitor/costs?range=7d"]);
    expect(asked[0].method).toBe("GET");
    expect(asked[0].body).toBeUndefined();
    expect(asked[0].headers["x-csrf-token"]).toBeUndefined();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Where the money goes");
  });

  it("shows a skeleton until the first answer", async () => {
    await renderMonitor("#live", { "GET /api/monitor/costs": { body: COSTS } });
    const held = hold("/api/monitor/costs");
    await go("#costs");
    await waitFor(() => expect(held).toHaveLength(1));
    expect(page().querySelectorAll(".panel .sk.l1")).toHaveLength(1);
    await held[0].release();
    await waitFor(() => expect(page().querySelector("#cost-kpis")).not.toBeNull());
    expect(page().querySelector(".sk")).toBeNull();
  });

  it("tells the total against the period before, today against the budget, a question's price and the shares", async () => {
    await openCosts();
    expect(value("Spent")).toBe("$2.10");
    expect(sub("Spent")).toBe("▲ 50% vs previous period");
    expect(value("Today")).toBe("$0.800");
    expect(sub("Today")).toBe("of $10 daily budget");
    expect(tile("Today").querySelector(".meter i")).toHaveAttribute("style", "--w: 8.0;");
    expect(value("Per question")).toBe("$0.150");
    expect(sub("Per question")).toBe("4 questions, delegations included");
    expect(value("Scheduled work")).toBe("60%");
    expect(value("Delegations")).toBe("29%");
    expect(sub("Delegations")).toBe("$0.600 spent by colleagues asked for help");
    expect(value("Prompt cache")).toBe("60%");
  });

  it("puts the panels in order and draws a column per day, its spending on hover", async () => {
    await openCosts();
    expect(Array.from(page().querySelectorAll(".panel h3")).map((h) => h.textContent)).toEqual([
      "Spending over time", "What the money went on", "Models", "Agents", "Dearest work", "Scheduled work"]);
    const cols = Array.from(document.querySelectorAll("#cost-chart g.col"));
    expect(cols).toHaveLength(7);
    expect(cols[6]).toHaveAttribute("data-tip", "8 Oct · $0.800");
    expect(cols[0].querySelector("rect.bar")).toBeNull();                  // nothing spent on the first day
    expect(document.querySelector("#cost-chart svg")).toHaveAccessibleName("Spending over time");
  });

  it("splits the money by what started the work, the dearest bar full width", async () => {
    await openCosts();
    const bars = Array.from(page().querySelectorAll("#cost-kinds .hbar"));
    expect(bars.map((b) => b.querySelector(".lbl span[title]")!.textContent)).toEqual(["Scheduled work", "Questions", "Voice messages"]);
    expect(bars.map((b) => b.querySelector(".v")!.textContent)).toEqual(["$1.26", "$0.600", "$0.240"]);
    expect(bars[0].querySelector(".track i")!.getAttribute("style")).toContain("--w: 100.0");
    expect(bars[1]).toHaveAttribute("data-tip", "14 model calls · $0.200 in delegations");
  });

  it("lists agents and models with their tokens, the cache and their share", async () => {
    await openCosts();
    expect(rows("cost-agents")[0]).toEqual(["ZAZarinaCOO", "20", "5,000", "2,000", "60%", "$1.50", "71%"]);
    expect(page().querySelector("#cost-agents tbody tr")).toHaveAttribute("data-tip", "Sonnet 5.5, tts:openrouter-tts");
    expect(rows("cost-models")[0]).toEqual(["Sonnet 5.5", "30", "1,500", "5,000", "1,500", "2,500", "$1.80"]);
  });

  it("opens the dearest question in the detail panel; scheduled work has nothing to open", async () => {
    await openCosts({ "GET /api/monitor/item": { body: { error: "no such question" }, status: 404 } });
    const dear = rows("cost-dearest");
    expect(dear[0][0]).toContain("Bugungi savdo qancha?");
    expect(dear[0][1]).toContain("9 turns · 7 agents");
    expect(dear[0][2]).toBe("$0.420");
    const second = page().querySelectorAll("#cost-dearest tbody tr")[1];
    expect(second.querySelector("button")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Bugungi savdo qancha?" }));
    await waitFor(() => expect(window.location.hash).toContain("item=7"));
  });

  it("prices every scheduled task, per run and in all", async () => {
    await openCosts();
    expect(rows("cost-schedules")).toEqual([["ANAnalystAnalytics", "Kunlik ogohlantirishlar", "24", "$0.050", "$1.20"]]);
  });

  it("shows no money on the Claude subscription", async () => {
    await openCosts({ "GET /api/monitor/meta": { body: { ...META, provider: "claude-code" } } });
    expect(page().querySelector("#costs-sub")).toHaveTextContent("On the Claude subscription no money is counted");
    expect(value("Spent")).toBe("—");
    expect(page().querySelector("#cost-kpis .meter")).toBeNull();
    expect(Array.from(page().querySelectorAll("#cost-agents thead th")).map((th) => th.textContent))
      .not.toContain("Cost");
    expect(page().textContent).not.toContain("$1.50");
  });

  it("speaks Uzbek", async () => {
    window.localStorage.setItem("agentco-lang", "uz");
    await openCosts();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Pul qayerga ketyapti");
    expect(document.querySelector("#nav a[data-view='costs']")).toHaveTextContent("Xarajatlar");
    expect(tile("Bir savol")).toBeTruthy();
  });
});
