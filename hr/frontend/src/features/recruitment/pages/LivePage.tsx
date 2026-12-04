import { useLayoutEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router";
import { useQuery } from "@tanstack/react-query";
import { X } from "lucide-react";
import { formatTime } from "@/lib/format";
import { hasMessage, useT, type MessageKey } from "@/i18n";
import { Card } from "@/components/ui/card";
import { Page, PageHeader } from "@/components/shared/page";
import { getLiveCard, type FeedRow, type LiveNode } from "../api/live-api";
import { LiveScheme, firstName } from "../components/live/LiveScheme";
import { prefersReducedMotion, useLive, type AgentState } from "../components/live/use-live";
import { LoadError, scoreText } from "../components/yollash-ui";
import "../components/live/live.css";

type T = ReturnType<typeof useT>;

/** What Rauf does now, in words, with the person's name. */
function sayAgent(agent: AgentState, nodes: LiveNode[], t: T): string {
  const node = agent.candidate !== null ? nodes.find((n) => n.id === agent.candidate) : undefined;
  const name = node ? firstName(node.name) : t("jonli.someone");
  switch (agent.mode) {
    case "think": return node ? t("jonli.state.thinkFor", { name }) : t("jonli.state.think");
    case "typing":
      return node && node.sector === "talk" && node.of > 0 && node.q < node.of
        ? t("jonli.state.typingQ", { name, q: node.q + 1 }) : t("jonli.state.typing", { name });
    case "reading": return node ? t("jonli.state.reading", { name }) : t("jonli.state.readingAny");
    case "grading": return t("jonli.state.grading", { name });
    case "graded": return t("jonli.state.graded", { q: agent.q ?? "" });
    case "heard": return t("jonli.state.heard", { name });
    case "done": return t("jonli.state.done", { name });
    case "hr": return t("jonli.state.hr");
    case "invited": return t("jonli.state.invited", { name });
    case "first": return t("jonli.state.first", { name });
    default: return t("jonli.state.idle");
  }
}

function feedText(row: FeedRow, t: T): string {
  const key = `jonli.event.${row.kind}`;
  return hasMessage(key) ? t(key as MessageKey, { q: row.q ?? "" }) : row.kind;
}

/** The container's width in CSS pixels (the picture is drawn at it); 0 until measured. */
function useWidth(ref: React.RefObject<HTMLDivElement | null>): number {
  const [width, setWidth] = useState(0);
  useLayoutEffect(() => {
    const element = ref.current;
    if (!element) return;
    setWidth(Math.floor(element.getBoundingClientRect().width));
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(([entry]) => setWidth(Math.floor(entry.contentRect.width)));
    observer.observe(element);
    return () => observer.disconnect();
  }, [ref]);
  return width;
}

function Panel({ id, onClose }: { id: number; onClose: () => void }) {
  const t = useT();
  const self = useRef<HTMLDivElement>(null);
  // under the picture (a screen narrower than 1536 px) the panel would open out of sight: bring it into view
  useLayoutEffect(() => {
    self.current?.scrollIntoView?.({ block: "nearest", behavior: prefersReducedMotion() ? "auto" : "smooth" });
  }, [id]);
  const card = useQuery({ queryKey: ["recruitment", "live", "card", id], queryFn: () => getLiveCard(id), retry: false, refetchInterval: 20_000 });
  const c = card.data;
  return (
    <div ref={self}><Card className="flex flex-col gap-4" aria-live="polite">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="truncate text-base font-bold text-ink">{c?.name ?? "…"}</div>
          <div className="truncate text-sm text-ink-2">{c?.job || "—"}</div>
        </div>
        <button type="button" onClick={onClose} aria-label={t("jonli.panel.close")}
                className="rounded-sm p-1 text-icon hover:bg-subtle hover:text-ink focus-visible:shadow-focus">
          <X size={18} />
        </button>
      </div>
      {card.isLoading && <div className="text-sm text-ink-2">{t("jonli.panel.loading")}</div>}
      {card.isError && <LoadError error={card.error} onRetry={() => void card.refetch()} />}
      {c && (
        <>
          <dl className="grid grid-cols-3 gap-3 text-sm">
            <div><dt className="text-ink-2">{t("jonli.panel.stage")}</dt><dd className="font-semibold text-ink">{c.stage}</dd></div>
            <div><dt className="text-ink-2">{t("jonli.panel.score")}</dt><dd className="font-semibold tabular-nums text-ink">{scoreText(c.score, c.scoreMax)}</dd></div>
            <div><dt className="text-ink-2">{t("jonli.panel.questions")}</dt><dd className="font-semibold tabular-nums text-ink">{c.of ? `${Math.min(c.q, c.of)}/${c.of}` : "—"}</dd></div>
          </dl>
          <div className="flex flex-col gap-2">
            <div className="text-xs font-semibold uppercase tracking-wide text-ink-3">{t("jonli.panel.last")}</div>
            {c.lines.length === 0 && <div className="text-sm text-ink-2">{t("jonli.panel.noLines")}</div>}
            {c.lines.map((line, i) => (
              <div key={i} className={line.by === "bot" ? "self-start max-w-[92%] rounded-control bg-subtle px-3 py-2 text-sm text-ink"
                                                       : "self-end max-w-[92%] rounded-control bg-brand-soft px-3 py-2 text-sm text-ink"}>
                <div className="mb-0.5 text-[11px] font-semibold text-ink-2">
                  {line.by === "bot" ? t("jonli.agent") : firstName(c.name)}{line.at ? ` · ${formatTime(line.at)}` : ""}
                </div>
                {line.text}
              </div>
            ))}
          </div>
          <Link to={`/recruitment/card/${c.id}`} className="self-start font-semibold text-brand hover:underline">
            {t("jonli.panel.open")}
          </Link>
        </>
      )}
    </Card></div>
  );
}

/** Ishga qabul → Rekruter jonli: the recruiter at work, live — with whom he talks now and what he does. The server
 * pushes every step (server-sent events); the page draws it. */
export function LivePage() {
  const t = useT();
  const live = useLive();
  const box = useRef<HTMLDivElement>(null);
  const width = useWidth(box);
  const [selected, setSelected] = useState<number | null>(null);
  const data = live.snapshot.data;
  const quietBefore = live.now - (data?.quietMinutes ?? 15) * 60_000;
  const bubble = sayAgent(live.agent, live.nodes, t);
  const names = useMemo(() => new Map(live.nodes.map((n) => [n.id, n.name])), [live.nodes]);
  const status = live.connection === "live" ? t("jonli.live") : live.connection === "offline" ? t("jonli.offline") : t("jonli.connecting");

  return (
    <Page>
      <PageHeader
        title={t("jonli.title")}
        subtitle={t("jonli.subtitle")}
        actions={<span className={`lv-status lv-status--${live.connection}`} role="status"><i className="lv-status-dot" />{status}</span>}
      />
      {live.snapshot.isError && <LoadError error={live.snapshot.error} onRetry={() => void live.snapshot.refetch()} />}
      <div className={selected !== null ? "grid gap-4 2xl:grid-cols-[minmax(0,1fr)_360px]" : "grid gap-4"}>
        <Card className="flex flex-col gap-3 p-3 sm:p-4">
          <div ref={box}>
            {width > 0 && <LiveScheme nodes={live.nodes} counts={data?.counts ?? {}} agent={live.agent} bubble={bubble}
                        flights={live.flights} onLanded={live.landed} recent={live.recent} quietBefore={quietBefore}
                        width={width} selected={selected} onPick={(id) => setSelected((s) => (s === id ? null : id))} />}
          </div>
          <p className="px-1 text-xs text-ink-2">{live.nodes.length === 0 && data ? t("jonli.empty") : t("jonli.legend")}</p>
        </Card>
        {selected !== null && <Panel id={selected} onClose={() => setSelected(null)} />}
      </div>
      <Card className="flex flex-col gap-2">
        <h2 className="text-sm font-bold text-ink">{t("jonli.feed.title")}</h2>
        {live.feed.length === 0 && <div className="text-sm text-ink-2">{t("jonli.feed.empty")}</div>}
        <ol className="flex flex-col divide-y divide-line" aria-live="polite">
          {live.feed.map((row, i) => (
            <li key={`${row.at}-${row.kind}-${i}`} className="flex items-baseline gap-3 py-1.5 text-sm">
              <time className="w-11 shrink-0 tabular-nums text-ink-3">{row.at ? formatTime(row.at) : ""}</time>
              <span className="min-w-0 truncate">
                <b className="font-semibold text-ink">{row.name || (row.candidateId !== null ? names.get(row.candidateId) : "") || t("jonli.someone")}</b>
                <span className="text-ink-2"> — {feedText(row, t)}</span>
              </span>
            </li>
          ))}
        </ol>
      </Card>
    </Page>
  );
}
