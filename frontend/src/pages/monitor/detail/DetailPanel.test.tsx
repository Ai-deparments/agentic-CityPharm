import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { card, META, renderMonitor } from "../../../test/monitor";
import type { Routes } from "../../../test/server";
import { hue } from "../format";
import {
  acc, aside, body, contextCalls, detail, farEnd, feedCalls, go, hold, idOf, itemCalls, items, pages, rows, run, T, toastText, wait,
} from "./fixtures";
import type { DetailItem } from "./types";

const panel = () => within(aside());
const AZIZ = { id: 17, name: "Aziz Karimov", kind: "member" as const, member: "Aziz" };

/** The page with the question `id` open (the address names it), once it has been read. */
async function open(list: DetailItem[], id = list[0].id, routes: Routes = {}, hash = `#live?item=${id}`) {
  const page = await renderMonitor(hash, { "GET /api/monitor/item": items(list), ...routes });
  await waitFor(() => expect(body().querySelector(".sk")).toBeNull());
  return page;
}

/** A question answered with a delegation, tools, documents, a model bill, approvals and every kind of source. */
const FULL = detail(5, {
  seconds: 12, cost: 0.0421, answered_at: T(12), chain: ["leadership.coo", "bi.bi"], voice: true,
  question: "Bugungi savdo qancha?\nFilial bo‘yicha", flag: "asked for a password, key or token",
  answers: [{ id: 500, at: T(12), text: "Bugun:\n- **42** mln so‘m\n- batafsil: https://example.com/report.", status: "undelivered",
    error: null, media: [{ kind: "photo", url: "https://files.example/x.png" }] }],
  runs: [
    run(50, { started: T(1), finished: T(12) }),
    run(51, { parent: 50, agent: "bi.bi", kind: "delegation", task: "Bugungi savdoni toping", started: T(3), finished: T(9) }),
    run(52, { parent: 51, agent: "hr.hr", kind: "delegation", status: "failed", started: T(5), finished: T(6) }),
  ],
  events: [
    { id: 900, at: T(4), run: 51, agent: "bi.bi", kind: "tool", name: "pos__sales_summary", error: false, demo: true,
      input: '{"day":"2026-10-08","branch":"Chilonzor"}' },
    { id: 901, at: T(4.5), run: 51, agent: "bi.bi", kind: "tool", name: "delegate", error: false, demo: false, input: "{}" },
    { id: 902, at: T(7), run: 51, agent: "bi.bi", kind: "sources", detail: { sources: ["price.pdf", "menu.docx"] } },
    { id: 903, at: T(10), run: 50, agent: "leadership.coo", kind: "tool", name: "web_search", error: true, demo: false, input: "{}" },
    { id: 904, at: T(8), run: 51, agent: "bi.bi", kind: "tool", name: "pos__stock", error: false, demo: false, input: "" },
    { id: 905, at: T(8.5), run: 51, agent: "bi.bi", kind: "answer_corrected", detail: {} },
  ],
  sources: [
    { type: "system", calls: 2, errors: 1, cap: "pos", label: "Iiko (restaurant POS)", mode: "mock", tools: ["sales_summary", "stock"], demo: true },
    { type: "documents", calls: 0, errors: 0, items: ["price.pdf", "menu.docx"] },
    { type: "package", calls: 3, errors: 0, cap: "hh", label: "hh.uz", mode: null, tools: ["search_vacancies"], demo: false },
    { type: "memory", calls: 1, errors: 0 },
    { type: "history", calls: 2, errors: 0 },
    { type: "web", calls: 1, errors: 0, links: ["https://example.com/report", "http://old.example.org/a"] },
  ],
  models: [
    { model: "claude-opus-5-5", calls: 3, input: 1000, output: 200, cache_read: 500, cache_write: 0, cost: 0.03 },
    { model: "speech:openrouter", calls: 1, input: 0, output: 0, cache_read: 0, cache_write: 0, cost: 0.0121 },
    { model: null, calls: 2, input: 5, output: 1, cache_read: 0, cache_write: 0, cost: 0 },
  ],
  approval_list: [
    { id: 1, agent: "bi.bi", approver: "Aziz", action: "Send the invoice", reason: "over the limit", status: "pending",
      decided_by: null, at: T(6), decided_at: null },
    { id: 2, agent: "bi.bi", approver: null, action: "Pay", reason: null, status: "approved", decided_by: "Aziz", at: T(6), decided_at: T(7) },
    { id: 3, agent: "bi.bi", approver: "Aziz", action: "Refund", reason: null, status: "running", decided_by: null, at: null, decided_at: null },
    { id: 4, agent: null, approver: null, action: "Odd", reason: null, status: "weird", decided_by: null, at: null, decided_at: null },
  ],
});

afterEach(() => {
  Reflect.deleteProperty(window.navigator, "clipboard");
});

