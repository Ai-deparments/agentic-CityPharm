import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { navigate } from "../../lib/navigate";
import { deadServer, fakeServer, type Routes } from "../../test/server";
import { LoginPage } from "./LoginPage";

const STATE = { company: "Demo Burger", lang: "en", local: true, accounts: true, database: true, signed_in: false,
                must_change_password: false };
const ME = { realm: "staff", id: 1, name: "Egasi", username: "egasi", roles: ["owner"], permissions: ["monitor.view"],
             must_change_password: false, csrf: "csrf-1" };

function server(state: Partial<typeof STATE> = {}, more: Routes = {}) {
  return fakeServer({ "GET /api/auth/state": { body: { ...STATE, ...state } }, ...more });
}

let replace: ReturnType<typeof vi.spyOn>;
let to: ReturnType<typeof vi.spyOn>;
beforeEach(() => {
  replace = vi.spyOn(navigate, "replace").mockImplementation(() => {});
  to = vi.spyOn(navigate, "to").mockImplementation(() => {});
});

describe("signing in", () => {
  it("signs in with a user name and password, then goes where the person was headed", async () => {
    window.history.replaceState(null, "", "/login?next=/board");
    const { calls } = server({}, { "POST /api/auth/login": { body: ME } });
    render(<LoginPage />);
    await userEvent.type(await screen.findByLabelText("User name or e-mail"), "egasi");
    await userEvent.type(screen.getByLabelText("Password"), "plov-va-choy-har-kuni");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/board"));
    const login = calls.find((c) => c.path === "/api/auth/login")!;
    expect(login.url).toBe("/api/auth/login?lang=en");                  // refusals come back in the page's language
    expect(login.body).toEqual({ login: "egasi", password: "plov-va-choy-har-kuni" });
    expect(screen.getByText("Demo Burger")).toBeInTheDocument();
    expect(document.title).toBe("Demo Burger — Sign in");
  });

  it("says what the server said, empties the password and lets the person try again", async () => {
    server({}, { "POST /api/auth/login": { status: 401, body: { error: "Wrong user name or password.", code: "auth.bad" } } });
    render(<LoginPage />);
    await userEvent.type(await screen.findByLabelText("User name or e-mail"), "egasi");
    await userEvent.type(screen.getByLabelText("Password"), "taxmin");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Wrong user name or password.");
    expect(alert).toHaveClass("banner", "bad");
    expect(screen.getByLabelText("Password")).toHaveValue("");
    expect(screen.getByLabelText("Password")).toHaveFocus();
    expect(screen.getByRole("button", { name: "Sign in" })).toBeEnabled();
    expect(replace).not.toHaveBeenCalled();
  });

  it("shows a locked account or too many attempts as a warning", async () => {
    server({}, { "POST /api/auth/login": { status: 401, body: { error: "Locked for 15 minutes.", code: "auth.locked" } } });
    render(<LoginPage />);
    await userEvent.type(await screen.findByLabelText("User name or e-mail"), "egasi");
    await userEvent.type(screen.getByLabelText("Password"), "x");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveClass("banner", "warn");
  });

  it("shows the password on request and back, and warns about Caps Lock", async () => {
    server();
    render(<LoginPage />);
    const field = await screen.findByLabelText("Password");
    expect(field).toHaveAttribute("type", "password");
    await userEvent.click(screen.getByRole("button", { name: "Show" }));
    expect(field).toHaveAttribute("type", "text");
    expect(field).toHaveFocus();
    await userEvent.click(screen.getByRole("button", { name: "Hide" }));
    expect(field).toHaveAttribute("type", "password");
    await userEvent.type(field, "{CapsLock}A");
    expect(screen.getByText("Caps Lock is on")).toBeInTheDocument();
  });

  it("says the server did not answer when it does not", async () => {
    deadServer();
    render(<LoginPage />);
    expect(await screen.findByRole("alert")).toHaveTextContent("The server did not answer.");
    expect(screen.getByLabelText("User name or e-mail")).toBeInTheDocument();
  });
});

