import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { Call } from "../../../test/server";
import { renderMonitor, VIEWER } from "../../../test/monitor";
import { answerRaw, BAD, byLang, cutOff, DOCS, empty, hold, list, renderWith, settle } from "./fixtures";
import type { KnowledgeList } from "./types";

const byId = <T extends HTMLElement = HTMLElement>(id: string) => document.getElementById(id) as T;
const reads = (calls: Call[]) => calls.filter((c) => c.method === "GET" && c.path === "/api/data/documents");
const page = () => byId("knowledge-page");
const titles = () => Array.from(page().querySelectorAll(".section-title")).map((el) => el.textContent);
const options = (id: string) => Array.from(byId<HTMLSelectElement>(id).options).map((o) => `${o.value}=${o.textContent}`);

/** The address changes as a link or Back changes it. */
function go(hash: string) {
  act(() => {
    window.history.pushState(null, "", `/${hash}`);
    window.dispatchEvent(new PopStateEvent("popstate"));
  });
}

/** Each row as a line: path | tile | name (tooltip) | size · age | pill (its tooltip) | the delete button. */
function rows(): string[] {
  return Array.from(page().querySelectorAll(".doc-list > .doc")).map((row) => {
    const tile = row.querySelector(".doc-ico")!;
    const name = row.querySelector(".doc-name b")!;
    const pill = row.querySelector(".src")!;
    const del = row.querySelector("button")!;
    return [row.getAttribute("data-path"), `${tile.className} ${tile.textContent}`,
      `${name.textContent} (${name.getAttribute("title")})`, row.querySelector(".doc-name small")!.textContent,
      `${pill.className}: ${pill.textContent}${pill.hasAttribute("title") ? ` (${pill.getAttribute("title")})` : ""}`,
      `${del.className} ${del.getAttribute("data-doc")} "${del.getAttribute("title")}" "${del.getAttribute("aria-label")}"`,
    ].join(" | ");
  });
}

async function openKnowledge(routes = {}) {
  const shown = await renderMonitor("#knowledge", { [DOCS]: byLang(), ...routes });
  await waitFor(() => expect(page().querySelector(".page-lead")).not.toBeNull());
  return shown;
}