describe("the detail panel: opening and reading a question", () => {
  it("stays hidden until a question is open, then reads it — in the page's language — over a skeleton", async () => {
    const { calls } = await renderMonitor("#live", { "GET /api/monitor/item": items([detail(5)]) });
    expect(aside()).not.toBeVisible();
    expect(aside()).toHaveAttribute("aria-label", "Question");
    const release = hold("/api/monitor/item");
    go("#live?item=5");
    expect(aside()).toBeVisible();
    expect(document.getElementById("app")).toHaveClass("with-detail");
    expect(document.getElementById("detail-title")).toHaveTextContent("Question #5");
    expect([...body().children].map((el) => el.className)).toEqual(["sk l1", "sk l2", "sk l3"]);
    await release();
    expect(await panel().findByText("Answer 5")).toBeInTheDocument();
    expect(body().querySelector(".sk")).toBeNull();
    const sent = itemCalls(calls);
    expect(sent).toHaveLength(1);
    expect(sent[0]).toMatchObject({ method: "GET", url: "/api/monitor/item?id=5&lang=en", body: undefined });
    expect(sent[0].headers["x-csrf-token"]).toBeUndefined();
  });

  it("carries the one-time key with its reads, as every read of the page", async () => {
    window.sessionStorage.setItem("agentco-token", "one-time-key");
    const { calls } = await open([detail(5)], 5, { "GET /api/monitor/context": { body: { messages: [] } } });
    await userEvent.click(panel().getByRole("button", { name: "Earlier in this conversation" }));
    await panel().findByText("Nothing earlier in this conversation.");
    expect(itemCalls(calls)[0].headers["x-agentco-token"]).toBe("one-time-key");
    expect(contextCalls(calls)[0].headers["x-agentco-token"]).toBe("one-time-key");
  });

  it("shows who asked: their role, Telegram username, and a way to all their questions", async () => {
    await open([detail(5, { person: AZIZ, identities: [{ channel: "api", username: "app-user" },
      { channel: "telegram", username: null }, { channel: "telegram", username: "aziz_k" }] })]);
    const who = body().querySelector(".who-block")!;
    expect(who.querySelector(".av.lg")).toHaveTextContent("AK");
    expect(who.querySelector("h2")).toHaveTextContent(/^Aziz Karimov$/);
    expect([...who.querySelectorAll(".sub > span")].map((s) => s.textContent)).toEqual(["HR manager", "@aziz_k"]);
    expect(within(who as HTMLElement).getByRole("button")).toHaveTextContent("All questions from Aziz Karimov →");
    expect(within(who as HTMLElement).getByRole("button")).toHaveClass("via", "linky");
  });

  it("marks the owner, a guest and an app, and has no link for a person without an id", async () => {
    await open([
      detail(5),
      detail(6, { person: { id: 20, name: "Dilnoza", kind: "guest", member: null } }),
      detail(7, { person: { id: 0, name: "Shop", kind: "app", member: null } }),
    ]);
    expect(body().querySelector("h2 .tag.owner")).toHaveTextContent("Owner");
    go("#live?item=6");
    await panel().findByText("Answer 6");
    expect(body().querySelector("h2 .tag.guest")).toHaveTextContent("Guest");
    expect(body().querySelector("h2 .tag.owner")).toBeNull();
    go("#live?item=7");
    await panel().findByText("Answer 7");
    expect(body().querySelector("h2 .tag.app")).toHaveTextContent("App");
    expect(body().querySelector(".who-block .av.lg.app svg")).not.toBeNull();
    expect((body().querySelector(".who-block .av.lg") as HTMLElement).style.getPropertyValue("--c")).toBe("#0e9f8e");
    expect(body().querySelector(".who-block .linky")).toBeNull();
    expect(rows()[0].querySelector<HTMLElement>(".x")!.style.getPropertyValue("--c")).toBe("#0e9f8e");   // as its avatar
  });

  it("shows the bot and its group, the time on the company's clock, the status and the cost", async () => {
    await open([detail(5, { chat: { kind: "group", title: "Sotuv <jamoa>" } })]);
    const facts = [...body().querySelectorAll(".facts > .fact")];
    expect(facts.map((x) => x.textContent)).toEqual(["Main bot · Sotuv <jamoa>", "8 Oct 2026, 13:30:00", "Answered in 5.0 s", "$0.012"]);
    expect(facts[0].querySelector("span.via")).not.toBeNull();
    expect(facts[2].querySelector(".status.answered svg")).not.toBeNull();
  });

  it("leaves the cost out when there is none, and shows a missing answer time as —", async () => {
    await open([detail(5, { cost: 0, seconds: null, answers: [] })]);
    expect([...body().querySelectorAll(".facts > .fact")].map((x) => x.textContent))
      .toEqual(["Main bot", "8 Oct 2026, 13:30:00", "Answered in —"]);
    expect(acc("how")).toBeNull();                         // only "asked": nothing to show of how it was answered
  });

  it("says why a question was flagged, in the page's language, and shows a reason it does not know as it is", async () => {
    await open([FULL, detail(6, { flag: "something new the server says" })]);
    const box = body().querySelector(".alert-box.bad")!;
    expect(box.querySelector("b")).toHaveTextContent("Worth a look: Asked for a password, key or token");
    expect(box.querySelector("span")).toHaveTextContent("Flagged by a simple check.");
    go("#live?item=6");
    await panel().findByText("Answer 6");
    expect(body().querySelector(".alert-box b")).toHaveTextContent("Worth a look: something new the server says");
  });

  it("shows the conversation: the question (a voice one marked), each answer with its list, links and files", async () => {
    await open([FULL]);
    const [question, answer] = [...body().querySelectorAll(".thread > .msg")];
    expect(question).not.toHaveClass("out");
    expect(question.querySelector(".by")).toHaveTextContent("Jasur13:30");
    expect(question.querySelector(".by time")).toHaveAttribute("title", "8 Oct 2026, 13:30:00");
    expect(question.querySelector(".q-text")!.textContent).toBe(" Voice Bugungi savdo qancha?\nFilial bo‘yicha");
    expect(question.querySelector(".q-text .mini.plain")).toHaveTextContent("Voice");
    expect(answer).toHaveClass("out");
    expect((answer as HTMLElement).style.getPropertyValue("--c")).toBe("#7c5ce0");
    expect(answer.querySelector(".av.agent.sm")).toHaveAttribute("title", "Zarina · COO");
    expect(answer.querySelector(".av.agent.sm")).toHaveTextContent("ZA");
    expect(answer.querySelector(".by")).toHaveTextContent("ZarinaCOO13:30Answer not delivered");
    expect(answer.querySelector(".by .mini.err")).toHaveTextContent("Answer not delivered");
    const bubble = answer.querySelector(".bubble")!;
    expect(bubble.innerHTML).toBe('<p>Bugun:</p><ul><li><b>42</b> mln so‘m</li><li>batafsil: <a href="https://example.com/report" '
      + 'target="_blank" rel="noopener noreferrer">https://example.com/report</a>.</li></ul><p class="note">📎 1</p>');
  });

  it("says (no text) for an empty answer or question, and never turns what was written into markup", async () => {
    await open([detail(5, { question: "<b>hi</b> **not bold**", answers: [
      { id: 1, at: T(3), text: "  ", status: "sent", error: null, media: null },
      { id: 2, at: T(4), text: "<img src=x onerror=alert(1)>", status: "sent", error: null, media: [] },
    ] }), detail(6, { question: "", voice: true })]);
    const bubbles = [...body().querySelectorAll(".msg .bubble")];
    expect(bubbles[0].querySelector(".q-text")!.innerHTML).toBe("&lt;b&gt;hi&lt;/b&gt; **not bold**");
    expect(bubbles[1].innerHTML).toBe("(no text)");
    expect(bubbles[2].innerHTML).toBe("<p>&lt;img src=x onerror=alert(1)&gt;</p>");
    go("#live?item=6");                                        // as its card says it (the old panel left it empty)
    await panel().findByText("Answer 6");
    expect(body().querySelector(".msg .q-text")!.textContent).toBe(" Voice (no text)");
  });

  it("puts every answer in the name of the agent first asked, and a delegation whose parent is not there under it", async () => {
    await open([
      detail(5, { chain: ["bi.bi", "hr.hr"], runs: [run(50, { agent: "bi.bi" }),
        run(51, { parent: 999, agent: "hr.hr", kind: "delegation", started: T(2), finished: null })] }),
      detail(6, { agent: "hr.hr", chain: [] }),
    ]);
    const answer = body().querySelector(".thread > .msg.out")!;
    expect(answer.querySelector(".by b")).toHaveTextContent("Analyst");
    expect(answer.querySelector(".by > span")).toHaveTextContent("Analytics");
    expect((answer as HTMLElement).style.getPropertyValue("--c")).toBe("#2f8fd8");
    expect(rows().map((r) => r.querySelector(".x")!.textContent))
      .toEqual(["Jasur asked Zarina", "Analyst asked HR manager", "Analyst answered"]);
    go("#live?item=6");                                        // no chain: the agent the question went to
    await panel().findByText("Answer 6");
    expect(body().querySelector(".thread > .msg.out .by b")).toHaveTextContent("HR manager");
    expect(rows().map((r) => r.querySelector(".x")!.textContent)).toEqual(["Jasur asked HR manager", "HR manager answered"]);
  });

  it("tells why a question was refused or not answered", async () => {
    await open([
      detail(1, { status: "refused", error: "reach", answers: [], runs: [], seconds: null }),
      detail(2, { status: "refused", error: "forbidden", answers: [], runs: [], seconds: null }),
      detail(3, { status: "refused", error: null, answers: [], runs: [], seconds: null }),
      detail(4, { status: "failed", error: "budget", answers: [], seconds: null }),
      detail(6, { status: "failed", error: "RateLimitError", why: "the model is busy", answers: [], seconds: null }),
      detail(7, { status: "failed", error: "front:blocked", answers: [], seconds: null, runs: [] }),
    ], 1);
    const bubble = () => body().querySelector(".thread > .bubble")!;
    expect(bubble()).toHaveClass("bubble", "refused");
    expect(bubble()).toHaveTextContent("This bot does not reach Zarina");
    expect(bubble().querySelector("svg")).not.toBeNull();
    expect(body().querySelector(".facts .status.refused")).toHaveTextContent("Refused");
    expect(rows().map((r) => r.querySelector(".x")!.textContent)).toEqual(["Jasur asked Zarina", "Refused before any work started"]);
    expect(rows()[1].querySelector(".x")).toHaveClass("x", "warn");
    const next = async (id: number, text: string) => {
      go(`#live?item=${id}`);
      await waitFor(() => expect(bubble()).toHaveTextContent(text));
    };
    await next(2, "Jasur may not ask Zarina");
    await next(3, "Refused");
    await next(4, "Not answered: the daily budget was reached");
    expect(bubble()).toHaveClass("failed");
    expect(body().querySelector(".facts .status.failed")).toHaveTextContent("Failed");
    expect(rows().map((r) => r.textContent)).toEqual(["+0.0 sJasur asked Zarina", "+0.0 sStopped: the daily budget was reached"]);
    expect(rows()[1].querySelector(".x")).toHaveClass("bad");
    await next(6, "Not answered: the model is busy");
    await next(7, "Not answered: blocked");
    expect(rows().map((r) => r.textContent)).toEqual(["+0.0 sJasur asked Zarina", "+0.0 sStopped: blocked"]);
  });

  it("shows a question being answered: a running clock, what the agents are doing now, still working", async () => {
    const answering = detail(5, { status: "answering", at: "2026-10-08T08:59:30+00:00", answers: [], seconds: null,
      answer: null, runs: [run(50, { status: "running", finished: null, started: "2026-10-08T08:59:31+00:00" })] });
    const { stream } = await open([answering]);
    expect(body().querySelector(".facts .status.answering .typing")).not.toBeNull();
    expect(body().querySelector(".facts .status.answering")).toHaveTextContent(/^Answering · 0:3\d$/);
    const wait_ = () => body().querySelector(".thread .msg.out .bubble.wait")!;
    expect(wait_()).toHaveTextContent("Getting started");
    expect(body().querySelector(".thread .msg.out .av.agent")).toHaveTextContent("ZA");
    stream().send({ type: "live", now: META.now, live: [{ run: 50, message: 5, kind: "question", agent: "leadership.coo",
      started: META.now, doing: { agent: "leadership.coo", what: "thinking" }, steps: [] }] });
    expect(wait_()).toHaveTextContent("Zarina is thinking");
    stream().send({ type: "live", now: META.now, live: [{ run: 50, message: 5, kind: "question", agent: "leadership.coo",
      started: META.now, doing: { agent: "bi.bi", what: "tool", tool: "pos__sales_summary", at: null }, steps: [] }] });
    expect(wait_()).toHaveTextContent("Analyst is using Iiko (restaurant POS) · sales summary");
    const last = rows()[rows().length - 1];
    expect(last.querySelector(".x .muted")).toHaveTextContent("Still working…");
    expect(acc("how")!.open).toBe(true);
    expect(body().querySelector(".thread > .bubble")).toBeNull();
    const seconds = () => Number(body().querySelector(".facts .status.answering")!.textContent!.match(/^Answering · 0:(\d\d)$/)![1]);
    const before = seconds();
    await waitFor(() => expect(seconds()).toBeGreaterThan(before), { timeout: 2500 });   // the clock runs
  });

  it("keeps what the agents were doing when the question leaves the work in progress, until it is read again", async () => {
    const working = (id: number) => detail(id, { status: "answering", answers: [], seconds: null, answer: null,
      runs: [run(id * 10, { status: "running", finished: null })] });
    let five = working(5);
    const { calls, stream } = await open([], 5, { "GET /api/monitor/item": items(() => [five, working(6)]) });
    const wait_ = () => body().querySelector(".thread .msg.out .bubble.wait");
    expect(wait_()).toHaveTextContent("Getting started");
    stream().send({ type: "live", now: META.now, live: [{ run: 50, message: 5, kind: "question", agent: "leadership.coo",
      started: META.now, doing: { agent: "leadership.coo", what: "thinking" }, steps: [] }] });
    expect(wait_()).toHaveTextContent("Zarina is thinking");
    go("#live?item=6");                                       // another question at work, never seen by the stream
    await waitFor(() => expect(wait_()).toHaveTextContent("Getting started"));
    go("#live?item=5");
    await waitFor(() => expect(wait_()).toHaveTextContent("Zarina is thinking"));
    const read = itemCalls(calls).length;
    five = detail(5);
    stream().send({ type: "item", item: card(5) });           // answered: the server says so, then the work without it
    stream().send({ type: "live", now: META.now, live: [] });
    expect(wait_()).toHaveTextContent("Zarina is thinking");  // not "Getting started" while it waits to be read again
    expect(itemCalls(calls)).toHaveLength(read);
    await wait(950);
    await waitFor(() => expect(wait_()).toBeNull());
    expect(panel().getByText("Answer 5")).toBeInTheDocument();
    expect(itemCalls(calls)).toHaveLength(read + 1);
  });
});

