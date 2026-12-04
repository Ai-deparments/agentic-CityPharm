/* The dialogs as `npm run dev` runs them: under StrictMode (main.tsx), which mounts, unmounts and mounts again every
   component once, so a "still open" flag kept only in an effect's cleanup would say "closed" from the start and the
   dialog would never show a refusal nor enable Save again. */
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { StrictMode, type ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";
import { ApiError } from "../../../lib/api";
import { MonitorContext, type Monitor } from "../context";
import { makeFormat } from "../format";
import { texts } from "../texts";
import { ConnectDialog } from "./ConnectDialog";
import { IIKO, REPORT } from "./fixtures";
import { SwitchDialog } from "./SwitchDialog";

/** A dialog under StrictMode, with the page's texts and a server that answers `post`. */
function strictly(node: ReactNode, post: (path: string, body: unknown) => Promise<unknown>) {
  const t = texts.en;
  const monitor = {
    lang: "en", t, f: makeFormat("en", t, null, Date.now),
    server: { get: vi.fn(), post: vi.fn(post), upload: vi.fn() },
    toast: vi.fn(), closeModal: vi.fn(),
  };
  render(
    <StrictMode>
      <MonitorContext.Provider value={monitor as unknown as Monitor}>{node}</MonitorContext.Provider>
    </StrictMode>,
  );
  return monitor;
}

const refuse = (message: string, status = 404, code = "data.no_system") => async () => {
  throw new ApiError(message, status, code);
};

describe("the Change system dialog under StrictMode", () => {
  it("shows a refusal and lets Save be pressed again", async () => {
    const onDone = vi.fn();
    const monitor = strictly(<SwitchDialog sys={IIKO} onDone={onDone} />, refuse("This company does not use the system 'billz'."));
    const save = screen.getByRole("button", { name: "Save" });
    await userEvent.click(screen.getByRole("radio", { name: /Billz/ }));
    await userEvent.click(save);
    expect(await screen.findByRole("alert")).toHaveTextContent("This company does not use the system 'billz'.");
    expect(save).toBeEnabled();
    expect(monitor.closeModal).not.toHaveBeenCalled();
    expect(onDone).not.toHaveBeenCalled();
    expect(monitor.server.post).toHaveBeenCalledWith("/api/data/connections/switch", { capability: "pos", connector: "billz" }, "en");
  });

  it("shows the red box for a refusal that says nothing", async () => {
    strictly(<SwitchDialog sys={IIKO} onDone={() => {}} />, refuse("", 504, ""));
    const save = screen.getByRole("button", { name: "Save" });
    await userEvent.click(screen.getByRole("radio", { name: /MoySklad/ }));
    await userEvent.click(save);
    const box = await screen.findByRole("alert");
    expect(box).toHaveClass("banner", "bad", "modal-error");
    expect(box).toBeVisible();
    expect(box.querySelector(":scope > svg.i")).not.toBeNull();
    expect(box.querySelector(":scope > div")).toBeEmptyDOMElement();
    expect(save).toBeEnabled();
  });

  it("closes itself and reads the cards again when it is done", async () => {
    const onDone = vi.fn();
    const monitor = strictly(<SwitchDialog sys={IIKO} onDone={onDone} />,
      async () => ({ message: "sales: the agents now ask Billz.", mode: "real", restarted: true }));
    await userEvent.click(screen.getByRole("radio", { name: /Billz/ }));
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(onDone).toHaveBeenCalledTimes(1));
    expect(monitor.closeModal).toHaveBeenCalledTimes(1);
    expect(monitor.toast).toHaveBeenCalledWith("sales: the agents now ask Billz.");
  });
});

describe("the Connect dialog under StrictMode", () => {
  it("shows a refusal, lets Save be pressed again, and shows a check's report", async () => {
    const monitor = strictly(<ConnectDialog sys={IIKO} onSaved={() => {}} />, async (path) => {
      if (path.endsWith("/check")) return { ...REPORT, ok: true, name: "Iiko", tools: [REPORT.tools![0]] };
      throw new ApiError("Fill in: IIKO_PASSWORD.", 400, "data.keys_missing");
    });
    const save = screen.getByRole("button", { name: "Save and use real data" });
    await userEvent.click(save);
    expect(await screen.findByRole("alert")).toHaveTextContent("Fill in: IIKO_PASSWORD.");
    expect(save).toBeEnabled();
    expect(monitor.closeModal).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Check" }));
    await waitFor(() => expect(within(document.getElementById("check-out")!).getByText("Iiko answered every question.")).toBeVisible());
  });
});
