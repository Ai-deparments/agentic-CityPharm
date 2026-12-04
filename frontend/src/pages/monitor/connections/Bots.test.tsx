/* The Telegram bots card on Connections and its "Add a bot" sheet: the bots as the server lists them (never a token),
   a bot added for an agent (name, agent by department, token — sent once, never shown back), the seller's own bot for
   customers, a refusal in the sheet's box, and a bot removed after a question. */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { Me } from "../../../lib/api";
import { OWNER, renderMonitor } from "../../../test/monitor";
import type { Call, Routes } from "../../../test/server";
import { PAGE } from "./fixtures";
import type { BotsInfo, ConnectionsPage } from "./types";

const PATH = "/api/data/connections";
const TYPED = "771234500:TEST_not_a_real_bot_token_for_the_tests_0001";   // @BotFather's form, plainly fake

const BOTS: BotsInfo = {
  bots: [
    { id: "main", kind: "main", label: "Main bot", agent: "leadership.coo", agent_name: "Zarina · COO", department: "Leadership",
      access: "members", set: true, env: "TELEGRAM_BOT_TOKEN", username: "" },
    { id: "hr-bot", kind: "front", label: "HR bot", agent: "hr.hr", agent_name: "HR manager", department: "HR",
      access: "members", set: true, env: "HR_BOT_TOKEN", username: "demo_hr_bot" },
    { id: "ceo", kind: "front", label: "CEO bot", agent: "leadership.ceo", agent_name: "CEO", department: "Leadership",
      access: "owner", set: false, env: "CEO_BOT_TOKEN", username: "" },
  ],
  departments: [
    { id: "leadership", name: "Leadership", agents: [{ id: "leadership.coo", name: "Zarina · COO", seller: false },
                                                       { id: "leadership.ceo", name: "CEO", seller: false }] },
    { id: "hr", name: "HR", agents: [{ id: "hr.hr", name: "HR manager", seller: false }] },
    { id: "marketing", name: "Marketing", agents: [{ id: "marketing.seller", name: "Anvar · Seller", seller: true }] },
  ],
  seller: { agent: "marketing.seller", bot: false },
};

function withBots(bots: BotsInfo = BOTS): ConnectionsPage {
  return { ...structuredClone(PAGE), bots };
}

async function open(routes: Routes = {}, me: Me = OWNER, bots: BotsInfo = BOTS) {
  const page = await renderMonitor("#connections", { [`GET ${PATH}`]: { body: withBots(bots) }, ...routes }, me);
  await waitFor(() => expect(document.querySelector(".bots-card")).not.toBeNull());
  return page;
}

const cardEl = () => document.querySelector<HTMLElement>(".bots-card")!;
const rows = () => Array.from(cardEl().querySelectorAll<HTMLElement>(".bot-row"));
const posts = (calls: Call[], path: string) => calls.filter((c) => c.method === "POST" && c.path === path);
const sheet = () => document.querySelector<HTMLElement>(".modal.sheet")!;

