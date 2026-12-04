/* Marketing → Connections: under the marketing department, after Messages. Only the brands (Brands.test.tsx) and what
   each brand lacks for ads and posts: every system the agents work with is set on Data → Connections, the same for
   every department, so none is shown or asked for here, nor the seller's own Telegram bot (connected through amoCRM). */
import { waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";
import { META, OWNER, renderMonitor } from "../../../test/monitor";
import type { BrandsPage } from "./types";

const NO_BRANDS: BrandsPage = { brands: [], readable: true, tokens: [], main: { var: "META_SYSTEM_USER_TOKEN", set: true },
  single: { ig_user_id: "17841400000000000", page_id: "", ad_account_id: "" } };
const MARKETING_META = { ...META, departments: [...META.departments, { id: "marketing", name: "Marketing", color: null }] };

const ROUTES = {
  "GET /api/monitor/meta": { body: MARKETING_META },
  "GET /api/marketing/brands": { body: NO_BRANDS },
};

const page = () => document.getElementById("marketing-connections-page")!;
const marketingMenu = () => [...document.querySelectorAll<HTMLAnchorElement>('#nav .nav-dept[data-dept="marketing"] .nav-panels a')]
  .map((a) => a.textContent);
const brands = () => waitFor(() => {
  const el = page().querySelector<HTMLElement>("#brands");
  if (!el) throw new Error("no brands yet");
  return el;
});

beforeEach(() => localStorage.clear());

describe("Marketing → Connections", () => {
  it("is under the marketing department in the menu, after Messages", async () => {
    await renderMonitor("#live", ROUTES);
    expect(marketingMenu()).toEqual(["Analytics", "Messages", "Connections"]);
  });

  it("holds only the brands and their readiness: no system, no key, no bot", async () => {
    const { calls } = await renderMonitor("#marketing-connections", ROUTES);
    await brands();
    expect(page().querySelector("#brand-add")).not.toBeNull();                       // settings.manage: brands added here
    expect(page().querySelector("[data-id]")).toBeNull();                            // no system card
    expect(page().querySelector("#seller-bot")).toBeNull();
    expect(calls.some((c) => c.path === "/api/marketing/connections")).toBe(false);   // the systems are Connections' own
  });

  it("checks what each brand lacks for ads and posts only when asked, and says what fixes each", async () => {
    const user = userEvent.setup();
    const checked = {
      checked_at: "2026-10-08T12:00:00+0500",
      ads: { mode: "real", brands: [
        { brand: "Alfa", instagram: "alfa_official", ready: true, missing: [], checks: [{ id: "account_active", ok: true }],
          goals: { messages: { ok: true, why: [] }, lead_form: { ok: false, why: ["lead_form"] } } },
        { brand: "Beta", instagram: "beta_uz", ready: false, missing: ["account_active", "daily_limit"], checks: [
          { id: "account_active", ok: false, status: "UNSETTLED" }, { id: "payment", ok: null },
          { id: "daily_limit", ok: false, cap: 50, currency: "UZS" }] }] },
      posts: { mode: "real", brands: [
        { brand: "Alfa", ready: true, missing: [], checks: [{ id: "quota", ok: true, used: 3, total: 100 }] },
        { brand: "Beta", ready: false, missing: ["quota"], checks: [{ id: "quota", ok: false, used: 100, total: 100 }] }] },
    };
    const { calls } = await renderMonitor("#marketing-connections", {
      ...ROUTES,
      "GET /api/marketing/readiness": { body: { checked_at: null } },
      "POST /api/marketing/readiness/check": { body: checked },
    });
    await within(page()).findByText("Not checked yet: press Check.");
    expect(calls.some((c) => c.path === "/api/marketing/readiness/check")).toBe(false);   // opening never asks Meta
    await user.click(document.getElementById("ready-check")!);
    const beta = await waitFor(() => {
      const el = page().querySelector<HTMLElement>('[data-brand="Beta"]');
      if (!el) throw new Error("no card yet");
      return el;
    });
    expect(within(beta).getByText("2 missing")).toBeInTheDocument();
    expect(beta.textContent).toContain("The ad account is UNSETTLED: settle it in Ads Manager → Billing.");
    expect(beta.textContent).toContain("Meta did not say");                                // payment: not told, not "no"
    expect(beta.textContent).toContain("Daily limit 50 UZS");
    expect(beta.querySelector('[data-group="posts"]')!.textContent).toContain("Today's posts: 100 of 100");
    const alfa = page().querySelector<HTMLElement>('[data-brand="Alfa"]')!;
    expect(within(alfa).getAllByText("Ready")).toHaveLength(2);
    expect(alfa.querySelector('[data-goal="messages"]')!.textContent).toBe("✓ Direct messages");   // what kinds it can run
    expect(alfa.querySelector('[data-goal="lead_form"]')!.getAttribute("title")).toBe("Lead forms (optional)");
  });

  it("shows the brands without changing them to someone who may not manage settings", async () => {
    await renderMonitor("#marketing-connections", ROUTES, { ...OWNER, permissions: ["monitor.view", "marketing.view"] });
    await brands();
    expect(page().querySelector("#brand-add")).toBeNull();
    expect(page().querySelector("[data-id]")).toBeNull();
  });
});
