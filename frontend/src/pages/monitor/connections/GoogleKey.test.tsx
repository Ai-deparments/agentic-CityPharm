/* The spreadsheet system's Google key on the Connections page: the card is there before anything uses it, the key is
   pasted (as the .json file has it, several lines) or its file chosen, saved without changing how the system answers,
   and afterwards only the service account's e-mail shows — the key never comes back. */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { renderMonitor } from "../../../test/monitor";
import type { Call, Routes } from "../../../test/server";
import { SHEETS } from "./fixtures";
import type { ConnectionsPage, Key, System } from "./types";

const PATH = "/api/data/connections";
const EMAIL = "agentco-reader@demo-project.iam.gserviceaccount.com";
const VAR = "GOOGLE_SERVICE_ACCOUNT_JSON";
const KEY_JSON = `{
  "type": "service_account",
  "project_id": "demo-project",
  "private_key": "-----BEGIN PRIVATE KEY-----\\nMIIE-test\\n-----END PRIVATE KEY-----\\n",
  "client_email": "${EMAIL}"
}`;

function googleKey(more: Partial<Key> = {}): Key {
  return { var: VAR, set: false, label: "Google key (service account, JSON)", secret: true, example: "", optional: true,
    file: ".json", where: "Google Cloud console → IAM & Admin → Service accounts → Keys → Add key → JSON", ...more };
}

/** The spreadsheet system as the server lists it: not used yet, or used for stock. */
function sheetsSystem(more: Partial<System> = {}): System {
  return { ...SHEETS, state: "unused", mode: "unused", capabilities: [], unmapped: [], agents: 0, departments: [],
    last_check: null, keys: [googleKey()], docs: "https://developers.google.com/workspace/guides/create-credentials#service-account",
    ...more };
}

function page(sys: System): ConnectionsPage {
  return { systems: [sys], summary: { real: 0, demo: 0, off: 0, keys: 0, sheet: 0 } };
}

async function open(sys: System, routes: Routes = {}) {
  const shown = await renderMonitor("#connections", { [`GET ${PATH}`]: { body: page(sys) }, ...routes });
  await waitFor(() => expect(document.querySelector('#connections-page .sys[data-id="sheets"]')).not.toBeNull());
  return shown;
}

