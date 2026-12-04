/* The Web accounts view in the real page, against a pretend server: what it shows for a company's accounts and roles,
   when it reads them, what it says when it cannot, and exactly what each action sends — in English and in Uzbek. */
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { OWNER, renderMonitor, VIEWER } from "../../../test/monitor";
import type { Call, Routes } from "../../../test/server";
import type { AccountRow, RolesAnswer } from "./types";

/* ------------------------------------------------------------------ a company's accounts and roles */

function account(id: number, more: Partial<AccountRow>): AccountRow {
  return {
    id, username: `user${id}`, email: null, display_name: `User ${id}`, status: "active", must_change_password: false,
    failed_logins: 0, locked_until: null, password_changed_at: null, created_at: "2026-09-01T10:00:00+00:00",
    last_login_at: null, sessions: 0, roles: ["viewer"], ...more,
  };
}

// META.now is 2026-10-08 09:00 UTC; the company's clock is Asia/Tashkent (UTC+5). The signed-in owner is account 1.
const USERS: AccountRow[] = [
  account(1, { username: "owner", email: "owner@demo.uz", display_name: "Test Owner", roles: ["owner"],
    last_login_at: "2026-10-08T08:45:00+00:00", sessions: 1 }),
  account(5, { username: "aziz.k", display_name: "Aziz Karimov", roles: ["admin"],
    last_login_at: "2026-10-01T06:00:00.123456+00:00", sessions: 2 }),
  account(9, { username: "kassa", email: "kassa@demo.uz", display_name: "Kassa Burger", roles: ["auditor"] }),
  account(7, { username: "dilnoza", display_name: "Dilnoza", status: "disabled", roles: ["viewer"] }),
];

const ADMIN = ["agents.ask", "agents.manage", "company.edit", "monitor.view", "people.manage", "settings.manage", "settings.view"];

function rolesIn(lang: string): RolesAnswer {
  return {
    roles: [
      { key: "owner", name: "Owner", description: "Everything.", builtin: true, permissions: ["*"], members: 1 },
      { key: "admin", name: "Administrator", description: "Runs the company: monitoring, …", builtin: true,
        permissions: ADMIN, members: 1 },
      { key: "viewer", name: "Viewer", description: "Reads.", builtin: true, permissions: ["monitor.view"], members: 1234 },
      { key: "auditor", name: "Auditor", description: "Reads the back office", builtin: false,
        permissions: ["backoffice.view", "monitor.view"], members: 1 },
    ],
    permissions: lang === "uz"
      ? { "monitor.view": "Monitoringni ko'rish", "users.manage": "Veb akkauntlarni boshqarish" }
      : { "monitor.view": "See the monitor", "users.manage": "Manage web accounts and their roles" },
  };
}

const langOf = (call: Call) => new URL(call.url, "http://page").searchParams.get("lang") || "";

function routes(extra: Routes = {}): Routes {
  return {
    "GET /api/auth/users": { body: { users: USERS } },
    "GET /api/auth/roles": (call) => ({ body: rolesIn(langOf(call)) }),
    ...extra,
  };
}

async function open(extra: Routes = {}, hash = "#accounts") {
  const page = await renderMonitor(hash, routes(extra));
  await page$().findByText("Aziz Karimov");
  return page;
}

const page$ = () => within(document.getElementById("accounts-page")!);
const table = () => within(document.querySelector<HTMLElement>("#accounts-page table")!);
const row = (name: string) => within(table().getByText(name).closest("tr")!);
const dialog = () => within(screen.getByRole("dialog"));
const reads = (calls: Call[]) => calls.filter((c) => c.method === "GET" && c.path === "/api/auth/users").length;
const posts = (calls: Call[]) => calls.filter((c) => c.method === "POST");
const buttons = (r: ReturnType<typeof row>) => r.getAllByRole("button").map((b) => b.textContent);
const NO_SERVER = "The server did not answer. Check the connection, then try again.";

/** Show another address, as a link or Back would. */
function go(hash: string) {
  act(() => {
    window.history.pushState(null, "", `/${hash}`);
    window.dispatchEvent(new PopStateEvent("popstate"));
  });
}

/** Hold the answers to requests whose address starts with `prefix` (only the next one, with `once`) until the returned
 *  function lets them through. The server answers at once (and the call is recorded); the page gets it later. */
function hold(prefix: string, once = false): () => Promise<void> {
  const real = globalThis.fetch;
  let release!: () => void;
  let used = false;
  const gate = new Promise<void>((resolve) => { release = resolve; });
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const answer = real(input, init);
    if (String(input).startsWith(prefix) && !(once && used)) {
      used = true;
      await gate;
    }
    return answer;
  }));
  return async () => {
    await act(async () => {
      release();
      await gate;
    });
  };
}

function clipboard() {
  const writeText = vi.fn(async (_text: string) => undefined);
  Object.defineProperty(window.navigator, "clipboard", { value: { writeText }, configurable: true });
  return writeText;
}

/* ------------------------------------------------------------------ what it shows */

