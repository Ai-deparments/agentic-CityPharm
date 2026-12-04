import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { navigate } from "../../lib/navigate";
import { FakeEventSource } from "../../test/eventsource";
import { fakeServer, type Routes } from "../../test/server";
import type { Company, Overview } from "./overview";
import { SetupPage } from "./SetupPage";

const OPERATOR = { realm: "operator", id: null, name: "", username: null, roles: [], permissions: ["settings.view", "settings.manage"],
                   must_change_password: false, csrf: null };
const STAFF = { ...OPERATOR, realm: "staff", id: 1, name: "Egasi", username: "egasi", csrf: "csrf-1" };
const COMPANY: Company = {
  name: "Demo Burger", id: "demo-burger", folder: "/home/agentco/client-demo-burger", running: true, described: true,
  autostart: true, licensing: false, license: { state: "valid" }, provider: "anthropic", key: true, telegram: true,
  owner: "Otabek", groups: 0, db: { ok: true }, spent: 5, budget: 20, approvals: 1, departments: 4, agents: 23,
  connectors: [], backup: { state: "ok", ago: 3600, n: 3 }, people: [{ name: "Otabek", role: "", owner: true, linked: true }],
  teams: [{ id: "taminot", name: "Ta'minot" }], documents: [{ path: "narxlar.md", size: 2048 }],
  web: { accounts: false, always_on: true, port: 8200, public_url: "" },
};
const overview = (company: Company | null, more: Partial<Overview> = {}): Overview => ({
  company, session: null, home: "/home/agentco", lang: "en", server: { platform: "linux", root: false }, ...more,
});

function server(company: Company | null, more: Routes = {}, me: object = STAFF) {
  return fakeServer({
    "GET /api/auth/me": { body: me },
    "GET /api/setup/overview": { body: overview(company) },
    ...more,
  });
}

let to: ReturnType<typeof vi.spyOn>;
let reload: ReturnType<typeof vi.spyOn>;
beforeEach(() => {
  FakeEventSource.install();
  to = vi.spyOn(navigate, "to").mockImplementation(() => {});
  reload = vi.spyOn(navigate, "reload").mockImplementation(() => {});
});

describe("before a company", () => {
  it("sends someone not signed in to sign in", async () => {
    window.history.replaceState(null, "", "/setup");
    fakeServer({ "GET /api/auth/me": { status: 401, body: {} } });
    render(<SetupPage />);
    await waitFor(() => expect(to).toHaveBeenCalledWith("/login?next=%2Fsetup"));
  });

  it("offers the company's zip from the office, or a new company here; a zip goes up as it is", async () => {
    const { calls } = server(null, { "POST /api/setup/company": { body: { message: "Unpacked into /home/agentco/client-x" } } });
    render(<SetupPage />);
    expect(await screen.findByRole("heading", { name: "Install the AI company on this server" })).toBeInTheDocument();
    expect(screen.getByText(/It is unpacked into \/home\/agentco\./)).toBeInTheDocument();
    const picker = document.querySelector<HTMLInputElement>('input[accept=".zip,application/zip"]')!;
    await userEvent.upload(picker, new File(["PK\x03\x04"], "client-x.zip", { type: "application/zip" }));
    expect(await screen.findByText("Unpacked into /home/agentco/client-x")).toHaveAttribute("role", "status");
    const sent = calls.find((c) => c.path === "/api/setup/company")!;
    expect(sent.url).toBe("/api/setup/company?lang=en");
    expect(sent.headers["content-type"]).toBe("application/octet-stream");
    expect(sent.headers["x-csrf-token"]).toBe("csrf-1");
  });

  it("refuses a file too large before sending it", async () => {
    const { calls } = server(null);
    render(<SetupPage />);
    await screen.findByRole("heading", { name: "Install the AI company on this server" });
    const big = new File(["x"], "huge.zip", { type: "application/zip" });
    Object.defineProperty(big, "size", { value: 65 * 1048576 });
    await userEvent.upload(document.querySelector<HTMLInputElement>('input[accept=".zip,application/zip"]')!, big);
    expect(await screen.findByRole("status")).toHaveTextContent("huge.zip is too large (over 64 MB).");
    expect(calls.some((c) => c.path === "/api/setup/company")).toBe(false);
  });
});

