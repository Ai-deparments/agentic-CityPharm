// Small read-only table used inside the detail accordions (reference frame 55: gray header bar + thin divider rows).
import type { ReactNode } from "react";
import { cn } from "@/lib/cn";
import { t } from "@/i18n";

export interface MiniTableColumn<T> {
  id: string;
  header: ReactNode;
  cell: (row: T) => ReactNode;
  align?: "left" | "right";
  width?: string;
}

interface MiniTableProps<T> {
  columns: readonly MiniTableColumn<T>[];
  rows: readonly T[];
  rowKey: (row: T, index: number) => string;
  emptyLabel?: string;
  className?: string;
}

export function MiniTable<T>({ columns, rows, rowKey, emptyLabel, className }: MiniTableProps<T>) {
  const emptyText = emptyLabel ?? t("payroll.detail.emptyTable");
  return (
    <div className={cn("overflow-x-auto", className)}>
      <table className="w-full border-separate border-spacing-0 text-left">
        <thead>
          <tr>
            {columns.map((column, index) => (
              <th
                key={column.id}
                scope="col"
                style={{ width: column.width }}
                className={cn(
                  "h-12 whitespace-nowrap bg-app px-4 text-xs font-semibold text-ink-2",
                  index === 0 && "rounded-l-control",
                  index === columns.length - 1 && "rounded-r-control",
                  column.align === "right" && "text-right",
                )}
              >
                {column.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.length === 0 ? (
            <tr>
              <td colSpan={columns.length} className="h-[52px] px-4 text-xs font-medium text-ink-3">
                {emptyText}
              </td>
            </tr>
          ) : (
            rows.map((row, rowIndex) => (
              <tr key={rowKey(row, rowIndex)}>
                {columns.map((column) => (
                  <td
                    key={column.id}
                    className={cn(
                      "h-[52px] px-4 text-xs font-medium text-ink",
                      rowIndex < rows.length - 1 && "border-b border-line",
                      column.align === "right" && "text-right",
                    )}
                  >
                    {column.cell(row)}
                  </td>
                ))}
              </tr>
            ))
          )}
        </tbody>
      </table>
    </div>
  );
}
