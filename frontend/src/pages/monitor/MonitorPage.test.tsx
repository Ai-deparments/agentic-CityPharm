import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { navigate } from "../../lib/navigate";
import { FakeEventSource } from "../../test/eventsource";
import { card, META, monitorServer, OPERATOR, renderMonitor, STATS, VIEWER } from "../../test/monitor";
import { MonitorPage } from "./MonitorPage";

const nav = () => within(document.getElementById("nav")!);

describe("the monitor's frame", () => {
  it("sends someone not signed in to the sign-in page, and back here after", async () => {
    window.history.replaceState(null, "", "/#people");
    FakeEventSource.install();
    const to = vi.spyOn(navigate, "to").mockImplementation(() => {});
    monitorServer({ "GET /api/auth/me": { status: 401, body: { error: "Sign in first.", code: "auth.required" } } });
    render(<MonitorPage />);
    await waitFor(() => expect(to).toHaveBeenCalledWith("/login?next=%2F"));
  });

  it("shows an owner every view, and the company's name", async () => {
    await renderMonitor();
    await userEvent.click(nav().getByRole("button", { name: "Manage" }));
    for (const name of ["Business", "Conversations", "People", "Bot users", "Groups", "Roles", "Insights", "Structure", "Accounts", "Connections",
      "Spreadsheets", "Knowledge", "Ask a test question", "Setup"]) {
      expect(nav().getByRole("link", { name: new RegExp(name) })).toBeInTheDocument();
    }
    expect(document.title).toBe("Demo Burger — Conversations");
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Questions and answers");
  });

  it("shows a viewer only what a viewer may see, and opens Live for a view they may not", async () => {
    await renderMonitor("#accounts", {}, VIEWER);
    expect(nav().queryByRole("link", { name: /Accounts/ })).toBeNull();
    expect(nav().queryByRole("link", { name: /Groups/ })).toBeNull();
    expect(nav().queryByRole("link", { name: /Connections/ })).toBeNull();
    expect(nav().queryByText("Data")).toBeNull();
    expect(nav().queryByRole("link", { name: /Ask a test question/ })).toBeNull();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Questions and answers");
  });

  it("warns the one-time key's holder that anyone with the key can open the page", async () => {
    await renderMonitor("#live", {}, OPERATOR);
    expect(screen.getByText(/Anyone with this page's key can open it/)).toBeInTheDocument();
    expect(nav().getByText("No web accounts yet")).toBeInTheDocument();
    expect(nav().queryByRole("link", { name: /Accounts/ })).toBeNull();
  });

  it("writes the range into the address and asks for that range's KPIs", async () => {
    const { calls } = await renderMonitor();
    await userEvent.click(screen.getByRole("button", { name: "7 days" }));
    expect(window.location.hash).toBe("#live?range=7d");
    await waitFor(() => expect(calls.some((c) => c.url === "/api/monitor/stats?range=7d")).toBe(true));
    expect(window.localStorage.getItem("agentco-range")).toBe("7d");
  });

  it("hides and shows the sidebar with the menu button on a wide window, remembered; a narrow one opens the drawer", async () => {
    let wide = true;
    const media = (query: string) => ({ matches: query.includes("min-width") ? wide : query.includes("reduce"), media: query,
      addEventListener: () => {}, removeEventListener: () => {}, addListener: () => {}, removeListener: () => {} });
    Object.defineProperty(window, "matchMedia", { configurable: true, writable: true, value: vi.fn(media) });
    try {
      await renderMonitor();
      const app = document.getElementById("app")!;
      const burger = document.getElementById("burger")!;
      expect(app).not.toHaveClass("nav-hidden");
      await userEvent.click(burger);
      expect(app).toHaveClass("nav-hidden");
      expect(app).not.toHaveClass("nav-open");
      expect(window.localStorage.getItem("agentco-nav-hidden")).toBe("1");
      await userEvent.click(burger);
      expect(app).not.toHaveClass("nav-hidden");
      expect(window.localStorage.getItem("agentco-nav-hidden")).toBeNull();
      wide = false;
      await userEvent.click(burger);
      expect(app).toHaveClass("nav-open");
      expect(app).not.toHaveClass("nav-hidden");
    } finally {
      delete (window as { matchMedia?: unknown }).matchMedia;
    }
  });

  it("follows the address: Back and links change the view", async () => {
    await renderMonitor();
    act(() => {
      window.history.pushState(null, "", "/#people");
      window.dispatchEvent(new PopStateEvent("popstate"));
    });
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("People");
  });

  it("counts what needs a look, for the range", async () => {
    await renderMonitor("#live", { "GET /api/monitor/stats": { body: { ...STATS, flagged: 3, refused: 1, failed: 0 } } });
    const flagged = await nav().findByRole("link", { name: /Needs a look/ });
    await waitFor(() => expect(within(flagged).getByText("3")).toHaveClass("count", "hot"));
    expect(within(nav().getByRole("link", { name: /Refused/ })).getByText("1")).not.toHaveClass("hot");
  });

  it("says whether the live stream is connected", async () => {
    const { stream } = await renderMonitor();
    await waitFor(() => expect(stream()).toBeDefined());
    expect(screen.getByText("Connecting…")).toBeInTheDocument();
    stream().open();
    expect(screen.getByText("Live", { selector: "#conn-text" })).toBeInTheDocument();
    stream().send({ type: "problem", message: "database is down" });
    expect(screen.getByText("Database unavailable")).toBeInTheDocument();
    expect(screen.getByText("Database unavailable").parentElement).toHaveAttribute("title", "database is down");
    stream().fail();
    expect(screen.getByText("Reconnecting…")).toBeInTheDocument();
  });

  it("counts the work in progress in the nav", async () => {
    const { stream } = await renderMonitor();
    await waitFor(() => expect(stream()).toBeDefined());
    stream().send({ type: "live", now: META.now, live: [
      { run: 1, message: 5, kind: "question", agent: "hr.hr", started: META.now, doing: { agent: "hr.hr", what: "thinking" }, steps: [] },
      { run: 2, message: null, kind: "schedule", agent: "bi.bi", started: META.now, doing: { agent: "bi.bi", what: "thinking" }, steps: [] },
    ] });
    expect(within(nav().getByRole("link", { name: /Conversations/ })).getByText("2")).toHaveClass("count", "live");
  });

  it("shows the KPIs' problem on every view, and a view's own only on that view", async () => {
    await renderMonitor("#live", { "GET /api/monitor/stats": { status: 503, body: { error: "db is down", code: "db" } } });
    expect(await screen.findByText("db is down")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("The monitor can’t read the company’s data right now");
  });

  it("switches the language of everything at once", async () => {
    await renderMonitor();
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Savol-javoblar");
    expect(nav().getByRole("link", { name: /Suhbatlar/ })).toBeInTheDocument();
    await userEvent.click(nav().getByRole("button", { name: "Boshqaruv" }));
    expect(nav().getByRole("link", { name: /Odamlar/ })).toBeInTheDocument();          // People: who asks the agents
    expect(nav().getAllByRole("link", { name: /Xodimlar/ }).map((a) => a.getAttribute("href"))).toContain("#staff");   // Staff (and HR's employees)
    expect(nav().getByRole("link", { name: /Tuzilma/ })).toBeInTheDocument();
    expect(document.documentElement.lang).toBe("uz");
    expect(window.localStorage.getItem("agentco-lang")).toBe("uz");
  });

  it("opens in the company's language when this browser chose none", async () => {
    await renderMonitor("#live", { "GET /api/monitor/meta": { body: { ...META, language: "uz" } } });
    await waitFor(() => expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Savol-javoblar"));
  });

  it("changes the password from the account menu, checking the two match first", async () => {
    const { calls } = await renderMonitor("#live", { "POST /api/auth/password": { body: { ok: true } } });
    await userEvent.click(screen.getByRole("button", { name: /Test Owner/ }));
    await userEvent.click(screen.getByRole("menuitem", { name: "Change password" }));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByLabelText("Current password")).toHaveFocus();
    await userEvent.type(within(dialog).getByLabelText("Current password"), "old password here");
    await userEvent.type(within(dialog).getByLabelText("New password"), "a new long password");
    await userEvent.type(within(dialog).getByLabelText("The same password again"), "a new long passwort");
    await userEvent.click(within(dialog).getByRole("button", { name: "Save" }));
    expect(within(dialog).getByRole("alert")).toHaveTextContent("The two passwords are not the same.");
    expect(calls.some((c) => c.path === "/api/auth/password")).toBe(false);
    await userEvent.clear(within(dialog).getByLabelText("The same password again"));
    await userEvent.type(within(dialog).getByLabelText("The same password again"), "a new long password");
    await userEvent.click(within(dialog).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    const sent = calls.find((c) => c.path === "/api/auth/password")!;
    expect(sent.body).toEqual({ current: "old password here", new: "a new long password" });
    expect(sent.headers["x-csrf-token"]).toBe("csrf-1");
    expect(sent.url).toContain("lang=en");
    expect(screen.getByRole("status")).toHaveTextContent("Password changed");
  });

  it("closes a dialog with Escape, then the menu, and signs out", async () => {
    const { to } = await renderMonitor("#live", { "POST /api/auth/logout": { body: { ok: true } } });
    await userEvent.click(screen.getByRole("button", { name: /Test Owner/ }));
    await userEvent.click(screen.getByRole("menuitem", { name: "Change password" }));
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: /Test Owner/ }));
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("menu")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: /Test Owner/ }));
    await userEvent.click(screen.getByRole("menuitem", { name: "Sign out" }));
    await waitFor(() => expect(to).toHaveBeenCalledWith("/login"));
  });

  it("puts the cursor in the search with /, and searching from any view shows Live", async () => {
    await renderMonitor("#people");
    await userEvent.keyboard("/");
    expect(screen.getByRole("searchbox", { name: /Search/ })).toHaveFocus();
    await userEvent.keyboard("un narxi{Enter}");
    expect(window.location.hash).toBe("#live?q=un+narxi");
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Questions and answers");
  });

  it("never gives an element a route's name as its id, so a menu link never scrolls the page", async () => {
    const { calls } = await renderMonitor();
    const routes = new Set(Array.from(document.querySelectorAll("a[href^='#']"))
      .map((a) => a.getAttribute("href")!.slice(1).split("?")[0]));
    for (const view of ["live", "people", "insights", "costs", "accounts", "connections", "knowledge", "sheets", "departments", "botusers",
      "groups", "roles"]) {
      expect(routes.has(view), view).toBe(true);
    }
    for (const view of routes) {                            // every view, once shown, with whatever it draws
      act(() => {
        window.history.pushState(null, "", `/#${view}`);
        window.dispatchEvent(new PopStateEvent("popstate"));
      });
    }
    await waitFor(() => expect(calls.length).toBeGreaterThan(5));
    const ids = new Set(Array.from(document.querySelectorAll("[id]")).map((el) => el.id));
    expect([...routes].filter((route) => ids.has(route))).toEqual([]);
  });
  it("keeps a view that breaks in its own box: the rest of the monitor goes on", async () => {
    const broken = card(7, { sources: [{ type: "system", calls: 1, errors: 0, cap: "pos", label: "Iiko", mode: "mock",
      tools: [null as unknown as string], demo: true }] });
    await renderMonitor("#live", { "GET /api/monitor/feed": { body: { items: [broken], next: null, now: META.now } } });
    const box = await within(document.getElementById("view-live")!).findByRole("alert");
    expect(box).toHaveTextContent("The monitor can’t read the company’s data right now");
    await userEvent.click(nav().getByRole("button", { name: "Manage" }));
    expect(nav().getByRole("link", { name: /People/ })).toBeInTheDocument();
    await userEvent.click(nav().getByRole("link", { name: /People/ }));
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("People");
  });

  it("waits for an open dialog to close before going to sign in (a one-time password stays on screen)", async () => {
    let signedOut = false;
    const { to, stream } = await renderMonitor("#live", {
      "GET /api/monitor/stats": () => (signedOut ? { status: 401, body: { error: "Sign in first.", code: "auth.required" } }
        : { body: STATS }),
    });
    await userEvent.click(screen.getByRole("button", { name: /Test Owner/ }));
    await userEvent.click(screen.getByRole("menuitem", { name: "Change password" }));
    signedOut = true;
    stream().send({ type: "ok" });                          // the KPIs are read again: 401
    await waitFor(() => expect(screen.getByRole("dialog")).toBeInTheDocument());
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(to).not.toHaveBeenCalled();
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(to).toHaveBeenCalledWith("/login?next=%2F"));
  });
});
