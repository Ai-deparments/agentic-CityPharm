/* One question in full, as the old page drew it (monitor.js renderDetail): who asked, the facts, the flag, the thread
   (earlier messages on demand, the question, every answer, the work in progress or why it was not answered) and the
   accordions — how it was answered, sources, cost and models, approvals, technical details. */
import { useEffect, type RefObject } from "react";
import { Icon } from "../../../components/Icon";
import { fill } from "../../../lib/i18n";
import { AgentAvatar, FrontChip, PersonAvatar, TimeTag, vars } from "../bits";
import { useMonitor } from "../context";
import { fmtMoney } from "../format";
import { hasText, Rich } from "../Rich";
import { moreTexts } from "./moreTexts";
import { Acc, Answering, Approvals, Cost, Earlier, Sources, StatusLine, Tech } from "./Sections";
import { Timeline, timelineRows } from "./Timeline";
import type { DetailItem, EarlierMessage } from "./types";

/** The accordions this question shows, each open or closed by default (before the person opens or closes one). */
export type OpenState = Record<string, boolean>;

interface Props {
  item: DetailItem;
  earlier: EarlierMessage[] | null;
  open: OpenState;
  onToggle: (key: string, open: boolean) => void;
  onEarlier: () => void;
  onCopy: () => void;
  /** Called once each reading of the question is drawn (not when drawing it failed). */
  onShown: (item: DetailItem) => void;
  /** Where the panel learns which accordions are shown, and open, now: a refresh of the question keeps them so, and
   *  one that appears later starts as it would by default (as the old page read them before each redraw). */
  shownOpen: RefObject<{ id: number; open: OpenState } | null>;
}

