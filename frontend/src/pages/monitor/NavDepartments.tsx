/* The sidebar's departments (Nav.tsx), in two places.
   - Departments (NavDepartments): every department of the company in its order (leadership first), with its colour
     and its questions in the range. A department with pages of its own (its panels: panels.ts, a sales dashboard, HR's
     tools) is one button, name and arrow together, that only unfolds them under it (never its conversations page); the
     page shown is highlighted and its department unfolded. A department without pages opens its conversations
     (#live?dept=…). Someone who may not read the conversations sees only the departments with panels they may
     open, and their names only unfold them.
   - AI staff (NavAgents): one group, closed until opened (it opens by itself on an agent's page), with the company's
     structure: each department unfolds its AI staff, each a link to their own page (#live?agent=…).
   What is unfolded is remembered by this browser (quietly: a blocked store remembers nothing and the menu still works). */
import { useId, useState } from "react";
import { Icon } from "../../components/Icon";
import { fill } from "../../lib/i18n";
import { recall, remember } from "../../lib/storage";
import { vars } from "./bits";
import { useMonitor } from "./context";
import { agentHref, agentLabel, agentsOf, deptColour, deptHref, deptOfAgent, useOrgNumbers, type OrgNumbers } from "./org";
import { DEPARTMENT_PANELS } from "./panels";
import { GATES, VIEW_ICONS, viewName, type View } from "./route";
import type { MetaDepartment, Permission } from "./types";

/** The departments whose AI staff this browser keeps unfolded (AI staff group): a JSON list of their ids. */
export const UNFOLDED_KEY = "agentco-nav-departments";
/** The departments whose panels this browser keeps unfolded (Departments): a JSON list of their ids. */
export const PANELS_KEY = "agentco-nav-panels";
/** This browser's choice for the AI staff group: "open" or "closed" (closed until it chooses). */
export const AI_KEY = "agentco-nav-ai";

function kept(key: string): Set<string> {
  try {
    const found: unknown = JSON.parse(recall(key) || "[]");
    return new Set(Array.isArray(found) ? found.filter((x): x is string => typeof x === "string") : []);
  } catch {
    return new Set();
  }
}

/** Which ids are unfolded: what this browser kept, plus `current` (unfolded by itself, never kept). */
function useUnfolded(key: string, current: string): [Set<string>, (id: string, open: boolean) => void] {
  const [unfolded, setUnfolded] = useState(() => kept(key));
  const [seen, setSeen] = useState("");
  if (seen !== current) {                                   // the page shown is in one of them: it unfolds
    setSeen(current);
    if (current && !unfolded.has(current)) setUnfolded(new Set(unfolded).add(current));
  }
  const choose = (id: string, open: boolean) => {          // a click: shown, and kept for this browser
    const next = new Set(unfolded);
    const keep = kept(key);
    for (const set of [next, keep]) {
      if (open) set.add(id);
      else set.delete(id);
    }
    setUnfolded(next);
    remember(key, JSON.stringify([...keep]));
  };
  return [unfolded, choose];
}

/** A department's panels this person may open, in their order. */
export function panelsOf(deptId: string, can: (p: Permission) => boolean): View[] {
  return (DEPARTMENT_PANELS[deptId] ?? []).filter((v) => !GATES[v] || can(GATES[v]!));
}

/* ------------------------------------------------------------------ Departments: each with its own pages */
/** `flat`: an account limited to some departments — their pages are its whole menu, under no heading: each
 *  department's own page (its AI staff and their questions), then its panels, always shown. */
export function NavDepartments({ flat = false }: { flat?: boolean }) {
  const { t, meta, route, can } = useMonitor();
  const numbers = useOrgNumbers();
  const conversations = can("monitor.view");
  const all = (meta?.departments ?? []).filter((d) => !meta?.menu || meta.menu.includes(d.id));
  const departments = conversations ? all : all.filter((d) => panelsOf(d.id, can).length > 0);
  const { dept, agent } = route.filters;
  const owner = all.find((d) => panelsOf(d.id, can).includes(route.view))?.id
    ?? (route.view === "live" && !agent ? dept : "");
  const [unfolded, choose] = useUnfolded(PANELS_KEY, owner);
  if (!departments.length) return null;
  const list = departments.map((d) => (
    <Department key={d.id} dept={d} open={flat || unfolded.has(d.id)} numbers={numbers} link={conversations} flat={flat}
                onOpen={() => choose(d.id, true)} onToggle={() => choose(d.id, !unfolded.has(d.id))} />
  ));
  if (flat) return <div className="nav-group nav-depts nav-flat" id="nav-panel">{list}</div>;
  return (
    <>
      <div className="nav-label" id="nav-departments-label">{t.departments}</div>
      <div className="nav-group nav-depts" role="group" aria-labelledby="nav-departments-label">{list}</div>
    </>
  );
}

