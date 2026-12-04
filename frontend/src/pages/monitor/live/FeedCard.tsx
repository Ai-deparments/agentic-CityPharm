/* One question of the Live list, as the old page drew it (monitor.js cardHtml, replyBlock, statusLine, liveText,
   sourceChips, skeletons): who asked (their name shows only their questions), through which bot or app (the same),
   when, the question, the answer's first lines or what is happening now, how it ended, the agents it went through,
   what it cost, why it needs a look, and where the answer came from. A click opens it in the detail panel.
   A card draws again only when its question, its work in progress, its marks (new, open, leaving) or the language
   change: the list can be long and the stream busy. */
import { Fragment, memo, type ReactNode } from "react";
import { Icon } from "../../../components/Icon";
import { fill } from "../../../lib/i18n";
import { FrontChip, PersonAvatar, Since, TimeTag, vars } from "../bits";
import { fmtMoney, plain, shortName, type Format } from "../format";
import type { MonitorTexts } from "../texts";
import type { Card, Live } from "../types";

/** What a card shows of an answer at most (the server's own cut: agentco/apps/pages/services/monitor.py ANSWER_CHARS, applied by
 *  PostgreSQL's left() in agentco/apps/monitor/managers.py): an answer the detail panel read in full and put on the
 *  card is cut the same way. */
const ANSWER_CHARS = 420;

/** An answer as the server cuts it for a card: 420 characters (code points, as PostgreSQL counts them, so an emoji is
 *  one and is never split), and only when it is longer — what the server sent whole stays whole. */
export function cardAnswer(text: string): string {
  if (text.length <= ANSWER_CHARS) return text;           // UTF-16 units: never fewer than the characters
  const chars = Array.from(text);
  return chars.length > ANSWER_CHARS ? chars.slice(0, ANSWER_CHARS).join("") : text;
}

export interface CardEnv {
  t: MonitorTexts;
  f: Format;
  /** Claude through a subscription (meta.provider "claude-code"): no cost per question. */
  sub: boolean;
  /** The person's name: only their questions. */
  person(id: number, name: string): void;
  /** Open the question: `push` true for a history entry; undefined: one only when no question is open (a click). */
  open(id: number, push?: boolean): void;
}

interface Props {
  item: Card;
  /** Its work in progress (the stream), while it is being answered. */
  live?: Live;
  fresh: boolean;
  sel: boolean;
  gone: boolean;
  env: CardEnv;
}

function Typing() {
  return <span className="typing"><i /><i /><i /></span>;
}

/** What is happening on a question being answered: who thinks, or which tool they use. */
export function liveText(l: Live | undefined, t: MonitorTexts, f: Format): string {
  if (!l) return t.startingUp;
  const d: Partial<Live["doing"]> = l.doing || {};
  if (d.what === "tool") return fill(t.usingTool, { a: f.agentName(d.agent || l.agent), tool: f.toolLabel("tool" in d ? d.tool : "") });
  return fill(t.thinking, { a: f.agentName(d.agent || l.agent) });
}

function Reply({ item, live, t, f }: { item: Card; live?: Live; t: MonitorTexts; f: Format }) {
  if (item.status === "answering") {
    return (
      <div className="reply answering">
        <div className="text"><Typing /><span className="live-text">{liveText(live, t, f)}</span></div>
      </div>
    );
  }
  if (item.status === "refused") {
    const why = item.error === "reach" ? fill(t.refusedReach, { a: f.agentName(item.agent) })
      : item.error === "forbidden" ? fill(t.refusedForbidden, { p: item.person.name, a: f.agentName(item.agent) })
        : t.refusedOther;
    return <div className="reply refused"><div className="text"><Icon name="ban" className="i sm" />{` ${why}`}</div></div>;
  }
  if (item.status === "failed") {
    return (
      <div className="reply failed">
        <div className="text"><Icon name="alert" className="i sm" />{` ${fill(t.failedWhy, { e: f.failReason(item) })}`}</div>
      </div>
    );
  }
  if (!item.answer) return null;
  const who = item.chain?.[0] || item.agent;
  return (
    <div className="reply">
      <div className="by">
        <span className="dot" style={vars({ c: f.deptColor(who) })} />
        <b>{f.agentName(who)}</b>
        <span>{f.agentSub(who)}</span>
        {item.undelivered && <span className="mini err">{t.undelivered}</span>}
      </div>
      <div className="text">{plain(cardAnswer(String(item.answer)))}</div>
    </div>
  );
}

function StatusLine({ item, t, f }: { item: Card; t: MonitorTexts; f: Format }) {
  if (item.status === "answering") {
    return <span className="status answering"><Typing /><span><Since iso={item.at} tpl="answeringFor" /></span></span>;
  }
  if (item.status === "answered") {
    return <span className="status answered"><Icon name="check" className="i sm" />{fill(t.answeredIn, { s: f.dur(item.seconds) })}</span>;
  }
  if (item.status === "refused") return <span className="status refused"><Icon name="ban" className="i sm" />{t.refusedS}</span>;
  return <span className="status failed"><Icon name="alert" className="i sm" />{t.failedS}</span>;
}

