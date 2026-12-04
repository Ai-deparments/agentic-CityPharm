import { describe, expect, it } from "vitest";
import { AZIZ, BOBUR, CHILONZOR, LOLA, PAGE, SARDOR, YUNUSOBOD } from "./fixtures";
import {
  addDays, chosen, dayOf, hoursLine, hoursOf, hoursText, hoursWhen, importPath, isNight, mapLink, NO_FILTERS, NONE, passes,
  positionText, scheduleBody, shortDay, shown, tally,
} from "./logic";
import { staffTexts } from "./moreTexts";

const names = (f = NO_FILTERS) => shown(PAGE, f).map((e) => e.full_name);

describe("the staff list's filters", () => {
  it("shows the people working here by default, and those who left or everyone when asked", () => {
    expect(names()).toEqual(["Aziz Karimov", "Lola Saidova", "Sardor Aliyev"]);
    expect(names({ ...NO_FILTERS, status: "left" })).toEqual(["Bobur Rahimov"]);
    expect(names({ ...NO_FILTERS, status: "all" })).toHaveLength(4);
  });

  it("filters by branch and department, or by having none", () => {
    expect(names({ ...NO_FILTERS, branch: "chilonzor" })).toEqual(["Aziz Karimov"]);
    expect(names({ ...NO_FILTERS, branch: "chilonzor", status: "all" })).toEqual(["Aziz Karimov", "Bobur Rahimov"]);
    expect(names({ ...NO_FILTERS, branch: NONE })).toEqual(["Sardor Aliyev"]);
    expect(names({ ...NO_FILTERS, department: "bi" })).toEqual(["Lola Saidova"]);
    expect(names({ ...NO_FILTERS, department: NONE })).toEqual(["Sardor Aliyev"]);
  });

  it("filters by a bound Telegram account, and searches names, positions and phones as people type them", () => {
    expect(names({ ...NO_FILTERS, telegram: "bound" })).toEqual(["Aziz Karimov"]);
    expect(names({ ...NO_FILTERS, telegram: "unbound" })).toEqual(["Lola Saidova", "Sardor Aliyev"]);
    expect(passes(AZIZ, { ...NO_FILTERS, q: "aziz k" })).toBe(true);
    expect(passes(AZIZ, { ...NO_FILTERS, q: "+998 90 123" })).toBe(true);
    expect(passes(SARDOR, { ...NO_FILTERS, q: "ombor" })).toBe(true);
    expect(passes(LOLA, { ...NO_FILTERS, q: "ombor" })).toBe(false);
    expect(passes(BOBUR, { ...NO_FILTERS, q: "bobur" })).toBe(false);          // left: not among those working
  });

  it("counts people per branch or department, the most first and 'none' last", () => {
    expect(tally(PAGE.counts.branches, PAGE.branches)).toEqual([
      { id: "chilonzor", name: "Chilonzor", n: 1 }, { id: "yunusobod", name: "Yunusobod", n: 1 }, { id: "", name: "", n: 1 }]);
    expect(tally({ hr: 3, bi: 5, gone: 1, x: 0 }, PAGE.departments)).toEqual([
      { id: "bi", name: "Analytics", n: 5 }, { id: "hr", name: "HR", n: 3 }, { id: "gone", name: "gone", n: 1 }]);
  });
});

describe("branches, hours and imports", () => {
  it("writes a branch's position and its map link only when it has one", () => {
    expect(positionText(CHILONZOR)).toBe("41.2995, 69.2401");
    expect(mapLink(CHILONZOR)).toBe("https://www.google.com/maps?q=41.2995,69.2401");
    expect(positionText(YUNUSOBOD)).toBe("");
    expect(mapLink(YUNUSOBOD)).toBe("");
  });

  it("sends a person's own hours, or none for the company's", () => {
    expect(scheduleBody(hoursOf(null))).toBeNull();
    expect(scheduleBody({ start: "08:00", end: "17:00", off: ["sun", "mon"] }))
      .toEqual({ start: "08:00", end: "17:00", days_off: ["mon", "sun"] });
    const s = staffTexts.en;
    expect(hoursText(AZIZ.schedule, s.stDays, s.stHours, s.stOff)).toBe("09:00–18:00 · off: Sat, Sun");
    expect(hoursText(null, s.stDays, s.stHours, s.stOff)).toBe("");
    const night = { start: "22:00", end: "06:00", days_off: [] };
    expect(hoursText(night, s.stDays, s.stHours, s.stOff, s.stHoursNight)).toBe("22:00–06:00 (next day)");
    expect(hoursText(night, s.stDays, staffTexts.uz.stHours, s.stOff, staffTexts.uz.stHoursNight)).toBe("22:00–06:00 (ertasi kuni)");
    expect([isNight("22:00", "06:00"), isNight("09:00", "18:00"), isNight("", "06:00")]).toEqual([true, false, false]);
  });

  it("writes the days of dated hours short, and tells a correction from a change ahead", () => {
    expect(shortDay("2026-10-20", "2026-10-08")).toBe("20.10");
    expect(shortDay("2027-01-02", "2026-10-08")).toBe("02.01.2027");
    expect(shortDay(null, "2026-10-08")).toBe("");
    expect([addDays("2026-10-08", -62), addDays("2026-12-31", 1), addDays("2026-03-01", -1)])
      .toEqual(["2026-08-07", "2027-01-01", "2026-02-28"]);
    expect([hoursWhen("2026-10-01", "2026-10-08"), hoursWhen("2026-10-08", "2026-10-08"), hoursWhen("2026-10-20", "2026-10-08")])
      .toEqual(["past", "today", "ahead"]);
    const s = staffTexts.en;
    expect(hoursLine(null, s.stDays, s.stHours, s.stOff, s.stHoursNight, s.stCompanyHours)).toBe("the company's hours");
    expect(hoursLine(AZIZ.schedule, s.stDays, s.stHours, s.stOff, s.stHoursNight, s.stCompanyHours)).toBe("09:00–18:00 · off: Sat, Sun");
  });

  it("puts the import's choices in its address, and the page's language", () => {
    expect(importPath("preview", "xodimlar ro‘yxati.xlsx", "en")).toBe(
      "/api/staff/import/preview?name=xodimlar+ro%E2%80%98yxati.xlsx&lang=en");
    const path = importPath("apply", "a.csv", "uz", "Xodimlar", 2, chosen({ full_name: "F.I.Sh", phone: "" }));
    const p = new URL(path, "http://x").searchParams;
    expect([p.get("name"), p.get("sheet"), p.get("header_row"), p.get("lang")]).toEqual(["a.csv", "Xodimlar", "2", "uz"]);
    expect(JSON.parse(p.get("columns")!)).toEqual({ full_name: "F.I.Sh" });
  });

  it("reads a moment as a day on the company's clock", () => {
    expect(dayOf("2026-10-14T20:30:00+00:00", "Asia/Tashkent")).toBe("2026-10-15");
    expect(dayOf(null, "Asia/Tashkent")).toBe("");
    expect(dayOf("not a time", "Asia/Tashkent")).toBe("");
  });
});
