/* The Live view's filters (monitor.js renderTabs, renderActive): the status tabs with their counts (the KPIs' range,
   a department's or an agent's own on its page; "Answering" counts the questions being answered now, from the stream)
   and a pill for every other filter set — a person, a bot or app, a department, an agent, the search — each with its
   × to take it off. */
import { Icon } from "../../../components/Icon";
import { useMonitor } from "../context";
import { inScope, useOrgNumbers, ZERO } from "../org";
import type { FilterKey } from "../route";

/** `ready`: the frame has shown Live (its route is applied, in the company's language). Until then the boxes stay empty,
 *  as the old page's did until it had the company: no tabs in the wrong language, or with the wrong one on. */
export function Filters({ ready }: { ready: boolean }) {
  return (
    <div className="filters">
      {ready ? <Tabs /> : <div className="tabs" id="tabs" role="tablist" />}
      {ready ? <ActiveFilters /> : <div className="active-filters" id="active" />}
    </div>
  );
}

function Tabs() {
  const { t, f, meta, stats, live, route, filter } = useMonitor();
  const org = useOrgNumbers();
  const { status, dept, agent } = route.filters;
  const scoped = Boolean(dept || agent);                  // a department's or an agent's page: its own counts
  const counts = !scoped ? stats : !stats || !org.known ? null
    : (agent ? org.agents.get(agent) : org.depts.get(dept)) ?? ZERO;
  const answering = scoped ? [...live.values()].filter((l) => inScope(meta, route.filters, l.agent)).length : live.size;
  const tabs: [string, string, number | undefined, boolean][] = [
    ["", t.all, undefined, false],
    ["answering", t.answering, answering, false],
    ["answered", t.answered, undefined, false],
    ["flagged", t.flagged, counts?.flagged, true],
    ["refused", t.refused, counts?.refused, false],
    ["failed", t.failed, counts?.failed, false],
  ];
  return (
    <div className="tabs" id="tabs" role="tablist">
      {tabs.map(([value, label, n, hot]) => (
        <button key={value || "all"} type="button" role="tab" className={status === value ? "tab on" : "tab"}
                data-filter="status" data-value={value} aria-selected={status === value}
                onClick={() => filter("status", value)}>
          {label}
          {n ? <span className={hot ? "n hot" : "n"}>{f.num(n)}</span> : null}
        </button>
      ))}
    </div>
  );
}

function ActiveFilters() {
  const { t, f, me, route, clearFilter } = useMonitor();
  const set = route.filters;
  const pills: [FilterKey, string][] = [];
  if (set.person) pills.push(["person", `${t.person}: ${set.personName || `#${set.person}`}`]);
  if (set.front) pills.push(["front", `${t.channel}: ${f.frontOf(set.front).label}`]);
  if (set.dept && !me?.departments) pills.push(["dept", `${t.department}: ${f.deptById(set.dept).name || set.dept}`]);   // theirs: no way out
  if (set.agent) pills.push(["agent", `${t.agent}: ${f.agentName(set.agent)}`]);
  if (set.q) pills.push(["q", `“${set.q}”`]);
  return (
    <div className="active-filters" id="active">
      {pills.map(([key, label]) => (
        <span className="pill" key={key}>
          {label}
          <button type="button" className="x" data-clear={key} aria-label={`${t.close} · ${label}`}
                  onClick={() => clearFilter(key)}>
            <Icon name="close" className="i sm" />
          </button>
        </span>
      ))}
    </div>
  );
}
