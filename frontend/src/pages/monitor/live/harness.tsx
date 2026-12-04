/* The Live view alone, under a frame a test makes up (the context with what the view reads, its scroller around it):
   to see what the view asks of the frame (loadMore, revealPending …) in states the real frame reaches only through the
   server. The whole page in a test: test/monitor.tsx renderMonitor. */
import { render } from "@testing-library/react";
import { createRef } from "react";
import { vi } from "vitest";
import { META, OWNER } from "../../../test/monitor";
import { MonitorContext, type Monitor } from "../context";
import { EMPTY_FEED } from "../feed";
import { makeFormat } from "../format";
import { NO_FILTERS, VIEWS, type View } from "../route";
import { texts } from "../texts";
import { NOW } from "./fixtures";
import { LiveView } from "./LiveView";

/** A frame in English for the fictional company at the server's now, Live shown, nothing loaded; a test sets the rest. */
export function fakeMonitor(more: Partial<Monitor> = {}): Monitor {
  const t = texts.en;
  const now = () => NOW;
  return {
    lang: "en", t, f: makeFormat("en", t, META, now), meta: META, me: OWNER, can: () => true, now,
    route: { view: "live", filters: NO_FILTERS, range: "today", item: null },
    visits: Object.fromEntries(VIEWS.map((v) => [v, v === "live" ? 1 : 0])) as Record<View, number>,
    filter: vi.fn(), clearFilter: vi.fn(), setRange: vi.fn(), openItem: vi.fn(), closeItem: vi.fn(), step: vi.fn(),
    itemChanged: 0, server: { get: vi.fn(), post: vi.fn(), upload: vi.fn() }, toast: vi.fn(), problem: vi.fn(),
    openModal: vi.fn(), closeModal: vi.fn(), stats: null, loadStats: vi.fn(), live: new Map(), background: [],
    setNavCount: vi.fn(), feed: EMPTY_FEED, loadMore: vi.fn(), revealPending: vi.fn(), mergeCard: vi.fn(),
    scroller: createRef<HTMLDivElement>(),
    ...more,
  };
}

function Frame({ monitor, active }: { monitor: Monitor; active: boolean }) {
  return (
    <MonitorContext.Provider value={monitor}>
      <div className="scroll" id="scroll" ref={monitor.scroller}>
        <section id="view-live" data-view="live" hidden={!active}>
          <LiveView active={active} visit={monitor.visits.live} />
        </section>
      </div>
    </MonitorContext.Provider>
  );
}

/** The Live view under `monitor`; `update` gives it a changed frame (as the real one does on every change). */
export function renderLive(monitor: Monitor, active = true) {
  let current = monitor;
  const view = render(<Frame monitor={current} active={active} />);
  return {
    ...view,
    box: () => document.getElementById("scroll")!,
    update(more: Partial<Monitor>) {
      current = { ...current, ...more };
      view.rerender(<Frame monitor={current} active={active} />);
    },
  };
}
