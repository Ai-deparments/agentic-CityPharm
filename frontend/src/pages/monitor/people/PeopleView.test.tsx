import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { Me } from "../../../lib/api";
import { META, OPERATOR, OWNER, renderMonitor } from "../../../test/monitor";
import { hue } from "../format";
import type { PeopleResponse, PersonRow } from "./people";
import { go, hold, unreachable } from "./testing";

function person(more: Partial<PersonRow>): PersonRow {
  return {
    id: 1, name: "Someone", kind: "member", member: null, role: "", owner: false, questions: 0, refused: 0, failed: 0,
    flagged: 0, cost: 0, last_at: null, since: null, departments: {}, identities: [], ...more,
  };
}

/** Server order: questions, then the last message, then the name. META.now is 09:00 UTC. */
const PEOPLE: PeopleResponse = {
  range: "today",
  since: "2026-10-07T19:00:00+00:00",
  people: [
    person({ id: 11, name: "Jasur", member: "Jasur", owner: true, questions: 9, cost: 1.5, last_at: "2026-10-08T07:00:00+00:00",
      departments: { bi: 3, leadership: 6 }, identities: [{ channel: "telegram", username: "jasur_t" }] }),
    person({ id: 12, name: "Aziz Karimov", member: "Aziz", role: "HR manager", questions: 5, refused: 1, flagged: 2, cost: 0.42,
      last_at: "2026-10-08T08:55:00.123456+00:00", departments: { hr: 5 },
      identities: [{ channel: "api", username: "aziz_api" }, { channel: "telegram", username: "aziz_hr" }] }),
    person({ id: 13, name: "Shop app", kind: "app", refused: 2, last_at: "2026-10-08T08:58:00+00:00",
      identities: [{ channel: "api", username: null }] }),
    person({ id: 14, name: "Dilnoza Yo‘ldosheva", kind: "guest", last_at: "2026-09-20T10:00:00+00:00" }),
    person({ id: null, name: "Malika", role: "Accountant" }),
  ],
};

const page = () => document.getElementById("people-page")!;
const cards = () => Array.from(page().querySelectorAll<HTMLButtonElement>("button.person"));
const card = (name: string) => cards().find((c) => c.querySelector(".top b")!.firstChild!.textContent === name)!;
const names = () => cards().map((c) => c.querySelector(".top b")!.firstChild!.textContent);
const count = () => document.getElementById("people-count")!.textContent;
const box = () => screen.getByRole("searchbox", { name: "Find a person" });

/** The People view with these answers, once its cards are there. */
async function openPeople(routes: Parameters<typeof renderMonitor>[1] = {}, hash = "#people", me: Me = OWNER) {
  const shown = await renderMonitor(hash, { "GET /api/monitor/people": { body: PEOPLE }, ...routes }, me);
  await waitFor(() => expect(cards().length).toBeGreaterThan(0));
  return shown;
}

