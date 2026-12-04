/* The People cards are drawn again only when what they show changes: not on the stream's events nor the KPIs, which
   change the monitor's context all day while the view stays mounted (the old page did no work here for them).
   A card's second line (subLine) is worked out once per drawing, so its calls count the drawings. */
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { card, META, renderMonitor } from "../../../test/monitor";
import { type PeopleResponse, subLine } from "./people";

vi.mock("./people", async (importOriginal) => {
  const real = await importOriginal<typeof import("./people")>();
  return { ...real, subLine: vi.fn(real.subLine) };
});

const PEOPLE: PeopleResponse = {
  range: "today",
  since: "2026-10-07T19:00:00+00:00",
  people: [
    { id: 12, name: "Aziz", kind: "member", member: "Aziz", role: "HR manager", owner: false, questions: 2, refused: 0,
      failed: 0, flagged: 0, cost: 0.1, last_at: "2026-10-08T08:00:00+00:00", since: null, departments: { hr: 2 }, identities: [] },
    { id: 13, name: "Bobur", kind: "guest", member: null, role: "", owner: false, questions: 0, refused: 0, failed: 0,
      flagged: 0, cost: 0, last_at: "2026-10-01T08:00:00+00:00", since: null, departments: {}, identities: [] },
  ],
};

const LIVE = { run: 1, message: 900, kind: "question", agent: "hr.hr", started: META.now, doing: { agent: "hr.hr", what: "thinking" }, steps: [] };

describe("the People cards", () => {
  it("are not drawn again for the stream's events or the KPIs, and still show Live for a person afterwards", async () => {
    const { calls, stream } = await renderMonitor("#people", { "GET /api/monitor/people": { body: PEOPLE } });
    await waitFor(() => expect(document.querySelectorAll("button.person")).toHaveLength(2));
    const drawn = () => vi.mocked(subLine).mock.calls.length;
    const stats = () => calls.filter((c) => c.path === "/api/monitor/stats").length;
    const before = drawn();
    const asked = stats();
    stream().send({ type: "live", now: META.now, live: [LIVE] });
    stream().send({ type: "item", item: card(900) });
    stream().send({ type: "live", now: META.now, live: [] });
    stream().send({ type: "ok" });                                    // the KPIs again: the monitor's filter() changes
    await waitFor(() => expect(stats()).toBe(asked + 1));
    await new Promise((r) => setTimeout(r, 20));
    expect(drawn()).toBe(before);
    await userEvent.click(screen.getByRole("button", { name: "Name" }));
    expect(drawn()).toBe(before);                                     // the same cards in another order
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    expect(drawn()).toBe(before + 2);                                 // the language: each drawn again
    expect(screen.getByText("Mehmon")).toBeInTheDocument();          // Bobur, a guest
    await userEvent.click(screen.getByText("Aziz"));
    expect(window.location.hash).toBe("#live?person=12&name=Aziz");
  });
});
