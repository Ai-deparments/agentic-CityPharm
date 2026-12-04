/* The parts of the detail panel's body (monitor.js earlierHtml, sourcesHtml, costHtml, approvalsHtml, techHtml, acc,
   statusLine, liveText), built as elements: everything a person, an agent or the server wrote is shown as text. */
import { useRef, type ReactNode } from "react";
import { Icon, type IconName } from "../../../components/Icon";
import { fill } from "../../../lib/i18n";
import { AgentAvatar, Since } from "../bits";
import { useMonitor } from "../context";
import { fmtDur, fmtMoney, plain } from "../format";
import type { Card, Live, Source } from "../types";
import { moreTexts } from "./moreTexts";
import type { Approval, DetailItem, EarlierMessage, ModelUse } from "./types";

/** One of the panel's accordions; its open state is the panel's (kept across refreshes of the same question). */
export function Acc({ id, title, icon, hint, tone, open, onToggle, children }: {
  id: string;
  title: string;
  icon: IconName;
  hint?: string;
  tone?: "ok" | "warn" | "";
  open: boolean;
  onToggle: (id: string, open: boolean) => void;
  children: ReactNode;
}) {
  return (
    <details className="acc" data-key={id} open={open}
             onToggle={(e) => {
               if (e.target === e.currentTarget) onToggle(id, e.currentTarget.open);
             }}>
      <summary>
        <span className={tone ? `ico ${tone}` : "ico"}><Icon name={icon} /></span>
        <span className="ttl">{title}</span>
        {hint ? <span className="hint">{hint}</span> : null}
        <span className="chev"><Icon name="right" className="i sm" /></span>
      </summary>
      <div className="in">{children}</div>
    </details>
  );
}

/** Where the question stands: answering (a running clock), answered in…, refused, failed. */
export function StatusLine({ item }: { item: Pick<Card, "status" | "at" | "seconds"> }) {
  const { t } = useMonitor();
  if (item.status === "answering") {
    return (
      <span className="status answering">
        <span className="typing"><i /><i /><i /></span>
        <span><Since iso={item.at} tpl="answeringFor" /></span>
      </span>
    );
  }
  if (item.status === "answered") {
    return <span className="status answered"><Icon name="check" className="i sm" />{fill(t.answeredIn, { s: fmtDur(item.seconds) })}</span>;
  }
  if (item.status === "refused") return <span className="status refused"><Icon name="ban" className="i sm" />{t.refusedS}</span>;
  return <span className="status failed"><Icon name="alert" className="i sm" />{t.failedS}</span>;
}

/** The bubble of a question being answered: the entry agent's avatar, what the agents are doing right now (the
 *  stream's work in progress). When the question leaves the stream's work — it was answered or failed, and the panel
 *  has not read it again yet — the bubble keeps the last thing it said, as the old one (drawn only with the panel)
 *  did; "Getting started" only while the stream has never shown it at work (one stuck before it began, too). */
export function Answering({ item, entry }: { item: Pick<Card, "id">; entry: string }) {
  const { t, f, live } = useMonitor();
  const seen = useRef<{ id: number; live: Live } | null>(null);
  const now = live.get(item.id);
  if (now) seen.current = { id: item.id, live: now };
  const l = now ?? (seen.current && seen.current.id === item.id ? seen.current.live : undefined);
  let text = t.startingUp;
  if (l) {
    const d = (l.doing ?? {}) as Partial<{ agent: string; what: string; tool: string }>;
    text = d.what === "tool" ? fill(t.usingTool, { a: f.agentName(String(d.agent)), tool: f.toolLabel(d.tool) })
      : fill(t.thinking, { a: f.agentName(d.agent || l.agent) });
  }
  return (
    <div className="msg out">
      <AgentAvatar id={entry} />
      <div className="body">
        <div className="bubble wait"><span className="typing"><i /><i /><i /></span><span>{text}</span></div>
      </div>
    </div>
  );
}

/** The messages before the question in its conversation (at most the 8 latest, oldest first). */
export function Earlier({ messages }: { messages: EarlierMessage[] }) {
  const { t, f, lang } = useMonitor();
  const more = moreTexts[lang];
  if (!messages.length) return <div className="note">{t.earlierNone}</div>;
  return (
    <div className="earlier">
      {messages.map((m, i) => (
        <div className="m" key={m.id ?? i}>
          <b title={`${m.sender || more.ai} · ${f.full(m.at)}`}>
            {`${m.direction === "in" ? String(m.sender || "").split(" ")[0] : more.ai} · ${f.hhmm(m.at)}`}
          </b>
          <span>{plain(m.text)}</span>
        </div>
      ))}
    </div>
  );
}

/** Where the answer's facts came from: systems (real or demo), documents, the web, memory, earlier messages, tools. */
export function Sources({ list }: { list: Source[] }) {
  const { t } = useMonitor();
  if (!list.length) return <p className="note">{t.srcNone}</p>;
  return <div className="sources">{list.map((s, i) => <SourceRow key={i} s={s} />)}</div>;
}

