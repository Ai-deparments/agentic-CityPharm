import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { Me } from "../../../lib/api";
import { navigate } from "../../../lib/navigate";
import { FakeEventSource } from "../../../test/eventsource";
import { card as feedCard, META, monitorServer, OPERATOR, OWNER, renderMonitor, VIEWER } from "../../../test/monitor";
import type { Call, Routes } from "../../../test/server";
import { MonitorPage } from "../MonitorPage";
import { APPLY, applied, byLang, GET, hrOn, orgPage, SAVED } from "./fixtures";
import type { OrgPage } from "./types";

/* ------------------------------------------------------------------ helpers */

async function openPage(routes: Routes = {}, me: Me = OWNER) {
  const found = await renderMonitor("#departments", { [GET]: byLang, ...routes }, me);
  await screen.findByText(/Which departments and AI staff the company runs/);
  return found;
}

const card = (id: string) => document.querySelector<HTMLElement>(`article.dept-card[data-dept="${id}"]`)!;
const box = (name: string) => screen.getByRole("checkbox", { name, hidden: true }) as HTMLInputElement;
const row = (name: string) => box(name).closest("li")!;
const bar = () => document.querySelector<HTMLElement>(".org-bar");
const gets = (calls: Call[]) => calls.filter((c) => c.method === "GET" && c.path === "/api/data/departments");
const posts = (calls: Call[]) => calls.filter((c) => c.method === "POST");
const staffList = (id: string) => card(id).querySelector("details.org-staff") as HTMLDetailsElement;

/** Another view, or this one again, as a link or Back would show it. */
function go(hash: string) {
  act(() => {
    window.history.pushState(null, "", `/${hash}`);
    window.dispatchEvent(new PopStateEvent("popstate"));
  });
}

type Held = { waiting: () => number; release: () => Promise<void> };

/** Answers of the requests that match wait until a test lets them go (each in the order it was asked). */
function hold(match: (url: string) => boolean): Held {
  const real = globalThis.fetch;
  const waiting: Array<() => void> = [];
  vi.stubGlobal("fetch", (input: RequestInfo | URL, init?: RequestInit) => {
    const answer = real(input, init);
    if (!match(String(input))) return answer;
    return new Promise<Response>((resolve) => waiting.push(() => resolve(answer)));
  });
  return {
    waiting: () => waiting.length,
    release: async () => {
      await act(async () => {
        waiting.shift()?.();
      });
    },
  };
}

/** The requests that match never reach the server (the network is down). */
function cutOff(match: (url: string) => boolean): void {
  const real = globalThis.fetch;
  vi.stubGlobal("fetch", (input: RequestInfo | URL, init?: RequestInit) =>
    (match(String(input)) ? Promise.reject(new TypeError("Failed to fetch")) : real(input, init)));
}

/** The requests that match get a 200 that is not the server's JSON (a proxy's own page): lib/api reads it as {}. The
 *  pretend server still sees (and records) the request. */
function proxyPage(match: (url: string) => boolean): void {
  const real = globalThis.fetch;
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const answer = await real(input, init);
    if (!match(String(input))) return answer;
    return new Response("<html><body>Sign in to the Wi-Fi</body></html>", { status: 200, headers: { "Content-Type": "text/html" } });
  });
}

/** renderMonitor, with `before` changing the network from the very first request. */
async function renderWith(routes: Routes, before: () => void) {
  window.history.replaceState(null, "", "/#departments");
  FakeEventSource.install();
  vi.spyOn(navigate, "to").mockImplementation(() => {});
  const server = monitorServer({ [GET]: byLang, ...routes });
  before();
  render(<MonitorPage />);
  await screen.findByText(META.company);
  return server;
}

/* ------------------------------------------------------------------ what it shows */

