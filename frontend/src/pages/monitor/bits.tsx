/* Small parts every view uses, as the old page drew them (monitor.js agentAvatar, personAvatar, frontChip, timeTag,
   the ticking clocks, the loading panel). Colours, widths and depths go in as custom properties through React's
   style (set through the DOM, which the CSP allows), never as a style attribute in HTML. */
import { useEffect, useState, type CSSProperties } from "react";
import { Icon } from "../../components/Icon";
import { ApiError } from "../../lib/api";
import { fill } from "../../lib/i18n";
import { useMonitor } from "./context";
import { APP_COLOUR, hue, initials } from "./format";
import type { MonitorKey } from "./texts";
import type { Chat, Person } from "./types";

/** Custom properties for an element: --c (a colour), --w (a percentage, unitless), --d (a depth). An empty or
 *  missing value is left out, so the CSS fallback applies. */
export function vars(v: { c?: string | null; w?: number | string | null; d?: number | null }): CSSProperties {
  const out: Record<string, string> = {};
  if (v.c) out["--c"] = v.c;
  if (v.w !== undefined && v.w !== null && v.w !== "") out["--w"] = String(v.w);
  if (v.d !== undefined && v.d !== null) out["--d"] = String(v.d);
  return out as CSSProperties;
}

/** What a failure says to a person: the server's sentence, or the browser's. */
export function errorText(err: unknown): string {
  if (err instanceof ApiError || err instanceof Error) return err.message;
  return String(err ?? "");
}

/** Re-render every `ms` (the clocks and "5 min ago"). */
export function useTick(ms: number): void {
  const [, setTick] = useState(0);
  useEffect(() => {
    const timer = window.setInterval(() => setTick((n) => n + 1), ms);
    return () => window.clearInterval(timer);
  }, [ms]);
}

/** A person's avatar: their initials on their colour; an app's is the API sign on teal, rounded square. */
export function PersonAvatar({ person, size = "" }: { person: Pick<Person, "name"> & { kind?: Person["kind"] }; size?: "" | "sm" | "lg" }) {
  const app = person.kind === "app";
  return (
    <span className={["av", size, app && "app"].filter(Boolean).join(" ")} style={vars({ c: app ? APP_COLOUR : hue(person.name) })}>
      {app ? <Icon name="api" /> : initials(person.name)}
    </span>
  );
}

/** An agent's avatar: initials on its department's colour, its name and job on hover. */
export function AgentAvatar({ id }: { id: string }) {
  const { f } = useMonitor();
  const name = f.agentName(id);
  return (
    <span className="av agent sm" style={vars({ c: f.deptColor(id) })} title={`${name} · ${f.agentSub(id)}`}>
      {initials(name)}
    </span>
  );
}

/** The bot or app a question came through (a group chat adds its title); clickable: shows only that bot's questions. */
export function FrontChip({ id, chat, clickable }: { id: string; chat?: Chat | null; clickable?: boolean }) {
  const { f, filter } = useMonitor();
  const front = f.frontOf(id);
  const group = chat && chat.kind === "group" && chat.title ? ` · ${chat.title}` : "";
  const inner = (
    <>
      <Icon name={front.type === "api" ? "api" : "telegram"} className="i sm" />
      <span>{front.label + group}</span>
    </>
  );
  if (!clickable) return <span className="via">{inner}</span>;
  return (
    <button type="button" className="via" onClick={(e) => { e.stopPropagation(); filter("front", id); }}>{inner}</button>
  );
}

/** "5 min ago", kept up to date (every 30 s). */
export function Ago({ iso }: { iso: string }) {
  const { f } = useMonitor();
  useTick(30000);
  return <>{f.ago(iso)}</>;
}

/** A moment: "5 min ago" (rel) or "14:05", the full date on hover. */
export function TimeTag({ iso, rel }: { iso: string; rel?: boolean }) {
  const { f } = useMonitor();
  return <time dateTime={iso} title={f.full(iso)}>{rel ? <Ago iso={iso} /> : f.hhmm(iso)}</time>;
}

/** Time since a moment, as a running clock ("1:07"), every second; `tpl` puts it in a text ("Answering · {s}"). */
export function Since({ iso, tpl }: { iso: string; tpl?: MonitorKey }) {
  const { t, f, now } = useMonitor();
  useTick(1000);
  const s = f.clock((now() - Date.parse(iso)) / 1000);
  return <>{tpl ? fill(t[tpl] as string, { s }) : s}</>;
}

/** A view's first paint while its data comes. */
export function LoadingPanel() {
  return (
    <div className="panel">
      <div className="sk l1" />
      <div className="sk l3" />
      <div className="sk l3" />
    </div>
  );
}
