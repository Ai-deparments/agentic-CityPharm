/* The Live view's list: each question's card as the server's data makes it, the company's days, loading, empty and
   failing lists, pages as the list is scrolled, new questions from the stream, and opening a question. */
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { card, META, renderMonitor } from "../../../test/monitor";
import { EMPTY_FEED } from "../feed";
import type { Card, Source } from "../types";
import { ago, cardEl, feedCalls, holdFeed, layout, pages, scroller, work } from "./fixtures";
import { fakeMonitor, renderLive } from "./harness";

const feedOf = (items: Card[], next: number | null = null) => ({
  "GET /api/monitor/feed": { body: { items, next, now: META.now } },
});
const cards = () => [...document.querySelectorAll<HTMLElement>("#feed .card:not(.skel)")];
const ids = () => cards().map((el) => Number(el.dataset.id));
const days = () => [...document.querySelectorAll("#feed .day")].map((d) => d.textContent);
const end = () => document.getElementById("end")!;
const go = (hash: string) => act(() => {
  window.location.hash = hash;
  window.dispatchEvent(new HashChangeEvent("hashchange"));
});

const SOURCES: Source[] = [
  { type: "system", calls: 2, errors: 0, cap: "pos", label: "Iiko (restaurant POS)", mode: "real", tools: ["sales_summary", "stock_left"], demo: false },
  { type: "system", calls: 1, errors: 0, cap: "stock", label: "Poster", mode: "mock", tools: ["stock_left"], demo: true },
  { type: "system", calls: 2, errors: 2, cap: "crm", label: "AmoCRM (sales)", mode: "real", tools: ["deals"], demo: false },
  { type: "documents", calls: 0, errors: 0, items: ["menu.pdf", "prices.xlsx", "rules.docx"] },
  { type: "web", calls: 1, errors: 0, links: ["https://a.uz", "https://b.uz"] },
  { type: "memory", calls: 1, errors: 0 },
  { type: "history", calls: 1, errors: 0 },
  { type: "package", calls: 1, errors: 0, cap: "knowledge", label: "knowledge", mode: null, tools: ["search"], demo: false },
];

const RICH = card(7, {
  person: { id: 12, name: "Aziz", kind: "member", member: "Aziz" }, chat: { kind: "group", title: "Sales team" },
  voice: true, question: "How much **flour** is left?", answer: "## Stock\n**12 kg** of flour", undelivered: true,
  chain: ["leadership.coo", "bi.bi", "hr.hr", "sales.rep", "ops.lead"], cost: 0.012, seconds: 5,
  flag: "asked for a password, key or token", sources: SOURCES,
});

afterEach(() => {
  delete (HTMLElement.prototype as { scrollIntoView?: unknown }).scrollIntoView;
});