describe("the Departments view shows", () => {
  it("the company's departments, totals, costs and license, read in the page's language", async () => {
    const { calls } = await openPage();
    expect(gets(calls).map((c) => c.url)).toEqual(["/api/data/departments?lang=en"]);
    expect(gets(calls)[0].headers["x-csrf-token"]).toBeUndefined();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Departments");
    expect(document.getElementById("range")).not.toBeVisible();

    const sum = document.querySelector<HTMLElement>(".sumchips.org-sum")!;
    expect(within(sum).getByText("4 departments · 7 AI staff on").tagName).toBe("B");
    expect(within(sum).getByText("5 of them run: the license leaves out 2")).toHaveClass("bad-text");
    expect(within(sum).getByText("about $1,234 a month of Claude usage")).toHaveClass("note");
    const license = within(sum).getByText(/License valid until 2027-01-31/);
    expect(license).toHaveClass("note");
    expect(license.querySelector("svg.i.sm")).not.toBeNull();

    expect([...document.querySelectorAll("article.dept-card")].map((a) => a.getAttribute("data-dept")))
      .toEqual(["leadership", "sales", "marketing", "hr", "finance"]);
    expect(document.querySelector(".org-note")).toBeNull();
    expect(bar()).toBeNull();
  });

  it("each department: its colour, director, state, staff and cost", async () => {
    await openPage();
    const lead = card("leadership");
    expect(lead).toHaveClass("dept-card", "st-on");
    expect(lead).not.toHaveClass("changed");
    expect(lead.style.getPropertyValue("--c")).toBe("#7c5ce0");
    expect(lead.querySelector(".dept-name b")).toHaveTextContent("Leadership");
    expect(lead.querySelector(".dept-name small")).toHaveTextContent("Zarina · COO AI");
    // the markup monitor.css styles: the dot and the name in the card's header, the switch as label.switch > input + span
    expect(lead.querySelector(":scope > header > span.dept-dot:first-child + div.dept-name")).not.toBeNull();
    expect(lead.querySelector(":scope > header > span.src")).toHaveTextContent("On");
    expect(lead.querySelector(":scope > header > label.switch:last-child > input + span")).not.toBeNull();
    expect(lead.querySelector(":scope > p.dept-meta")).not.toBeNull();
    expect(lead.querySelector(":scope > details.org-staff[data-dept-open=\"leadership\"] > summary + ul")).not.toBeNull();
    expect(within(lead).getByText("On")).toHaveClass("src", "real");
    expect(lead.querySelector(".dept-meta")).toHaveTextContent(
      "1 of 1 AI staff on · about $13 a month of Claude usage · always on");
    expect(box("Leadership")).toBeChecked();
    expect(box("Leadership")).toBeDisabled();
    expect(box("Chief operating officer")).toBeDisabled();

    const sales = card("sales");
    const salesSwitch = box("Sales").closest("label")!;
    expect(salesSwitch).toHaveClass("switch");
    expect(salesSwitch).not.toHaveClass("sm");
    expect(salesSwitch.parentElement!.tagName).toBe("HEADER");
    expect(box("Sales")).toHaveAttribute("type", "checkbox");
    expect(box("Sales")).toHaveAttribute("data-org-dept", "sales");
    expect(box("Sales").nextElementSibling!.tagName).toBe("SPAN");
    expect(box("Sales").nextElementSibling!.childNodes).toHaveLength(0);
    expect(sales.querySelector("header > .dept-dot")).not.toBeNull();
    expect(sales.querySelector(".dept-name small")!.textContent).toBe("");
    expect(sales.querySelector(".dept-meta")).toHaveTextContent("2 of 3 AI staff on · about $31 a month of Claude usage");
    expect(box("Sales")).toBeEnabled();

    expect(within(card("marketing")).getByText("No AI staff on")).toHaveClass("src", "demo");
    expect(card("marketing").querySelector(".dept-meta")!.textContent).toBe("0 of 1 AI staff on");

    const hr = card("hr");
    expect(hr).toHaveClass("st-off");
    expect(within(hr).getByText("Off")).toHaveClass("src", "none");
    expect(hr.querySelector(".dept-meta")!.textContent).toBe("Off · 2 AI staff when switched on");
    expect(box("HR")).not.toBeChecked();

    const finance = card("finance");
    expect(finance).toHaveClass("st-license");
    expect(within(finance).getByText("Not in license")).toHaveClass("src", "err");
    expect(finance.querySelector(".hint-box.bad")).toHaveTextContent(
      "Not in your license: it stays off until a new license is installed. To add it, ask Acme Support.");
    expect(finance.querySelector(".hint-box.bad svg.i.sm")).not.toBeNull();
    expect(sales.querySelector(".hint-box")).toBeNull();
  });

  it("each agent: its persona, copies, job, systems, license and cost", async () => {
    await openPage();
    const coo = row("Chief operating officer");
    expect(coo).toHaveClass("org-agent", "on");
    expect(coo.querySelector(".org-who > small")).toHaveTextContent("Zarina");
    expect(box("Chief operating officer")).toHaveAttribute("data-org-agent", "leadership.coo");
    expect(coo.querySelector(".org-who")!.textContent).toBe("Chief operating officer Zarina Runs the company day to day");
    expect(coo.querySelector(".org-cost")!.textContent).toBe("≈ $13/mo");
    expect(coo.querySelector(".org-needs")).toBeNull();

    const manager = row("Branch manager");
    // the markup monitor.css styles: li.org-agent > label.switch.sm (input + span), div.org-who, span.org-cost
    expect(manager.parentElement!.tagName).toBe("UL");
    expect([...manager.children].map((c) => `${c.tagName}.${[...c.classList].join(".")}`))
      .toEqual(["LABEL.switch.sm", "DIV.org-who", "SPAN.org-cost"]);
    expect(box("Branch manager").closest("label")).toHaveClass("switch", "sm");
    expect(box("Branch manager")).toHaveAttribute("type", "checkbox");
    expect(box("Branch manager")).toHaveAttribute("data-org-agent", "sales.manager");
    expect(box("Branch manager").nextElementSibling!.tagName).toBe("SPAN");
    expect(box("Branch manager").nextElementSibling!.childNodes).toHaveLength(0);
    expect(manager.querySelector(".org-who > b:first-child")).toHaveTextContent("Branch manager");
    expect(manager.querySelector(".org-who > span.org-role")).not.toBeNull();
    expect(within(manager).getByText("×3, one per branch")).toHaveClass("mini", "plain");
    expect(manager.querySelector(".org-role")).toHaveTextContent("Sales of one branch");
    expect(manager.querySelector("small.org-needs")).toHaveTextContent("Point of sale: demo data · CRM: no system chosen");
    expect(manager.querySelector(".org-needs svg.i.sm")).not.toBeNull();
    expect(manager.querySelector(".org-cost")!.textContent).toBe("≈ $30/mo");
    // one space between the name and the chips, none between the chips and the role (a block) — as the old markup
    expect(manager.querySelector(".org-who")!.textContent)
      .toBe("Branch manager ×3, one per branchSales of one branchPoint of sale: demo data · CRM: no system chosen");

    const report = row("Daily report");
    expect(within(report).getByText("scheduled job")).toHaveClass("mini", "plain");
    expect(report.querySelectorAll(".mini")).toHaveLength(1);                 // one copy: no "×1"
    expect(report.querySelector(".org-needs")).toHaveTextContent("Point of sale: real data");
    expect(report.querySelector(".org-cost")!.textContent).toBe("≈ <$1/mo");

    const upsell = row("Upsell helper");
    expect(upsell).not.toHaveClass("on");
    expect(box("Upsell helper")).not.toBeChecked();
    expect(upsell.querySelector(".org-cost")!.textContent).toBe("");

    const recruiter = row("Recruiter");                   // on, in a department that is off: checked, not running
    expect(box("Recruiter")).toBeChecked();
    expect(recruiter).not.toHaveClass("on");
    expect(recruiter.querySelector(".org-cost")!.textContent).toBe("");

    const cashier = row("Cashier");
    expect(within(cashier).getByText("not in license")).toHaveClass("mini", "err");
    expect(cashier.querySelector(".org-who")!.textContent).toBe("Cashier not in license");
    expect(cashier.querySelector(".org-cost")!.textContent).toBe("≈ $8/mo");
  });

  it("copies per category, and a system that is switched off", async () => {
    const page = orgPage();
    page.departments[1].agents[0] = { ...page.departments[1].agents[0], per: "category", copies: 4,
      needs: [{ id: "stock", name: "Stock", mode: "off" }, { id: "hr", name: "Staff", mode: "strange" as "none" }] };
    await openPage({ [GET]: { body: page } });
    const manager = row("Branch manager");
    expect(within(manager).getByText("×4, one per category")).toHaveClass("mini", "plain");
    expect(manager.querySelector(".org-needs")).toHaveTextContent("Stock: off · Staff: no system chosen");
  });

  it("the staff lists closed at first; an opened one stays open when the page is read again", async () => {
    await openPage();
    const details = staffList("sales");
    expect(details.open).toBe(false);
    expect(details.querySelector("summary")).toHaveTextContent("AI staff (3)");
    expect(details.querySelector("summary svg.i.sm")).not.toBeNull();
    await userEvent.click(within(details).getByText("AI staff (3)"));
    await waitFor(() => expect(details.open).toBe(true));
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    await screen.findByText("Savdo");
    expect(staffList("sales").open).toBe(true);
    expect(staffList("hr").open).toBe(false);
    await userEvent.click(within(card("sales")).getByText("AI xodimlar (3)"));
    await waitFor(() => expect(staffList("sales").open).toBe(false));
  });

  it("which staff lists are open is kept by the page, not by the cards (a card drawn again opens as it was)", async () => {
    let answers = 0;
    await openPage({
      [GET]: (call: Call) => {
        answers += 1;
        const page = byLang(call).body;
        return { body: answers === 2 ? { ...page, departments: page.departments.filter((d) => d.id !== "sales") } : page };
      },
    });
    await userEvent.click(within(card("sales")).getByText("AI staff (3)"));
    await waitFor(() => expect(staffList("sales").open).toBe(true));
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    await waitFor(() => expect(card("sales")).toBeNull());
    await userEvent.click(screen.getByRole("button", { name: "English" }));
    await waitFor(() => expect(card("sales")).not.toBeNull());
    expect(staffList("sales").open).toBe(true);
    expect(staffList("hr").open).toBe(false);
  });

  it.each([
    [{}, "This server checks no licenses"],
    [{ state: "missing", code: "missing", error: "no license" }, "No license installed: the company does not start"],
    [{ state: "grace", id: "l", customer: "c", contact: "", valid_until: "2026-09-30", stops_on: "2026-10-14", days_left: -8 },
      "License ended on 2026-09-30: the company stops on 2026-10-14 unless it is renewed"],
    [{ state: "ended", id: "l", customer: "c", contact: "", valid_until: "2026-09-01", stops_on: "2026-09-15", days_left: -37 },
      "License ended on 2026-09-01: the company is stopped"],
    [{ state: "invalid", code: "tampered", error: "the license was changed after it was signed" },
      "The license cannot be used: the company does not start"],
    [{ state: "suspended", valid_until: "2026-12-31" }, "License: suspended (2026-12-31)"],
  ])("the license line for %j", async (license, line) => {
    await openPage({ [GET]: { body: { ...orgPage(), license } } });
    expect(document.querySelectorAll(".org-sum .note")[1]).toHaveTextContent(line);
  });

  it("the license line in Uzbek", async () => {
    const grace = { state: "grace", id: "l", customer: "c", contact: "", valid_until: "2026-09-30", stops_on: "2026-10-14",
      days_left: -8 };
    await openPage({ [GET]: (call: Call) => ({ body: { ...byLang(call).body, license: grace } }) });
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    await screen.findByText("Savdo");
    expect(document.querySelectorAll(".org-sum .note")[1]).toHaveTextContent(
      "Litsenziya 2026-09-30 kuni tugagan: uzaytirilmasa, kompaniya 2026-10-14 kuni to‘xtaydi");
  });

  it("no running line when everything on runs, and the company that installed it when no contact is known", async () => {
    const page = orgPage();
    await openPage({ [GET]: { body: { ...page, contact: "", total: { ...page.total, running: 7, cost: 0.5 } } } });
    expect(document.querySelector(".org-sum .bad-text")).toBeNull();
    expect(screen.getByText("about <$1 a month of Claude usage")).toBeInTheDocument();
    expect(card("finance").querySelector(".hint-box")).toHaveTextContent("ask the company that installed it.");
  });

  it("one department and one that runs: said in the singular", async () => {
    const page = (call: Call) => ({ body: { ...byLang(call).body, total: { departments: 1, agents: 3, running: 1, cost: 13 } } });
    await openPage({ [GET]: page });
    expect(screen.getByText("1 department · 3 AI staff on")).toBeInTheDocument();
    expect(screen.getByText("1 of them runs: the license leaves out 2")).toHaveClass("bad-text");
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    await screen.findByText("Savdo");
    expect(screen.getByText("1 ta bo‘lim · 3 ta AI xodim yoqilgan")).toBeInTheDocument();
    expect(screen.getByText("ulardan 1 tasi ishlaydi: litsenziya 2 tasini qoldiradi")).toBeInTheDocument();
  });

  it("everything in Uzbek after a language switch, read again with ?lang=uz", async () => {
    const { calls } = await openPage();
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    await screen.findByText("Savdo");
    expect(gets(calls).map((c) => c.url)).toEqual(["/api/data/departments?lang=en", "/api/data/departments?lang=uz"]);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Bo‘limlar");
    expect(screen.getByText(/Kompaniyada qaysi bo‘limlar/)).toBeInTheDocument();
    expect(screen.getByText("4 ta bo‘lim · 7 ta AI xodim yoqilgan")).toBeInTheDocument();
    expect(screen.getByText("ulardan 5 tasi ishlaydi: litsenziya 2 tasini qoldiradi")).toBeInTheDocument();
    expect(screen.getByText(/^oyiga taxminan \$1\s234 Claude sarfi$/)).toBeInTheDocument();
    expect(screen.getByText(/Litsenziya 2027-01-31 gacha amal qiladi/)).toBeInTheDocument();
    expect(card("sales").querySelector(".dept-meta")).toHaveTextContent("3 ta AI xodimdan 2 tasi yoqilgan");
    expect(card("hr").querySelector(".dept-meta")).toHaveTextContent("O‘chiq · yoqilganda 2 ta AI xodim");
    expect(card("leadership").querySelector(".dept-meta")).toHaveTextContent("doim yoqilgan");
    expect(within(card("leadership")).getByText("Yoqilgan")).toBeInTheDocument();
    expect(within(card("marketing")).getByText("AI xodim yoqilmagan")).toBeInTheDocument();
    expect(within(card("hr")).getByText("O‘chirilgan")).toBeInTheDocument();
    expect(row("Filial menejeri").querySelector(".org-needs")).toHaveTextContent(
      "Kassa: demo ma’lumot · CRM: tizim tanlanmagan");
    expect(row("Kunlik hisobot").querySelector(".org-needs")).toHaveTextContent("Kassa: haqiqiy ma’lumot");
    expect(within(row("Kunlik hisobot")).getByText("jadval bo‘yicha ish")).toBeInTheDocument();
    expect(within(row("Filial menejeri")).getByText("×3, har filialga bittadan")).toBeInTheDocument();
    expect(row("Filial menejeri").querySelector(".org-cost")!.textContent).toBe("≈ $30/oy");
    expect(within(card("finance")).getByText("Litsenziyada yo‘q")).toBeInTheDocument();
    expect(within(row("Kassir")).getByText("litsenziyada yo‘q")).toBeInTheDocument();
    expect(card("finance").querySelector(".hint-box")).toHaveTextContent(
      "Litsenziyangizda yo‘q: yangi litsenziya o‘rnatilguncha o‘chiq qoladi. Qo‘shish uchun Acme Support ga murojaat qiling.");
    expect(within(card("sales")).getByText("AI xodimlar (3)")).toBeInTheDocument();
  });

  it("a director's name or title written per language, in the page's language", async () => {
    const page = (call: Call) => {
      const found = byLang(call).body;
      found.departments[0] = { ...found.departments[0],
        title: { en: "Chief of staff", uz: "Shtab boshlig‘i" } as unknown as string };
      return { body: found };
    };
    await openPage({ [GET]: page });
    expect(card("leadership").querySelector(".dept-name small")).toHaveTextContent("Zarina · Chief of staff");
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    await screen.findByText("Savdo");
    expect(card("leadership").querySelector(".dept-name small")).toHaveTextContent("Zarina · Shtab boshlig‘i");
  });

  it("a skeleton until the first answer", async () => {
    let held!: Held;
    await renderWith({}, () => {
      held = hold((url) => url.startsWith("/api/data/departments"));
    });
    await waitFor(() => expect(held.waiting()).toBe(1));
    expect(document.querySelector("#departments-page .panel .sk.l1")).not.toBeNull();
    expect(document.querySelectorAll("#departments-page .panel .sk.l3")).toHaveLength(2);
    await held.release();
    expect(await screen.findByText(/Which departments and AI staff/)).toBeInTheDocument();
    expect(document.querySelector("#departments-page .panel")).toBeNull();
  });

  it("an empty catalog: the totals and nothing else", async () => {
    const empty: OrgPage = { departments: [], license: {}, contact: "",
      total: { departments: 0, agents: 0, running: 0, cost: 0 } };
    await openPage({ [GET]: { body: empty } });
    expect(screen.getByText("0 departments · 0 AI staff on")).toBeInTheDocument();
    expect(screen.getByText("about $0 a month of Claude usage")).toBeInTheDocument();
    expect(screen.getByText("This server checks no licenses")).toBeInTheDocument();
    expect(document.querySelector(".dept-grid")!.children).toHaveLength(0);
    expect(bar()).toBeNull();
  });
});

