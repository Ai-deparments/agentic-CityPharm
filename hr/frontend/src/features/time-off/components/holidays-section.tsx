// Settings → Holiday (frame 40): list of holidays with edit / delete, "+ New Holiday" opens the drawer (frame 41).
import { useMemo, useState } from "react";
import { Pencil, Plus, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Button, Card, CardHeader, IconButton } from "@/components/ui";
import { ConfirmDialog, DataTable, EmptyState, type DataTableColumn } from "@/components/shared";
import { useT } from "@/i18n";
import { formatDate, formatDateRange } from "@/lib/format";
import { useDeleteHoliday, useHolidays } from "../api/queries";
import type { Holiday } from "../data/types";
import { HolidayDrawer } from "./holiday-drawer";

export function HolidaysSection() {
  const t = useT();
  const holidays = useHolidays();
  const remove = useDeleteHoliday();
  const [drawer, setDrawer] = useState<{ open: boolean; holiday: Holiday | null }>({ open: false, holiday: null });
  const [deleting, setDeleting] = useState<Holiday | null>(null);

  const columns = useMemo<DataTableColumn<Holiday>[]>(
    () => [
      { id: "name", header: t("time-off.holidays.name"), accessor: "name", minWidth: 320 },
      { id: "date", header: t("common.label.date"), accessor: "from", minWidth: 180, cell: (h) => (h.from === h.to ? formatDate(h.from) : formatDateRange(h.from, h.to)) },
      {
        id: "actions",
        header: t("common.label.action"),
        align: "right",
        width: 120,
        cell: (h) => (
          <span className="flex justify-end gap-2">
            <IconButton tone="edit" aria-label={t("time-off.holidays.edit", { name: h.name })} onClick={() => setDrawer({ open: true, holiday: h })}>
              <Pencil />
            </IconButton>
            <IconButton tone="delete" aria-label={t("time-off.holidays.delete", { name: h.name })} onClick={() => setDeleting(h)}>
              <Trash2 />
            </IconButton>
          </span>
        ),
      },
    ],
    [t],
  );

  return (
    <>
      <Card className="flex flex-col gap-6">
        <CardHeader
          title={t("time-off.holidays.title")}
          actions={
            <Button size="sm" leadingIcon={<Plus />} onClick={() => setDrawer({ open: true, holiday: null })}>
              {t("time-off.holidays.new")}
            </Button>
          }
        />
        <DataTable
          aria-label={t("time-off.holidays.title")}
          columns={columns}
          data={holidays.data ?? []}
          loading={holidays.isLoading}
          footer="none"
          empty={
            <EmptyState
              title={t("time-off.holidays.emptyTitle")}
              description={t("time-off.holidays.emptyDescription")}
              action={
                <Button leadingIcon={<Plus />} onClick={() => setDrawer({ open: true, holiday: null })}>
                  {t("time-off.holidays.new")}
                </Button>
              }
            />
          }
        />
      </Card>

      <HolidayDrawer open={drawer.open} onOpenChange={(open) => setDrawer((s) => ({ ...s, open }))} holiday={drawer.holiday} />

      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(open) => !open && setDeleting(null)}
        title={t("time-off.confirm.deleteHolidayTitle")}
        description={deleting ? t("time-off.confirm.deleteHolidayDescription", { name: deleting.name }) : undefined}
        confirmLabel={t("common.confirm.delete")}
        cancelLabel={t("common.confirm.cancel")}
        loading={remove.isPending}
        onConfirm={() => {
          if (!deleting) return;
          remove.mutate(deleting.id, {
            onSuccess: () => {
              toast.success(t("time-off.toast.holidayDeleted"));
              setDeleting(null);
            },
            onError: () => toast.error(t("time-off.toast.holidayDeleteFailed")),
          });
        }}
      />
    </>
  );
}
