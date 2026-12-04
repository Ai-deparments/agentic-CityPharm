/* The Spreadsheets view as the page runs in development: under React's StrictMode (main.tsx), which mounts every
   component, unmounts it and mounts it again — the view's first reading and the Columns dialog's first preview are
   asked twice, and the guards kept in refs must be set up again for the answers to show. */
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { StrictMode } from "react";
import { describe, expect, it, vi } from "vitest";
import { navigate } from "../../../lib/navigate";
import { FakeEventSource } from "../../../test/eventsource";
import { META, monitorServer } from "../../../test/monitor";
import type { Call } from "../../../test/server";
import { MonitorPage } from "../MonitorPage";
import { CHECK, overview, preview } from "./fixtures";

const byId = (id: string) => document.getElementById(id)!;
const card = (label: string) => screen.getByText(label, { selector: ".sys-name b" }).closest("article")!;

describe("the Spreadsheets view under StrictMode", () => {
  it("reads the page, opens Columns with the saved mapping once, and shows the answers", async () => {
    window.history.replaceState(null, "", "/#sheets");
    FakeEventSource.install();
    vi.spyOn(navigate, "to").mockImplementation(() => {});
    const { calls } = monitorServer({
      "GET /api/data/sheets": { body: overview() },
      "POST /api/data/sheets/preview": (call: Call) => ({ body: { ...preview(), file: (call.body as { file: string }).file } }),
      "POST /api/data/sheets/check": { body: CHECK },
    });
    render(<StrictMode><MonitorPage /></StrictMode>);
    await screen.findByText(META.company);
    await screen.findByText(/Sales, stock or prices kept in Excel/);
    const reads = calls.filter((c) => c.method === "GET" && c.path === "/api/data/sheets");
    expect(reads.length).toBeLessThanOrEqual(2);
    expect(document.querySelectorAll("#sheets-page .sheet-card")).toHaveLength(4);

    await userEvent.click(within(card("Sales")).getByRole("button", { name: "Check" }));
    await waitFor(() => expect(card("Sales").querySelector(".sheet-out .sheet-sum")).toHaveTextContent("Read 1 row"));

    await userEvent.click(within(card("Sales")).getByRole("button", { name: "Columns" }));
    await waitFor(() => expect(byId("sheet-table")).toBeInTheDocument());
    const previews = calls.filter((c) => c.method === "POST" && c.path === "/api/data/sheets/preview");
    expect(previews.length).toBeGreaterThanOrEqual(1);
    expect(previews.length).toBeLessThanOrEqual(2);
    expect(document.querySelectorAll("#sheet-map .sh-step")).toHaveLength(1);
    expect(document.querySelectorAll("#sheet-table")).toHaveLength(1);
    expect((byId("map-revenue") as HTMLSelectElement).value).toBe("Tushum");
    expect(byId("sheet-status")).toBeEmptyDOMElement();
    await waitFor(() => expect(byId("sheet-drop")).toHaveFocus());
    expect(byId("sheet-save")).toBeEnabled();

    await userEvent.click(byId("sheet-try"));                // the dialog's own guards work after the second mount
    await waitFor(() => expect(byId("sheet-result").querySelector(".sheet-sum")).toHaveTextContent("Read 1 row"));
  });
});
