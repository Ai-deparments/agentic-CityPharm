// Barcha vazifalar, the list (03.12, the owner's notes): a click opens the task; the checkbox only selects (several,
// the page's all in the header, Shift for a range); a row shows round Bajarildi / Muddat / Arxiv buttons on hover or a
// sideways trackpad swipe; on a phone each task is a card — swipe left for the buttons, right to select (pointer
// events, no gesture library). Keys: ↑ ↓ move, Space selects, Enter opens, e done, a archive.
import { useEffect, useMemo, useRef, useState, type KeyboardEvent, type PointerEvent as ReactPointerEvent, type ReactNode } from "react";
import { Link } from "react-router";
import { CalendarDays, Check } from "lucide-react";
import { useT } from "@/i18n";
import { cn } from "@/lib/cn";
import { formatDate } from "@/lib/format";
import { Badge, type BadgeTone } from "@/components/ui/badge";
import { Checkbox } from "@/components/ui/checkbox";
import { Skeleton } from "@/components/ui/misc";
import { Pagination } from "@/components/ui/pagination";
import { Select } from "@/components/ui/select";
import { RowActions } from "./task-actions";
import { personPath } from "./TaskTable";
import type { BulkInput } from "../api/checklists-api";
import { taskSourceLabel, type TaskRow, type TaskSource } from "../data/types";

const SOURCE_TONE: Record<TaskSource, BadgeTone> = { onboarding: "success", probation: "info", offboarding: "orange", manual: "neutral", agent: "violet" };
const COLS = "grid-cols-[44px_minmax(220px,1fr)_124px_156px_156px_124px_128px]";
const SWIPE_W = 216;                     // three 72 px buttons behind a card
const PAGE_SIZES = [20, 50, 100] as const;

type SortId = "name" | "source" | "assignee" | "about" | "due";

const sortValue = (row: TaskRow, id: SortId): string =>
  id === "name" ? row.name.toLowerCase() : id === "source" ? row.source : id === "assignee" ? row.assigneeName.toLowerCase() : id === "about" ? row.aboutName.toLowerCase() : row.dueDate || "9999-99-99";

export interface TaskListViewProps {
  rows: TaskRow[];
  loading: boolean;
  empty: ReactNode;
  canEdit: boolean;
  selected: ReadonlySet<string>;
  onSelectedChange: (next: Set<string>) => void;
  onOpen: (row: TaskRow) => void;
  onAct: (ids: string[], input: Omit<BulkInput, "ids">) => void;
  /** «?» was pressed in the list. */
  onHelp: () => void;
}

function PersonLink({ id, name }: { id: string | null; name: string }) {
  const t = useT();
  if (!id || !name) return <span className="text-xs font-medium text-ink-3">{t("checklists.tasks.nobody")}</span>;
  return (
    <Link to={personPath(id)} onClick={(event) => event.stopPropagation()} className="truncate text-xs font-semibold text-ink hover:text-brand hover:underline" aria-label={t("checklists.tasks.openPerson", { name })}>
      {name}
    </Link>
  );
}

function Due({ row }: { row: TaskRow }) {
  const t = useT();
  if (!row.dueDate) return <span className="text-xs font-medium text-ink-3">-</span>;
  return (
    <span className={cn("flex items-center gap-1.5 whitespace-nowrap text-xs font-medium text-ink", row.overdue && "font-semibold text-danger")}>
      <CalendarDays className="size-4 shrink-0 text-ink-3" strokeWidth={1.75} aria-hidden />
      {formatDate(row.dueDate)}
      {row.overdue ? <span className="sr-only">{t("checklists.tasks.overdue")}</span> : null}
    </span>
  );
}

function Bot({ row }: { row: TaskRow }) {
  const t = useT();
  if (row.status !== "open") return <span className="text-xs font-medium text-ink-3">{t(`checklists.tasks.panel.status.${row.status}`)}</span>;
  return (
    <span title={t("checklists.tasks.bot.hint")} className={cn("text-xs font-medium", row.notified ? "text-ink-2" : "text-warn")}>
      {row.notified ? t("checklists.tasks.bot.told") : t("checklists.tasks.bot.notTold")}
    </span>
  );
}

function givenBy(row: TaskRow, t: ReturnType<typeof useT>): string {
  return row.createdByAgent ? `${row.createdByAgent} (${taskSourceLabel("agent")})` : row.createdBy || t("checklists.tasks.template");
}