describe("the detail panel: how it was answered, sources, cost, approvals, ids", () => {
  it("opens the accordions a question needs, with their counts", async () => {
    await open([FULL]);
    const shown = [...body().querySelectorAll<HTMLDetailsElement>("details.acc")];
    expect(shown.map((d) => [d.dataset.key, d.open, d.querySelector("summary .ttl")!.textContent,
      d.querySelector("summary .hint")?.textContent ?? null])).toEqual([
      ["how", true, "How it was answered", "12 s"],
      ["sources", true, "Sources", "6"],
      ["cost", false, "Cost and models", "$0.042"],
      ["approvals", true, "Approvals", "4"],
      ["tech", false, "Technical details", null],
    ]);
    expect(acc("sources")!.querySelector("summary .ico")).toHaveClass("ico", "warn");
    expect(acc("how")!.querySelector("summary .ico")!.className).toBe("ico");
    expect(acc("tech")!.querySelector("summary .chev svg")).toHaveClass("i", "sm");
  });

  it("draws the delegations, tools and documents in time order, each at its depth, with their colour", async () => {
    await open([FULL]);
    const line = (r: HTMLElement) => (r.querySelector(".x > details > summary") ?? r.querySelector(".x"))!.textContent;
    expect(rows().map((r) => [r.querySelector(".t")!.textContent, line(r)])).toEqual([
      ["+0.0 s", "Jasur asked Zarina"],
      ["+3.0 s", "Zarina asked Analyst"],
      ["+4.0 s", "Analyst used Iiko (restaurant POS) · sales summarydemo data"],
      ["+5.0 s", "Analyst asked HR manager"],
      ["+6.0 s", "HR manager reported back · 1.0 s failed"],
      ["+7.0 s", "Found in documents: price.pdf, menu.docx"],
      ["+8.0 s", "Analyst used Iiko (restaurant POS) · stockreal data"],
      ["+9.0 s", "Analyst reported back · 6.0 s"],
      ["+10 s", "Zarina used web search1 failed"],
      ["+12 s", "Zarina answered"],
    ]);
    const x = rows().map((r) => r.querySelector<HTMLElement>(".x")!);
    expect(x.map((el) => el.className)).toEqual(["x", "x", "x", "x", "x bad", "x", "x", "x ok", "x bad", "x ok"]);
    expect(x.map((el) => el.style.getPropertyValue("--d"))).toEqual(["0", "0", "1", "1", "2", "1", "1", "1", "0", "0"]);
    expect(x.map((el) => el.style.getPropertyValue("--c"))).toEqual([
      hue("Jasur"), "#2f8fd8", "#2f8fd8", hue("hr.hr"), hue("hr.hr"), "#2f8fd8", "#2f8fd8", "#2f8fd8", "#7c5ce0", ""]);
    expect(rows()[1].querySelector(".t")).toHaveAttribute("title", "8 Oct 2026, 13:30:03");
    expect(x[1].querySelector("details > summary")).toHaveTextContent("Zarina asked Analyst");
    expect(x[1].querySelector("details > .task")).toHaveTextContent("Bugungi savdoni toping");
    expect(x[2].querySelector("summary .mini.demo")).toHaveTextContent("demo data");
    expect(x[2].querySelector("details > pre")!.textContent).toBe('{\n  "day": "2026-10-08",\n  "branch": "Chilonzor"\n}');
    expect(x[4].querySelector(".muted")).toHaveTextContent("· 1.0 s");
    expect(x[4].querySelector(".mini.err")).toHaveTextContent("failed");
    expect(x[5].querySelector(".muted")).toHaveTextContent("price.pdf, menu.docx");
    expect(x[6].querySelector("details")).toBeNull();      // no input: nothing to open
    expect(x[6].querySelector(".mini.real")).toHaveTextContent("real data");
    expect(x[8].querySelector("details")).toBeNull();      // "{}"
    expect(x[8].querySelector(".mini.err")).toHaveTextContent("1 failed");
  });

  it("draws the other events the server records, and a row without a time without breaking", async () => {
    await open([detail(5, { answers: [], seconds: null, runs: [run(50, { finished: null })], events: [
      { id: 1, at: T(1), run: 50, agent: "leadership.coo", kind: "delegate_denied", detail: { to: "bi.bi" } },
      { id: 2, at: T(2), run: 50, agent: "leadership.coo", kind: "notify_denied", detail: { to: "Aziz", why: "no" } },
      { id: 3, at: T(3), run: 50, agent: "leadership.coo", kind: "approval_requested", detail: { id: 7, tool: "pos:refund", approver: "Aziz" } },
      { id: 4, at: T(4), run: 50, agent: "leadership.coo", kind: "notify", detail: { to: "Aziz", text: "Diqqat: zaxira kam" } },
      { id: 5, at: T(5), run: 50, agent: "leadership.coo", kind: "report", detail: { to: "ceo", text: "" } },
      { id: 6, at: T(6), run: 50, agent: "leadership.coo", kind: "budget_stop", detail: { spent: 20, budget: 20 } },
      { id: 7, at: T(7), run: 50, agent: "leadership.coo", kind: "cut_off", detail: { steps: 30 } },
      { id: 8, at: T(8), run: 50, agent: "leadership.coo", kind: "connector_error", detail: { capability: "pos", error: "timeout" } },
      { id: 9, at: T(9), run: 50, agent: null, kind: "delegate_denied", detail: { cut: true } },
      { id: 10, at: null, run: 99, agent: "bi.bi", kind: "cut_off", detail: {} },
      { id: 11, at: T(9), run: 50, agent: "leadership.coo", kind: "context_error", detail: {} },
    ] })]);
    expect(rows().map((r) => [r.querySelector(".t")!.textContent, r.querySelector(".x")!.textContent, r.querySelector(".x")!.className]))
      .toEqual([
        ["+0.0 s", "Jasur asked Zarina", "x"],
        ["+1.0 s", "Zarina tried to reach Analyst — not allowed", "x bad"],
        ["+2.0 s", "Zarina tried to reach Aziz — not allowed", "x bad"],
        ["+3.0 s", "Zarina asked Aziz to approve Iiko (restaurant POS) · refund", "x warn"],
        ["+4.0 s", "Zarina sent a message to AzizDiqqat: zaxira kam", "x"],
        ["+5.0 s", "Zarina reported to the manager", "x"],
        ["+6.0 s", "Stopped: the daily budget was reached", "x bad"],
        ["+7.0 s", "The answer was cut off (too long)", "x warn"],
        ["+8.0 s", "A system did not answer: timeout", "x bad"],
        ["+9.0 s", "? tried to reach ? — not allowed", "x bad"],
        ["—", "The answer was cut off (too long)", "x warn"],
      ]);
    expect(rows()[4].querySelector("details > .task")).toHaveTextContent("Diqqat: zaxira kam");
    expect(rows()[5].querySelector("details")).toBeNull();
    expect(rows()[9].querySelector<HTMLElement>(".x")!.style.getPropertyValue("--c")).toBe("");   // no agent: no colour
    expect(rows()[10].querySelector(".t")).not.toHaveAttribute("title");
    expect(rows()[10].querySelector<HTMLElement>(".x")!.style.getPropertyValue("--d")).toBe("0");
  });

  it("lists the sources: systems (demo or real), documents, tools, memory, earlier messages, the web", async () => {
    await open([FULL]);
    const list = [...acc("sources")!.querySelectorAll(".sources > .source")];
    expect(list.map((s) => [s.className, s.querySelector(".ico svg") !== null, s.querySelector("b")!.textContent])).toEqual([
      ["source demo", true, "Iiko (restaurant POS) demo data1 failed"],
      ["source", true, "Company documents"],
      ["source", true, "Tool: hh.uz"],
      ["source", true, "Company memory"],
      ["source", true, "Earlier messages of this conversation"],
      ["source", true, "The internet"],
    ]);
    expect([...list[0].querySelectorAll(".s")].map((s) => s.textContent)).toEqual(["sales summary · stock · 2×",
      "Sample data from a system that is not connected yet — not the company’s real numbers."]);
    expect(list[0].querySelector("b .mini.demo")).not.toBeNull();
    expect(list[0].querySelector("b .mini.err")).toHaveTextContent("1 failed");
    expect([...list[1].querySelectorAll("li > span")].map((s) => s.textContent)).toEqual(["price.pdf", "menu.docx"]);
    expect(list[2].querySelector(".s")).toHaveTextContent("search vacancies · 3×");
    expect(list[3].querySelector(".s")).toHaveTextContent("1×");
    expect(list[4].querySelector(".s")).toHaveTextContent("2×");
    expect(list[5].querySelector(".s")).toHaveTextContent(/^1 search$/);
    const links = [...list[5].querySelectorAll("li > a")];
    expect(links.map((a) => [a.textContent, a.getAttribute("href"), a.getAttribute("target"), a.getAttribute("rel")])).toEqual([
      ["example.com/report", "https://example.com/report", "_blank", "noopener noreferrer"],
      ["old.example.org/a", "http://old.example.org/a", "_blank", "noopener noreferrer"],
    ]);
  });

  it("says when no source was used, and marks a real system's data as real", async () => {
    await open([detail(5), detail(6, { sources: [{ type: "system", calls: 1, errors: 0, cap: "pos", label: "Iiko",
      mode: "real", tools: ["stock"], demo: false }, { type: "web", calls: 0, errors: 0, links: [] }] }),
    detail(7, { sources: [{ type: "web", calls: 3, errors: 0, links: [] }] })]);
    expect(acc("sources")!.open).toBe(false);
    expect(acc("sources")!.querySelector("summary .ico")!.className).toBe("ico");
    expect(acc("sources")!.querySelector("summary .hint")).toBeNull();
    expect(acc("sources")!.querySelector(".in > p.note")).toHaveTextContent(
      "No systems, documents or web pages were used: the answer comes from the agent’s own knowledge and instructions.");
    go("#live?item=6");
    await panel().findByText("Answer 6");
    expect(acc("sources")!.querySelector("summary .ico")).toHaveClass("ok");
    const [system, web] = [...acc("sources")!.querySelectorAll(".source")];
    expect(system.className).toBe("source");
    expect(system.querySelector("b .mini.real")).toHaveTextContent("real data");
    expect(system.querySelectorAll(".s")[1]).toHaveTextContent("Live data from the company’s system.");
    expect(web.querySelector(".s")).toBeNull();
    expect(web.querySelector("ul")).toBeNull();
    go("#live?item=7");
    await panel().findByText("Answer 7");
    expect(acc("sources")!.querySelector(".source .s")).toHaveTextContent(/^3 searches$/);
  });

  it("shows what each model cost, and the approvals asked for", async () => {
    await open([FULL]);
    const cost = acc("cost")!.querySelector(".in > .scroll-x > table.table")!;   // scrolls sideways on a phone
    expect([...cost.querySelectorAll("th")].map((th) => [th.textContent, th.className])).toEqual([
      ["Model", ""], ["Calls", "r"], ["Tokens in", "r"], ["Tokens out", "r"], ["Cost", "r"]]);
    expect([...cost.querySelectorAll("tbody tr")].map((tr) => [...tr.querySelectorAll("td")].map((td) => td.textContent))).toEqual([
      ["Opus 5.5", "3", "1,500", "200", "$0.030"],
      ["speech:openrouter", "1", "0", "0", "$0.012"],
      ["", "2", "5", "1", "$0"],
      ["Total", "6", "", "12 s", "$0.042"],
    ]);
    const approvals = acc("approvals")!.querySelector("table.table")!;
    expect(approvals.querySelector("thead")).toBeNull();
    expect([...approvals.querySelectorAll("tbody tr")].map((tr) => [tr.querySelector("td b")!.textContent,
      tr.querySelector("td .note")!.textContent, tr.querySelectorAll("td")[1].textContent,
      tr.querySelector(".mini")!.className, tr.querySelector(".mini")!.textContent])).toEqual([
      ["Send the invoice", "over the limit", "Aziz", "mini demo", "waiting"],
      ["Pay", "", "", "mini real", "approved"],
      ["Refund", "", "Aziz", "mini err", "running"],
      ["Odd", "", "", "mini err", "weird"],
    ]);
  });

  it("shows the ids, and copies them", async () => {
    const writeText = vi.fn(async () => undefined);
    Object.defineProperty(window.navigator, "clipboard", { value: { writeText }, configurable: true });
    await open([FULL]);
    expect([...acc("tech")!.querySelectorAll("dl.ids > *")].map((el) => `${el.tagName}:${el.textContent}`)).toEqual([
      "DT:message", "DD:5", "DT:conversation", "DD:42", "DT:runs", "DD:50, 51, 52", "DT:steps", "DD:2"]);
    await userEvent.click(panel().getByRole("button", { name: "Copy" }));
    expect(writeText).toHaveBeenCalledWith("message 5 · conversation 42 · runs 50,51,52");
    await waitFor(() => expect(toastText()).toBe("Copied"));
    expect(document.getElementById("toast")).toHaveClass("on");
  });

  it("shows what it would have copied when the browser does not let it", async () => {
    Object.defineProperty(window.navigator, "clipboard", { value: undefined, configurable: true });
    await open([detail(5, { conversation: null, runs: [], steps: 0 })]);
    expect([...acc("tech")!.querySelectorAll("dd")].map((dd) => dd.textContent)).toEqual(["5", "—", "—", "0"]);
    await userEvent.click(panel().getByRole("button", { name: "Copy" }));
    await waitFor(() => expect(toastText()).toBe("message 5 · conversation null · runs "));
  });

  it("shows what it would have copied when the browser refuses to copy", async () => {
    const writeText = vi.fn(async () => {
      throw new DOMException("Write permission denied.", "NotAllowedError");
    });
    Object.defineProperty(window.navigator, "clipboard", { value: { writeText }, configurable: true });
    await open([detail(5)]);
    await userEvent.click(panel().getByRole("button", { name: "Copy" }));
    expect(writeText).toHaveBeenCalledTimes(1);
    await waitFor(() => expect(toastText()).toBe("message 5 · conversation 42 · runs 50"));
  });
});