export function Question({ item, earlier, open, onToggle, onEarlier, onCopy, onShown, shownOpen }: Props) {
  const { t, f, lang, meta, now, filter } = useMonitor();
  const more = moreTexts[lang];
  const p = item.person;
  const role = f.roleOf(p);
  const owner = Boolean(p.member && meta?.people[p.member]?.owner);
  const tg = (item.identities ?? []).find((x) => x.channel === "telegram" && x.username);
  const entry = item.chain?.[0] || item.agent;
  const sources = item.sources ?? [];
  const models = item.models ?? [];
  const approvals = item.approval_list ?? [];
  const rows = timelineRows(item, { t, more, f, meta, now: now() });

  const accs: { key: string; byDefault: boolean }[] = [];
  if (rows.length) accs.push({ key: "how", byDefault: true });
  accs.push({ key: "sources", byDefault: sources.length > 0 });
  if (models.length) accs.push({ key: "cost", byDefault: false });
  if (approvals.length) accs.push({ key: "approvals", byDefault: true });
  accs.push({ key: "tech", byDefault: false });
  const isOpen: OpenState = Object.fromEntries(accs.map((a) => [a.key, open[a.key] ?? a.byDefault]));

  useEffect(() => {
    onShown(item);
  }, [item, onShown]);

  useEffect(() => {
    shownOpen.current = { id: item.id, open: isOpen };
    return () => {
      shownOpen.current = null;
    };
  });

  const kind = p.kind === "guest" ? t.guest : p.kind === "app" ? t.app : String(p.kind);
  const seconds = item.seconds;
  return (
    <>
      <div className="who-block">
        <PersonAvatar person={p} size="lg" />
        <div>
          <h2>
            {p.name}
            {owner ? <span className="tag owner">{t.owner}</span> : null}
            {p.kind !== "member" ? <span className={`tag ${p.kind}`}>{kind}</span> : null}
          </h2>
          <div className="sub">
            {role ? <span>{role}</span> : null}
            {tg ? <span>{`@${tg.username}`}</span> : null}
            {p.id ? (
              <button type="button" className="via linky" onClick={() => filter("person", p.id, p.name)}>
                {`${fill(t.allFrom, { p: p.name })} →`}
              </button>
            ) : null}
          </div>
        </div>
      </div>
      <div className="facts">
        <span className="fact"><FrontChip id={item.front} chat={item.chat} /></span>
        <span className="fact"><Icon name="clock" className="i sm" />{f.full(item.at)}</span>
        <span className="fact"><StatusLine item={item} /></span>
        {item.cost ? <span className="fact"><Icon name="coin" className="i sm" />{fmtMoney(item.cost)}</span> : null}
      </div>
      {item.flag ? (
        <div className="alert-box bad">
          <Icon name="flag" className="i lg" />
          <div><b>{`${t.flagTitle}: ${f.flagText(item.flag)}`}</b><span>{t.flagWhy}</span></div>
        </div>
      ) : null}
      <div className="thread">
        {earlier ? <Earlier messages={earlier} />
          : <button type="button" className="earlier-btn" id="earlier" onClick={onEarlier}>{t.earlier}</button>}
        <div className="msg">
          <PersonAvatar person={p} size="sm" />
          <div className="body">
            <div className="by"><b>{p.name}</b><TimeTag iso={item.at} /></div>
            <div className="bubble">
              <div className="q-text">
                {item.voice ? <><span className="mini plain"><Icon name="mic" className="i sm" />{` ${t.voice}`}</span>{" "}</> : null}
                {item.question || t.noText}
              </div>
            </div>
          </div>
        </div>
        {(item.answers ?? []).map((a) => {
          const files = Array.isArray(a.media) ? a.media.length : 0;
          return (
            <div className="msg out" style={vars({ c: f.deptColor(entry) })} key={a.id}>
              <AgentAvatar id={entry} />
              <div className="body">
                <div className="by">
                  <b>{f.agentName(entry)}</b>
                  <span>{f.agentSub(entry)}</span>
                  <TimeTag iso={a.at} />
                  {a.status === "undelivered" ? <span className="mini err">{t.undelivered}</span> : null}
                </div>
                <div className="bubble">
                  {hasText(a.text) ? <Rich text={a.text} /> : t.noText}
                  {files ? <p className="note">{`📎 ${files}`}</p> : null}
                </div>
              </div>
            </div>
          );
        })}
        {item.status === "answering" ? <Answering item={item} entry={entry} /> : null}
        {item.status === "refused" ? (
          <div className="bubble refused"><Icon name="ban" className="i sm" />{` ${refusedWhy(item, t, f)}`}</div>
        ) : null}
        {item.status === "failed" ? (
          <div className="bubble failed"><Icon name="alert" className="i sm" />{` ${fill(t.failedWhy, { e: f.failReason(item) })}`}</div>
        ) : null}
      </div>
      {rows.length ? (
        <Acc id="how" title={t.howTitle} icon="route" open={isOpen.how} onToggle={onToggle}
             hint={seconds !== null && seconds !== undefined ? f.dur(seconds) : ""}>
          <Timeline rows={rows} t0={Date.parse(item.at)} f={f} />
        </Acc>
      ) : null}
      <Acc id="sources" title={t.sourcesTitle} icon="doc" open={isOpen.sources} onToggle={onToggle}
           hint={String(sources.length || "")}
           tone={sources.some((s) => "demo" in s && s.demo) ? "warn" : sources.length ? "ok" : ""}>
        <Sources list={sources} />
      </Acc>
      {models.length ? (
        <Acc id="cost" title={t.costTitle} icon="coin" open={isOpen.cost} onToggle={onToggle} hint={fmtMoney(item.cost)}>
          <Cost models={models} seconds={seconds} />
        </Acc>
      ) : null}
      {approvals.length ? (
        <Acc id="approvals" title={t.approvalsTitle} icon="shield" open={isOpen.approvals} onToggle={onToggle}
             hint={String(approvals.length)}>
          <Approvals list={approvals} />
        </Acc>
      ) : null}
      <Acc id="tech" title={t.techTitle} icon="hash" open={isOpen.tech} onToggle={onToggle}>
        <Tech item={item} onCopy={onCopy} />
      </Acc>
    </>
  );
}

/** Why a question was refused: the bot does not reach that agent, the person may not ask it, or another reason. */
function refusedWhy(item: DetailItem, t: ReturnType<typeof useMonitor>["t"], f: ReturnType<typeof useMonitor>["f"]): string {
  if (item.error === "reach") return fill(t.refusedReach, { a: f.agentName(item.agent) });
  if (item.error === "forbidden") return fill(t.refusedForbidden, { p: item.person.name, a: f.agentName(item.agent) });
  return t.refusedOther;
}
