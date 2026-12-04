import { act, render } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MonitorContext, type Monitor } from "../context";
import { makeFormat } from "../format";
import { texts } from "../texts";
import { DIDOX } from "./fixtures";
import { isoTime, SystemCard } from "./SystemCard";
import type { System } from "./types";

const NINE = Date.parse("2026-10-08T09:00:00Z");          // DIDOX was checked at 13:55 +0500 = 08:55 UTC

/** A card on its own, with the page's texts and a clock the test moves. */
function inCard(sys: System, now: () => number) {
  const t = texts.en;
  const monitor = { lang: "en", t, f: makeFormat("en", t, null, now) } as unknown as Monitor;
  return render(
    <MonitorContext.Provider value={monitor}>
      <SystemCard sys={sys} manage={false} check={undefined} busy={false} onAct={() => {}} />
    </MonitorContext.Provider>,
  );
}

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("a check's time", () => {
  it("gets the colon its offset was written without, and is left alone otherwise", () => {
    expect(isoTime("2026-10-08T12:00:00+0500")).toBe("2026-10-08T12:00:00+05:00");
    expect(isoTime("2026-10-08T12:00:00-0330")).toBe("2026-10-08T12:00:00-03:30");
    expect(isoTime("2026-10-08T12:00:00+05:00")).toBe("2026-10-08T12:00:00+05:00");
    expect(isoTime("2026-10-08T07:00:00Z")).toBe("2026-10-08T07:00:00Z");
    expect(isoTime("2026-10-08")).toBe("2026-10-08");
    expect(isoTime("")).toBe("");
    expect(Date.parse(isoTime("2026-10-08T12:00:00+0500"))).toBe(Date.parse("2026-10-08T07:00:00Z"));
  });

  it("is read in a browser that does not read an offset without its colon", () => {
    const parse = Date.parse;
    vi.spyOn(Date, "parse").mockImplementation((s: string) => (/[+-]\d{4}$/.test(s) ? NaN : parse(s)));
    const { container } = inCard(DIDOX, () => NINE);
    expect(container.querySelector(".sys-check")).toHaveTextContent(/^Checked 5 min ago: 3 of 3 questions answered$/);
  });

  it("keeps “Checked … ago” up to date, every 30 seconds", () => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
    let clock = NINE;
    const { container } = inCard(DIDOX, () => clock);
    const line = container.querySelector(".sys-check")!;
    expect(line).toHaveTextContent("Checked 5 min ago: 3 of 3 questions answered");
    clock += 2 * 60_000;
    act(() => { vi.advanceTimersByTime(29_999); });
    expect(line).toHaveTextContent("Checked 5 min ago");
    act(() => { vi.advanceTimersByTime(1); });
    expect(line).toHaveTextContent("Checked 7 min ago: 3 of 3 questions answered");
  });
});

describe("an offered system", () => {
  it("has a card of its own before anything uses it: what it would answer, its key, and Connect alone", () => {
    const openai: System = {
      ...DIDOX, id: "openai-images", name: "OpenAI (images)", state: "unused", mode: "unused", capabilities: [],
      offer: ["Creative"], agents: 2, departments: ["Marketing"], last_check: null,
      keys: [{ var: "OPENAI_API_KEY", set: false, label: "API key", where: "platform.openai.com → API keys",
               secret: true, example: "sk-proj-…", optional: false }],
      missing: ["OPENAI_API_KEY"],
    };
    const t = texts.en;
    const monitor = { lang: "en", t, f: makeFormat("en", t, null, () => NINE) } as unknown as Monitor;
    const { container } = render(
      <MonitorContext.Provider value={monitor}>
        <SystemCard sys={openai} manage check={undefined} busy={false} onAct={() => {}} />
      </MonitorContext.Provider>,
    );
    expect(container.querySelector(".sys-name small")).toHaveTextContent("Creative");
    expect(container.querySelector(".note")).toHaveTextContent(
      "Not used yet. Connect it with its key and it answers Creative from then on (2 AI staff ask that).");
    const buttons = [...container.querySelectorAll(".sys-actions button")].map((b) => b.getAttribute("data-sys"));
    expect(buttons).toEqual(["connect"]);
  });
});