const card = () => document.querySelector<HTMLElement>('#connections-page .sys[data-id="sheets"]')!;
const dialog = () => within(screen.getByRole("dialog"));
const posts = (calls: Call[], path: string) => calls.filter((c) => c.method === "POST" && c.path === `${PATH}${path}`);
const reads = (calls: Call[]) => calls.filter((c) => c.method === "GET" && c.path === PATH);

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("the spreadsheet system's Google key", () => {
  it("is offered on the card before anything uses spreadsheets, with no check and no switch", async () => {
    await open(sheetsSystem());
    expect(within(card()).getByText("Not used yet")).toHaveClass("src", "none");
    expect(card()).toHaveTextContent("No kind of question uses spreadsheets yet: choose a file or a Google sheet on the Spreadsheets page.");
    expect(Array.from(card().querySelectorAll("footer.sys-actions > a, footer.sys-actions > button")).map((b) => b.textContent))
      .toEqual(["Spreadsheets page", "Google key"]);
    expect(within(card()).getByText(/Google key \(service account, JSON\) · missing/)).toHaveClass("key", "unset");
    expect(card().querySelector(".sys-check")).toBeNull();
    expect(card().querySelector("[data-account]")).toBeNull();
  });

  it("is pasted as the .json file has it and saved without changing how the system answers", async () => {
    let saved = false;
    const { calls } = await open(sheetsSystem(), {
      [`GET ${PATH}`]: () => ({ body: page(sheetsSystem({ keys: [googleKey(saved ? { set: true, account: EMAIL } : {})] })) }),
      [`POST ${PATH}/keys`]: () => {
        saved = true;
        return { body: { message: `The Google key is saved. Share each Google sheet with ${EMAIL} as Viewer, then choose it on the Spreadsheets page.`,
          restarted: false, account: EMAIL } };
      },
    });
    await userEvent.click(within(card()).getByRole("button", { name: "Google key" }));
    expect(dialog().getByRole("heading", { name: "Google key for spreadsheets" })).toBeInTheDocument();
    expect(dialog().getByText(/Files need no key\./)).toHaveClass("lead");
    const box = dialog().getByLabelText(/Google key \(service account, JSON\)/) as HTMLTextAreaElement;
    expect(box.tagName).toBe("TEXTAREA");
    expect(box).toHaveClass("input", "key-text", "secret");
    expect(box).toHaveAttribute("placeholder", "Paste what is in the .json file");
    expect(box.value).toBe("");
    expect(dialog().getByText(/^Where: Google Cloud console → IAM & Admin/)).toHaveClass("hint");
    expect(dialog().getByRole("link", { name: /Google's guide: a service account and its key/ }))
      .toHaveAttribute("href", "https://developers.google.com/workspace/guides/create-credentials#service-account");
    expect(dialog().queryByRole("button", { name: "Check" })).toBeNull();     // nothing uses it yet: nothing to check
    expect(dialog().queryByRole("button", { name: "Save and use real data" })).toBeNull();

    await userEvent.click(box);
    await userEvent.paste(`\n${KEY_JSON}\n`);
    await userEvent.click(dialog().getByRole("button", { name: "Save the key" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    const [sent] = posts(calls, "/keys");
    expect(sent.url).toBe(`${PATH}/keys?lang=en`);
    expect(sent.headers["x-csrf-token"]).toBe("csrf-1");
    expect(sent.body).toEqual({ connector: "sheets", values: { [VAR]: KEY_JSON } });      // trimmed, its lines kept
    expect(posts(calls, "/connect")).toHaveLength(0);
    expect(screen.getByRole("status")).toHaveTextContent(`Share each Google sheet with ${EMAIL} as Viewer`);

    await waitFor(() => expect(card().querySelector("[data-account]")).not.toBeNull());
    expect(reads(calls)).toHaveLength(2);
    const share = card().querySelector<HTMLElement>("[data-account]")!;
    expect(share).toHaveTextContent(`Share each Google sheet with ${EMAIL} as Viewer.`);
    expect(share.querySelector("code")).toHaveTextContent(EMAIL);
    expect(within(card()).getByText(/Google key \(service account, JSON\) · saved/)).toHaveClass("key", "ok");
    expect(document.body.innerHTML).not.toContain("MIIE-test");                        // never shown again
  });

  it("takes the .json file instead, and refuses a file too large to be a key before sending it", async () => {
    const { calls } = await open(sheetsSystem({ keys: [googleKey({ set: true, account: EMAIL })] }), {
      [`POST ${PATH}/keys`]: { body: { message: "saved", restarted: false, account: EMAIL } },
    });
    await userEvent.click(within(card()).getByRole("button", { name: "Google key" }));
    expect((dialog().getByLabelText(/Google key/) as HTMLTextAreaElement).placeholder)
      .toBe("Saved — paste or choose a new key to replace it");
    expect(dialog().getByText(`Share each Google sheet with ${EMAIL} as Viewer.`)).toHaveClass("hint");
    const picker = document.querySelector<HTMLInputElement>(`input[type="file"][data-file-for="${VAR}"]`)!;
    expect(picker).toHaveAttribute("accept", ".json");
    expect(picker).toHaveAttribute("hidden");

    await userEvent.upload(picker, new File(["x".repeat(9000)], "huge.json", { type: "application/json" }));
    expect(await dialog().findByRole("alert")).toHaveTextContent("This file is too large to be a key.");
    expect(document.querySelector("[data-chosen]")).toBeNull();

    await userEvent.upload(picker, new File([KEY_JSON], "demo-project-1234.json", { type: "application/json" }));
    const chosen = await waitFor(() => {
      const el = document.querySelector<HTMLElement>(`[data-chosen="${VAR}"]`);
      expect(el).not.toBeNull();
      return el!;
    });
    expect(chosen).toHaveTextContent("demo-project-1234.json — ready to check and save");
    expect(dialog().queryByRole("alert")).toBeNull();
    expect(document.querySelector("textarea[data-var]")).toBeNull();                 // the file, not the box
    expect(document.body.innerHTML).not.toContain("MIIE-test");

    await userEvent.click(within(chosen).getByRole("button", { name: "Use another" }));
    expect(document.querySelector("textarea[data-var]")).not.toBeNull();
    await userEvent.upload(picker, new File([KEY_JSON], "key.json", { type: "application/json" }));
    await waitFor(() => expect(document.querySelector("[data-chosen]")).not.toBeNull());
    await userEvent.click(dialog().getByRole("button", { name: "Save the key" }));
    await waitFor(() => expect(posts(calls, "/keys")).toHaveLength(1));
    expect(posts(calls, "/keys")[0].body).toEqual({ connector: "sheets", values: { [VAR]: KEY_JSON } });
  });

  it("shows the server's refusal and lets Save be pressed again", async () => {
    await open(sheetsSystem(), {
      [`POST ${PATH}/keys`]: { status: 400, body: { error: "This is not a Google service account's JSON key: it is not JSON.",
        code: "data.google_key" } },
    });
    await userEvent.click(within(card()).getByRole("button", { name: "Google key" }));
    await userEvent.click(dialog().getByLabelText(/Google key/));
    await userEvent.paste("not a key");
    const save = dialog().getByRole("button", { name: "Save the key" });
    await userEvent.click(save);
    expect(await dialog().findByRole("alert")).toHaveTextContent("This is not a Google service account's JSON key: it is not JSON.");
    expect(save).toBeEnabled();
  });

  it("checks a typed key with the system's questions once something uses spreadsheets", async () => {
    const used = sheetsSystem({ state: "real", mode: "real", capabilities: [{ id: "pos", name: "sales", others: [] }],
      keys: [googleKey({ set: true, account: EMAIL })] });
    const { calls } = await open(used, {
      [`POST ${PATH}/check`]: { body: { connector: "sheets", mode: "real", ok: true, tried: true, name: "Spreadsheets",
        tools: [{ capability: "pos", tool: "sales_summary", ok: true, rows: 2, seconds: 0.4 }] } },
    });
    expect(card().querySelector(".sys-check")).not.toBeNull();
    expect(within(card()).getByRole("button", { name: "Check" })).toBeInTheDocument();
    await userEvent.click(within(card()).getByRole("button", { name: "Google key" }));
    await userEvent.click(dialog().getByLabelText(/Google key/));
    await userEvent.paste(KEY_JSON);
    await userEvent.click(dialog().getByRole("button", { name: "Check" }));
    await waitFor(() => expect(document.getElementById("check-out")).toHaveTextContent("sales_summary"));
    expect(posts(calls, "/check")[0].body).toEqual({ connector: "sheets", values: { [VAR]: KEY_JSON } });
    expect(posts(calls, "/keys")).toHaveLength(0);                                  // a check saves nothing
  });

  it("copies the e-mail to share the sheets with", async () => {
    const writeText = vi.fn(async () => {});
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
    await open(sheetsSystem({ keys: [googleKey({ set: true, account: EMAIL })] }));
    await userEvent.click(within(card()).getByRole("button", { name: "Copy" }));
    expect(writeText).toHaveBeenCalledWith(EMAIL);
    expect(await within(card()).findByRole("button", { name: "Copied" })).toBeInTheDocument();
  });

  it("says why a saved value is not a key", async () => {
    await open(sheetsSystem({ keys: [googleKey({ set: true, problem: "This is not a Google service account's JSON key: it is not JSON." })] }));
    expect(card().querySelector(`[data-key-problem="${VAR}"]`)).toHaveTextContent("it is not JSON");
    expect(card().querySelector("[data-account]")).toBeNull();
  });

  it("speaks Uzbek", async () => {
    window.localStorage.setItem("agentco-lang", "uz");
    try {
      await open(sheetsSystem({ keys: [googleKey({ set: true, account: EMAIL })] }));
      expect(card()).toHaveTextContent("Hali ishlatilmayapti");
      expect(card().querySelector("[data-account]")).toHaveTextContent(`Har bir Google jadvalini ${EMAIL} ga Viewer`);
      await userEvent.click(within(card()).getByRole("button", { name: "Google kaliti" }));
      expect(dialog().getByRole("heading", { name: "Jadvallar uchun Google kaliti" })).toBeInTheDocument();
      expect(dialog().getByRole("button", { name: "Kalitni saqlash" })).toBeInTheDocument();
    } finally {
      window.localStorage.removeItem("agentco-lang");
    }
  });
});
