import { act, createEvent, fireEvent, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { OPERATOR, renderMonitor } from "../../../test/monitor";
import type { Call } from "../../../test/server";
import { byLang, DOCS, hold, list } from "./fixtures";

const UPLOAD = "/api/data/documents/upload";
const byId = <T extends HTMLElement = HTMLElement>(id: string) => document.getElementById(id) as T;
const reads = (calls: Call[]) => calls.filter((c) => c.method === "GET" && c.path === "/api/data/documents");
const uploads = (calls: Call[]) => calls.filter((c) => c.path === UPLOAD);
const sentNames = (calls: Call[]) => uploads(calls).map((c) => new URL(c.url, "http://x").searchParams.get("name"));
/** Each line under the drop zone: its class, then its text. */
const lines = () => Array.from(byId("uploads").querySelectorAll("li"))
  .map((li) => `${li.className || "-"}: ${li.textContent!.trim()}`);
const SAVED = (name: string) => ({ body: { message: `Saved ${name}: the AI staff read it from now on.`, documents: [] } });
const KN_TYPE = "Documents can be Word (.docx), Excel (.xlsx), PDF, .csv, .md or .txt files.";

/** The server takes every document, and refuses what is not one (as Setup.add_document does). */
function takes(call: Call) {
  const name = new URL(call.url, "http://x").searchParams.get("name") || "";
  return /\.(md|txt|csv|docx|xlsx|pdf)$/i.test(name) ? SAVED(name) : { status: 400, body: { error: KN_TYPE, code: "" } };
}

/** A file of `size` bytes, without making them. */
function sized(name: string, size: number): File {
  const file = new File(["x"], name);
  Object.defineProperty(file, "size", { value: size });
  return file;
}

/** A drag leaving `from` for `to` (jsdom's events take no relatedTarget of their own). */
function leave(from: Element, to: Element | null) {
  const event = createEvent.dragLeave(from);
  Object.defineProperty(event, "relatedTarget", { value: to });
  fireEvent(from, event);
}

function go(hash: string) {
  act(() => {
    window.history.pushState(null, "", `/${hash}`);
    window.dispatchEvent(new PopStateEvent("popstate"));
  });
}

async function openKnowledge(routes = {}, me = undefined as typeof OPERATOR | undefined) {
  const shown = await renderMonitor("#knowledge", { [DOCS]: byLang(), [`POST ${UPLOAD}`]: takes, ...routes }, me);
  await waitFor(() => expect(byId("drop")).not.toBeNull());
  return shown;
}

describe("adding documents", () => {
  it("sends chosen files one after another, for the department chosen when they were, then reads the list again", async () => {
    const { calls } = await openKnowledge();
    await userEvent.selectOptions(byId("kn-dept"), "hr");
    const release = hold(UPLOAD);
    await userEvent.upload(byId("kn-files"), [new File(["# Rules"], "rules v2.md"), new File(["a,b"], "o‘quv narx.csv")]);
    await waitFor(() => expect(uploads(calls)).toHaveLength(1));
    expect(lines()).toEqual(["-: Uploading rules v2.md…"]);
    expect(byId("uploads").querySelector("li .typing")!.querySelectorAll("i")).toHaveLength(3);
    await userEvent.selectOptions(byId("kn-dept"), "law");             // the batch keeps the department it began with
    expect(uploads(calls)).toHaveLength(1);                             // the second waits for the first
    await release();
    await waitFor(() => expect(lines()).toEqual(["ok-text: rules v2.md added", "ok-text: o‘quv narx.csv added"]));
    expect(byId("uploads").querySelectorAll("li.ok-text svg.i.sm")).toHaveLength(2);

    const [first, second] = uploads(calls);
    expect(first.method).toBe("POST");
    expect(first.url).toBe("/api/data/documents/upload?lang=en&name=rules%20v2.md&dept=hr");
    expect(first.headers["content-type"]).toBe("application/octet-stream");
    expect(first.headers["x-csrf-token"]).toBe("csrf-1");
    expect(first.body).toEqual({ file: "rules v2.md", size: 7 });      // the file's own bytes, not a form
    expect(second.url).toBe(`/api/data/documents/upload?lang=en&name=${encodeURIComponent("o‘quv narx.csv")}&dept=hr`);
    await waitFor(() => expect(reads(calls)).toHaveLength(2));         // once, after the last file
    expect(calls.indexOf(reads(calls)[1])).toBeGreaterThan(calls.indexOf(second));
    expect(lines()).toHaveLength(2);                                     // the lines stay once the list is back
  });

  it("sends a file for everyone with an empty department, and the same file again when it is chosen again", async () => {
    const { calls } = await openKnowledge();
    const file = new File(["n"], "price.csv");
    await userEvent.upload(byId("kn-files"), file);
    await waitFor(() => expect(reads(calls)).toHaveLength(2));
    await userEvent.upload(byId("kn-files"), file);
    await waitFor(() => expect(reads(calls)).toHaveLength(3));
    expect(uploads(calls).map((c) => c.url)).toEqual([
      "/api/data/documents/upload?lang=en&name=price.csv&dept=", "/api/data/documents/upload?lang=en&name=price.csv&dept="]);
    expect(lines()).toEqual(["ok-text: price.csv added"]);              // a new batch: the lines before go
  });

  it("says why the server refused a file, and goes on with the next one", async () => {
    const { calls } = await openKnowledge();
    fireEvent.drop(byId("drop"), { dataTransfer: { files: [new File(["MZ"], "setup.exe"), new File(["ok"], "ok.md")] } });
    await waitFor(() => expect(lines()).toEqual([`bad-text: setup.exe: ${KN_TYPE}`, "ok-text: ok.md added"]));
    expect(byId("uploads").querySelector("li.bad-text svg.i.sm")).not.toBeNull();
    expect(sentNames(calls)).toEqual(["setup.exe", "ok.md"]);          // a dropped file of any type is sent
    await waitFor(() => expect(reads(calls)).toHaveLength(2));
  });

  it("says when the server cannot be reached", async () => {
    await openKnowledge({ [`POST ${UPLOAD}`]: () => { throw new TypeError("Failed to fetch"); } });
    fireEvent.drop(byId("drop"), { dataTransfer: { files: [new File(["x"], "a.md")] } });
    await waitFor(() => expect(lines()).toEqual(
      ["bad-text: a.md: The server did not answer. Check the connection, then try again."]));
  });

  it("refuses a file over 20 MB before sending it, as the server would", async () => {
    const { calls } = await openKnowledge();
    fireEvent.drop(byId("drop"), { dataTransfer: { files: [sized("scan.pdf", 20 * 2 ** 20 + 1), sized("law.pdf", 20 * 2 ** 20)] } });
    await waitFor(() => expect(lines()).toEqual(["bad-text: scan.pdf: The file is too large (over 20 MB).",
      "ok-text: law.pdf added"]));
    expect(sentNames(calls)).toEqual(["law.pdf"]);                      // exactly 20 MB is still taken

    fireEvent.drop(byId("drop"), { dataTransfer: { files: [sized("huge.pdf", 50 * 2 ** 20)] } });
    expect(lines()).toEqual(["bad-text: huge.pdf: The file is too large (over 20 MB)."]);
    await waitFor(() => expect(reads(calls)).toHaveLength(2));
    expect(uploads(calls)).toHaveLength(1);                             // nothing sent: the list is not read again
  });

  it("adds the lines of a batch started while another runs, and reads the list after each", async () => {
    const { calls } = await openKnowledge();
    const release = hold(UPLOAD);
    fireEvent.drop(byId("drop"), { dataTransfer: { files: [new File(["a"], "a.md")] } });
    await waitFor(() => expect(uploads(calls)).toHaveLength(1));
    fireEvent.drop(byId("drop"), { dataTransfer: { files: [new File(["b"], "b.md")] } });
    await waitFor(() => expect(lines()).toEqual(["-: Uploading a.md…", "ok-text: b.md added"]));
    await release();
    await waitFor(() => expect(lines()).toEqual(["ok-text: a.md added", "ok-text: b.md added"]));
    await waitFor(() => expect(reads(calls)).toHaveLength(3));
  });

  it("sends each file in the language of the moment, and shows the lines in it", async () => {
    const { calls } = await openKnowledge();
    const release = hold(UPLOAD);
    await userEvent.upload(byId("kn-files"), [new File(["a"], "a.md"), new File(["b"], "b.md")]);
    await waitFor(() => expect(uploads(calls)).toHaveLength(1));
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    expect(lines()).toEqual(["-: a.md yuklanmoqda…"]);
    await release();
    await waitFor(() => expect(lines()).toEqual(["ok-text: a.md qo‘shildi", "ok-text: b.md qo‘shildi"]));
    expect(uploads(calls).map((c) => new URL(c.url, "http://x").searchParams.get("lang"))).toEqual(["en", "uz"]);
  });

  it("sends files for everyone when the department chosen is no longer offered, as the list then shows", async () => {
    let answer = list();
    const { calls } = await openKnowledge({ [DOCS]: () => ({ body: answer }) });
    await userEvent.selectOptions(byId("kn-dept"), "fin");
    answer = list(false, { departments: list().departments.filter((d) => d.id !== "fin") });
    go("#live");
    go("#knowledge");
    await waitFor(() => expect(Array.from(byId<HTMLSelectElement>("kn-dept").options).map((o) => o.value))
      .toEqual(["", "bi", "hr", "leadership", "law"]));
    expect(byId<HTMLSelectElement>("kn-dept").value).toBe("");
    fireEvent.drop(byId("drop"), { dataTransfer: { files: [new File(["x"], "plan.xlsx")] } });
    await waitFor(() => expect(uploads(calls)).toHaveLength(1));
    expect(uploads(calls)[0].url).toBe("/api/data/documents/upload?lang=en&name=plan.xlsx&dept=");
  });

  it("keeps the department chosen while the list is read again (a visit, an upload, a language switch)", async () => {
    const { calls } = await openKnowledge();
    await userEvent.selectOptions(byId("kn-dept"), "hr");
    go("#live");
    go("#knowledge");
    await waitFor(() => expect(reads(calls)).toHaveLength(2));
    expect(byId<HTMLSelectElement>("kn-dept").value).toBe("hr");
    fireEvent.drop(byId("drop"), { dataTransfer: { files: [new File(["x"], "a.md")] } });
    await waitFor(() => expect(reads(calls)).toHaveLength(3));
    expect(byId<HTMLSelectElement>("kn-dept").value).toBe("hr");
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    await waitFor(() => expect(reads(calls)).toHaveLength(4));
    await waitFor(() => expect(byId<HTMLSelectElement>("kn-dept").options[0].textContent).toBe("Hamma uchun"));
    expect(byId<HTMLSelectElement>("kn-dept").value).toBe("hr");
    fireEvent.drop(byId("drop"), { dataTransfer: { files: [new File(["y"], "b.md")] } });
    await waitFor(() => expect(uploads(calls)).toHaveLength(2));
    expect(uploads(calls).map((c) => new URL(c.url, "http://x").searchParams.get("dept"))).toEqual(["hr", "hr"]);
  });

  it("sends the one-time key with each file when that is how the page was opened", async () => {
    window.sessionStorage.setItem("agentco-token", "one-time-key");
    const { calls } = await openKnowledge({}, OPERATOR);
    fireEvent.drop(byId("drop"), { dataTransfer: { files: [new File(["x"], "a.md")] } });
    await waitFor(() => expect(uploads(calls)).toHaveLength(1));
    expect(uploads(calls)[0].headers["x-agentco-token"]).toBe("one-time-key");
    expect(uploads(calls)[0].headers["x-csrf-token"]).toBeUndefined();
    expect(reads(calls)[0].headers["x-agentco-token"]).toBe("one-time-key");
  });
});

describe("the drop zone", () => {
  it("lights up while files are dragged over it, also over its own text", async () => {
    await openKnowledge();
    const drop = byId("drop");
    expect(fireEvent.dragOver(drop)).toBe(false);                      // a drop is welcome here
    expect(drop).toHaveClass("drop over", { exact: true });
    leave(drop, drop.querySelector("u"));
    expect(drop).toHaveClass("over");
    leave(drop, document.body);
    expect(drop).toHaveClass("drop", { exact: true });
    fireEvent.dragOver(drop.querySelector("span")!);
    expect(drop).toHaveClass("over");
    leave(drop, null);                                                  // out of the window
    expect(drop).not.toHaveClass("over");
    fireEvent.dragOver(drop);
    expect(fireEvent.drop(drop, { dataTransfer: { files: [] } })).toBe(false);
    expect(drop).not.toHaveClass("over");
    expect(byId("uploads")).toBeEmptyDOMElement();                     // nothing dropped, nothing sent
  });

  it("is reached with Tab and opens the file chooser with Enter or Space", async () => {
    await openKnowledge();
    const drop = byId("drop");
    expect(drop.tabIndex).toBe(0);
    let chooser = 0;
    byId("kn-files").addEventListener("click", () => { chooser += 1; });
    act(() => drop.focus());
    await userEvent.keyboard("{Enter}");
    expect(chooser).toBe(1);
    await userEvent.keyboard(" ");
    expect(chooser).toBe(2);
    await userEvent.keyboard("a");
    expect(chooser).toBe(2);
  });

  it("keeps a file dropped beside it from leaving the page, while Knowledge is shown", async () => {
    const { calls } = await openKnowledge();
    const files = { types: ["Files"], files: [new File(["x"], "a.md")], dropEffect: "copy" };
    const over = createEvent.dragOver(byId("kn-q"), { dataTransfer: files });
    fireEvent(byId("kn-q"), over);
    expect(over.defaultPrevented).toBe(true);
    expect((over as DragEvent).dataTransfer!.dropEffect).toBe("none");  // the pointer says: not here
    expect(fireEvent.drop(byId("kn-q"), { dataTransfer: files })).toBe(false);
    expect(fireEvent.drop(document.body, { dataTransfer: files })).toBe(false);
    expect(uploads(calls)).toEqual([]);
    const text = { types: ["text/plain"], files: [] };                 // dragged text goes where it is dropped
    expect(fireEvent.dragOver(byId("kn-q"), { dataTransfer: text })).toBe(true);
    expect(fireEvent.drop(byId("kn-q"), { dataTransfer: text })).toBe(true);

    go("#live");
    expect(fireEvent.drop(document.body, { dataTransfer: { types: ["Files"], files: [] } })).toBe(true);
  });

  it("leaves every other drop zone alone (a Spreadsheets dialog left open across Back takes its file)", async () => {
    await openKnowledge();
    // The Spreadsheets dialog's zone, as SheetDialog draws it: it takes the drag itself.
    const sheet = document.createElement("label");
    sheet.className = "drop compact";
    sheet.id = "sheet-drop";
    sheet.append(document.createElement("span"));
    sheet.addEventListener("dragover", (e) => {
      e.preventDefault();
      e.dataTransfer!.dropEffect = "copy";
    });
    // A zone whose handler is further up (on window, as the old page's were): only its class says what it is.
    const other = document.createElement("div");
    other.className = "drop";
    document.body.append(sheet, other);
    try {
      const files = () => ({ types: ["Files"], files: [new File(["x"], "menu.xlsx")], dropEffect: "copy" });
      for (const at of [sheet.firstElementChild!, other]) {
        const over = createEvent.dragOver(at, { dataTransfer: files() });
        fireEvent(at, over);
        expect((over as DragEvent).dataTransfer!.dropEffect).toBe("copy");    // never "none" over a drop zone
      }
      const over = createEvent.dragOver(other, { dataTransfer: files() });
      fireEvent(other, over);
      expect(over.defaultPrevented).toBe(false);                              // left to the zone's own handler
      expect(fireEvent.drop(other, { dataTransfer: files() })).toBe(true);
    } finally {
      sheet.remove();
      other.remove();
    }
  });
});
