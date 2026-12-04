import { describe, expect, it } from "vitest";
import { ago, allSet, backupLine, say, size, steps, type Company } from "./overview";
import { texts } from "./texts";

const en = texts.en;
const FRESH: Company = {
  name: "Demo Burger", id: "demo-burger", folder: "/home/agentco/client-demo-burger", running: false, described: false,
  autostart: false, licensing: true, license: { state: "missing" }, provider: "anthropic", key: false, telegram: false,
  owner: null, groups: 0, db: { ok: false }, spent: 0, budget: 20, approvals: 0, departments: 4, agents: 23,
  connectors: [], backup: { state: "none" }, people: [], teams: [], documents: [],
  web: { accounts: false, always_on: false, port: 8200, public_url: "" },
};
const RUNNING: Company = {
  ...FRESH, running: true, autostart: true, described: true, key: true, telegram: true, owner: "Otabek", groups: 2,
  license: { state: "valid", valid_until: "2027-09-30", days_left: 358 }, db: { ok: true },
  connectors: [{ capability: "pos", label: "Sales", name: "billz", mode: "real", missing: [] },
               { capability: "stock", label: "Stock", name: "moysklad", mode: "demo", missing: [] }],
  web: { accounts: true, always_on: true, port: 8200, public_url: "" },
};
const words = (company: Company, platform = "linux") =>
  steps(company, platform).map((s) => [en[s.title], s.status, say(en, s.text), s.next ? "next" : ""]);

describe("the steps that get a company running", () => {
  it("on a fresh install: the license first, each step saying what is missing", () => {
    const list = steps(FRESH, "linux");
    expect(list.find((s) => s.next)?.title).toBe("sLicense");
    expect(words(FRESH)).toEqual([
      ["License", "bad", "Missing: upload the license.json from the office", "next"],
      ["Claude API key", "bad", "Not added yet: the AI cannot answer without it", ""],
      ["Telegram bot and owner", "bad", "No bot yet", ""],
      ["What the company does", "warn", "Not described yet: the agents answer better once they know what the company does", ""],
      ["The client's systems", "info", "None needed", ""],
      ["Database", "bad", "Not created yet: “Check and start” creates it", ""],
      ["Running", "bad", "Stopped", ""],
      ["Web pages", "info", "Nobody can sign in yet: make the owner's account, and yours to come back later.", ""],
      ["Web pages on the internet", "info", "Not on the internet: through an SSH tunnel only. A domain puts them online, over HTTPS.", ""],
    ]);
    expect(allSet(list)).toBe(false);
  });

  it("all set once every step needed is done — the optional ones are reminders", () => {
    const list = steps(RUNNING, "linux");
    expect(allSet(list) && !list.some((s) => s.next)).toBe(true);
    expect(say(en, list[2].text)).toBe("Connected · owner: Otabek · 2 groups");
    expect(say(en, list[4].text)).toBe("1 on the real system · 1 on demo data");
    expect(list.find((s) => s.title === "sWeb")?.text).toEqual({ key: "webOkAlways", vars: { url: "http://127.0.0.1:8200" } });
    expect(list.find((s) => s.title === "sWebPublic")?.act).toBe("step:webpublic");      // Linux, with accounts
  });

  it("says which systems still need a key, in Uzbek too", () => {
    const keyless = { ...RUNNING, connectors: [{ ...RUNNING.connectors[0], missing: ["BILLZ_TOKEN"] }] };
    const conn = steps(keyless, "linux").find((s) => s.title === "sConn")!;
    expect(conn.status).toBe("warn");
    expect(say(texts.uz, conn.text)).toBe("1 tasi haqiqiy tizimda · 0 tasi sinov ma'lumotida · 1 tasiga hali kalit kerak");
  });

  it("warns about the subscription, a license ending, and a server that would not start it by itself", () => {
    const company = { ...RUNNING, provider: "claude-code", autostart: false,
                      license: { state: "grace", valid_until: "2026-10-01", stops_on: "2026-10-15" } };
    const list = steps(company, "linux");
    expect(list.map((s) => s.status).slice(0, 2)).toEqual(["warn", "warn"]);
    expect(say(en, list[0].text)).toBe("Ended on 2026-10-01; the company stops on 2026-10-15. Ask the office for the renewal.");
    expect(list.find((s) => s.title === "sRun")?.status).toBe("warn");
    expect(steps(company, "darwin").find((s) => s.title === "sRun")?.status).toBe("ok");     // a Mac: no such unit
    expect(steps({ ...RUNNING, licensing: false }, "linux")[0].title).toBe("sKey");          // no license step at all
  });
});

describe("small words", () => {
  it("says sizes, how long ago in the page's language, and the backups' state", () => {
    expect([size(900), size(2048), size(3 * 1048576)]).toEqual(["900 B", "2.0 KB", "3.0 MB"]);
    expect([ago(7200, "en"), ago(7200, "uz"), ago(90000, "uz"), ago(30, "en"), ago(null, "en")]).toEqual(["2 h", "2 soat", "1 kun", "0 min", "?"]);
    expect(say(en, backupLine({ state: "ok", ago: 3600, n: 7 }, "en"))).toBe("Last one 1 h ago · 7 kept");
    expect(say(en, backupLine({ state: "failed", error: "disk full" }, "en"))).toBe("The last backup failed: disk full");
    expect(say(en, backupLine(undefined, "en"))).toBe("Backups are off for this company.");
  });
});
