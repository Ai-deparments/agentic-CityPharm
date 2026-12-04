import { describe, expect, it } from "vitest";
import { META } from "../../test/monitor";
import { clock, fmtDur, fmtMoney, fmtSize, hue, initials, makeFormat, partsIn, plain, pretty, shortName } from "./format";
import { texts } from "./texts";

const NOW = Date.parse("2026-10-08T09:00:00+00:00");          // 14:00 in Tashkent
const en = makeFormat("en", texts.en, META, () => NOW);
const uz = makeFormat("uz", texts.uz, META, () => NOW);

describe("the old page's helpers, one for one", () => {
  it("gives everyone the colour they had (code points, 32-bit)", () => {
    expect(hue("")).toBe("#4f6bed");
    expect(hue(undefined)).toBe("#d4598c");
    expect(hue("Otabek")).toBe("#b5179e");
  });

  it("makes initials from one or two words, whole characters only", () => {
    expect(initials("Otabek Zairov")).toBe("OZ");
    expect(initials("Otabek")).toBe("OT");
    expect(initials("")).toBe("?");
    expect(initials("(.)")).toBe("?");
    expect(initials("Iiko (POS) cloud")).toBe("IP");
    expect(initials("😀 Smile")).toBe("😀S");                  // the old page split the emoji in half
  });

  it("formats money, sizes and short names as before", () => {
    expect([0, 0.004, 0.0123, 0.5, 12345.678].map(fmtMoney)).toEqual(["$0", "$0.0040", "$0.012", "$0.500", "$12345.68"]);
    expect([512, 40960, 1572864].map(fmtSize)).toEqual(["512 B", "40 KB", "1.5 MB"]);
    expect(shortName("Iiko (restaurant POS)")).toBe("Iiko");
    expect(plain("# Head\n**bold** and *it*")).toBe("Head\nbold and *it*");
    expect(pretty('{"a":1}')).toBe('{\n  "a": 1\n}');
    expect(pretty("not json")).toBe("not json");
  });

  it("says durations without the old 60s (1 m 60 s, 1 h 60 m)", () => {
    expect([null, 0, 4.24, 9.96, 42, 59.6, 119.6, 187, 3599.7, 7199, 7500].map(fmtDur))
      .toEqual(["—", "0.0 s", "4.2 s", "10 s", "42 s", "1 m 00 s", "2 m 00 s", "3 m 07 s", "1 h 0 m", "2 h 0 m", "2 h 5 m"]);
    expect(clock(67.9)).toBe("1:07");
    expect(clock(-5)).toBe("0:00");
    expect(clock(4000)).toBe("66:40");
  });

  it("reads every moment on the company's clock", () => {
    expect(partsIn("Asia/Tashkent", "2026-10-07T20:30:05.123456+00:00"))
      .toEqual({ y: 2026, m: 10, d: 8, wd: 3, hh: "01", mm: "30", ss: "05" });
    expect(partsIn("Asia/Tashkent", "")).toBeNull();
    expect(en.hhmm("2026-10-07T20:30:05+00:00")).toBe("01:30");
    expect(en.full("2026-10-07T20:30:05+00:00")).toBe("8 Oct 2026, 01:30:05");
    expect(uz.full("2026-10-07T20:30:05+00:00")).toBe("8-okt 2026, 01:30:05");
    expect(en.dayKey("2026-10-07T20:30:05+00:00")).toBe("2026-10-08");
    expect(en.keyLabel("2026-03-09")).toBe("9 Mar");
    expect(uz.keyLabel("2026-03-09")).toBe("9-mar");
  });

  it("names days as today, yesterday, or the date", () => {
    expect(en.dayLabel("2026-10-08T01:00:00+00:00")).toBe("Today");
    expect(uz.dayLabel("2026-10-07T12:00:00+00:00")).toBe("Kecha");
    expect(en.dayLabel("2026-10-05T12:00:00+00:00")).toBe("Monday, 5 October");
    expect(uz.dayLabel("2026-10-05T12:00:00+00:00")).toBe("5-oktabr, dushanba");
  });

  it("says how long ago, rounding up to the next unit instead of '60 min ago'", () => {
    const at = (s: number) => new Date(NOW - s * 1000).toISOString();
    expect(en.ago(at(10))).toBe("just now");
    expect(en.ago(new Date(NOW + 60000).toISOString())).toBe("just now");
    expect(en.ago(at(60))).toBe("1 min ago");
    expect(en.ago(at(3570))).toBe("1 h ago");
    expect(uz.ago(at(7200))).toBe("2 soat oldin");
    expect(en.ago(at(86000))).toBe("1 d ago");
    expect(en.ago(at(86400 * 9))).toBe("29 Sep");
    expect(en.ago(undefined)).toBe("");
    expect(en.ago("not a date")).toBe("");
  });

  it("knows agents, departments, bots and tools from meta, and falls back to the id", () => {
    expect(en.agentName("leadership.coo")).toBe("Zarina");
    expect(en.agentSub("leadership.coo")).toBe("COO");
    expect(en.agentSub("bi.bi")).toBe("Analytics");
    expect(en.agentName("sales.buyer#outerwear")).toBe("sales.buyer#outerwear · outerwear");
    expect(en.deptColor("leadership.coo")).toBe("#7c5ce0");
    expect(en.deptColor("hr.hr")).toBe(hue("hr.hr"));          // a department without a colour: the agent's own
    expect(en.deptById("hr").name).toBe("HR");
    expect(en.frontOf("shop")).toEqual({ label: "Shop app", type: "api" });
    expect(en.frontOf("other")).toEqual({ label: "other", type: "telegram" });
    expect(en.toolLabel("pos__sales_summary")).toBe("Iiko (restaurant POS) · sales summary");
    expect(uz.toolLabel("web_search")).toBe(texts.uz.tools_.web_search);
    expect(en.toolLabel("make_image")).toBe("make image");
    expect(en.roleOf({ member: "Aziz" })).toBe("HR manager");
    expect(en.model("claude-opus-5-5")).toBe("Opus 5.5");
  });

  it("translates flags and failures", () => {
    expect(uz.flagText("asked for a password, key or token")).toBe("Parol, kalit yoki token so‘radi");
    expect(en.flagText("the answer states numbers or law articles its sources do not show"))
      .toBe("The answer states numbers or law articles its sources do not show");
    expect(en.flagText("something new")).toBe("something new");
    expect(en.failReason({ error: "budget", why: null })).toBe(texts.en.whyBudget);
    expect(en.failReason({ error: "front:telegram", why: null })).toBe("telegram");
    expect(en.failReason({ error: null, why: "model unavailable" })).toBe("model unavailable");
  });

  it("formats numbers in the page's language", () => {
    expect(en.num(1234567)).toBe("1,234,567");
    expect(uz.num(1234567)).toMatch(/^1\s234\s567$/);
    expect(en.usd(0.4)).toBe("<$1");
    expect(en.usd(1234.4)).toBe("$1,234");
  });
});
