/* The Knowledge view under React's StrictMode, as main.tsx renders the monitor: in a development build every effect
   runs, is cleaned up and runs again as the page appears, so a flag an effect only ever clears stays cleared. */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { Call } from "../../../test/server";
import { byLang, DOCS, found, renderWith } from "./fixtures";

const DELETE = "/api/data/documents/delete";
const byId = <T extends HTMLElement = HTMLElement>(id: string) => document.getElementById(id) as T;
const reads = (calls: Call[]) => calls.filter((c) => c.method === "GET" && c.path === "/api/data/documents");
const page = () => byId("knowledge-page");
const dialog = () => within(screen.getByRole("dialog"));
const trash = (name: string) => within(page()).getByRole("button", { name: `Delete ${name}` });

/** The server deletes a document, and refuses what is not one (Setup.delete_document: 404 "Not a file name"). */
function deletes(call: Call) {
  const path = (call.body as { path: string }).path;
  return /\.(md|txt|csv|docx|xlsx|pdf)$/i.test(path)
    ? { body: { message: `Deleted ${path}.`, documents: [] } }
    : { status: 404, body: { error: `Not a file name: ${path}`, code: "" } };
}

async function openStrict() {
  const shown = await renderWith("#knowledge", {
    [DOCS]: byLang(),
    "POST /api/data/documents/upload": { body: { message: "Saved.", documents: [] } },
    "POST /api/data/documents/read": { body: { message: "Documents read: the agents use them from their next question." } },
    "GET /api/data/documents/search": { body: found() },
    [`POST ${DELETE}`]: deletes,
  }, () => undefined, undefined, true);
  await waitFor(() => expect(page().querySelectorAll(".doc")).toHaveLength(7));
  return shown;
}

describe("the Knowledge view under StrictMode", () => {
  it("shows the list, adds, reads now, searches, deletes and switches language as without it", async () => {
    const { calls } = await openStrict();
    expect(screen.queryByRole("alert")).toBeNull();
    const first = reads(calls).length;                                 // StrictMode reads twice as the view appears
    expect(reads(calls).map((c) => c.url)).toEqual(Array(first).fill("/api/data/documents?lang=en"));

    await userEvent.upload(byId("kn-files"), new File(["# Rules"], "rules.md"));
    await waitFor(() => expect(byId("uploads")).toHaveTextContent("rules.md added"));
    await waitFor(() => expect(reads(calls)).toHaveLength(first + 1));

    await userEvent.click(byId("kn-read"));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Documents read"));
    await waitFor(() => expect(byId("kn-read")).toBeEnabled());
    expect(reads(calls)).toHaveLength(first + 2);

    await userEvent.type(byId("kn-q"), "vacation days{Enter}");
    await waitFor(() => expect(byId("kn-results").querySelectorAll(".hit")).toHaveLength(2));

    await userEvent.click(trash("rules.md"));
    await userEvent.click(dialog().getByRole("button", { name: "Delete" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    await waitFor(() => expect(reads(calls)).toHaveLength(first + 3));

    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    await waitFor(() => expect(page().querySelector(".section-title")).toHaveTextContent("Hamma uchun · 2"));
    expect(reads(calls).at(-1)!.url).toBe("/api/data/documents?lang=uz");
    expect(screen.queryByRole("alert")).toBeNull();
  });

  // Under StrictMode the dialog mounts twice: the server's refusal must still show, with its button usable again.
  it("shows the server's refusal in the dialog, which stays open with its button usable", async () => {
    const { calls } = await openStrict();
    await userEvent.click(trash("notes.doc"));
    await userEvent.click(dialog().getByRole("button", { name: "Delete" }));
    await waitFor(() => expect(calls.filter((c) => c.path === DELETE)).toHaveLength(1));
    const error = await dialog().findByRole("alert", {}, { timeout: 300 });
    expect(error).toHaveTextContent("Not a file name: old/notes.doc");
    expect(dialog().getByRole("button", { name: "Delete" })).toBeEnabled();
  });
});
