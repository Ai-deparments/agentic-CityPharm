import { describe, expect, it } from "vitest";
import { texts } from "../texts";
import { contact, member, PAGE } from "./fixtures";
import { accessBody, askNames, buMatch, buName, firstChoice, Loads, shownRows, tickDept } from "./logic";

const t = texts.en;
const NOBODY = { everyone: false, unset: false, departments: [], agents: [], unknown: [] };

describe("the Bot users reckoning", () => {
  it("names a row by the company, then Telegram, then @username, then its ID", () => {
    expect(buName(member("Aziz", { tg_name: "Aziz K" }), t)).toBe("Aziz");
    expect(buName(contact(1, { tg_name: "Aziz K", username: "aziz" }), t)).toBe("Aziz K");
    expect(buName(contact(1, { username: "aziz" }), t)).toBe("@aziz");
    expect(buName(contact(77), t)).toBe("ID 77");
    expect(buName(member("", { telegram_id: null }), t)).toBe("ID null");          // as the old page said it
  });

  it("matches the @username, names, role and ID, without the @ and small or capital alike", () => {
    const m = member("Dilnoza", { role: "Accountant", telegram_id: 200, username: "dil_n", tg_name: "Dilya" });
    for (const q of ["", "@DIL_N", "dilya", "noza", "count", "200", "  20 "]) expect(buMatch(m, q)).toBe(true);
    expect(buMatch(m, "aziz")).toBe(false);
    expect(buMatch(member("Malika"), "null")).toBe(false);
  });

  it("puts the exact @username or ID first and keeps the server's order otherwise", () => {
    const rows = [contact(1, { username: "aziz_k" }), contact(2, { username: "Aziz" }), contact(3, { tg_name: "aziz" })];
    expect(shownRows(rows, "@AZIZ").map((r) => r.telegram_id)).toEqual([2, 1, 3]);
    expect(shownRows(rows, "3").map((r) => r.telegram_id)).toEqual([3]);
    expect(shownRows(rows, "").map((r) => r.telegram_id)).toEqual([1, 2, 3]);
    const members = [member("A"), member("B", { telegram_id: 5, key: "5" })];
    expect(shownRows(members, "null").map((r) => r.name)).toEqual([]);              // a missing ID is not "null"
  });

  it("says whom a member may ask", () => {
    expect(askNames(undefined, PAGE, t)).toEqual(["Everyone"]);
    expect(askNames({ ...NOBODY, everyone: true, unset: true }, PAGE, t)).toEqual(["Everyone (not set yet)"]);
    expect(askNames({ ...NOBODY, departments: ["hr", "sales"], agents: ["leadership.coo", "bi.bi", "x.y"], unknown: ["legal"] }, PAGE, t))
      .toEqual(["HR", "sales", "COO · Zarina", "Analyst", "x.y", "not installed: legal"]);
  });

  it("sends the ticked departments, then the agents ticked outside them, in the order shown", () => {
    let choice = firstChoice({ ...NOBODY, agents: ["hr.recruiter", "bi.bi"], departments: ["leadership"] }, ["hr"], ["gone", "hr"], PAGE);
    expect(choice.fronts).toEqual(["hr"]);
    // bi has one agent and lists none: its agent, picked alone, is not shown and not sent (as the old page did)
    expect(accessBody(choice, " x ", PAGE, "need")).toEqual({ can_ask: ["leadership", "hr.recruiter"], fronts: ["hr"],
      role: " x ", approver_for: ["hr"], auto_approve: [] });
    choice = tickDept(choice, PAGE, "hr", true);
    expect(choice.agents).toEqual(["bi.bi"]);
    expect(accessBody(choice, "", PAGE, "need").can_ask).toEqual(["leadership", "hr"]);
    choice = tickDept(tickDept(choice, PAGE, "hr", false), PAGE, "leadership", false);
    expect(() => accessBody(choice, "", PAGE, "need")).toThrow("need");
    expect(accessBody({ ...choice, mode: "all" }, "", PAGE, "need").can_ask).toBe("*");
  });

  it("sends no bot list when every bot is ticked or there is no choice, and an empty one when none is", () => {
    const all = firstChoice(NOBODY, null, [], PAGE);
    expect(accessBody({ ...all, mode: "all" }, "", PAGE, "").fronts).toBeNull();
    expect(accessBody({ ...all, mode: "all", fronts: [] }, "", PAGE, "").fronts).toEqual([]);
    const one = { ...PAGE, fronts: [PAGE.fronts[0]] };
    expect(accessBody({ ...all, mode: "all", fronts: [] }, "", one, "").fronts).toBeNull();
  });

  it("takes only the newest load's answer, and a load's page only when it is newer than a change's", () => {
    const l = new Loads();
    const a = l.start();
    const b = l.start();
    expect(l.answer(a)).toEqual({ newest: false, fresh: false });         // a newer load is on its way
    expect(l.answer(b)).toEqual({ newest: true, fresh: true });

    const before = l.start();                                              // started before the change was sent
    const sent = l.send();
    const after = l.start();                                               // started after (another language)
    expect(l.changed(sent)).toBe(true);                                    // its newer page is coming
    expect(l.answer(after)).toEqual({ newest: true, fresh: true });
    expect(l.answer(before)).toEqual({ newest: false, fresh: false });

    const old = l.start();
    const sent2 = l.send();
    expect(l.changed(sent2)).toBe(false);                                  // nothing started after it
    expect(l.answer(old)).toEqual({ newest: true, fresh: false });         // the banner, not the page

    const sent3 = l.send();
    const next = l.start();
    expect(l.answer(next)).toEqual({ newest: true, fresh: true });         // answered before the change
    expect(l.changed(sent3)).toBe(false);                                  // nothing newer on its way
    const sent4 = l.send();
    expect(l.changed(sent2)).toBe(false);                                  // an older change does not lower the floor
    expect(l.answer(l.start())).toEqual({ newest: true, fresh: true });
    expect(sent4).toBe(next);
  });
});