/** A phone card that follows the finger: left shows the buttons behind it, right selects it. Springs back on release. */
function SwipeCard({ open, onOpenChange, onSwipeSelect, actions, children, onTap }: { open: boolean; onOpenChange: (open: boolean) => void; onSwipeSelect: () => void; actions: ReactNode; children: ReactNode; onTap: () => void }) {
  const [x, setX] = useState(0);
  const [dragging, setDragging] = useState(false);
  const drag = useRef<{ x0: number; y0: number; base: number; mode: "?" | "h" | "v"; id: number } | null>(null);
  const moved = useRef(false);

  useEffect(() => {
    if (!dragging) setX(open ? -SWIPE_W : 0);
  }, [open, dragging]);

  const down = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (event.pointerType === "mouse" && event.button !== 0) return;
    drag.current = { x0: event.clientX, y0: event.clientY, base: open ? -SWIPE_W : 0, mode: "?", id: event.pointerId };
    moved.current = false;
  };
  const move = (event: ReactPointerEvent<HTMLDivElement>) => {
    const d = drag.current;
    if (!d || d.id !== event.pointerId) return;
    const dx = event.clientX - d.x0;
    const dy = event.clientY - d.y0;
    if (d.mode === "?") {
      if (Math.abs(dx) > 8 && Math.abs(dx) > Math.abs(dy)) {
        d.mode = "h";
        moved.current = true;
        setDragging(true);
        try {
          event.currentTarget.setPointerCapture(event.pointerId);
        } catch {
          /* a synthetic pointer (tests): nothing to capture */
        }
      } else if (Math.abs(dy) > 8) {
        d.mode = "v";                                   // a scroll: the page keeps it
      }
    }
    if (d.mode !== "h") return;
    let next = d.base + dx;
    if (next < -SWIPE_W) next = -SWIPE_W + (next + SWIPE_W) * 0.25;   // past the buttons: a rubber band
    if (next > 0) next = Math.min(next * 0.4, 96);
    setX(next);
  };
  const up = (event: ReactPointerEvent<HTMLDivElement>) => {
    const d = drag.current;
    drag.current = null;
    if (!d || d.mode !== "h") return;
    setDragging(false);
    const at = d.base + (event.clientX - d.x0);
    if (at > 64 && d.base === 0) {
      onSwipeSelect();
      onOpenChange(false);
      setX(0);
    } else {
      const next = at < -SWIPE_W / 3;
      onOpenChange(next);
      setX(next ? -SWIPE_W : 0);
    }
  };

  const selectHint = Math.max(0, Math.min(1, x / 64));
  return (
    <div className="relative overflow-hidden rounded-card border border-line bg-subtle">
      <div className="absolute inset-y-0 right-0 flex items-center justify-center" style={{ width: SWIPE_W }} aria-hidden={!open}>
        {actions}
      </div>
      <div className="absolute inset-y-0 left-0 flex items-center pl-5 text-brand" style={{ opacity: selectHint }} aria-hidden>
        <span className="grid size-9 place-items-center rounded-full bg-brand-nav text-white">
          <Check className="size-5" strokeWidth={2.5} />
        </span>
      </div>
      <div
        data-swipe-card
        className="relative touch-pan-y select-none bg-surface"
        style={{ transform: `translateX(${x}px)`, transition: dragging ? "none" : "transform 380ms cubic-bezier(0.22, 1.2, 0.36, 1)" }}
        onPointerDown={down}
        onPointerMove={move}
        onPointerUp={up}
        onPointerCancel={up}
        onClickCapture={(event) => {
          if (moved.current) {
            event.preventDefault();
            event.stopPropagation();
            moved.current = false;
          }
        }}
        onClick={() => (open ? onOpenChange(false) : onTap())}
      >
        {children}
      </div>
    </div>
  );
}

