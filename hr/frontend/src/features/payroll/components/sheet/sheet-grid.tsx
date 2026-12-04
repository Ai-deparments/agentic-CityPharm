// The payroll month's grid (owner 26.11: «ish haqi jadvalining dizayni»): its own scroll box so the head stays on top,
// the name on the left and «Qoʻlga» on the right while the money in between scrolls, and the totals row stays at the
// bottom. Shadows on the pinned edges appear only when something is hidden behind them. Money is right-aligned with
// grouped digits (the cells come formatted from the page; nothing is counted here). Sorting is the page's own
// accessor, as the cabinet's DataTable does it.
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import type { DataTableColumn } from "@/components/shared";
import { cn } from "@/lib/cn";

type Sort = { id: string; dir: "asc" | "desc" } | null;

function valueOf<T>(c: DataTableColumn<T>, row: T): unknown {
  const a = c.accessor;
  return typeof a === "function" ? a(row) : a === undefined ? undefined : row[a];
}

function SortMark({ state }: { state: "asc" | "desc" | false }) {
  return (
    <svg width="8" height="12" viewBox="0 0 8 12" aria-hidden className="shrink-0">
      <path d="M4 0.5 7.2 4.5H0.8z" className={state === "asc" ? "fill-ink" : "fill-line-strong"} />
      <path d="M4 11.5 0.8 7.5h6.4z" className={state === "desc" ? "fill-ink" : "fill-line-strong"} />
    </svg>
  );
}

export function SheetGrid<T>({
  columns,
  rows,
  rowId,
  footer,
  pinLeft,
  pinRight,
  ariaLabel,
}: {
  columns: DataTableColumn<T>[];
  rows: readonly T[];
  rowId: (row: T) => string;
  footer?: Readonly<Record<string, ReactNode>>;
  pinLeft: string;
  pinRight?: string;
  ariaLabel: string;
}) {
  const box = useRef<HTMLDivElement | null>(null);
  const [edges, setEdges] = useState({ left: false, right: false });
  const [sort, setSort] = useState<Sort>(null);

  const measure = useCallback(() => {
    const el = box.current;
    if (!el) return;
    setEdges({ left: el.scrollLeft > 2, right: el.scrollLeft + el.clientWidth < el.scrollWidth - 2 });
  }, []);
  useEffect(() => {
    measure();
    const el = box.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, [measure, columns.length, rows.length]);

  const sorted = useMemo(() => {
    if (!sort) return rows;
    const col = columns.find((c) => c.id === sort.id);
    if (!col?.accessor) return rows;
    const out = [...rows].sort((a, b) => {
      const x = valueOf(col, a), y = valueOf(col, b);
      if (x === y) return 0;
      if (x === null || x === undefined) return 1;
      if (y === null || y === undefined) return -1;
      return typeof x === "number" && typeof y === "number" ? x - y : String(x).localeCompare(String(y), undefined, { numeric: true });
    });
    return sort.dir === "desc" ? out.reverse() : out;
  }, [rows, columns, sort]);

  const toggle = (id: string) =>
    setSort((s) => (!s || s.id !== id ? { id, dir: "asc" } : s.dir === "asc" ? { id, dir: "desc" } : null));

  const pin = (id: string, part: "head" | "body" | "foot") => {
    if (id === pinLeft) {
      return cn(
        "sticky left-0",
        part === "head" ? "z-[4]" : "z-[2]",
        "transition-shadow duration-200",
        edges.left && "shadow-[8px_0_10px_-8px_rgba(10,14,26,0.16)]",
      );
    }
    if (pinRight && id === pinRight) {
      return cn(
        "sticky right-0 border-l border-line",
        part === "head" ? "z-[4]" : "z-[2]",
        "transition-shadow duration-200",
        edges.right && "shadow-[-8px_0_10px_-8px_rgba(10,14,26,0.16)]",
      );
    }
    return "";
  };

  const align = (c: DataTableColumn<T>) => (c.align === "right" ? "text-right" : c.align === "center" ? "text-center" : "text-left");

  return (
    <div
      ref={box}
      onScroll={measure}
      className="relative -mx-1 overflow-auto overscroll-x-contain rounded-2xl border border-line sm:mx-0 sm:max-h-[min(74vh,calc(100dvh-160px))]"
    >
      <table aria-label={ariaLabel} className="w-full min-w-max border-separate border-spacing-0 text-left text-[13px]">
        <thead>
          <tr>
            {columns.map((c) => {
              const state = sort?.id === c.id ? sort.dir : false;
              const sortable = c.sortable !== false && Boolean(c.accessor);
              return (
                <th
                  key={c.id}
                  scope="col"
                  aria-sort={state === "asc" ? "ascending" : state === "desc" ? "descending" : undefined}
                  style={c.minWidth ? { minWidth: c.minWidth } : undefined}
                  className={cn(
                    "sticky top-0 z-[3] h-11 border-b border-line bg-subtle px-2.5 text-xs font-semibold text-ink-2",
                    align(c),
                    c.id === pinLeft && "pl-4",
                    pin(c.id, "head"),
                    c.headerClassName,
                  )}
                >
                  {sortable ? (
                    <button
                      type="button"
                      onClick={() => toggle(c.id)}
                      className={cn("inline-flex items-center gap-1.5 rounded-sm transition-colors duration-150 hover:text-ink", c.align !== "right" && "flex-row-reverse")}
                    >
                      <SortMark state={state} />
                      {c.header}
                    </button>
                  ) : (
                    c.header
                  )}
                </th>
              );
            })}
          </tr>
        </thead>
        <tbody>
          {sorted.map((row, index) => (
            <tr key={rowId(row)} className="group/row">
              {columns.map((c) => (
                <td
                  key={c.id}
                  className={cn(
                    "h-[54px] border-b border-line bg-surface px-2.5 align-middle transition-colors duration-150 [@media(hover:hover)]:group-hover/row:bg-subtle",
                    align(c),
                    c.id === pinLeft && "pl-4",
                    pin(c.id, "body"),
                    c.className,
                  )}
                >
                  {c.cell ? c.cell(row, index) : String(valueOf(c, row) ?? "")}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
        {footer ? (
          <tfoot>
            <tr>
              {columns.map((c) => (
                <td
                  key={c.id}
                  className={cn(
                    "sticky bottom-0 z-[3] h-12 border-t-2 border-line-strong bg-[var(--hr-brand-soft)] px-2.5 text-[13px] font-bold tabular-nums text-ink",
                    align(c),
                    c.id === pinLeft && "pl-4",
                    pin(c.id, "foot"),
                    c.id === pinLeft || (pinRight && c.id === pinRight) ? "z-[4]" : "",
                    c.className?.includes("whitespace-nowrap") && "whitespace-nowrap",
                  )}
                >
                  {footer[c.id] ?? null}
                </td>
              ))}
            </tr>
          </tfoot>
        ) : null}
      </table>
    </div>
  );
}