function Chain({ chain, f }: { chain: string[]; f: Format }) {
  if (chain.length <= 1) return null;
  return (
    <span className="chain" title={chain.map((a) => f.agentName(a)).join(" → ")}>
      <Icon name="route" className="i sm" />
      {chain.slice(0, 4).map((a, i) => (
        <Fragment key={i}>{i > 0 && <span className="sep">→</span>}{f.agentName(a)}</Fragment>
      ))}
      {chain.length > 4 ? " …" : ""}
    </span>
  );
}

/** Where the answer came from: the company's systems (real, demo or failing), documents, the web, memory, earlier
 *  messages, a package; "Own knowledge" for an answer that used none. */
export function SourceChips({ item, t }: { item: Card; t: MonitorTexts }) {
  const out: ReactNode[] = [];
  (item.sources || []).forEach((s, i) => {
    if (s.type === "system") {
      const failedAll = Boolean(s.errors) && s.errors === s.calls;
      const cls = failedAll ? "err" : s.demo ? "demo" : "real";
      const note = failedAll ? fill(t.errors, { n: s.errors }) : s.demo ? t.demo : "";
      out.push(
        <span key={i} className={`src ${cls}`} title={`${s.label} — ${(s.tools || []).map((x) => x.replace(/_/g, " ")).join(", ")}`}>
          <Icon name="system" className="i sm" />
          <span className="lbl">{shortName(s.label)}</span>
          {note && <span>{`· ${note}`}</span>}
        </span>,
      );
    } else if (s.type === "documents") {
      out.push(<span key={i} className="src"><Icon name="doc" className="i sm" />{`${t.docs} · ${(s.items || []).length}`}</span>);
    } else if (s.type === "web") {
      const n = (s.links || []).length;
      out.push(<span key={i} className="src"><Icon name="globe" className="i sm" />{t.web + (n ? ` · ${n}` : "")}</span>);
    } else if (s.type === "memory") {
      out.push(<span key={i} className="src"><Icon name="memory" className="i sm" />{t.memory}</span>);
    } else if (s.type === "history") {
      out.push(<span key={i} className="src"><Icon name="chat" className="i sm" />{t.history}</span>);
    } else if (s.type === "package") {
      out.push(<span key={i} className="src"><Icon name="tool" className="i sm" />{s.label}</span>);
    }
  });
  if (!out.length && item.status === "answered") out.push(<span key="none" className="src none">{t.noSources}</span>);
  return <>{out}</>;
}

function kindTag(t: MonitorTexts, kind: string): string {
  const text = (t as unknown as Record<string, unknown>)[kind];
  return typeof text === "string" ? text : kind;
}

export const FeedCard = memo(function FeedCard({ item, live, fresh, sel, gone, env }: Props) {
  const { t, f, sub } = env;
  const p = item.person;
  const role = f.roleOf(p);
  const chain = item.chain || [];
  const cls = ["card", item.status, item.flag && "flagged", fresh && "fresh", sel && "sel", gone && "gone"]
    .filter(Boolean).join(" ");
  return (
    <article className={cls} data-id={item.id} tabIndex={0} aria-label={`${p.name}: ${plain(item.question).slice(0, 80)}`}
             onClick={() => env.open(item.id)}
             onKeyDown={(e) => {
               if (e.target !== e.currentTarget || e.metaKey || e.ctrlKey || e.altKey) return;
               if (e.key === "Enter" || e.key === " ") {
                 e.preventDefault();
                 env.open(item.id, true);
               }
             }}>
      <PersonAvatar person={p} />
      <div>
        <div className="head">
          <button type="button" className="name" data-filter="person" data-value={p.id} data-label={p.name}
                  onClick={(e) => {
                    e.stopPropagation();
                    env.person(p.id, p.name);
                  }}>
            {p.name}
          </button>
          {role ? <span className="role">{role}</span>
            : p.kind !== "member" ? <span className={`tag ${p.kind}`}>{kindTag(t, p.kind)}</span> : null}
          <span className="right"><FrontChip id={item.front} chat={item.chat} clickable /><TimeTag iso={item.at} rel /></span>
        </div>
        <p className="q">
          {item.voice && <span className="voice"><Icon name="mic" className="i sm" />{t.voice}</span>}
          {item.question || t.noText}
        </p>
      </div>
      <Reply item={item} live={live} t={t} f={f} />
      <div className="foot">
        <StatusLine item={item} t={t} f={f} />
        <Chain chain={chain} f={f} />
        {item.cost && !sub ? <span className="meta-item">{fmtMoney(item.cost)}</span> : null}
        {item.flag && <span className="flag"><Icon name="flag" className="i sm" />{f.flagText(item.flag)}</span>}
        <span className="srcs"><SourceChips item={item} t={t} /></span>
      </div>
    </article>
  );
});

/** The four grey cards while a new list loads. */
export function CardSkeletons() {
  return (
    <>
      {Array.from({ length: 4 }, (_, i) => (
        <div className="card skel" aria-hidden="true" key={`sk${i}`}>
          <span className="av" />
          <div><div className="sk l1" /><div className="sk l2" /><div className="sk l3" /></div>
        </div>
      ))}
    </>
  );
}