describe("the web accounts view: what it shows", () => {
  it("reads the accounts and the roles together, the roles in the page's language", async () => {
    const { calls } = await open();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Web accounts");
    expect(calls.filter((c) => c.path === "/api/auth/users").map((c) => [c.method, c.url]))
      .toEqual([["GET", "/api/auth/users"]]);                                 // without a language, as before
    expect(calls.filter((c) => c.path === "/api/auth/roles").map((c) => [c.method, c.url]))
      .toEqual([["GET", "/api/auth/roles?lang=en"]]);
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("shows every account: who, roles, status, last sign-in, sessions and what can be done", async () => {
    await open();
    expect(page$().getByText("4 people")).toHaveClass("count");
    expect(page$().getByRole("button", { name: "Add account" })).toHaveAttribute("id", "add-account");
    expect(page$().getByRole("button", { name: "Add account" })).toHaveClass("btn", "primary");
    expect(table().getAllByRole("columnheader").map((th) => th.textContent))
      .toEqual(["Name", "Role", "Departments", "Status", "Last sign-in", "Signed in", ""]);
    expect(table().getByRole("columnheader", { name: "Signed in" })).toHaveClass("r");

    // the server's order, kept
    expect(table().getAllByRole("row").slice(1).map((tr) => tr.getAttribute("data-user"))).toEqual(["1", "5", "9", "7"]);

    // yourself: "you" after your name, your role and your password (no sign out or disable of your own account)
    const me = row("Test Owner");
    const name = table().getByText("Test Owner");
    expect(name.tagName).toBe("B");
    expect(name.textContent).toBe("Test Owner you");
    expect(within(name).getByText("you")).toHaveClass("chip");
    expect(me.getByText("owner · owner@demo.uz").tagName).toBe("SMALL");
    expect(me.getByText("Owner")).toHaveClass("chip", "owner");
    expect(me.getByText("active")).toHaveAttribute("class", "chip");
    const recent = me.getByText("15 min ago");
    expect(recent).toHaveAttribute("title", "8 Oct 2026, 13:45:00");
    expect(recent.tagName).toBe("SPAN");
    expect(me.getByRole("cell", { name: "1" })).toHaveClass("r");
    expect(buttons(me)).toEqual(["Role", "Departments", "Reset password"]);
    expect(table().getByText("Test Owner").closest("tr")).not.toHaveClass("disabled");

    // someone signed in on two devices
    const aziz = row("Aziz Karimov");
    expect(aziz.getByText("aziz.k")).toBeInTheDocument();
    expect(aziz.getByText("AK")).toHaveClass("av", "sm");
    expect(aziz.getByText("AK").style.getPropertyValue("--c")).toMatch(/^#[0-9a-f]{6}$/);
    expect(aziz.getByText("Administrator")).toHaveClass("chip", "admin");
    expect(aziz.getByText("1 Oct")).toHaveAttribute("title", "1 Oct 2026, 11:00:00");   // a week ago: the day
    expect(aziz.getByRole("cell", { name: "2" })).toHaveClass("r");
    expect(buttons(aziz)).toEqual(["Role", "Departments", "Reset password", "Sign out", "Disable"]);
    expect(aziz.getByRole("button", { name: "Disable" })).toHaveClass("btn", "small", "danger");
    expect(aziz.getByRole("button", { name: "Role" })).toHaveAttribute("class", "btn small");
    expect(aziz.getAllByRole("button").map((b) => b.getAttribute("data-act"))).toEqual(["role", "departments", "reset", "signout", "disable"]);
    expect(aziz.getByRole("button", { name: "Role" }).closest("div")).toHaveClass("row-actions");

    // never signed in, no session: no sign out; a custom role by the server's name, without a class of its own
    const kassa = row("Kassa Burger");
    expect(kassa.getByText("never")).toBeInTheDocument();
    expect(kassa.getByText("kassa · kassa@demo.uz")).toBeInTheDocument();
    expect(kassa.getByText("Auditor")).toHaveAttribute("class", "chip");
    expect(kassa.getByRole("cell", { name: "0" })).toHaveClass("r");
    expect(buttons(kassa)).toEqual(["Role", "Departments", "Reset password", "Disable"]);

    // disabled: dimmed, a red chip, and Enable (its role and password can still be changed)
    const dilnoza = row("Dilnoza");
    expect(table().getByText("Dilnoza").closest("tr")).toHaveClass("disabled");
    expect(dilnoza.getByText("disabled")).toHaveClass("chip", "off");
    expect(dilnoza.getByText("Viewer")).toHaveClass("chip", "viewer");
    expect(buttons(dilnoza)).toEqual(["Role", "Departments", "Reset password", "Enable"]);
    expect(dilnoza.getByRole("button", { name: "Enable" })).toHaveAttribute("class", "btn small");
    expect(dilnoza.getByRole("button", { name: "Enable" })).toHaveAttribute("data-act", "enable");
  });

  it("shows every role with what it allows, and every permission", async () => {
    await open();
    const panel = within(page$().getByRole("heading", { name: "Roles and what they allow" }).closest(".panel") as HTMLElement);
    expect(panel.getByText(/A role is a set of permissions/)).toHaveClass("lead");
    const [roles, perms] = Array.from(document.querySelectorAll<HTMLElement>("#accounts-page .perm-list"));
    const cards = Array.from(roles.querySelectorAll<HTMLElement>(".perm"));
    expect(cards.map((c) => c.querySelector("b")!.textContent)).toEqual(["Owner", "Administrator", "Viewer", "Auditor"]);

    const owner = within(cards[0]);
    expect(cards[0].textContent).toMatch(/^Owner 1/);                        // the name, a space, the members' chip
    expect(owner.getByText("1")).toHaveClass("chip");
    expect(owner.getByText("Everything, web accounts and their roles included, except switching departments and agents on and off (the installer does that)")).toHaveClass("note");   // the page's
    expect(Array.from(cards[0].querySelectorAll(".chips code")).map((c) => c.textContent)).toEqual(["*"]);
    expect(within(cards[1]).getByText("Monitoring, test questions, company data, settings, bot users and staff")).toBeInTheDocument();
    expect(Array.from(cards[1].querySelectorAll(".chips code")).map((c) => c.textContent)).toEqual(ADMIN);
    expect(within(cards[2]).getByText("1,234")).toHaveClass("chip");
    expect(within(cards[3]).getByText("Reads the back office")).toHaveClass("note");                    // the server's

    expect(page$().getByText("Permissions")).toHaveClass("section-title");
    const permCards = Array.from(perms.querySelectorAll<HTMLElement>(".perm"));
    expect(permCards.map((c) => [c.querySelector("code")!.textContent, c.querySelector("div")!.textContent])).toEqual([
      ["monitor.view", "See the monitor"], ["users.manage", "Manage web accounts and their roles"],
    ]);
  });

  it("gives a custom role's chip no class of its own, and names a role it does not know by its key", async () => {
    await renderMonitor("#accounts", routes({
      "GET /api/auth/users": { body: { users: [account(3, { display_name: "Odd One", roles: ["constructor", "modal-back", "toast"] })] } },
    }));
    const odd = within((await page$().findByText("Odd One")).closest("tr")!);
    for (const key of ["constructor", "modal-back", "toast"]) expect(odd.getByText(key)).toHaveAttribute("class", "chip");
    expect(page$().getByText("1 person")).toHaveClass("count");
  });

  it("shows only the headings when there are no accounts and no roles; a new account then asks for a viewer", async () => {
    const { calls } = await renderMonitor("#accounts", routes({
      "GET /api/auth/users": { body: { users: [] } },
      "GET /api/auth/roles": { body: { roles: [], permissions: {} } },
      "POST /api/auth/users": { status: 400, body: { error: "No such role: viewer. The roles: owner, admin, viewer.", code: "role.unknown" } },
    }));
    expect(await page$().findByText("0 people")).toBeInTheDocument();
    expect(table().getAllByRole("row")).toHaveLength(1);
    for (const list of document.querySelectorAll("#accounts-page .perm-list")) expect(list).toBeEmptyDOMElement();

    await userEvent.click(page$().getByRole("button", { name: "Add account" }));
    expect(dialog().queryAllByRole("radio")).toEqual([]);
    await userEvent.type(dialog().getByLabelText("Name"), "Nodira");
    await userEvent.type(dialog().getByLabelText("User name"), "nodira");
    await userEvent.clear(dialog().getByLabelText("Password"));
    await userEvent.type(dialog().getByLabelText("Password"), "my-pass-1234");
    await userEvent.click(dialog().getByRole("button", { name: "Add" }));
    expect(await dialog().findByRole("alert")).toHaveTextContent("No such role: viewer.");
    expect(posts(calls)[0].body).toEqual({ display_name: "Nodira", username: "nodira", password: "my-pass-1234", roles: ["viewer"] });
  });

  it("keeps the last sign-in up to date while the page is open", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true, toFake: ["setInterval", "clearInterval", "Date"] });
    try {
      // the KPIs (read every minute) neither set the clock nor re-draw the page: only the view's own tick can
      await open({ "GET /api/monitor/stats": { status: 500, body: { error: "the server could not answer" } } });
      expect(row("Test Owner").getByText("15 min ago")).toBeInTheDocument();
      await act(async () => {
        vi.advanceTimersByTime(10 * 60 * 1000);
      });
      expect(row("Test Owner").getByText("25 min ago")).toHaveAttribute("title", "8 Oct 2026, 13:45:00");
    } finally {
      vi.useRealTimers();
    }
  });
});

