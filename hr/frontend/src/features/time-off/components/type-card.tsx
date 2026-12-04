// One "type" card of Types & Policies (frame 42): name + PAID/UNPAID badge, toggle, kebab, nested policy table.
import { useMemo } from "react";
import { MoreVertical, Pencil, Plus, Trash2 } from "lucide-react";
import { toast } from "sonner";
import {
  Badge,
  Card,
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
  IconButton,
  Switch,
} from "@/components/ui";
import { DataTable, EmptyState, fromOdooLive, SourceBadge, type DataTableColumn } from "@/components/shared";
import { tEnum, useT } from "@/i18n";
import { useUpdateLeaveType } from "../api/queries";
import type { LeavePolicy, LeaveType } from "../data/types";

interface TypeCardProps {
  type: LeaveType;
  policies: readonly LeavePolicy[];
  onEditType: (type: LeaveType) => void;
  onDeleteType: (type: LeaveType) => void;
  onAddPolicy: (type: LeaveType) => void;
  onEditPolicy: (policy: LeavePolicy) => void;
  onDeletePolicy: (policy: LeavePolicy) => void;
}

export function TypeCard({ type, policies, onEditType, onDeleteType, onAddPolicy, onEditPolicy, onDeletePolicy }: TypeCardProps) {
  const t = useT();
  const update = useUpdateLeaveType();

  const columns = useMemo<DataTableColumn<LeavePolicy>[]>(
    () => [
      { id: "name", header: t("time-off.types.policyName"), accessor: "name", sortable: false, minWidth: 160 },
      { id: "description", header: t("common.label.description"), accessor: "description", sortable: false, minWidth: 160, cell: (p) => p.description || "-" },
      { id: "eligibility", header: t("time-off.types.eligibility"), accessor: "eligibility", sortable: false, minWidth: 200 },
      {
        id: "actions",
        header: t("common.label.action"),
        align: "right",
        width: 120,
        cell: (p) => (
          <span className="flex justify-end gap-2">
            <IconButton tone="edit" aria-label={t("time-off.types.editPolicy", { name: p.name })} onClick={() => onEditPolicy(p)}>
              <Pencil />
            </IconButton>
            <IconButton tone="delete" aria-label={t("time-off.types.deletePolicy", { name: p.name })} onClick={() => onDeletePolicy(p)}>
              <Trash2 />
            </IconButton>
          </span>
        ),
      },
    ],
    [onEditPolicy, onDeletePolicy, t],
  );

  const toggle = (enabled: boolean) =>
    update.mutate(
      { id: type.id, input: { enabled } },
      {
        onSuccess: () => toast.success(enabled ? t("time-off.toast.typeEnabled", { name: type.name }) : t("time-off.toast.typeDisabled", { name: type.name })),
        onError: () => toast.error(t("time-off.toast.typeToggleFailed", { name: type.name })),
      },
    );

  return (
    <Card variant="bordered" className="flex flex-col gap-5">
      <div className="flex items-center gap-3">
        <h3 className={type.enabled ? "text-xl font-semibold text-ink" : "text-xl font-semibold text-ink-3"}>{type.name}</h3>
        <Badge tone="neutral" size="sm">
          {tEnum("time-off.paid", type.paid ? "paid" : "unpaid")}
        </Badge>
        <SourceBadge mark={type} />
        <div className="ml-auto flex items-center gap-2">
          <Switch aria-label={t("time-off.types.enable", { name: type.name })} checked={type.enabled} onCheckedChange={toggle} disabled={update.isPending} />
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <IconButton variant="ghost" size="md" aria-label={t("time-off.types.actions", { name: type.name })}>
                <MoreVertical />
              </IconButton>
            </DropdownMenuTrigger>
            <DropdownMenuContent>
              <DropdownMenuItem icon={<Pencil />} onSelect={() => onEditType(type)}>
                {t("time-off.types.editType")}
              </DropdownMenuItem>
              <DropdownMenuItem icon={<Plus />} onSelect={() => onAddPolicy(type)}>
                {t("time-off.types.addPolicy")}
              </DropdownMenuItem>
              <DropdownMenuSeparator />
              <DropdownMenuItem icon={<Trash2 />} tone="danger" onSelect={() => onDeleteType(type)} disabled={fromOdooLive(type)}>
                {fromOdooLive(type) ? t("common.source.deleteInOdoo") : t("time-off.types.deleteType")}
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      </div>
      <DataTable
        aria-label={t("time-off.types.policies", { name: type.name })}
        columns={columns}
        data={policies}
        footer="none"
        density="sm"
        empty={<EmptyState size="sm" illustration={false} title={t("time-off.types.noPolicyTitle")} description={t("time-off.types.noPolicyDescription", { name: type.name })} />}
      />
    </Card>
  );
}
