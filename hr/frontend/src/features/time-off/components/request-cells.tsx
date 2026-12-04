// Small building blocks shared by every request table: status badge, attachment cell, the 3-field filter row.
import { FileText } from "lucide-react";
import { toast } from "sonner";
import { Badge, DateRangePicker, Select, type SelectOption } from "@/components/ui";
import { FilterBar, FilterItem } from "@/components/shared";
import { t, tEnum } from "@/i18n";
import { cn } from "@/lib/cn";
import { REQUEST_STATUSES, REQUEST_STATUS_TONE, type DateRange, type LeaveType, type RequestStatus } from "../data/types";

/** Uzbek label of a request status (enum values never change). */
export const statusLabel = (status: RequestStatus) => tEnum("time-off.status", status);

export function RequestStatusBadge({ status }: { status: RequestStatus }) {
  return (
    <Badge tone={REQUEST_STATUS_TONE[status]} fixed>
      {statusLabel(status)}
    </Badge>
  );
}

/** "File.pdf" + file glyph, as drawn on every row of frames 32 / 36. The glyph is a download button when a file exists. */
export function AttachmentCell({ name, className }: { name: string | null; className?: string }) {
  return (
    <span className={cn("flex items-center justify-between gap-3", className)}>
      <span className="truncate">{name ?? "-"}</span>
      {name ? (
        <button
          type="button"
          aria-label={t("time-off.list.downloadAttachment", { name })}
          onClick={(event) => {
            event.stopPropagation();
            toast.success(t("time-off.toast.downloading", { name }));
          }}
          className="grid size-6 shrink-0 place-items-center rounded-sm text-icon transition-colors duration-150 hover:bg-subtle hover:text-ink"
        >
          <FileText className="size-4" strokeWidth={1.5} />
        </button>
      ) : (
        <FileText className="size-4 shrink-0 text-line-strong" strokeWidth={1.5} aria-hidden />
      )}
    </span>
  );
}

export interface RequestFilterValue {
  range: DateRange | null;
  typeId: string;
  status: RequestStatus | "";
}

export const statusOptions = (): SelectOption<RequestStatus | "">[] => [
  { value: "", label: t("common.label.allStatus") },
  ...REQUEST_STATUSES.map((status) => ({ value: status, label: statusLabel(status) })),
];

export const typeOptions = (types: readonly LeaveType[] | undefined, allLabel = t("common.label.allTypes")): SelectOption[] => [
  { value: "", label: allLabel },
  ...(types ?? []).map((type) => ({ value: type.id, label: type.name })),
];

interface RequestFiltersProps {
  value: RequestFilterValue;
  onChange: (value: RequestFilterValue) => void;
  types: readonly LeaveType[] | undefined;
  /** Hides the status select (Balance History row). */
  withStatus?: boolean;
  className?: string;
}

/** Date range · All Type · All Status — three equal fields (frames 32, 36, 38). */
export function RequestFilters({ value, onChange, types, withStatus = true, className }: RequestFiltersProps) {
  return (
    <FilterBar className={className}>
      <FilterItem grow>
        <DateRangePicker aria-label={t("common.date.dateRange")} value={value.range} onChange={(range) => onChange({ ...value, range })} />
      </FilterItem>
      <FilterItem grow>
        <Select aria-label={t("time-off.filter.type")} options={typeOptions(types)} value={value.typeId} onValueChange={(typeId) => onChange({ ...value, typeId })} />
      </FilterItem>
      {withStatus ? (
        <FilterItem grow>
          <Select aria-label={t("time-off.filter.status")} options={statusOptions()} value={value.status} onValueChange={(status) => onChange({ ...value, status })} />
        </FilterItem>
      ) : null}
    </FilterBar>
  );
}
