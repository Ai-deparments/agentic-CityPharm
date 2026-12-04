// Frame 51: "Joylashuv va siyosat" — one bordered key/value card per office with a kebab (Tahrirlash / O'chirish).
import { useState } from "react";
import { MoreVertical, Pencil, Plus, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Button, Card, CardHeader, DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger, IconButton, Skeleton } from "@/components/ui";
import { ConfirmDialog, EmptyState, KeyValueGrid } from "@/components/shared";
import { tEnum, useT } from "@/i18n";
import { formatNumber } from "@/lib/format";
import { useLocations, useRemoveLocation, useSaveLocation } from "../api/hooks";
import type { AttendanceLocation } from "../data/types";
import { LocationDrawer } from "./location-drawer";

export function LocationPolicySection() {
  const t = useT();
  const { data, isLoading } = useLocations();
  const save = useSaveLocation();
  const remove = useRemoveLocation();
  const [editing, setEditing] = useState<{ open: boolean; location: AttendanceLocation | null }>({ open: false, location: null });
  const [deleting, setDeleting] = useState<AttendanceLocation | null>(null);

  const locations = data ?? [];

  return (
    <Card padding="lg" className="flex flex-col gap-6">
      <CardHeader title={t("attendance.settings.section.location")} />
      {isLoading ? (
        <Card variant="bordered" className="flex flex-col gap-5">
          <Skeleton className="h-4 w-40" />
          {Array.from({ length: 6 }, (_, i) => (
            <div key={i} className="flex gap-8">
              <Skeleton className="h-3 w-32" />
              <Skeleton className="h-3 w-56" />
            </div>
          ))}
        </Card>
      ) : locations.length === 0 ? (
        <EmptyState
          framed
          title={t("attendance.location.emptyTitle")}
          description={t("attendance.location.emptyDescription")}
          action={
            <Button leadingIcon={<Plus />} onClick={() => setEditing({ open: true, location: null })}>
              {t("attendance.location.add")}
            </Button>
          }
        />
      ) : (
        locations.map((location) => (
          <Card key={location.id} variant="bordered" padding="none" className="px-7 pb-7 pt-6">
            <div className="flex items-center justify-between gap-4 border-b border-line pb-5">
              <h3 className="text-xl font-semibold text-ink">{location.name}</h3>
              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <IconButton variant="ghost" size="md" aria-label={t("attendance.row.actionsFor", { name: location.name })}>
                    <MoreVertical />
                  </IconButton>
                </DropdownMenuTrigger>
                <DropdownMenuContent>
                  <DropdownMenuItem icon={<Pencil />} onSelect={() => setEditing({ open: true, location })}>
                    {t("common.action.edit")}
                  </DropdownMenuItem>
                  <DropdownMenuSeparator />
                  <DropdownMenuItem icon={<Trash2 />} tone="danger" onSelect={() => setDeleting(location)}>
                    {t("common.action.delete")}
                  </DropdownMenuItem>
                </DropdownMenuContent>
              </DropdownMenu>
            </div>
            <KeyValueGrid
              className="mt-6 gap-y-5"
              columns={1}
              labelWidth={240}
              items={[
                { label: t("attendance.location.devices"), value: location.devices.map((d) => tEnum("attendance.device", d)).join(", ") },
                { label: t("attendance.location.qrCode"), value: location.qrCode ? t("common.label.yes") : t("common.label.no") },
                { label: t("attendance.location.geofencing"), value: location.geofencing ? t("common.status.active") : t("common.status.inactive") },
                { label: t("attendance.location.address"), value: location.address },
                { label: t("attendance.location.radius"), value: t("attendance.location.radiusValue", { km: formatNumber(location.radiusKm) }) },
                { label: t("attendance.location.policy"), value: tEnum("attendance.policy", location.policy) },
              ]}
            />
          </Card>
        ))
      )}

      <LocationDrawer
        open={editing.open}
        location={editing.location}
        loading={save.isPending}
        onOpenChange={(open) => setEditing((s) => ({ ...s, open }))}
        onSave={(input) =>
          save.mutate(
            { id: editing.location?.id ?? null, input },
            {
              onSuccess: () => {
                setEditing({ open: false, location: null });
                toast.success(editing.location ? t("attendance.location.updated") : t("attendance.location.added"), { description: `${input.name} · ${tEnum("attendance.policy", input.policy)}` });
              },
              onError: (error) => toast.error(t("attendance.location.saveError"), { description: error.message }),
            },
          )
        }
      />
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(open) => !open && setDeleting(null)}
        title={t("attendance.location.deleteTitle")}
        description={t("attendance.location.deleteDescription", { name: deleting?.name ?? t("attendance.location.thisLocation") })}
        loading={remove.isPending}
        onConfirm={() =>
          deleting &&
          remove.mutate(deleting.id, {
            onSuccess: () => {
              setDeleting(null);
              toast.success(t("attendance.location.deleted"));
            },
            onError: (error) => toast.error(t("attendance.location.deleteError"), { description: error.message }),
          })
        }
      />
    </Card>
  );
}
