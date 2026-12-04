import { describe, expect, it } from "vitest";
import { COMPANY_WIDE, NO_FILTERS, opens, parseRoute, routeString, sameList, withFilter, type Route } from "./route";
import type { Permission } from "./types";

const everyone = () => true;
const viewer = (p: Permission) => p === "monitor.view";

describe("where the monitor is, after #", () => {
  it("reads the old page's addresses", () => {
    const r = parseRoute("#live?status=flagged&person=12&name=Aziz+K&range=7d&item=4031", everyone, null);
    expect(r).toEqual({ view: "live", range: "7d", item: 4031,
      filters: { ...NO_FILTERS, status: "flagged", person: "12", personName: "Aziz K" } });
    expect(parseRoute("", everyone, null)).toEqual({ view: "bosh", filters: NO_FILTERS, range: "today", item: null });
    expect(parseRoute("", (p) => p === "monitor.view", null).view).toBe("live");          // no business page: live
  });

  it("opens home instead of a view this person may not open, or that does not exist", () => {
    expect(parseRoute("#accounts", viewer, null).view).toBe("live");
    expect(parseRoute("#accounts", everyone, null).view).toBe("accounts");
    expect(parseRoute("#nothing", everyone, null).view).toBe("bosh");   // City Pharm: its own home page
    expect(parseRoute("#live", (p) => p === "business.view", null).view).toBe("bosh");   // the business page alone
    expect(parseRoute("#people", viewer, null).view).toBe("people");
    expect(parseRoute("#groups", viewer, null).view).toBe("live");
    expect(parseRoute("#groups", (p) => p === "people.manage", null).view).toBe("groups");
  });

  it("takes the remembered range when the address has none, and ignores a range it does not know", () => {
    expect(parseRoute("#live", everyone, "30d").range).toBe("30d");
    expect(parseRoute("#live?range=1y", everyone, null).range).toBe("today");
  });

  it("writes only what is set, in the old order, and never 'today'", () => {
    const route: Route = { view: "live", range: "7d", item: 5,
      filters: { ...NO_FILTERS, q: "un narxi", status: "failed", person: "3", personName: "Aziz" } };
    expect(routeString(route)).toBe("#live?status=failed&person=3&name=Aziz&q=un+narxi&range=7d&item=5");
    expect(routeString(route, false)).toBe("#live?status=failed&person=3&name=Aziz&q=un+narxi&range=7d");
    expect(routeString({ view: "people", filters: NO_FILTERS, range: "today", item: null })).toBe("#people");
    expect(routeString({ ...route, filters: { ...NO_FILTERS, personName: "orphan" } })).toBe("#live?range=7d&item=5");
  });

  it("round-trips", () => {
    const hash = "#live?status=refused&front=main&dept=hr&q=a%3Fb&range=30d&item=9";
    expect(routeString(parseRoute(hash, everyone, null))).toBe(hash);
  });

  it("sets one filter: a department and an agent exclude each other", () => {
    const agent = withFilter(NO_FILTERS, "agent", "hr.hr");
    expect(withFilter(agent, "dept", "bi")).toEqual({ ...NO_FILTERS, dept: "bi" });
    expect(withFilter({ ...NO_FILTERS, dept: "bi" }, "agent", "")).toEqual({ ...NO_FILTERS, dept: "bi" });
    expect(withFilter(NO_FILTERS, "person", "3", "Aziz")).toEqual({ ...NO_FILTERS, person: "3", personName: "Aziz" });
    expect(withFilter({ ...NO_FILTERS, person: "3", personName: "Aziz" }, "person", "")).toEqual(NO_FILTERS);
  });

  it("tells a new list from the same list with another question open", () => {
    const a = parseRoute("#live?status=failed&item=1", everyone, null);
    expect(sameList(a, parseRoute("#live?status=failed&item=2", everyone, null))).toBe(true);
    expect(sameList(a, parseRoute("#live?status=failed&range=7d", everyone, null))).toBe(false);
  });
});

describe("an account limited to some departments", () => {
  const viewer = (p: string) => p === "monitor.view";
  it("opens its conversations but none of the whole company's views, whatever its permissions", () => {
    expect(COMPANY_WIDE).toEqual(["home", "people", "insights", "costs", "bosh", "taminot", "taminot-order", "taminot-abc",
      "taminot-dead", "taminot-suppliers", "hr", "kamera", "kamera-events"]);
    const all = () => true;                                              // holds every permission (home needs business.view)
    for (const view of COMPANY_WIDE) {
      expect(opens(view, all)).toBe(true);                               // with the permission, open when not limited
      expect(opens(view, all, false)).toBe(false);                       // limited: never, whatever the permission
      expect(parseRoute(`#${view}`, viewer, null, ["hr"])).toMatchObject({ view: "live", filters: { dept: "hr" } });
    }
    expect(opens("accounts", () => true, false)).toBe(true);           // the rest is its permissions' (the server's)
  });

  it("has its first department's page for an Overview; another department or an agent named stays as asked", () => {
    expect(parseRoute("", viewer, null, ["hr", "bi"]).filters.dept).toBe("hr");
    expect(parseRoute("#live", viewer, null, ["hr"]).filters.dept).toBe("hr");
    expect(parseRoute("#live?status=failed", viewer, null, ["hr"]).filters).toMatchObject({ dept: "hr", status: "failed" });
    expect(parseRoute("#live?dept=bi", viewer, null, ["hr", "bi"]).filters.dept).toBe("bi");
    expect(parseRoute("#live?agent=hr.hr", viewer, null, ["hr"]).filters).toMatchObject({ dept: "", agent: "hr.hr" });
    expect(parseRoute("#live", viewer, null).filters.dept).toBe("");                   // every department: the Overview
  });
});
