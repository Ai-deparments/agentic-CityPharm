import { describe, expect, it } from "vitest";
import { applied, hrOn, orgPage, SAVED } from "./fixtures";
import { isOrgApplied, isOrgPage } from "./shape";

describe("isOrgPage", () => {
  it("takes the server's page, an empty catalog, and the fields it does not need left out", () => {
    expect(isOrgPage(orgPage())).toBe(true);
    expect(isOrgPage(orgPage("uz"))).toBe(true);
    expect(isOrgPage({ departments: [], license: {}, contact: "", total: { departments: 0, agents: 0, running: 0, cost: 0 } }))
      .toBe(true);
    const page = orgPage();
    page.departments[1].agents[0] = { ...page.departments[1].agents[0], needs: undefined as never, role: undefined as never };
    expect(isOrgPage(page)).toBe(true);
  });

  it.each([
    ["nothing", undefined],
    ["null", null],
    ["a text", "<html>"],
    ["an empty object (lib/api's reading of a body that is not JSON)", {}],
    ["a list", []],
    ["departments that are not a list", { ...orgPage(), departments: {} }],
    ["no totals", { ...orgPage(), total: undefined }],
    ["totals that are a list", { ...orgPage(), total: [] }],
    ["a department that is null", { ...orgPage(), departments: [null] }],
    ["a department without an id", { ...orgPage(), departments: [{ ...orgPage().departments[0], id: undefined }] }],
    ["a department named by an object", { ...orgPage(), departments: [{ ...orgPage().departments[0], name: {} }] }],
    ["a department without staff", { ...orgPage(), departments: [{ ...orgPage().departments[0], agents: null }] }],
    ["an agent that is a text", { ...orgPage(), departments: [{ ...orgPage().departments[0], agents: ["coo"] }] }],
    ["an agent with a role that is an object", { ...orgPage(), departments: [{ ...orgPage().departments[0],
      agents: [{ ...orgPage().departments[0].agents[0], role: { en: "x" } }] }] }],
    ["an agent's systems that are not a list", { ...orgPage(), departments: [{ ...orgPage().departments[0],
      agents: [{ ...orgPage().departments[0].agents[0], needs: "pos" }] }] }],
  ])("refuses %s", (_what, value) => {
    expect(isOrgPage(value)).toBe(false);
  });
});

describe("isOrgApplied", () => {
  it("takes the server's answer", () => {
    expect(isOrgApplied(applied(hrOn(), SAVED))).toBe(true);
  });

  it.each([
    ["an empty object", {}],
    ["no page", { ...applied(hrOn(), SAVED), page: undefined }],
    ["a page that cannot be drawn", { ...applied(hrOn(), SAVED), page: {} }],
    ["no sentence", { ...applied(hrOn(), SAVED), message: undefined }],
    ["a sentence that is an object", { ...applied(hrOn(), SAVED), message: { en: SAVED } }],
  ])("refuses %s", (_what, value) => {
    expect(isOrgApplied(value)).toBe(false);
  });
});
