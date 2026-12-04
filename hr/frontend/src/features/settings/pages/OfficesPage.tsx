import { useState } from "react";
import { toast } from "sonner";
import { t, tEnum, useT } from "@/i18n";
import { formatInteger } from "@/lib/format";
import { Building2, MoreVertical, Pencil, Plus, Star, Trash2 } from "lucide-react";
import {
  Badge,
  Button,
  Card,
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
  IconButton,
  Switch,
} from "@/components/ui";
import { ConfirmDialog, EmptyState, fromOdooLive, KeyValueGrid, SourceBadge } from "@/components/shared";
import { useOfficeMutations, useOffices } from "../api/queries";
import type { Office } from "../data/types";
import { SettingsCard } from "../components/SettingsCard";
import { CardListSkeleton, SettingsErrorState } from "../components/SettingsStates";
import { OfficeDrawer } from "../components/OfficeDrawer";

type DrawerState = { mode: "create" } | { mode: "edit"; office: Office } | null;

/** Frame 108 — Offices list (cards with HQ badge, active toggle, kebab menu). */
export function OfficesPage() {
  const t = useT();
  const offices = useOffices();
  const { update, remove, setHq } = useOfficeMutations();
  const [drawer, setDrawer] = useState<DrawerState>(null);
  const [deleting, setDeleting] = useState<Office | null>(null);

  const toggleActive = (office: Office, active: boolean) =>
    update.mutate(
      { id: office.id, patch: { active } },
      {
        onSuccess: () => toast.success(t(active ? "settings.offices.toast.activated" : "settings.offices.toast.deactivated", { name: office.name })),
        onError: () => toast.error(t("settings.offices.toast.updateFailed")),
      },
    );

  const confirmDelete = () => {
    if (!deleting) return;
    remove.mutate(deleting.id, {
      onSuccess: () => {
        toast.success(t("settings.offices.toast.deleted", { name: deleting.name }));
        setDeleting(null);
      },
      onError: () => toast.error(t("settings.offices.toast.deleteFailed")),
    });
  };

  return (
    <SettingsCard
      title={t("settings.offices.title")}
      actions={
        <Button leadingIcon={<Plus />} onClick={() => setDrawer({ mode: "create" })}>
          {t("common.action.addNew")}
        </Button>
      }
    >
      {offices.isLoading ? (
        <CardListSkeleton count={2} height={300} />
      ) : offices.isError ? (
        <SettingsErrorState onRetry={() => offices.refetch()} />
      ) : offices.data && offices.data.length > 0 ? (
        <div className="flex flex-col gap-6">
          {offices.data.map((office) => (
            <Card key={office.id} variant="bordered" padding="md" className="flex flex-col">
              <div className="flex items-start justify-between gap-4">
                <div className="min-w-0">
                  <div className="flex items-center gap-3">
                    <h3 className="truncate text-lg font-semibold text-ink">{office.name}</h3>
                    {office.isHq ? (
                      <Badge variant="solid" tone="success" size="sm">
                        {t("settings.offices.hq")}
                      </Badge>
                    ) : null}
                    <SourceBadge mark={office} />
                  </div>
                  <p className="mt-2.5 text-sm font-medium text-ink-2">{tEnum("settings.country", office.country)}</p>
                </div>
                <div className="flex flex-col items-end gap-3">
                  <DropdownMenu>
                    <DropdownMenuTrigger asChild>
                      <IconButton variant="ghost" size="md" aria-label={t("settings.offices.actionsFor", { name: office.name })} className="-mr-2 -mt-2">
                        <MoreVertical />
                      </IconButton>
                    </DropdownMenuTrigger>
                    <DropdownMenuContent>
                      <DropdownMenuItem icon={<Pencil />} onSelect={() => setDrawer({ mode: "edit", office })}>
                        {t("common.action.edit")}
                      </DropdownMenuItem>
                      {!office.isHq ? (
                        <DropdownMenuItem
                          icon={<Star />}
                          onSelect={() => setHq.mutate(office.id, { onSuccess: () => toast.success(t("settings.offices.toast.hqSet", { name: office.name })) })}
                        >
                          {t("settings.offices.setHq")}
                        </DropdownMenuItem>
                      ) : null}
                      <DropdownMenuSeparator />
                      <DropdownMenuItem icon={<Trash2 />} tone="danger" onSelect={() => setDeleting(office)} disabled={fromOdooLive(office)}>
                        {fromOdooLive(office) ? t("common.source.deleteInOdoo") : t("common.action.delete")}
                      </DropdownMenuItem>
                    </DropdownMenuContent>
                  </DropdownMenu>
                  <Switch aria-label={t("settings.offices.activeAria", { name: office.name })} checked={office.active} onCheckedChange={(on) => toggleActive(office, on)} />
                </div>
              </div>
              <div className="my-5 h-px bg-line" />
              <KeyValueGrid
                columns={1}
                labelWidth={232}
                className="gap-y-[18px]"
                items={[
                  { label: t("settings.offices.employees"), value: formatInteger(office.employees) },
                  { label: t("settings.offices.timezone"), value: office.timezone },
                  { label: t("settings.offices.contactNumber"), value: office.contactNumber },
                  { label: t("settings.offices.contactEmail"), value: office.contactEmail },
                ]}
              />
            </Card>
          ))}
        </div>
      ) : (
        <EmptyState
          illustration={<Building2 className="size-12 text-ink-3" strokeWidth={1.25} />}
          title={t("settings.offices.emptyTitle")}
          description={t("settings.offices.emptyDescription")}
          action={
            <Button leadingIcon={<Plus />} onClick={() => setDrawer({ mode: "create" })}>
              {t("common.action.addNew")}
            </Button>
          }
        />
      )}

      <OfficeDrawer
        open={drawer !== null}
        onOpenChange={(open) => !open && setDrawer(null)}
        office={drawer?.mode === "edit" ? drawer.office : null}
        hasOffices={(offices.data?.length ?? 0) > 0}
      />
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(open) => !open && setDeleting(null)}
        title={t("settings.offices.deleteTitle")}
        description={t("settings.offices.deleteDescription", { name: deleting?.name ?? t("settings.offices.thisOffice") })}
        confirmLabel={t("common.confirm.delete")}
        cancelLabel={t("common.confirm.cancel")}
        loading={remove.isPending}
        onConfirm={confirmDelete}
      />
    </SettingsCard>
  );
}