describe("the Telegram bots card", () => {
  it("lists every bot with who answers and whether its token is saved, first on the page", async () => {
    await open();
    const page = document.getElementById("connections-page")!;
    expect(page.children[1]).toBe(cardEl());                                  // right under the page's lead
    expect(cardEl().querySelector(".sys-name > b")).toHaveTextContent("Telegram bots");
    expect(rows().map((r) => r.dataset.bot)).toEqual(["main", "hr-bot", "ceo"]);
    const [main, hr, ceo] = rows();
    expect(main.querySelector(".bot-who b")).toHaveTextContent("Main bot");
    expect(main.querySelector(".bot-who code")).toHaveTextContent("TELEGRAM_BOT_TOKEN");    // the name, never a value
    expect(main.querySelector(".bot-agent")).toHaveTextContent("Zarina · COOLeadership");
    expect(Array.from(main.querySelectorAll(".chip")).map((c) => c.textContent)).toEqual(["Main bot", "Token saved"]);
    expect(main.querySelector("[data-remove]")).toBeNull();                   // the main bot stays
    const link = within(hr).getByRole("link", { name: "@demo_hr_bot" });
    expect(link).toHaveAttribute("href", "https://t.me/demo_hr_bot");
    expect(within(hr).getByRole("button", { name: "Remove HR bot" })).toBeVisible();
    expect(Array.from(ceo.querySelectorAll(".chip")).map((c) => c.textContent)).toEqual(["Owner only", "No token"]);
    expect(cardEl()).toHaveClass("st-keys");                                  // a bot without its token
    expect(cardEl().querySelector(".bot-note")).toHaveTextContent("Only people the company has let in can talk to these bots");
    expect(cardEl().querySelector(".bot-note")).toHaveTextContent("Customers write to the seller through the seller's own bot.");
  });

  it("shows no Add or Remove to those who only see the settings", async () => {
    await open({}, { ...OWNER, permissions: ["monitor.view", "settings.view"] });
    expect(within(cardEl()).queryByRole("button", { name: "Add a bot" })).toBeNull();
    expect(cardEl().querySelector("[data-remove]")).toBeNull();
    expect(rows()).toHaveLength(3);
  });

  it("adds a bot from the sheet: a name, the agent by department, the token sent once", async () => {
    let added = false;
    const after: BotsInfo = { ...BOTS, bots: [...BOTS.bots, { id: "sklad", kind: "front", label: "Sklad", agent: "hr.hr",
      agent_name: "HR manager", department: "HR", access: "members", set: true, env: "SKLAD_BOT_TOKEN", username: "sklad_bot" }] };
    const { calls } = await open({
      [`GET ${PATH}`]: () => ({ body: withBots(added ? after : BOTS) }),
      "POST /api/data/bots/add": () => {
        added = true;
        return { body: { message: "Sklad (@sklad_bot) is connected: HR manager answers in it.", id: "sklad", kind: "front",
                         bot: "sklad_bot", restarted: true } };
      },
    });
    await userEvent.click(within(cardEl()).getByRole("button", { name: "Add a bot" }));
    expect(document.querySelector(".modal-back.sheet")).not.toBeNull();      // it rises from the bottom
    expect(within(sheet()).getByRole("heading", { name: "Add a Telegram bot" })).toBeVisible();
    expect(screen.getByLabelText("Bot's name")).toHaveFocus();
    const pick = screen.getByLabelText<HTMLSelectElement>("Who answers in it");
    expect(Array.from(pick.querySelectorAll("optgroup")).map((g) => g.label)).toEqual(["Leadership", "HR", "Marketing"]);
    expect(within(sheet()).getByRole("link", { name: "@BotFather" })).toHaveAttribute("href", "https://t.me/BotFather");
    await userEvent.type(screen.getByLabelText("Bot's name"), "Sklad");
    await userEvent.selectOptions(pick, "hr.hr");
    expect(sheet().querySelector("[data-hint]")).toHaveTextContent("Answers every message sent to this bot");
    const token = screen.getByLabelText<HTMLInputElement>("Bot token");
    expect(token.type).toBe("password");
    await userEvent.type(token, TYPED);
    await userEvent.click(within(sheet()).getByRole("button", { name: "Check and connect" }));
    await waitFor(() => expect(document.querySelector(".modal")).toBeNull());
    const [sent] = posts(calls, "/api/data/bots/add");
    expect(sent.body).toEqual({ label: "Sklad", agent: "hr.hr", token: TYPED });
    expect(sent.headers["x-csrf-token"]).toBe("csrf-1");
    expect(document.getElementById("toast")).toHaveTextContent(
      "Sklad (@sklad_bot) is connected: HR manager answers in it. The company was restarted to apply it.");
    await waitFor(() => expect(rows().map((r) => r.dataset.bot)).toEqual(["main", "hr-bot", "ceo", "sklad"]));
    expect(document.body.innerHTML).not.toContain(TYPED);                    // typed once, never shown back
  });

  it("says what the seller's bot is for, and shows a refusal in the sheet's box", async () => {
    const { calls } = await open({
      "POST /api/data/bots/add": { status: 400, body: { error: "Telegram rejected the bot token", code: "tg.bad" } },
    });
    await userEvent.click(within(cardEl()).getByRole("button", { name: "Add a bot" }));
    await userEvent.type(screen.getByLabelText("Bot's name"), "Do'kon");
    await userEvent.selectOptions(screen.getByLabelText("Who answers in it"), "marketing.seller");
    expect(sheet().querySelector("[data-hint]")).toHaveTextContent(
      "Customers who write to this bot are answered by the seller, and the conversations are on Marketing → Messages.");
    await userEvent.type(screen.getByLabelText("Bot token"), TYPED);
    const go = within(sheet()).getByRole("button", { name: "Check and connect" });
    await userEvent.click(go);
    expect(await within(sheet()).findByRole("alert")).toHaveTextContent("Telegram rejected the bot token");
    expect(go).toBeEnabled();
    expect(posts(calls, "/api/data/bots/add")[0].body).toEqual({ label: "Do'kon", agent: "marketing.seller", token: TYPED });
  });

  it("keeps the seller's bot for those who may manage the seller", async () => {
    const me = { ...OWNER, permissions: OWNER.permissions.filter((p) => p !== "seller.manage") };
    const withSeller: BotsInfo = { ...BOTS, bots: [...BOTS.bots, { id: "@seller", kind: "seller", label: "The seller's bot for customers",
      agent: "marketing.seller", agent_name: "Anvar · Seller", department: "Marketing", access: "customers", set: true,
      env: "SELLER_BOT_TOKEN", username: "shop_bot" }], seller: { agent: "marketing.seller", bot: true } };
    await open({}, me, withSeller);
    const seller = rows().find((r) => r.dataset.bot === "@seller")!;
    expect(Array.from(seller.querySelectorAll(".chip")).map((c) => c.textContent)).toEqual(["Customers", "Token saved"]);
    expect(seller.querySelector("[data-remove]")).toBeNull();                 // the seller's bot is seller.manage's
    await userEvent.click(within(cardEl()).getByRole("button", { name: "Add a bot" }));
    await userEvent.selectOptions(screen.getByLabelText("Who answers in it"), "marketing.seller");
    expect(sheet().querySelector("[data-hint]")).toHaveTextContent("this one will be for your own people only");
  });

  it("does not offer the seller's customers' bot to someone without seller.manage", async () => {
    const me = { ...OWNER, permissions: OWNER.permissions.filter((p) => p !== "seller.manage") };
    await open({}, me);
    await userEvent.click(within(cardEl()).getByRole("button", { name: "Add a bot" }));
    await userEvent.selectOptions(screen.getByLabelText("Who answers in it"), "marketing.seller");
    expect(sheet().querySelector("[data-hint]")).toHaveTextContent("connected by someone who may manage the seller");
    expect(within(sheet()).getByRole("button", { name: "Check and connect" })).toBeDisabled();
  });

  it("removes a bot after asking", async () => {
    const { calls } = await open({
      "POST /api/data/bots/remove": { body: { message: "HR bot is removed, with its token.", id: "hr-bot", kind: "front",
                                              stranded: [], restarted: false } },
    });
    await userEvent.click(within(rows()[1]).getByRole("button", { name: "Remove HR bot" }));
    const dialog = screen.getByRole("dialog");
    expect(dialog).not.toHaveClass("sheet");
    expect(within(dialog).getByRole("heading")).toHaveTextContent("Remove HR bot (@demo_hr_bot)?");
    expect(dialog).toHaveTextContent("its token is deleted from the server");
    expect(posts(calls, "/api/data/bots/remove")).toHaveLength(0);           // nothing until it is confirmed
    await userEvent.click(within(dialog).getByRole("button", { name: "Remove" }));
    await waitFor(() => expect(document.querySelector(".modal")).toBeNull());
    expect(posts(calls, "/api/data/bots/remove")[0].body).toEqual({ id: "hr-bot" });
    expect(document.getElementById("toast")).toHaveTextContent("HR bot is removed, with its token.");
  });

  it("speaks Uzbek", async () => {
    await open();
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    await waitFor(() => expect(cardEl().querySelector(".sys-name > b")).toHaveTextContent("Telegram botlar"));
    await userEvent.click(within(cardEl()).getByRole("button", { name: "Bot qo‘shish" }));
    expect(within(sheet()).getByRole("heading", { name: "Telegram bot qo‘shish" })).toBeVisible();
    expect(screen.getByLabelText("Bot nomi")).toHaveFocus();
    expect(within(sheet()).getByRole("button", { name: "Tekshirish va ulash" })).toBeVisible();
  });
});
