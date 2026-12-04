/* Systems connected from their own card: a Higgsfield subscription before anything uses it (signed in to: the link, the
   pasted address, then whose plan it is) and ElevenLabs (a key). Nothing of a sign-in or a key comes back to the page. */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { renderMonitor } from "../../../test/monitor";
import type { Call, Routes } from "../../../test/server";
import { AMO } from "./fixtures";
import type { ConnectionsPage, Key, System } from "./types";

const PATH = "/api/data/connections";
const LINK = "https://clerk.higgsfield.ai/oauth/authorize?client_id=client-1&state=s";
const LANDED = "http://127.0.0.1/callback?code=abc&state=s";

const key = (name: string, more: Partial<Key> = {}): Key =>
  ({ var: name, set: false, label: name, where: "", secret: false, example: "", optional: true, typed: true, ...more });

function offered(more: Partial<System>): System {
  return { ...AMO, state: "unused", mode: "unused", status: "ready", can_real: true, replaces: [], ...more };
}

const HIGGS = offered({
  id: "higgsfield-mcp", name: "Higgsfield account", signin: { signed_in: false }, replaces: ["Higgsfield (API)"],
  missing: ["HIGGSFIELD_MCP_REFRESH_TOKEN"], capabilities: [], offer: ["pictures and videos"],
  keys: [key("HIGGSFIELD_MCP_REFRESH_TOKEN", { typed: false, secret: true, optional: false }),
    key("HIGGSFIELD_MCP_CLIENT_ID", { typed: false }), key("HIGGSFIELD_MCP_MAX_CREDITS"), key("HIGGSFIELD_MCP_CHARACTER_URLS")],
});
const VOICE = offered({
  id: "elevenlabs-voice", name: "ElevenLabs (cloned voice)", missing: ["ELEVENLABS_API_KEY"],
  capabilities: [], offer: ["recordings in a cloned voice"],
  keys: [key("ELEVENLABS_API_KEY", { secret: true, optional: false, example: "sk_…" }), key("ELEVENLABS_VOICE_ID")],
});

async function open(routes: Routes = {}) {
  const page: ConnectionsPage = { systems: [HIGGS, VOICE], summary: { real: 0, demo: 0, off: 0, keys: 0, sheet: 0 } };
  const shown = await renderMonitor("#connections", { [`GET ${PATH}`]: { body: page }, ...routes });
  await waitFor(() => expect(document.querySelector('#connections-page .sys[data-id="higgsfield-mcp"]')).not.toBeNull());
  return shown;
}

const card = (id: string) => document.querySelector<HTMLElement>(`#connections-page .sys[data-id="${id}"]`)!;
const posts = (calls: Call[], path: string) => calls.filter((c) => c.method === "POST" && c.path === `${PATH}${path}`);

describe("systems offered before they are used", () => {
  it("shows both cards as not used yet, with one button, and says what Higgsfield would replace", async () => {
    await open();
    for (const id of ["higgsfield-mcp", "elevenlabs-voice"]) {
      expect(within(card(id)).getByText("Not used yet")).toHaveClass("src", "none");
      expect(card(id).querySelectorAll("footer.sys-actions button")).toHaveLength(1);
    }
    expect(card("higgsfield-mcp")).toHaveTextContent("Higgsfield (API) answers this now");
    expect(card("elevenlabs-voice")).not.toHaveTextContent("answers this now");
  });

  it("signs in to the subscription: the link, the pasted address, then whose plan it is", async () => {
    const user = userEvent.setup();
    const answers = [{ url: LINK, minutes: 15 }, { message: "Higgsfield is signed in: plan plus, 1010 credits left.", restarted: true }];
    const { calls } = await open({ [`POST ${PATH}/signin`]: () => ({ body: answers.shift()! }) });
    await user.click(within(card("higgsfield-mcp")).getByRole("button", { name: /connect/i }));
    const dialog = within(screen.getByRole("dialog"));
    expect(dialog.queryByLabelText(/REFRESH_TOKEN/)).toBeNull();                       // nobody types what the sign-in makes
    expect(dialog.getByLabelText(/HIGGSFIELD_MCP_MAX_CREDITS/)).toBeInTheDocument();
    await user.click(dialog.getByRole("button", { name: /Open the sign-in page/ }));
    const link = await dialog.findByRole("link", { name: /new tab/ });
    expect(link).toHaveAttribute("href", LINK);
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
    await user.type(dialog.getByLabelText(/Paste the address/), LANDED);
    await user.click(dialog.getByRole("button", { name: /3. Connect/ }));
    expect(await dialog.findByRole("status")).toHaveTextContent("plan plus, 1010 credits left");
    expect(dialog.queryByLabelText(/Paste the address/)).toBeNull();                   // the used address is gone from the page
    expect(posts(calls, "/signin").map((c) => c.body)).toEqual([
      { connector: "higgsfield-mcp", step: "start" }, { connector: "higgsfield-mcp", step: "finish", pasted: LANDED }]);
  });

  it("says why a sign-in was refused and keeps the form", async () => {
    const user = userEvent.setup();
    const answers = [{ status: 200, body: { url: LINK, minutes: 15 } },
      { status: 409, body: { error: "That address has no sign-in code from this try.", code: "signin.bad_paste" } }];
    await open({ [`POST ${PATH}/signin`]: () => answers.shift()! });
    await user.click(within(card("higgsfield-mcp")).getByRole("button", { name: /connect/i }));
    const dialog = within(screen.getByRole("dialog"));
    await user.click(dialog.getByRole("button", { name: /Open the sign-in page/ }));
    await user.type(await dialog.findByLabelText(/Paste the address/), "http://127.0.0.1/x");
    await user.click(dialog.getByRole("button", { name: /3. Connect/ }));
    expect(await dialog.findByRole("alert")).toHaveTextContent("no sign-in code from this try");
    expect(dialog.getByLabelText(/Paste the address/)).toHaveValue("http://127.0.0.1/x");
  });

  it("connects ElevenLabs with its key, which has no sign-in", async () => {
    const user = userEvent.setup();
    const { calls } = await open({ [`POST ${PATH}/connect`]: { body: { message: "connected", restarted: false } } });
    await user.click(within(card("elevenlabs-voice")).getByRole("button", { name: /connect/i }));
    const dialog = within(screen.getByRole("dialog"));
    expect(dialog.queryByRole("button", { name: /sign-in page/ })).toBeNull();
    const field = dialog.getByLabelText(/ELEVENLABS_API_KEY/);
    expect(field).toHaveAttribute("type", "password");
    await user.type(field, "sk_test");
    await user.click(dialog.getByRole("button", { name: /Save/ }));
    await waitFor(() => expect(posts(calls, "/connect").map((c) => c.body)).toEqual([
      { connector: "elevenlabs-voice", values: { ELEVENLABS_API_KEY: "sk_test" } }]));
  });
});
