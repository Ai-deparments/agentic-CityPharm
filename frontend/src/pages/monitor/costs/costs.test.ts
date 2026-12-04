import { describe, expect, it } from "vitest";
import { type CostsResponse, cacheShare, delegated, kindShare, layoutCosts, pct, perQuestion, tokensIn } from "./costs";

const kinds: CostsResponse["kinds"] = [
  { kind: "schedule", calls: 8, cost: 0.6, delegated: 0.2, started: 12 },
  { kind: "question", calls: 5, cost: 0.3, delegated: 0.1, started: 4 },
  { kind: "voice", calls: 2, cost: 0.1, delegated: 0, started: 0 },
];

describe("the Costs view's numbers", () => {
  it("gives shares as whole percentages, and none without a whole", () => {
    expect(pct(1, 3)).toBe(33);
    expect(pct(0, 0)).toBeNull();
    expect(kindShare({ kinds, total: { cost: 1 } } as CostsResponse, "schedule")).toBe(60);
    expect(kindShare({ kinds, total: { cost: 1 } } as CostsResponse, "followup")).toBe(0);
  });

  it("counts every token the model read: new, from the cache and written to it", () => {
    const t = { input: 100, output: 50, cache_read: 800, cache_write: 100 };
    expect(tokensIn(t)).toBe(1000);
    expect(cacheShare(t)).toBe(80);
    expect(cacheShare({ input: 0, output: 0, cache_read: 0, cache_write: 0 })).toBeNull();
  });

  it("prices a question as what questions cost over how many were asked", () => {
    expect(perQuestion(kinds)).toBeCloseTo(0.075);
    expect(perQuestion(kinds.filter((k) => k.kind !== "question"))).toBeNull();
    expect(perQuestion([{ kind: "question", calls: 0, cost: 0, delegated: 0, started: 0 }])).toBeNull();
    expect(delegated(kinds)).toBeCloseTo(0.3);
  });

  it("draws a column per bucket, the dearest one the plot's full height, nothing for a bucket without spending", () => {
    const chart = layoutCosts([{ key: "a", usd: 0.02 }, { key: "b", usd: 0 }, { key: "c", usd: 0.01 }], 600);
    expect(chart.w).toBe(600);
    expect(chart.ticks.map((x) => x.v)).toEqual([0, 0.01, 0.02]);
    expect(chart.ticks.map((x) => x.y)).toEqual([168, 88, 8]);
    const [a, b, c] = chart.columns;
    expect(a.bar).toEqual({ y: 8, height: 160 });
    expect(b.bar).toBeNull();
    expect(c.bar).toEqual({ y: 88, height: 80 });
    expect(a.x).toBeLessThan(b.x);
  });

  it("keeps one line at zero while nothing was spent", () => {
    const chart = layoutCosts([{ key: "a", usd: 0 }, { key: "b", usd: 0 }], 400);
    expect(chart.ticks.map((x) => x.v)).toEqual([0]);
    expect(chart.columns.every((c) => c.bar === null)).toBe(true);
  });

  it("never draws a spending column thinner than one unit", () => {
    const chart = layoutCosts([{ key: "a", usd: 10 }, { key: "b", usd: 0.0001 }], 400);
    expect(chart.columns[1].bar!.height).toBe(1);
  });
});
