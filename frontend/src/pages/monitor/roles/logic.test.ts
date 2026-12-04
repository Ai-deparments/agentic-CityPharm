import { describe, expect, it } from "vitest";
import { firstRoleChoice, heldBy, roleBody } from "./logic";
import { PAGE, RAHBAR, REKRUTER, XODIM } from "./fixtures";

const NAMES = { en: "Cashier", uz: "Kassir" };

describe("the Roles reckoning", () => {
  it("opens a role's dialog on what it gives", () => {
    expect(firstRoleChoice(null)).toEqual({ mode: "none", depts: [], agents: [], approveAll: false, approve: [], features: [] });
    expect(firstRoleChoice(XODIM).mode).toBe("none");
    expect(firstRoleChoice(RAHBAR)).toMatchObject({ mode: "all", approveAll: true, approve: [] });
    expect(firstRoleChoice(REKRUTER)).toMatchObject({ mode: "some", agents: ["hr.recruiter"], approve: ["hr"],
      features: ["attendance", "gone_feature"] });
  });

  it("sends nobody, everyone, or the ticked departments and agents; approvals; features kept when no longer offered", () => {
    const none = roleBody({ ...firstRoleChoice(null), features: ["attendance"] }, NAMES, PAGE, null, "name", "ask");
    expect(none).toEqual({ name: NAMES, can_ask: [], approver_for: [], features: ["attendance"] });
    const all = roleBody({ ...firstRoleChoice(RAHBAR) }, { en: "", uz: "Rahbar" }, PAGE, RAHBAR, "name", "ask");
    expect(all).toEqual({ id: "rahbar", name: { en: "Rahbar", uz: "Rahbar" }, can_ask: "*", approver_for: ["*"], features: [] });
    const some = roleBody({ ...firstRoleChoice(REKRUTER), depts: ["bi"], agents: ["hr.recruiter", "bi.bi"] }, NAMES, PAGE,
      REKRUTER, "name", "ask");
    expect(some).toEqual({ id: "rekruter", name: NAMES, can_ask: ["bi", "hr.recruiter"], approver_for: ["hr"],
      features: ["attendance", "gone_feature"] });
    expect(() => roleBody(firstRoleChoice(null), { en: " ", uz: "" }, PAGE, null, "name", "ask")).toThrow("name");
    expect(() => roleBody({ ...firstRoleChoice(null), mode: "some" }, NAMES, PAGE, null, "name", "ask")).toThrow("ask");
  });

  it("counts who holds a role, or says it cannot", () => {
    expect(heldBy(XODIM)).toBe(12);
    expect(heldBy({ ...XODIM, holders: { staff: null, people: 2 } })).toBeNull();
  });
});