export function TaskListView({ rows, loading, empty, canEdit, selected, onSelectedChange, onOpen, onAct, onHelp }: TaskListViewProps) {
  const t = useT();
  const [sort, setSort] = useState<{ id: SortId; desc: boolean }>({ id: "due", desc: false });
  const [page, setPage] = useState(1);
  const [size, setSize] = useState<number>(20);
  const [cursor, setCursor] = useState(0);
  const [revealed, setRevealed] = useState<string | null>(null);    // a trackpad swipe or a phone swipe opened this row
  const anchor = useRef<string | null>(null);
  const rowRefs = useRef(new Map<string, HTMLElement>());
  const wheel = useRef({ id: "", acc: 0, at: 0 });

  const sorted = useMemo(() => {
    const out = [...rows];
    out.sort((a, b) => {
      const av = sortValue(a, sort.id);
      const bv = sortValue(b, sort.id);
      return (av < bv ? -1 : av > bv ? 1 : Number(a.id) - Number(b.id)) * (sort.desc ? -1 : 1);
    });
    return out;
  }, [rows, sort]);
  const pageCount = Math.max(1, Math.ceil(sorted.length / size));
  const current = Math.min(page, pageCount);
  const pageRows = sorted.slice((current - 1) * size, current * size);
  const ids = pageRows.map((r) => r.id);
  const allOnPage = ids.length > 0 && ids.every((id) => selected.has(id));
  const someOnPage = ids.some((id) => selected.has(id));

  useEffect(() => setCursor((c) => Math.min(c, Math.max(0, pageRows.length - 1))), [pageRows.length]);

  const toggle = (row: TaskRow, shift: boolean) => {
    const next = new Set(selected);
    if (shift && anchor.current) {
      const from = ids.indexOf(anchor.current);
      const to = ids.indexOf(row.id);
      if (from !== -1 && to !== -1) {
        const on = !selected.has(row.id);
        for (const id of ids.slice(Math.min(from, to), Math.max(from, to) + 1)) {
          if (on) next.add(id);
          else next.delete(id);
        }
        onSelectedChange(next);
        anchor.current = row.id;
        return;
      }
    }
    if (next.has(row.id)) next.delete(row.id);
    else next.add(row.id);
    anchor.current = row.id;
    onSelectedChange(next);
  };
  const togglePage = (on: boolean) => {
    const next = new Set(selected);
    for (const id of ids) {
      if (on) next.add(id);
      else next.delete(id);
    }
    onSelectedChange(next);
  };
  const act = (row: TaskRow, input: Omit<BulkInput, "ids">) => {
    setRevealed(null);
    onAct([row.id], input);
  };
  const focusRow = (index: number) => {
    const row = pageRows[index];
    if (!row) return;
    setCursor(index);
    rowRefs.current.get(row.id)?.focus();
  };

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    const target = event.target as HTMLElement;
    if (event.key === "?") {
      event.preventDefault();
      onHelp();
      return;
    }
    if (!target.dataset.taskRow || event.metaKey || event.ctrlKey || event.altKey) return;
    const row = pageRows[cursor];
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      focusRow(Math.max(0, Math.min(pageRows.length - 1, cursor + (event.key === "ArrowDown" ? 1 : -1))));
    } else if (event.key === " " && row) {
      event.preventDefault();
      toggle(row, event.shiftKey);
    } else if (event.key === "Enter" && row) {
      event.preventDefault();
      onOpen(row);
    } else if ((event.key === "e" || event.key === "a") && row) {
      event.preventDefault();
      const targets = selected.size > 0 ? [...selected] : [row.id];
      if (event.key === "e") onAct(targets, { action: "done" });
      else if (canEdit) onAct(targets, { action: "archive" });
    } else if (event.key === "Escape" && selected.size > 0) {
      onSelectedChange(new Set());
    }
  };

  const onWheel = (row: TaskRow, deltaX: number, deltaY: number) => {
    if (Math.abs(deltaX) <= Math.abs(deltaY)) return;
    const w = wheel.current;
    const now = Date.now();
    if (w.id !== row.id || now - w.at > 300) {
      w.id = row.id;
      w.acc = 0;
    }
    w.at = now;
    w.acc += deltaX;
    if (w.acc > 40) setRevealed(row.id);
    else if (w.acc < -40) setRevealed((r) => (r === row.id ? null : r));
  };

  const header = (id: SortId | null, label: string) =>
    id ? (
      <button
        type="button"
        role="columnheader"
        aria-sort={sort.id === id ? (sort.desc ? "descending" : "ascending") : "none"}
        onClick={() => setSort((s) => ({ id, desc: s.id === id ? !s.desc : false }))}
        className={cn("flex items-center gap-1.5 truncate text-left text-xs font-semibold text-ink-2 transition-colors duration-150 hover:text-ink", sort.id === id && "text-ink")}
      >
        <span className="truncate">{label}</span>
        {sort.id === id ? <span aria-hidden className="text-[10px]">{sort.desc ? "▼" : "▲"}</span> : null}
      </button>
    ) : (
      <span role="columnheader" className="truncate text-xs font-semibold text-ink-2">
        {label}
      </span>
    );

  if (!loading && rows.length === 0) return <div className="py-8">{empty}</div>;

  return (
    <div className="flex min-w-0 flex-col" onKeyDown={onKeyDown}>
      {/* laptop: a table */}
      <div role="grid" aria-label={t("checklists.tasks.tableAria")} aria-multiselectable className="hidden min-w-0 flex-col overflow-x-auto lg:flex">
        <div role="row" className={cn("grid h-[52px] items-center gap-x-4 rounded-control bg-app pr-5", COLS)}>
          <span role="columnheader" className="flex justify-center pl-1">
            <Checkbox size="sm" aria-label={t("checklists.tasks.select.page")} checked={allOnPage ? true : someOnPage ? "indeterminate" : false} onCheckedChange={togglePage} />
          </span>
          {header("name", t("checklists.common.task"))}
          {header("source", t("checklists.tasks.column.source"))}
          {header("assignee", t("checklists.tasks.column.assignee"))}
          {header("about", t("checklists.tasks.column.about"))}
          {header("due", t("checklists.common.dueDate"))}
          {header(null, t("checklists.tasks.column.bot"))}
        </div>
        {loading
          ? Array.from({ length: 6 }, (_, i) => (
              <div key={i} className={cn("grid h-16 items-center gap-x-4 border-b border-line pr-5", COLS)}>
                <Skeleton className="mx-auto size-4 rounded-[5px]" />
                {Array.from({ length: 6 }, (_, j) => (
                  <Skeleton key={j} className={cn("h-3", (i + j) % 2 ? "w-1/2" : "w-3/4")} />
                ))}
              </div>
            ))
          : pageRows.map((row, index) => {
              const isSelected = selected.has(row.id);
              return (
                <div
                  key={row.id}
                  role="row"
                  aria-selected={isSelected}
                  data-task-row={row.id}
                  data-revealed={revealed === row.id || undefined}
                  tabIndex={index === cursor ? 0 : -1}
                  ref={(el) => {
                    if (el) rowRefs.current.set(row.id, el);
                    else rowRefs.current.delete(row.id);
                  }}
                  onFocus={() => setCursor(index)}
                  onClick={() => onOpen(row)}
                  onWheel={(event) => onWheel(row, event.deltaX, event.deltaY)}
                  onMouseLeave={() => setRevealed((r) => (r === row.id ? null : r))}
                  className={cn(
                    "group/row relative grid h-16 cursor-pointer items-center gap-x-4 border-b border-line pr-5 outline-none transition-colors duration-150 ease-out hover:bg-subtle/60 focus-visible:bg-subtle focus-visible:shadow-[inset_3px_0_0_var(--hr-brand)]",
                    COLS,
                    isSelected && "bg-brand-soft/40 hover:bg-brand-soft/60",
                  )}
                >
                  <span role="gridcell" className="flex justify-center pl-1" onClick={(event) => event.stopPropagation()}>
                    <Checkbox
                      size="sm"
                      aria-label={t("checklists.tasks.select.row", { name: row.name })}
                      checked={isSelected}
                      onClick={(event) => {
                        event.preventDefault();
                        toggle(row, event.shiftKey);
                      }}
                    />
                  </span>
                  <span role="gridcell" className="flex min-w-0 flex-col gap-1">
                    <span className={cn("truncate text-xs font-semibold text-ink", row.status !== "open" && "text-ink-2 line-through")}>{row.name}</span>
                    <span className="truncate text-[11px] font-medium text-ink-3">{t("checklists.tasks.row.by", { name: givenBy(row, t) })}</span>
                  </span>
                  <span role="gridcell" className="min-w-0">
                    <Badge tone={SOURCE_TONE[row.source]} caps={false}>
                      {taskSourceLabel(row.source)}
                    </Badge>
                  </span>
                  <span role="gridcell" className="flex min-w-0">
                    <PersonLink id={row.assigneeId} name={row.assigneeName} />
                  </span>
                  <span role="gridcell" className="flex min-w-0">
                    <PersonLink id={row.runEmployeeId} name={row.aboutName} />
                  </span>
                  <span role="gridcell">
                    <Due row={row} />
                  </span>
                  <span role="gridcell" className="min-w-0 truncate">
                    <Bot row={row} />
                  </span>
                  <span
                    aria-label={t("checklists.tasks.row.actions")}
                    className={cn(
                      "pointer-events-none absolute inset-y-0 right-0 flex items-center bg-surface pl-4 pr-4 opacity-0 transition-opacity duration-150 ease-out",
                      "group-hover/row:pointer-events-auto group-hover/row:opacity-100 group-focus-within/row:pointer-events-auto group-focus-within/row:opacity-100 group-data-[revealed]/row:pointer-events-auto group-data-[revealed]/row:opacity-100",
                      isSelected && "bg-brand-soft",
                    )}
                  >
                    <RowActions row={row} canEdit={canEdit} variant="hover" onAct={(input) => act(row, input)} />
                  </span>
                </div>
              );
            })}
      </div>

      {/* phone and tablet: cards */}
      <div className="flex flex-col gap-3 lg:hidden">
        <label className="flex items-center gap-3 px-1 text-xs font-semibold text-ink-2">
          <Checkbox size="sm" checked={allOnPage ? true : someOnPage ? "indeterminate" : false} onCheckedChange={togglePage} aria-label={t("checklists.tasks.select.page")} />
          {t("checklists.tasks.select.page")}
        </label>
        {loading
          ? Array.from({ length: 4 }, (_, i) => <Skeleton key={i} className="h-[104px] w-full rounded-card" />)
          : pageRows.map((row) => {
              const isSelected = selected.has(row.id);
              return (
                <SwipeCard
                  key={row.id}
                  open={revealed === row.id}
                  onOpenChange={(open) => setRevealed(open ? row.id : null)}
                  onSwipeSelect={() => toggle(row, false)}
                  onTap={() => onOpen(row)}
                  actions={<RowActions row={row} canEdit={canEdit} variant="swipe" onAct={(input) => act(row, input)} />}
                >
                  <div data-card-row={row.id} className={cn("flex gap-3 p-4", isSelected && "bg-brand-soft")}>
                    <span className="pt-0.5" onClick={(event) => event.stopPropagation()} onPointerDown={(event) => event.stopPropagation()}>
                      <Checkbox size="md" aria-label={t("checklists.tasks.select.row", { name: row.name })} checked={isSelected} onCheckedChange={() => toggle(row, false)} />
                    </span>
                    <span className="flex min-w-0 flex-1 flex-col gap-2">
                      <span className={cn("text-sm font-semibold leading-5 text-ink", row.status !== "open" && "text-ink-2 line-through")}>{row.name}</span>
                      <span className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
                        <Badge tone={SOURCE_TONE[row.source]} caps={false}>
                          {taskSourceLabel(row.source)}
                        </Badge>
                        <Due row={row} />
                        <Bot row={row} />
                      </span>
                      <span className="flex min-w-0 flex-wrap items-center gap-x-1.5 text-xs font-medium text-ink-2">
                        <span>{t("checklists.tasks.column.assignee")}:</span>
                        <PersonLink id={row.assigneeId} name={row.assigneeName} />
                        {row.aboutName && row.aboutName !== row.assigneeName ? (
                          <>
                            <span className="text-ink-3">·</span>
                            <span>{t("checklists.tasks.column.about")}:</span>
                            <PersonLink id={row.runEmployeeId} name={row.aboutName} />
                          </>
                        ) : null}
                      </span>
                    </span>
                  </div>
                </SwipeCard>
              );
            })}
      </div>

      {!loading && sorted.length > 0 ? (
        <div className="mt-6 flex flex-wrap items-center justify-between gap-4">
          <Pagination page={current} pageCount={pageCount} onPageChange={setPage} />
          <div className="flex items-center gap-4">
            <p className="text-xs font-medium text-ink-2" aria-live="polite">
              {t("common.pagination.showingEntity", { total: sorted.length, from: (current - 1) * size + 1, to: Math.min(sorted.length, current * size), entity: t("common.pagination.entries") })}
            </p>
            <Select
              size="sm"
              side="top"
              align="end"
              aria-label={t("components.table.rowsPerPage")}
              className="w-auto gap-2 text-xs font-semibold"
              value={String(size)}
              onValueChange={(value) => {
                setSize(Number(value));
                setPage(1);
              }}
              options={PAGE_SIZES.map((n) => ({ value: String(n), label: t("common.pagination.pageSize", { size: n }) }))}
            />
          </div>
        </div>
      ) : null}
    </div>
  );
}
