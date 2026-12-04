import { describe, expect, it } from "vitest";
import {
  afterApply, agentOn, countChanges, deptOn, deptPending, NO_CHANGES, setChange, switchAgent, switchDept,
} from "./pending";
import type { OrgAgent, OrgDept, OrgPage, Pending } from "./types";

const agent = (id: string, on: boolean): OrgAgent => ({ id, name: id, persona: null, role: "", kind: "agent", tier: "T1",
  copies: on ? 1 : 0, per: null, on, running: on, covered: true, cost: 0, needs: [] });
const dept = (id: string, on: boolean, agents: OrgAgent[]): OrgDept => ({ id, number: 1, name: id, color: "#586072",
  persona: null, title: null, always_on: false, on, running: on, covered: true, agents, cost: 0 });

const hr = dept("hr", false, [agent("hr.recruiter", true), agent("hr.trainer", false)]);
const sales = dept("sales", true, [agent("sales.manager", true), agent("sales.upsell", false)]);

describe("the changes kept until Apply", () => {
  it("keep only what differs from the server, as the value wanted", () => {
    let p = setChange(NO_CHANGES, "departments", "hr", true, false);
    expect(p).toEqual({ departments: { hr: true }, agents: {} });
    expect(NO_CHANGES).toEqual({ departments: {}, agents: {} });                 // never changed in place
    p = setChange(p, "departments", "hr", false, false);
    expect(p).toEqual({ departments: {}, agents: {} });
  });

  it("read as the value after Apply", () => {
    const p: Pending = { departments: { hr: true }, agents: { "sales.upsell": true } };
    expect(deptOn(p, hr)).toBe(true);
    expect(deptOn(p, sales)).toBe(true);
    expect(agentOn(p, sales.agents[1])).toBe(true);
    expect(agentOn(p, sales.agents[0])).toBe(true);
    expect(agentOn(NO_CHANGES, hr.agents[1])).toBe(false);
  });

  it("an agent switched on brings its department on; switched off again, the department stays", () => {
    let p = switchAgent(NO_CHANGES, hr, hr.agents[1], true);
    expect(p).toEqual({ departments: { hr: true }, agents: { "hr.trainer": true } });
    expect(countChanges(p)).toBe(2);
    p = switchAgent(p, hr, hr.agents[1], false);
    expect(p).toEqual({ departments: { hr: true }, agents: {} });
  });

  it("an agent of a department that is on changes alone", () => {
    expect(switchAgent(NO_CHANGES, sales, sales.agents[1], true)).toEqual({ departments: {}, agents: { "sales.upsell": true } });
    expect(switchAgent(NO_CHANGES, sales, sales.agents[0], false)).toEqual({ departments: {}, agents: { "sales.manager": false } });
  });

  it("a department switched off drops its agents waiting to come on, not those waiting to go off", () => {
    let p = switchAgent(NO_CHANGES, sales, sales.agents[1], true);
    p = switchAgent(p, sales, sales.agents[0], false);
    p = switchDept(p, sales, false);
    expect(p).toEqual({ departments: { sales: false }, agents: { "sales.manager": false } });
    let q = switchAgent(NO_CHANGES, hr, hr.agents[1], true);                      // on in an off department
    q = switchDept(q, hr, false);
    expect(q).toEqual({ departments: {}, agents: {} });
  });

  it("mark a department while it or any of its agents waits", () => {
    expect(deptPending(NO_CHANGES, hr)).toBe(false);
    expect(deptPending({ departments: {}, agents: { "hr.recruiter": false } }, hr)).toBe(true);
    expect(deptPending({ departments: { hr: true }, agents: {} }, hr)).toBe(true);
    expect(deptPending({ departments: { hr: true }, agents: {} }, sales)).toBe(false);
  });

  it("after Apply keep only what was switched while the request ran", () => {
    const page: OrgPage = {
      departments: [{ ...hr, on: true }, sales], license: {}, contact: "",
      total: { departments: 2, agents: 2, running: 2, cost: 0 },
    };
    const sent: Pending = { departments: { hr: true }, agents: {} };
    expect(afterApply(sent, sent, page)).toEqual({ departments: {}, agents: {} });
    const now: Pending = { departments: { hr: true }, agents: { "sales.upsell": true, "hr.trainer": true } };
    expect(afterApply(now, sent, page)).toEqual({ departments: {}, agents: { "sales.upsell": true, "hr.trainer": true } });
    const already: Pending = { departments: { hr: true }, agents: { "sales.manager": true } };   // the server has it
    expect(afterApply(already, { departments: {}, agents: {} }, page)).toEqual({ departments: {}, agents: {} });
  });

  it("after Apply, an agent switched on while it ran keeps its department on, though the Apply switched it off", () => {
    const page: OrgPage = {
      departments: [hr, { ...sales, on: false }], license: {}, contact: "",
      total: { departments: 0, agents: 0, running: 0, cost: 0 },
    };
    const sent: Pending = { departments: { sales: false }, agents: {} };
    const now: Pending = { departments: {}, agents: { "sales.upsell": true } };
    expect(afterApply(now, sent, page)).toEqual({ departments: { sales: true }, agents: { "sales.upsell": true } });
  });
});