function SourceRow({ s }: { s: Source }) {
  const { t, lang } = useMonitor();
  const box = (icon: IconName, inner: ReactNode, demo = false) => (
    <div className={demo ? "source demo" : "source"}>
      <span className="ico"><Icon name={icon} /></span>
      <div>{inner}</div>
    </div>
  );
  const calls = fill(t.srcCalls, { n: s.calls });
  switch (s.type) {
    case "system":
      return box("system", (
        <>
          <b>
            {s.label}{" "}
            <span className={s.demo ? "mini demo" : "mini real"}>{s.demo ? t.demo : t.real}</span>
            {s.errors ? <span className="mini err">{fill(t.errors, { n: s.errors })}</span> : null}
          </b>
          <div className="s">{`${(s.tools ?? []).map((x) => x.replace(/_/g, " ")).join(" · ")} · ${calls}`}</div>
          <div className="s">{s.demo ? t.srcDemoNote : t.srcRealNote}</div>
        </>
      ), s.demo);
    case "documents":
      return box("doc", (
        <>
          <b>{t.srcDocs}</b>
          <ul>{(s.items ?? []).map((name, i) => <li key={i}><span>{name}</span></li>)}</ul>
        </>
      ));
    case "web": {
      const links = s.links ?? [];
      return box("globe", (
        <>
          <b>{t.srcWeb}</b>
          {s.calls ? <div className="s">{s.calls === 1 ? moreTexts[lang].srcWebCalls1 : fill(t.srcWebCalls, { n: s.calls })}</div> : null}
          {links.length ? (
            <ul>
              {links.map((u, i) => (
                <li key={i}>
                  {/^https?:\/\//i.test(u)
                    ? <a href={u} target="_blank" rel="noopener noreferrer">{u.replace(/^https?:\/\//, "")}</a>
                    : <span>{u}</span>}
                </li>
              ))}
            </ul>
          ) : null}
        </>
      ));
    }
    case "memory":
      return box("memory", <><b>{t.srcMemory}</b><div className="s">{calls}</div></>);
    case "history":
      return box("chat", <><b>{t.srcHistory}</b><div className="s">{calls}</div></>);
    default: {                                       // a package's tools (named as a system's are, with spaces)
      const p = s as { label?: string; tools?: string[] };
      return box("tool", (
        <>
          <b>{`${t.srcPackage}: ${p.label ?? ""}`}</b>
          <div className="s">{`${(p.tools ?? []).map((x) => x.replace(/_/g, " ")).join(" · ")} · ${calls}`}</div>
        </>
      ));
    }
  }
}

/** What each model was called for and cost; the total row also holds the answer's time (as the old page put it). On a
 *  narrow screen the table scrolls sideways (as the Insights tables do) instead of being cut off by the accordion. */
export function Cost({ models, seconds }: { models: ModelUse[]; seconds: number | null }) {
  const { t, f } = useMonitor();
  const total = models.reduce((sum, m) => sum + m.cost, 0);
  const calls = models.reduce((sum, m) => sum + m.calls, 0);
  return (
    <div className="scroll-x">
      <table className="table">
        <thead>
          <tr>
            <th>{t.model}</th><th className="r">{t.calls}</th><th className="r">{t.tokensIn}</th>
            <th className="r">{t.tokensOut}</th><th className="r">{t.cost}</th>
          </tr>
        </thead>
        <tbody>
          {models.map((m, i) => (
            <tr key={i}>
              <td>{m.model ? f.model(m.model) : null}</td>
              <td className="r">{f.num(m.calls)}</td>
              <td className="r">{f.num(m.input + m.cache_read + m.cache_write)}</td>
              <td className="r">{f.num(m.output)}</td>
              <td className="r">{fmtMoney(m.cost)}</td>
            </tr>
          ))}
          <tr>
            <td><b>{t.total}</b></td>
            <td className="r"><b>{f.num(calls)}</b></td>
            <td />
            <td className="r">{seconds !== null && seconds !== undefined ? fmtDur(seconds) : ""}</td>
            <td className="r"><b>{fmtMoney(total)}</b></td>
          </tr>
        </tbody>
      </table>
    </div>
  );
}

/** The approvals the agents asked for while answering, with their state. */
export function Approvals({ list }: { list: Approval[] }) {
  const { t, lang } = useMonitor();
  const more = moreTexts[lang];
  const words = t.approvalStatus as Record<string, string>;
  return (
    <table className="table">
      <tbody>
        {list.map((a, i) => {
          const status = a.status ?? "";
          const cls = status === "approved" || status === "done" ? "real" : status === "pending" ? "demo" : "err";
          return (
            <tr key={a.id ?? i}>
              <td><b>{a.action}</b><div className="note">{a.reason || ""}</div></td>
              <td>{a.approver || ""}</td>
              <td className="r"><span className={`mini ${cls}`}>{words[status] || more.states[status] || status}</span></td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

/** The ids someone fixing a problem asks for, and a button that copies them. */
export function Tech({ item, onCopy }: { item: DetailItem; onCopy: () => void }) {
  const { t, lang } = useMonitor();
  const more = moreTexts[lang];
  const runs = (item.runs ?? []).map((r) => r.id).join(", ");
  return (
    <>
      <dl className="ids">
        <dt>{more.idMessage}</dt><dd>{item.id}</dd>
        <dt>{more.idConversation}</dt><dd>{item.conversation || "—"}</dd>
        <dt>{more.idRuns}</dt><dd>{runs || "—"}</dd>
        <dt>{more.idSteps}</dt><dd>{item.steps || 0}</dd>
      </dl>
      <p>
        <button type="button" className="chip-btn" id="copy-ids" onClick={onCopy}>
          <Icon name="hash" className="i sm" />{t.copy}
        </button>
      </p>
    </>
  );
}
