/* "Working now" (monitor.js renderWorking): one button per piece of work in progress — the questions being answered
   (in the server's order), then the work without a question (a schedule, a follow-up, a test from this computer) —
   with the agent at work, what it does now and a running clock. A question's button opens it (a history entry, so
   Back closes it); background work opens nothing. Hidden while nothing is in progress. On a department's or an
   agent's page, only the work theirs is part of. */
import { fill } from "../../../lib/i18n";
import { AgentAvatar, Since } from "../bits";
import { useMonitor } from "../context";
import { inScope } from "../org";
import type { Live } from "../types";

export function Working() {
  const { t, f, meta, route, live, background, feed, openItem } = useMonitor();
  const all = [...live.values(), ...background]                // on a department's or an agent's page: its work
    .filter((l) => inScope(meta, route.filters, l.agent) || (l.steps || []).some((s) => inScope(meta, route.filters, s.agent)));
  const kinds: Record<string, string> = { schedule: t.scheduled, followup: t.followup, console: t.console };
  return (
    <div className="working" id="working" hidden={!all.length}>
      {all.map((l: Live) => {
        const item = l.message ? feed.items.get(l.message) : undefined;
        const who = item ? item.person.name : kinds[l.kind] || "";
        const d: Partial<Live["doing"]> = l.doing || {};
        const agent = d.agent || l.agent;
        const what = d.what === "tool" ? f.toolLabel("tool" in d ? d.tool : "") : fill(t.thinking, { a: "" }).trim();
        const message = l.message;
        return (
          <button type="button" className="work" key={l.run} data-open={message || undefined}
                  onClick={message ? () => openItem(message, true) : undefined}>
            <AgentAvatar id={agent} />
            <span className="who">
              <b>{(who ? `${who} → ` : "") + f.agentName(agent)}</b>
              <span>{what}</span>
            </span>
            <time><Since iso={l.started} /></time>
          </button>
        );
      })}
    </div>
  );
}
