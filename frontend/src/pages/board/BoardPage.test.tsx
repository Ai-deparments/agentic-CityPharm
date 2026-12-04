import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { navigate } from "../../lib/navigate";
import { FakeEventSource } from "../../test/eventsource";
import { fakeServer, type Routes } from "../../test/server";
import { BoardPage } from "./BoardPage";

const ORG = {
  company: "Demo Burger", language: "uz", lang: "en", provider: "anthropic", entry: "leadership.coo",
  departments: [
    { id: "leadership", name: "Leadership", color: "#3656f5", agents: ["leadership.ceo", "leadership.coo"] },
    { id: "bi", name: "Data", color: "#0b9a99", agents: ["bi.bi"] },
    { id: "hr", name: "HR", color: "#c56a12", agents: ["hr.head", "hr.recruiter#chilonzor"] },
  ],
  agents: {
    "leadership.ceo": { name: "CEO", persona: "Bobur", role: "Chief executive", tier: "T3", model: "claude-opus-5-5", department: "leadership", tools: [] },
    "leadership.coo": { name: "COO", persona: null, role: "Chief operating officer", tier: "T2", model: "claude-sonnet-5", department: "leadership", tools: [] },
    "bi.bi": { name: "Analyst", persona: "Dilnoza", role: "Sales numbers", tier: "T2", model: "claude-sonnet-5", department: "bi", tools: ["pos"] },
    "hr.head": { name: "HR manager", persona: "Zarina", role: "People", tier: "T2", model: "claude-sonnet-5", department: "hr", tools: [] },
    "hr.recruiter#chilonzor": { name: "Recruiter", persona: null, role: "Hiring", tier: "T1", model: "claude-haiku-4-5", department: "hr", tools: [] },
  },
};
const ME = { realm: "staff", id: 1, name: "Egasi", username: "egasi", roles: ["owner"], permissions: ["agents.ask"],
             must_change_password: false, csrf: "csrf-1" };
const STATUS = { name: "Demo Burger", running: true, spent: 0.25, budget: 20, provider: "anthropic", approvals: 0 };

function server(more: Routes = {}) {
  return fakeServer({
    "GET /api/auth/me": { body: ME },
    "GET /api/org": { body: ORG },
    "GET /api/status": { body: STATUS },
    "POST /api/ask": { body: { run: "run-1" } },
    ...more,
  });
}

let to: ReturnType<typeof vi.spyOn>;
beforeEach(() => {
  FakeEventSource.install();
  to = vi.spyOn(navigate, "to").mockImplementation(() => {});
});

