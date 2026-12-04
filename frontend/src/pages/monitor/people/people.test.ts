import { describe, expect, it } from "vitest";
import { texts } from "../texts";
import { findPeople, fold, isActive, type PersonRow, sortPeople, subLine } from "./people";

const row = (more: Partial<PersonRow>): PersonRow => ({
  id: 1, name: "X", kind: "member", member: null, role: "", owner: false, questions: 0, refused: 0, failed: 0, flagged: 0,
  cost: 0, last_at: null, since: null, departments: {}, identities: [], ...more,
});

describe("the People view's helpers", () => {
  it("compares words without case and with any apostrophe", () => {
    expect(fold("O‘G’ILʻ`'")).toBe("o'g'il'''");
  });

  it("finds by name, role and every @username, and keeps everyone for an empty search", () => {
    const people = [
      row({ id: 1, name: "Aziz", role: "Cashier", identities: [{ channel: "telegram", username: "az" }] }),
      row({ id: 2, name: "Bobur", identities: undefined as unknown as PersonRow["identities"] }),
    ];
    expect(findPeople(people, "   ")).toBe(people);
    expect(findPeople(people, "CASH").map((p) => p.id)).toEqual([1]);
    expect(findPeople(people, "@az").map((p) => p.id)).toEqual([1]);
    expect(findPeople(people, "bobur").map((p) => p.id)).toEqual([2]);
  });

  it("sorts without changing the list it was given, ties in the server's order", () => {
    const people = [row({ id: 1, name: "b" }), row({ id: 2, name: "a", last_at: "not a date" }), row({ id: 3, name: "c", questions: 1 })];
    expect(sortPeople(people, "active").map((p) => p.id)).toEqual([3, 1, 2]);
    expect(sortPeople(people, "recent").map((p) => p.id)).toEqual([1, 2, 3]);
    expect(sortPeople(people, "name").map((p) => p.id)).toEqual([2, 1, 3]);
    expect(people.map((p) => p.id)).toEqual([1, 2, 3]);
  });

  it("counts someone whose questions were all refused as active", () => {
    expect(isActive(row({ refused: 1 }))).toBe(true);
    expect(isActive(row({}))).toBe(false);
  });

  it("writes the line under the name from the role, the first Telegram username and the kind", () => {
    const t = texts.en;
    expect(subLine(row({ kind: "guest", identities: [{ channel: "api", username: "x" }, { channel: "telegram", username: null },
      { channel: "telegram", username: "later" }] }), t)).toBe("Guest");
    expect(subLine(row({ role: "Chef", identities: [{ channel: "telegram", username: "chef" }] }), t)).toBe("Chef · @chef");
    expect(subLine(row({ kind: "app" }), texts.uz)).toBe("Ilova");
    expect(subLine(row({}), texts.uz)).toBe("A’zo");
  });
});
