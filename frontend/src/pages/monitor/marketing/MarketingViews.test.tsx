/* The Marketing pages: under the marketing department in the menu (like the Sales pages under Sales), one brand at a
   time (no "every brand"): the analytics laid out as the Instagram analytics page (the messages are the seller desk:
   seller/SellerDesk.test.tsx); nothing for an account without marketing.view. */
import { waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";
import { META, VIEWER, renderMonitor } from "../../../test/monitor";
import type { AnalyticsPage } from "./types";

const SYNC = { source: "instagram", last_run_at: "2026-10-08T08:00:00+00:00", last_ok_at: "2026-10-08T08:00:00+00:00", ok: true,
  error: null, counts: { brands: 3, read: 2, posts: 2, threads: 2, failed: ["Gamma"] } };
const ANALYTICS: AnalyticsPage = {
  sync: SYNC, brands: ["Alfa", "Beta"], brand: "Alfa", today: "2026-10-08",
  tiles: { followers: 30546, account: "@alfa_official", new_followers: 12737, reach: 2397554, views: 4387524, avg_likes: 1649,
    posts: 15, reels_watch: 11.9, reels: 18 },
  followers_days: [{ day: "2026-10-06", value: 30100, measured: false }, { day: "2026-10-07", value: 30300, measured: false },
    { day: "2026-10-08", value: 30546, measured: true }],
  reach_days: [{ day: "2026-10-06", value: 14326 }, { day: "2026-10-07", value: 1084600 }, { day: "2026-10-08", value: 20000 }],
  posts: [{ date: "2026-10-02T10:00:00+05:00", caption: "Kafel yotqizishda eng ko'p xato", link: "https://instagram.com/p/1", value: 1265 },
    { date: "2026-10-25T10:00:00+05:00", caption: "Vanna xonasi remonti", link: null, value: 12940 }],
  reels: [{ date: "2026-10-02T10:00:00+05:00", caption: "Kafel yotqizishda", link: null, value: 17 }],
  months: [{ month: "2026-10", days: 30, followers: 30546, reach: 2787854 }, { month: "2026-09", days: 15, followers: 17809, reach: 790729 }],
  competition: {
    listed: true,
    accounts: [{ username: "rival.one", followers: 31240, ours: false }, { username: "alfa_official", followers: 30546, ours: true }],
    topics: [{ topic: "Maslahat va usul", ours: 4, theirs: 2 }, { topic: "Asbob-uskuna", ours: 0, theirs: 3 }],
    missing: ["Asbob-uskuna"],
    gaps: [{ username: "rival.one", topic: "Asbob-uskuna", likes: 2870, caption: "Perforator tanlashda adashmang", link: "https://instagram.com/p/r", date: "2026-10-01" }],
    failed: [],
  },
  audience: { age: [["25-34", 44]], gender: [["F", 80], ["M", 20]], city: [["Tashkent", 60]] },
};
const ROUTES = {
  "GET /api/monitor/meta": { body: { ...META, departments: [...META.departments, { id: "marketing", name: "Marketing", color: null }] } },
  "GET /api/marketing/analytics": { body: ANALYTICS },
};

const page = (id: string) => document.getElementById(id)!;
const page_ = page;
const marketingMenu = () => [...document.querySelectorAll<HTMLAnchorElement>('#nav .nav-dept[data-dept="marketing"] .nav-panels a')]
  .map((a) => a.textContent);

beforeEach(() => localStorage.clear());

describe("the Marketing pages", () => {
  it("are under the marketing department in the menu: Analytics, Messages, then Connections", async () => {
    await renderMonitor("#live", ROUTES);
    expect(marketingMenu()).toEqual(["Analytics", "Messages", "Connections"]);
  });

  it("show one brand as the Instagram page does: six numbers, two charts, likes, reels, months, competitors", async () => {
    const { calls } = await renderMonitor("#marketing-analytics", ROUTES);
    const view = page("marketing-analytics-page");
    await within(view).findByText("@alfa_official");
    expect([...view.querySelectorAll("#mk-kpis .kpi .label")].map((l) => l.textContent)).toEqual(
      ["Followers", "New followers", "Reach (30 days)", "Views (30 days)", "Average likes", "Reels watch time"]);
    expect(view.querySelector("#mk-followers-chart path.stroke")).not.toBeNull();
    expect(view.querySelector("#mk-reach-chart path.stroke")).not.toBeNull();
    expect(view.querySelector("#mk-likes")!.textContent).toContain("12 940 likes");
    expect(view.textContent).toContain("18 reels measured, watched 11.9 seconds on average");
    expect(view.querySelector("#mk-months")!.textContent).toContain("October 2026");
    expect(view.querySelector("#mk-rivals")!.textContent).toContain("US — @alfa_official");
    expect(view.querySelector("#mk-topics")!.textContent).toContain("Topics we have none of: Asbob-uskuna");
    expect(view.querySelector("#mk-gaps")!.textContent).toContain("Perforator tanlashda adashmang");
    expect(view.querySelector("#mk-aud-gender")!.textContent).toContain("Women24 437");     // 80% of 30 546, as people
    const select = within(view).getByRole("combobox", { name: "Brand" });
    expect([...select.querySelectorAll("option")].map((o) => o.textContent)).toEqual(["Alfa", "Beta"]);   // no "every brand"
    await userEvent.selectOptions(select, "Beta");
    await waitFor(() => expect(calls.filter((c) => c.path === "/api/marketing/analytics").pop()!.url).toContain("brand=Beta"));
  });

  it("show the ads and the people they brought, and every post's numbers", async () => {
    const day = (n: number) => `2026-10-0${n}`;
    const totals = { spend: 9, impressions: 2700, clicks: 36, leads: 3, conversations: 6, video_views: 270, people: 9,
      cost_per_lead: 3, cost_per_conversation: 1.5, cost_per_person: 1, ctr_pct: 1.33, active: 1 };
    const page: AnalyticsPage = {
      ...ANALYTICS,
      tiles: { ...ANALYTICS.tiles!, video_views: 9000, videos: 4, engagement_pct: 7 },
      ads: { sync: { ...SYNC, source: "meta_ads" }, brand: "Alfa", own: true, currency: "USD", totals,
        previous: { ...totals, spend: 6, people: 12 },
        days: [1, 2, 3].map((n) => ({ day: day(n), spend: 3, leads: 1, conversations: 2, clicks: 12 })),
        campaigns: [{ id: "c1", name: "Direct oktabr", status: "ACTIVE", goal: "engagement", result_type: "conversations",
          daily_budget: 5, ends: null, spend: 30, results: 15, cost_per_result: 2, leads: 6, conversations: 15, cost_per_lead: 5,
          cost_per_conversation: 2, clicks: 120, ctr_pct: 1.33, frequency: 3, video_views: 900,
          warnings: ["the audience is tired"], read_at: "2026-10-08T08:00:00+00:00" }] },
    };
    await renderMonitor("#marketing-analytics", { ...ROUTES, "GET /api/marketing/analytics": { body: page } });
    const view = page_("marketing-analytics-page");
    await within(view).findByText("Direct oktabr");
    expect([...view.querySelectorAll("#mk-ads-kpis .kpi .label")].map((l) => l.textContent)).toEqual(
      ["Ad spend (30 days)", "People from ads", "Cost per person", "Leads", "Direct conversations", "Link clicks"]);
    expect(view.querySelector("#mk-a-spend")!.textContent).toContain("+50% against the 30 days before");
    expect(view.querySelector("#mk-a-people")!.textContent).toContain("−25% against the 30 days before");
    expect(view.querySelector("#mk-a-leads")!.textContent).toContain("3.00 USD per lead");
    expect(view.querySelector("#mk-spend-chart path.stroke")).not.toBeNull();
    expect(view.querySelector("#mk-people-chart path.stroke")).not.toBeNull();
    const camp = view.querySelector("#mk-campaigns")!.textContent!;
    expect(camp).toContain("15 conversations");
    expect(camp).toContain("the audience is tired");
    expect(camp).toContain("270 video views");
    expect(view.querySelector("#mk-people")).toBeNull();                        // who wrote and from where is gone (2026-11-24)
    expect(view.querySelector("#mk-post-table")).toBeNull();                    // the table of every number is gone (2026-11-10)
    expect(view.querySelector("#mk-k-reels")!.textContent).toContain("9 000 video views · 4 videos in 30 days");
    expect(view.querySelector("#mk-k-likes")!.textContent).toContain("engagement 7%");
  });

  it("keep a brand's headings and say what it lacks instead of its numbers", async () => {
    const lacking: AnalyticsPage = { sync: SYNC, brands: ["Alfa", "Omega"], brand: "Omega", today: "2026-10-08", reading: false,
      missing: { instagram: ["ig_user_id"], ads: ["ad_account_id", "ads_token"] }, ads: null };
    await renderMonitor("#marketing-analytics", { ...ROUTES, "GET /api/marketing/analytics": { body: lacking } });
    const view = page_("marketing-analytics-page");
    await within(view).findByText(/Instagram is not connected for this brand yet: Instagram account ID\./);
    expect([...view.querySelectorAll("#mk-kpis .label")].map((l) => l.textContent)).toHaveLength(6);   // the headings stay
    expect(view.querySelector("#mk-ads .section-title")!.textContent).toBe("Ads and leads");
    expect(view.querySelector("#mk-ads")!.textContent).toContain("not connected for this brand yet: Ad account ID, Ads token.");
    expect(view.querySelector("#mk-ads-kpis")).toBeNull();
  });

  it("say Instagram or the ads are in demo mode, so nothing is read, and how to switch them", async () => {
    const demo = { ...SYNC, ok: false, error: "demo", counts: { ...SYNC.counts, demo: true } };
    const page: AnalyticsPage = { sync: demo, brands: ["Alfa"], brand: "Alfa", today: "2026-10-08", reading: true,
      missing: { instagram: [], ads: [] }, ads: { sync: { ...demo, source: "meta_ads" }, brand: null } };
    await renderMonitor("#marketing-analytics", { ...ROUTES, "GET /api/marketing/analytics": { body: page } });
    const view = page_("marketing-analytics-page");
    expect((await within(view).findByText(/The Instagram system is not in real mode \(demo\)/)).id).toBe("mk-sync");
    expect(view.querySelector("#mk-ads-sync")!.textContent).toContain("The ads system is not in real mode (demo)");
  });

  it("say a brand just connected is being read", async () => {
    const reading: AnalyticsPage = { sync: SYNC, brands: ["Alfa", "Delta"], brand: "Delta", today: "2026-10-08", reading: true,
      missing: { instagram: [], ads: ["ad_account_id"] }, ads: null };
    await renderMonitor("#marketing-analytics", { ...ROUTES, "GET /api/marketing/analytics": { body: reading } });
    await within(page_("marketing-analytics-page")).findByText("«Delta» was just connected: its Instagram is read within a minute.");
  });

  it("say when the ad account has not been read yet", async () => {
    const page: AnalyticsPage = { ...ANALYTICS, ads: { sync: null, brand: null } };
    await renderMonitor("#marketing-analytics", { ...ROUTES, "GET /api/marketing/analytics": { body: page } });
    const view = page_("marketing-analytics-page");
    await within(view).findByText(/The ad account has not been read yet/);
    expect(view.querySelector("#mk-ads-kpis")).toBeNull();
  });

  it("are not in the menu, and do not open, without marketing.view", async () => {
    await renderMonitor("#marketing-analytics", ROUTES, VIEWER);
    expect(marketingMenu()).toEqual([]);
    expect(page("view-marketing-analytics").hidden).toBe(true);
  });
});
