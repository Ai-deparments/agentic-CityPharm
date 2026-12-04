// Inline status badge with a chevron: opens the same "subtle row + green check" menu as the filters.
import { ChevronDown } from "lucide-react";
import { toast } from "sonner";
import type { EmployeeStatus } from "@/data/people";
import { tEnum, useT } from "@/i18n";
import { cn } from "@/lib/cn";
import { Badge, DropdownMenu, DropdownMenuContent, DropdownMenuRadioGroup, DropdownMenuRadioItem, DropdownMenuTrigger, type BadgeTone } from "@/components/ui";
import { useSetEmployeeStatus } from "../api/hooks";
import { STATUS_OPTIONS } from "../data/types";

export const STATUS_TONE: Record<EmployeeStatus, BadgeTone> = {
  ACTIVE: "success",
  ON_BOARDING: "warn",
  PROBATION: "violet",
  ON_LEAVE: "danger",
};

export interface StatusMenuProps {
  employeeId: string;
  employeeName: string;
  status: EmployeeStatus;
  /** Centre the badge (profile card). */
  className?: string;
}

export function StatusMenu({ employeeId, employeeName, status, className }: StatusMenuProps) {
  const t = useT();
  const mutation = useSetEmployeeStatus();
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button
          type="button"
          aria-label={t("employees.status.changeAria", { name: employeeName })}
          disabled={mutation.isPending}
          className={cn(
            "group/status inline-flex items-center gap-2.5 rounded-sm outline-none transition-opacity duration-150 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand disabled:opacity-60",
            className,
          )}
        >
          <Badge tone={STATUS_TONE[status]} fixed>
            {tEnum("common.employeeStatus", status)}
          </Badge>
          <ChevronDown className="size-3.5 text-ink-3 transition-transform duration-200 group-data-[state=open]/status:rotate-180" strokeWidth={2} aria-hidden />
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="min-w-[180px]">
        <DropdownMenuRadioGroup
          value={status}
          onValueChange={(value) => {
            const next = value as EmployeeStatus;
            if (next === status) return;
            mutation.mutate(
              { id: employeeId, status: next },
              {
                onSuccess: () => toast.success(t("employees.toast.statusChanged", { name: employeeName, status: tEnum("common.employeeStatus", next) })),
                onError: () => toast.error(t("employees.toast.statusError")),
              },
            );
          }}
        >
          {STATUS_OPTIONS.filter((option) => option.value !== "").map((option) => (
            <DropdownMenuRadioItem key={option.value} value={option.value}>
              {option.label}
            </DropdownMenuRadioItem>
          ))}
        </DropdownMenuRadioGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
