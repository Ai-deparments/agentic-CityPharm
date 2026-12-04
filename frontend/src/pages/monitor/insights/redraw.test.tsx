/* The Insights panels are drawn again only when what they show changes: not on the stream's events nor the KPIs,
   which change the monitor's context all day while the view stays mounted (the old page did no work here for them).
   The chart's box is counted as the panels' drawings (it is drawn with them), and the chart's layout on its own. */
import { act, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ComponentProps } from "react";
import { describe, expect, it, vi } from "vitest";
import { card, META, renderMonitor } from "../../../test/monitor";
import type * as Chart from "./ActivityChart";
import { type InsightsResponse, layoutChart } from "./insights";

const drawn = vi.hoisted(() => ({ panels: 0 }));

vi.mock("./ActivityChart", async (importOriginal) => {
  const real = await importOriginal<typeof Chart>();
  const Real = real.ActivityChart;
  return {
    ActivityChart: (props: ComponentProps<typeof Real>) => {
      drawn.panels += 1;
      return <Real {...props} />;
    },
  };
});
vi.mock("./insights", async (importOriginal) => {
  const real = await importOriginal<typeof import("./insights")>();
  return { ...real, layoutChart: vi.fn(real.layoutChart) };
});

const INSIGHTS: InsightsResponse = {
  range: "today",
  since: "2026-10-07T19:00:00+00:00",
  series: Array.from({ length: 24 }, (_, h) => ({ key: `${String(h).padStart(2, "0")}:00`, n: h % 3, bad: 0 })),
  agents: [{ agent: "hr.hr", questions: 2, failed: 0, refused: 0 }],
  fronts: [{ front: "main", questions: 2, people: 1 }],
  work: [{ agent: "hr.hr", runs: 2, delegations: 0, scheduled: 0, failed: 0, seconds: 3, steps: 4, cost: 0.01 }],
  tools: [],
  models: [],
  hours: [{ d: 1, h: 9, n: 2 }],
};

const LIVE = { run: 1, message: 900, kind: "question", agent: "hr.hr", started: META.now, doing: { agent: "hr.hr", what: "thinking" }, steps: [] };

describe("the Insights panels", () => {
  it("are not drawn again, nor the chart laid out again, for the stream's events or the KPIs", async () => {
    const box = { width: 900 };
    vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockImplementation(function (this: HTMLElement) {
      return this.id === "chart" ? box.width : 0;
    });
    const { calls, stream } = await renderMonitor("#insights", { "GET /api/monitor/insights": { body: INSIGHTS } });
    await waitFor(() => expect(document.querySelector("#chart svg.chart")).toHaveAttribute("viewBox", "0 0 900 190"));
    const laid = () => vi.mocked(layoutChart).mock.calls.length;
    const stats = () => calls.filter((c) => c.path === "/api/monitor/stats").length;
    const panels = drawn.panels;
    const layouts = laid();
    const asked = stats();
    stream().send({ type: "live", now: META.now, live: [LIVE] });
    stream().send({ type: "item", item: card(900) });
    stream().send({ type: "live", now: META.now, live: [] });
    stream().send({ type: "ok" });
    await waitFor(() => expect(stats()).toBe(asked + 1));
    await new Promise((r) => setTimeout(r, 20));
    expect(drawn.panels).toBe(panels);
    expect(laid()).toBe(layouts);
    box.width = 700;                                                  // the window's size: laid out again
    act(() => {
      window.dispatchEvent(new Event("resize"));
    });
    await waitFor(() => expect(document.querySelector("#chart svg.chart")).toHaveAttribute("viewBox", "0 0 700 190"));
    expect(laid()).toBeGreaterThan(layouts);
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));        // the language: drawn again
    expect(drawn.panels).toBeGreaterThan(panels);
    expect(screen.getByRole("heading", { level: 3, name: "Eng band soatlar" })).toBeInTheDocument();
  });
});
