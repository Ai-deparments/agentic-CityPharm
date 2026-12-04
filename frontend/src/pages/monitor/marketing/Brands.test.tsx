/* Marketing → Connections → Brands: each brand of the Analytics page with its own Instagram, page and ad account IDs
   and the token each is read with — saved or not, the main one, its own or another brand's, never the token itself;
   added, changed and removed here by those who manage settings (the server keeps them where the connectors read
   them). */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";
import { META, OWNER, renderMonitor } from "../../../test/monitor";
import type { Call } from "../../../test/server";
import type { MarketingConnectionsPage } from "./MarketingConnections";
import type { BrandsPage } from "./types";

const PAGE: MarketingConnectionsPage = { bot: { set: false, state: "off", code: "tg_no_token" }, systems: [] };
const MARKETING_META = { ...META, departments: [...META.departments, { id: "marketing", name: "Marketing", color: null }] };
const OWN_TOKEN = "IGAA" + "x".repeat(30);   // built, so scripts/guard.py sees no token in the source

const BRANDS: BrandsPage = {
  readable: true,
  main: { var: "META_SYSTEM_USER_TOKEN", set: true },
  single: { ig_user_id: "", page_id: "", ad_account_id: "" },
  tokens: [
    { var: "IG_TOKEN_AURORA", set: true, main: false, brands: ["Aurora"] },
    { var: "META_ADS_TOKEN", set: true, main: false, brands: ["Nova", "Lumen"] },
  ],
  brands: [
    { key: "aurora", name: "Aurora", instagram: "aurora.uz", ig_user_id: "17841400000000001", page_id: "100000000000001",
      ad_account_id: "act_200000000001", business_id: "", competitors: ["rival_official", "rival_two"],
      seller_ai: true, amo_sources: [],
      ig_token: { var: "IG_TOKEN_AURORA", set: true, kind: "own" },
      ads_token: { var: "META_SYSTEM_USER_TOKEN", set: true, kind: "main" } },
    { key: "nova", name: "Nova", instagram: "nova.uz", ig_user_id: "17841400000000002", page_id: "",
      ad_account_id: "200000000002", business_id: "300000000002", competitors: [],
      seller_ai: false, amo_sources: ["10000001"],
      ig_token: { var: "IG_TOKEN_NOVA", set: false, kind: "own" },
      ads_token: { var: "META_ADS_TOKEN", set: true, kind: "shared" } },
  ],
};

function routes(brands: BrandsPage[], more: Record<string, (call: Call) => { status?: number; body?: unknown }> = {}) {
  let n = 0;
  return {
    "GET /api/monitor/meta": { body: MARKETING_META },
    "GET /api/marketing/connections": { body: PAGE },
    "GET /api/marketing/brands": () => ({ body: brands[Math.min(n++, brands.length - 1)] }),
    ...more,
  };
}

const section = () => document.getElementById("brands")!;
const card = (key: string) => waitFor(() => {
  const el = section()?.querySelector<HTMLElement>(`[data-brand-key="${key}"]`);
  if (!el) throw new Error("no card yet");
  return el;
});
const dialog = () => document.querySelector<HTMLElement>(".modal")!;

beforeEach(() => localStorage.clear());

