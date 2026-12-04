import { describe, expect, it } from "vitest";
import { layoutChart } from "./insights";

const days = (n: number) => Array.from({ length: n }, (_, i) => ({ key: `k${i}`, n: i % 5, bad: 0 }));

describe("the activity chart's drawing", () => {
  it("labels every few columns so the labels fit (a label per 64 units, at least 4)", () => {
    expect(layoutChart(days(30), 600).columns.filter((c) => c.label)).toHaveLength(8);        // every 4th
    expect(layoutChart(days(30), 280).columns.filter((c) => c.label)).toHaveLength(4);        // every 8th
    expect(layoutChart(days(7), 1000).columns.every((c) => c.label)).toBe(true);
  });

  it("keeps bars between 2 and 28 units wide, centred in their column", () => {
    const thin = layoutChart(days(30), 280).columns[0];
    expect(thin.bw).toBeCloseTo(((280 - 30) / 30) * 0.62);
    expect(layoutChart(days(30), 60).columns[0].bw).toBe(2);
    const wide = layoutChart(days(7), 2000).columns[1];
    expect(wide.bw).toBe(28);
    expect(wide.x + wide.bw / 2).toBeCloseTo(wide.hit.x + wide.hit.width / 2);
    expect(wide.rx).toBe(4);
  });

  it("puts the scale's top at the most questions in a bucket, never at a red count (as the old page)", () => {
    const chart = layoutChart([{ key: "a", n: 2, bad: 0 }, { key: "b", n: 0, bad: 5 }], 600);
    expect(chart.ticks.map((x) => x.v)).toEqual([0, 1, 2]);
    expect(chart.ticks.map((x) => x.y)).toEqual([168, 88, 8]);
    expect(chart.columns[0].bar).toEqual({ y: 8, height: 160 });
    expect(chart.columns[1].bar).toBeNull();
    expect(chart.columns[1].bad).toEqual({ y: 8, height: 160 });            // only red: the whole plot, not above it
  });

  it("draws a red bar no taller than the blue one, on the baseline", () => {
    const chart = layoutChart([{ key: "a", n: 4, bad: 0 }, { key: "b", n: 1, bad: 3 }, { key: "c", n: 4, bad: 1 }], 600);
    expect(chart.ticks.map((x) => x.v)).toEqual([0, 2, 4]);
    expect(chart.columns[1].bar).toEqual({ y: 128, height: 40 });
    expect(chart.columns[1].bad).toEqual({ y: 128, height: 40 });           // the old page: y 48 (y(3)), height 40
    expect(chart.columns[2].bar).toEqual({ y: 8, height: 160 });
    expect(chart.columns[2].bad).toEqual({ y: 128, height: 40 });           // fewer red than blue: as the old page
  });

  it("draws nothing for an empty series without failing", () => {
    expect(layoutChart([], 600)).toEqual({ w: 600, ticks: [{ v: 0, y: 168 }, { v: 1, y: 8 }], columns: [] });
  });
});
