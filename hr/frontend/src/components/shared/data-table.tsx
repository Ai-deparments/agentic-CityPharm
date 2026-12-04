import { useEffect, useMemo, useState, type ReactNode } from "react";
import {
  flexRender,
  getCoreRowModel,
  getPaginationRowModel,
  getSortedRowModel,
  useReactTable,
  type ColumnDef,
  type PaginationState,
  type SortingState,
} from "@tanstack/react-table";
import { cn } from "@/lib/cn";
import { useT } from "@/i18n";
import { Checkbox } from "@/components/ui/checkbox";
import { Skeleton } from "@/components/ui/misc";
import { Pagination } from "@/components/ui/pagination";
import { Select } from "@/components/ui/select";
import { EmptyState } from "./empty-state";

export type SortValue = string | number | boolean | Date | null | undefined;

export interface DataTableColumn<T> {
  /** Unique column id (also the sort id). */
  id: string;
  header: ReactNode;
  /** Value used for sorting (and as the default cell text). A key of the row or a function. Without it the column is not sortable. */
  accessor?: keyof T | ((row: T) => SortValue);
  /** Custom cell. Default: the accessor value as text. */
  cell?: (row: T, rowIndex: number) => ReactNode;
  /** Default: true when `accessor` is set. */
  sortable?: boolean;
  align?: "left" | "center" | "right";
  /** Fixed width (px or any CSS width). */
  width?: number | string;
  minWidth?: number;
  /** Class for the body cells of this column. */
  className?: string;
  headerClassName?: string;
}

export interface DataTableSort {
  id: string;
  desc: boolean;
}

export interface DataTableProps<T> {
  columns: readonly DataTableColumn<T>[];
  data: readonly T[];
  /** Default: `row.id` when present, else the row index. */
  getRowId?: (row: T) => string;
  /** Shows skeleton rows instead of data. */
  loading?: boolean;
  /** Number of skeleton rows while loading. Default: the page size (max 8). */
  skeletonRows?: number;
  /** Replaces the default empty state (shown when not loading and there are no rows). */
  empty?: ReactNode;
  onRowClick?: (row: T) => void;

  /** Adds the leading checkbox column. */
  selectable?: boolean;
  selectedIds?: readonly string[];
  onSelectedIdsChange?: (ids: string[]) => void;

  /** full = pages + "Showing…" + "Show N" (default) · pages = numbered pages only · arrows = prev / next only · none */
  footer?: "full" | "pages" | "arrows" | "none";
  /** Rows per page (uncontrolled default 8, as in the reference). */
  defaultPageSize?: number;
  pageSizeOptions?: readonly number[];
  /** Controlled pagination (1-based page). Provide `total` as well when the data is already paged by the api. */
  page?: number;
  onPageChange?: (page: number) => void;
  pageSize?: number;
  onPageSizeChange?: (size: number) => void;
  /** Total row count on the server. When set, `data` is treated as the current page (no client slicing). */
  total?: number;

  defaultSort?: DataTableSort;
  /** Controlled sorting. With `manualSorting` the table does not sort `data` itself. */
  sort?: DataTableSort | null;
  onSortChange?: (sort: DataTableSort | null) => void;
  manualSorting?: boolean;

  /** Minimum table width in px; narrower containers scroll horizontally inside the card. */
  minWidth?: number;
  /** Row height: md 64 (default, two-line name cell) · sm 52 */
  density?: "sm" | "md";
  /** Noun in "50 ta yozuvdan 1–8 ko'rsatilmoqda". Default: `t("common.pagination.entries")`. */
  entityLabel?: string;
  className?: string;
  "aria-label"?: string;
  /** A totals row under the rows, drawn like the header band (column id → cell). Shown only with rows. */
  footerCells?: Readonly<Record<string, ReactNode>>;
}

function SortGlyph({ state }: { state: false | "asc" | "desc" }) {
  return (
    <svg width="8" height="12" viewBox="0 0 8 12" aria-hidden className="shrink-0">
      <path d="M4 0.500 7.200 4.500H0.800z" className={state === "asc" ? "fill-ink" : "fill-line-strong"} />
      <path d="M4 11.500 0.800 7.500h6.400z" className={state === "desc" ? "fill-ink" : "fill-line-strong"} />
    </svg>
  );
}

