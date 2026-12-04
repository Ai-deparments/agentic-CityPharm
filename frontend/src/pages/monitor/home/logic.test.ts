import { describe, expect, it } from "vitest";
import { arrow, formatAmount } from "./logic";

describe("the business page's numbers", () => {
  it("writes amounts in the company's way, each currency apart, never converted", () => {
    expect(formatAmount(18450000, "UZS", "en")).toBe("18 450 000 so'm");
    expect(formatAmount(18450000, "UZS", "uz")).toBe("18 450 000 so'm");
    expect(formatAmount(1240, "USD", "en")).toBe("$1 240");
    expect(formatAmount(12.5, "USD", "en")).toBe("$12.50");
    expect(formatAmount(7, null, "en")).toBe("7");
    expect(formatAmount(3, "EUR", "en")).toBe("3 EUR");
  });

  it("an arrow says which way and whether that is good; no comparison is grey", () => {
    expect(arrow({ state: "up", good: true, pct: 12.5, against: "same_time_last_week" })).toEqual({ symbol: "▲", tone: "good" });
    expect(arrow({ state: "up", good: false, pct: 3, against: "same_time_last_week" })).toEqual({ symbol: "▲", tone: "bad" });
    expect(arrow({ state: "down", good: true, pct: -3, against: "yesterday_close" })).toEqual({ symbol: "▼", tone: "good" });
    expect(arrow({ state: "flat", good: null, pct: 0, against: "yesterday_close" })).toEqual({ symbol: "–", tone: "none" });
    expect(arrow({ state: "none", good: null, pct: null, against: "none" })).toEqual({ symbol: "", tone: "none" });
  });
});