/* ------------------------------------------------------------------ when it reads, and when it cannot */

describe("the web accounts view: reading", () => {
  it("shows a skeleton the first time; later visits keep the table until the new answer", async () => {
    const { calls } = await renderMonitor("#live", routes());
    let release = hold("/api/auth/users");
    go("#accounts");
    await waitFor(() => expect(document.querySelectorAll("#accounts-page .panel .sk")).toHaveLength(3));
    expect(document.querySelector("#accounts-page .sk.l1")).not.toBeNull();
    expect(document.querySelectorAll("#accounts-page .sk.l3")).toHaveLength(2);
    await release();
    expect(await page$().findByText("Aziz Karimov")).toBeInTheDocument();
    expect(document.querySelector("#accounts-page .sk")).toBeNull();

    go("#live");
    release = hold("/api/auth/users");
    go("#accounts");
    await waitFor(() => expect(reads(calls)).toBe(2));
    expect(document.querySelector("#accounts-page .sk")).toBeNull();
    expect(page$().getByText("Aziz Karimov")).toBeInTheDocument();
    await release();
  });

  it("reads again on every visit and on a new range in the address, not on the same address again", async () => {
    const { calls } = await open();
    expect(reads(calls)).toBe(1);
    go("#live");
    go("#accounts");
    await waitFor(() => expect(reads(calls)).toBe(2));
    act(() => { window.dispatchEvent(new HashChangeEvent("hashchange")); });
    go("#accounts");                                                           // the address it already shows
    expect(reads(calls)).toBe(2);
    go("#accounts?range=7d");
    await waitFor(() => expect(reads(calls)).toBe(3));
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Web accounts");
  });

  it("is not there for someone who may not manage accounts", async () => {
    const { calls } = await renderMonitor("#accounts", routes(), VIEWER);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Questions and answers");
    expect(calls.some((c) => c.path.startsWith("/api/auth/users") || c.path === "/api/auth/roles")).toBe(false);
    expect(document.getElementById("accounts-page")).toBeNull();
  });

  it("says why the accounts cannot be read, without a skeleton under it, and tries again on the next visit", async () => {
    let n = 0;
    const { calls } = await renderMonitor("#accounts", routes({
      "GET /api/auth/users": () => (++n === 1
        ? { status: 503, body: { error: "The company has no database yet, so web accounts cannot be kept.", code: "auth.no_db" } }
        : { body: { users: USERS } }),
    }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("The monitor can’t read the company’s data right now");
    expect(alert).toHaveTextContent("The company has no database yet, so web accounts cannot be kept.");
    expect(document.getElementById("accounts-page")).toBeEmptyDOMElement();

    go("#live");
    const release = hold("/api/auth/users");
    go("#accounts");
    await waitFor(() => expect(reads(calls)).toBe(2));
    expect(document.querySelectorAll("#accounts-page .sk")).toHaveLength(3);          // reading again
    await release();
    expect(await page$().findByText("Aziz Karimov")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("fails as a whole when only the roles cannot be read", async () => {
    await renderMonitor("#accounts", routes({
      "GET /api/auth/roles": { status: 403, body: { error: "Your account has no access to this.", code: "auth.forbidden" } },
    }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Your account has no access to this.");
    expect(document.querySelector("#accounts-page table")).toBeNull();
  });

  it("says so when the server does not answer at all", async () => {
    await renderMonitor("#accounts", routes({
      "GET /api/auth/users": () => { throw new TypeError("Failed to fetch"); },
    }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("The monitor can’t read the company’s data right now");
    expect(alert).toHaveTextContent(NO_SERVER);
  });

  it("sends someone whose session ended to sign in, with no banner", async () => {
    const { to } = await renderMonitor("#accounts", routes({
      "GET /api/auth/users": { status: 401, body: { error: "Sign in first.", code: "auth.required" } },
    }));
    await waitFor(() => expect(to).toHaveBeenCalledWith("/login?next=%2F"));
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("keeps the table when a reload fails, and takes the banner off when one works", async () => {
    let n = 0;
    const { calls } = await open({
      "GET /api/auth/users": () => (++n === 2
        ? { status: 500, body: { error: "the server could not answer" } }
        : { body: { users: USERS } }),
    });
    go("#live");
    go("#accounts");
    expect(await screen.findByRole("alert")).toHaveTextContent("the server could not answer");
    expect(page$().getByText("Aziz Karimov")).toBeInTheDocument();
    go("#live");
    expect(screen.queryByRole("alert")).toBeNull();                            // a view's banner shows only on it
    go("#accounts");
    await waitFor(() => expect(reads(calls)).toBe(3));
    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
  });

  it("shows only the latest load's answer when two overlap", async () => {
    let n = 0;
    const { calls } = await open({
      "GET /api/auth/users": () => {
        n += 1;
        if (n === 2) return { body: { users: [account(40, { display_name: "Old Answer" })] } };
        if (n === 3) return { body: { users: [...USERS, account(41, { display_name: "New Answer" })] } };
        return { body: { users: USERS } };
      },
    });
    const release = hold("/api/auth/users", true);                          // the second load answers late
    go("#live");
    go("#accounts");
    go("#live");
    go("#accounts");
    await waitFor(() => expect(reads(calls)).toBe(3));
    expect(await page$().findByText("New Answer")).toBeInTheDocument();
    await release();
    expect(page$().queryByText("Old Answer")).toBeNull();
    expect(page$().getByText("New Answer")).toBeInTheDocument();
  });
});

/* ------------------------------------------------------------------ adding an account */

describe("the web accounts view: adding an account", () => {
  it("adds an account and shows its one-time password once, under the name the server kept", async () => {
    const writeText = clipboard();
    const { calls } = await open({
      "POST /api/auth/users": {
        body: { user: { ...account(12, { display_name: "Nodira Yusupova", username: "nodira" }) },
          temporary_password: "abcd-efgh-jkmn-pqrs" },
      },
    });
    await userEvent.click(page$().getByRole("button", { name: "Add account" }));
    expect(dialog().getByRole("heading", { level: 3 })).toHaveTextContent("Add a web account");
    expect(dialog().getByText(/^They sign in with the user name and this password/)).toHaveClass("lead");
    const name = dialog().getByLabelText("Name");
    expect(name).toHaveFocus();
    expect(name).toHaveAttribute("type", "text");
    expect(name).toHaveAttribute("maxlength", "200");
    expect(name).toBeRequired();
    expect(name).toHaveAttribute("autocomplete", "off");
    expect(name).toHaveAttribute("spellcheck", "false");
    expect(name).toHaveAttribute("id", "na-name");
    expect(name.closest("label")).toHaveClass("field-row");
    const username = dialog().getByLabelText("User name");
    expect(username).toHaveAttribute("maxlength", "63");
    expect(username).toHaveAttribute("autocapitalize", "none");
    expect(username).toBeRequired();
    const pw = dialog().getByLabelText("Password") as HTMLInputElement;
    expect(pw.value).toMatch(/^[a-z2-9]{4}-[a-z2-9]{4}-[a-z2-9]{4}$/);                        // a strong suggestion
    expect(pw).toBeRequired();
    expect(pw).toHaveAttribute("minlength", "8");
    expect(dialog().queryByLabelText("E-mail (optional)")).toBeNull();
    const suggested = pw.value;
    await userEvent.click(dialog().getByRole("button", { name: "Suggest" }));
    expect(pw.value).not.toBe(suggested);                                                    // a new one each press
    const radios = dialog().getAllByRole("radio");
    expect(radios.map((r) => (r as HTMLInputElement).value)).toEqual(["owner", "admin", "viewer", "auditor"]);
    expect(dialog().getAllByRole("radio", { checked: true }).map((r) => (r as HTMLInputElement).value)).toEqual(["viewer"]);
    expect(dialog().getByRole("radio", { name: /Viewer/ }).closest("label")).toHaveClass("role-opt");
    expect(dialog().getByText("The monitor only").tagName).toBe("SMALL");
    expect(dialog().getByText("Reads the back office")).toBeInTheDocument();             // a custom role: the server's
    expect(dialog().getByRole("button", { name: "Add" })).toHaveClass("btn", "primary");

    await userEvent.type(name, "  Nodira   Yusupova ");
    await userEvent.type(username, "Nodira");
    await userEvent.clear(pw);
    await userEvent.type(pw, "nodira-2026");
    await userEvent.click(dialog().getByRole("radio", { name: /Administrator/ }));
    await userEvent.click(dialog().getByRole("button", { name: "Add" }));

    expect(await dialog().findByRole("heading", { name: "Account ready" })).toBeInTheDocument();
    const sent = posts(calls);
    expect(sent).toHaveLength(1);
    expect(sent[0].url).toBe("/api/auth/users?lang=en");
    expect(sent[0].headers["x-csrf-token"]).toBe("csrf-1");
    expect(sent[0].headers["content-type"]).toBe("application/json");
    expect(sent[0].body).toEqual({ display_name: "  Nodira   Yusupova ", username: "Nodira", password: "nodira-2026", roles: ["admin"] });

    expect(dialog().getByText(/^Give Nodira Yusupova their user name and this password/)).toHaveClass("lead");
    expect(document.getElementById("temp-pw")).toHaveTextContent("nodira-2026");             // the password that was set
    expect(document.getElementById("temp-pw")!.closest(".secret")).not.toBeNull();
    expect(dialog().getByRole("button", { name: "Done" })).toHaveFocus();
    expect(dialog().getByRole("button", { name: "Done" })).toHaveClass("btn", "primary");
    await waitFor(() => expect(reads(calls)).toBe(2));                         // the table is read again

    const copy = dialog().getByRole("button", { name: "Copy" });
    expect(copy).toHaveAttribute("id", "copy-temp");
    await userEvent.click(copy);
    expect(writeText).toHaveBeenCalledWith("nodira-2026");
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Copied"));
    await userEvent.click(dialog().getByRole("button", { name: "Done" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.queryByText("nodira-2026")).toBeNull();
  });

  it("says nothing when the password cannot be copied (it stays on screen)", async () => {
    const writeText = clipboard();
    writeText.mockRejectedValueOnce(new Error("not allowed"));
    await open({ "POST /api/auth/users/5/password": { body: { temporary_password: "wxyz-2345-6789-abcd" } } });
    await userEvent.click(row("Aziz Karimov").getByRole("button", { name: "Reset password" }));
    await userEvent.click(dialog().getByRole("button", { name: "Make a one-time password" }));
    await userEvent.click(await dialog().findByRole("button", { name: "Copy" }));
    expect(writeText).toHaveBeenCalledWith("wxyz-2345-6789-abcd");
    await act(async () => {});
    expect(screen.getByRole("status").textContent).toBe("");
    expect(document.getElementById("temp-pw")).toHaveTextContent("wxyz-2345-6789-abcd");
  });

  it("keeps the add dialog, and what was typed, when the server refuses", async () => {
    const { calls } = await open({
      "POST /api/auth/users": { status: 400, body: { error: "That user name is taken.", code: "user.taken" } },
    });
    await userEvent.click(page$().getByRole("button", { name: "Add account" }));
    await userEvent.type(dialog().getByLabelText("Name"), "Aziz");
    await userEvent.type(dialog().getByLabelText("User name"), "aziz.k");
    await userEvent.clear(dialog().getByLabelText("Password"));
    await userEvent.type(dialog().getByLabelText("Password"), "aziz-parol-1");
    await userEvent.click(dialog().getByRole("button", { name: "Add" }));
    const alert = await dialog().findByRole("alert");
    expect(alert).toHaveTextContent("That user name is taken.");
    expect(alert).toHaveClass("banner", "bad", "modal-error");
    expect(dialog().getByLabelText("User name")).toHaveValue("aziz.k");
    expect(dialog().getByLabelText("Password")).toHaveValue("aziz-parol-1");               // what was typed is kept
    expect(dialog().getByRole("button", { name: "Add" })).toBeEnabled();
    expect(posts(calls).map((c) => c.body)).toEqual([
      { display_name: "Aziz", username: "aziz.k", password: "aziz-parol-1", roles: ["viewer"] },
    ]);
    expect(reads(calls)).toBe(1);
    await userEvent.click(dialog().getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("asks for a role when the company has no viewer role to start from", async () => {
    const roles = rolesIn("en");
    const { calls } = await open({
      "GET /api/auth/roles": { body: { ...roles, roles: roles.roles.filter((r) => r.key !== "viewer") } },
      "POST /api/auth/users": { body: { user: account(12, { display_name: "Nodira" }), temporary_password: "abcd-efgh-jkmn-pqrs" } },
    });
    await userEvent.click(page$().getByRole("button", { name: "Add account" }));
    expect(dialog().queryAllByRole("radio", { checked: true })).toEqual([]);
    await userEvent.type(dialog().getByLabelText("Name"), "Nodira");
    await userEvent.type(dialog().getByLabelText("User name"), "nodira");
    await userEvent.clear(dialog().getByLabelText("Password"));
    await userEvent.type(dialog().getByLabelText("Password"), "nodira-2026");
    await userEvent.click(dialog().getByRole("button", { name: "Add" }));
    expect(posts(calls)).toEqual([]);                                          // the browser asks for one first
    await userEvent.click(dialog().getByRole("radio", { name: /Auditor/ }));
    await userEvent.click(dialog().getByRole("button", { name: "Add" }));
    expect(await dialog().findByRole("heading", { name: "Account ready" })).toBeInTheDocument();
    expect(posts(calls).map((c) => c.body)).toEqual([
      { display_name: "Nodira", username: "nodira", password: "nodira-2026", roles: ["auditor"] },
    ]);
  });
});

/* ------------------------------------------------------------------ an account's role, password, sessions, status */

describe("the web accounts view: changing an account", () => {
  it("changes an account's role, saying why when refused", async () => {
    let refuse = true;
    const { calls } = await open({
      "POST /api/auth/users/5": () => (refuse
        ? { status: 400, body: { error: "That would leave the company without an owner who can sign in.", code: "owner.last" } }
        : { body: { user: account(5, { roles: ["viewer"] }) } }),
    });
    const button = row("Aziz Karimov").getByRole("button", { name: "Role" });
    await userEvent.click(button);
    expect(dialog().getByRole("heading", { level: 3 })).toHaveTextContent("Role of Aziz Karimov");
    expect(dialog().queryByText(/./, { selector: "p.lead" })).toBeNull();               // no sentence under it
    expect(dialog().getAllByRole("radio", { checked: true }).map((r) => (r as HTMLInputElement).value)).toEqual(["admin"]);
    expect(dialog().getByRole("button", { name: "Save" })).toHaveFocus();
    await userEvent.click(dialog().getByText("Viewer"));
    await userEvent.click(dialog().getByRole("button", { name: "Save" }));
    expect(await dialog().findByRole("alert")).toHaveTextContent("That would leave the company without an owner");
    expect(reads(calls)).toBe(1);

    refuse = false;
    await userEvent.click(dialog().getByRole("button", { name: "Save" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    const sent = posts(calls);
    expect(sent.map((c) => [c.url, c.body])).toEqual([
      ["/api/auth/users/5?lang=en", { roles: ["viewer"] }], ["/api/auth/users/5?lang=en", { roles: ["viewer"] }],
    ]);
    expect(sent.every((c) => c.headers["x-csrf-token"] === "csrf-1")).toBe(true);
    await waitFor(() => expect(reads(calls)).toBe(2));
    expect(row("Aziz Karimov").getByRole("button", { name: "Role" })).toHaveFocus();   // back where it was
  });

  it("asks for a role when the account has none, instead of sending none", async () => {
    const { calls } = await open({
      "GET /api/auth/users": { body: { users: [...USERS, account(8, { display_name: "No Role", roles: [] })] } },
      "POST /api/auth/users/8": { body: { user: null } },
    });
    await userEvent.click(row("No Role").getByRole("button", { name: "Role" }));
    expect(dialog().queryAllByRole("radio", { checked: true })).toEqual([]);
    await userEvent.click(dialog().getByRole("button", { name: "Save" }));
    expect(posts(calls)).toEqual([]);
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    await userEvent.click(dialog().getByText("Auditor"));
    await userEvent.click(dialog().getByRole("button", { name: "Save" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(posts(calls).map((c) => c.body)).toEqual([{ roles: ["auditor"] }]);
  });

  it("gives an account of several roles one role, as before: the last of them in the roles' order", async () => {
    const { calls } = await open({
      "GET /api/auth/users": { body: { users: [...USERS, account(8, { display_name: "Two Hats", roles: ["admin", "owner"] })] } },
      "POST /api/auth/users/8": { body: { user: account(8, { roles: ["admin"] }) } },
    });
    expect(row("Two Hats").getAllByText(/^(Administrator|Owner)$/).map((chip) => chip.className))
      .toEqual(["chip admin", "chip owner"]);
    await userEvent.click(row("Two Hats").getByRole("button", { name: "Role" }));
    expect(dialog().getAllByRole("radio", { checked: true }).map((r) => (r as HTMLInputElement).value)).toEqual(["admin"]);
    await userEvent.click(dialog().getByRole("button", { name: "Save" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(posts(calls).map((c) => c.body)).toEqual([{ roles: ["admin"] }]);
  });

  it("resets a password after asking, and shows the new one-time password until it is closed", async () => {
    const { calls } = await open({ "POST /api/auth/users/5/password": { body: { temporary_password: "wxyz-2345-6789-abcd" } } });
    await userEvent.click(row("Aziz Karimov").getByRole("button", { name: "Reset password" }));
    expect(dialog().getByRole("heading", { level: 3 })).toHaveTextContent("Reset the password of Aziz Karimov?");
    expect(dialog().getByText(/^They are signed out everywhere and get a one-time password/)).toHaveClass("lead");
    const goButton = dialog().getByRole("button", { name: "Make a one-time password" });
    expect(goButton).toHaveClass("btn", "primary");
    expect(goButton).toHaveAttribute("type", "submit");
    expect(goButton).toHaveFocus();
    expect(dialog().getByRole("button", { name: "Cancel" })).toHaveAttribute("type", "button");
    await userEvent.click(goButton);
    expect(await dialog().findByText("wxyz-2345-6789-abcd")).toHaveAttribute("id", "temp-pw");
    expect(dialog().getByText(/^Give it to Aziz Karimov privately/)).toBeInTheDocument();
    const sent = posts(calls);
    expect(sent.map((c) => [c.url, c.body])).toEqual([["/api/auth/users/5/password?lang=en", {}]]);
    expect(sent[0].headers["x-csrf-token"]).toBe("csrf-1");
    await waitFor(() => expect(reads(calls)).toBe(2));

    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.queryByText("wxyz-2345-6789-abcd")).toBeNull();               // kept nowhere
  });

  it("keeps the reset dialog when the server refuses", async () => {
    const { calls } = await open({
      "POST /api/auth/users/9/password": { status: 400, body: { error: "A password must not contain the user name or e-mail.", code: "pw.personal" } },
    });
    await userEvent.click(row("Kassa Burger").getByRole("button", { name: "Reset password" }));
    await userEvent.click(dialog().getByRole("button", { name: "Make a one-time password" }));
    expect(await dialog().findByRole("alert")).toHaveTextContent("A password must not contain the user name or e-mail.");
    expect(dialog().getByRole("heading", { level: 3 })).toHaveTextContent("Reset the password of Kassa Burger?");
    expect(dialog().getByRole("button", { name: "Make a one-time password" })).toBeEnabled();
    expect(posts(calls).map((c) => c.url)).toEqual(["/api/auth/users/9/password?lang=en"]);
    expect(reads(calls)).toBe(1);
  });

  it("disables an account after asking, with a red button, and says why when refused", async () => {
    let refuse = true;
    const { calls } = await open({
      "POST /api/auth/users/5": () => (refuse
        ? { status: 400, body: { error: "That would leave the company without an owner who can sign in.", code: "owner.last" } }
        : { body: { user: account(5, { status: "disabled" }) } }),
    });
    await userEvent.click(row("Aziz Karimov").getByRole("button", { name: "Disable" }));
    expect(dialog().getByRole("heading", { level: 3 })).toHaveTextContent("Disable Aziz Karimov?");
    expect(dialog().getByText(/^They are signed out at once and cannot sign in until enabled again/)).toHaveClass("lead");
    const goButton = dialog().getByRole("button", { name: "Disable" });
    expect(goButton).toHaveAttribute("class", "btn danger");
    await userEvent.click(goButton);
    expect(await dialog().findByRole("alert")).toHaveTextContent("without an owner who can sign in");
    expect(reads(calls)).toBe(1);
    refuse = false;
    await userEvent.click(goButton);
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    const sent = posts(calls);
    expect(sent.map((c) => [c.url, c.body])).toEqual([
      ["/api/auth/users/5?lang=en", { status: "disabled" }], ["/api/auth/users/5?lang=en", { status: "disabled" }],
    ]);
    expect(sent.every((c) => c.headers["x-csrf-token"] === "csrf-1")).toBe(true);
    await waitFor(() => expect(reads(calls)).toBe(2));
  });

  it("signs an account out everywhere at once, and says how many devices", async () => {
    let ended = 2;
    const { calls } = await open({ "POST /api/auth/users/5/signout": () => ({ body: { ended } }) });
    await userEvent.click(row("Aziz Karimov").getByRole("button", { name: "Sign out" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Signed out of 2 devices"));
    const sent = posts(calls);
    expect(sent.map((c) => [c.url, c.body])).toEqual([["/api/auth/users/5/signout?lang=en", {}]]);
    expect(sent[0].headers["x-csrf-token"]).toBe("csrf-1");
    expect(sent[0].headers["content-type"]).toBe("application/json");
    await waitFor(() => expect(reads(calls)).toBe(2));
    ended = 1;
    await userEvent.click(row("Aziz Karimov").getByRole("button", { name: "Sign out" }));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Signed out of 1 device"));
    expect(screen.getByRole("status").textContent).toBe("Signed out of 1 device");
  });

  it("says in a toast when signing out does not reach the server", async () => {
    const { calls } = await open({ "POST /api/auth/users/5/signout": () => { throw new TypeError("Failed to fetch"); } });
    await userEvent.click(row("Aziz Karimov").getByRole("button", { name: "Sign out" }));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent(NO_SERVER));
    expect(reads(calls)).toBe(1);
  });

  it("enables a disabled account at once, and says why when refused", async () => {
    let refuse = false;
    const { calls } = await open({
      "POST /api/auth/users/7": () => (refuse
        ? { status: 403, body: { error: "This request did not come from this site's own page.", code: "auth.csrf" } }
        : { body: { user: account(7, {}) } }),
    });
    await userEvent.click(row("Dilnoza").getByRole("button", { name: "Enable" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    await waitFor(() => expect(reads(calls)).toBe(2));
    const sent = posts(calls);
    expect(sent.map((c) => [c.url, c.body])).toEqual([["/api/auth/users/7?lang=en", { status: "active" }]]);
    expect(sent[0].headers["x-csrf-token"]).toBe("csrf-1");
    refuse = true;
    await userEvent.click(row("Dilnoza").getByRole("button", { name: "Enable" }));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("This request did not come from this site's own page."));
    expect(reads(calls)).toBe(2);
  });

  it("lets a quick action run once at a time", async () => {
    const { calls } = await open({ "POST /api/auth/users/5/signout": { body: { ended: 2 } } });
    const release = hold("/api/auth/users/5/signout");
    const button = row("Aziz Karimov").getByRole("button", { name: "Sign out" });
    await userEvent.click(button);
    expect(button).toBeDisabled();
    await userEvent.click(button);
    await release();
    await waitFor(() => expect(row("Aziz Karimov").getByRole("button", { name: "Sign out" })).toBeEnabled());
    expect(posts(calls)).toHaveLength(1);
  });

  it("closes only its own dialog when its answer comes after another was opened", async () => {
    const { calls } = await open({ "POST /api/auth/users/5": { body: { user: account(5, {}) } } });
    const release = hold("/api/auth/users/5");
    await userEvent.click(row("Aziz Karimov").getByRole("button", { name: "Role" }));
    await userEvent.click(dialog().getByRole("button", { name: "Save" }));
    await userEvent.keyboard("{Escape}");
    await userEvent.click(page$().getByRole("button", { name: "Add account" }));
    await release();
    await waitFor(() => expect(reads(calls)).toBe(2));                        // its own work still done
    expect(dialog().getByRole("heading", { level: 3 })).toHaveTextContent("Add a web account");
  });

  it("closes only its own dialog when disabling answers after another was opened", async () => {
    const { calls } = await open({ "POST /api/auth/users/5": { body: { user: account(5, { status: "disabled" }) } } });
    const release = hold("/api/auth/users/5");
    await userEvent.click(row("Aziz Karimov").getByRole("button", { name: "Disable" }));
    await userEvent.click(dialog().getByRole("button", { name: "Disable" }));
    await userEvent.keyboard("{Escape}");
    await userEvent.click(page$().getByRole("button", { name: "Add account" }));
    await release();
    await waitFor(() => expect(reads(calls)).toBe(2));                        // its own work still done
    expect(dialog().getByRole("heading", { level: 3 })).toHaveTextContent("Add a web account");
    expect(posts(calls).map((c) => [c.url, c.body])).toEqual([["/api/auth/users/5?lang=en", { status: "disabled" }]]);
  });

  it("still shows a reset's one-time password when it comes after its dialog was closed and another opened", async () => {
    const { calls } = await open({ "POST /api/auth/users/5/password": { body: { temporary_password: "late-2345-6789-abcd" } } });
    const release = hold("/api/auth/users/5/password");
    await userEvent.click(row("Aziz Karimov").getByRole("button", { name: "Reset password" }));
    await userEvent.click(dialog().getByRole("button", { name: "Make a one-time password" }));
    await userEvent.keyboard("{Escape}");
    await userEvent.click(row("Kassa Burger").getByRole("button", { name: "Role" }));
    await release();
    expect(await dialog().findByRole("heading", { name: "One-time password" })).toBeInTheDocument();
    expect(document.getElementById("temp-pw")).toHaveTextContent("late-2345-6789-abcd");
    expect(dialog().getByText(/^Give it to Aziz Karimov privately/)).toBeInTheDocument();
    await waitFor(() => expect(reads(calls)).toBe(2));
  });

  it("still shows a new account's one-time password when it comes after its dialog was closed", async () => {
    const { calls } = await open({
      "POST /api/auth/users": { body: { user: account(12, { display_name: "Nodira" }), temporary_password: "late-abcd-efgh-jkmn" } },
    });
    await userEvent.click(page$().getByRole("button", { name: "Add account" }));
    await userEvent.type(dialog().getByLabelText("Name"), "Nodira");
    await userEvent.type(dialog().getByLabelText("User name"), "nodira");
    const pw = (dialog().getByLabelText("Password") as HTMLInputElement).value;             // the suggested password
    const release = hold("/api/auth/users", true);                           // only the new account's answer
    await userEvent.click(dialog().getByRole("button", { name: "Add" }));
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).toBeNull();
    await release();
    expect(await dialog().findByRole("heading", { name: "Account ready" })).toBeInTheDocument();
    expect(document.getElementById("temp-pw")).toHaveTextContent(pw);
    expect(dialog().getByText(/^Give Nodira their user name and this password/)).toBeInTheDocument();
    await waitFor(() => expect(reads(calls)).toBe(2));
    expect(posts(calls)).toHaveLength(1);
  });

  it("resets your own password too, keeps it on screen, and only once it is closed sends you to sign in", async () => {
    let signedIn = true;
    const { calls, to } = await open({
      "GET /api/auth/users": () => (signedIn
        ? { body: { users: USERS } }
        : { status: 401, body: { error: "Sign in first.", code: "auth.required" } }),
      "POST /api/auth/users/1/password": () => {
        signedIn = false;                                                    // every session of the account ends: this one too
        return { body: { temporary_password: "mine-2345-6789-abcd" } };
      },
    });
    await userEvent.click(row("Test Owner").getByRole("button", { name: "Reset password" }));
    expect(dialog().getByRole("heading", { level: 3 })).toHaveTextContent("Reset the password of Test Owner?");
    await userEvent.click(dialog().getByRole("button", { name: "Make a one-time password" }));
    expect(await dialog().findByText("mine-2345-6789-abcd")).toHaveAttribute("id", "temp-pw");
    expect(dialog().getByRole("button", { name: "Copy" })).toHaveAttribute("id", "copy-temp");
    expect(posts(calls).map((c) => [c.url, c.body])).toEqual([["/api/auth/users/1/password?lang=en", {}]]);
    await act(async () => { await new Promise((done) => setTimeout(done, 30)); });
    expect(reads(calls)).toBe(1);                       // not read while it is on screen: that read would leave the page
    expect(to).not.toHaveBeenCalled();
    expect(document.getElementById("temp-pw")).toHaveTextContent("mine-2345-6789-abcd");

    await userEvent.click(dialog().getByRole("button", { name: "Done" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    await waitFor(() => expect(to).toHaveBeenCalledWith("/login?next=%2F"));   // to sign in with it
    expect(reads(calls)).toBe(2);
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("shows your own new password even when it comes after the dialog was closed, and Escape then sends you to sign in", async () => {
    let signedIn = true;
    const { calls, to } = await open({
      "GET /api/auth/users": () => (signedIn
        ? { body: { users: USERS } }
        : { status: 401, body: { error: "Sign in first.", code: "auth.required" } }),
      "POST /api/auth/users/1/password": () => {
        signedIn = false;
        return { body: { temporary_password: "mine-late-6789-abcd" } };
      },
    });
    const release = hold("/api/auth/users/1/password");
    await userEvent.click(row("Test Owner").getByRole("button", { name: "Reset password" }));
    await userEvent.click(dialog().getByRole("button", { name: "Make a one-time password" }));
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).toBeNull();
    await release();
    expect(await dialog().findByRole("heading", { name: "One-time password" })).toBeInTheDocument();
    expect(document.getElementById("temp-pw")).toHaveTextContent("mine-late-6789-abcd");
    await act(async () => { await new Promise((done) => setTimeout(done, 30)); });
    expect(reads(calls)).toBe(1);
    expect(to).not.toHaveBeenCalled();

    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).toBeNull();
    await waitFor(() => expect(to).toHaveBeenCalledWith("/login?next=%2F"));
    expect(reads(calls)).toBe(2);
  });

  it("sends someone whose session ended to sign in when an action finds out", async () => {
    const { to } = await open({ "POST /api/auth/users/7": { status: 401, body: { error: "Sign in first.", code: "auth.required" } } });
    await userEvent.click(row("Dilnoza").getByRole("button", { name: "Enable" }));
    await waitFor(() => expect(to).toHaveBeenCalledWith("/login?next=%2F"));
  });

  it("knows who is signed in by account id", async () => {
    await renderMonitor("#accounts", routes(), { ...OWNER, id: 5 });
    await page$().findByText("Aziz Karimov");
    expect(row("Aziz Karimov").getByText("you")).toBeInTheDocument();
    expect(buttons(row("Aziz Karimov"))).toEqual(["Role", "Departments", "Reset password"]);
    expect(row("Test Owner").queryByText("you")).toBeNull();
    expect(buttons(row("Test Owner"))).toEqual(["Role", "Departments", "Reset password", "Sign out", "Disable"]);
  });
});

/* ------------------------------------------------------------------ the departments an account sees */

describe("the web accounts view: departments", () => {
  const limited = USERS.map((u) => (u.id === 9 ? { ...u, departments: ["hr", "bi"] } : u));

  it("shows every account's departments: All, or the names of the ones it is limited to", async () => {
    await renderMonitor("#accounts", routes({ "GET /api/auth/users": { body: { users: limited } } }));
    await page$().findByText("Aziz Karimov");
    expect(row("Aziz Karimov").getByText("All")).toHaveClass("chip");
    expect(row("Kassa Burger").getByText("HR")).toHaveClass("chip");
    expect(row("Kassa Burger").getByText("Analytics")).toHaveClass("chip");
    expect(row("Kassa Burger").queryByText("All")).toBeNull();
  });

  it("limits an account to the departments ticked, and back to every department; none ticked is not sent", async () => {
    const { calls } = await open({ "POST /api/auth/users/5": { body: { user: account(5, {}) } } });
    await userEvent.click(row("Aziz Karimov").getByRole("button", { name: "Departments" }));
    expect(dialog().getByRole("heading", { level: 3 })).toHaveTextContent("Departments Aziz Karimov sees");
    const only = dialog().getByRole("checkbox", { name: /Only some departments/ });
    expect(only).not.toBeChecked();
    expect(dialog().queryByRole("checkbox", { name: "HR" })).toBeNull();
    await userEvent.click(only);
    expect(dialog().getAllByRole("checkbox").map((c) => c.getAttribute("value"))).toEqual([null, "leadership", "bi", "hr"]);
    await userEvent.click(dialog().getByRole("button", { name: "Save" }));
    expect(await dialog().findByRole("alert")).toHaveTextContent("Tick at least one department");
    expect(posts(calls)).toEqual([]);
    await userEvent.click(dialog().getByRole("checkbox", { name: "HR" }));
    await userEvent.click(dialog().getByRole("button", { name: "Save" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(posts(calls).map((c) => [c.path, c.body])).toEqual([["/api/auth/users/5", { departments: ["hr"] }]]);

    await userEvent.click(row("Aziz Karimov").getByRole("button", { name: "Departments" }));
    await userEvent.click(dialog().getByRole("button", { name: "Save" }));            // unticked: every department
    await waitFor(() => expect(posts(calls)).toHaveLength(2));
    expect(posts(calls)[1].body).toEqual({ departments: null });
  });

  it("opens with the account's own departments ticked", async () => {
    await renderMonitor("#accounts", routes({ "GET /api/auth/users": { body: { users: limited } } }));
    await page$().findByText("Kassa Burger");
    await userEvent.click(row("Kassa Burger").getByRole("button", { name: "Departments" }));
    expect(dialog().getByRole("checkbox", { name: /Only some departments/ })).toBeChecked();
    expect(dialog().getAllByRole("checkbox", { checked: true }).map((c) => c.getAttribute("value"))).toEqual([null, "bi", "hr"]);
  });

  it("adds an account limited to some departments", async () => {
    const { calls } = await open({ "POST /api/auth/users": { body: { user: account(12, { display_name: "Kadr" }),
      temporary_password: "abcd-efgh-jkmn-pqrs" } } });
    await userEvent.click(page$().getByRole("button", { name: "Add account" }));
    await userEvent.type(dialog().getByLabelText("Name"), "Kadr");
    await userEvent.type(dialog().getByLabelText("User name"), "kadr");
    const pw = (dialog().getByLabelText("Password") as HTMLInputElement).value;             // the suggested password
    await userEvent.click(dialog().getByRole("checkbox", { name: /Only some departments/ }));
    await userEvent.click(dialog().getByRole("checkbox", { name: "HR" }));
    await userEvent.click(dialog().getByRole("button", { name: "Add" }));
    await screen.findByRole("heading", { name: "Account ready" });
    expect(posts(calls)[0].body).toEqual({ display_name: "Kadr", username: "kadr", password: pw, roles: ["viewer"],
      departments: ["hr"] });
  });
});

/* ------------------------------------------------------------------ language */

describe("the web accounts view: Uzbek", () => {
  it("switches to Uzbek, reading both lists again for the server's words (the roles in Uzbek)", async () => {
    const { calls } = await open({ "POST /api/auth/users/5": { body: { user: account(5, {}) } } });
    expect(page$().getByText("See the monitor")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Veb akkauntlar");
    expect(await page$().findByText("Monitoringni ko'rish")).toBeInTheDocument();     // the server's, in Uzbek
    expect(page$().queryByText("See the monitor")).toBeNull();
    expect(calls.filter((c) => c.path === "/api/auth/users" || c.path === "/api/auth/roles").map((c) => c.url)).toEqual([
      "/api/auth/users", "/api/auth/roles?lang=en", "/api/auth/users", "/api/auth/roles?lang=uz",
    ]);

    expect(page$().getByText("4 kishi")).toBeInTheDocument();
    expect(table().getAllByRole("columnheader").map((th) => th.textContent))
      .toEqual(["Ism", "Rol", "Bo‘limlar", "Holat", "Oxirgi kirish", "Kirgan", ""]);
    expect(row("Test Owner").getByText("siz")).toHaveClass("chip");
    expect(row("Test Owner").getByText("Egasi")).toHaveClass("chip", "owner");
    expect(row("Test Owner").getByText("faol")).toHaveAttribute("class", "chip");
    expect(row("Test Owner").getByText("15 daqiqa oldin")).toHaveAttribute("title", "8-okt 2026, 13:45:00");
    expect(row("Aziz Karimov").getByText("1-okt")).toBeInTheDocument();
    expect(buttons(row("Aziz Karimov"))).toEqual(["Rol", "Bo‘limlar", "Parolni tiklash", "Chiqarish", "O‘chirish"]);
    expect(row("Kassa Burger").getByText("hech qachon")).toBeInTheDocument();
    expect(row("Kassa Burger").getByText("Auditor")).toBeInTheDocument();              // a custom role: the server's name
    expect(row("Dilnoza").getByText("o‘chirilgan")).toHaveClass("chip", "off");
    expect(row("Dilnoza").getByText("Kuzatuvchi")).toBeInTheDocument();
    expect(row("Dilnoza").getByRole("button", { name: "Yoqish" })).toBeInTheDocument();
    expect(page$().getByRole("heading", { name: "Rollar va ular nimaga ruxsat beradi" })).toBeInTheDocument();
    expect(page$().getByText(/^Rol — ruxsatlar to‘plami/)).toHaveClass("lead");
    expect(page$().getByText("Hamma narsa, jumladan veb akkauntlar va ularning rollari; faqat bo‘limlar va agentlarni yoqish-o‘chirish bundan mustasno (buni o‘rnatuvchi qiladi)")).toHaveClass("note");
    expect(page$().getByText("Ruxsatlar")).toHaveClass("section-title");
    expect(page$().getByRole("button", { name: "Akkaunt qo‘shish" })).toBeInTheDocument();

    await userEvent.click(row("Aziz Karimov").getByRole("button", { name: "Rol" }));
    expect(dialog().getByRole("heading", { level: 3 })).toHaveTextContent("Aziz Karimov roli");
    expect(dialog().getByText("Monitoring, sinov savollari, kompaniya ma’lumotlari, sozlamalar, bot foydalanuvchilari va xodimlar")).toBeInTheDocument();
    expect(dialog().getByRole("button", { name: "Bekor qilish" })).toBeInTheDocument();
    await userEvent.click(dialog().getByRole("button", { name: "Saqlash" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(posts(calls).map((c) => c.url)).toEqual(["/api/auth/users/5?lang=uz"]);
  });

  it("speaks Uzbek in every dialog and toast", async () => {
    window.localStorage.setItem("agentco-lang", "uz");
    const { calls } = await renderMonitor("#accounts", routes({
      "GET /api/auth/users": { body: { users: USERS.slice(0, 2) } },
      "POST /api/auth/users": { body: { user: account(12, { display_name: "Nodira" }), temporary_password: "abcd-efgh-jkmn-pqrs" } },
      "POST /api/auth/users/5/signout": { body: { ended: 1 } },
      "POST /api/auth/users/5/password": { status: 400, body: { error: "Parolda foydalanuvchi nomi yoki e-pochta bo'lmasligi kerak.", code: "pw.personal" } },
    }));
    await page$().findByText("Aziz Karimov");
    expect(page$().getByText("Monitoringni ko'rish")).toBeInTheDocument();
    expect(calls.find((c) => c.path === "/api/auth/users")!.url).toBe("/api/auth/users");
    expect(calls.find((c) => c.path === "/api/auth/roles")!.url).toBe("/api/auth/roles?lang=uz");

    await userEvent.click(page$().getByRole("button", { name: "Akkaunt qo‘shish" }));
    expect(dialog().getByRole("heading", { level: 3 })).toHaveTextContent("Veb akkaunt qo‘shish");
    expect(dialog().getByText(/^U foydalanuvchi nomi va shu parol/)).toHaveClass("lead");
    expect(dialog().getByText("Faqat monitoring")).toBeInTheDocument();
    await userEvent.type(dialog().getByLabelText("Ism"), "Nodira");
    await userEvent.type(dialog().getByLabelText("Foydalanuvchi nomi"), "nodira");
    expect(dialog().queryByLabelText("E-pochta (ixtiyoriy)")).toBeNull();
    expect(dialog().getByLabelText("Parol")).toBeRequired();
    await userEvent.click(dialog().getByRole("button", { name: "Qo‘shish" }));
    expect(await dialog().findByRole("heading", { name: "Akkaunt tayyor" })).toBeInTheDocument();
    expect(dialog().getByText(/^Nodiraga uning foydalanuvchi nomi va shu parolni/)).toBeInTheDocument();
    expect(dialog().getByRole("button", { name: "Nusxa" })).toBeInTheDocument();
    expect(posts(calls)[0].url).toBe("/api/auth/users?lang=uz");
    await userEvent.click(dialog().getByRole("button", { name: "Tayyor" }));

    await userEvent.click(row("Aziz Karimov").getByRole("button", { name: "Parolni tiklash" }));
    expect(dialog().getByRole("heading", { level: 3 })).toHaveTextContent("Aziz Karimov parolini tiklaysizmi?");
    expect(dialog().getByText(/^U hamma joydan chiqariladi/)).toHaveClass("lead");
    await userEvent.click(dialog().getByRole("button", { name: "Bir martalik parol yaratish" }));
    expect(await dialog().findByRole("alert")).toHaveTextContent("Parolda foydalanuvchi nomi yoki e-pochta bo'lmasligi kerak.");
    expect(posts(calls)[1].url).toBe("/api/auth/users/5/password?lang=uz");
    await userEvent.click(dialog().getByRole("button", { name: "Bekor qilish" }));

    await userEvent.click(row("Aziz Karimov").getByRole("button", { name: "O‘chirish" }));
    expect(dialog().getByRole("heading", { level: 3 })).toHaveTextContent("Aziz Karimovni o‘chirasizmi?");
    expect(dialog().getByText(/^U darhol chiqariladi/)).toHaveClass("lead");
    await userEvent.click(dialog().getByRole("button", { name: "Bekor qilish" }));

    await userEvent.click(row("Aziz Karimov").getByRole("button", { name: "Chiqarish" }));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("1 ta qurilmadan chiqarildi"));
    expect(posts(calls)[2].url).toBe("/api/auth/users/5/signout?lang=uz");
    expect(page$().getByText("2 kishi")).toBeInTheDocument();
  });
});