describe("the detail panel: earlier messages", () => {
  const EARLIER = [
    { id: 1, at: "2026-10-08T08:20:00+00:00", direction: "in", status: "answered", text: "**Salom**\n# Savol", sender: "Jasur Karimov" },
    { id: 2, at: "2026-10-08T08:21:05+00:00", direction: "out", status: "sent", text: "Va alaykum", sender: null },
  ];

  it("reads them on request — once — and keeps them while the question refreshes", async () => {
    const { calls, stream } = await open([detail(5)], 5, { "GET /api/monitor/context": { body: { messages: EARLIER } } });
    const release = hold("/api/monitor/context");
    const button = panel().getByRole("button", { name: "Earlier in this conversation" });
    expect(button).toHaveClass("earlier-btn");
    await userEvent.click(button);
    await userEvent.click(button);
    await release();
    await waitFor(() => expect(body().querySelector(".thread > .earlier")).not.toBeNull());
    const list = body().querySelector(".thread > .earlier")!;
    expect(contextCalls(calls)).toHaveLength(1);
    expect(contextCalls(calls)[0]).toMatchObject({ method: "GET", url: "/api/monitor/context?id=5&lang=en", body: undefined });
    expect(contextCalls(calls)[0].headers["x-csrf-token"]).toBeUndefined();                // a read: no CSRF value
    expect([...list.querySelectorAll(".m")].map((m) => [m.querySelector("b")!.textContent, m.querySelector("b")!.getAttribute("title"),
      m.querySelector("span")!.textContent])).toEqual([
      ["Jasur · 13:20", "Jasur Karimov · 8 Oct 2026, 13:20:00", "Salom\nSavol"],
      ["AI · 13:21", "AI · 8 Oct 2026, 13:21:05", "Va alaykum"],
    ]);
    expect(panel().queryByRole("button", { name: "Earlier in this conversation" })).toBeNull();
    expect(body().querySelector(".thread")!.firstElementChild).toHaveClass("earlier");
    stream().send({ type: "item", item: card(5) });
    await wait(950);
    await waitFor(() => expect(itemCalls(calls)).toHaveLength(2));
    expect(body().querySelector(".thread > .earlier")).not.toBeNull();
    go("#live?item=6");
    await waitFor(() => expect(body().querySelector(".banner.bad")).toHaveTextContent("no such question"));
    go("#live?item=5");
    expect(await panel().findByRole("button", { name: "Earlier in this conversation" })).toBeInTheDocument();
  });

  it("drops them when they arrive after another question opened", async () => {
    await open([detail(5), detail(7)], 5, { "GET /api/monitor/context": { body: { messages: EARLIER } } });
    const release = hold("/api/monitor/context");
    await userEvent.click(panel().getByRole("button", { name: "Earlier in this conversation" }));
    go("#live?item=7");
    await panel().findByText("Answer 7");
    await release();
    expect(body().querySelector(".earlier")).toBeNull();
    expect(panel().getByRole("button", { name: "Earlier in this conversation" })).toBeInTheDocument();
  });

  it("says when there is nothing earlier", async () => {
    await open([detail(5)], 5, { "GET /api/monitor/context": { body: { messages: [] } } });
    await userEvent.click(panel().getByRole("button", { name: "Earlier in this conversation" }));
    expect(await panel().findByText("Nothing earlier in this conversation.")).toHaveClass("note");
  });

  it("says why they could not be read, and keeps the button to try again", async () => {
    const { calls } = await open([detail(5)], 5,
      { "GET /api/monitor/context": { status: 503, body: { error: "the database is restarting", code: "db" } } });
    await userEvent.click(panel().getByRole("button", { name: "Earlier in this conversation" }));
    await waitFor(() => expect(toastText()).toBe("the database is restarting"));
    await userEvent.click(panel().getByRole("button", { name: "Earlier in this conversation" }));
    await waitFor(() => expect(contextCalls(calls)).toHaveLength(2));
  });
});

