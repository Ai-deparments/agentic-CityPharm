/* Marketing → Messages: the seller desk. The conversations as the seller's sales panel lays them out (the list with its
   filters, the conversation, the customer's card); staff answer, take a customer and give them back; orders change
   status; the AI seller is switched per channel; nothing to answer or switch without the permission. */
import { fireEvent, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { META, OWNER, VIEWER, renderMonitor } from "../../../test/monitor";
import type { Conversation, ConvList, Overview, OrdersPage, StatusPage } from "./types";

const NOW = Date.parse("2026-10-08T08:00:00+00:00");
const AI = { tg: { off: false, by: null, at: null }, ig: { off: false, by: null, at: null }, amo: { off: true, by: null, at: null },
  tga: { off: true, by: null, at: null } };
const OVERVIEW: Overview = {
  now: NOW, tz: "Asia/Tashkent", company: "Demo", live: true, pause_minutes: 30,
  health: { telegram: { state: "ok", code: "tg_ok", bot: "demo_seller_bot" }, instagram: { state: "off", code: "ig_no_account" } },
  ai: AI, orders_open: { lead: 1 }, waiting: { tg: 1 },
};
const LIST: ConvList = {
  now: NOW, ai: AI,
  accounts: [{ key: "tg", channel: "tg", brand: "", username: "" },
    { key: "ig:Alfa", channel: "ig", brand: "Alfa", username: "alfa_official" },
    { key: "ig:Beta", channel: "ig", brand: "Beta", username: "beta_uz" }],
  items: [
    { id: 5, channel: "tg", brand: "", name: "Aziz", handle: "@aziz_t", source: "organic", last_text: "Narxi qancha?", last_author: "customer",
      last_dir: "in", last_error: null, last_kind: "dm", last_at: NOW - 600_000, waiting_since: NOW - 600_000, paused: false,
      paused_until: null, taken_by: null, orders: 0, leads: 1, handoffs: 0, stage: null, heat: "hot" },
    { id: 6, channel: "ig", brand: "Alfa", name: "", handle: "", source: "ad:77 · Kuzgi aksiya", last_text: "Rahmat", last_author: "bot",
      last_dir: "out", last_error: null, last_kind: "dm", last_at: NOW - 7_200_000, waiting_since: null, paused: true,
      paused_until: NOW + 3_600_000, taken_by: "Malika", orders: 1, leads: 0, handoffs: 0, stage: "ordered", heat: null },
  ],
};
const CONV: Conversation = {
  now: NOW, total: 3, more: false,
  customer: { id: 5, channel: "tg", brand: "", ref: "42", name: "Aziz", username: "aziz_t", handle: "@aziz_t", source: "tg:reklama1",
    created_at: NOW - 86_400_000, phone: "+998901234567", paused: false, paused_until: null, taken_by: null, missed: 0,
    last_in: NOW - 600_000, window_open: true, stage: null, heat: "hot", stage_by: null, stage_at: null,
    orders: [{ id: 9, kind: "lead", summary: "Fasad paneli", status: "new", name: "Aziz", phone: "+998901234567", delivery: "",
      address: "", items: [], at: NOW - 3_000_000 }],
    demand: [] },
  messages: [
    { id: 1, dir: "in", author: "customer", kind: "dm", text: "Fasad paneli bormi?", staff: null, error: null, at: NOW - 3_600_000, media: [] },
    { id: 2, dir: "out", author: "bot", kind: "dm", text: "Bor, narxi 115 000 so'm.", staff: null, error: null, at: NOW - 3_590_000, media: [] },
    { id: 3, dir: "in", author: "customer", kind: "dm", text: "Narxi qancha?", staff: null, error: null, at: NOW - 600_000,
      media: [{ kind: "photo", name: "" }] },
  ],
  events: [{ type: "lead", id: 9, at: NOW - 3_000_000, summary: "Fasad paneli", status: "new", name: "Aziz", phone: "+998901234567" }],
};
const ORDERS: OrdersPage = { kind: "order", status: "open", counts: { lead: 1 }, items: [] };
const STATUS: StatusPage = {
  health: OVERVIEW.health, ai: AI,
  setup: { front: "seller", front_ok: true, front_key: false, agent: "marketing.seller", agent_ok: true, package: true, bot_token: true,
    app_secret: false, verify_token: false, instagram: [], webhook_url: "" },
  today: { tg: { incoming: 4, sent: 3, failed: 0, held: 1, waiting: 1 }, ig: { incoming: 0, sent: 0, failed: 0, held: 0, waiting: 0 },
    amo: { incoming: 0, sent: 0, failed: 0, held: 0, waiting: 0 }, tga: { incoming: 0, sent: 0, failed: 0, held: 0, waiting: 0 } },
  activity: { tg: { customers_day: 2, customers_week: 5, messages_day: 4, last_in: NOW - 600_000 } },
  settings: { live: true, testers: 0, pause_minutes: 30, reply_delay: 3 },
};
const ROUTES = {
  "GET /api/monitor/meta": { body: { ...META, departments: [...META.departments, { id: "marketing", name: "Marketing", color: null }] } },
  "GET /api/seller/overview": { body: OVERVIEW },
  "GET /api/seller/conversations": { body: LIST },
  "GET /api/seller/conversations/5": { body: CONV },
  "GET /api/seller/orders": { body: ORDERS },
  "GET /api/seller/status": { body: STATUS },
  "POST /api/seller/conversations/5/send": { body: { ok: true, paused_until: NOW + 1_800_000 } },
  "POST /api/seller/conversations/5/take": { body: { ok: true } },
  "POST /api/seller/conversations/5/stage": { body: { ok: true } },
  "POST /api/seller/orders/9/status": { body: { ok: true } },
  "POST /api/seller/ai": { body: { ok: true, channels: ["tg"], ai: { ...AI, tg: { off: true, by: "Test Owner", at: NOW } } } },
};
const page = () => document.getElementById("marketing-messages-page")!;

/* amoCRM's chats connected: one customer writing through amoCRM (its seller starts silent there). */
const AMO_ITEM = { ...LIST.items[0], id: 8, channel: "amo" as const, name: "Dilnoza", handle: "", source: "amo:telegram", heat: null,
  paused: true, taken_by: "amoCRM: Sevinch", handoffs: 1 };                 // given to an operator in amoCRM
const AMO_ROUTES = {
  ...ROUTES,
  "GET /api/seller/overview": { body: { ...OVERVIEW, health: { ...OVERVIEW.health, amocrm: { state: "ok", code: "amo_ready" } } } },
  "GET /api/seller/conversations": { body: { ...LIST, items: [...LIST.items, AMO_ITEM],
    accounts: [...(LIST.accounts || []), { key: "amo", channel: "amo", brand: "", username: "" }] } },
  "GET /api/seller/conversations/8": { body: { ...CONV, customer: { ...CONV.customer, id: 8, channel: "amo", ref: "501", name: "Dilnoza",
    username: "", handle: "", source: "amo:telegram", orders: [], paused: true, taken_by: "amoCRM: Sevinch" },
    events: [{ type: "amo", id: 31, at: NOW - 500_000, summary: "Telefon: +998901234567", operator: "Sevinch" }] } },
  "GET /api/seller/status": { body: { ...STATUS, health: { ...STATUS.health, amocrm: { state: "ok", code: "amo_ready" } },
    setup: { ...STATUS.setup, amocrm: { on: true, missing: [], webhook_url: "https://seller.example.uz/webhook/amocrm" } } } },
};

beforeEach(() => localStorage.clear());

describe("Marketing → Messages (the seller desk)", () => {
  it("lists every conversation with who waits, opens one with the seller's and staff's lines and the customer's card", async () => {
    await renderMonitor("#marketing-messages", ROUTES);
    const view = page();
    await within(view).findByText("Aziz", { selector: ".sd-conv-name" });
    expect([...view.querySelectorAll(".sd-tabs button")].map((b) => b.textContent)).toEqual(["Conversations1", "Orders1"]);
    const items = view.querySelectorAll("#sd-list .sd-conv");
    expect(items).toHaveLength(2);
    expect(items[0].textContent).toContain("No answer 10 min");          // the seller is on, yet 10 minutes without an answer
    expect(items[0].textContent).toContain("Hot");
    expect(items[1].textContent).toContain("Instagram customer");
    expect(items[1].textContent).toContain("Malika");
    expect([...view.querySelectorAll("#sd-top button")].map((b) => b.id)).toEqual(["sd-panel-open"]);   // the panel's button alone
    await userEvent.click(items[0]);
    const thread = view.querySelector("#sd-thread")!;
    await within(thread as HTMLElement).findByText("Fasad paneli bormi?");
    expect(thread.querySelector(".sd-msg.ai .sd-price")!.textContent).toBe("115 000 so'm");
    expect(thread.querySelector(".sd-media img")!.getAttribute("src")).toBe("/api/seller/media/3/0");
    expect(thread.textContent).toContain("Lead #9: Aziz +998901234567 — Fasad paneli · New");
    const card = view.querySelector("#sd-card")!;
    expect(card.textContent).toContain("Telegram link: reklama1");
    expect(card.querySelector('[data-heat="hot"]')!.getAttribute("aria-checked")).toBe("true");
  });

  it("shows amoCRM's customers under amoCRM, answered in amoCRM itself, with the seller off there until switched on", async () => {
    await renderMonitor("#marketing-messages", AMO_ROUTES);
    const view = page();
    await within(view).findByText("Dilnoza", { selector: ".sd-conv-name" });
    const options = [...view.querySelectorAll<HTMLOptionElement>("#sd-account option")].map((o) => o.textContent);
    expect(options[options.length - 1]).toBe("amoCRM (1)");
    await userEvent.selectOptions(view.querySelector<HTMLSelectElement>("#sd-account")!, "amo");
    expect([...view.querySelectorAll("#sd-list .sd-conv")].map((c) => c.getAttribute("data-id"))).toEqual(["8"]);
    const item = view.querySelector('#sd-list .sd-conv[data-id="8"]')!;
    expect(item.textContent).toContain("amoCRM: Sevinch");                     // whose operator it is now
    expect(item.textContent).not.toContain("Needs a manager");                 // no «Menejer kerak» (the owner, 2026-11-17)
    await userEvent.click(item);
    const added = await waitFor(() => {                                         // among the lines, the acts toggle off
      const found = view.querySelector("#sd-thread .sd-amo-added");
      if (!found) throw new Error("no amoCRM line yet");
      return found;
    });
    expect(added.textContent).toContain("Added to amoCRM: Sevinch");
    expect(added.querySelector(".sd-pill.sel")).not.toBeNull();                // the amoCRM pill's colour
    await waitFor(() => expect(view.querySelector("#sd-amo-hint")).not.toBeNull());
    expect(view.querySelector("#sd-compose")).toBeNull();                        // staff answer in amoCRM, not here
    expect(view.querySelector("#sd-card")!.textContent).toContain("amoCRM · telegram");
    await userEvent.click(view.querySelector("#sd-panel-open")!);
    const panel = await waitFor(() => document.getElementById("sd-panel")!);
    const amo = panel.querySelector('.sd-panel-row[data-channel="amo"] [role="switch"]')!;
    expect(amo.getAttribute("aria-checked")).toBe("false");                    // amoCRM's switch: off
  });

  it("shows the company's Telegram account beside the bot, each with its AI switch", async () => {
    const ACCOUNT_ROUTES = {
      ...ROUTES,
      "GET /api/seller/overview": { body: { ...OVERVIEW, health: { ...OVERVIEW.health,
        telegram_account: { state: "ok", code: "tga_ok", account: "demo_shop_uz" } } } },
      "POST /api/seller/ai": { body: { ok: true, channels: ["tga"], ai: { ...AI, tga: { off: false, by: null, at: null } } } },
    };
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(true);
    const { calls } = await renderMonitor("#marketing-messages", ACCOUNT_ROUTES);
    const view = page();
    await within(view).findByText("Aziz", { selector: ".sd-conv-name" });
    await userEvent.click(view.querySelector("#sd-panel-open")!);              // the switches are in the panel
    const panel = await waitFor(() => document.getElementById("sd-panel")!);
    const sw = (c: string) => panel.querySelector<HTMLButtonElement>(`.sd-panel-row[data-channel="${c}"] [role="switch"]`)!;
    expect(panel.querySelector('.sd-panel-row[data-channel="tg"]')!.textContent).toContain("Telegram");
    expect(sw("tg").getAttribute("aria-checked")).toBe("true");                // the bot answers
    expect(panel.querySelector('.sd-panel-row[data-channel="tga"]')!.textContent).toContain("Telegram account");
    expect(sw("tga").getAttribute("aria-checked")).toBe("false");              // the account starts silent
    await userEvent.click(sw("tga"));                                          // switching it on asks nothing
    await waitFor(() => expect(calls.find((c) => c.path === "/api/seller/ai")?.body).toEqual({ channel: "tga", on: true }));
    await waitFor(() => expect(sw("tga").getAttribute("aria-checked")).toBe("true"));
    expect(confirm).not.toHaveBeenCalled();
    await userEvent.click(sw("tg"));                                           // stopping the bot is asked first
    expect(confirm).toHaveBeenCalledTimes(1);
    confirm.mockRestore();
  });

  it("dates a line that is not today's, so one scrolled away from its day is not read as today's", async () => {
    const old = { ...CONV, messages: [{ ...CONV.messages[1], id: 7, at: NOW - 2 * 86_400_000 }, ...CONV.messages.slice(2)] };
    await renderMonitor("#marketing-messages", { ...ROUTES, "GET /api/seller/conversations/5": { body: old } });
    const view = page();
    await userEvent.click(await within(view).findByText("Aziz", { selector: ".sd-conv-name" }));
    const thread = view.querySelector("#sd-thread") as HTMLElement;
    await within(thread).findByText("Narxi qancha?");
    expect(thread.querySelector('.sd-msg[data-id="7"] .sd-msg-meta')!.textContent).toMatch(/^06\.10 \d\d:\d\d$/);   // the 6th of October
    expect(thread.querySelector('.sd-msg[data-id="3"] .sd-msg-meta')!.textContent).toMatch(/^\d\d:\d\d$/);        // today's: the time
  });

  it("filters the list: waiting, with staff", async () => {
    await renderMonitor("#marketing-messages", ROUTES);
    const view = page();
    await within(view).findByText("Aziz", { selector: ".sd-conv-name" });
    await userEvent.click(view.querySelector('[data-f="staff"]')!);
    expect([...view.querySelectorAll("#sd-list .sd-conv")].map((c) => c.getAttribute("data-id"))).toEqual(["6"]);
    await userEvent.click(view.querySelector('[data-f="wait"]')!);
    expect([...view.querySelectorAll("#sd-list .sd-conv")].map((c) => c.getAttribute("data-id"))).toEqual(["5"]);
    await userEvent.selectOptions(view.querySelector<HTMLSelectElement>("#sd-account")!, "ig:Alfa");
    expect(view.querySelector("#sd-list")!.textContent).toContain("No conversation in this filter.");
  });

  it("puts an emoji where the cursor is, from a picker with groups, a search by words and the ones used lately", async () => {
    await renderMonitor("#marketing-messages", ROUTES);
    const view = page();
    // an emoji in a CSS attribute selector is not found by the test's DOM: its buttons are matched by their attribute
    const emoji = (e: string) => [...view.querySelectorAll<HTMLButtonElement>(".sd-emoji-grid button")]
      .find((b) => b.getAttribute("data-emoji") === e)!;
    await userEvent.click(await within(view).findByText("Aziz", { selector: ".sd-conv-name" }));
    const box = await waitFor(() => {
      const found = view.querySelector<HTMLTextAreaElement>("#sd-compose");
      if (!found) throw new Error("no answer box yet");
      return found;
    });
    await userEvent.type(box, "Rahmat!");
    box.setSelectionRange(6, 6);                                                        // before the "!"
    await userEvent.click(view.querySelector("#sd-emoji")!);
    expect(view.querySelector(".sd-emoji-pop")).not.toBeNull();
    await userEvent.click(view.querySelector('[data-group="hands"]')!);
    await userEvent.click(emoji("🙏"));
    await waitFor(() => expect(box.value).toBe("Rahmat🙏!"));
    await userEvent.type(view.querySelector<HTMLInputElement>(".sd-emoji-q")!, "yetkaz");
    expect([...view.querySelectorAll(".sd-emoji-grid [data-emoji]")].map((b) => b.getAttribute("data-emoji"))).toEqual(["🚚"]);
    await userEvent.click(emoji("🚚"));
    await waitFor(() => expect(box.value).toBe("Rahmat🙏🚚!"));                         // the picker stays open for the next
    expect(JSON.parse(localStorage.getItem("agentco-seller-emoji")!)).toEqual(["🚚", "🙏"]);
    await userEvent.keyboard("{Escape}");
    expect(view.querySelector(".sd-emoji-pop")).toBeNull();
  });

  it("shows each account's conversations apart, picked in a list that names every account", async () => {
    await renderMonitor("#marketing-messages", ROUTES);
    const view = page();
    await within(view).findByText("Aziz", { selector: ".sd-conv-name" });
    const pick = view.querySelector<HTMLSelectElement>("#sd-account")!;
    expect([...pick.options].map((o) => o.textContent)).toEqual(["All accounts (2)", "Telegram · @demo_seller_bot (1)",
      "Instagram · @alfa_official (Alfa) (1)", "Instagram · @beta_uz (Beta) (0)"]);
    const ids = () => [...view.querySelectorAll("#sd-list .sd-conv")].map((c) => c.getAttribute("data-id"));
    expect(ids()).toEqual(["5", "6"]);
    await userEvent.selectOptions(pick, "ig:Alfa");
    expect(ids()).toEqual(["6"]);
    expect(view.querySelector('[data-f="all"] .c')!.textContent).toBe("1");               // the filters count that account
    await userEvent.selectOptions(pick, "tg");
    expect(ids()).toEqual(["5"]);
    await userEvent.selectOptions(pick, "ig:Beta");
    expect(view.querySelector("#sd-list")!.textContent).toContain("No conversation in this filter.");
    expect(localStorage.getItem("agentco-seller-account")).toBe("ig:Beta");             // remembered by this browser
  });

  it("pictures sent at once are one album; a press opens them large, ← → go through them, × closes", async () => {
    const pic = (id: number, at: number, text = "[rasm]") => ({ id, dir: "in" as const, author: "customer" as const, kind: "dm" as const,
      text, staff: null, error: null, at, media: [{ kind: "photo", name: "" }] });
    const album = { ...CONV, total: 5, messages: [CONV.messages[0], pic(11, NOW - 100_000, "[rasm: «Qizil harflar»]"),
      pic(12, NOW - 95_000), pic(13, NOW - 90_000, "[rasm: «Yorug'lik qutisi»]"), { ...CONV.messages[1], id: 14, at: NOW - 80_000 },
      pic(15, NOW - 10_000)] };
    await renderMonitor("#marketing-messages", { ...ROUTES, "GET /api/seller/conversations/5": { body: album } });
    const view = page();
    await userEvent.click(await within(view).findByText("Aziz", { selector: ".sd-conv-name" }));
    await within(view).findByText("Fasad paneli bormi?");
    const grid = view.querySelectorAll<HTMLImageElement>(".sd-album img");
    expect(grid).toHaveLength(3);                                                      // three lines, one album
    expect(view.querySelectorAll(".sd-album-msg")).toHaveLength(1);
    expect([...view.querySelectorAll(".sd-album-msg .sd-note div")].map((d) => d.textContent))
      .toEqual(["1. Qizil harflar", "2. Yorug'lik qutisi"]);                            // what was seen, under one Details
    await userEvent.click(grid[1]);
    const box = await within(document.body).findByRole("dialog");
    const count = () => box.querySelector("#sd-lb-count")!.textContent;
    const shown = () => box.querySelector<HTMLImageElement>(".sd-lightbox")!.getAttribute("src");
    expect(count()).toBe("2 / 4");                                                     // every picture of the conversation
    expect(shown()).toBe("/api/seller/media/12/0");
    await userEvent.keyboard("{ArrowRight}");
    expect([count(), shown()]).toEqual(["3 / 4", "/api/seller/media/13/0"]);
    await userEvent.click(box.querySelector("#sd-lb-next")!);
    expect(shown()).toBe("/api/seller/media/15/0");                                    // the later one, alone, too
    expect(box.querySelector<HTMLButtonElement>("#sd-lb-next")!.disabled).toBe(true);
    await userEvent.click(box.querySelector("#sd-lb-prev")!);
    await userEvent.keyboard("{ArrowLeft}{ArrowLeft}{ArrowLeft}");
    expect(count()).toBe("1 / 4");
    await userEvent.click(box.querySelector("#sd-lb-close")!);
    await waitFor(() => expect(document.querySelector("#sd-lightbox")).toBeNull());
  });

  it("a picture chosen or pasted waits above the box, can be taken away, and goes before the words", async () => {
    const { calls } = await renderMonitor("#marketing-messages", { ...ROUTES,
      "POST /api/seller/conversations/5/picture": { body: { ok: true, paused_until: NOW + 1_800_000 } } });
    const view = page();
    await userEvent.click(await within(view).findByText("Aziz", { selector: ".sd-conv-name" }));
    await within(view).findByText("Fasad paneli bormi?");
    const png = (name: string) => new File([new Uint8Array([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 1, 2, 3])], name, { type: "image/png" });
    await userEvent.upload(view.querySelector<HTMLInputElement>("#sd-attach-file")!, png("chosen.png"));
    await waitFor(() => expect(view.querySelectorAll("#sd-pics img")).toHaveLength(1));
    expect(view.querySelector<HTMLImageElement>("#sd-pics img")!.src).toMatch(/^data:image\/png;base64,/);   // CSP: data:
    expect(view.querySelector<HTMLButtonElement>("#sd-send")!.disabled).toBe(false);   // a picture alone may be sent
    await userEvent.click(view.querySelector("#sd-pics .sd-pic-x")!);
    expect(view.querySelector("#sd-pics")).toBeNull();                                  // taken away before it went
    const box = view.querySelector<HTMLTextAreaElement>("#sd-compose")!;
    fireEvent.paste(box, { clipboardData: { files: [png("pasted.png")], types: ["Files"] } });   // Ctrl+V
    await waitFor(() => expect(view.querySelectorAll("#sd-pics img")).toHaveLength(1));
    expect(box.value).toBe("");                                                         // no file name typed in
    await userEvent.type(box, "Mana shu{Enter}");
    await waitFor(() => expect(calls.some((c) => c.path === "/api/seller/conversations/5/send")).toBe(true));
    const sent = calls.filter((c) => c.method === "POST" && c.path.startsWith("/api/seller/conversations/5/"));
    expect(sent.map((c) => c.path.split("/").pop())).toEqual(["picture", "send"]);     // the picture first, then the words
    expect(sent[0].body).toEqual({ file: "pasted.png", size: 11 });
    expect(sent[1].body).toEqual({ text: "Mana shu" });
    await waitFor(() => expect(view.querySelector("#sd-pics")).toBeNull());
  });

  it("staff answers, takes the customer, marks the stage and moves the lead", async () => {
    const { calls } = await renderMonitor("#marketing-messages", ROUTES);
    const view = page();
    await userEvent.click(await within(view).findByText("Aziz", { selector: ".sd-conv-name" }));
    await within(view).findByText("Fasad paneli bormi?");
    await userEvent.type(view.querySelector("#sd-compose")!, "120 000 so'm{Enter}");
    await waitFor(() => expect(calls.find((c) => c.path === "/api/seller/conversations/5/send")?.body).toEqual({ text: "120 000 so'm" }));
    await userEvent.click(view.querySelector("#sd-take")!);
    await waitFor(() => expect(calls.some((c) => c.path === "/api/seller/conversations/5/take")).toBe(true));
    await userEvent.click(view.querySelector('[data-stage="offer"]')!);
    await waitFor(() => expect(calls.find((c) => c.path === "/api/seller/conversations/5/stage")?.body).toEqual({ stage: "offer" }));
    await userEvent.selectOptions(view.querySelector('#sd-card select[data-order="9"]')!, "done");
    await waitFor(() => expect(calls.find((c) => c.path === "/api/seller/orders/9/status")?.body).toEqual({ status: "done" }));
  });

  it("lists the ads' leads with a column a question of the form, every status; a cell is copied", async () => {
    window.localStorage.removeItem("agentco-seller-leads-sheet");
    const formLead = { id: 21, kind: "lead" as const, summary: "Qayerdansiz: Toshkent\nBoshqa telefon: +998935554433", status: "new" as const,
      name: "Dilnoza", phone: "+998901112233", delivery: "", address: "", items: [], at: NOW - 600_000, customer_id: 40,
      channel: "form" as const, brand: "Vega Lab", customer: "Dilnoza", source: "form:Forma 1 · Kuz · Video 1 · #120200000000000001", handled_by: null, handled_at: null,
      link: "https://www.instagram.com/p/AbC1/" };
    const chatLead = { ...formLead, link: "", id: 22, summary: "Aurora pudra", name: "Malika", phone: "+998905556677", channel: "amo" as const,
      brand: "Aurora", customer: "Malika", source: "amo:instagram_business", address: "Toshkent" };
    const adChat = { ...chatLead, id: 23, summary: "", name: "", phone: "", brand: "Vega Lab", customer: "Kamola",    // a Direct ad's
      source: "ad:120200000000000002 · VL DM REELS · VL DM REELS || 16.11.2026", address: "", link: "https://www.instagram.com/p/XyZ9/" };  // person: a lead from the first line
    const copied: string[] = [];
    Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText: async (t: string) => { copied.push(t); } } });
    const { calls } = await renderMonitor("#marketing-messages", { ...ROUTES,
      "GET /api/seller/overview": { body: { ...OVERVIEW, kinds: ["lead"] } },               // the company never had an order
      "GET /api/seller/orders": { body: { ...ORDERS, kind: "lead", counts: { lead: 2 }, items: [formLead, adChat],
        by_status: { new: 1, in_progress: 2, done: 3 } } } });
    const view = page();
    await within(view).findByText("Aziz", { selector: ".sd-conv-name" });
    const tabs = [...view.querySelectorAll(".sd-tabs button")].map((b) => b.textContent);
    expect(tabs).toEqual(["Conversations1", "Leads1"]);                 // Orders is Leads there; no Status, no Demand
    await userEvent.click(view.querySelector("#sd-tab-orders")!);
    await within(view).findByText("Toshkent");
    expect(view.querySelector("#sd-orders .sd-subtabs")).toBeNull();                   // no handoffs' list beside the leads
    expect(view.querySelector("#sd-orders .seg")).toBeNull();                          // no tab per status: every status
    expect(calls.some((c) => c.url.includes("kind=lead&status=all"))).toBe(true);
    expect(view.querySelector("#sd-orders .sd-sheets")).toBeNull();                    // leads of one kind: one list, no sheets
    expect(view.querySelector("#sd-orders .toolbar .note")).toBeNull();                // and no help line above the leads
    const heads = () => [...view.querySelectorAll("#sd-orders-table th")].map((h) => h.textContent);
    expect(heads()).toEqual(["No.", "Date", "Customer", "Phone", "Brand", "Form", "Campaign", "Ad", "Qayerdansiz", "Boshqa telefon",
      "Status"]);                                                                       // a column a question of the form
    const cells = [...view.querySelectorAll("#sd-orders-table tbody td")].map((td) => td.textContent);
    expect(cells).toEqual(expect.arrayContaining(["21", "Dilnoza", "+998 90 111 22 33", "Vega Lab", "Forma 1", "Kuz", "#120200000000000001",
      "Toshkent", "+998935554433"]));
    expect(cells).toEqual(expect.arrayContaining(["23", "Kamola", "amoCRM", "VL DM REELS || 16.11.2026", "#120200000000000002"]));
    const links = [...view.querySelectorAll<HTMLAnchorElement>("#sd-orders-table a.sd-cell-link")];     // each opens its ad
    expect(links.map((a) => [a.textContent, a.getAttribute("href")])).toEqual(expect.arrayContaining([
      ["#120200000000000002", "https://www.instagram.com/p/XyZ9/"], ["#120200000000000001", "https://www.instagram.com/p/AbC1/"]]));
    expect(links.map((a) => a.title)).toEqual(expect.arrayContaining(["Video 1 — Open the ad", "VL DM REELS — Open the ad"]));
    expect(view.querySelectorAll("#sd-orders-table .sd-cell-chat")).toHaveLength(1);   // a form has no chat (the phone is the
                                                                                        // way); the ad's person has theirs
    const phone = [...view.querySelectorAll<HTMLElement>("#sd-orders-table tbody td")].find((td) => td.textContent === "+998 90 111 22 33")!;
    await userEvent.click(phone);
    await waitFor(() => expect(copied).toEqual(["+998 90 111 22 33"]));                // a press copies the cell, as Ctrl+C
    expect(phone.classList.contains("lt-picked")).toBe(true);                          // and frames it, as Excel's picked cell
    expect(view.querySelectorAll("#sd-orders-table td.lt-picked")).toHaveLength(1);
    const ad = links.find((a) => a.textContent === "#120200000000000001")!;                  // the ad opens a press away
    expect([ad.textContent, ad.getAttribute("href"), ad.target, ad.rel]).toEqual(
      ["#120200000000000001", "https://www.instagram.com/p/AbC1/", "_blank", "noopener noreferrer"]);
    ad.addEventListener("click", (e) => e.preventDefault());
    await userEvent.click(ad);
    expect(copied).toEqual(["+998 90 111 22 33"]);                                      // opening it copies nothing
  });

  it("names who is told of new leads, and the manager changes it and sends a test", async () => {
    const none = { set: false, chat: "", label: "", by: null, at: null, bot: "coo_demo_bot" };
    const chosen = { ...none, set: true, chat: "7708456933", label: "@aziz_t", by: "Begzod", at: NOW };
    let refuse = true;
    const { calls } = await renderMonitor("#marketing-messages", { ...ROUTES,
      "GET /api/seller/overview": { body: { ...OVERVIEW, kinds: ["lead"] } },
      "GET /api/seller/orders": { body: { ...ORDERS, kind: "lead", counts: { lead: 0 }, items: [] } },
      "GET /api/seller/lead-notify": { body: none },
      "POST /api/seller/lead-notify/set": () => (refuse
        ? { status: 400, body: { error: "unknown", code: "notify_unknown" } }
        : { body: { ok: true, notify: chosen, reached: false } }),
      "POST /api/seller/lead-notify/test": { body: { ok: true } } });
    const view = page();
    await within(view).findByText("Aziz", { selector: ".sd-conv-name" });
    await userEvent.click(view.querySelector("#sd-tab-orders")!);
    const bar = await within(view).findByText("the owner");
    expect(bar.closest("#sd-lead-notify")!.textContent).toContain("by @coo_demo_bot");
    expect(view.querySelector("#sd-notify-test")).toBeNull();                         // nothing to test yet
    await userEvent.click(view.querySelector("#sd-notify-change")!);
    const box = await within(document.body).findByRole("dialog");
    expect(box.textContent).toContain("must first open @coo_demo_bot and press Start");
    await userEvent.type(box.querySelector("#sd-notify-who")!, "@aziz_t");
    await userEvent.click(within(box).getByText("Save"));
    await within(box).findByText(/has not written to the company's bots yet/);           // refused: said in the dialog
    refuse = false;
    await userEvent.click(within(box).getByText("Save"));
    await waitFor(() => expect(view.querySelector("#sd-notify-who-shown")!.textContent).toBe("@aziz_t"));
    expect(document.getElementById("toast")!.textContent).toContain("open @coo_demo_bot from that account and press Start");
    expect(calls.filter((c) => c.path === "/api/seller/lead-notify/set").map((c) => c.body)).toEqual([{ who: "@aziz_t" }, { who: "@aziz_t" }]);
    await userEvent.click(view.querySelector("#sd-notify-test")!);
    await waitFor(() => expect(calls.some((c) => c.path === "/api/seller/lead-notify/test")).toBe(true));
  });

  const CHAT_LEAD = { id: 31, kind: "lead" as const, summary: "Vyveska 3 metr", status: "new" as const, name: "Malika",
    phone: "+998905556677", delivery: "", address: "Toshkent", items: [], at: NOW - 600_000, customer_id: 41,
    channel: "tg" as const, brand: "", customer: "Malika", source: "organic", handled_by: null, handled_at: null, link: "",
    username: "malika_t", asked: "Narxi qancha?", amount: 1500000 };

  it("lists a chat's leads in one list, with a chat lead's own columns and no sheets", async () => {
    await renderMonitor("#marketing-messages", { ...ROUTES,
      "GET /api/seller/overview": { body: { ...OVERVIEW, kinds: ["lead"] } },
      "GET /api/seller/orders": { body: { ...ORDERS, kind: "lead", counts: { lead: 1 }, items: [CHAT_LEAD], by_status: { new: 1 } } } });
    const view = page();
    await within(view).findByText("Aziz", { selector: ".sd-conv-name" });
    await userEvent.click(view.querySelector("#sd-tab-orders")!);
    await within(view).findByText("Vyveska 3 metr");
    const body = view.querySelector("#sd-orders-table tbody")!.textContent;
    expect(body).toContain("Malika");                                                   // the chat's lead is listed
    expect(body).toContain("@malika_t");                                                // with a chat lead's own columns
    expect(body).toContain("1 500 000");
    expect(view.querySelector("#sd-orders .sd-sheets")).toBeNull();                    // one kind: one list (2026-11-21)
    expect(view.querySelector("#sd-orders .toolbar .note")).toBeNull();
  });

  it("lists every lead: from ads and from chats both, a sheet each, Ads first, the one picked kept", async () => {
    window.localStorage.removeItem("agentco-seller-leads-sheet");
    const adLead = { ...CHAT_LEAD, id: 32, name: "Kamola", customer: "Kamola", channel: "form" as const, summary: "Qayerdansiz: Samarqand",
      source: "form:Forma 1 · Kuz · Video 1 · #120200000000000001", username: "", asked: "", amount: null };
    await renderMonitor("#marketing-messages", { ...ROUTES,
      "GET /api/seller/overview": { body: { ...OVERVIEW, kinds: ["lead"] } },
      "GET /api/seller/orders": { body: { ...ORDERS, kind: "lead", counts: { lead: 2 }, items: [CHAT_LEAD, adLead],
        by_status: { new: 2 } } } });
    const view = page();
    await within(view).findByText("Aziz", { selector: ".sd-conv-name" });
    await userEvent.click(view.querySelector("#sd-tab-orders")!);
    await within(view).findByText("Samarqand");
    const sheets = () => [...view.querySelectorAll<HTMLButtonElement>("#sd-orders .sd-sheets button")];
    expect(sheets().map((b) => b.textContent)).toEqual(["Ads1", "Chats1"]);            // each with how many
    expect(sheets()[0].getAttribute("aria-selected")).toBe("true");
    const body = () => view.querySelector("#sd-orders-table tbody")!.textContent;
    const heads = () => [...view.querySelectorAll("#sd-orders-table th")].map((h) => h.textContent);
    expect(body()).toContain("Kamola");                                                 // the form's lead, a column a question
    expect(body()).not.toContain("Malika");
    expect(heads()).toEqual(expect.arrayContaining(["Form", "Campaign", "Ad", "Qayerdansiz"]));
    await userEvent.click(sheets()[1]);                                                 // the chats' sheet
    await waitFor(() => expect(body()).toContain("Malika"));
    expect(body()).toContain("@malika_t");                                              // with a chat lead's own columns
    expect(body()).not.toContain("Kamola");
    expect(heads()).not.toContain("Qayerdansiz");
    expect(sheets()[1].getAttribute("aria-selected")).toBe("true");
    expect(window.localStorage.getItem("agentco-seller-leads-sheet")).toBe("chats");   // kept for the next visit
    window.localStorage.removeItem("agentco-seller-leads-sheet");
  });

  it("shows the leads one brand at a time, as the conversations by account", async () => {
    window.localStorage.removeItem("agentco-seller-orders-brand");
    const { calls } = await renderMonitor("#marketing-messages", { ...ROUTES,
      "GET /api/seller/orders": { body: { ...ORDERS, brand: "", brands: [{ brand: "Aurora", n: 2 }, { brand: "Vega Lab", n: 1 },
        { brand: "-", n: 1 }] } } });
    const view = page();
    await within(view).findByText("Aziz", { selector: ".sd-conv-name" });
    await userEvent.click(view.querySelector("#sd-tab-orders")!);
    const pick = await waitFor(() => { const el = view.querySelector<HTMLSelectElement>("#sd-orders-brand"); expect(el).not.toBeNull(); return el!; });
    expect([...pick.options].map((o) => o.textContent)).toEqual(["All brands (4)", "Aurora (2)", "Vega Lab (1)", "No brand (1)"]);
    await userEvent.selectOptions(pick, "Aurora");
    await waitFor(() => expect(calls.some((c) => c.url.includes("brand=Aurora"))).toBe(true));
    expect(window.localStorage.getItem("agentco-seller-orders-brand")).toBe("Aurora");   // kept for the next visit
    window.localStorage.removeItem("agentco-seller-orders-brand");
  });

  it("has no Status tab: a remembered one opens the conversations", async () => {
    window.localStorage.setItem("agentco-seller-tab", "status");
    await renderMonitor("#marketing-messages", ROUTES);
    const view = page();
    await within(view).findByText("Aziz", { selector: ".sd-conv-name" });
    expect(within(view).queryByRole("tab", { name: "Status" })).toBeNull();
    expect(view.querySelector("#sd-status")).toBeNull();
    expect(view.querySelector("#sd-tab-chats")!.getAttribute("aria-selected")).toBe("true");
    window.localStorage.removeItem("agentco-seller-tab");
  });

  it("reads only, without seller.answer and seller.manage", async () => {
    const reader = { ...OWNER, id: 3, roles: ["viewer"], permissions: ["monitor.view", "seller.view"] };
    await renderMonitor("#marketing-messages", ROUTES, reader);
    const view = page();
    await userEvent.click(await within(view).findByText("Aziz", { selector: ".sd-conv-name" }));
    await within(view).findByText("Fasad paneli bormi?");
    expect(view.querySelector("#sd-compose")).toBeNull();
    expect(view.querySelector("#sd-take")).toBeNull();
    expect(view.textContent).toContain("answering needs the seller.answer permission");
  });

  it("is not in the menu, and does not open, without seller.view", async () => {
    await renderMonitor("#marketing-messages", ROUTES, VIEWER);
    expect(document.getElementById("view-marketing-messages")?.hidden ?? true).toBe(true);
  });
});

