import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { Me } from "../../../lib/api";
import { FakeEventSource } from "../../../test/eventsource";
import { OWNER, renderMonitor, VIEWER } from "../../../test/monitor";
import type { Call, Routes } from "../../../test/server";
import { DETAIL, EMPTY, PAGE } from "./fixtures";
import type { BusinessPage, ProviderStatus } from "./types";

const home = () => document.getElementById("home-page")!;
const card = (id: string) => home().querySelector(`[data-card="${id}"]`) as HTMLElement;
const posts = (calls: Call[], path: string) => calls.filter((c) => c.method === "POST" && c.path === path);
const nav = () => within(document.getElementById("nav")!);
const OWNER_ONLY: Me = { ...VIEWER, id: 7, username: "boss", permissions: ["business.view"] };

async function open(routes: Routes = {}, body: BusinessPage = PAGE, me: Me = OWNER, hash = "#home") {
  const found = await renderMonitor(hash, { "GET /api/business": { body }, ...routes }, me);
  await waitFor(() => expect(home().querySelector(".hm-card, .empty")).not.toBeNull());
  return found;
}

describe("the owner's business page", () => {
  it("shows three big numbers, what needs attention and the second row, in the page's language", async () => {
    const { calls } = await open();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Business");
    expect(calls.filter((c) => c.path === "/api/business").at(-1)!.url).toBe("/api/business?lang=en");
    const sales = card("pos.sales_today");
    expect(sales.querySelector(".hm-main")).toHaveTextContent("18 450 000 so'm");
    expect(sales.querySelector(".hm-others")).toHaveTextContent("+ $1 240");
    expect(sales.querySelector(".hm-compare")).toHaveTextContent("▲ 12.5% vs the same time last week");
    expect(sales.querySelector(".hm-compare .good")).not.toBeNull();
    expect(card("bank.cash").querySelector(".hm-compare")).toHaveTextContent("not enough history yet");
    expect(card("bank.cash").querySelector(".hm-stale")).toHaveTextContent(/not updated since (\d+ \w+ )?11:00/);   // the date too on another day
    expect(home().querySelector("#hm-attention")).toHaveTextContent("Late today");
    expect(home().querySelector("#hm-second")).toHaveTextContent("$12.50");
  });

  it("hides the attention list when nothing is wrong", async () => {
    await open({}, { ...PAGE, attention: [] });
    expect(home().querySelector("#hm-attention")).toBeNull();
  });

  it("a tap opens what is behind the number: the breakdown, the day, the source", async () => {
    await open({ "GET /api/business/block": { body: DETAIL } });
    await userEvent.click(card("pos.sales_today"));
    const dialog = await screen.findByRole("dialog");
    await waitFor(() => expect(within(dialog).getByText("Chilonzor")).toBeInTheDocument());
    expect(within(dialog).getByText("11 000 000 so'm")).toBeInTheDocument();
    expect(dialog).toHaveTextContent("BILLZ");
    expect(dialog.querySelector("svg.hm-chart")).not.toBeNull();
  });

  it("customizing hides a block and saves this account's layout with the CSRF value", async () => {
    const after = { ...PAGE, second: [] };
    const { calls } = await open({ "POST /api/business/layout": { body: after } });
    await userEvent.click(within(home()).getByRole("button", { name: "Customize" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByRole("checkbox", { name: "Sales today" })).toBeChecked();      // on the page now
    await userEvent.click(within(dialog).getByRole("checkbox", { name: "Ad spend today" }));
    await userEvent.click(within(dialog).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(posts(calls, "/api/business/layout")).toHaveLength(1));
    const sent = posts(calls, "/api/business/layout")[0];
    expect(sent.headers["x-csrf-token"]).toBe("csrf-1");
    const blocks = (sent.body as { blocks: { id: string; hidden: boolean; added?: boolean }[] }).blocks;
    expect(blocks.find((b) => b.id === "ads.spend_today")).toEqual({ id: "ads.spend_today", hidden: true, added: false });
    expect(blocks.find((b) => b.id === "crm.won_today")).toEqual({ id: "crm.won_today", hidden: false, added: false });
    await waitFor(() => expect(home().querySelector("#hm-second")).toBeNull());
  });

  it("customizing can add a block that is not on the page to More", async () => {
    const { calls } = await open({ "POST /api/business/layout": { body: PAGE } });
    await userEvent.click(within(home()).getByRole("button", { name: "Customize" }));
    const dialog = await screen.findByRole("dialog");
    const add = within(dialog.querySelector("#hm-addable") as HTMLElement).getByRole("checkbox", { name: "Deals won today" });
    expect(add).not.toBeChecked();
    await userEvent.click(add);
    await userEvent.click(within(dialog).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(posts(calls, "/api/business/layout")).toHaveLength(1));
    const blocks = (posts(calls, "/api/business/layout")[0].body as { blocks: { id: string; added?: boolean }[] }).blocks;
    expect(blocks.find((b) => b.id === "crm.won_today")?.added).toBe(true);
  });

  it("says which systems are not answering yet, and when each number was read", async () => {
    await open({}, { ...PAGE, waiting: [{ id: "pos.sales_today", name: "Sales today" }] });
    expect(home().querySelector(".hm-waiting")).toHaveTextContent("Not answering yet: Sales today");
    expect(card("attendance.at_work").querySelector(".hm-at")).toHaveTextContent("14:05");
  });

  it("a new reading makes the page load again, by itself", async () => {
    const { calls } = await open();
    const before = calls.filter((c) => c.path === "/api/business").length;
    const pulse = FakeEventSource.opened.find((e) => e.url.includes("/api/business/stream") && !e.closed)!;
    expect(pulse).toBeDefined();
    pulse.send({ type: "pulse" });
    await waitFor(() => expect(calls.filter((c) => c.path === "/api/business").length).toBe(before + 1));
  });

  it("with nothing connected it says so and links to Connections", async () => {
    await open({}, EMPTY);
    expect(home().querySelector(".empty")).toHaveTextContent("Connect your systems to see your business here.");
    expect(within(home()).getByRole("link", { name: "Open Connections" })).toHaveAttribute("href", "#connections");
  });

  it("is home for those who may see it; the conversations stay one level down", async () => {
    await open({}, PAGE, OWNER, "#home");             // City Pharm opens on its own home (#bosh); the business page is in Manage
    expect(home()).toBeVisible();
    expect(nav().getByRole("link", { name: /Home/ })).toHaveAttribute("href", "#bosh");
    expect(nav().getByRole("link", { name: /Conversations/ })).toHaveAttribute("href", "#live");
  });

  it("an owner who sees only the business page gets no conversations, people or costs", async () => {
    const { calls } = await open({}, PAGE, OWNER_ONLY, "#home");
    expect(home()).toBeVisible();
    expect(nav().getByRole("link", { name: /Home/ })).toHaveAttribute("href", "#bosh");   // #live is not theirs
    expect(nav().queryByRole("link", { name: /Conversations/ })).toBeNull();
    expect(calls.some((c) => c.path === "/api/monitor/stats" || c.path === "/api/monitor/feed")).toBe(false);
  });
});

describe("the heart: is Claude connected", () => {
  const UP: ProviderStatus = { connected: true, provider: "subscription", since: null };
  const DOWN: ProviderStatus = { connected: false, provider: "subscription", since: "2026-11-24T08:00:00+05:00" };
  const heart = () => document.getElementById("hm-heart")!;
  const place = (el: Element | null) => Array.from(home().children).indexOf(el as Element);
  const shown = () => waitFor(() => expect(document.getElementById("hm-heart")).not.toBeNull());

  it("sits in the middle of the page when connected: the AI staff are working", async () => {
    await open({ "GET /api/business/provider": { body: UP } });
    await shown();
    expect(heart()).toHaveClass("hb", "on");
    expect(heart()).toHaveTextContent("Claude is connected");
    expect(heart()).toHaveTextContent("Your AI staff are working.");
    expect(place(heart())).toBeGreaterThan(place(home().querySelector(".hm-top")));          // after the big numbers
    expect(within(heart()).queryByRole("button", { name: "Connect Claude" })).toBeNull();
  });

  it("goes to the top, unplugged, when Claude is not connected, with Connect Claude for who may change keys", async () => {
    await open({ "GET /api/business/provider": { body: DOWN } });
    await shown();
    expect(heart()).toHaveClass("hb", "off");
    expect(heart()).toHaveTextContent("Claude is not connected");
    expect(place(heart())).toBeLessThan(place(home().querySelector(".hm-top")));             // above everything
    expect(heart().querySelector(".hb-spark")).not.toBeNull();
    expect(within(heart()).getByRole("button", { name: "Connect Claude" })).toBeInTheDocument();
    expect(within(heart()).getByRole("button", { name: "Check again" })).toBeInTheDocument();
  });

  it("tells someone who may not change keys to ask the owner", async () => {
    await open({ "GET /api/business/provider": { body: DOWN } }, PAGE, OWNER_ONLY);
    await shown();
    expect(heart()).toHaveTextContent("Ask the owner to connect Claude.");
    expect(within(heart()).queryByRole("button")).toBeNull();
  });

  it("shows the usage limit: plugged in but resting, when it comes back, and an API key to keep going", async () => {
    const LIMIT: ProviderStatus = { ...DOWN, needs: "limit", code: "cc.limit", resets: null, resets_text: "3pm (Asia/Tashkent)" };
    await open({ "GET /api/business/provider": { body: LIMIT } });
    await shown();
    expect(heart()).toHaveClass("hb", "off", "limit");
    expect(heart()).toHaveTextContent("Claude's usage limit is reached");
    expect(heart()).toHaveTextContent("Back at 3pm (Asia/Tashkent).");
    expect(heart().querySelector(".hb-spark")).toBeNull();                                  // not unplugged: resting
    expect(place(heart())).toBeLessThan(place(home().querySelector(".hm-top")));
    await userEvent.click(within(heart()).getByRole("button", { name: "Connect an API key" }));
    expect(screen.getByRole("tab", { name: "API key" })).toHaveAttribute("aria-selected", "true");
  });

  it("connects an API key: sent once, never shown again", async () => {
    const { calls } = await open({ "GET /api/business/provider": { body: DOWN },
      "POST /api/business/provider/key": { body: { ...UP, provider: "api" } } });
    await shown();
    await userEvent.click(within(heart()).getByRole("button", { name: "Connect Claude" }));
    await userEvent.click(screen.getByRole("tab", { name: "API key" }));
    await userEvent.type(screen.getByLabelText("API key"), "sk-ant-test");
    await userEvent.click(screen.getByRole("button", { name: "Connect" }));
    await waitFor(() => expect(heart()).toHaveClass("on"));
    expect(posts(calls, "/api/business/provider/key").map((c) => c.body)).toEqual([{ key: "sk-ant-test" }]);
    expect(document.body.textContent).not.toContain("sk-ant-test");
    expect(heart()).toHaveTextContent("API key");
  });

  it("signs the subscription in: start, open Claude's own page, paste its code", async () => {
    const url = "https://claude.com/cai/oauth/authorize?state=x";
    const { calls } = await open({ "GET /api/business/provider": { body: DOWN },
      "POST /api/business/provider/login": { body: { url } },
      "POST /api/business/provider/login/code": { body: UP } });
    await shown();
    await userEvent.click(within(heart()).getByRole("button", { name: "Connect Claude" }));
    await userEvent.click(screen.getByRole("button", { name: "Start signing in" }));
    const link = await screen.findByRole("link", { name: "Open Claude's sign-in page" });
    expect(link).toHaveAttribute("href", url);
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
    await userEvent.type(screen.getByLabelText("Code from the sign-in page"), "abc-123");
    await userEvent.click(screen.getByRole("button", { name: "Connect" }));
    await waitFor(() => expect(heart()).toHaveClass("on"));
    expect(posts(calls, "/api/business/provider/login/code").map((c) => c.body)).toEqual([{ code: "abc-123" }]);
  });

  it("connects a setup token: sent once, never shown again, and says how it is connected", async () => {
    const { calls } = await open({ "GET /api/business/provider": { body: DOWN },
      "POST /api/business/provider/token": { body: { ...UP, via: "token" } } });
    await shown();
    await userEvent.click(within(heart()).getByRole("button", { name: "Connect Claude" }));
    await userEvent.click(screen.getByRole("tab", { name: "Setup token" }));
    expect(screen.getByText(/claude setup-token/)).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Setup token"), "sk-ant-oat01-test");
    await userEvent.click(screen.getByRole("button", { name: "Connect" }));
    await waitFor(() => expect(heart()).toHaveClass("on"));
    expect(posts(calls, "/api/business/provider/token").map((c) => c.body)).toEqual([{ token: "sk-ant-oat01-test" }]);
    expect(document.body.textContent).not.toContain("sk-ant-oat01-test");
    expect(heart()).toHaveTextContent("Claude subscription · setup token");
  });

  it("disconnects after asking, so another account can be connected", async () => {
    const { calls } = await open({ "GET /api/business/provider": { body: { ...UP, via: "token" } },
      "POST /api/business/provider/disconnect": { body: { ...DOWN, via: "token" } } });
    await shown();
    await userEvent.click(within(heart()).getByRole("button", { name: "Disconnect" }));
    expect(screen.getByRole("heading", { name: "Disconnect Claude?" })).toBeInTheDocument();
    expect(posts(calls, "/api/business/provider/disconnect")).toHaveLength(0);              // nothing before the answer
    await userEvent.click(within(document.querySelector(".modal")! as HTMLElement).getByRole("button", { name: "Disconnect" }));
    await waitFor(() => expect(heart()).toHaveClass("off"));
    expect(posts(calls, "/api/business/provider/disconnect")).toHaveLength(1);
    expect(within(heart()).getByRole("button", { name: "Connect Claude" })).toBeInTheDocument();
    expect(within(heart()).queryByRole("button", { name: "Disconnect" })).toBeNull();
  });

  it("offers Disconnect only to who may change the connection", async () => {
    await open({ "GET /api/business/provider": { body: UP } }, PAGE, OWNER_ONLY);
    await shown();
    expect(within(heart()).queryByRole("button", { name: "Disconnect" })).toBeNull();
  });

  it("keeps the dialog open with the reason when the code is refused", async () => {
    await open({ "GET /api/business/provider": { body: DOWN },
      "POST /api/business/provider/login": { body: { url: "https://claude.com/cai/oauth/authorize?state=x" } },
      "POST /api/business/provider/login/code": { status: 400, body: { error: "Claude did not accept that code.", code: "provider.login_failed" } } });
    await shown();
    await userEvent.click(within(heart()).getByRole("button", { name: "Connect Claude" }));
    await userEvent.click(screen.getByRole("button", { name: "Start signing in" }));
    await userEvent.type(await screen.findByLabelText("Code from the sign-in page"), "wrong");
    await userEvent.click(screen.getByRole("button", { name: "Connect" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Claude did not accept that code.");
    expect(heart()).toHaveClass("off");
  });
});