function Department({ dept, open, numbers, link, flat, onOpen, onToggle }: {
  dept: MetaDepartment; open: boolean; numbers: OrgNumbers; link: boolean; flat: boolean; onOpen: () => void;
  onToggle: () => void;
}) {
  const { t, f, route, can } = useMonitor();
  const box = useId();
  const { dept: shownDept, agent: shownAgent } = route.filters;
  const on = route.view === "live" && !shownAgent && shownDept === dept.id;
  const panels = panelsOf(dept.id, can);
  const n = numbers.depts.get(dept.id)?.questions;
  const face = (
    <>
      <span className="dept-dot" style={vars({ c: deptColour(dept) })} aria-hidden="true" />
      <span className="name">{dept.name}</span>{" "}
      <span className="count">{link && n ? <>{f.num(n)}{" "}<span className="sr">{t.questionsN}</span></> : ""}</span>
    </>
  );
  const folds = panels.length > 0 && !flat;               // pages of its own: the whole row only unfolds them
  return (
    <div className={open ? "nav-dept open" : "nav-dept"} data-dept={dept.id}>
      <div className="nav-dept-row">
        {folds || !link ? (
          <button type="button" className="nav-dept-name" aria-expanded={open} aria-controls={box} onClick={onToggle}
                  title={folds ? fill(t.deptPanels, { d: dept.name }) : undefined}>
            {face}
            {folds && <Icon name="down" className="i sm chev" />}
          </button>
        ) : (
          <a href={deptHref(dept.id, route.range)} className={on ? "on" : undefined} aria-current={on ? "page" : undefined}
             onClick={onOpen}>{face}</a>
        )}
      </div>
      {panels.length > 0 && (
        <div className="nav-panels" id={box} hidden={!open}>
          {panels.map((view) => {
            const here = route.view === view;
            return (
              <a key={view} href={`#${view}`} data-view={view} className={here ? "on" : undefined}
                 aria-current={here ? "page" : undefined}>
                <Icon name={VIEW_ICONS[view]} />
                <span>{viewName(t, view)}</span>
              </a>
            );
          })}
        </div>
      )}
    </div>
  );
}

/* ------------------------------------------------------------------ AI staff: the structure, folded away */
export function NavAgents() {
  const { t, meta, route } = useMonitor();
  const numbers = useOrgNumbers();
  const { agent } = route.filters;
  const current = route.view === "live" && agent ? deptOfAgent(meta, agent) : "";
  const [unfolded, choose] = useUnfolded(UNFOLDED_KEY, current);
  const [open, setOpen] = useState(() => recall(AI_KEY) === "open");
  const [seenAgent, setSeenAgent] = useState("");
  if (seenAgent !== current) {                              // an agent's page shown (a link, Back, the address): open
    setSeenAgent(current);
    if (current && !open) setOpen(true);
  }
  const departments = (meta?.departments ?? []).filter((d) => agentsOf(meta, d.id).length > 0);
  if (!departments.length) return null;
  const toggle = () => {
    setOpen(!open);
    remember(AI_KEY, open ? "closed" : "open");
  };
  return (
    <div className="nav-fold nav-ai">
      <button type="button" className="nav-head" id="nav-ai-btn" aria-expanded={open} aria-controls="nav-ai" onClick={toggle}>
        <Icon name="org" />
        <span className="txt">{t.aiStaff}</span>
        <Icon name="down" className="i sm chev" />
      </button>
      <div className="nav-group nav-sub nav-depts" id="nav-ai" hidden={!open}>
        {departments.map((d) => (
          <Staff key={d.id} dept={d} open={unfolded.has(d.id)} numbers={numbers}
                 onToggle={() => choose(d.id, !unfolded.has(d.id))} />
        ))}
      </div>
    </div>
  );
}

function Staff({ dept, open, numbers, onToggle }: { dept: MetaDepartment; open: boolean; numbers: OrgNumbers; onToggle: () => void }) {
  const { t, f, meta, route } = useMonitor();
  const box = useId();
  const shownAgent = route.view === "live" ? route.filters.agent : "";
  const count = (n: number | undefined) => (
    <span className="count">
      {n ? <>{f.num(n)}{" "}<span className="sr">{t.questionsN}</span></> : ""}
    </span>
  );
  return (
    <div className={open ? "nav-dept open" : "nav-dept"} data-dept={dept.id}>
      <div className="nav-dept-row">
        <button type="button" className="nav-dept-name" aria-expanded={open} aria-controls={box}
                aria-label={fill(t.deptStaff, { d: dept.name })} onClick={onToggle}>
          <span className="dept-dot" style={vars({ c: deptColour(dept) })} aria-hidden="true" />
          <span className="name">{dept.name}</span>
          <Icon name="down" className="i sm chev" />
        </button>
      </div>
      <div className="nav-agents" id={box} hidden={!open}>
        {agentsOf(meta, dept.id).map((id) => {
          const { main, sub } = agentLabel(meta, id);
          const here = shownAgent === id;
          return (
            <a key={id} href={agentHref(id, route.range)} data-agent={id} className={here ? "on" : undefined}
               aria-current={here ? "page" : undefined} title={sub ? `${main} · ${sub}` : main}>
              <span className="who"><b>{main}</b>{sub && <small>{` · ${sub}`}</small>}</span>{" "}
              {count(numbers.agents.get(id)?.questions)}
            </a>
          );
        })}
      </div>
    </div>
  );
}