describe("a question's card", () => {
  it("shows who asked, where, when, the question, the answer, how it ended and where the answer came from", async () => {
    await renderMonitor("#live", feedOf([RICH]));
    const el = await waitFor(() => cardEl(7)!);
    expect(el.tagName).toBe("ARTICLE");
    expect(el.className).toBe("card answered flagged");
    expect(el).toHaveAttribute("tabindex", "0");
    expect(el).toHaveAccessibleName("Aziz: How much flour is left?");
    const avatar = el.querySelector(":scope > .av")!;
    expect(avatar).toHaveTextContent("AZ");
    expect((avatar as HTMLElement).style.getPropertyValue("--c")).toMatch(/^#[0-9a-f]{6}$/);
    const head = el.querySelector(".head") as HTMLElement;
    expect(within(head).getByRole("button", { name: "Aziz" })).toHaveClass("name");
    expect(head.querySelector(".role")).toHaveTextContent("HR manager");
    expect(within(head).getByRole("button", { name: "Main bot · Sales team" })).toHaveClass("via");
    const time = head.querySelector(".right time")!;
    expect(time).toHaveTextContent("30 min ago");
    expect(time).toHaveAttribute("title", "8 Oct 2026, 13:30:00");          // the company's clock (Tashkent)
    expect(time).toHaveAttribute("datetime", RICH.at);
    expect(el.querySelector("p.q")).toHaveTextContent("VoiceHow much **flour** is left?");
    expect(el.querySelector("p.q .voice svg")).not.toBeNull();
    const reply = el.querySelector(".reply")!;
    expect(reply.className).toBe("reply");
    expect(reply.querySelector(".by")).toHaveTextContent("ZarinaCOOAnswer not delivered");
    expect((reply.querySelector(".by .dot") as HTMLElement).style.getPropertyValue("--c")).toBe("#7c5ce0");
    expect(reply.querySelector(".by .mini.err")).toHaveTextContent("Answer not delivered");
    expect(reply.querySelector(".text")!.textContent).toBe("Stock\n12 kg of flour");
    const foot = el.querySelector(".foot") as HTMLElement;
    expect(foot.querySelector(".status.answered")).toHaveTextContent("Answered in 5.0 s");
    const chain = foot.querySelector(".chain")!;
    expect(chain).toHaveTextContent("Zarina→Analyst→HR manager→sales.rep …");
    expect(chain).toHaveAttribute("title", "Zarina → Analyst → HR manager → sales.rep → ops.lead");
    expect(chain.querySelectorAll(".sep")).toHaveLength(3);
    expect(foot.querySelector(".meta-item")).toHaveTextContent("$0.012");
    expect(foot.querySelector(".flag")).toHaveTextContent("Asked for a password, key or token");
    const chips = [...foot.querySelectorAll(".srcs > .src")];
    expect(chips.map((c) => [c.className, c.textContent])).toEqual([
      ["src real", "Iiko"], ["src demo", "Poster· demo data"], ["src err", "AmoCRM· 2 failed"], ["src", "Documents · 3"],
      ["src", "Web · 2"], ["src", "Memory"], ["src", "Earlier messages"], ["src", "knowledge"]]);
    expect(chips[0]).toHaveAttribute("title", "Iiko (restaurant POS) — sales summary, stock left");
    expect(chips[0].querySelector(".lbl")).toHaveTextContent("Iiko");
  });

  it("tags guests and apps, and shows an app's sign", async () => {
    await renderMonitor("#live", feedOf([
      card(3, { person: { id: 5, name: "Dilnoza", kind: "guest", member: null } }),
      card(2, { person: { id: 6, name: "Kassa app", kind: "app", member: null }, front: "shop", chat: { kind: "api", title: null } }),
      card(1, { person: { id: 11, name: "Jasur", kind: "member", member: "Jasur" } }),
    ]));
    await waitFor(() => expect(cards()).toHaveLength(3));
    expect(cardEl(3)!.querySelector(".head .tag")).toHaveClass("tag", "guest");
    expect(cardEl(3)!.querySelector(".head .tag")).toHaveTextContent("Guest");
    const app = cardEl(2)!;
    expect(app.querySelector(".head .tag")).toHaveClass("tag", "app");
    expect(app.querySelector(".head .tag")).toHaveTextContent("App");
    expect(app.querySelector(":scope > .av")).toHaveClass("av", "app");
    expect(app.querySelector(":scope > .av svg")).not.toBeNull();
    expect((app.querySelector(":scope > .av") as HTMLElement).style.getPropertyValue("--c")).toBe("#0e9f8e");
    expect(within(app).getByRole("button", { name: "Shop app" })).toHaveClass("via");
    expect(cardEl(1)!.querySelector(".head .tag, .head .role")).toBeNull();     // a member without a role: nothing
  });

  it("says when an answer used nothing but the agent's own knowledge, and shows no answer that is not there", async () => {
    await renderMonitor("#live", feedOf([card(2, { answer: null, cost: 0, chain: ["bi.bi"] }), card(1)]));
    await waitFor(() => expect(cards()).toHaveLength(2));
    expect(cardEl(2)!.querySelector(".reply")).toBeNull();
    expect(cardEl(2)!.querySelector(".chain, .meta-item, .flag")).toBeNull();
    expect(cardEl(1)!.querySelector(".srcs")).toHaveTextContent("Own knowledge");
    expect(cardEl(1)!.querySelector(".srcs .src")).toHaveClass("src", "none");
    expect(cardEl(1)!.querySelector(".reply .by")).toHaveTextContent("ZarinaCOO");
    expect(cardEl(1)!.querySelector("p.q")).toHaveTextContent(/^Question 1$/);
  });

  it("cuts an answer read in full to what a card shows", async () => {
    await renderMonitor("#live", feedOf([card(1, { answer: "x".repeat(5000) })]));
    await waitFor(() => expect(cardEl(1)).not.toBeNull());
    expect(cardEl(1)!.querySelector(".reply .text")!.textContent).toHaveLength(420);
  });

  it("cuts by characters, as the server does: what it sent whole stays whole, and an emoji is never split", async () => {
    await renderMonitor("#live", feedOf([
      card(3, { answer: "😀".repeat(420) }),                                   // 420 characters, 840 UTF-16 units
      card(2, { answer: "😀".repeat(500) }),
      card(1, { answer: `${"a".repeat(419)}😀b` }),
    ]));
    await waitFor(() => expect(cards()).toHaveLength(3));
    const text = (id: number) => cardEl(id)!.querySelector(".reply .text")!.textContent;
    expect(text(3)).toBe("😀".repeat(420));
    expect(text(2)).toBe("😀".repeat(420));
    expect(text(1)).toBe(`${"a".repeat(419)}😀`);
  });

  it("says why a question was refused", async () => {
    await renderMonitor("#live", feedOf([
      card(3, { status: "refused", error: "reach", answer: null, flag: "asked an agent this bot does not reach" }),
      card(2, { status: "refused", error: "forbidden", answer: null, agent: "hr.hr" }),
      card(1, { status: "refused", error: null, answer: null }),
    ]));
    await waitFor(() => expect(cards()).toHaveLength(3));
    expect(cardEl(3)!.className).toBe("card refused flagged");
    expect(cardEl(3)!.querySelector(".reply.refused .text")).toHaveTextContent("This bot does not reach Zarina");
    expect(cardEl(3)!.querySelector(".reply.refused .text svg")).not.toBeNull();
    expect(cardEl(3)!.querySelector(".flag")).toHaveTextContent("Asked an agent this bot does not reach");
    expect(cardEl(2)!.querySelector(".reply .text")).toHaveTextContent("Jasur may not ask HR manager");
    expect(cardEl(1)!.querySelector(".reply .text")).toHaveTextContent(/^Refused$/);
    expect(cardEl(1)!.querySelector(".status.refused")).toHaveTextContent("Refused");
    expect(cardEl(1)!.querySelector(".srcs")).toBeEmptyDOMElement();
  });

  it("says why a question was not answered", async () => {
    await renderMonitor("#live", feedOf([
      card(5, { status: "failed", error: "budget", answer: null }),
      card(4, { status: "failed", error: "license", answer: null }),
      card(3, { status: "failed", error: "interrupted", answer: null }),
      card(2, { status: "failed", error: "front:telegram_down", why: null, answer: null }),
      card(1, { status: "failed", error: "run", why: "the model was overloaded", answer: null }),
    ]));
    await waitFor(() => expect(cards()).toHaveLength(5));
    expect(cardEl(5)!.querySelector(".reply.failed .text")).toHaveTextContent("Not answered: the daily budget was reached");
    expect(cardEl(5)!.querySelector(".reply.failed .text svg")).not.toBeNull();
    expect(cardEl(4)!.querySelector(".reply .text")).toHaveTextContent("Not answered: the license does not cover it");
    expect(cardEl(3)!.querySelector(".reply .text")).toHaveTextContent("Not answered: cut off by a restart");
    expect(cardEl(2)!.querySelector(".reply .text")).toHaveTextContent("Not answered: telegram_down");
    expect(cardEl(1)!.querySelector(".reply .text")).toHaveTextContent("Not answered: the model was overloaded");
    expect(cardEl(1)!.querySelector(".status.failed")).toHaveTextContent("Failed");
    expect(cardEl(1)!.className).toBe("card failed");
  });

  it("shows a question being answered: how long, and what the agents do now", async () => {
    const { stream } = await renderMonitor("#live", feedOf([card(5, { status: "answering", at: ago(30), answer: null })]));
    await waitFor(() => expect(cardEl(5)).not.toBeNull());
    const el = cardEl(5)!;
    expect(el.className).toBe("card answering");
    expect(el.querySelector(".status.answering")).toHaveTextContent(/^Answering · 0:3[0-2]$/);
    expect(el.querySelector(".status.answering .typing")).not.toBeNull();
    expect(el.querySelector(".reply.answering .live-text")).toHaveTextContent("Getting started");
    stream().send({ type: "live", now: META.now, live: [work(1, { message: 5, agent: "leadership.coo", doing: { agent: "bi.bi", what: "thinking" } })] });
    expect(el.querySelector(".live-text")).toHaveTextContent("Analyst is thinking");
    stream().send({ type: "live", now: META.now, live: [work(1, { message: 5, doing: { agent: "bi.bi", what: "tool", tool: "web_search", at: null } })] });
    expect(el.querySelector(".live-text")).toHaveTextContent("Analyst is using web search");
    stream().send({ type: "live", now: META.now, live: [work(1, { message: 5, doing: { agent: "bi.bi", what: "tool", tool: "pos__stock_left", at: null } })] });
    expect(el.querySelector(".live-text")).toHaveTextContent("Analyst is using Iiko (restaurant POS) · stock left");
    stream().send({ type: "item", item: card(5, { status: "answered", seconds: 42 }) });
    expect(cardEl(5)!.className).toBe("card answered");
    expect(cardEl(5)!.querySelector(".status")).toHaveTextContent("Answered in 42 s");
  });

  it("says “Getting started” again when its work leaves the list before its answer comes", async () => {
    const { stream } = await renderMonitor("#live", feedOf([card(5, { status: "answering", answer: null })]));
    await waitFor(() => expect(cardEl(5)).not.toBeNull());
    stream().send({ type: "live", now: META.now, live: [work(1, { message: 5, doing: { agent: "bi.bi", what: "tool", tool: "web_search", at: null } })] });
    expect(cardEl(5)!.querySelector(".live-text")).toHaveTextContent("Analyst is using web search");
    stream().send({ type: "live", now: META.now, live: [] });
    expect(cardEl(5)!.querySelector(".live-text")).toHaveTextContent(/^Getting started$/);
  });

  it("shows no money on a Claude subscription", async () => {
    await renderMonitor("#live", { "GET /api/monitor/meta": { body: { ...META, provider: "claude-code" } }, ...feedOf([card(1)]) });
    await waitFor(() => expect(cardEl(1)).not.toBeNull());
    expect(cardEl(1)!.querySelector(".meta-item")).toBeNull();
  });
});

describe("the company's days", () => {
  it("puts a line over each day's questions, on the company's clock", async () => {
    await renderMonitor("#live", feedOf([
      card(10, { at: "2026-10-08T08:30:00+00:00" }),
      card(9, { at: "2026-10-08T05:00:00+00:00" }),
      card(8, { at: "2026-10-07T20:30:00+00:00" }),                            // 01:30 on the 8th in Tashkent
      card(7, { at: "2026-10-07T12:00:00+00:00" }),
      card(6, { at: "2026-10-05T10:00:00+00:00" }),
    ]));
    await waitFor(() => expect(cards()).toHaveLength(5));
    const children = [...document.getElementById("feed")!.children];
    expect(children.map((c) => (c.classList.contains("day") ? `[${c.textContent}]` : (c as HTMLElement).dataset.id)))
      .toEqual(["[Today]", "10", "9", "8", "[Yesterday]", "7", "[Monday, 5 October]", "6"]);
    expect([...document.querySelectorAll("#feed .day")].map((d) => d.getAttribute("data-day")))
      .toEqual(["2026-10-08", "2026-10-07", "2026-10-05"]);
  });

  it("adds no second line when the next page goes on with the same day", async () => {
    const { calls } = await renderMonitor("#live", {
      "GET /api/monitor/feed": pages(
        [card(10, { at: "2026-10-08T08:30:00+00:00" }), card(9, { at: "2026-10-08T05:00:00+00:00" })],
        [card(8, { at: "2026-10-08T04:00:00+00:00" }), card(7, { at: "2026-10-07T12:00:00+00:00" })],
      ),
    });
    await waitFor(() => expect(cards()).toHaveLength(4));
    expect(feedCalls(calls).map((c) => c.url)).toEqual([
      "/api/monitor/feed?range=today&limit=30", "/api/monitor/feed?range=today&before=9&limit=30"]);
    expect([...document.querySelectorAll("#feed .day")].map((d) => d.textContent)).toEqual(["Today", "Yesterday"]);
  });

  it("names the days again when the company's day changes, by the server's clock", async () => {
    const { stream } = await renderMonitor("#live", feedOf([
      card(10, { at: "2026-10-08T08:30:00+00:00" }),
      card(7, { at: "2026-10-07T12:00:00+00:00" }),
    ]));
    await waitFor(() => expect(cards()).toHaveLength(2));
    expect(days()).toEqual(["Today", "Yesterday"]);
    stream().send({ type: "live", now: "2026-10-08T19:30:00+00:00", live: [] });   // 00:30 on the 9th in Tashkent
    expect(days()).toEqual(["Yesterday", "Wednesday, 7 October"]);
  });
});

describe("loading, nothing, the end, failures", () => {
  it("shows four grey cards while a new list loads, then the list", async () => {
    const { calls } = await renderMonitor("#live", feedOf([card(1)]));
    await waitFor(() => expect(cardEl(1)).not.toBeNull());
    const release = holdFeed();
    await userEvent.click(within(document.getElementById("tabs")!).getByRole("tab", { name: "Answered" }));
    const skeletons = document.querySelectorAll("#feed .card.skel");
    expect(skeletons).toHaveLength(4);
    skeletons.forEach((sk) => {
      expect(sk).toHaveAttribute("aria-hidden", "true");
      expect(sk.querySelectorAll(".av, .sk.l1, .sk.l2, .sk.l3")).toHaveLength(4);
    });
    expect(cardEl(1)).toBeNull();
    expect(document.querySelector("#feed .empty")).toBeNull();
    await release();
    await waitFor(() => expect(cardEl(1)).not.toBeNull());
    expect(document.querySelector("#feed .card.skel")).toBeNull();
    expect(feedCalls(calls).at(-1)!.url).toBe("/api/monitor/feed?status=answered&range=today&limit=30");
  });

  it("says when there are no questions yet", async () => {
    await renderMonitor();
    const empty = await waitFor(() => document.querySelector<HTMLElement>("#feed .empty")!);
    expect(within(empty).getByRole("heading", { level: 3 })).toHaveTextContent("No questions yet");
    expect(empty).toHaveTextContent(/When people write to the company’s bots or apps/);
    expect(empty.querySelector(".art svg.i")).not.toBeNull();
    expect(document.getElementById("end")).not.toBeVisible();
    expect(document.getElementById("feed")).toHaveAttribute("aria-live", "polite");
    expect(document.getElementById("tabs")).toHaveAttribute("role", "tablist");
  });

  it("says when nothing matches the filters", async () => {
    await renderMonitor("#live?status=failed");
    const empty = await waitFor(() => document.querySelector<HTMLElement>("#feed .empty")!);
    expect(empty).toHaveTextContent("Nothing matches");
    expect(empty).toHaveTextContent("Try another filter, or clear the search.");
  });

  it("ends a long list with “That’s everything.”, and a short one with nothing", async () => {
    await renderMonitor("#live", feedOf([7, 6, 5, 4, 3, 2, 1].map((id) => card(id))));
    await waitFor(() => expect(cards()).toHaveLength(7));
    expect(document.getElementById("end")).toBeVisible();
    expect(document.getElementById("end")).toHaveTextContent("That’s everything.");
  });

  it("does not end a list of six", async () => {
    await renderMonitor("#live", feedOf([6, 5, 4, 3, 2, 1].map((id) => card(id))));
    await waitFor(() => expect(cards()).toHaveLength(6));
    expect(document.getElementById("end")).not.toBeVisible();
  });

  it("ends the list, or not, as questions come in and leave", async () => {
    const answering = (id: number) => card(id, { status: "answering", answer: null });
    const { stream } = await renderMonitor("#live?status=answering", feedOf([6, 5, 4, 3, 2, 1].map(answering)));
    await waitFor(() => expect(cards()).toHaveLength(6));
    expect(end()).not.toBeVisible();
    scroller(0);
    stream().send({ type: "item", item: answering(7) });
    expect(ids()).toEqual([7, 6, 5, 4, 3, 2, 1]);
    expect(end()).toBeVisible();
    expect(end()).toHaveTextContent("That’s everything.");
    stream().send({ type: "item", item: card(3, { status: "answered" }) });     // no longer "Answering": it leaves
    expect(end()).not.toBeVisible();                                            // six, while it fades
    await waitFor(() => expect(cardEl(3)).toBeNull());
    expect(end()).not.toBeVisible();
  });

  it("shows the server's sentence when the company's data cannot be read", async () => {
    await renderMonitor("#live", { "GET /api/monitor/feed": { status: 503, body: { error: "the company's database has no conversations yet", code: "db.empty" } } });
    expect(await screen.findByRole("alert")).toHaveTextContent("the company's database has no conversations yet");
    expect(document.querySelector("#feed .card, #feed .empty")).toBeNull();
  });

  it("asks again for a first page that failed when the list is scrolled — not by itself, not before it was asked for", async () => {
    layout({ value: 0 });                                                       // the end in sight
    const loadMore = vi.fn();
    const live = renderLive(fakeMonitor({ loadMore, feed: EMPTY_FEED }));      // the frame has not asked yet
    fireEvent.scroll(live.box());
    expect(loadMore).not.toHaveBeenCalled();
    live.update({ feed: { ...EMPTY_FEED, epoch: 1, loading: true } });          // the first page is on its way
    fireEvent.scroll(live.box());
    expect(loadMore).not.toHaveBeenCalled();
    live.update({ feed: { ...EMPTY_FEED, epoch: 1, failed: true } });           // it failed (a 503)
    await act(async () => new Promise((resolve) => requestAnimationFrame(() => resolve(undefined))));
    expect(loadMore).not.toHaveBeenCalled();                                    // no asking in a loop
    expect(document.getElementById("feed")).toBeEmptyDOMElement();
    fireEvent.scroll(live.box());
    expect(loadMore).toHaveBeenCalledTimes(1);                                  // the frame waits 3 s between tries
  });

  it("shows the list after a failed first page once the list is scrolled a moment later", async () => {
    layout({ value: 0 });
    let away = true;
    const { calls } = await renderMonitor("#live", {
      "GET /api/monitor/feed": () => (away ? { status: 503, body: { error: "the company's database is away" } }
        : { body: { items: [card(2), card(1)], next: null, now: META.now } }),
    });
    expect(await screen.findByRole("alert")).toHaveTextContent("the company's database is away");
    away = false;
    fireEvent.scroll(document.getElementById("scroll")!);                       // at once: not yet
    await act(async () => {});
    expect(feedCalls(calls)).toHaveLength(1);
    const real = Date.now.bind(Date);
    vi.spyOn(Date, "now").mockImplementation(() => real() + 3500);
    fireEvent.scroll(document.getElementById("scroll")!);
    await waitFor(() => expect(cards()).toHaveLength(2));
    expect(feedCalls(calls).map((c) => c.url)).toEqual([
      "/api/monitor/feed?range=today&limit=30", "/api/monitor/feed?range=today&limit=30"]);   // the first page again
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("stays quiet and blank on other failures", async () => {
    const { calls } = await renderMonitor("#live", { "GET /api/monitor/feed": { status: 403, body: { error: "no", code: "auth.forbidden" } } });
    await waitFor(() => expect(feedCalls(calls)).toHaveLength(1));
    await act(async () => {});
    expect(screen.queryByRole("alert")).toBeNull();
    expect(document.getElementById("feed")).toBeEmptyDOMElement();
  });
});

describe("pages", () => {
  it("asks for the next page only when the end of the list comes near", async () => {
    const ahead = { value: 5000 };
    layout(ahead);
    const { calls } = await renderMonitor("#live", { "GET /api/monitor/feed": pages([card(30), card(29)], [card(28)]) });
    await waitFor(() => expect(cards()).toHaveLength(2));
    await act(async () => new Promise((resolve) => requestAnimationFrame(() => resolve(undefined))));
    fireEvent.scroll(document.getElementById("scroll")!);
    expect(feedCalls(calls)).toHaveLength(1);
    ahead.value = 500;                                                          // within 600 px of the bottom
    fireEvent.scroll(document.getElementById("scroll")!);
    await waitFor(() => expect(cards()).toHaveLength(3));
    expect(feedCalls(calls).map((c) => c.url)).toEqual([
      "/api/monitor/feed?range=today&limit=30", "/api/monitor/feed?range=today&before=29&limit=30"]);
    fireEvent.scroll(document.getElementById("scroll")!);                       // all there: no more asking
    await act(async () => {});
    expect(feedCalls(calls)).toHaveLength(2);
  });

  it("goes on loading while a short list leaves the end in sight", async () => {
    const { calls } = await renderMonitor("#live", {
      "GET /api/monitor/feed": pages([card(30, { status: "failed", answer: null })], [card(20)], [card(10)]),
    });
    await waitFor(() => expect(ids()).toEqual([30, 20, 10]));
    expect(feedCalls(calls).map((c) => new URL(c.url, "http://test").searchParams.get("before"))).toEqual([null, "30", "20"]);
  });

  it("does not page while another view is shown", async () => {
    const ahead = { value: 5000 };
    layout(ahead);
    const { calls } = await renderMonitor("#live", { "GET /api/monitor/feed": pages([card(30)], [card(20)]) });
    await waitFor(() => expect(cards()).toHaveLength(1));
    act(() => {
      window.location.hash = "#people";
      window.dispatchEvent(new HashChangeEvent("hashchange"));
    });
    ahead.value = 0;
    fireEvent.scroll(document.getElementById("scroll")!);
    await act(async () => {});
    expect(feedCalls(calls)).toHaveLength(1);
  });
});

describe("new questions from the stream", () => {
  it("go straight in at the top, marked new, when the list is at its top", async () => {
    const { stream } = await renderMonitor("#live", feedOf([card(10)]));
    await waitFor(() => expect(cardEl(10)).not.toBeNull());
    scroller(40);
    stream().send({ type: "item", item: card(11, { status: "answering", answer: null }) });
    expect(ids()).toEqual([11, 10]);
    expect(cardEl(11)).toHaveClass("card", "answering", "fresh");
    expect(cardEl(10)).not.toHaveClass("fresh");
    expect(document.querySelectorAll("#feed .day")).toHaveLength(1);           // the same day: under the same line
    stream().send({ type: "item", item: card(11, { status: "answered" }) });
    expect(cardEl(11)!.className).toBe("card answered");                        // drawn again: no longer "new"
  });

  it("wait behind “N new” while the person reads further down, and come in with a click", async () => {
    const { stream } = await renderMonitor("#live", feedOf([card(10)]));
    await waitFor(() => expect(cardEl(10)).not.toBeNull());
    const scroll = scroller(900);
    stream().send({ type: "item", item: card(11) });
    stream().send({ type: "item", item: card(12) });
    stream().send({ type: "item", item: card(12, { status: "failed", answer: null }) });   // a newer state of one waiting
    stream().send({ type: "item", item: card(4) });                                       // older than the list: not shown
    expect(ids()).toEqual([10]);
    const pill = screen.getByRole("button", { name: "2 new" });
    expect(pill).toHaveClass("more-pill");
    expect(pill.querySelector("svg.i.sm")).not.toBeNull();
    expect(document.getElementById("feed")!.firstElementChild).toBe(pill);
    await userEvent.click(pill);
    expect(ids()).toEqual([12, 11, 10]);
    expect(cardEl(12)).toHaveClass("card", "failed", "fresh");
    expect(cardEl(11)).toHaveClass("fresh");
    expect(screen.queryByRole("button", { name: /new$/ })).toBeNull();
    expect(scroll.to).toHaveBeenCalledWith({ top: 0 });
  });

  it("come in by themselves when the person scrolls back to the top", async () => {
    const { stream } = await renderMonitor("#live", feedOf([card(10)]));
    await waitFor(() => expect(cardEl(10)).not.toBeNull());
    const scroll = scroller(900);
    stream().send({ type: "item", item: card(11) });
    expect(screen.getByRole("button", { name: "1 new" })).toBeInTheDocument();
    scroll.at(300);
    fireEvent.scroll(scroll.box);
    expect(ids()).toEqual([10]);
    scroll.at(100);
    fireEvent.scroll(scroll.box);
    expect(ids()).toEqual([11, 10]);
    expect(screen.queryByRole("button", { name: "1 new" })).toBeNull();
  });

  it("do not come in by themselves while another view is shown", async () => {
    const { stream } = await renderMonitor("#live", feedOf([card(10)]));
    await waitFor(() => expect(cardEl(10)).not.toBeNull());
    const scroll = scroller(900);
    stream().send({ type: "item", item: card(11) });
    go("#people");
    scroll.at(0);
    fireEvent.scroll(scroll.box);
    expect(ids()).toEqual([10]);
    expect(document.querySelector("#feed .more-pill")).toHaveTextContent("1 new");
  });

  it("only when they belong to the list shown", async () => {
    const { stream } = await renderMonitor("#live?status=failed", feedOf([card(10, { status: "failed", answer: null })]));
    await waitFor(() => expect(cardEl(10)).not.toBeNull());
    stream().send({ type: "item", item: card(11) });                            // answered: not in "Failed"
    stream().send({ type: "item", item: card(12, { status: "failed", answer: null }) });
    expect(ids()).toEqual([12, 10]);
  });

  it("never while searching (only the server can match words), and nothing that is shown leaves", async () => {
    const { stream } = await renderMonitor("#live?q=flour", feedOf([card(10, { status: "answering", answer: null })]));
    await waitFor(() => expect(cardEl(10)).not.toBeNull());
    stream().send({ type: "item", item: card(11) });
    stream().send({ type: "item", item: card(10, { status: "answered" }) });
    expect(ids()).toEqual([10]);
    expect(cardEl(10)).toHaveClass("answered");
    expect(cardEl(10)).not.toHaveClass("gone");
  });

  it("a question that no longer belongs fades out, then goes, and an emptied list says so", async () => {
    const { stream } = await renderMonitor("#live?status=answering", feedOf([card(10, { status: "answering", answer: null })]));
    await waitFor(() => expect(cardEl(10)).not.toBeNull());
    stream().send({ type: "item", item: card(10, { status: "answered" }) });
    expect(cardEl(10)).toHaveClass("gone");
    expect(cardEl(10)).toHaveClass("answering");                                // as it was, while it fades
    await waitFor(() => expect(cardEl(10)).toBeNull());
    expect(document.querySelector("#feed .day")).toBeNull();
    expect(document.querySelector("#feed .empty")).toHaveTextContent("Nothing matches");
  });
});

describe("opening a question", () => {
  it("opens it with a click (a history entry only when none was open), marks it and brings it into view", async () => {
    const into = vi.fn();
    (HTMLElement.prototype as { scrollIntoView?: unknown }).scrollIntoView = into;
    await renderMonitor("#live", feedOf([card(10), card(9)]));
    await waitFor(() => expect(cards()).toHaveLength(2));
    const before = window.history.length;
    await userEvent.click(cardEl(10)!.querySelector("p.q")!);
    expect(window.location.hash).toBe("#live?item=10");
    expect(window.history.length).toBe(before + 1);
    expect(cardEl(10)).toHaveClass("sel");
    expect(into).toHaveBeenCalledTimes(1);
    expect(into.mock.contexts[0]).toBe(cardEl(10));
    expect(into).toHaveBeenCalledWith({ block: "nearest", behavior: "smooth" });
    await userEvent.click(cardEl(9)!);
    expect(window.location.hash).toBe("#live?item=9");
    expect(window.history.length).toBe(before + 1);
    expect(cardEl(9)).toHaveClass("sel");
    expect(cardEl(10)).not.toHaveClass("sel");
    expect(into.mock.contexts[1]).toBe(cardEl(9));
  });

  it("opens the focused card with Enter or Space, always with a history entry", async () => {
    await renderMonitor("#live", feedOf([card(10), card(9)]));
    await waitFor(() => expect(cards()).toHaveLength(2));
    const before = window.history.length;
    cardEl(10)!.focus();
    await userEvent.keyboard("{Enter}");
    expect(window.location.hash).toBe("#live?item=10");
    cardEl(9)!.focus();
    await userEvent.keyboard(" ");
    expect(window.location.hash).toBe("#live?item=9");
    expect(window.history.length).toBe(before + 2);
  });

  it("filters by the person with Enter on their name, without opening the question", async () => {
    const { calls } = await renderMonitor("#live", feedOf([card(10)]));
    await waitFor(() => expect(cardEl(10)).not.toBeNull());
    within(cardEl(10)!).getByRole("button", { name: "Jasur" }).focus();
    await userEvent.keyboard("{Enter}");
    expect(window.location.hash).toBe("#live?person=11&name=Jasur");
    await waitFor(() => expect(feedCalls(calls).at(-1)!.url).toBe("/api/monitor/feed?person=11&range=today&limit=30"));
  });

  it("keeps the open question marked when the stream brings it again", async () => {
    const { stream } = await renderMonitor("#live", feedOf([card(10, { status: "answering", answer: null }), card(9)]));
    await waitFor(() => expect(cards()).toHaveLength(2));
    await userEvent.click(cardEl(10)!);
    expect(cardEl(10)).toHaveClass("sel");
    stream().send({ type: "item", item: card(10, { status: "answered" }) });
    expect(cardEl(10)!.className).toBe("card answered sel");
  });

  it("shows only that person's questions from their name, and that bot's from its chip, without opening it", async () => {
    const { calls } = await renderMonitor("#live", feedOf([card(10)]));
    await waitFor(() => expect(cardEl(10)).not.toBeNull());
    await userEvent.click(within(cardEl(10)!).getByRole("button", { name: "Jasur" }));
    expect(window.location.hash).toBe("#live?person=11&name=Jasur");
    await waitFor(() => expect(feedCalls(calls).at(-1)!.url).toBe("/api/monitor/feed?person=11&range=today&limit=30"));
    await waitFor(() => expect(cardEl(10)).not.toBeNull());
    await userEvent.click(within(cardEl(10)!).getByRole("button", { name: "Main bot" }));
    expect(window.location.hash).toBe("#live?person=11&name=Jasur&front=main");
    await waitFor(() => expect(feedCalls(calls).at(-1)!.url).toBe("/api/monitor/feed?person=11&front=main&range=today&limit=30"));
    expect(calls.every((c) => c.method === "GET")).toBe(true);                  // the monitor only reads
  });

  it("opens the first question with j, and the next one with j again", async () => {
    await renderMonitor("#live", feedOf([card(10), card(9)]));
    await waitFor(() => expect(cards()).toHaveLength(2));
    await userEvent.keyboard("j");
    expect(window.location.hash).toBe("#live?item=10");
    await userEvent.keyboard("j");
    expect(window.location.hash).toBe("#live?item=9");
    expect(cardEl(9)).toHaveClass("sel");
  });
});

describe("the list in Uzbek", () => {
  it("switches the cards, the days, the flags and the waiting pill", async () => {
    const { stream } = await renderMonitor("#live", feedOf([
      card(10, { flag: "asked for a password, key or token", sources: [{ type: "memory", calls: 1, errors: 0 }] }),
      card(9, { status: "refused", error: "reach", answer: null, at: "2026-10-07T12:00:00+00:00",
        flag: "a reason this page does not know" }),
      card(8, { status: "answering", answer: null, at: "2026-10-05T10:00:00+00:00" }),
    ]));
    await waitFor(() => expect(cards()).toHaveLength(3));
    scroller(900);
    stream().send({ type: "item", item: card(11) });
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    expect([...document.querySelectorAll("#feed .day")].map((d) => d.textContent)).toEqual(["Bugun", "Kecha", "5-oktabr, dushanba"]);
    expect(cardEl(10)!.querySelector(".status")).toHaveTextContent("5.0 s da javob berildi");
    expect(cardEl(10)!.querySelector(".flag")).toHaveTextContent("Parol, kalit yoki token so‘radi");
    expect(cardEl(10)!.querySelector(".srcs")).toHaveTextContent("Xotira");
    expect(cardEl(10)!.querySelector(".right time")).toHaveTextContent("30 daqiqa oldin");
    expect(cardEl(10)!.querySelector(".right time")).toHaveAttribute("title", "8-okt 2026, 13:30:00");
    expect(cardEl(9)!.querySelector(".reply .text")).toHaveTextContent("Bu bot Zarina ga yetib bormaydi");
    expect(cardEl(9)!.querySelector(".status")).toHaveTextContent("Rad etildi");
    expect(cardEl(9)!.querySelector(".flag")).toHaveTextContent("a reason this page does not know");
    expect(cardEl(8)!.querySelector(".live-text")).toHaveTextContent("Boshlanmoqda");
    expect(cardEl(8)!.querySelector(".status")).toHaveTextContent(/^Javob berilmoqda · \d+:\d\d$/);
    expect(screen.getByRole("button", { name: "1 ta yangi" })).toBeInTheDocument();
  });

  it("switches what an empty list says", async () => {
    await renderMonitor();
    await waitFor(() => expect(document.querySelector("#feed .empty")).not.toBeNull());
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    const empty = document.querySelector<HTMLElement>("#feed .empty")!;
    expect(within(empty).getByRole("heading", { level: 3 })).toHaveTextContent("Hali savollar yo‘q");
    expect(empty).toHaveTextContent(/^Hali savollar yo‘qOdamlar kompaniya botlari yoki ilovalariga yozganda/);
  });

  it("switches the end of a long list", async () => {
    await renderMonitor("#live", feedOf([7, 6, 5, 4, 3, 2, 1].map((id) => card(id))));
    await waitFor(() => expect(cards()).toHaveLength(7));
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    expect(end()).toBeVisible();
    expect(end()).toHaveTextContent(/^Hammasi shu\.$/);
  });
});