/* ------------------------------------------------------------------ failures and who may see it */

describe("the Departments view when", () => {
  it("the server fails: the banner on this view only, the skeleton stays", async () => {
    await renderMonitor("#departments", { [GET]: { status: 503, body: { error: "no company set up here yet", code: "no_company" } } });
    const banner = await screen.findByRole("alert");
    expect(banner).toHaveTextContent("The monitor can’t read the company’s data right now");
    expect(banner).toHaveTextContent("no company set up here yet");
    expect(document.querySelector("#departments-page .panel")).not.toBeNull();
    go("#live");
    expect(screen.queryByText("no company set up here yet")).toBeNull();
  });

  it("the answer comes after a failure: the banner goes", async () => {
    let fail = true;
    await renderMonitor("#departments", {
      [GET]: (call: Call) => (fail ? { status: 500, body: { error: "the server could not answer" } } : byLang(call)),
    });
    expect(await screen.findByText("the server could not answer")).toBeInTheDocument();
    fail = false;
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    await screen.findByText("Savdo");
    expect(screen.queryByText("the server could not answer")).toBeNull();
  });

  it("the network is down: the banner says the server did not answer", async () => {
    await renderWith({}, () => cutOff((url) => url.startsWith("/api/data/departments")));
    const banner = await screen.findByRole("alert");
    expect(banner).toHaveTextContent("The monitor can’t read the company’s data right now");
    expect(banner).toHaveTextContent("The server did not answer. Check the connection, then try again.");
    expect(document.querySelector("#departments-page .panel")).not.toBeNull();
  });

  it("a later reading fails: the page shown stays, with the banner, until a reading succeeds", async () => {
    let fail = false;
    const { calls } = await openPage({
      [GET]: (call: Call) => (fail ? { status: 503, body: { error: "the database is not answering", code: "x" } } : byLang(call)),
    });
    fail = true;
    go("#people");
    go("#departments");
    expect(await screen.findByText("the database is not answering")).toBeInTheDocument();
    expect(card("sales")).not.toBeNull();
    expect(screen.getByText("4 departments · 7 AI staff on")).toBeInTheDocument();
    fail = false;
    go("#people");
    go("#departments");
    await waitFor(() => expect(screen.queryByText("the database is not answering")).toBeNull());
    expect(gets(calls)).toHaveLength(3);
  });

  it("a 200 that is not the server's answer (a proxy's page): the banner, the skeleton stays, the monitor works", async () => {
    await renderWith({}, () => proxyPage((url) => url.startsWith("/api/data/departments")));
    const banner = await screen.findByRole("alert");
    expect(banner).toHaveTextContent("The monitor can’t read the company’s data right now");
    expect(banner).toHaveTextContent("The server’s answer could not be read. Try again in a moment.");
    expect(document.querySelector("#departments-page .panel .sk.l1")).not.toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    expect(await screen.findByText("Server javobini o‘qib bo‘lmadi. Birozdan keyin qayta urinib ko‘ring.")).toBeInTheDocument();
    go("#live");
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Savol-javoblar");
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it.each([
    ["an empty object", {}],
    ["a list", []],
    ["no departments", { ...orgPage(), departments: undefined }],
    ["no totals", { ...orgPage(), total: null }],
    ["a department without its staff", { ...orgPage(), departments: [{ ...orgPage().departments[1], agents: undefined }] }],
    ["a department named by an object", { ...orgPage(), departments: [{ ...orgPage().departments[1], name: { en: "Sales" } }] }],
    ["an agent without an id", { ...orgPage(), departments: [{ ...orgPage().departments[1], agents: [{ name: "x" }] }] }],
    ["an agent's systems not a list", { ...orgPage(), departments: [{ ...orgPage().departments[1],
      agents: [{ ...orgPage().departments[1].agents[0], needs: { pos: "real" } }] }] }],
  ])("a later reading answers %s: the page shown stays, with the banner, until a good one", async (_what, body) => {
    let bad = false;
    const { calls } = await openPage({ [GET]: (call: Call) => (bad ? { body } : byLang(call)) });
    await userEvent.click(box("HR"));
    bad = true;
    go("#people");
    go("#departments");
    expect(await screen.findByText("The server’s answer could not be read. Try again in a moment.")).toBeInTheDocument();
    expect(screen.getByText("4 departments · 7 AI staff on")).toBeInTheDocument();
    expect(card("sales")).not.toBeNull();
    expect(box("HR")).toBeChecked();
    await userEvent.click(box("Upsell helper"));          // the page still works
    expect(within(bar()!).getByText("2 changes not applied yet")).toBeInTheDocument();
    bad = false;
    go("#people");
    go("#departments");
    await waitFor(() => expect(screen.queryByText(/could not be read/)).toBeNull());
    expect(gets(calls)).toHaveLength(3);
  });

  it("the session ended: to the sign-in page, no banner", async () => {
    const { to } = await renderMonitor("#departments", { [GET]: { status: 401, body: { error: "Sign in first.", code: "auth.required" } } });
    await waitFor(() => expect(to).toHaveBeenCalledWith("/login?next=%2F"));
    expect(screen.queryByText("Sign in first.")).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("someone may see it but not change it: every switch off-limits, never a bar", async () => {
    const reader: Me = { ...OWNER, id: 3, roles: ["auditor"], permissions: ["monitor.view", "settings.view"] };
    await openPage({}, reader);
    const boxes = screen.getAllByRole("checkbox", { hidden: true });
    expect(boxes.length).toBe(13);
    for (const b of boxes) expect(b).toBeDisabled();
    expect(bar()).toBeNull();
    expect(screen.getByText("Departments are switched on and off by your installer.")).toHaveClass("org-readonly");
  });

  it("the client's owner (everything but agents.manage, which is the installer's) reads it, in either language", async () => {
    const owner: Me = { ...OWNER, permissions: OWNER.permissions.filter((p) => p !== "agents.manage") };
    const { calls } = await openPage({}, owner);
    for (const b of screen.getAllByRole("checkbox", { hidden: true })) expect(b).toBeDisabled();
    const note = screen.getByText("Departments are switched on and off by your installer.");
    expect(note.closest("p")).toHaveClass("note", "org-readonly");
    expect(note.parentElement!.querySelector("svg.i.sm")).not.toBeNull();
    expect(document.querySelector("#departments-page .page-lead + .org-readonly")).not.toBeNull();   // under the lead
    expect(bar()).toBeNull();
    expect(posts(calls)).toHaveLength(0);
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    expect(await screen.findByText("Bo‘limlarni o‘rnatuvchingiz yoqadi va o‘chiradi.")).toHaveClass("org-readonly");
  });

  it("the installer (agents.manage) gets the switches and no such note", async () => {
    await openPage();
    expect(document.querySelector(".org-readonly")).toBeNull();
    expect(screen.getAllByRole("checkbox", { hidden: true }).some((b) => !(b as HTMLInputElement).disabled)).toBe(true);
  });

  it("someone may not see it: Live instead, and nothing asked", async () => {
    const { calls } = await renderMonitor("#departments", { [GET]: byLang }, VIEWER);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Questions and answers");
    expect(gets(calls)).toHaveLength(0);
    expect(document.querySelector('.nav a[data-view="departments"]')).toBeNull();
  });

  it("the one-time key opens it: the key goes as a header, no CSRF value, and every switch works", async () => {
    window.sessionStorage.setItem("agentco-token", "key-1");
    const { calls } = await openPage({ [APPLY]: { body: applied(hrOn(), SAVED) } }, OPERATOR);
    expect(gets(calls)[0].headers["x-agentco-token"]).toBe("key-1");
    await userEvent.click(box("HR"));
    await userEvent.click(screen.getByRole("button", { name: "Apply and restart" }));
    await screen.findByText(SAVED, { selector: ".org-note div" });
    const sent = posts(calls)[0];
    expect(sent.headers["x-agentco-token"]).toBe("key-1");
    expect(sent.headers["x-csrf-token"]).toBeUndefined();
    expect(sent.body).toEqual({ departments: { hr: true }, agents: {} });
  });

  it("nothing else reads it again: the stream and the KPIs leave it alone", async () => {
    const { calls, stream } = await openPage();
    stream().open();
    stream().send({ type: "item", item: feedCard(5) });
    stream().send({ type: "live", live: [] });
    stream().send({ type: "ok" });                            // the KPIs are read again
    await waitFor(() => expect(calls.some((c) => c.path === "/api/monitor/stats")).toBe(true));
    expect(gets(calls)).toHaveLength(1);
    expect(screen.getByText("4 departments · 7 AI staff on")).toBeInTheDocument();
  });
});

/* ------------------------------------------------------------------ switches and the changes kept */

describe("the Departments view's switches", () => {
  it("mark a department's change until it is switched back", async () => {
    await openPage();
    await userEvent.click(box("HR"));
    expect(box("HR")).toBeChecked();
    expect(box("HR")).toHaveFocus();                     // the same switch, not a new one
    const hr = card("hr");
    expect(hr).toHaveClass("st-on", "changed");
    expect(within(hr).getByText("Not applied yet")).toHaveClass("src", "demo");
    expect(hr.querySelector(".dept-meta")).toHaveTextContent("1 of 2 AI staff on · about $5 a month of Claude usage");
    expect(row("Recruiter")).toHaveClass("on");
    expect(row("Recruiter")).not.toHaveClass("changed");
    expect(row("Recruiter").querySelector(".org-cost")!.textContent).toBe("≈ $5/mo");
    expect(within(bar()!).getByText("1 change not applied yet")).toBeInTheDocument();
    expect(within(bar()!).getByRole("button", { name: "Discard" })).toHaveAttribute("id", "org-discard");
    expect(within(bar()!).getByRole("button", { name: "Apply and restart" })).toHaveClass("btn", "primary");
    expect(within(bar()!).getByRole("button", { name: "Apply and restart" })).toHaveAttribute("id", "org-apply");
    expect(screen.getByText("4 departments · 7 AI staff on")).toBeInTheDocument();   // the server's totals

    await userEvent.click(box("HR"));
    expect(card("hr")).not.toHaveClass("changed");
    expect(within(card("hr")).getByText("Off")).toBeInTheDocument();
    expect(bar()).toBeNull();
  });

  it("a department off and not in the license, switched on: the license hint and chips show", async () => {
    const page = orgPage();
    page.departments[4] = { ...page.departments[4], on: false };
    await openPage({ [GET]: { body: page } });
    expect(card("finance").querySelector(".hint-box")).toBeNull();
    expect(row("Cashier").querySelector(".mini.err")).toBeNull();          // not running: no license chip
    await userEvent.click(box("Finance"));
    expect(card("finance")).toHaveClass("st-license", "changed");
    expect(card("finance").querySelector(".hint-box.bad")).not.toBeNull();
    expect(within(row("Cashier")).getByText("not in license")).toHaveClass("mini", "err");
  });

  it("an agent switched on in a department that is off switches the department on too", async () => {
    await openPage();
    await userEvent.click(box("Trainer"));
    expect(box("Trainer")).toBeChecked();
    expect(box("HR")).toBeChecked();
    expect(card("hr")).toHaveClass("changed");
    expect(row("Trainer")).toHaveClass("on", "changed");
    expect(row("Trainer").querySelector(".org-cost")!.textContent).toBe("");   // priced after Apply
    expect(within(bar()!).getByText("2 changes not applied yet")).toBeInTheDocument();

    await userEvent.click(box("Trainer"));                // back off: the department stays on
    expect(box("HR")).toBeChecked();
    expect(row("Trainer")).not.toHaveClass("changed");
    expect(within(bar()!).getByText("1 change not applied yet")).toBeInTheDocument();
  });

  it("an agent on in a department that is off switches off at the first click, the department stays off", async () => {
    await openPage();
    await userEvent.click(box("Recruiter"));
    expect(box("Recruiter")).not.toBeChecked();
    expect(box("HR")).not.toBeChecked();
    expect(row("Recruiter")).toHaveClass("changed");
    expect(card("hr")).not.toHaveClass("changed");
    expect(within(card("hr")).getByText("Not applied yet")).toBeInTheDocument();  // an agent's change marks the chip
    expect(within(bar()!).getByText("1 change not applied yet")).toBeInTheDocument();
  });

  it("a department switched off drops its agents waiting to come on (they would switch it back on)", async () => {
    const { calls } = await openPage({ [APPLY]: { body: applied(orgPage(), "Saved: the changes apply when the company starts.") } });
    await userEvent.click(box("Upsell helper"));
    expect(within(bar()!).getByText("1 change not applied yet")).toBeInTheDocument();
    await userEvent.click(box("Sales"));
    expect(box("Upsell helper")).not.toBeChecked();
    expect(row("Upsell helper")).not.toHaveClass("changed");
    expect(within(bar()!).getByText("1 change not applied yet")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Apply and restart" }));
    await waitFor(() => expect(posts(calls)).toHaveLength(1));
    expect(posts(calls)[0].body).toEqual({ departments: { sales: false }, agents: {} });
  });

  it("Discard drops every change and the note, asking nothing", async () => {
    const { calls } = await openPage({ [APPLY]: { status: 409, body: { error: "This would not fit the company: x", code: "org.plan" } } });
    await userEvent.click(box("HR"));
    await userEvent.click(box("Upsell helper"));
    await userEvent.click(screen.getByRole("button", { name: "Apply and restart" }));
    expect(await screen.findByText("This would not fit the company: x")).toBeInTheDocument();
    const before = calls.length;
    await userEvent.click(screen.getByRole("button", { name: "Discard" }));
    expect(bar()).toBeNull();
    expect(document.querySelector(".org-note")).toBeNull();
    expect(box("HR")).not.toBeChecked();
    expect(box("Upsell helper")).not.toBeChecked();
    expect(document.querySelectorAll(".changed")).toHaveLength(0);
    expect(calls.length).toBe(before);
  });

  it("the changes and the note stay while another view is open, and the page is read again on the way back", async () => {
    const { calls } = await openPage({ [APPLY]: { status: 409, body: { error: "Nothing fits.", code: "org.plan" } } });
    await userEvent.click(box("HR"));
    await userEvent.click(screen.getByRole("button", { name: "Apply and restart" }));
    await screen.findByText("Nothing fits.");
    go("#people");
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("People");
    go("#departments");
    await waitFor(() => expect(gets(calls)).toHaveLength(2));
    expect(box("HR")).toBeChecked();
    expect(card("hr")).toHaveClass("changed");
    expect(screen.getByText("Nothing fits.")).toBeInTheDocument();
    expect(within(bar()!).getByText("1 change not applied yet")).toBeInTheDocument();
  });

  it("a language switched on another view: one reading in that language on the way back, the changes and lists kept", async () => {
    const { calls } = await openPage();
    await userEvent.click(within(card("sales")).getByText("AI staff (3)"));
    await waitFor(() => expect(staffList("sales").open).toBe(true));
    await userEvent.click(box("HR"));
    go("#people");
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Odamlar");
    expect(gets(calls)).toHaveLength(1);                  // not read while another view is open
    go("#departments");
    expect(await screen.findByText("Savdo")).toBeInTheDocument();
    expect(gets(calls).map((c) => c.url)).toEqual(["/api/data/departments?lang=en", "/api/data/departments?lang=uz"]);
    expect(screen.getByText("4 ta bo‘lim · 7 ta AI xodim yoqilgan")).toBeInTheDocument();
    expect(box("Kadrlar")).toBeChecked();
    expect(card("hr")).toHaveClass("changed");
    expect(within(bar()!).getByText("1 ta o‘zgarish hali qo‘llanmagan")).toBeInTheDocument();
    expect(staffList("sales").open).toBe(true);
    expect(staffList("hr").open).toBe(false);
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(gets(calls)).toHaveLength(2);                  // and only once
  });

  it("the changes stay across a language switch", async () => {
    await openPage();
    await userEvent.click(box("HR"));
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    await screen.findByText("Savdo");
    expect(box("Kadrlar")).toBeChecked();
    expect(within(card("hr")).getByText("Hali qo‘llanmagan")).toBeInTheDocument();
    expect(within(bar()!).getByText("1 ta o‘zgarish hali qo‘llanmagan")).toBeInTheDocument();
    expect(within(bar()!).getByRole("button", { name: "Qo‘llash va qayta ishga tushirish" })).toBeInTheDocument();
    expect(within(bar()!).getByRole("button", { name: "Bekor qilish" })).toBeInTheDocument();
    await userEvent.click(box("Ishga oluvchi"));
    expect(within(bar()!).getByText("2 ta o‘zgarish hali qo‘llanmagan")).toBeInTheDocument();
  });

  it("a switch made while a note shows takes the note away", async () => {
    await openPage({ [APPLY]: { status: 409, body: { error: "Nothing fits.", code: "org.plan" } } });
    await userEvent.click(box("HR"));
    await userEvent.click(screen.getByRole("button", { name: "Apply and restart" }));
    await screen.findByText("Nothing fits.");
    await userEvent.click(box("Upsell helper"));
    expect(screen.queryByText("Nothing fits.")).toBeNull();
  });
});

/* ------------------------------------------------------------------ Apply */

describe("Apply and restart", () => {
  it("sends the changes with the CSRF value, waits, then shows the new page, the note and the toast", async () => {
    const { calls } = await openPage({ [APPLY]: { body: applied(hrOn(), SAVED) } });
    const held = hold((url) => url.startsWith("/api/data/departments/apply"));
    await userEvent.click(box("Upsell helper"));
    await userEvent.click(box("HR"));
    await userEvent.click(box("Recruiter"));
    await userEvent.click(screen.getByRole("button", { name: "Apply and restart" }));

    const sent = posts(calls)[0];
    expect(sent.url).toBe("/api/data/departments/apply?lang=en");
    expect(sent.headers["x-csrf-token"]).toBe("csrf-1");
    expect(sent.headers["content-type"]).toBe("application/json");
    expect(sent.body).toEqual({ departments: { hr: true }, agents: { "sales.upsell": true, "hr.recruiter": false } });
    expect(Object.keys((sent.body as { agents: object }).agents)).toEqual(["sales.upsell", "hr.recruiter"]);

    const button = screen.getByRole("button", { name: "Applying…" });
    expect(button).toBeDisabled();
    expect(screen.getByRole("button", { name: "Discard" })).toBeEnabled();
    expect(box("Sales")).toBeEnabled();
    await userEvent.click(button);
    expect(posts(calls)).toHaveLength(1);

    await held.release();
    const note = await screen.findByText(SAVED, { selector: ".org-note div" });
    expect(note.parentElement).toHaveClass("banner", "ok", "org-note");
    expect(note.parentElement).not.toHaveAttribute("role");
    expect(note.parentElement!.querySelector("svg.i:not(.sm):not(.lg)")).not.toBeNull();
    expect(screen.getByRole("status")).toHaveTextContent(SAVED);
    expect(screen.getByText("5 departments · 8 AI staff on")).toBeInTheDocument();
    expect(box("HR")).toBeChecked();
    expect(card("hr")).not.toHaveClass("changed");
    expect(bar()).toBeNull();
    expect(gets(calls)).toHaveLength(1);                  // the answer carries the page
  });

  it("two clicks before the page is drawn again send one request", async () => {
    const { calls } = await openPage({ [APPLY]: { body: applied(hrOn(), SAVED) } });
    await userEvent.click(box("HR"));
    const button = screen.getByRole("button", { name: "Apply and restart" });
    await act(async () => {
      button.click();
      button.click();
    });
    await screen.findByText(SAVED, { selector: ".org-note div" });
    expect(posts(calls)).toHaveLength(1);
  });

  it("a red note when something stays off for the license, though it was saved", async () => {
    const message = `${SAVED} Not in your license, so off until a new one is installed: Finance. To add them, ask Acme Support.`;
    await openPage({ [APPLY]: { body: applied(hrOn(), message, ["Finance"]) } });
    await userEvent.click(box("HR"));
    await userEvent.click(screen.getByRole("button", { name: "Apply and restart" }));
    const note = await screen.findByRole("alert");
    expect(note).toHaveClass("banner", "bad", "org-note");
    expect(note).toHaveTextContent(message);
    expect(screen.getByRole("status")).toHaveTextContent(message);
    expect(bar()).toBeNull();
  });

  it("a refusal: a red note with the server's sentence, the changes kept, no toast", async () => {
    const { calls } = await openPage({
      [APPLY]: { status: 409, body: { error: "This would not fit the company: bot main's entry agent is off", code: "org.plan" } },
    });
    await userEvent.click(box("HR"));
    await userEvent.click(screen.getByRole("button", { name: "Apply and restart" }));
    const note = await screen.findByRole("alert");
    expect(note).toHaveClass("banner", "bad", "org-note");
    expect(note).toHaveTextContent("This would not fit the company: bot main's entry agent is off");
    expect(screen.getByRole("status")).toHaveTextContent("");
    expect(box("HR")).toBeChecked();
    expect(card("hr")).toHaveClass("changed");
    expect(within(bar()!).getByRole("button", { name: "Apply and restart" })).toBeEnabled();
    expect(posts(calls)[0].url).toBe("/api/data/departments/apply?lang=en");
  });

  it("a red note is brought into view: it shows at the top, the button is at the bottom", async () => {
    const scrolled: Array<{ el: Element; how: unknown }> = [];
    Element.prototype.scrollIntoView = function scrollIntoView(this: Element, how?: boolean | ScrollIntoViewOptions) {
      scrolled.push({ el: this, how });
    };
    try {
      let tries = 0;
      await openPage({
        [APPLY]: () => (++tries === 1 ? { body: applied(hrOn(), SAVED) }
          : { status: 409, body: { error: "Nothing fits.", code: "org.plan" } }),
      });
      await userEvent.click(box("HR"));
      await userEvent.click(screen.getByRole("button", { name: "Apply and restart" }));
      await screen.findByText(SAVED, { selector: ".org-note div" });
      expect(scrolled).toHaveLength(0);                     // a plain success: the toast says it, near the button
      await userEvent.click(box("Upsell helper"));
      await userEvent.click(screen.getByRole("button", { name: "Apply and restart" }));
      const note = await screen.findByRole("alert");
      expect(scrolled).toEqual([{ el: note, how: { block: "nearest" } }]);
    } finally {
      Reflect.deleteProperty(Element.prototype, "scrollIntoView");
    }
  });

  it("refusals in Uzbek: the request asks for ?lang=uz", async () => {
    const { calls } = await openPage({ [APPLY]: { status: 409, body: { error: "Rahbariyat doim yoqilgan.", code: "org.locked" } } });
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    await screen.findByText("Savdo");
    await userEvent.click(box("Kadrlar"));
    const held = hold((url) => url.startsWith("/api/data/departments/apply"));
    await userEvent.click(screen.getByRole("button", { name: "Qo‘llash va qayta ishga tushirish" }));
    expect(screen.getByRole("button", { name: "Qo‘llanmoqda…" })).toBeDisabled();
    await held.release();
    expect(await screen.findByText("Rahbariyat doim yoqilgan.")).toBeInTheDocument();
    expect(posts(calls)[0].url).toBe("/api/data/departments/apply?lang=uz");
  });

  it("no answer from the server: a red note saying so", async () => {
    await openPage();
    await userEvent.click(box("HR"));
    cutOff(() => true);
    await userEvent.click(screen.getByRole("button", { name: "Apply and restart" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The server did not answer. Check the connection, then try again.");
    expect(box("HR")).toBeChecked();
  });

  it.each([
    ["a proxy's page", undefined],
    ["an answer without the page", { message: SAVED, restarted: true, changed: [{ id: "hr", on: true }], license_off: [] }],
    ["a page without its departments", { ...applied(hrOn(), SAVED), page: { total: hrOn().total } }],
    ["no sentence", { ...applied(hrOn(), SAVED), message: undefined }],
  ])("a 200 that is not the server's answer (%s): a red note, the changes kept, the page read again", async (_what, body) => {
    const { calls } = await openPage(body ? { [APPLY]: { body } } : {});
    if (!body) proxyPage((url) => url.startsWith("/api/data/departments/apply"));
    await userEvent.click(box("HR"));
    await userEvent.click(box("Upsell helper"));
    await userEvent.click(screen.getByRole("button", { name: "Apply and restart" }));
    const note = await screen.findByRole("alert");
    expect(note).toHaveClass("banner", "bad", "org-note");
    expect(note).toHaveTextContent("The server’s answer could not be read, so it is not known whether the changes were made.");
    expect(posts(calls)).toHaveLength(1);
    await waitFor(() => expect(gets(calls)).toHaveLength(2));   // what the company has now
    expect(screen.getByRole("status")).toHaveTextContent("");   // no toast
    expect(screen.getByText("4 departments · 7 AI staff on")).toBeInTheDocument();
    expect(box("HR")).toBeChecked();
    expect(box("Upsell helper")).toBeChecked();
    expect(card("hr")).toHaveClass("changed");
    expect(within(bar()!).getByText("2 changes not applied yet")).toBeInTheDocument();
    expect(within(bar()!).getByRole("button", { name: "Apply and restart" })).toBeEnabled();
    expect(screen.getByText(/could not be read, so it is not known/)).toBeInTheDocument();   // the reading keeps the note
  });

  it("a 200 that is not the server's answer, in Uzbek", async () => {
    await openPage({ [APPLY]: { body: {} } });
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    await screen.findByText("Savdo");
    await userEvent.click(box("Kadrlar"));
    await userEvent.click(screen.getByRole("button", { name: "Qo‘llash va qayta ishga tushirish" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Server javobini o‘qib bo‘lmadi, shuning uchun o‘zgarishlar qo‘llangani yoki qo‘llanmagani noma’lum.");
  });

  it("the session ended: to the sign-in page, the changes kept", async () => {
    const { to } = await openPage({ [APPLY]: { status: 401, body: { error: "Sign in first.", code: "auth.required" } } });
    await userEvent.click(box("HR"));
    await userEvent.click(screen.getByRole("button", { name: "Apply and restart" }));
    await waitFor(() => expect(to).toHaveBeenCalledWith("/login?next=%2F"));
    expect(box("HR")).toBeChecked();
  });

  it("a switch made while the request runs stays a change afterwards", async () => {
    const { calls } = await openPage({ [APPLY]: { body: applied(hrOn(), SAVED) } });
    const held = hold((url) => url.startsWith("/api/data/departments/apply"));
    await userEvent.click(box("HR"));
    await userEvent.click(screen.getByRole("button", { name: "Apply and restart" }));
    await userEvent.click(box("Upsell helper"));
    expect(within(bar()!).getByText("2 changes not applied yet")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Applying…" })).toBeDisabled();
    await held.release();
    await screen.findByText(SAVED, { selector: ".org-note div" });
    expect(box("Upsell helper")).toBeChecked();
    expect(row("Upsell helper")).toHaveClass("changed");
    expect(card("hr")).not.toHaveClass("changed");
    expect(within(bar()!).getByText("1 change not applied yet")).toBeInTheDocument();
    expect(within(bar()!).getByRole("button", { name: "Apply and restart" })).toBeEnabled();
    expect(posts(calls)[0].body).toEqual({ departments: { hr: true }, agents: {} });
  });

  it("an agent switched on while its department is being switched off: the department waits to come on again", async () => {
    const salesOff = orgPage();
    salesOff.departments = salesOff.departments.map((d) => (d.id === "sales" ? { ...d, on: false, running: false } : d));
    await openPage({ [APPLY]: { body: applied(salesOff, SAVED) } });
    const held = hold((url) => url.startsWith("/api/data/departments/apply"));
    await userEvent.click(box("Sales"));
    await userEvent.click(screen.getByRole("button", { name: "Apply and restart" }));
    await userEvent.click(box("Upsell helper"));          // on: its department comes on again, as the switch says
    expect(box("Sales")).toBeChecked();
    await held.release();
    await screen.findByText(SAVED, { selector: ".org-note div" });
    expect(box("Sales")).toBeChecked();
    expect(card("sales")).toHaveClass("changed");
    expect(row("Upsell helper")).toHaveClass("on", "changed");
    expect(within(bar()!).getByText("2 changes not applied yet")).toBeInTheDocument();
  });

  it("Discard while the request runs: the request still lands, nothing waits afterwards", async () => {
    await openPage({ [APPLY]: { body: applied(hrOn(), SAVED) } });
    const held = hold((url) => url.startsWith("/api/data/departments/apply"));
    await userEvent.click(box("HR"));
    await userEvent.click(screen.getByRole("button", { name: "Apply and restart" }));
    await userEvent.click(screen.getByRole("button", { name: "Discard" }));
    expect(bar()).toBeNull();
    await held.release();
    await screen.findByText(SAVED, { selector: ".org-note div" });
    expect(box("HR")).toBeChecked();
    expect(card("hr")).not.toHaveClass("changed");
    expect(bar()).toBeNull();
  });

  it("a successful Apply takes away the view's banner (it read the company)", async () => {
    const { calls } = await openPage({
      [GET]: (call: Call) => (call.url.includes("lang=uz") ? { status: 500, body: { error: "the server could not answer" } }
        : byLang(call)),
      [APPLY]: { body: applied(hrOn("uz"), "Saqlandi: kompaniya o'zgarishlar bilan qayta ishga tushdi.") },
    });
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    expect(await screen.findByText("the server could not answer")).toBeInTheDocument();
    await userEvent.click(box("HR"));                     // the page read in English stays
    await userEvent.click(screen.getByRole("button", { name: "Qo‘llash va qayta ishga tushirish" }));
    await screen.findByText("Savdo");
    expect(screen.queryByText("the server could not answer")).toBeNull();
    expect(posts(calls)[0].url).toBe("/api/data/departments/apply?lang=uz");
    expect(gets(calls)).toHaveLength(2);
  });
});

/* ------------------------------------------------------------------ answers out of order */

describe("the Departments view's answers", () => {
  it("an older language's answer arriving after the newer one is dropped", async () => {
    await openPage();
    const held = hold((url) => url === "/api/data/departments?lang=uz");
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    await userEvent.click(screen.getByRole("button", { name: "English" }));
    await screen.findByText("Sales");
    expect(held.waiting()).toBe(1);
    await held.release();
    expect(screen.getByText("Sales")).toBeInTheDocument();
    expect(screen.queryByText("Savdo")).toBeNull();
  });

  it("a reading overtaken by Apply does not bring back the page from before", async () => {
    let held!: Held;
    const { calls } = await renderWith({ [APPLY]: { body: applied(hrOn(), SAVED) } }, () => {
      held = hold((url) => url === "/api/data/departments?lang=en");
    });
    await waitFor(() => expect(held.waiting()).toBe(1));
    await held.release();                                  // the first page
    await screen.findByText(/Which departments and AI staff/);
    go("#people");                                         // away and back: a second reading, held
    go("#departments");
    await waitFor(() => expect(gets(calls)).toHaveLength(2));
    await userEvent.click(box("HR"));
    await userEvent.click(screen.getByRole("button", { name: "Apply and restart" }));
    await screen.findByText("5 departments · 8 AI staff on");
    await held.release();                                  // the second reading, from before the Apply
    expect(screen.getByText("5 departments · 8 AI staff on")).toBeInTheDocument();
    expect(box("HR")).toBeChecked();
    expect(gets(calls)).toHaveLength(2);
  });

  it("an Apply overtaken by a reading in another language: read once more, in that language", async () => {
    let reads = 0;
    const { calls } = await openPage({
      [GET]: (call: Call) => {
        reads += 1;
        const lang = call.url.includes("lang=uz") ? "uz" : "en";
        return { body: reads >= 3 ? hrOn(lang) : orgPage(lang) };   // the second reading: from before the change
      },
      [APPLY]: { body: applied(hrOn(), SAVED) },
    });
    const held = hold((url) => url.startsWith("/api/data/departments/apply"));
    await userEvent.click(box("HR"));
    await userEvent.click(screen.getByRole("button", { name: "Apply and restart" }));
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    await screen.findByText("Savdo");
    expect(box("Kadrlar")).toBeChecked();                  // still waiting for Apply
    await held.release();
    await waitFor(() => expect(gets(calls).map((c) => c.url)).toEqual([
      "/api/data/departments?lang=en", "/api/data/departments?lang=uz", "/api/data/departments?lang=uz"]));
    expect(await screen.findByText("5 ta bo‘lim · 8 ta AI xodim yoqilgan")).toBeInTheDocument();
    expect(box("Kadrlar")).toBeChecked();
    expect(card("hr")).not.toHaveClass("changed");
    expect(bar()).toBeNull();
    expect(screen.getByText(SAVED, { selector: ".org-note div" })).toBeInTheDocument();   // in the language it was asked
  });
});
