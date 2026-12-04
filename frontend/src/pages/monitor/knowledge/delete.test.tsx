import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { renderMonitor } from "../../../test/monitor";
import type { Call } from "../../../test/server";
import { byLang, DOCS, hold } from "./fixtures";

const DELETE = "/api/data/documents/delete";
const byId = <T extends HTMLElement = HTMLElement>(id: string) => document.getElementById(id) as T;
const reads = (calls: Call[]) => calls.filter((c) => c.method === "GET" && c.path === "/api/data/documents");
const deletes = (calls: Call[]) => calls.filter((c) => c.path === DELETE);
const dialog = () => within(screen.getByRole("dialog"));
const trash = (name: string) => within(byId("knowledge-page")).getByRole("button", { name: `Delete ${name}` });

/** The server deletes a document, and refuses what is not one (Setup.delete_document: 404 "Not a file name"). */
function deletes404(call: Call) {
  const path = (call.body as { path: string }).path;
  return /\.(md|txt|csv|docx|xlsx|pdf)$/i.test(path)
    ? { body: { message: `Deleted ${path}.`, documents: [] } }
    : { status: 404, body: { error: `Not a file name: ${path}`, code: "" } };
}

async function openKnowledge(routes = {}) {
  const shown = await renderMonitor("#knowledge", { [DOCS]: byLang(), [`POST ${DELETE}`]: deletes404, ...routes });
  await waitFor(() => expect(byId("knowledge-page").querySelector(".doc")).not.toBeNull());
  return shown;
}

describe("deleting a document", () => {
  it("asks first, then deletes the file and reads the list again", async () => {
    const { calls } = await openKnowledge();
    await userEvent.click(trash("rules.md"));
    const box = screen.getByRole("dialog");
    expect(box).toHaveClass("modal");
    expect(box).toHaveAttribute("aria-modal", "true");
    expect(box.closest(".modal-back")).not.toBeNull();
    expect(dialog().getByRole("heading", { level: 3 })).toHaveTextContent("Delete rules.md?");
    expect(box.querySelector("p.lead")).toHaveTextContent(
      "The agents stop reading it from the next time documents are read.");
    expect(box.querySelector(".modal-error")).not.toBeVisible();
    expect(dialog().getByRole("button", { name: "Cancel" })).toHaveClass("btn", { exact: true });
    expect(dialog().getByRole("button", { name: "Delete" })).toHaveClass("btn danger", { exact: true });
    expect(deletes(calls)).toEqual([]);

    await userEvent.click(dialog().getByRole("button", { name: "Delete" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    const [sent] = deletes(calls);
    expect(sent.method).toBe("POST");
    expect(sent.url).toBe("/api/data/documents/delete?lang=en");
    expect(sent.body).toEqual({ path: "hr/rules.md" });
    expect(sent.headers["content-type"]).toBe("application/json");
    expect(sent.headers["x-csrf-token"]).toBe("csrf-1");
    await waitFor(() => expect(reads(calls)).toHaveLength(2));
    expect(screen.getByRole("status")).not.toHaveClass("on");          // no toast: the list says it
  });

  it("names only the file, not its folder, in the question", async () => {
    await openKnowledge();
    await userEvent.click(trash("Mehnat kodeksi.pdf"));
    expect(dialog().getByRole("heading", { level: 3 })).toHaveTextContent("Delete Mehnat kodeksi.pdf?");
  });

  it("closes without deleting: Cancel, Escape or a click beside the dialog", async () => {
    const { calls } = await openKnowledge();
    await userEvent.click(trash("price.csv"));
    await userEvent.click(dialog().getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    await userEvent.click(trash("price.csv"));
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).toBeNull();
    await userEvent.click(trash("price.csv"));
    await userEvent.click(document.querySelector(".modal-back")!);
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(deletes(calls)).toEqual([]);
    expect(reads(calls)).toHaveLength(1);
  });

  it("shows the server's refusal in the dialog, which stays open", async () => {
    const { calls } = await openKnowledge();
    await userEvent.click(trash("notes.doc"));
    await userEvent.click(dialog().getByRole("button", { name: "Delete" }));
    const error = await dialog().findByRole("alert");
    expect(error).toHaveClass("banner", "bad", "modal-error");
    expect(error).toHaveTextContent("Not a file name: old/notes.doc");
    expect(error.querySelector("svg.i")).not.toBeNull();
    expect(dialog().getByRole("button", { name: "Delete" })).toBeEnabled();
    expect(deletes(calls)[0].body).toEqual({ path: "old/notes.doc" });
    expect(reads(calls)).toHaveLength(1);
  });

  it("waits while the server deletes", async () => {
    await openKnowledge();
    const release = hold(DELETE);
    await userEvent.click(trash("price.csv"));
    await userEvent.click(dialog().getByRole("button", { name: "Delete" }));
    expect(dialog().getByRole("button", { name: "Delete" })).toBeDisabled();
    await release();
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("does not close a dialog opened after it was closed, and says its refusal in the toast", async () => {
    const { calls } = await openKnowledge();
    let release = hold(DELETE);
    await userEvent.click(trash("rules.md"));
    await userEvent.click(dialog().getByRole("button", { name: "Delete" }));
    await userEvent.keyboard("{Escape}");                               // closed while the server works
    await userEvent.click(trash("price.csv"));
    await release();
    await waitFor(() => expect(reads(calls)).toHaveLength(2));         // the file went: the list is read again
    expect(dialog().getByRole("heading", { level: 3 })).toHaveTextContent("Delete price.csv?");

    await userEvent.click(dialog().getByRole("button", { name: "Cancel" }));
    release = hold(DELETE);                                             // the next one (counted from here)
    await userEvent.click(trash("notes.doc"));
    await userEvent.click(dialog().getByRole("button", { name: "Delete" }));
    await userEvent.keyboard("{Escape}");
    await release();
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Not a file name: old/notes.doc"));
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("asks in the page's language", async () => {
    const { calls } = await openKnowledge();
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    await userEvent.click(within(byId("knowledge-page")).getByRole("button", { name: "price.csv faylini o‘chirish" }));
    expect(dialog().getByRole("heading", { level: 3 })).toHaveTextContent("price.csv o‘chirilsinmi?");
    expect(screen.getByRole("dialog").querySelector("p.lead")).toHaveTextContent(
      "Agentlar uni hujjatlar keyingi safar o‘qilganidan boshlab o‘qimaydi.");
    expect(dialog().getByRole("button", { name: "Bekor qilish" })).toBeInTheDocument();
    await userEvent.click(dialog().getByRole("button", { name: "O‘chirish" }));
    await waitFor(() => expect(deletes(calls)).toHaveLength(1));
    expect(deletes(calls)[0].url).toBe("/api/data/documents/delete?lang=uz");
  });
});
