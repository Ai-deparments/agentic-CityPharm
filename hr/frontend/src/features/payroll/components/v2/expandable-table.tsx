// A table in the DataTable look (gray header band, thin dividers) whose rows can open a detail row underneath
// (payslip lines, lateness days, repayment history). Client-side paging when the list is long.
import { Fragment, useEffect, useMemo, useState, type ReactNode } from "react";
import { ChevronRight } from "lucide-react";
import { cn } from "@/lib/cn";
import { useT } from "@/i18n";
import { Skeleton } from "@/components/ui/misc";
import { Pagination } from "@/components/ui/pagination";
import { EmptyState } from "@/components/shared/empty-state";

export interface ExpandableColumn<T> {
  id: string;
  header: ReactNode;
  cell: (row: T) => ReactNode;
  align?: "left" | "right" | "center";
  minWidth?: number;
  width?: number | string;
  className?: string;
}

export interface ExpandableTableProps<T> {
  columns: readonly ExpandableColumn<T>[];
  rows: readonly T[];
  rowKey: (row: T) => string;
  /** Content of the detail row. Rows for which `canExpand` is false get no toggle. */
  renderExpanded?: (row: T) => ReactNode;
  canExpand?: (row: T) => boolean;
  /** Accessible name of a row's toggle, e.g. "Show lines: Aziz Karimov". */
  expandLabel?: (row: T) => string;
  onRowClick?: (row: T) => void;
  loading?: boolean;
  empty?: ReactNode;
  minWidth?: number;
  pageSize?: number;
  className?: string;
  "aria-label"?: string;
}

const ALIGN = { left: "text-left", center: "text-center", right: "text-right" } as const;

export function ExpandableTable<T>({
  columns,
  rows,
  rowKey,
  renderExpanded,
  canExpand,
  expandLabel,
  onRowClick,
  loading = false,
  empty,
  minWidth,
  pageSize = 20,
  className,
  ...aria
}: ExpandableTableProps<T>) {
  const t = useT();
  const [open, setOpen] = useState<ReadonlySet<string>>(new Set());
  const [page, setPage] = useState(1);
  const expandable = Boolean(renderExpanded);
  const pageCount = Math.max(1, Math.ceil(rows.length / pageSize));

  useEffect(() => {
    if (page > pageCount) setPage(pageCount);
  }, [page, pageCount]);

  const visible = useMemo(() => rows.slice((page - 1) * pageSize, page * pageSize), [rows, page, pageSize]);
  const colSpan = columns.length + (expandable ? 1 : 0);

  const toggle = (key: string) =>
    setOpen((current) => {
      const next = new Set(current);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });

  return (
    <div className={cn("flex min-w-0 flex-col", className)}>
      <div className="-mx-1 overflow-x-auto px-1">
        <table className="w-full border-separate border-spacing-0 text-left" style={minWidth ? { minWidth } : undefined} {...aria}>
          <thead>
            <tr>
              {expandable ? <th scope="col" className="h-[52px] w-12 rounded-l-control bg-app pl-3" aria-label={t("payrollV2.table.details")} /> : null}
              {columns.map((column, index) => (
                <th
                  key={column.id}
                  scope="col"
                  style={{ width: column.width, minWidth: column.minWidth }}
                  className={cn(
                    "h-[52px] whitespace-nowrap bg-app px-4 text-xs font-semibold text-ink-2",
                    index === 0 && !expandable && "rounded-l-control pl-5",
                    index === columns.length - 1 && "rounded-r-control pr-5",
                    ALIGN[column.align ?? "left"],
                  )}
                >
                  {column.header}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {loading
              ? Array.from({ length: 4 }, (_, rowIndex) => (
                  <tr key={`skeleton-${rowIndex}`}>
                    {expandable ? <td className="h-[52px] border-b border-line pl-3" /> : null}
                    {columns.map((column, index) => (
                      <td key={column.id} className={cn("h-[52px] border-b border-line px-4", index === 0 && !expandable && "pl-5")}>
                        <Skeleton className={cn("h-3", (rowIndex + index) % 2 === 0 ? "w-2/3" : "w-1/2")} />
                      </td>
                    ))}
                  </tr>
                ))
              : visible.map((row) => {
                  const key = rowKey(row);
                  const can = expandable && (canExpand ? canExpand(row) : true);
                  const isOpen = can && open.has(key);
                  const detailId = `row-detail-${key}`;
                  return (
                    <Fragment key={key}>
                      <tr
                        onClick={onRowClick ? () => onRowClick(row) : undefined}
                        className={cn("transition-colors duration-150 ease-out hover:bg-subtle/60", onRowClick && "cursor-pointer", isOpen && "bg-subtle/40")}
                      >
                        {expandable ? (
                          <td className="h-[52px] border-b border-line pl-3" onClick={(event) => event.stopPropagation()}>
                            {can ? (
                              <button
                                type="button"
                                aria-expanded={isOpen}
                                aria-controls={isOpen ? detailId : undefined}
                                aria-label={expandLabel ? expandLabel(row) : t("payrollV2.table.toggleDetails")}
                                title={expandLabel ? expandLabel(row) : t("payrollV2.table.toggleDetails")}
                                onClick={() => toggle(key)}
                                className="grid size-8 place-items-center rounded-sm text-ink-2 transition-colors duration-150 hover:bg-subtle hover:text-ink focus-visible:outline-2 focus-visible:outline-brand"
                              >
                                <ChevronRight className={cn("size-4 transition-transform duration-200 ease-out", isOpen && "rotate-90")} aria-hidden />
                              </button>
                            ) : null}
                          </td>
                        ) : null}
                        {columns.map((column, index) => (
                          <td
                            key={column.id}
                            className={cn(
                              "h-[52px] border-b border-line px-4 py-2 text-xs font-medium text-ink",
                              index === 0 && !expandable && "pl-5",
                              index === columns.length - 1 && "pr-5",
                              ALIGN[column.align ?? "left"],
                              column.className,
                            )}
                          >
                            {column.cell(row)}
                          </td>
                        ))}
                      </tr>
                      {isOpen && renderExpanded ? (
                        <tr id={detailId}>
                          <td colSpan={colSpan} className="border-b border-line bg-app/50 px-5 py-4">
                            {renderExpanded(row)}
                          </td>
                        </tr>
                      ) : null}
                    </Fragment>
                  );
                })}
            {!loading && rows.length === 0 ? (
              <tr>
                <td colSpan={colSpan} className="px-4 py-10">
                  {empty ?? <EmptyState size="sm" title={t("payrollV2.table.emptyTitle")} />}
                </td>
              </tr>
            ) : null}
          </tbody>
        </table>
      </div>
      {!loading && pageCount > 1 ? (
        <div className="mt-5 flex flex-wrap items-center justify-between gap-4">
          <Pagination page={page} pageCount={pageCount} onPageChange={setPage} />
          <p className="text-xs font-medium text-ink-2" aria-live="polite">
            {t("payrollV2.table.showing", { from: (page - 1) * pageSize + 1, to: Math.min(rows.length, page * pageSize), total: rows.length })}
          </p>
        </div>
      ) : null}
    </div>
  );
}
