// HR's "Bugun": who came, who is late, who is not here yet, who left — by branch, with the totals on top. The server
// decides who this HR person may see; the filters here only narrow what came back.
import { useMemo, useState } from "react";
import { useNavigate } from "react-router";
import { useQuery } from "@tanstack/react-query";
import { ChevronRight, ExternalLink, Users } from "lucide-react";
import { api, keys } from "@/api/client";
import type { BoardPerson, BoardStatus, BoardTotals, Me } from "@/api/types";
import { Button, Card, EmptyState, ErrorState, SkeletonCards } from "@/components/ui";
import { BoardPill, Chip, SectionTitle, Tile } from "@/components/bits";
import { t } from "@/i18n";
import { formatDate } from "@/lib/format";
import { tg } from "@/lib/telegram";

type Filter = "all" | "came" | "late" | "not_yet" | "left";
const MATCH: Record<Filter, (s: BoardStatus) => boolean> = {
  all: () => true,
  came: (s) => s === "came" || s === "late",
  late: (s) => s === "late",
  not_yet: (s) => s === "not_yet",
  left: (s) => s === "left",
};

export function Board({ me }: { me: Me }) {
  const navigate = useNavigate();
  const query = useQuery({ queryKey: keys.board, queryFn: api.board, refetchInterval: 60_000 });
  const [office, setOffice] = useState<string>("");
  const [filter, setFilter] = useState<Filter>("all");
  const board = query.data;

  const totals: BoardTotals | undefined = useMemo(() => {
    if (!board) return undefined;
    return office ? board.offices.find((o) => o.name === office)?.totals ?? board.totals : board.totals;
  }, [board, office]);

  if (query.isError) return <ErrorState onRetry={() => void query.refetch()} />;
  if (!board || !totals) return <SkeletonCards count={3} />;

  const offices = board.offices
    .filter((o) => !office || o.name === office)
    .map((o) => ({ ...o, shown: o.people.filter((p) => MATCH[filter](p.status)) }))
    .filter((o) => o.shown.length > 0);

  const pick = (f: Filter) => setFilter((cur) => (cur === f ? "all" : f));

  return (
    <>
      <p className="-mt-1 mb-3 px-1 text-[13px] font-semibold text-ink-2">{formatDate(board.date)}</p>
      <div className="grid grid-cols-5 gap-1.5">
        <Tile label={t("hr.total")} value={totals.all} active={filter === "all"} onClick={() => setFilter("all")} />
        <Tile label={t("hr.came")} value={totals.came} tone="success" active={filter === "came"} onClick={() => pick("came")} />
        <Tile label={t("hr.late")} value={totals.late} tone="info" active={filter === "late"} onClick={() => pick("late")} />
        <Tile label={t("hr.notYet")} value={totals.notYet} tone={totals.notYet ? "danger" : undefined} active={filter === "not_yet"} onClick={() => pick("not_yet")} />
        <Tile label={t("hr.left")} value={totals.left} active={filter === "left"} onClick={() => pick("left")} />
      </div>
      {totals.off > 0 && <p className="mt-2 px-1 text-[12px] text-ink-3">{t("hr.off", { n: totals.off })}</p>}

      {board.officeNames.length > 1 && (
        <div className="-mx-4 mt-3 flex gap-2 overflow-x-auto px-4 pb-1">
          <Chip active={!office} onClick={() => setOffice("")}>{t("hr.all")}</Chip>
          {board.officeNames.map((name) => <Chip key={name} active={office === name} onClick={() => setOffice(name)}>{name}</Chip>)}
        </div>
      )}

      {offices.length === 0 && <EmptyState icon={<Users size={28} aria-hidden />} text={t("hr.empty")} />}
      {offices.map((o) => (
        <section key={o.name}>
          <SectionTitle aside={<span className="text-[12px] font-semibold tabular-nums text-ink-3">{o.totals.came} / {o.totals.all}</span>}>{o.name}</SectionTitle>
          <Card className="px-0 py-1">
            {o.shown.map((p) => <PersonRow key={p.id} person={p} onTap={() => navigate(`/hr/xodim/${p.id}`, { state: { name: p.name } })} />)}
          </Card>
        </section>
      ))}

      {me.webSheetUrl && (
        <Button variant="secondary" className="mt-5" onClick={() => tg.openLink(me.webSheetUrl as string)}>
          <ExternalLink size={18} aria-hidden />{t("hr.sheet")}
        </Button>
      )}
    </>
  );
}

function PersonRow({ person, onTap }: { person: BoardPerson; onTap: () => void }) {
  const times = person.in ? `${person.in} – ${person.out ?? "…"}` : null;
  return (
    <button type="button" onClick={onTap} className="press flex min-h-14 w-full items-center gap-3 border-b border-line px-4 py-2 text-left last:border-b-0">
      <span className="min-w-0 flex-1">
        <span className="block truncate text-[15px] font-semibold">{person.name}</span>
        <span className="block truncate text-[12px] text-ink-2">{person.job}{times && ` · ${times}`}</span>
      </span>
      <span className="flex shrink-0 flex-col items-end gap-1">
        <BoardPill status={person.status} />
        {person.lateMin ? <span className="text-[12px] font-bold tabular-nums text-violet">{t("hr.lateMin", { n: person.lateMin })}</span> : null}
      </span>
      <ChevronRight size={18} aria-hidden className="shrink-0 text-ink-3" />
    </button>
  );
}
