/* The company as a board: the CEO and COO on top, every department as a card of its agents. While a question is
   answered, the agents working light up (thinking, waiting for a colleague, done), a wire runs from whoever asked to
   whoever was asked, and a tool's name pops up over the agent using it. Clicking an agent picks it to ask. */
import { Fragment, useCallback, useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type RefObject } from "react";
import { agentOf, copyOf, initials, modelLabel, type Org } from "./names";
import type { Mark, Wire } from "./run";

export interface Bubble {
  key: number;
  agent: string;
  text: string;
}

interface Props {
  org: Org;
  target: string;
  marks: Record<string, Mark>;
  wires: Wire[];
  live: boolean;
  bubbles: Bubble[];
  hint: string;
  label: string;
  onPick: (id: string) => void;
}

type Nodes = Map<string, HTMLButtonElement>;

export function OrgBoard({ org, target, marks, wires, live, bubbles, hint, label, onPick }: Props) {
  const board = useRef<HTMLElement>(null);
  const nodes = useRef<Nodes>(new Map());
  const refs = useRef(new Map<string, (el: HTMLButtonElement | null) => void>());
  const seen = useRef<Record<string, Mark>>({});
  /** One ref function per agent, kept: a new one each render would detach the node until React reaches it again,
   *  after the wires were measured (they come first on the board), and the wires would find no agents. */
  const nodeRef = (id: string) => {
    let ref = refs.current.get(id);
    if (!ref) {
      ref = (el: HTMLButtonElement | null) => {
        if (el) nodes.current.set(id, el);
        else nodes.current.delete(id);
      };
      refs.current.set(id, ref);
    }
    return ref;
  };

  useEffect(() => {                            // an agent starting to think comes into view
    for (const [id, mark] of Object.entries(marks)) {
      if (mark === "thinking" && seen.current[id] !== "thinking") {
        nodes.current.get(id)?.scrollIntoView?.({ block: "nearest", inline: "nearest", behavior: "smooth" });
      }
    }
    seen.current = marks;
  }, [marks]);

  const node = (id: string, big = false) => (
    <AgentNode key={id} org={org} id={id} big={big} mark={marks[id]} involved={id in marks} target={id === target}
               bubbles={bubbles.filter((b) => b.agent === id)} onPick={onPick} nodeRef={nodeRef(id)} />
  );
  const lead = ["leadership.ceo", "leadership.coo"].filter((id) => org.agents[id]);

  return (
    <section id="board" ref={board} aria-label={label} className={live ? "live" : undefined}>
      <Wires board={board} nodes={nodes} wires={wires} />
      <div className="lead">
        {lead.map((id, i) => (
          <Fragment key={id}>
            {i > 0 && <span className="joint" />}
            {node(id, true)}
          </Fragment>
        ))}
      </div>
      <p className="hint">{hint}</p>
      <div className="depts">
        {org.departments.filter((d) => d.id !== "leadership").map((d) => (
          <section key={d.id} className={d.agents.some((id) => id in marks) ? "dept involved" : "dept"}
                   style={d.color ? ({ "--dc": d.color } as CSSProperties) : undefined}>
            <header><span>{d.name}</span><span className="n">{d.agents.length}</span></header>
            <div className="agents">{d.agents.map((id) => node(id))}</div>
          </section>
        ))}
      </div>
    </section>
  );
}

interface NodeProps {
  org: Org;
  id: string;
  big: boolean;
  mark?: Mark;
  involved: boolean;
  target: boolean;
  bubbles: Bubble[];
  onPick: (id: string) => void;
  nodeRef: (el: HTMLButtonElement | null) => void;
}

function AgentNode({ org, id, big, mark, involved, target, bubbles, onPick, nodeRef }: NodeProps) {
  const a = agentOf(org, id);
  const copy = copyOf(id);
  const title = a.persona || a.name;
  const second = a.persona ? a.name : a.role;
  const sub = second && second.toLowerCase() !== title.toLowerCase() ? second : modelLabel(a);
  const classes = ["node", `tier-${a.tier}`, big && "big", target && "target", mark, involved && "involved"];
  return (
    <button type="button" ref={nodeRef} className={classes.filter(Boolean).join(" ")} data-id={id}
            title={[a.role, a.model, a.tools.join(", ")].filter(Boolean).join("\n")} onClick={() => onPick(id)}>
      <span className="avatar">{initials(org, id)}</span>
      <span className="label">
        <b>{title}{copy ? ` · ${copy}` : ""}</b>
        <small>{sub}</small>
      </span>
      <span className="state" />
      {bubbles.map((b) => <span key={b.key} className="bubble">{b.text}</span>)}
    </button>
  );
}

/** The wires between agents, drawn over the board where their avatars are now (again when the window changes). */
function Wires({ board, nodes, wires }: { board: RefObject<HTMLElement | null>; nodes: RefObject<Nodes>; wires: Wire[] }) {
  const svg = useRef<SVGSVGElement>(null);
  const [drawing, setDrawing] = useState({ width: 0, height: 0, paths: [] as { key: string; d: string; state: string }[] });

  const draw = useCallback(() => {
    const area = board.current;
    if (!area || !svg.current) return;
    svg.current.setAttribute("width", "0");               // measure the board without the old drawing, or it never shrinks
    svg.current.setAttribute("height", "0");
    const box = area.getBoundingClientRect();
    const point = (id: string) => {
      const avatar = nodes.current?.get(id)?.querySelector(".avatar");
      if (!avatar) return null;
      const r = avatar.getBoundingClientRect();
      return { x: r.left - box.left + area.scrollLeft + r.width / 2, y: r.top - box.top + area.scrollTop + r.height / 2 };
    };
    const paths = wires.flatMap((w, i) => {
      const a = point(w.from);
      const c = point(w.to);
      if (!a || !c) return [];
      const bend = Math.max(36, Math.abs(c.y - a.y) / 2);
      return [{ key: `${i}:${w.from}>${w.to}`, state: w.state,
                d: `M${a.x},${a.y} C${a.x},${a.y + bend} ${c.x},${c.y - bend} ${c.x},${c.y}` }];
    });
    const next = { width: area.scrollWidth, height: area.scrollHeight, paths };
    svg.current.setAttribute("width", String(next.width));
    svg.current.setAttribute("height", String(next.height));
    setDrawing((now) => (JSON.stringify(now) === JSON.stringify(next) ? now : next));
  }, [board, nodes, wires]);

  useLayoutEffect(draw, [draw]);
  useEffect(() => {
    window.addEventListener("resize", draw);
    return () => window.removeEventListener("resize", draw);
  }, [draw]);

  return (
    <svg id="wires" ref={svg} width={drawing.width} height={drawing.height} aria-hidden="true">
      {drawing.paths.map((p) => <path key={p.key} className={p.state} d={p.d} />)}
    </svg>
  );
}