describe("the Knowledge view", () => {
  it("shows the documents by who reads them, each with its type, size, age and whether it was read", async () => {
    const { calls } = await openKnowledge();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Knowledge");
    expect(byId("range")).not.toBeVisible();                            // no period here
    expect(byId("view-knowledge")).toContainElement(page());
    expect(reads(calls).map((c) => c.url)).toEqual(["/api/data/documents?lang=en"]);
    expect(page().querySelector(".page-lead")).toHaveTextContent(
      "The documents the agents read: rules, price lists, instructions. Word, Excel, PDF, .csv, .md and .txt.");

    const docs = within(page().querySelector<HTMLElement>(":scope > section.panel")!);
    expect(docs.getByRole("heading", { level: 3 })).toHaveTextContent("Documents · 7");
    expect(page().querySelector(".panel-head .note")).toHaveTextContent("9 passages");   // the server's total
    expect(titles()).toEqual(["Everyone · 2", "Analytics · 1", "Treasury · 1", "HR · 2",
      "Laws (codes saved from lex.uz) · 1"]);
    expect(rows()).toEqual([
      'old/notes.doc | doc-ico t-doc FILE | notes.doc (old/notes.doc) | 900 B · 6 h ago | src none: Not a document type | icon-btn delete "Delete" "Delete notes.doc"',
      'price.csv | doc-ico t-csv CSV | price.csv (price.csv) | 512 B · just now | src real: Read · 3 passages | icon-btn delete "Delete" "Delete price.csv"',
      `bi/Plan.DOCX | doc-ico t-docx DOC | Plan.DOCX (bi/Plan.DOCX) | 1.5 MB · 3 d ago | src err: Couldn't read: ${BAD.en} (${BAD.en}) | icon-btn delete "Delete" "Delete Plan.DOCX"`,
      'fin/budget.xlsx | doc-ico t-xlsx XLS | budget.xlsx (fin/budget.xlsx) | 40 KB · 1 Sep | src real: Read · 1 passage | icon-btn delete "Delete" "Delete budget.xlsx"',
      'hr/empty.txt | doc-ico t-txt TXT | empty.txt (hr/empty.txt) | 0 B · 2 h ago | src none: Read · no text in it | icon-btn delete "Delete" "Delete empty.txt"',
      'hr/rules.md | doc-ico t-md MD | rules.md (hr/rules.md) | 2 KB · 5 min ago | src real: Read · 4 passages | icon-btn delete "Delete" "Delete rules.md"',
      'law/Mehnat kodeksi.pdf | doc-ico t-pdf PDF | Mehnat kodeksi.pdf (law/Mehnat kodeksi.pdf) | 500 KB · 2 d ago | src demo: Waiting to be read | icon-btn delete "Delete" "Delete Mehnat kodeksi.pdf"',
    ]);
    expect(page().querySelectorAll(".doc svg.i")).toHaveLength(7);   // the trash icons
  });

  it("offers adding documents for everyone, a department or Laws, and asking what an agent would find", async () => {
    await openKnowledge();
    const [add, test] = Array.from(page().querySelectorAll<HTMLElement>(".grid2 > section.panel"));
    expect(within(add).getByRole("heading", { level: 3 })).toHaveTextContent("Add documents");
    expect(add.querySelector("p.lead")).toHaveTextContent("Word, Excel, PDF, .csv, .md, .txt · up to 20 MB each");
    const drop = byId("drop");
    expect(drop.tagName).toBe("LABEL");
    expect(drop).toHaveClass("drop", { exact: true });
    expect(drop).toHaveTextContent("Drop files here, or choose files");
    expect(drop.querySelector("u")).toHaveTextContent("choose files");
    expect(drop.querySelector("svg.i.lg")).not.toBeNull();
    const input = byId<HTMLInputElement>("kn-files");
    expect(drop).toContainElement(input);
    expect(input).toHaveAttribute("type", "file");
    expect(input.multiple).toBe(true);
    expect(input.hidden).toBe(true);
    expect(input).toHaveAttribute("accept", ".md,.txt,.csv,.docx,.xlsx,.pdf");
    expect(options("kn-dept")).toEqual(["=Everyone", "bi=Analytics", "hr=HR", "leadership=Leadership", "fin=Treasury",
      "law=Laws (codes saved from lex.uz)"]);
    expect(byId("kn-dept").closest("label")).toHaveClass("field-row");
    expect(byId("kn-dept").closest("label")).toHaveAttribute("for", "kn-dept");
    expect(byId("kn-dept").closest("label")!.querySelector("small.hint")).toHaveTextContent(
      "A department's documents are read only by its agents (and leadership). Laws: codes and laws saved from lex.uz, " +
      "each named after the law (Mehnat kodeksi.pdf): the lawyer cites only these.");
    expect(byId("uploads").tagName).toBe("UL");
    expect(byId("uploads")).toBeEmptyDOMElement();

    expect(within(test).getByRole("heading", { level: 3 })).toHaveTextContent("What would an agent find?");
    expect(test.querySelector("p.lead")).toHaveTextContent(
      "Ask the way an employee would. These are the passages an agent gets with that question.");
    expect(byId("kn-search")).toHaveClass("kn-search");
    expect(byId("kn-q")).toHaveAttribute("placeholder", "e.g. How many vacation days do we have?");
    expect(byId("kn-q")).toHaveAttribute("autocomplete", "off");
    expect(options("kn-as")).toEqual(["=Leadership (reads everything)", "bi=Analytics", "hr=HR", "leadership=Leadership",
      "fin=Treasury", "law=Laws (codes saved from lex.uz)"]);
    expect(within(test).getByRole("combobox", { name: "As" })).toBe(byId("kn-as"));
    const ask = within(test).getByRole("button", { name: "Search" });
    expect(ask).toHaveAttribute("type", "submit");
    expect(ask).toHaveClass("btn", "primary");
    expect(byId("kn-results")).toBeEmptyDOMElement();
  });

  it("says so when there is no document yet", async () => {
    await openKnowledge({ [DOCS]: { body: empty() } });
    const docs = page().querySelector<HTMLElement>(":scope > section.panel")!;
    expect(within(docs).getByRole("heading", { level: 3 })).toHaveTextContent("Documents · 0");
    expect(docs.querySelector(".panel-head .note")).toHaveTextContent("0 passages");
    expect(byId("kn-read")).toHaveClass("btn small", { exact: true });
    expect(docs.querySelector(".empty .art svg.i")).not.toBeNull();
    expect(docs.querySelector(".empty p")).toHaveTextContent(
      "No documents yet. Add the company's rules, price lists and instructions: the agents will answer from them.");
    expect(titles()).toEqual([]);
  });

  it("says “1 passage”, not “1 passages”", async () => {
    await openKnowledge({ [DOCS]: { body: list(false, { passages: 1 }) } });
    expect(page().querySelector(".panel-head .note")).toHaveTextContent(/^1 passage$/);
  });

  it("shows a skeleton until the list first comes", async () => {
    const { done: release } = await renderWith("#knowledge", { [DOCS]: byLang() }, () => hold("/api/data/documents"));
    expect(page().querySelectorAll(":scope > .panel > .sk")).toHaveLength(3);
    expect(page().querySelector(".sk.l1")).not.toBeNull();
    expect(page().querySelectorAll(".sk.l3")).toHaveLength(2);
    await release();
    await waitFor(() => expect(rows()).toHaveLength(7));
    expect(page().querySelector(".sk")).toBeNull();
  });

  it("reads the list again on every visit, the one before staying on screen meanwhile", async () => {
    let answer: KnowledgeList = list();
    const { calls } = await openKnowledge({ [DOCS]: () => ({ body: answer }) });
    go("#live");
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Questions and answers");
    expect(byId("view-knowledge")).not.toBeVisible();
    expect(reads(calls)).toHaveLength(1);
    answer = list(false, { documents: list().documents.slice(0, 2) });
    const release = hold("/api/data/documents");
    go("#knowledge");
    await waitFor(() => expect(reads(calls)).toHaveLength(2));
    expect(rows()).toHaveLength(7);                          // no skeleton: the list before, until the answer
    expect(page().querySelector(".sk")).toBeNull();
    await release();
    await waitFor(() => expect(rows()).toHaveLength(2));
  });

  it("shows why the list cannot be read (only on this view), keeps the skeleton, and clears it once it can", async () => {
    let down = true;
    await renderMonitor("#knowledge", { [DOCS]: () => (down
      ? { status: 503, body: { error: "No company on this server yet.", code: "no_company" } }
      : { body: list() }) });
    const banner = await screen.findByRole("alert");
    expect(banner).toHaveClass("banner", "bad");
    expect(banner).toHaveTextContent("The monitor can’t read the company’s data right nowNo company on this server yet.");
    expect(byId("problem")).toContainElement(banner);
    expect(page().querySelectorAll(".sk")).toHaveLength(3);
    go("#live");
    expect(screen.queryByRole("alert")).toBeNull();
    down = false;
    go("#knowledge");
    await waitFor(() => expect(rows()).toHaveLength(7));
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("keeps the list it has under the banner when reading it again fails", async () => {
    let down = false;
    await openKnowledge({ [DOCS]: () => (down
      ? { status: 500, body: { error: "the server could not answer" } }
      : { body: list() }) });
    go("#live");
    down = true;
    go("#knowledge");
    expect(await screen.findByRole("alert")).toHaveTextContent("the server could not answer");
    expect(rows()).toHaveLength(7);
  });

  it("says the server did not answer when it cannot be reached", async () => {
    await renderWith("#knowledge", { [DOCS]: byLang() }, () => cutOff("/api/data/documents"));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The server did not answer. Check the connection, then try again.");
  });

  it("sends someone whose session has ended to sign in, without a banner", async () => {
    const { to } = await renderMonitor("#knowledge", { [DOCS]: { status: 401, body: { error: "Sign in first.", code: "auth.required" } } });
    await waitFor(() => expect(to).toHaveBeenCalledWith("/login?next=%2F"));
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("is only for those who may edit the company: anyone else gets Live, and the documents are never asked for", async () => {
    const { calls } = await renderMonitor("#knowledge", { [DOCS]: byLang() }, VIEWER);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Questions and answers");
    expect(screen.queryByRole("link", { name: /Knowledge/ })).toBeNull();
    expect(reads(calls)).toEqual([]);
  });

  it("speaks the page's language, and reads the server's words again in it when the language changes", async () => {
    const { calls } = await openKnowledge();
    expect(within(byId("kn-dept")).getByRole("option", { name: "Laws (codes saved from lex.uz)" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    await waitFor(() => expect(titles()).toEqual(["Hamma uchun · 2", "Analytics · 1", "Treasury · 1", "HR · 2",
      "Qonunlar (lex.uz dan saqlangan kodekslar) · 1"]));
    expect(reads(calls).map((c) => c.url)).toEqual(["/api/data/documents?lang=en", "/api/data/documents?lang=uz"]);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Bilimlar");
    expect(page().querySelector(".page-lead")).toHaveTextContent(/^Agentlar o‘qiydigan hujjatlar/);
    expect(page().querySelector(":scope > section.panel h3")).toHaveTextContent("Hujjatlar · 7");
    expect(page().querySelector(".panel-head .note")).toHaveTextContent("9 parcha");
    expect(byId("kn-read")).toHaveTextContent("Hozir o‘qish");
    expect(byId("drop")).toHaveTextContent("Fayllarni shu yerga tashlang yoki faylni tanlang");
    expect(options("kn-dept")[0]).toBe("=Hamma uchun");
    expect(options("kn-dept")[5]).toBe("law=Qonunlar (lex.uz dan saqlangan kodekslar)");
    expect(options("kn-as")[0]).toBe("=Rahbariyat (hammasini o‘qiydi)");
    expect(byId("kn-q")).toHaveAttribute("placeholder", "masalan: Ta’til necha kun?");
    expect(within(page()).getByRole("button", { name: "Qidirish" })).toBeInTheDocument();
    expect(rows().map((r) => r.split(" | ").slice(3, 5).join(" | "))).toEqual([
      "900 B · 6 soat oldin | src none: Hujjat turi emas",
      "512 B · hozirgina | src real: O‘qildi · 3 parcha",
      `1.5 MB · 3 kun oldin | src err: O‘qib bo‘lmadi: ${BAD.uz} (${BAD.uz})`,
      "40 KB · 1-sen | src real: O‘qildi · 1 parcha",
      "0 B · 2 soat oldin | src none: O‘qildi · matn yo‘q",
      "2 KB · 5 daqiqa oldin | src real: O‘qildi · 4 parcha",
      "500 KB · 2 kun oldin | src demo: O‘qilishini kutmoqda",
    ]);
    expect(within(page()).getByRole("button", { name: "rules.md faylini o‘chirish" })).toHaveAttribute("title", "O‘chirish");
  });

  it("shows the newest list when two answers cross", async () => {
    const { calls, done: release } = await renderWith("#knowledge", { [DOCS]: byLang() },
      () => hold("/api/data/documents"));                             // the first, in English, answers last
    expect(page().querySelector(".sk")).not.toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    await waitFor(() => expect(titles()[0]).toBe("Hamma uchun · 2"));
    await release();
    await settle();
    expect(reads(calls)).toHaveLength(2);
    expect(titles()[4]).toBe("Qonunlar (lex.uz dan saqlangan kodekslar) · 1");
  });

  it("drops an older answer that comes after a newer read failed: the banner stays, no word of the language before", async () => {
    const { calls, done: release } = await renderWith("#knowledge", { [DOCS]: (call: Call) => (call.url.includes("lang=uz")
      ? { status: 503, body: { error: "Kompaniya hali yo‘q.", code: "no_company" } }
      : { body: list() }) }, () => hold("/api/data/documents"));      // the English read answers last
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Monitoring hozir kompaniya ma’lumotlarini o‘qiy olmayaptiKompaniya hali yo‘q.");
    await release();
    await settle();
    expect(reads(calls).map((c) => c.url)).toEqual(["/api/data/documents?lang=en", "/api/data/documents?lang=uz"]);
    expect(screen.getByRole("alert")).toHaveTextContent("Kompaniya hali yo‘q.");
    expect(page().querySelectorAll(".sk")).toHaveLength(3);           // still the skeleton
    expect(document.body).not.toHaveTextContent("Laws (codes saved from lex.uz)");
  });

  it("drops an older answer that comes after a newer one, with a list on screen too", async () => {
    let answer: KnowledgeList = list();
    const { calls } = await openKnowledge({ [DOCS]: () => ({ body: answer }) });
    answer = list(false, { documents: list().documents.slice(0, 1) });
    const release = hold("/api/data/documents");                       // the next read (a visit) answers last
    go("#live");
    go("#knowledge");
    await waitFor(() => expect(reads(calls)).toHaveLength(2));
    answer = list(false, { documents: list().documents.slice(0, 3) });
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));   // a newer read, answered at once
    await waitFor(() => expect(rows()).toHaveLength(3));
    await release();
    await settle();
    expect(rows()).toHaveLength(3);
  });

  it("does not draw an answer that is not the list: the view stays, the banner says so, and the rest of the page works", async () => {
    await renderWith("#knowledge", { [DOCS]: byLang() }, () => answerRaw("/api/data/documents", "<!doctype html><p>Gateway</p>"));
    const banner = await screen.findByRole("alert");
    expect(banner).toHaveTextContent(/^The monitor can’t read the company’s data right now$/);
    expect(page().querySelectorAll(".sk")).toHaveLength(3);
    expect(byId("nav")).not.toBeNull();
    go("#live");
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Questions and answers");
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("keeps the list it has when a reading answers JSON null", async () => {
    const { calls } = await openKnowledge();
    go("#live");
    answerRaw("/api/data/documents", "null", "application/json");
    go("#knowledge");
    await waitFor(() => expect(reads(calls)).toHaveLength(2));
    expect(await screen.findByRole("alert")).toHaveTextContent(/^The monitor can’t read the company’s data right now$/);
    expect(rows()).toHaveLength(7);
  });

  it("draws a list that lacks its departments, types or passages: no department to choose, no type to name", async () => {
    await openKnowledge({ [DOCS]: { body: { documents: list().documents.slice(0, 1) } } });
    expect(rows()).toHaveLength(1);
    expect(options("kn-dept")).toEqual(["=Everyone"]);
    expect(options("kn-as")).toEqual(["=Leadership (reads everything)"]);
    expect(byId("kn-files")).toHaveAttribute("accept", "");
    expect(page().querySelector(".panel-head .note")).toHaveTextContent("0 passages");
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("does not read the list while another view is shown, nor on a language switch there", async () => {
    const { calls } = await openKnowledge();
    go("#people");
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    expect(reads(calls)).toHaveLength(1);
    go("#knowledge");
    await waitFor(() => expect(reads(calls).map((c) => c.url)).toEqual(["/api/data/documents?lang=en",
      "/api/data/documents?lang=uz"]));
  });
});

describe("reading the documents now", () => {
  it("is the main button only while a file waits to be read", async () => {
    await openKnowledge();
    const read = byId("kn-read");
    expect(read).toHaveClass("btn small primary", { exact: true });
    expect(read).toHaveAttribute("type", "button");
    expect(read).toHaveTextContent(/^Read now$/);
    expect(read.querySelector("svg.i.sm")).not.toBeNull();
  });

  it("is a plain button when every file has been read", async () => {
    const documents = list().documents.filter((d) => d.state !== "waiting");
    await openKnowledge({ [DOCS]: { body: list(false, { documents }) } });
    expect(byId("kn-read")).toHaveClass("btn small", { exact: true });
  });

  it("waits while the server reads, says how it went, then reads the list again", async () => {
    const { calls } = await openKnowledge({ "POST /api/data/documents/read": { body: {
      message: "Documents read: the agents use them from their next question.",
      detail: ["indexed 2 changed files, removed 0, total 7 files in 1.2s"] } } });
    const release = hold("/api/data/documents/read");
    const read = byId<HTMLButtonElement>("kn-read");
    act(() => {                                                        // a double click: the second comes before the
      read.dispatchEvent(new MouseEvent("click", { bubbles: true }));  // button can show it is busy, and sends nothing
      read.dispatchEvent(new MouseEvent("click", { bubbles: true }));
    });
    expect(read).toBeDisabled();
    expect(read).toHaveTextContent(/^Reading…$/);
    expect(read.querySelector(".typing")?.querySelectorAll("i")).toHaveLength(3);
    expect(read.querySelector("svg")).toBeNull();
    go("#live");                                                       // and it stays busy through a visit elsewhere
    go("#knowledge");
    await waitFor(() => expect(reads(calls)).toHaveLength(2));
    expect(byId("kn-read")).toBeDisabled();
    expect(byId("kn-read")).toHaveTextContent("Reading…");

    await release();
    const sent = calls.filter((c) => c.path === "/api/data/documents/read");
    expect(sent).toHaveLength(1);
    expect(sent[0].method).toBe("POST");
    expect(sent[0].url).toBe("/api/data/documents/read?lang=en");
    expect(sent[0].body).toEqual({});
    expect(sent[0].headers["content-type"]).toBe("application/json");
    expect(sent[0].headers["x-csrf-token"]).toBe("csrf-1");
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent(
      "Documents read: the agents use them from their next question."));
    expect(screen.getByRole("status")).toHaveClass("toast", "on");
    await waitFor(() => expect(reads(calls)).toHaveLength(3));
    await waitFor(() => expect(byId("kn-read")).toBeEnabled());
    expect(byId("kn-read")).toHaveTextContent(/^Read now$/);
  });

  it("says why the documents could not be read, and reads the list again", async () => {
    const { calls } = await openKnowledge({ "POST /api/data/documents/read": { status: 500, body: {
      error: "The documents could not be read now: No command 'knowledge:ingest'.", code: "data.read_failed" } } });
    await userEvent.click(byId("kn-read"));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent(
      "The documents could not be read now: No command 'knowledge:ingest'."));
    await waitFor(() => expect(reads(calls)).toHaveLength(2));
    await waitFor(() => expect(byId("kn-read")).toBeEnabled());
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("asks in the page's language", async () => {
    const { calls } = await openKnowledge({ "POST /api/data/documents/read": { body: {
      message: "Hujjatlar o'qildi: agentlar ulardan keyingi savoldan foydalanadi.", detail: [] } } });
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    await waitFor(() => expect(byId("kn-read")).toHaveTextContent("Hozir o‘qish"));
    const release = hold("/api/data/documents/read");
    await userEvent.click(byId("kn-read"));
    expect(byId("kn-read")).toHaveTextContent("O‘qilmoqda…");
    await release();
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Hujjatlar o'qildi"));
    expect(calls.find((c) => c.path === "/api/data/documents/read")!.url).toBe("/api/data/documents/read?lang=uz");
  });
});