describe("the board", () => {
  it("sends someone not signed in to sign in, and back here after", async () => {
    window.history.replaceState(null, "", "/board");
    fakeServer({ "GET /api/auth/me": { status: 401, body: { error: "sign in", code: "auth.required" } } });
    render(<BoardPage />);
    await waitFor(() => expect(to).toHaveBeenCalledWith("/login?next=%2Fboard"));
  });

  it("shows the company: its leaders on top, each department's agents, the provider and today's spending", async () => {
    server();
    render(<BoardPage />);
    expect(await screen.findByText("Demo Burger")).toBeInTheDocument();
    const board = screen.getByRole("region", { name: "Organisation" });
    expect(within(board).getByRole("button", { name: /Bobur/ })).toHaveClass("node", "big", "tier-T3");
    expect(within(board).getByRole("button", { name: /Recruiter · chilonzor/ })).toBeInTheDocument();
    expect(within(board).queryByText("Leadership")).not.toBeInTheDocument();      // the leaders are the top row
    expect(screen.getByText("Claude API key")).toBeInTheDocument();
    expect(await screen.findByText("today $0.25 of $20.00")).toBeInTheDocument();
    expect(screen.getByLabelText("Ask")).toHaveValue("leadership.coo");          // the front's entry
    expect(document.title).toBe("Demo Burger — live");
  });

  it("picks an agent from the board, and an example fills the question", async () => {
    server();
    render(<BoardPage />);
    await userEvent.click(await screen.findByRole("button", { name: /Zarina/ }));
    expect(screen.getByLabelText("Ask")).toHaveValue("hr.head");
    expect(screen.getByRole("textbox")).toHaveFocus();
    await userEvent.click(screen.getByRole("button", { name: "What is running out in stock?" }));
    expect(screen.getByRole("textbox")).toHaveValue("What is running out in stock?");
  });

  it("asks, follows the run live, shows the answer, then replays it", async () => {
    const { calls } = server();
    render(<BoardPage />);
    await userEvent.type(await screen.findByRole("textbox"), "Bugun qancha sotdik?");
    await userEvent.click(screen.getByRole("button", { name: "Ask" }));
    await waitFor(() => expect(FakeEventSource.opened).toHaveLength(1));
    expect(calls.find((c) => c.path === "/api/ask")!.body).toEqual({ question: "Bugun qancha sotdik?", agent: "leadership.coo" });
    expect(calls.find((c) => c.path === "/api/ask")!.headers["x-csrf-token"]).toBe("csrf-1");
    const stream = FakeEventSource.opened[0];
    expect(stream.url).toBe("/api/events?run=run-1");
    expect(screen.getByRole("button", { name: "Working…" })).toBeDisabled();

    stream.send({ kind: "turn_start", t: 0.1, agent: "leadership.coo", depth: 0, task: "Bugun qancha sotdik?" });
    stream.send({ kind: "turn_start", t: 0.5, agent: "bi.bi", depth: 1, task: "Savdo" });
    expect(screen.getByText("Dilnoza · Analyst is thinking…")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Dilnoza/ })).toHaveClass("thinking", "involved");
    expect(screen.getByRole("button", { name: /Chief operating officer/ })).toHaveClass("waiting");
    const wires = () => [...document.querySelectorAll("#wires path")].map((p) => p.getAttribute("class"));
    expect(wires()).toEqual(["active"]);                                    // a wire from whoever asked to whoever was asked
    stream.send({ kind: "tool_call", t: 1, agent: "bi.bi", depth: 1, name: "pos__sales_summary", input: "{}", result: "12,4" });
    expect(screen.getByText("pos: sales_summary", { selector: ".bubble" })).toBeInTheDocument();
    stream.send({ kind: "turn_end", t: 2, agent: "bi.bi", depth: 1, text: "12,4 mln" });
    expect(wires()).toEqual(["done"]);
    stream.send({ kind: "turn_end", t: 2.5, agent: "leadership.coo", depth: 0 });
    stream.send({ kind: "done", t: 2.6, agent: "leadership.coo", answer: "Bugun **12,4 mln** so'm:\n- naqd\n- karta", cost: 0.0042 });

    expect(stream.closed).toBe(true);
    expect(screen.getByText("Answered by COO", { selector: "#st-status" })).toBeInTheDocument();
    expect(screen.getByText("$0.0042")).toBeInTheDocument();
    const answer = screen.getByRole("heading", { name: "Answer" }).parentElement!;
    expect(within(answer).getByText("12,4 mln").tagName).toBe("B");
    expect(within(answer).getAllByRole("listitem").map((li) => li.textContent)).toEqual(["naqd", "karta"]);
    expect(screen.getByText("Dilnoza · Analyst used pos: sales_summary")).toBeInTheDocument();

    vi.useFakeTimers();
    try {
      await act(async () => screen.getByRole("button", { name: "Replay ×3" }).click());
      expect(screen.getByRole("button", { name: "Replay ×3" })).toBeDisabled();       // the ask button, while replaying
      await act(async () => vi.advanceTimersByTime(1000));                              // ×3: the whole run in under a second
      expect(screen.getByText("Answered by COO", { selector: "#st-status" })).toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });

  it("says when another question is still being answered", async () => {
    server({ "POST /api/ask": { status: 409, body: { error: "busy" } } });
    render(<BoardPage />);
    await userEvent.type(await screen.findByRole("textbox"), "Yana bir savol{Meta>}{Enter}{/Meta}");
    expect(await screen.findByRole("alert")).toHaveTextContent("Another question is still being answered");
    expect(FakeEventSource.opened).toHaveLength(0);
  });

  it("says the connection was lost when the stream breaks mid-run, in the page's language", async () => {
    window.localStorage.setItem("agentco-lang", "uz");
    server();
    render(<BoardPage />);
    await userEvent.type(await screen.findByRole("textbox"), "savol");
    await userEvent.click(screen.getByRole("button", { name: "So'rash" }));
    await waitFor(() => expect(FakeEventSource.opened).toHaveLength(1));
    FakeEventSource.opened[0].fail();
    expect(screen.getByText("Muammo: aloqa uzildi")).toBeInTheDocument();
  });

  it("passes the one-time key to the event stream, which cannot send headers", async () => {
    window.history.replaceState(null, "", "/board#t=one-time-key");
    server();
    render(<BoardPage />);
    await userEvent.type(await screen.findByRole("textbox"), "savol");
    await userEvent.click(screen.getByRole("button", { name: "Ask" }));
    await waitFor(() => expect(FakeEventSource.opened).toHaveLength(1));
    expect(FakeEventSource.opened[0].url).toBe("/api/events?run=run-1&t=one-time-key");
  });
});
