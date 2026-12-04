/* The Web accounts view as the page runs in development: under React's StrictMode (main.tsx), which mounts every
   component, unmounts it and mounts it again at once — which must not count as closing your new password's dialog. */
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { StrictMode } from "react";
import { describe, expect, it, vi } from "vitest";
import { navigate } from "../../../lib/navigate";
import { FakeEventSource } from "../../../test/eventsource";
import { META, monitorServer } from "../../../test/monitor";
import type { Call, Routes } from "../../../test/server";
import { MonitorPage } from "../MonitorPage";
import type { AccountRow, RolesAnswer } from "./types";

function account(id: number, more: Partial<AccountRow>): AccountRow {
  return {
    id, username: `user${id}`, email: null, display_name: `User ${id}`, status: "active", must_change_password: false,
    failed_logins: 0, locked_until: null, password_changed_at: null, created_at: "2026-09-01T10:00:00+00:00",
    last_login_at: null, sessions: 1, roles: ["owner"], ...more,
  };
}

const USERS = [account(1, { display_name: "Test Owner", username: "owner" }), account(5, { display_name: "Aziz Karimov" })];
const ROLES: RolesAnswer = {
  roles: [{ key: "owner", name: "Owner", description: "Everything.", builtin: true, permissions: ["*"], members: 2 }],
  permissions: { "users.manage": "Manage web accounts and their roles" },
};

const reads = (calls: Call[]) => calls.filter((c) => c.method === "GET" && c.path === "/api/auth/users").length;
const row = (name: string) => within(within(document.getElementById("accounts-page")!).getByText(name).closest("tr")!);
const dialog = () => within(screen.getByRole("dialog"));

async function openStrict(routes: Routes) {
  window.history.replaceState(null, "", "/#accounts");
  FakeEventSource.install();
  const to = vi.spyOn(navigate, "to").mockImplementation(() => {});
  const server = monitorServer({ "GET /api/auth/roles": { body: ROLES }, ...routes });
  render(<StrictMode><MonitorPage /></StrictMode>);
  await screen.findByText(META.company);
  await screen.findByText("Aziz Karimov");
  return { ...server, to };
}

describe("the Web accounts view under StrictMode", () => {
  it("keeps your own new password on screen, and sends you to sign in only once it is closed", async () => {
    let signedIn = true;
    const { calls, to } = await openStrict({
      "GET /api/auth/users": () => (signedIn
        ? { body: { users: USERS } }
        : { status: 401, body: { error: "Sign in first.", code: "auth.required" } }),
      "POST /api/auth/users/1/password": () => {
        signedIn = false;
        return { body: { temporary_password: "mine-2345-6789-abcd" } };
      },
    });
    const before = reads(calls);
    await userEvent.click(row("Test Owner").getByRole("button", { name: "Reset password" }));
    await userEvent.click(dialog().getByRole("button", { name: "Make a one-time password" }));
    expect(await dialog().findByText("mine-2345-6789-abcd")).toHaveAttribute("id", "temp-pw");
    await act(async () => { await new Promise((done) => setTimeout(done, 30)); });
    expect(reads(calls)).toBe(before);
    expect(to).not.toHaveBeenCalled();
    expect(screen.getByRole("dialog")).toBeInTheDocument();

    await userEvent.click(dialog().getByRole("button", { name: "Done" }));
    await waitFor(() => expect(to).toHaveBeenCalledWith("/login?next=%2F"));
    expect(reads(calls)).toBe(before + 1);
  });
});