describe("channels and testing", () => {
  const OFF = { on: false, from: "env" as const, by: null, at: null, testers: [], env_testers: 1 };
  const ON = { ...OFF, on: true, from: "page" as const, by: "Test Owner", at: NOW };
  const WITH = { ...ON, testers: [{ id: 3, scope: "telegram" as const, who: "@begzodasidev", by: "Test Owner", at: NOW }] };
  const TEST_ROUTES = {
    ...ROUTES,
    "GET /api/seller/overview": { body: { ...OVERVIEW, testing: OFF } },
    "POST /api/seller/testing": { body: { ok: true, testing: ON, ai: { tg: { off: true, by: "Test Owner", at: NOW },
      ig: { off: true, by: "Test Owner", at: NOW }, amo: { off: true, by: null, at: null }, tga: { off: true, by: null, at: null } } } },
    "POST /api/seller/testers": { body: { ok: true, added: true, id: 3, testing: WITH } },
    "POST /api/seller/testers/3/remove": { body: { ok: true, scope: "telegram", testing: ON } },
    "POST /api/seller/reply-delay": { body: { ok: true, testing: { ...OFF, wait: { seconds: 20, from: "page" } } } },
  };

  it("switches each channel and test mode, and adds testers by channel, an id or a @username", async () => {
    const { calls } = await renderMonitor("#marketing-messages", TEST_ROUTES);
    const view = page();
    await within(view).findByText("Aziz", { selector: ".sd-conv-name" });
    await userEvent.click(view.querySelector("#sd-panel-open")!);
    const panel = await waitFor(() => document.getElementById("sd-panel")!);
    expect([...panel.querySelectorAll(".sd-panel-rows .sd-panel-row")].map((r) => r.getAttribute("data-channel"))).toEqual(["tg", "ig"]);
    expect(panel.querySelector(".sd-tester-add")).toBeNull();                  // test mode off: nothing to add yet
    await userEvent.selectOptions(panel.querySelector<HTMLSelectElement>("#sd-wait")!, "20");   // the wait before answering
    await waitFor(() => expect(calls.find((c) => c.path === "/api/seller/reply-delay")?.body).toEqual({ seconds: 20 }));
    await userEvent.click(within(panel).getByRole("switch", { name: "Test mode" }));
    await waitFor(() => expect(calls.find((c) => c.path === "/api/seller/testing")?.body).toEqual({ on: true }));
    const tg = panel.querySelector<HTMLButtonElement>('.sd-panel-row[data-channel="tg"] [role="switch"]')!;
    await waitFor(() => expect(tg.disabled).toBe(true));                         // testing: the channels locked, off
    expect(tg.getAttribute("aria-checked")).toBe("false");
    expect(panel.querySelector("#sd-panel-locked")!.textContent).toContain("Switch test mode off");
    await userEvent.click(within(panel).getByRole("tab", { name: /Telegram/ }));
    await userEvent.type(within(panel).getByPlaceholderText("Telegram id or @username"), "@begzodasidev");
    await userEvent.click(within(panel).getByRole("button", { name: /Add/ }));
    await waitFor(() => expect(calls.find((c) => c.path === "/api/seller/testers")?.body)
      .toEqual({ scope: "telegram", who: "@begzodasidev" }));
    await waitFor(() => expect(panel.querySelector(".sd-testers")!.textContent).toContain("@begzodasidev"));
    expect(panel.textContent).toContain("+ 1 from the server's settings");
    await userEvent.click(within(panel).getByRole("button", { name: "Remove @begzodasidev" }));
    await waitFor(() => expect(calls.some((c) => c.path === "/api/seller/testers/3/remove")).toBe(true));
  });
});