const hasId = (row: unknown): row is { id: string | number } =>
  typeof row === "object" && row !== null && "id" in row && (typeof row.id === "string" || typeof row.id === "number");

const ALIGN = { left: "text-left", center: "text-center", right: "text-right" } as const;
const JUSTIFY = { left: "justify-start", center: "justify-center", right: "justify-end" } as const;

/** Reference table: gray rounded header band, sortable headers, thin row dividers, pagination footer. Client-side sort and paging are built in. */
export function DataTable<T>({
  columns,
  data,
  getRowId,
  loading = false,
  skeletonRows,
  empty,
  onRowClick,
  selectable = false,
  selectedIds,
  onSelectedIdsChange,
  footer = "full",
  defaultPageSize = 8,
  pageSizeOptions = [8, 16, 24, 48],
  page,
  onPageChange,
  pageSize,
  onPageSizeChange,
  total,
  defaultSort,
  sort,
  onSortChange,
  manualSorting = false,
  minWidth,
  density = "md",
  entityLabel,
  className,
  footerCells,
  ...aria
}: DataTableProps<T>) {
  const t = useT();
  const manualPagination = total !== undefined;
  const paginated = footer !== "none";

  const [innerSort, setInnerSort] = useState<SortingState>(defaultSort ? [defaultSort] : []);
  const [innerPagination, setInnerPagination] = useState<PaginationState>({ pageIndex: 0, pageSize: defaultPageSize });
  const [innerSelected, setInnerSelected] = useState<readonly string[]>([]);

  const sorting: SortingState = sort !== undefined ? (sort ? [sort] : []) : innerSort;
  const pagination: PaginationState = {
    pageIndex: page !== undefined ? page - 1 : innerPagination.pageIndex,
    pageSize: paginated ? (pageSize ?? innerPagination.pageSize) : Math.max(data.length, 1),
  };
  const selected = selectedIds ?? innerSelected;
  const rowSelection = useMemo(() => Object.fromEntries(selected.map((id) => [id, true])), [selected]);

  const columnDefs = useMemo<ColumnDef<T, unknown>[]>(
    () =>
      columns.map((column) => {
        const accessor = column.accessor;
        const read = (row: T): unknown => (accessor === undefined ? undefined : typeof accessor === "function" ? accessor(row) : row[accessor]);
        return {
          id: column.id,
          accessorFn: read,
          header: () => column.header,
          cell: (context) => {
            if (column.cell) return column.cell(context.row.original, context.row.index);
            const value = context.getValue();
            return value === null || value === undefined || value === "" ? "-" : String(value);
          },
          enableSorting: column.sortable ?? accessor !== undefined,
          sortUndefined: "last",
        } satisfies ColumnDef<T, unknown>;
      }),
    [columns],
  );

  const table = useReactTable<T>({
    data: data as T[],
    columns: columnDefs,
    state: { sorting, pagination, rowSelection },
    getRowId: (row, index) => (getRowId ? getRowId(row) : hasId(row) ? String(row.id) : String(index)),
    enableRowSelection: selectable,
    manualPagination,
    manualSorting,
    rowCount: manualPagination ? total : undefined,
    autoResetPageIndex: false,
    enableSortingRemoval: true,
    onSortingChange: (updater) => {
      const next = typeof updater === "function" ? updater(sorting) : updater;
      setInnerSort(next);
      onSortChange?.(next[0] ? { id: next[0].id, desc: next[0].desc } : null);
    },
    onPaginationChange: (updater) => {
      const next = typeof updater === "function" ? updater(pagination) : updater;
      setInnerPagination(next);
      if (next.pageIndex !== pagination.pageIndex) onPageChange?.(next.pageIndex + 1);
      if (next.pageSize !== pagination.pageSize) onPageSizeChange?.(next.pageSize);
    },
    onRowSelectionChange: (updater) => {
      const next = typeof updater === "function" ? updater(rowSelection) : updater;
      const ids = Object.keys(next).filter((id) => next[id]);
      setInnerSelected(ids);
      onSelectedIdsChange?.(ids);
    },
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
    getPaginationRowModel: getPaginationRowModel(),
  });

  const rowTotal = manualPagination ? (total ?? 0) : data.length;
  const pageCount = Math.max(1, Math.ceil(rowTotal / pagination.pageSize));

  // Keep the page in range when filters shrink the data.
  useEffect(() => {
    if (pagination.pageIndex > pageCount - 1) table.setPageIndex(pageCount - 1);
  }, [pageCount, pagination.pageIndex, table]);

  const rows = table.getRowModel().rows;
  const columnById = useMemo(() => new Map(columns.map((column) => [column.id, column])), [columns]);
  const colSpan = columns.length + (selectable ? 1 : 0);
  const rowHeight = density === "md" ? "h-16" : "h-[52px]";
  const first = rowTotal === 0 ? 0 : pagination.pageIndex * pagination.pageSize + 1;
  const last = Math.min(rowTotal, (pagination.pageIndex + 1) * pagination.pageSize);
  const isEmpty = !loading && rows.length === 0;

  return (
    <div className={cn("flex min-w-0 flex-col", className)}>
      <div className="-mx-1 overflow-x-auto px-1">
        <table className="w-full border-separate border-spacing-0 text-left" style={minWidth ? { minWidth } : undefined} {...aria}>
          <thead>
            {table.getHeaderGroups().map((group) => (
              <tr key={group.id}>
                {selectable ? (
                  <th scope="col" className="h-[52px] w-11 rounded-l-control bg-app pl-5 pr-0">
                    <Checkbox
                      size="sm"
                      aria-label={t("components.table.selectAll")}
                      checked={table.getIsAllPageRowsSelected() ? true : table.getIsSomePageRowsSelected() ? "indeterminate" : false}
                      onCheckedChange={(checked) => table.toggleAllPageRowsSelected(checked)}
                    />
                  </th>
                ) : null}
                {group.headers.map((header, index) => {
                  const column = columnById.get(header.column.id);
                  const align = column?.align ?? "left";
                  const sortable = header.column.getCanSort();
                  const sorted = header.column.getIsSorted();
                  const label = flexRender(header.column.columnDef.header, header.getContext());
                  return (
                    <th
                      key={header.id}
                      scope="col"
                      aria-sort={sorted === "asc" ? "ascending" : sorted === "desc" ? "descending" : undefined}
                      style={{ width: column?.width, minWidth: column?.minWidth }}
                      className={cn(
                        "h-[52px] whitespace-nowrap bg-app px-4 text-xs font-semibold text-ink-2",
                        index === 0 && !selectable && "rounded-l-control pl-5",
                        index === 0 && selectable && "pl-3",
                        index === group.headers.length - 1 && "rounded-r-control pr-5",
                        ALIGN[align],
                        column?.headerClassName,
                      )}
                    >
                      {sortable ? (
                        <button
                          type="button"
                          onClick={header.column.getToggleSortingHandler()}
                          className={cn("group/sort flex w-full items-center gap-3 rounded-sm text-xs font-semibold text-ink-2 transition-colors duration-150 hover:text-ink", align === "left" ? "justify-between" : JUSTIFY[align])}
                        >
                          <span>{label}</span>
                          <SortGlyph state={sorted} />
                        </button>
                      ) : (
                        label
                      )}
                    </th>
                  );
                })}
              </tr>
            ))}
          </thead>
          <tbody>
            {loading
              ? Array.from({ length: skeletonRows ?? (paginated ? Math.min(pagination.pageSize, 8) : 5) }, (_, rowIndex) => (
                  <tr key={`skeleton-${rowIndex}`}>
                    {selectable ? (
                      <td className={cn("border-b border-line pl-5", rowHeight)}>
                        <Skeleton className="size-4 rounded-[5px]" />
                      </td>
                    ) : null}
                    {columns.map((column, index) => (
                      <td key={column.id} className={cn("border-b border-line px-4", rowHeight, index === 0 && !selectable && "pl-5")}>
                        <Skeleton className={cn("h-3", (rowIndex + index) % 3 === 0 ? "w-3/4" : (rowIndex + index) % 3 === 1 ? "w-1/2" : "w-2/3")} />
                      </td>
                    ))}
                  </tr>
                ))
              : rows.map((row) => (
                  <tr
                    key={row.id}
                    data-selected={row.getIsSelected() || undefined}
                    onClick={onRowClick ? () => onRowClick(row.original) : undefined}
                    className={cn(
                      "group/row transition-colors duration-150 ease-out hover:bg-subtle/60 data-[selected]:bg-brand-soft/40",
                      onRowClick && "cursor-pointer",
                    )}
                  >
                    {selectable ? (
                      <td className={cn("border-b border-line pl-5 pr-0", rowHeight)} onClick={(event) => event.stopPropagation()}>
                        <Checkbox size="sm" aria-label={t("components.table.selectRow")} checked={row.getIsSelected()} onCheckedChange={(checked) => row.toggleSelected(checked)} />
                      </td>
                    ) : null}
                    {row.getVisibleCells().map((cell, index) => {
                      const column = columnById.get(cell.column.id);
                      return (
                        <td
                          key={cell.id}
                          className={cn(
                            "border-b border-line px-4 text-xs font-medium text-ink",
                            rowHeight,
                            index === 0 && !selectable && "pl-5",
                            index === 0 && selectable && "pl-3",
                            index === row.getVisibleCells().length - 1 && "pr-5",
                            ALIGN[column?.align ?? "left"],
                            column?.className,
                          )}
                        >
                          {flexRender(cell.column.columnDef.cell, cell.getContext())}
                        </td>
                      );
                    })}
                  </tr>
                ))}
            {isEmpty ? (
              <tr>
                <td colSpan={colSpan} className="px-4 py-12">
                  {empty ?? <EmptyState size="sm" title={t("components.table.emptyTitle")} description={t("components.table.emptyDescription")} />}
                </td>
              </tr>
            ) : null}
          </tbody>
          {footerCells && !loading && rows.length > 0 ? (
            <tfoot>
              <tr>
                {selectable ? <td className="h-[52px] rounded-l-control bg-app pl-5" /> : null}
                {columns.map((column, index) => (
                  <td
                    key={column.id}
                    className={cn(
                      "h-[52px] whitespace-nowrap bg-app px-4 text-xs font-semibold text-ink",
                      index === 0 && !selectable && "rounded-l-control pl-5",
                      index === 0 && selectable && "pl-3",
                      index === columns.length - 1 && "rounded-r-control pr-5",
                      ALIGN[column.align ?? "left"],
                      column.headerClassName,
                    )}
                  >
                    {footerCells[column.id] ?? null}
                  </td>
                ))}
              </tr>
            </tfoot>
          ) : null}
        </table>
      </div>

      {paginated && !isEmpty ? (
        <div className="mt-6 flex flex-wrap items-center justify-between gap-4">
          <Pagination page={pagination.pageIndex + 1} pageCount={pageCount} onPageChange={(next) => table.setPageIndex(next - 1)} arrowsOnly={footer === "arrows"} />
          {footer === "full" ? (
            <div className="flex items-center gap-4">
              <p className="text-xs font-medium text-ink-2" aria-live="polite">
                {t("common.pagination.showingEntity", { total: rowTotal, from: first, to: last, entity: entityLabel ?? t("common.pagination.entries") })}
              </p>
              <Select
                size="sm"
                side="top"
                align="end"
                aria-label={t("components.table.rowsPerPage")}
                className="w-auto gap-2 text-xs font-semibold"
                value={String(pagination.pageSize)}
                onValueChange={(value) => table.setPagination({ pageIndex: 0, pageSize: Number(value) })}
                options={Array.from(new Set([...pageSizeOptions, pagination.pageSize]))
                  .sort((a, b) => a - b)
                  .map((size) => ({ value: String(size), label: t("common.pagination.pageSize", { size }) }))}
              />
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