describe("the detail panel: refreshing, errors, other questions", () => {
  it("reads the open question again when the stream says it changed — at most every 900 ms, without the skeleton", async () => {
    let now = detail(5, { status: "answering", answers: [], seconds: null, answer: null });
    const { calls, stream } = await open([], 5, { "GET /api/monitor/item": items(() => [now]) });
    expect(itemCalls(calls)).toHaveLength(1);
    now = detail(5, { answers: [{ id: 1, at: T(5), text: "Tayyor", status: "sent", error: null, media: null }] });
    stream().send({ type: "item", item: card(5) });
    stream().send({ type: "item", item: card(5) });
    stream().send({ type: "item", item: card(9) });                    // another question: not this panel's
    await wait(400);
    expect(itemCalls(calls)).toHaveLength(1);
    expect(body().querySelector(".bubble.wait")).not.toBeNull();
    await wait(600);
    await waitFor(() => expect(panel().getByText("Tayyor")).toBeInTheDocument());
    expect(itemCalls(calls)).toHaveLength(2);
    expect(body().querySelector(".sk")).toBeNull();
    stream().send({ type: "live", now: META.now, live: [{ run: 1, message: 9, kind: "question", agent: "hr.hr",
      started: META.now, doing: { agent: "hr.hr", what: "thinking" }, steps: [] }] });
    await wait(950);
    expect(itemCalls(calls)).toHaveLength(2);
    stream().send({ type: "live", now: META.now, live: [{ run: 1, message: 5, kind: "question", agent: "hr.hr",
      started: META.now, doing: { agent: "hr.hr", what: "thinking" }, steps: [] }] });
    await wait(950);
    await waitFor(() => expect(itemCalls(calls)).toHaveLength(3));
    expect(itemCalls(calls).every((c) => c.url === "/api/monitor/item?id=5&lang=en")).toBe(true);
  });

  it("keeps the accordions as the person left them while the question refreshes; another question starts afresh", async () => {
    let five = detail(5);
    const { stream } = await open([], 5, { "GET /api/monitor/item": items(() => [five, detail(7)]) });
    expect(acc("how")!.open).toBe(true);
    await userEvent.click(acc("how")!.querySelector("summary")!);
    await userEvent.click(acc("tech")!.querySelector("summary")!);
    expect(acc("how")!.open).toBe(false);
    expect(acc("tech")!.open).toBe(true);
    five = detail(5, { sources: [{ type: "memory", calls: 1, errors: 0 }], models: [
      { model: "claude-haiku-4-5", calls: 1, input: 1, output: 1, cache_read: 0, cache_write: 0, cost: 0.001 }] });
    stream().send({ type: "item", item: card(5) });
    await wait(950);
    await waitFor(() => expect(acc("cost")).not.toBeNull());
    expect(acc("how")!.open).toBe(false);
    expect(acc("tech")!.open).toBe(true);
    expect(acc("sources")!.open).toBe(false);                // shown closed before: stays so when sources come
    expect(acc("cost")!.open).toBe(false);
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    expect(acc("how")!.open).toBe(false);
    expect(acc("tech")!.open).toBe(true);
    go("#live?item=7");
    await panel().findByText("Answer 7");
    expect(acc("how")!.open).toBe(true);
    expect(acc("tech")!.open).toBe(false);
  });

  it("keeps an open tool input open while the question refreshes", async () => {
    const one = detail(5, { events: [{ id: 1, at: T(2), run: 50, agent: "leadership.coo", kind: "tool", name: "recall",
      error: false, demo: false, input: '{"q":"narx"}' }] });
    const { stream } = await open([one]);
    const inner = () => rows()[1].querySelector("details")!;
    expect(rows()[1].querySelector("summary")).toHaveTextContent("Zarina used company memory");
    await userEvent.click(inner().querySelector("summary")!);
    expect(inner().open).toBe(true);
    stream().send({ type: "item", item: card(5) });
    await wait(950);
    expect(inner().open).toBe(true);
  });

  it("drops an answer for a question that is no longer open", async () => {
    const { calls } = await renderMonitor("#live", { "GET /api/monitor/item": items([detail(5), detail(7)]) });
    const release = hold("/api/monitor/item?id=5");
    go("#live?item=5");
    go("#live?item=7");
    expect(await panel().findByText("Answer 7")).toBeInTheDocument();
    await release();
    await waitFor(() => expect(itemCalls(calls)).toHaveLength(2));
    expect(panel().queryByText("Answer 5")).toBeNull();
    expect(document.getElementById("detail-title")).toHaveTextContent("Question #7");
  });

  it("keeps the newer reading when two readings of the question cross", async () => {
    let text = "Old text";
    const { calls, stream } = await renderMonitor("#live", { "GET /api/monitor/item": () => ({ body: detail(5, { question: text }) }) });
    const mocked = vi.mocked(fetch);
    const real = mocked.getMockImplementation()!;
    let release!: () => void;
    const gate = new Promise<void>((resolve) => {
      release = resolve;
    });
    let first = true;
    mocked.mockImplementation(async (input, init) => {        // the first reading is answered now, and arrives last
      const answer = real(input, init);
      if (first && String(input).startsWith("/api/monitor/item")) {
        first = false;
        await gate;
      }
      return answer;
    });
    go("#live?item=5");
    text = "New text";
    stream().send({ type: "item", item: card(5) });
    await wait(950);
    await waitFor(() => expect(body().querySelector(".q-text")).toHaveTextContent("New text"));
    await act(async () => {
      release();
    });
    await waitFor(() => expect(itemCalls(calls)).toHaveLength(2));
    expect(body().querySelector(".q-text")).toHaveTextContent("New text");
  });

  it("shows nothing of the question before while another one loads, in either language", async () => {
    await open([detail(5), detail(7)]);
    const release = hold("/api/monitor/item?id=7");
    go("#live?item=7");
    const skeleton = () => [...body().children].map((el) => el.className);
    expect(skeleton()).toEqual(["sk l1", "sk l2", "sk l3"]);
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));   // (the old page drew question 5 again)
    expect(document.getElementById("detail-title")).toHaveTextContent("Savol #7");
    expect(skeleton()).toEqual(["sk l1", "sk l2", "sk l3"]);
    expect(panel().queryByRole("button", { name: "Nusxa" })).toBeNull();          // nor copies question 5's ids
    await release();
    expect(await panel().findByText("Answer 7")).toBeInTheDocument();
  });

  it("reads the open question again when it changes, also when it leaves the filtered list", async () => {
    let now = detail(5, { status: "answering", answers: [], seconds: null, answer: null });
    const { calls, stream } = await open([], 5, {
      "GET /api/monitor/item": items(() => [now]),
      "GET /api/monitor/feed": { body: { items: [card(5, { status: "answering", answer: null, seconds: null })], next: null,
        now: META.now } },
    }, "#live?status=answering&item=5");
    await waitFor(() => expect(feedCalls(calls).map((c) => c.url)).toEqual(["/api/monitor/feed?status=answering&range=today&limit=30"]));
    now = detail(5);
    stream().send({ type: "item", item: card(5) });          // answered: no longer one of the list's
    await wait(950);
    expect(await panel().findByText("Answer 5")).toBeInTheDocument();
    expect(body().querySelector(".facts .status.answered")).toHaveTextContent("Answered in 5.0 s");
    expect(itemCalls(calls)).toHaveLength(2);
  });

  it("does not read a question again once it closed, or another opened, while it waited to", async () => {
    const { calls, stream } = await open([detail(5), detail(7)]);
    stream().send({ type: "item", item: card(5) });
    await userEvent.click(panel().getByRole("button", { name: "Close" }));
    await wait(1000);
    expect(itemCalls(calls)).toHaveLength(1);
    go("#live?item=5");
    await panel().findByText("Answer 5");
    stream().send({ type: "item", item: card(5) });
    go("#live?item=7");
    await panel().findByText("Answer 7");
    await wait(1000);
    expect(itemCalls(calls).map(idOf)).toEqual([5, 5, 7]);
  });

  it("shows why a question could not be read, and comes back on the next change", async () => {
    let answer: { status?: number; body: unknown } = { status: 404, body: { error: "no such question" } };
    const { stream } = await renderMonitor("#live?item=5", { "GET /api/monitor/item": () => answer });
    await waitFor(() => expect(body().querySelector(".banner.bad")).toHaveTextContent("no such question"));
    const banner = body().querySelector(".banner.bad")!;
    expect(banner.querySelector("svg.i.lg")).not.toBeNull();
    expect(document.getElementById("detail-title")).toHaveTextContent("Question #5");
    expect(screen.queryByRole("alert")).toBeNull();          // the panel's own banner, not the page's
    answer = { body: detail(5) };
    stream().send({ type: "item", item: card(5) });
    await wait(950);
    expect(await panel().findByText("Answer 5")).toBeInTheDocument();
    answer = { status: 503, body: { error: "the company's database is not reachable", code: "db.down" } };
    stream().send({ type: "item", item: card(5) });
    await wait(950);
    await waitFor(() => expect(body().querySelector(".banner.bad")).toHaveTextContent("the company's database is not reachable"));
    expect(panel().queryByText("Answer 5")).toBeNull();
  });

  it("shows why a question could not be drawn in the panel, keeps the rest of the page, and draws the next reading", async () => {
    const logged = vi.spyOn(console, "error").mockImplementation(() => {});   // React reports what it caught
    const broken = { type: "system" as const, calls: 1, errors: 0, cap: "pos", label: "Iiko", mode: "mock",
      tools: [null as unknown as string], demo: true };
    let now = detail(5, { sources: [broken] });
    const { stream } = await open([], 5, { "GET /api/monitor/item": items(() => [now]) });
    await waitFor(() => expect(body().querySelector(".banner.bad")).not.toBeNull());
    expect([...body().children].map((el) => el.className)).toEqual(["banner bad"]);
    expect(body().querySelector(".banner.bad")).toHaveTextContent(/^Cannot read properties of null \(reading 'replace'\)$/);
    expect(body().querySelector(".banner.bad > svg.i.lg")).not.toBeNull();
    expect(document.getElementById("detail-title")).toHaveTextContent("Question #5");
    expect(document.getElementById("view-live")).toBeVisible();          // the page is still there
    expect(document.getElementById("nav")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(logged).toHaveBeenCalled();
    now = detail(5);
    stream().send({ type: "item", item: card(5) });
    await wait(950);
    expect(await panel().findByText("Answer 5")).toBeInTheDocument();
    expect(body().querySelector(".banner.bad")).toBeNull();
    expect(acc("sources")!.open).toBe(false);                  // drawn afresh: as it opens by default
    now = detail(5, { sources: [broken] });                   // and again when a reading cannot be drawn
    stream().send({ type: "item", item: card(5) });
    await wait(950);
    await waitFor(() => expect(body().querySelector(".banner.bad")).not.toBeNull());
    expect(panel().queryByText("Answer 5")).toBeNull();
    const live = document.querySelector('#view-live .card[data-id="5"]');   // its card (from the stream) keeps the last
    expect(live).not.toBeNull();                                            // reading that could be drawn
    expect(live).toHaveClass("answered");
  });

  it("brings the question's card in the Live list up to date with what it read, each time it reads it", async () => {
    let now = detail(5, { answer: "Answer 5" });
    const { stream } = await renderMonitor("#live", {
      "GET /api/monitor/item": items(() => [now]),
      "GET /api/monitor/feed": { body: { items: [card(5, { status: "answering", answer: null, answered_at: null, seconds: null,
        cost: 0 })], next: null, now: META.now } },
    });
    const live = () => document.querySelector<HTMLElement>('#view-live .card[data-id="5"]');
    await waitFor(() => expect(live()).not.toBeNull());
    expect(live()).toHaveClass("answering");
    expect(live()!.querySelector(".foot .status.answering")).not.toBeNull();
    go("#live?item=5");
    await panel().findByText("Answer 5");
    await waitFor(() => expect(live()).toHaveClass("answered"));       // no word from the stream: from the panel's reading
    expect(live()!.querySelector(".foot .status.answered")).toHaveTextContent("Answered in 5.0 s");
    expect(live()!.querySelector(".reply .text")).toHaveTextContent(/^Answer 5$/);
    expect(live()!.querySelector(".foot .meta-item")).toHaveTextContent("$0.012");
    now = detail(5, { answer: "Answer 5, corrected", seconds: 7 });
    stream().send({ type: "live", now: META.now, live: [{ run: 50, message: 5, kind: "question", agent: "leadership.coo",
      started: META.now, doing: { agent: "leadership.coo", what: "thinking" }, steps: [] }] });
    await wait(950);
    await waitFor(() => expect(live()!.querySelector(".reply .text")).toHaveTextContent(/^Answer 5, corrected$/));
    expect(live()!.querySelector(".foot .status.answered")).toHaveTextContent("Answered in 7.0 s");
  });

  it("sends someone whose session ended to sign in", async () => {
    const { to } = await renderMonitor("#live?item=5", {
      "GET /api/monitor/item": { status: 401, body: { error: "Sign in first.", code: "auth.required" } } });
    await waitFor(() => expect(to).toHaveBeenCalledWith("/login?next=%2F"));
    await waitFor(() => expect(body().querySelector(".banner.bad")).toHaveTextContent("Sign in first."));
  });

  it("walks the Live list with Previous and Next, and closes", async () => {
    const { calls } = await open([detail(7), detail(5), detail(3)], 5, {
      "GET /api/monitor/feed": { body: { items: [card(7), card(5), card(3)], next: null, now: META.now } } });
    const [prev, next, close] = ["Previous", "Next", "Close"].map((name) => panel().getByRole("button", { name }));
    expect([prev, next, close].map((b) => [b.id, b.getAttribute("title"), b.className])).toEqual([
      ["prev", "Previous", "icon-btn"], ["next", "Next", "icon-btn"], ["close", "Close", "icon-btn"]]);
    await waitFor(() => expect(prev).toBeEnabled());
    expect(next).toBeEnabled();
    await userEvent.click(prev);
    expect(await panel().findByText("Answer 7")).toBeInTheDocument();
    expect(window.location.hash).toBe("#live?item=7");
    expect(prev).toBeDisabled();
    await userEvent.click(next);
    await userEvent.click(next);
    expect(await panel().findByText("Answer 3")).toBeInTheDocument();
    expect(window.location.hash).toBe("#live?item=3");
    expect(next).toBeDisabled();
    expect(itemCalls(calls).map((c) => c.url)).toEqual(["/api/monitor/item?id=5&lang=en", "/api/monitor/item?id=7&lang=en",
      "/api/monitor/item?id=5&lang=en", "/api/monitor/item?id=3&lang=en"]);
    await userEvent.click(close);
    expect(aside()).not.toBeVisible();
    expect(window.location.hash).toBe("#live");
    expect(document.getElementById("app")).not.toHaveClass("with-detail");
  });

  it("keeps Next for the list's next page, and has neither for a question not in the list", async () => {
    farEnd();
    const { calls } = await open([detail(5), detail(99)], 5, {
      "GET /api/monitor/feed": pages([card(6), card(5)], [card(4)]) });
    const [prev, next] = ["Previous", "Next"].map((name) => panel().getByRole("button", { name }));
    await waitFor(() => expect(prev).toBeEnabled());
    expect(next).toBeEnabled();                              // the next page may hold the next one
    expect(feedCalls(calls)).toHaveLength(1);
    go("#live?item=99");                                     // (the old page left Next on, and each press read a page)
    await panel().findByText("Answer 99");
    expect(prev).toBeDisabled();
    expect(next).toBeDisabled();
  });

  it("reads the list's next page when Next is pressed on the last question it has, then opens the one after", async () => {
    farEnd();
    const { calls } = await open([detail(6), detail(5), detail(4)], 5, {
      "GET /api/monitor/feed": pages([card(6), card(5)], [card(4)]) });
    const next = panel().getByRole("button", { name: "Next" });
    await waitFor(() => expect(panel().getByRole("button", { name: "Previous" })).toBeEnabled());
    await userEvent.click(next);
    expect(await panel().findByText("Answer 4")).toBeInTheDocument();
    expect(feedCalls(calls).map((c) => [c.method, c.url, c.body])).toEqual([
      ["GET", "/api/monitor/feed?range=today&limit=30", undefined],
      ["GET", "/api/monitor/feed?range=today&before=5&limit=30", undefined]]);
    expect(window.location.hash).toBe("#live?item=4");
    expect(next).toBeDisabled();                             // the list is complete, and this is its last
    expect(itemCalls(calls).map(idOf)).toEqual([5, 4]);
  });

  it("follows the list as it changes: a newer question above the open one gives it a Previous", async () => {
    const { stream } = await open([detail(5), detail(6)], 5, {
      "GET /api/monitor/feed": { body: { items: [card(5), card(4)], next: null, now: META.now } } });
    const [prev, next] = ["Previous", "Next"].map((name) => panel().getByRole("button", { name }));
    await waitFor(() => expect(next).toBeEnabled());
    expect(prev).toBeDisabled();
    stream().send({ type: "item", item: card(6) });          // (the old buttons waited for the next question opened)
    expect(prev).toBeEnabled();
    await userEvent.click(prev);
    expect(await panel().findByText("Answer 6")).toBeInTheDocument();
    expect(window.location.hash).toBe("#live?item=6");
  });

  it("walks the list with j and k (and the arrows), and closes with Escape or a click beside it", async () => {
    await open([detail(7), detail(5), detail(3)], 5, {
      "GET /api/monitor/feed": { body: { items: [card(7), card(5), card(3)], next: null, now: META.now } } });
    await waitFor(() => expect(panel().getByRole("button", { name: "Previous" })).toBeEnabled());
    await userEvent.keyboard("k");
    expect(await panel().findByText("Answer 7")).toBeInTheDocument();
    await userEvent.keyboard("{ArrowDown}");
    expect(await panel().findByText("Answer 5")).toBeInTheDocument();
    await userEvent.keyboard("j");
    expect(await panel().findByText("Answer 3")).toBeInTheDocument();
    await userEvent.keyboard("{ArrowUp}");
    expect(await panel().findByText("Answer 5")).toBeInTheDocument();
    expect(window.location.hash).toBe("#live?item=5");
    await userEvent.keyboard("{Escape}");
    expect(aside()).not.toBeVisible();
    expect(window.location.hash).toBe("#live");
    go("#live?item=5");
    await panel().findByText("Answer 5");
    await userEvent.click(document.getElementById("scrim")!);
    expect(aside()).not.toBeVisible();
    expect(window.location.hash).toBe("#live");
  });

  it("opens over another view too, where the Live list's neighbours are out of reach", async () => {
    await open([detail(5)], 5, {}, "#people?item=5");
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("People");
    expect(aside()).toBeVisible();
    expect(panel().getByRole("button", { name: "Previous" })).toBeDisabled();
    expect(panel().getByRole("button", { name: "Next" })).toBeDisabled();
    await userEvent.keyboard("{Escape}");
    expect(aside()).not.toBeVisible();
    expect(window.location.hash).toBe("#people");
  });

  it("shows all questions from the person, keeping the question open", async () => {
    const { calls } = await open([detail(5, { person: AZIZ })]);
    await userEvent.click(panel().getByRole("button", { name: "All questions from Aziz Karimov →" }));
    expect(window.location.hash).toBe("#live?person=17&name=Aziz+Karimov&item=5");
    await waitFor(() => expect(feedCalls(calls).map((c) => c.url)).toContain("/api/monitor/feed?person=17&range=today&limit=30"));
    expect(aside()).toBeVisible();
    expect(panel().getByText("Answer 5")).toBeInTheDocument();
    expect(itemCalls(calls)).toHaveLength(1);
  });

  it("speaks the page's language, without reading the question again", async () => {
    const { calls } = await open([FULL]);
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    expect(aside()).toHaveAttribute("aria-label", "Savol");
    expect(document.getElementById("detail-title")).toHaveTextContent("Savol #5");
    expect(panel().getByRole("button", { name: "Oldingi" })).toHaveAttribute("title", "Oldingi");
    expect(panel().getByRole("button", { name: "Keyingi" })).toBeInTheDocument();
    expect(panel().getByRole("button", { name: "Yopish" })).toBeInTheDocument();
    expect(body().querySelector(".alert-box b")).toHaveTextContent("E’tibor bering: Parol, kalit yoki token so‘radi");
    expect([...body().querySelectorAll(".facts > .fact")].map((x) => x.textContent))
      .toEqual(["Main bot", "8-okt 2026, 13:30:00", "12 s da javob berildi", "$0.042"]);
    expect(panel().getByRole("button", { name: "Suhbatning oldingi qismi" })).toBeInTheDocument();
    expect(panel().getByRole("button", { name: "Jasurning barcha savollari →" })).toBeInTheDocument();
    expect([...body().querySelectorAll("details.acc .ttl")].map((x) => x.textContent))
      .toEqual(["Javob qanday tayyorlandi", "Manbalar", "Narx va modellar", "Tasdiqlar", "Texnik ma’lumot"]);
    expect(rows()[2].querySelector("summary")).toHaveTextContent("Analyst: Iiko (restaurant POS) · sales summarydemo ma’lumot");
    expect(rows()[4].querySelector(".mini.err")).toHaveTextContent("xato");
    expect([...acc("approvals")!.querySelectorAll(".mini")].map((m) => m.textContent))
      .toEqual(["kutilmoqda", "tasdiqlandi", "bajarilmoqda", "weird"]);
    expect([...acc("tech")!.querySelectorAll("dt")].map((dt) => dt.textContent)).toEqual(["xabar", "suhbat", "ishlar", "qadamlar"]);
    expect(panel().getByRole("button", { name: "Nusxa" })).toBeInTheDocument();
    const sources = [...acc("sources")!.querySelectorAll(".source")];
    expect(sources[0].querySelector("b")).toHaveTextContent("Iiko (restaurant POS) demo ma’lumot1 xato");
    expect(sources[0].querySelectorAll(".s")[1]).toHaveTextContent("Hali ulanmagan tizimning namunaviy ma’lumoti");
    expect(sources[2].querySelector("b")).toHaveTextContent("Vosita: hh.uz");
    expect(sources[5].querySelector(".s")).toHaveTextContent(/^1 ta qidiruv$/);
    expect([...acc("cost")!.querySelectorAll("th")].map((th) => th.textContent))
      .toEqual(["Model", "Chaqiruv", "Kirish token", "Chiqish token", "Narx"]);
    expect(rows()[1].querySelector("summary")).toHaveTextContent("Zarina Analystga topshiriq berdi");
    expect(rows()[rows().length - 1].querySelector(".x")).toHaveTextContent("Zarina javob berdi");
    expect(itemCalls(calls)).toHaveLength(1);
  });

  it("reads the question in Uzbek when the page is in Uzbek", async () => {
    window.localStorage.setItem("agentco-lang", "uz");
    const { calls } = await open([detail(5)], 5, { "GET /api/monitor/context": { body: { messages: [] } } });
    expect(itemCalls(calls)[0].url).toBe("/api/monitor/item?id=5&lang=uz");
    await userEvent.click(panel().getByRole("button", { name: "Suhbatning oldingi qismi" }));
    expect(await panel().findByText("Bu suhbatda oldin hech narsa bo‘lmagan.")).toBeInTheDocument();
    expect(contextCalls(calls)[0].url).toBe("/api/monitor/context?id=5&lang=uz");
  });
});
