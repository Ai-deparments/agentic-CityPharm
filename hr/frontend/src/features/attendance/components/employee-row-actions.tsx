// Blue kebab on Team / Employee Attendance rows (frames 48, 49). The menu itself has no reference: view details + approve.
import { CircleCheck, Eye, MoreVertical } from "lucide-react";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger, IconButton } from "@/components/ui";
import { useT } from "@/i18n";
import type { EmployeeAttendanceRow } from "../data/types";

export interface EmployeeRowActionsProps {
  row: EmployeeAttendanceRow;
  name: string;
  onView: (row: EmployeeAttendanceRow) => void;
  onApprove: (row: EmployeeAttendanceRow) => void;
}

export function EmployeeRowActions({ row, name, onView, onApprove }: EmployeeRowActionsProps) {
  const t = useT();
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <IconButton tone="edit" aria-label={t("attendance.row.actionsFor", { name })}>
          <MoreVertical />
        </IconButton>
      </DropdownMenuTrigger>
      <DropdownMenuContent>
        <DropdownMenuItem icon={<Eye />} onSelect={() => onView(row)}>
          {t("attendance.row.viewDetails")}
        </DropdownMenuItem>
        <DropdownMenuItem icon={<CircleCheck />} disabled={row.status !== "PENDING"} onSelect={() => onApprove(row)}>
          {t("attendance.row.approve")}
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