describe("Marketing → Connections → Brands", () => {
  it("shows each brand's IDs and whose token it uses, never a token", async () => {
    await renderMonitor("#marketing-connections", routes([BRANDS]));
    const aurora = await card("aurora");
    expect(within(aurora).getByText("@aurora.uz")).toBeInTheDocument();
    expect([...aurora.querySelectorAll("[data-id-of]")].map((s) => [s.textContent, s.className]))   // filled in or not,
      .toEqual([["Instagram", "key ok"], ["Page", "key ok"], ["Ads", "key ok"], ["Business · not set", "key unset"]]);  // never a number
    expect(aurora.textContent).not.toContain("17841400000000001");
    expect(aurora.querySelector('[data-token="ig_token"]')!.textContent).toBe("Instagram token: Its own token · saved");
    expect(aurora.querySelector('[data-token="ads_token"]')!.textContent)
      .toBe("Ads token: The company's main token (META_SYSTEM_USER_TOKEN) · saved");
    expect(aurora.querySelector("[data-rivals]")!.textContent).toBe("2 competitors: @rival_official, @rival_two");
    const nova = await card("nova");
    expect(nova.className).toContain("st-keys");                                 // its own Instagram token is missing
    expect(nova.querySelector('[data-id-of="Page"]')!.className).toBe("key no");          // ✗: not filled in
    expect(nova.querySelector('[data-id-of="Page"]')!.textContent).toBe("Page · not set");
    expect(nova.querySelector('[data-token="ads_token"]')!.textContent).toBe("Ads token: META_ADS_TOKEN · saved");
  });

  it("adds a brand with its own token pasted", async () => {
    const user = userEvent.setup();
    const { calls } = await renderMonitor("#marketing-connections", routes([BRANDS, BRANDS], {
      "POST /api/marketing/brands/save": () => ({ body: { ok: true, key: "vegalab", name: "Vega Lab", restarted: true } }),
    }));
    await card("aurora");
    await user.click(screen.getByRole("button", { name: "Add a brand" }));
    expect(dialog().querySelector("h3")!.textContent).toBe("A new brand");
    const paste = async (id: string, text: string) => {     // as copied from Meta: pasted, not typed key by key
      await user.click(dialog().querySelector<HTMLInputElement>(id)!);
      await user.paste(text);
    };
    await paste("#brand-name", "Vega Lab");
    await paste("#brand-instagram", "vegalab.uz");
    await paste("#brand-ig_user_id", "17841400000000005");
    await paste("#brand-page_id", "100000000000005");
    await paste("#brand-competitors", "vitalproteins, neocell");
    expect(dialog().querySelector("#brand-ads_token-use")).toBeNull();             // no ad account: no ads token asked
    await user.selectOptions(dialog().querySelector<HTMLSelectElement>("#brand-ig_token-use")!, "own");
    const field = dialog().querySelector<HTMLInputElement>("#brand-ig_token")!;
    expect(field.type).toBe("password");
    await paste("#brand-ig_token", OWN_TOKEN);
    await user.click(within(dialog()).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(calls.find((c) => c.path === "/api/marketing/brands/save")?.body).toEqual({
      was: "", name: "Vega Lab", instagram: "vegalab.uz", ig_user_id: "17841400000000005", page_id: "100000000000005",
      ad_account_id: "", business_id: "", competitors: "vitalproteins, neocell", amo_sources: "", seller_ai: true,
      ig_token: { use: "own", value: OWN_TOKEN }, ads_token: { use: "main" },
    }));
    await screen.findByText("Vega Lab is saved. The company restarted: it works now.");
    expect(document.querySelector(".modal")).toBeNull();
  }, 20000);                                   // many steps typed and pasted: slow machines need the time

  it("changes a brand: another brand's token offered, a refusal said in the dialog", async () => {
    const user = userEvent.setup();
    const { calls } = await renderMonitor("#marketing-connections", routes([BRANDS], {
      "POST /api/marketing/brands/save": () => ({ status: 400, body: { error: "Facebook page ID: digits only, as Meta shows it.",
        code: "brands.id_bad" } }),
    }));
    await user.click(within(await card("aurora")).getByRole("button", { name: "Edit" }));
    expect(dialog().querySelector<HTMLInputElement>("#brand-page_id")!.value).toBe("100000000000001");
    const ads = dialog().querySelector<HTMLSelectElement>("#brand-ads_token-use")!;
    expect(ads.value).toBe("main");
    expect([...ads.options].map((o) => o.value)).toEqual(["main", "own", "META_ADS_TOKEN"]);   // its own is not "another's"
    const ig = dialog().querySelector<HTMLSelectElement>("#brand-ig_token-use")!;
    expect(ig.value).toBe("own");
    expect([...ig.options].map((o) => o.value)).toEqual(["main", "own"]);          // an ads token is never offered here
    expect(dialog().querySelector<HTMLInputElement>("#brand-ig_token")!.placeholder).toBe("Saved — paste a new one to replace it");
    await user.selectOptions(ads, "META_ADS_TOKEN");
    const name = dialog().querySelector<HTMLInputElement>("#brand-name")!;
    await user.clear(name);
    await user.type(name, "Aurora Brand");
    expect(dialog().textContent).toContain("A new name starts a new history on the Marketing pages");
    const pageId = dialog().querySelector<HTMLInputElement>("#brand-page_id")!;
    await user.clear(pageId);
    await user.type(pageId, "12ab");
    await user.click(within(dialog()).getByRole("button", { name: "Save" }));
    expect(await within(dialog()).findByRole("alert")).toHaveTextContent("Facebook page ID: digits only, as Meta shows it.");
    const sent = calls.find((c) => c.path === "/api/marketing/brands/save")!.body as Record<string, unknown>;
    expect(sent).toMatchObject({ was: "aurora", name: "Aurora Brand", page_id: "12ab",
      ig_token: { use: "own" }, ads_token: { use: "META_ADS_TOKEN" } });
  });

  it("keeps the AI seller off for a brand and saves its amoCRM source", async () => {
    const user = userEvent.setup();
    const { calls } = await renderMonitor("#marketing-connections", routes([BRANDS, BRANDS], {
      "POST /api/marketing/brands/save": () => ({ body: { ok: true, key: "nova", name: "Nova", restarted: true } }),
    }));
    const nova = await card("nova");
    expect(nova.querySelector("[data-seller-off]")!.textContent).toBe("AI seller off for this brand");
    expect((await card("aurora")).querySelector("[data-seller-off]")).toBeNull();
    await user.click(within(nova).getByRole("button", { name: "Edit" }));
    const ai = dialog().querySelector<HTMLInputElement>("#brand-seller-ai")!;
    expect(ai.checked).toBe(false);
    expect(dialog().querySelector<HTMLInputElement>("#brand-amo_sources")!.value).toBe("10000001");
    await user.click(ai);
    expect(ai.checked).toBe(true);
    await user.click(within(dialog()).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(calls.find((c) => c.path === "/api/marketing/brands/save")?.body)
      .toMatchObject({ was: "nova", seller_ai: true, amo_sources: "10000001" }));
  });

  it("removes a brand only after asking", async () => {
    const user = userEvent.setup();
    let removed = false;                                   // the list without Nova only once it is removed
    const { calls } = await renderMonitor("#marketing-connections", {
      ...routes([BRANDS]),
      "GET /api/marketing/brands": () => ({ body: removed ? { ...BRANDS, brands: [BRANDS.brands[0]] } : BRANDS }),
      "POST /api/marketing/brands/remove": () => {
        removed = true;
        return { body: { ok: true, key: "nova", name: "Nova", restarted: false } };
      },
    });
    const nova = await card("nova");
    await user.click(within(nova).getByRole("button", { name: "Remove" }));
    expect(calls.some((c) => c.path === "/api/marketing/brands/remove")).toBe(false);
    expect(nova.textContent).toContain("Nova will not be read any more");
    await user.click(within(nova).getByRole("button", { name: "Yes, remove" }));
    await waitFor(() => expect(calls.find((c) => c.path === "/api/marketing/brands/remove")?.body).toEqual({ key: "nova" }));
    await screen.findByText("Nova is removed. Restart the company for it to take effect.");
    await waitFor(() => expect(section().querySelector('[data-brand-key="nova"]')).toBeNull());
  });

  it("says when there is no brand, and when the setting cannot be read", async () => {
    await renderMonitor("#marketing-connections", routes([{ ...BRANDS, brands: [], tokens: [],
      single: { ig_user_id: "17841400000000000", page_id: "", ad_account_id: "" } }]));
    await waitFor(() => expect(section().querySelector("[data-brands-none]")!.textContent)
      .toContain("the agents use the company's one account (17841400000000000)"));
    expect(screen.getByRole("button", { name: "Add a brand" })).toBeInTheDocument();
  });

  it("never offers to change a setting it cannot read", async () => {
    await renderMonitor("#marketing-connections", routes([{ ...BRANDS, brands: [], readable: false }]));
    await waitFor(() => expect(section().querySelector("[data-brands-unreadable]")).not.toBeNull());
    expect(screen.queryByRole("button", { name: "Add a brand" })).toBeNull();
  });

  it("shows the brands without their buttons to someone who may not manage settings", async () => {
    await renderMonitor("#marketing-connections", routes([BRANDS]), { ...OWNER, permissions: ["monitor.view", "marketing.view"] });
    const aurora = await card("aurora");
    expect(within(aurora).queryByRole("button", { name: "Edit" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Add a brand" })).toBeNull();
  });

  it("checks one brand and says each main job in a line, what is missing only when asked", async () => {
    const user = userEvent.setup();
    const answer = {
      brand: "aurora",
      accounts: { mode: "real", brands: [{ brand: "Aurora", ready: false, missing: ["page_ig", "ad_account"], checks: [
        { id: "ig_token", ok: true, var: "IG_TOKEN_AURORA", who: "aurora.uz" },
        { id: "ig_account", ok: true, username: "aurora.uz" },
        { id: "page_ig", ok: false, page: "Nova Uzbekistan", linked: "nova.uz" },
        { id: "ad_account", ok: false, name: "ads", status: "UNSETTLED", currency: "USD" },
        { id: "competitors", ok: null, limited: true, error: "(#4) Application request limit reached" }] }] },
      ads: { mode: "real", brands: [{ brand: "Aurora", ready: false, missing: ["account_active"], checks: [
        { id: "account", ok: true, name: "ads", currency: "USD" }, { id: "account_active", ok: false, status: "UNSETTLED" }],
        goals: { reach: { ok: false, why: ["account_active"] } } }] },
      posts: { mode: "real", brands: [{ brand: "Aurora", ready: true, missing: [], checks: [{ id: "quota", ok: true, used: 1, total: 100 }],
        goals: { photo: { ok: true, why: [] }, carousel: { ok: true, why: [] }, reel: { ok: true, why: [] }, story: { ok: false, why: ["account_type"] } } }] },
      direct: { mode: "real", brands: [{ brand: "Aurora", ready: true, missing: [], checks: [{ id: "meta_dm_read", ok: true, conversations: "3" }] }] },
    };
    const { calls } = await renderMonitor("#marketing-connections", routes([BRANDS], {
      "POST /api/marketing/brands/check": () => ({ body: answer }),
    }));
    const aurora = await card("aurora");
    await user.click(within(aurora).getByRole("button", { name: "Check" }));
    await waitFor(() => expect(aurora.querySelector("[data-brand-check]")).not.toBeNull());
    expect(calls.find((c) => c.path === "/api/marketing/brands/check")?.body).toEqual({ brand: "aurora" });
    const tasks = [...aurora.querySelectorAll<HTMLElement>("[data-task]")];             // one under another
    expect(tasks.map((x) => [x.dataset.task, x.className, x.querySelector(".task-say b")!.textContent])).toEqual([
      ["ads", "task bad", "Cannot launch ads (targeting)"],
      ["posts", "task part", "Can post, not every format"],
      ["competitors", "task unk", "Competitors could not be checked"],          // its own job, not the IDs' fault
      ["direct", "task ok", "Direct works: customers' messages come in and get answers"],
      ["accounts", "task bad", "IDs or tokens have problems"]]);
    expect(tasks[1].querySelector(".task-say small")!.textContent).toBe("It can: Photo, Carousel, Reels");
    expect(aurora.querySelector("[data-task-body]")).toBeNull();                       // nothing open by itself
    await user.click(within(tasks[0]).getByRole("button", { name: "What is missing" }));
    const body = tasks[0].querySelector("[data-task-body]")!;
    expect(body.textContent).toContain("Missing:");
    expect([...body.querySelectorAll("[data-check]")].map((li) => li.getAttribute("data-check"))).toEqual(["account_active"]);
    expect(body.querySelector('[data-kind="reach"]')!.textContent).toBe("ReachThe reasons are listed above");   // not repeated
    await user.click(within(tasks[1]).getByRole("button", { name: "What is missing" }));
    expect(tasks[1].querySelector('[data-kind="story"] small')!.textContent)
      .toBe("Switch the account to a business account for Stories");                // its own reason, as what to do
    await user.click(within(tasks[4]).getByRole("button", { name: "What is missing" }));
    const ids = tasks[4].querySelector("[data-task-body]")!;
    const page = ids.querySelector('[data-check="page_ig"]')!;                       // the problem first, the need under it
    expect(page.textContent).toMatch(/^The Facebook page filled in \(Page ID\) «Nova Uzbekistan» is linked to the Instagram @nova\.uz, not to this brand's Instagram/);
    expect(page.querySelector(".task-need")!.textContent).toBe("Link the Facebook page (Page ID) to this brand's Instagram");   // a command
    expect(ids.querySelector('[data-check="ad_account"]')!.textContent).toMatch(/^The ad account «ads» is UNSETTLED: settle it in Ads Manager → Billing/);
    expect(ids.querySelector('[data-check="competitors"]')).toBeNull();               // not the IDs' and tokens' job
    expect(ids.querySelector('[data-check="ig_token"]')).toBeNull();                  // what works is not listed here
    await user.click(within(tasks[4]).getByRole("button", { name: "All checks" }));
    expect(ids.querySelector('[data-check="ig_token"]')!.textContent).toBe("Instagram token IG_TOKEN_AURORA works · aurora.uz");
    await user.click(within(tasks[2]).getByRole("button", { name: "What is missing" }));
    expect(tasks[2].querySelector('[data-check="competitors"]')!.textContent).toContain("Meta's call limit for the hour is reached");
    expect(within(tasks[3]).queryByRole("button", { name: "What is missing" })).toBeNull();   // ready: nothing missing
    await user.click(within(tasks[3]).getByRole("button", { name: "All checks" }));
    expect(tasks[3].querySelector('[data-task-body] [data-check="meta_dm_read"]')).not.toBeNull();   // its lines at once
  });

  it("says which competitors a brand sees, and through which account", async () => {
    const user = userEvent.setup();
    const answer = { brand: "aurora", accounts: { mode: "real", brands: [{ brand: "Aurora", ready: true, missing: [], checks: [
      { id: "ig_account", ok: true, username: "aurora.uz" },
      { id: "competitors", ok: false, found: ["rival_official"], missing: ["nobody"], via: "nova.uz" }] }] } };
    await renderMonitor("#marketing-connections", routes([BRANDS], { "POST /api/marketing/brands/check": () => ({ body: answer }) }));
    const aurora = await card("aurora");
    await user.click(within(aurora).getByRole("button", { name: "Check" }));
    await waitFor(() => expect(aurora.querySelector('[data-task="competitors"]')).not.toBeNull());
    const rivals = aurora.querySelector<HTMLElement>('[data-task="competitors"]')!;
    expect(rivals.querySelector(".task-say b")!.textContent).toBe("Sees some of its competitors, not all");
    expect(rivals.querySelector(".task-say small")!.textContent).toBe("Sees: @rival_official (through @nova.uz)");
    await user.click(within(rivals).getByRole("button", { name: "What is missing" }));
    expect(rivals.querySelector('[data-check="competitors"]')!.textContent).toContain("Not found: nobody");
    expect(aurora.querySelector('[data-task="accounts"] .task-say b')!.textContent).toBe("IDs and tokens are in order");
  });

  it("names the system in demo mode: Instagram alone is never called the ads system", async () => {
    const user = userEvent.setup();
    const part = (mode: string) => ({ mode, brands: [{ brand: "Aurora", ready: false, missing: [], checks: [] }] });
    const answer = { brand: "aurora", accounts: part("mock"), ads: part("real"), posts: part("mock") };
    await renderMonitor("#marketing-connections", routes([BRANDS], { "POST /api/marketing/brands/check": () => ({ body: answer }) }));
    const aurora = await card("aurora");
    await user.click(within(aurora).getByRole("button", { name: "Check" }));
    await waitFor(() => expect(aurora.querySelector("[data-brand-check]")).not.toBeNull());
    expect(aurora.querySelector('[data-demo="ads"]')).toBeNull();
    expect(aurora.querySelector('[data-demo="instagram"]')!.textContent).toContain("The Instagram system is in demo mode");
  });

  it("checks a brand as typed in its dialog before it is saved, and saves nothing", async () => {
    const user = userEvent.setup();
    const answer = { brand: "vegalab", accounts: { mode: "real", brands: [{ brand: "Vega Lab", ready: true, missing: [], checks: [
      { id: "ig_account", ok: true, username: "vegalab.uz" }] }] }, ads: { mode: "real", brands: [] }, posts: { mode: "real", brands: [] } };
    const { calls } = await renderMonitor("#marketing-connections", routes([BRANDS], {
      "POST /api/marketing/brands/try": () => ({ body: answer }),
    }));
    await card("aurora");
    await user.click(screen.getByRole("button", { name: "Add a brand" }));
    await user.type(dialog().querySelector<HTMLInputElement>("#brand-name")!, "Vega Lab");
    await user.type(dialog().querySelector<HTMLInputElement>("#brand-ig_user_id")!, "17841400000000009");
    await user.click(dialog().querySelector<HTMLButtonElement>("#brand-try")!);
    await waitFor(() => expect(dialog().querySelector("[data-brand-check]")).not.toBeNull());
    const tried = calls.find((c) => c.path === "/api/marketing/brands/try")!.body as Record<string, unknown>;
    expect(tried.name).toBe("Vega Lab");
    expect(tried.ig_user_id).toBe("17841400000000009");
    expect(calls.some((c) => c.path === "/api/marketing/brands/save")).toBe(false);   // checked, not saved
    const ids = dialog().querySelector<HTMLElement>('[data-task="accounts"]')!;
    expect(ids.querySelector(".task-say b")!.textContent).toBe("IDs and tokens are in order");
    await user.click(within(ids).getByRole("button", { name: "All checks" }));
    expect(ids.querySelector('[data-check="ig_account"]')!.textContent).toContain("@vegalab.uz");
  });

});