describe("the People view", () => {
  it("asks for the range's people when it opens: a GET, no language, no body, no CSRF value", async () => {
    const { calls } = await openPeople();
    const asked = calls.filter((c) => c.path === "/api/monitor/people");
    expect(asked).toHaveLength(1);
    expect(asked[0].method).toBe("GET");
    expect(asked[0].url).toBe("/api/monitor/people?range=today");
    expect(asked[0].body).toBeUndefined();
    expect(asked[0].headers["x-csrf-token"]).toBeUndefined();
    expect(asked[0].headers["x-agentco-token"]).toBeUndefined();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("People");
  });

  it("asks for the range in the address", async () => {
    const { calls } = await openPeople({}, "#people?range=30d");
    expect(calls.filter((c) => c.path === "/api/monitor/people").map((c) => c.url)).toEqual(["/api/monitor/people?range=30d"]);
  });

  it("sends the one-time key with the request when this tab holds one (before any web account exists)", async () => {
    window.sessionStorage.setItem("agentco-token", "key-1");
    const { calls } = await openPeople({}, "#people", OPERATOR);
    const asked = calls.find((c) => c.path === "/api/monitor/people")!;
    expect(asked.url).toBe("/api/monitor/people?range=today");
    expect(asked.headers["x-agentco-token"]).toBe("key-1");
    expect(asked.headers["x-csrf-token"]).toBeUndefined();
  });

  it("shows six skeleton cards until the first answer, and no count", async () => {
    await renderMonitor("#live", { "GET /api/monitor/people": { body: PEOPLE } });
    const held = hold("/api/monitor/people");
    await go("#people");
    await waitFor(() => expect(held).toHaveLength(1));
    expect(page().querySelectorAll("div.person")).toHaveLength(6);
    expect(page().querySelectorAll("div.person .sk.l1, div.person .sk.l2, div.person .sk.l3")).toHaveLength(18);
    expect(count()).toBe("");
    await held[0].release();
    await waitFor(() => expect(cards()).toHaveLength(5));
    expect(page().querySelectorAll("div.person")).toHaveLength(0);
  });

  it("shows the active people first, then those not active in the range, and counts them all", async () => {
    await openPeople();
    expect(names()).toEqual(["Jasur", "Aziz Karimov", "Shop app", "Dilnoza Yo‘ldosheva", "Malika"]);
    const grids = page().querySelectorAll(":scope > .people");
    expect(grids).toHaveLength(2);
    expect(grids[0].querySelectorAll(".person")).toHaveLength(3);          // refused only still counts as active
    expect(grids[1].querySelectorAll(".person.quiet")).toHaveLength(2);
    expect(page().querySelector(".section-title")).toHaveTextContent("Not active in this period · 2");
    expect(count()).toBe("5 people");
  });

  it("draws an active card: owner tag, @username, numbers, money, departments, when they last wrote", async () => {
    await openPeople();
    const jasur = card("Jasur");
    expect(jasur).toHaveClass("person");
    expect(jasur).not.toHaveClass("quiet");
    expect(jasur.querySelector(".top b")).toHaveTextContent("Jasur Owner");
    expect(jasur.querySelector(".top b .tag.owner")).toHaveTextContent("Owner");
    expect(jasur.querySelector(".top small")).toHaveTextContent("@jasur_t");
    const avatar = jasur.querySelector(".av")!;
    expect(avatar.className).toBe("av");
    expect(avatar).toHaveTextContent("JA");
    expect(avatar.getAttribute("style")).toContain(`--c: ${hue("Jasur")}`);
    expect(jasur.querySelector(".flagged")).toBeNull();
    const nums = Array.from(jasur.querySelectorAll(".nums > div")).map((d) => [d.querySelector("b")!.textContent, d.querySelector("small")!.textContent]);
    expect(nums).toEqual([["9", "questions"], ["0", "refused"], ["$1.50", "spent"]]);
    const bars = Array.from(jasur.querySelectorAll(".stack i")).map((i) => i.getAttribute("style"));
    expect(bars).toEqual(["--c: #7c5ce0; --w: 66.7;", "--c: #2f8fd8; --w: 33.3;"]);       // the biggest first
    const legend = Array.from(jasur.querySelectorAll(".legend span"));
    expect(legend.map((s) => s.textContent)).toEqual(["Leadership 67%", "Analytics 33%"]);
    expect(legend[0].getAttribute("style")).toBe("--c: #7c5ce0;");
    expect(jasur.querySelector(".bottom")).toHaveTextContent("2 h ago");
    expect(jasur.querySelector(".bottom svg.i.sm")).not.toBeNull();
    expect(jasur.querySelector(".bottom .go")).toHaveTextContent("Questions");
  });

  it("puts the role before the Telegram username, and a flag badge on whom to check", async () => {
    await openPeople();
    const aziz = card("Aziz Karimov");
    expect(aziz.querySelector(".top small")).toHaveTextContent("HR manager · @aziz_hr");
    expect(aziz.querySelector(".top .tag")).toBeNull();
    expect(aziz.querySelector(".flag.flagged")).toHaveTextContent("2");
    expect(aziz.querySelector(".flag.flagged svg.i.sm")).not.toBeNull();
    expect(aziz.querySelector(".nums")).toHaveTextContent("5questions1refused$0.420spent");
    expect(aziz.querySelector(".stack i")!.getAttribute("style")).toBe(`--c: ${hue("hr")}; --w: 100.0;`);    // HR has no colour
    expect(aziz.querySelector(".legend")).toHaveTextContent("HR 100%");
    expect(aziz.querySelector(".bottom")).toHaveTextContent("5 min ago");
  });

  it("shows an app with its sign, and the flagged count instead of money when it spent nothing", async () => {
    await openPeople();
    const app = card("Shop app");
    expect(app.querySelector(".av")).toHaveClass("av", "app");
    expect(app.querySelector(".av svg")).not.toBeNull();
    expect(app.querySelector(".top small")).toHaveTextContent("App");
    expect(app.querySelector(".nums")).toHaveTextContent("0questions2refused0to check");
    expect(app.querySelector(".stack")).toBeNull();
    expect(app.querySelector(".bottom")).toHaveTextContent("2 min ago");
  });

  it("draws a quiet card with only who they are and when they last wrote", async () => {
    await openPeople();
    const guest = card("Dilnoza Yo‘ldosheva");
    expect(guest).toHaveClass("person", "quiet");
    expect(guest).toBeEnabled();
    expect(guest.querySelector(".top small")).toHaveTextContent("Guest");
    expect(guest.querySelector(".note")).toHaveTextContent("Last seen 20 Sep");
    expect(guest.querySelector(".nums, .stack, .bottom")).toBeNull();
    const never = card("Malika");
    expect(never).toBeDisabled();
    expect(never.querySelector(".top small")).toHaveTextContent("Accountant");
    expect(never.querySelector(".note")).toHaveTextContent("Hasn’t written yet");
  });

  it("says Member when there is nothing else to say about them", async () => {
    await openPeople({ "GET /api/monitor/people": { body: { ...PEOPLE, people: [person({ id: 5, name: "Bobur", questions: 1 })] } } });
    expect(card("Bobur").querySelector(".top small")).toHaveTextContent("Member");
  });

  it("shows no money on the subscription: the third number is what to check", async () => {
    await openPeople({ "GET /api/monitor/meta": { body: { ...META, provider: "claude-code" } } });
    expect(card("Jasur").querySelector(".nums")).toHaveTextContent("9questions0refused0to check");
    expect(card("Aziz Karimov").querySelector(".nums")).toHaveTextContent("5questions1refused2to check");
  });

  it("orders by most active, by the last message, or by name, and marks the order chosen", async () => {
    await openPeople();
    const sort = within(document.getElementById("people-sort")!);
    expect(sort.getByRole("button", { name: "Most active" })).toHaveClass("on");
    expect(sort.getByRole("button", { name: "Most active" })).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(sort.getByRole("button", { name: "Recent" }));
    expect(names()).toEqual(["Shop app", "Aziz Karimov", "Jasur", "Dilnoza Yo‘ldosheva", "Malika"]);
    expect(sort.getByRole("button", { name: "Recent" })).toHaveClass("on");
    expect(sort.getByRole("button", { name: "Most active" })).not.toHaveClass("on");
    expect(sort.getByRole("button", { name: "Most active" })).toHaveAttribute("aria-pressed", "false");
    await userEvent.click(sort.getByRole("button", { name: "Name" }));
    expect(names()).toEqual(["Aziz Karimov", "Jasur", "Shop app", "Dilnoza Yo‘ldosheva", "Malika"]);
    expect(sort.getByRole("button", { name: "Name" })).toHaveClass("on");
  });

  it("puts the same number of questions in order of the last message, and who never wrote last", async () => {
    await openPeople({ "GET /api/monitor/people": { body: { ...PEOPLE, people: [
      person({ id: 1, name: "Never", questions: 2 }),
      person({ id: 2, name: "Old", questions: 2, last_at: "2026-10-01T09:00:00+00:00" }),
      person({ id: 3, name: "New", questions: 2, last_at: "2026-10-08T08:00:00+00:00" }),
      person({ id: 4, name: "Most", questions: 7, last_at: "2026-09-01T09:00:00+00:00" }),
    ] } } });
    expect(names()).toEqual(["Most", "New", "Old", "Never"]);
    await userEvent.click(screen.getByRole("button", { name: "Recent" }));
    expect(names()).toEqual(["New", "Old", "Most", "Never"]);
  });

  it("finds people by name, role or @username, with any apostrophe, without asking the server", async () => {
    const { calls } = await openPeople();
    const asked = calls.length;
    await userEvent.type(box(), "hr ");
    expect(names()).toEqual(["Aziz Karimov"]);
    expect(count()).toBe("1 people");
    await userEvent.clear(box());
    await userEvent.type(box(), "@JASUR");
    expect(names()).toEqual(["Jasur"]);
    await userEvent.clear(box());
    await userEvent.type(box(), "aziz_api");                      // every username, not only Telegram's
    expect(names()).toEqual(["Aziz Karimov"]);
    await userEvent.clear(box());
    await userEvent.type(box(), "yo'ldosh");
    expect(names()).toEqual(["Dilnoza Yo‘ldosheva"]);
    expect(page().querySelector(".section-title")).toHaveTextContent("Not active in this period · 1");
    await userEvent.clear(box());
    expect(names()).toHaveLength(5);
    expect(calls.length).toBe(asked);
  });

  it("says nothing matches when the search leaves nobody", async () => {
    await openPeople();
    await userEvent.type(box(), "nobody here");
    expect(cards()).toHaveLength(0);
    expect(count()).toBe("0 people");
    const empty = page().querySelector(".empty")!;
    expect(empty.querySelector(".art svg")).not.toBeNull();
    expect(within(empty as HTMLElement).getByRole("heading", { level: 3 })).toHaveTextContent("Nothing matches");
    expect(page().querySelector(".section-title")).toBeNull();
  });

  it("shows a company with nobody yet as nothing matches", async () => {
    await renderMonitor("#people", { "GET /api/monitor/people": { body: { ...PEOPLE, people: [] } } });
    await waitFor(() => expect(page().querySelector(".empty")).toHaveTextContent("Nothing matches"));
    expect(count()).toBe("0 people");
  });

  it("shows Live with only that person's questions when a card is clicked", async () => {
    const { calls } = await openPeople();
    await userEvent.click(card("Aziz Karimov"));
    expect(window.location.hash).toBe("#live?person=12&name=Aziz+Karimov");
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Questions and answers");
    await waitFor(() => expect(calls.some((c) => c.path === "/api/monitor/feed" && c.url.includes("person=12"))).toBe(true));
  });

  it("opens Live for a quiet person too, and does nothing for someone who never wrote", async () => {
    await openPeople();
    await userEvent.click(card("Malika"));
    expect(window.location.hash).toBe("#people");
    await userEvent.click(card("Dilnoza Yo‘ldosheva"));
    expect(window.location.hash).toBe("#live?person=14&name=Dilnoza+Yo%E2%80%98ldosheva");
  });

  it("keeps the search and the order while the page lives, and asks again on every visit", async () => {
    const { calls } = await openPeople();
    await userEvent.type(box(), "jasur");
    await userEvent.click(screen.getByRole("button", { name: "Name" }));
    await go("#insights");
    await go("#people");
    await waitFor(() => expect(calls.filter((c) => c.path === "/api/monitor/people")).toHaveLength(2));
    expect(box()).toHaveValue("jasur");
    expect(screen.getByRole("button", { name: "Name" })).toHaveClass("on");
    expect(names()).toEqual(["Jasur"]);
  });

  it("keeps what it shows while it asks again for the same range", async () => {
    await openPeople();
    await go("#live");
    const held = hold("/api/monitor/people");
    await go("#people");
    await waitFor(() => expect(held).toHaveLength(1));
    expect(cards()).toHaveLength(5);
    expect(count()).toBe("5 people");
    await held[0].release();
  });

  it("shows the skeleton again for another range, and asks for it", async () => {
    const { calls } = await openPeople();
    const held = hold("/api/monitor/people");
    await userEvent.click(screen.getByRole("button", { name: "7 days" }));
    await waitFor(() => expect(held).toHaveLength(1));
    expect(held[0].url).toBe("/api/monitor/people?range=7d");
    expect(cards()).toHaveLength(0);
    expect(page().querySelectorAll("div.person")).toHaveLength(6);
    expect(count()).toBe("");
    await held[0].release();
    await waitFor(() => expect(cards()).toHaveLength(5));
    expect(calls.some((c) => c.url === "/api/monitor/stats?range=7d")).toBe(true);
  });

  it("drops what it holds when the range is changed on another view, and asks for that range on the next visit", async () => {
    const { calls } = await openPeople();
    await go("#live");
    await userEvent.click(screen.getByRole("button", { name: "30 days" }));
    expect(calls.filter((c) => c.path === "/api/monitor/people")).toHaveLength(1);       // not while it is hidden
    const held = hold("/api/monitor/people");
    await go("#people");                                                                  // the range this browser keeps
    await waitFor(() => expect(held).toHaveLength(1));
    expect(held[0].url).toBe("/api/monitor/people?range=30d");
    expect(cards()).toHaveLength(0);
    expect(page().querySelectorAll("div.person")).toHaveLength(6);
    expect(count()).toBe("");
    await held[0].release();
    await waitFor(() => expect(cards()).toHaveLength(5));
  });

  it("keeps only the answer of the last range asked for", async () => {
    await openPeople({ "GET /api/monitor/people": (call) => ({ body: call.url.includes("range=7d") ? { ...PEOPLE, range: "7d", people: [] } : PEOPLE }) });
    const held = hold("/api/monitor/people");
    await userEvent.click(screen.getByRole("button", { name: "7 days" }));
    await userEvent.click(screen.getByRole("button", { name: "30 days" }));
    await waitFor(() => expect(held).toHaveLength(2));
    await held[1].release();                                   // 30 days answers first
    await waitFor(() => expect(cards()).toHaveLength(5));
    expect(count()).toBe("5 people");
    await held[0].release();                                   // the late 7 days answer is dropped
    await new Promise((r) => setTimeout(r, 20));
    expect(cards()).toHaveLength(5);
  });

  it("explains a database it cannot read, on this view only, and shows nothing", async () => {
    await renderMonitor("#people", { "GET /api/monitor/people": { status: 503, body: { error: "the company's database is not reachable", code: "db.connect" } } });
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("The monitor can’t read the company’s data right now");
    expect(alert).toHaveTextContent("the company's database is not reachable");
    expect(page()).toBeEmptyDOMElement();
    expect(count()).toBe("");
    await go("#live");
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("takes the banner off once the people can be read again", async () => {
    let down = true;
    await renderMonitor("#people", { "GET /api/monitor/people": () => (down ? { status: 503, body: { error: "db is down", code: "db" } } : { body: PEOPLE }) });
    await screen.findByRole("alert");
    down = false;
    await go("#live");
    await go("#people");
    await waitFor(() => expect(cards()).toHaveLength(5));
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("asks again when its nav link is followed after a failed load of the range (as the old page: nothing held)", async () => {
    let down = true;
    const { calls } = await openPeople({ "GET /api/monitor/people": (call) => (call.url.endsWith("range=7d") && down
      ? { status: 503, body: { error: "db is down", code: "db" } } : { body: PEOPLE }) });
    await userEvent.click(screen.getByRole("button", { name: "7 days" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("db is down");
    expect(page()).toBeEmptyDOMElement();
    expect(window.location.hash).toBe("#people?range=7d");
    down = false;
    await userEvent.click(within(document.getElementById("nav")!).getByRole("link", { name: "People" }));
    await waitFor(() => expect(cards()).toHaveLength(5));
    expect(calls.filter((c) => c.path === "/api/monitor/people").map((c) => c.url)).toEqual([
      "/api/monitor/people?range=today", "/api/monitor/people?range=7d", "/api/monitor/people?range=7d"]);
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("asks once on a new address of the same list while nothing is held, and not while the answer is on its way or held", async () => {
    let down = true;
    const { calls } = await renderMonitor("#people", { "GET /api/monitor/people": () => (down ? { status: 503, body: { error: "db is down" } } : { body: PEOPLE }) });
    await screen.findByRole("alert");
    down = false;
    const held = hold("/api/monitor/people");
    await go("#people?range=today");                         // the same list at another address: asks again
    await waitFor(() => expect(held).toHaveLength(1));
    await go("#people");                                     // the answer is on its way: no second request
    expect(held).toHaveLength(1);
    await held[0].release();
    await waitFor(() => expect(cards()).toHaveLength(5));
    await go("#people?range=today");                         // held: nothing more
    await new Promise((r) => setTimeout(r, 20));
    expect(held).toHaveLength(1);
    expect(calls.filter((c) => c.path === "/api/monitor/people")).toHaveLength(2);
  });

  it("explains a server error too", async () => {
    await renderMonitor("#people", { "GET /api/monitor/people": { status: 500, body: { error: "division by zero" } } });
    expect(await screen.findByRole("alert")).toHaveTextContent("division by zero");
    expect(page()).toBeEmptyDOMElement();
  });

  it("shows nothing, and no banner, when the server refuses", async () => {
    const { calls } = await renderMonitor("#people", { "GET /api/monitor/people": { status: 403, body: { error: "Not allowed.", code: "auth.forbidden" } } });
    await waitFor(() => expect(calls.some((c) => c.path === "/api/monitor/people")).toBe(true));
    await waitFor(() => expect(page()).toBeEmptyDOMElement());
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("shows nothing, and no banner, when the server cannot be reached (as the old page did)", async () => {
    await renderMonitor("#live", { "GET /api/monitor/people": { body: PEOPLE } });
    unreachable("/api/monitor/people");
    await go("#people");
    await waitFor(() => expect(page()).toBeEmptyDOMElement());                // the skeleton, then nothing
    expect(screen.queryByRole("alert")).toBeNull();
    expect(count()).toBe("");
  });

  it("does not bring back the old people after a failed load", async () => {
    let down = false;
    await openPeople({ "GET /api/monitor/people": () => (down ? { status: 503, body: { error: "db is down" } } : { body: PEOPLE }) });
    down = true;
    await go("#live");
    await go("#people");
    await screen.findByRole("alert");
    expect(page()).toBeEmptyDOMElement();
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    expect(page()).toBeEmptyDOMElement();
  });

  it("speaks Uzbek without asking the server again", async () => {
    const { calls } = await openPeople();
    const asked = calls.filter((c) => c.path === "/api/monitor/people").length;
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    expect(screen.getByRole("searchbox", { name: "Xodimni topish" })).toHaveAttribute("placeholder", "Xodimni topish");
    expect(screen.getByRole("button", { name: "Eng faol" })).toHaveClass("on");
    expect(screen.getByRole("button", { name: "Yaqinda" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Ism" })).toBeInTheDocument();
    expect(count()).toBe("5 kishi");
    expect(card("Jasur").querySelector(".tag.owner")).toHaveTextContent("Egasi");
    expect(card("Jasur").querySelector(".nums")).toHaveTextContent("9savol0rad etilgan$1.50sarf");
    expect(card("Jasur").querySelector(".bottom")).toHaveTextContent("2 soat oldinSavollari");
    expect(card("Shop app").querySelector(".nums")).toHaveTextContent("0savol2rad etilgan0tekshirish");
    expect(card("Shop app").querySelector(".top small")).toHaveTextContent("Ilova");
    expect(card("Dilnoza Yo‘ldosheva").querySelector(".top small")).toHaveTextContent("Mehmon");
    expect(card("Dilnoza Yo‘ldosheva").querySelector(".note")).toHaveTextContent("Oxirgi marta 20-sen");
    expect(card("Malika").querySelector(".note")).toHaveTextContent("Hali yozmagan");
    expect(page().querySelector(".section-title")).toHaveTextContent("Bu davrda faol bo‘lmaganlar · 2");
    expect(calls.filter((c) => c.path === "/api/monitor/people")).toHaveLength(asked);
  });

  it("keeps the times up to date, on quiet cards too", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true, toFake: ["setInterval", "clearInterval", "Date"] });
    try {
      await openPeople({ "GET /api/monitor/people": { body: { ...PEOPLE, people: [
        person({ id: 1, name: "Busy", questions: 1, last_at: "2026-10-08T08:59:30+00:00" }),
        person({ id: 2, name: "Calm", last_at: "2026-10-08T08:59:30+00:00" }),
      ] } } });
      expect(card("Busy").querySelector(".bottom")).toHaveTextContent("just now");
      expect(card("Calm").querySelector(".note")).toHaveTextContent("Last seen just now");
      act(() => {
        vi.setSystemTime(Date.now() + 10 * 60 * 1000);
        vi.advanceTimersByTime(30000);
      });
      expect(card("Busy").querySelector(".bottom")).toHaveTextContent("11 min ago");
      expect(card("Calm").querySelector(".note")).toHaveTextContent("Last seen 11 min ago");
    } finally {
      vi.useRealTimers();
    }
  });
});
