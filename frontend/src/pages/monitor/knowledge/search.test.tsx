import { act, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { renderMonitor } from "../../../test/monitor";
import type { Call } from "../../../test/server";
import { answerRaw, byLang, DOCS, found, hold } from "./fixtures";

const SEARCH = "/api/data/documents/search";
const byId = <T extends HTMLElement = HTMLElement>(id: string) => document.getElementById(id) as T;
const searches = (calls: Call[]) => calls.filter((c) => c.path === SEARCH);
const results = () => byId("kn-results");
const hits = () => Array.from(results().querySelectorAll(".hit"));
const marks = (hit: Element) => Array.from(hit.querySelectorAll(".hit-text mark")).map((m) => m.textContent);

/** The server answers what its route gives; the question asked is in `asked`. */
async function openKnowledge(answer: (call: Call) => { status?: number; body?: unknown } = () => ({ body: found() })) {
  const shown = await renderMonitor("#knowledge", { [DOCS]: byLang(), [`GET ${SEARCH}`]: answer });
  await waitFor(() => expect(byId("kn-q")).not.toBeNull());
  return shown;
}

async function ask(question: string) {
  await userEvent.clear(byId("kn-q"));
  await userEvent.type(byId("kn-q"), `${question}{Enter}`);
}

describe("what an agent would find", () => {
  it("asks as leadership, waits, then shows the passages, the ones that go into the answer marked", async () => {
    const { calls } = await openKnowledge();
    const release = hold(SEARCH);
    await ask("  How many vacation days do we have?  ");
    expect(results().querySelectorAll(":scope > .sk.l3")).toHaveLength(1);
    await release();
    await waitFor(() => expect(hits()).toHaveLength(2));
    expect(searches(calls).map((c) => c.url)).toEqual([
      "/api/data/documents/search?q=How%20many%20vacation%20days%20do%20we%20have%3F&dept=&lang=en"]);
    expect(searches(calls)[0].method).toBe("GET");

    const [first, second] = hits();
    expect(first).toHaveClass("hit used", { exact: true });
    expect(first.querySelector(".hit-head b")).toHaveTextContent("hr/rules.md");
    expect(first.querySelector(".hit-head .mini.real")).toHaveTextContent("goes into the answer");
    expect(first.querySelector(".hit-head .note")).toHaveTextContent("0.0608");
    expect(first.querySelector(".hit-text")!.textContent).toBe(
      "Vacation: every employee has 21 days a year.\nAsk HR two weeks before.");
    expect(marks(first)).toEqual(["Vacation", "days"]);
    expect(second).toHaveClass("hit", { exact: true });
    expect(second.querySelector(".mini")).toBeNull();
    expect(second.querySelector(".hit-head b")).toHaveTextContent("note:2026-09-30");
    expect(second.querySelector(".hit-head .note")).toHaveTextContent(/^0\.1$/);
    expect(marks(second)).toEqual(["How", "many", "days"]);
  });

  it("asks as one department's agent when one is chosen", async () => {
    const { calls } = await openKnowledge();
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "As" }), "hr");
    expect(searches(calls)).toEqual([]);                                // choosing does not search
    await userEvent.click(screen.getByRole("button", { name: "Search" }));
    expect(searches(calls)).toEqual([]);                                // nor does an empty question
    await ask("Ta'til");
    await waitFor(() => expect(searches(calls)).toHaveLength(1));
    expect(searches(calls)[0].url).toBe("/api/data/documents/search?q=Ta'til&dept=hr&lang=en");
  });

  it("marks the words in the passage's own text, so an & or a quote is never broken", async () => {
    await openKnowledge(() => ({ body: found({ query: "amp | quot | vacation", results: [
      { source: "hr/rules.md", title: null, score: 0.2, used: true, text: 'Vacation & "paid" leave: R&D too' }] }) }));
    await ask("amp quot vacation");
    await waitFor(() => expect(hits()).toHaveLength(1));
    expect(hits()[0].querySelector(".hit-text")!.textContent).toBe('Vacation & "paid" leave: R&D too');
    expect(marks(hits()[0])).toEqual(["Vacation"]);
  });

  it("shows the first 600 characters of a long passage, then “ …”", async () => {
    const text = `${"word ".repeat(130)}end`;                          // 653 characters
    await openKnowledge(() => ({ body: found({ query: "end", results: [
      { source: "a.md", title: null, score: 0.05, used: false, text }] }) }));
    await ask("the end");
    await waitFor(() => expect(hits()).toHaveLength(1));
    expect(hits()[0].querySelector(".hit-text")!.textContent).toBe(`${text.slice(0, 600)} …`);
    expect(marks(hits()[0])).toEqual([]);                              // its only word was cut off
  });

  it("says so when nothing is found", async () => {
    await openKnowledge(() => ({ body: { results: [], query: "" } }));
    await ask("is it");
    await waitFor(() => expect(results().querySelector("p.note")).toHaveTextContent(
      "Nothing found. The agent would answer without the documents."));
    expect(hits()).toEqual([]);
  });

  it("empties the results when asked an empty question, and sends nothing", async () => {
    const { calls } = await openKnowledge();
    await ask("vacation");
    await waitFor(() => expect(hits()).toHaveLength(2));
    await userEvent.clear(byId("kn-q"));
    await userEvent.type(byId("kn-q"), "   ");
    await userEvent.click(screen.getByRole("button", { name: "Search" }));
    expect(results()).toBeEmptyDOMElement();
    expect(searches(calls)).toHaveLength(1);
  });

  it("shows the server's refusal under the form", async () => {
    await openKnowledge(() => ({ status: 409, body: {
      error: "The company has no database yet, so web accounts cannot be kept.", code: "auth.no_db" } }));
    await ask("vacation");
    await waitFor(() => expect(results().querySelector("p.bad-text")).toHaveTextContent(
      "The company has no database yet, so web accounts cannot be kept."));
    expect(screen.queryByRole("alert")).toBeNull();                    // not the page's banner
  });

  it("says when the server cannot be reached", async () => {
    await openKnowledge(() => { throw new TypeError("Failed to fetch"); });
    await ask("vacation");
    await waitFor(() => expect(results().querySelector("p.bad-text")).toHaveTextContent(
      "The server did not answer. Check the connection, then try again."));
  });

  it("says the answer could not be read when it is not what a search sends, and the page stays", async () => {
    await openKnowledge(() => ({ body: { message: "ok" } }));
    await ask("vacation");
    await waitFor(() => expect(results().querySelector("p.bad-text")).toHaveTextContent(
      /^The monitor can’t read the company’s data right now$/));
    answerRaw(SEARCH, "null", "application/json");
    await ask("days");
    await waitFor(() => expect(results().querySelector(".sk")).toBeNull());
    expect(results().querySelector("p.bad-text")).toHaveTextContent(/^The monitor can’t read the company’s data right now$/);
    expect(byId("knowledge-page").querySelectorAll(".doc")).toHaveLength(7);
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    expect(results().querySelector("p.bad-text")).toHaveTextContent(
      /^Monitoring hozir kompaniya ma’lumotlarini o‘qiy olmayapti$/);
  });

  it("shows only the last question's answer", async () => {
    let n = 0;
    await openKnowledge(() => {
      n += 1;
      return { body: found({ results: [{ source: `answer ${n}.md`, title: null, score: 1, used: true, text: "x" }] }) };
    });
    const release = hold(SEARCH);
    await ask("first question");
    await ask("second question");
    await waitFor(() => expect(results().querySelector(".hit-head b")).toHaveTextContent("answer 2.md"));
    await release();
    expect(results().querySelector(".hit-head b")).toHaveTextContent("answer 2.md");
    expect(hits()).toHaveLength(1);
  });

  it("keeps the question, who asks and the passages while the list is read again", async () => {
    const { calls } = await openKnowledge();
    await userEvent.selectOptions(byId("kn-as"), "law");
    await ask("vacation");
    await waitFor(() => expect(hits()).toHaveLength(2));
    act(() => {
      window.history.pushState(null, "", "/#live");
      window.dispatchEvent(new PopStateEvent("popstate"));
    });
    act(() => {
      window.history.pushState(null, "", "/#knowledge");
      window.dispatchEvent(new PopStateEvent("popstate"));
    });
    await waitFor(() => expect(calls.filter((c) => c.path === "/api/data/documents")).toHaveLength(2));
    expect(byId<HTMLInputElement>("kn-q").value).toBe("vacation");
    expect(byId<HTMLSelectElement>("kn-as").value).toBe("law");
    expect(hits()).toHaveLength(2);
  });

  it("speaks the page's language", async () => {
    const { calls } = await openKnowledge();
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    expect(screen.getByRole("combobox", { name: "Kim sifatida" })).toBe(byId("kn-as"));
    expect(byId("kn-search").closest("section")!.querySelector("h3")).toHaveTextContent("Agent nimani topadi?");
    await ask("ta’til");
    await waitFor(() => expect(hits()[0].querySelector(".mini")).toHaveTextContent("javobga kiradi"));
    expect(new URL(searches(calls)[0].url, "http://x").searchParams.get("lang")).toBe("uz");
  });
});