describe("the dashboard", () => {
  it("on the Claude subscription shows no dollar limit and no 'never for a client'", async () => {
    server({ ...COMPANY, provider: "claude-code", key: false });
    render(<SetupPage />);
    expect(await screen.findByRole("heading", { name: "Demo Burger" })).toBeInTheDocument();
    expect(screen.getByText("Claude subscription on this computer")).toBeInTheDocument();
    expect(screen.getByText("The Claude subscription: not billed per use")).toBeInTheDocument();
    expect(screen.queryByText(/AI spending today/)).toBeNull();
    expect(document.querySelector(".bar")).toBeNull();
    expect(document.body.textContent).not.toMatch(/never for a client|testing only/);
  });

  it("shows the steps with the next one first, today's spending, backups and documents", async () => {
    server(COMPANY);
    render(<SetupPage />);
    expect(await screen.findByRole("heading", { name: "Demo Burger" })).toBeInTheDocument();
    expect(screen.getByText("Running", { selector: ".pill" })).toHaveClass("ok");
    const next = screen.getByRole("button", { name: "Make the accounts" });
    expect(next).toHaveClass("primary");                                     // web accounts: the step to do now
    expect(screen.getByText("AI spending today: $5.00 of $20.00")).toBeInTheDocument();
    expect(document.querySelector<HTMLElement>(".bar span")!.style.getPropertyValue("--w")).toBe("25%");
    expect(screen.getByText("Last one 1 h ago · 3 kept")).toBeInTheDocument();
    expect(screen.getByText("narxlar.md")).toBeInTheDocument();
    expect(document.querySelector('input[type="file"][multiple]')).toHaveAttribute("accept", ".docx,.xlsx,.pdf,.csv,.md,.txt");
    expect(document.title).toBe("Demo Burger — AI company · setup");
  });

  it("tells the one-time key's holder that the key opens the page until the first web account", async () => {
    server(COMPANY, {}, OPERATOR);
    render(<SetupPage />);
    expect(await screen.findByText("Anyone with this page's key can open it.")).toBeInTheDocument();
  });

  it("stops the company only when the person confirms", async () => {
    const { calls } = server(COMPANY, { "POST /api/setup/service": { body: { message: "Stopped." } } });
    const confirm = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValueOnce(true);
    render(<SetupPage />);
    await userEvent.click(await screen.findByRole("button", { name: "Stop" }));
    expect(confirm).toHaveBeenCalledWith("Stop the AI company? People get no answers until it is started again.");
    expect(calls.some((c) => c.path === "/api/setup/service")).toBe(false);
    await userEvent.click(screen.getByRole("button", { name: "Stop" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Stopped.");
    expect(calls.find((c) => c.path === "/api/setup/service")!.body).toEqual({ action: "stop" });
  });

  it("deletes a document after asking, and adds one for a department", async () => {
    const { calls } = server(COMPANY, {
      "POST /api/setup/documents/delete": { body: { message: "Deleted." } },
      "POST /api/setup/documents": { body: { message: "Saved for Ta'minot." } },
    });
    vi.spyOn(window, "confirm").mockReturnValue(true);
    render(<SetupPage />);
    await userEvent.click(await screen.findByRole("button", { name: "Delete narxlar.md?" }));
    expect(await screen.findByText("Deleted.")).toBeInTheDocument();
    expect(calls.find((c) => c.path === "/api/setup/documents/delete")!.body).toEqual({ path: "narxlar.md" });
    await userEvent.selectOptions(screen.getByLabelText("For"), "taminot");
    await userEvent.upload(document.querySelector<HTMLInputElement>('input[type="file"][multiple]')!,
                           new File(["un 40 qop"], "ombor.md", { type: "text/markdown" }));
    expect(await screen.findByText("Saved for Ta'minot.")).toBeInTheDocument();
    expect(calls.find((c) => c.path === "/api/setup/documents")!.url).toBe("/api/setup/documents?lang=en&name=ombor.md&dept=taminot");
  });

  it("shows the full check, its fixes with their links", async () => {
    server(COMPANY, { "GET /api/setup/doctor": { body: { items: [
      { ok: true, text: "Claude API: OK", fix: "" },
      { ok: false, text: "No backup yet", fix: "See https://docs.example.uz/backup for the steps" },
    ] } } });
    render(<SetupPage />);
    await userEvent.click(await screen.findByRole("button", { name: "Full check" }));
    expect(await screen.findByText("1 to fix")).toHaveClass("sum", "bad");
    expect(screen.getByRole("link", { name: "https://docs.example.uz/backup" })).toHaveAttribute("rel", "noopener noreferrer");
  });
});

describe("a wizard step in the drawer", () => {
  it("follows the step, answers its questions, keeps a secret hidden, and closes when it ends", async () => {
    const { calls } = server(COMPANY, {
      "POST /api/setup/step": { body: { session: "s1" } },
      "POST /api/setup/answer": { body: { ok: true } },
    });
    render(<SetupPage />);
    const keyStep = (await screen.findByText("Claude API key")).closest("li")!;
    await userEvent.click(within(keyStep).getByRole("button", { name: "Change" }));
    await waitFor(() => expect(FakeEventSource.opened).toHaveLength(1));
    expect(calls.find((c) => c.path === "/api/setup/step")!.url).toBe("/api/setup/step?lang=en");
    const stream = FakeEventSource.last();
    expect(stream.url).toBe("/api/setup/events?session=s1&from=0");
    const drawer = screen.getByRole("dialog", { name: "Claude API key" });

    stream.send({ n: 1, kind: "step", text: "Claude", step: 2, total: 8 });
    stream.send({ n: 2, kind: "good", text: "A key is saved. Docs: https://console.anthropic.com" });
    stream.send({ n: 3, kind: "secret", key: "key.keep", label: "Paste a new key" });
    expect(within(drawer).getByText("Paste a new key")).toBeInTheDocument();
    expect(within(drawer).getByRole("link", { name: "https://console.anthropic.com" })).toBeInTheDocument();
    const field = within(drawer).getByLabelText("Paste a new key");
    expect(field).toHaveAttribute("type", "password");
    expect(within(drawer).getByRole("button", { name: "Keep the saved one" })).toBeInTheDocument();
    await userEvent.type(field, "sk-test-not-a-real-key");
    await userEvent.click(within(drawer).getByRole("button", { name: "Save" }));
    expect(calls.find((c) => c.path === "/api/setup/answer")!.body).toEqual({ session: "s1", n: 3, value: "sk-test-not-a-real-key" });
    expect(within(drawer).getByText("Working…")).toBeInTheDocument();
    stream.send({ n: 4, kind: "answer", to: 3, value: null, secret: true, empty: false });
    expect(within(drawer).getByText("•••••••• (hidden)")).toBeInTheDocument();
    expect(drawer.textContent).not.toContain("sk-test-not-a-real-key");
    stream.send({ n: 5, kind: "secret", key: "key.ask", label: "Paste the Claude API key" });
    expect(within(drawer).getByRole("button", { name: "Add later" })).toBeInTheDocument();    // a key prompt: "later", not "skip"
    expect(within(drawer).queryByRole("button", { name: "Skip" })).toBeNull();
    stream.send({ n: 6, kind: "answer", to: 5, value: null, secret: true, empty: true });
    stream.send({ n: 7, kind: "yes", key: "key.check", label: "Check it now?", default: true });
    expect(within(drawer).getByRole("button", { name: "Yes" })).toHaveFocus();
    await userEvent.click(within(drawer).getByRole("button", { name: "Yes" }));
    expect(calls.filter((c) => c.path === "/api/setup/answer").map((c) => c.body)).toContainEqual({ session: "s1", n: 7, value: true });
    stream.send({ n: 8, kind: "answer", to: 7, value: true });
    stream.send({ n: 9, kind: "end", state: "done" });
    expect(stream.closed).toBe(true);
    expect(within(drawer).getByText("Finished.")).toBeInTheDocument();
    await userEvent.click(within(drawer).getAllByRole("button", { name: "Close" })[0]);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("catches up from the last event after the stream drops, and can stop the step", async () => {
    const { calls } = server(COMPANY, { "POST /api/setup/step": { body: { session: "s2" } },
                                        "POST /api/setup/cancel": { body: { ok: true } } });
    render(<SetupPage />);
    await userEvent.click(await screen.findByRole("button", { name: "Departments" }));
    await waitFor(() => expect(FakeEventSource.opened).toHaveLength(1));
    FakeEventSource.last().send({ n: 1, kind: "line", text: "Reading the catalog" });
    FakeEventSource.last().send({ n: 2, kind: "line", text: "Reading the catalog" });
    vi.useFakeTimers();
    try {
      FakeEventSource.last().fail();
      await act(async () => vi.advanceTimersByTime(1600));
    } finally {
      vi.useRealTimers();
    }
    expect(FakeEventSource.opened).toHaveLength(2);
    expect(FakeEventSource.last().url).toBe("/api/setup/events?session=s2&from=2");
    FakeEventSource.last().send({ n: 2, kind: "line", text: "Reading the catalog" });         // replayed: shown once
    expect(screen.getAllByText("Reading the catalog")).toHaveLength(2);
    const drawer = screen.getByRole("dialog");
    await userEvent.click(within(drawer).getByRole("button", { name: "Stop" }));
    expect(within(drawer).getByRole("button", { name: "Stopping…" })).toBeDisabled();
    expect(calls.find((c) => c.path === "/api/setup/cancel")!.body).toEqual({ session: "s2" });
  });

  it("opens again on a step still running when the page is reloaded", async () => {
    fakeServer({
      "GET /api/auth/me": { body: STAFF },
      "GET /api/setup/overview": { body: overview(COMPANY, { session: { id: "s9", action: "telegram", state: "running", events: 4, pending: 4 } }) },
    });
    render(<SetupPage />);
    expect(await screen.findByRole("dialog", { name: "Telegram bot and owner" })).toBeInTheDocument();
    expect(FakeEventSource.last().url).toBe("/api/setup/events?session=s9&from=0");
  });
});

describe("the first web accounts", () => {
  it("asks for the installer's name and a password twice, then shows the owner's one-time password once", async () => {
    const { calls } = server(COMPANY, { "POST /api/setup/accounts": { body: {
      owner: { username: "otabek", password: "Bir-Martalik-7Q" }, you: "installer" } } }, OPERATOR);
    window.sessionStorage.setItem("agentco-token", "one-time-key");
    render(<SetupPage />);
    await userEvent.click(await screen.findByRole("button", { name: "Make the accounts" }));
    await userEvent.click(screen.getAllByRole("button", { name: "Make the accounts" }).find((b) => b.closest("form"))!);
    expect(await screen.findByRole("alert")).toHaveTextContent("Your user name, please (or “Only the owner's”).");
    await userEvent.type(screen.getByLabelText("Your user name"), "installer");
    await userEvent.type(screen.getByLabelText("Your password (at least 10 characters)"), "o'rnatuvchi-parol-1");
    await userEvent.type(screen.getByLabelText("Repeat it"), "o'rnatuvchi-parol-2");
    await userEvent.click(screen.getAllByRole("button", { name: "Make the accounts" }).find((b) => b.closest("form"))!);
    expect(await screen.findByRole("alert")).toHaveTextContent("The two passwords are not the same.");
    await userEvent.clear(screen.getByLabelText("Repeat it"));
    await userEvent.type(screen.getByLabelText("Repeat it"), "o'rnatuvchi-parol-1");
    await userEvent.click(screen.getAllByRole("button", { name: "Make the accounts" }).find((b) => b.closest("form"))!);
    expect(await screen.findByText("Bir-Martalik-7Q")).toBeInTheDocument();
    expect(screen.getByText("You are signed in as installer.")).toBeInTheDocument();
    expect(calls.find((c) => c.path === "/api/setup/accounts")!.body)
      .toEqual({ username: "installer", name: "", password: "o'rnatuvchi-parol-1" });
    await userEvent.click(screen.getByRole("button", { name: "Done" }));
    expect(window.sessionStorage.getItem("agentco-token")).toBeNull();                 // the key has done its work
    expect(reload).toHaveBeenCalled();
  });
});

describe("language", () => {
  it("speaks the server's language until the person chooses, and asks the server in it", async () => {
    const { calls } = fakeServer({
      "GET /api/auth/me": { body: STAFF },
      "GET /api/setup/overview": { body: overview(COMPANY, { lang: "uz" }) },
    });
    render(<SetupPage />);
    expect(await screen.findByText("Ishga tushirish")).toBeInTheDocument();
    expect(calls.some((c) => c.url === "/api/setup/overview?lang=uz")).toBe(true);
    await userEvent.click(screen.getByRole("button", { name: "English" }));
    expect(screen.getByText("Getting it running")).toBeInTheDocument();
    expect(window.localStorage.getItem("agentco-lang")).toBe("en");
  });
});
