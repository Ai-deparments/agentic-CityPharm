/* The Bot users view as the page runs in development: under React's StrictMode (main.tsx), which mounts every component,
   unmounts it and mounts it again, so effects that keep state in refs must set it up again. */
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { StrictMode } from "react";
import { describe, expect, it, vi } from "vitest";
import { navigate } from "../../../lib/navigate";
import { FakeEventSource } from "../../../test/eventsource";
import { META, monitorServer } from "../../../test/monitor";
import type { Routes } from "../../../test/server";
import { MonitorPage } from "../MonitorPage";
import { PAGE, WAITING } from "./fixtures";

const page = () => document.getElementById("botusers-page")!;
const names = () => within(page()).queryAllByRole("article").map((r) => r.querySelector(".bu-name b")!.textContent);
const row = (name: string) => within(page()).getAllByRole("article")
  .find((r) => r.querySelector(".bu-name b")!.textContent === name)!;

async function openStrict(routes: Routes) {
  window.history.replaceState(null, "", "/#botusers");
  FakeEventSource.install();
  vi.spyOn(navigate, "to").mockImplementation(() => {});
  const server = monitorServer({ "GET /api/people": { body: PAGE }, ...routes });
  render(<StrictMode><MonitorPage /></StrictMode>);
  await screen.findByText(META.company);
  await waitFor(() => expect(page().querySelector("#bu-tabs")).not.toBeNull());
  return server;
}

describe("the Bot users view under StrictMode", () => {
  it("loads, shows the rows, and takes a change's page", async () => {
    const after = { ...PAGE, waiting: WAITING.slice(1), counts: { waiting: 2, members: 3, hidden: 1 } };
    const { calls } = await openStrict({ "POST /api/people/hide": { body: { message: "Hidden.", page: after } } });
    expect(names()).toEqual(["Aziz Karimov", "Aziz K", "@nodir"]);
    await userEvent.click(within(row("Aziz Karimov")).getByRole("button", { name: "Hide" }));
    await waitFor(() => expect(names()).toEqual(["Aziz K", "@nodir"]));
    expect(screen.getByRole("status")).toHaveTextContent("Hidden.");
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(1);
  });

  // Under StrictMode the dialog mounts twice: its refusal must still show, with its button usable again.
  it("shows a dialog's refusal in its red box", async () => {
    const refusal = "Someone is already called “Aziz K”.";
    await openStrict({ "POST /api/people/grant": { status: 409, body: { error: refusal, code: "people.name_taken" } } });
    await userEvent.click(within(row("Aziz K")).getByRole("button", { name: "Give access" }));
    const d = within(screen.getByRole("dialog"));
    await userEvent.click(d.getByRole("radio", { name: "Everyone: every department and agent" }));
    await userEvent.click(d.getByRole("button", { name: "Give access" }));
    await waitFor(() => expect(d.getByRole("alert")).toHaveTextContent(refusal));
    expect(d.getByRole("button", { name: "Give access" })).toBeEnabled();
  });
});