describe("a one-time password", () => {
  it("leads to choosing one's own, sent with the session's CSRF value; the two must match", async () => {
    window.history.replaceState(null, "", "/login?next=/setup");
    const { calls } = server({}, {
      "POST /api/auth/login": { body: { ...ME, must_change_password: true, csrf: "csrf-new" } },
      "POST /api/auth/password": { body: { ok: true } },
    });
    render(<LoginPage />);
    await userEvent.type(await screen.findByLabelText("User name or e-mail"), "yangi");
    await userEvent.type(screen.getByLabelText("Password"), "bir-martalik-parol-1");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("heading", { name: "Choose a new password" })).toBeInTheDocument();
    expect(screen.queryByLabelText("Current password")).not.toBeInTheDocument();     // it was just typed
    await userEvent.type(screen.getByLabelText("New password"), "endi-ozimniki-2026");
    await userEvent.type(screen.getByLabelText("The same password again"), "endi-ozimniki-2027");
    await userEvent.click(screen.getByRole("button", { name: "Save and continue" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The two passwords are not the same.");
    expect(calls.some((c) => c.path === "/api/auth/password")).toBe(false);
    await userEvent.clear(screen.getByLabelText("The same password again"));
    await userEvent.type(screen.getByLabelText("The same password again"), "endi-ozimniki-2026");
    await userEvent.click(screen.getByRole("button", { name: "Save and continue" }));
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/setup"));
    const change = calls.find((c) => c.path === "/api/auth/password")!;
    expect(change.headers["x-csrf-token"]).toBe("csrf-new");
    expect(change.body).toEqual({ current: "bir-martalik-parol-1", new: "endi-ozimniki-2026" });
  });

  it("asks for the current password when the person arrives already signed in with it", async () => {
    server({ signed_in: true, must_change_password: true },
           { "GET /api/auth/me": { body: { ...ME, must_change_password: true } } });
    render(<LoginPage />);
    expect(await screen.findByLabelText("Current password")).toBeInTheDocument();
  });
});

describe("what the page says instead of a form", () => {
  it("tells how the owner's account is made when there is none yet", async () => {
    server({ accounts: false });
    render(<LoginPage />);
    expect(await screen.findByRole("heading", { name: "No web accounts yet" })).toBeInTheDocument();
    expect(screen.getByText("./bin/agentco users seed")).toBeInTheDocument();
    expect(screen.queryByLabelText("Password")).not.toBeInTheDocument();
  });

  it("lets the one-time key's holder continue while the company has no database", async () => {
    window.history.replaceState(null, "", "/login?next=/setup");
    server({ database: false, accounts: false });
    render(<LoginPage />);
    expect(await screen.findByRole("link", { name: "Continue" })).toHaveAttribute("href", "/setup");
  });

  it("goes straight on for someone signed in already", async () => {
    window.history.replaceState(null, "", "/login?next=/board");
    server({ signed_in: true }, { "GET /api/auth/me": { body: ME } });
    render(<LoginPage />);
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/board"));
  });

  it("names the page an account may not open, and signs out for another account", async () => {
    window.history.replaceState(null, "", "/login?denied=/setup");
    const { calls } = server({ signed_in: true }, {
      "GET /api/auth/me": { body: ME },
      "POST /api/auth/logout": { body: { ok: true } },
    });
    render(<LoginPage />);
    expect(await screen.findByText("Your account can't open the setup page. Ask the owner for the role you need."))
      .toBeInTheDocument();
    expect(screen.getByText("Signed in as Egasi")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open the monitor" })).toHaveAttribute("href", "/");
    await userEvent.click(screen.getByRole("button", { name: "Sign in as someone else" }));
    await waitFor(() => expect(to).toHaveBeenCalledWith("/login"));
    expect(calls.find((c) => c.path === "/api/auth/logout")!.headers["x-csrf-token"]).toBe("csrf-1");
  });
});

describe("the one-time key", () => {
  it("moves from the address into this tab only, goes as a header, and is forgotten once signed in", async () => {
    window.history.replaceState(null, "", "/login#t=one-time-key");
    const { calls } = server({}, { "POST /api/auth/login": { body: ME } });
    render(<LoginPage />);
    await screen.findByLabelText("User name or e-mail");
    expect(window.location.hash).toBe("");
    expect(window.sessionStorage.getItem("agentco-token")).toBe("one-time-key");
    expect(window.localStorage.getItem("agentco-token")).toBeNull();
    expect(calls[0].headers["x-agentco-token"]).toBe("one-time-key");
    await userEvent.type(screen.getByLabelText("User name or e-mail"), "egasi");
    await userEvent.type(screen.getByLabelText("Password"), "plov-va-choy-har-kuni");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    await waitFor(() => expect(replace).toHaveBeenCalled());
    expect(window.sessionStorage.getItem("agentco-token")).toBeNull();
  });
});

describe("language and theme", () => {
  it("speaks the server's language until the person chooses, and remembers the choice", async () => {
    server({ lang: "uz" });
    render(<LoginPage />);
    expect(await screen.findByRole("heading", { name: "Kirish" })).toBeInTheDocument();
    expect(document.documentElement.lang).toBe("uz");
    await userEvent.click(screen.getByRole("button", { name: "English" }));
    expect(screen.getByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    expect(window.localStorage.getItem("agentco-lang")).toBe("en");
  });

  it("moves through the system's theme, dark and light, and remembers it", async () => {
    server();
    render(<LoginPage />);
    const button = await screen.findByRole("button", { name: "Light or dark" });
    await userEvent.click(button);
    expect(document.documentElement.dataset.theme).toBe("dark");
    await userEvent.click(button);
    expect(document.documentElement.dataset.theme).toBe("light");
    expect(window.localStorage.getItem("agentco-theme")).toBe("light");
    await userEvent.click(button);
    expect(document.documentElement.dataset.theme).toBeUndefined();
    expect(window.localStorage.getItem("agentco-theme")).toBeNull();
  });
});
