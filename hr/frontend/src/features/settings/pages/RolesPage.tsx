import { useState } from "react";
import { useNavigate } from "react-router";
import { toast } from "sonner";
import { useT } from "@/i18n";
import { formatInteger } from "@/lib/format";
import { MoreHorizontal, Pencil, Plus, ShieldCheck, Trash2 } from "lucide-react";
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
  Skeleton,
} from "@/components/ui";
import { ConfirmDialog, EmptyState } from "@/components/shared";
import { useRoleMutations, useRoles } from "../api/queries";
import type { Role } from "../data/types";
import { SettingsCard } from "../components/SettingsCard";
import { SettingsErrorState } from "../components/SettingsStates";
import { RoleDrawer } from "../components/RoleDrawer";

type DrawerState = { mode: "create" } | { mode: "edit"; role: Role } | null;

/** Frame 116 (seen dimmed) — Roles card grid; opening a card shows the permission matrix. */
export function RolesPage() {
  const t = useT();
  const navigate = useNavigate();
  const roles = useRoles();
  const { remove } = useRoleMutations();
  const [drawer, setDrawer] = useState<DrawerState>(null);
  const [deleting, setDeleting] = useState<Role | null>(null);

  const confirmDelete = () => {
    if (!deleting) return;
    remove.mutate(deleting.id, {
      onSuccess: () => {
        toast.success(t("settings.roles.toast.deleted", { name: deleting.name }));
        setDeleting(null);
      },
      onError: () => toast.error(t("settings.roles.toast.deleteFailed")),
    });
  };

  return (
    <SettingsCard
      title={t("settings.roles.title")}
      description={t("settings.roles.description")}
      actions={
        <Button leadingIcon={<Plus />} onClick={() => setDrawer({ mode: "create" })}>
          {t("common.action.addNew")}
        </Button>
      }
    >
      {roles.isLoading ? (
        <div className="grid grid-cols-2 gap-6" aria-busy>
          {Array.from({ length: 4 }).map((_, i) => (
            <Skeleton key={i} shape="block" className="h-[124px] rounded-card" />
          ))}
        </div>
      ) : roles.isError ? (
        <SettingsErrorState onRetry={() => roles.refetch()} />
      ) : roles.data && roles.data.length > 0 ? (
        <div className="grid grid-cols-1 gap-6 md:grid-cols-2">
          {roles.data.map((role) => (
            <Card
              key={role.id}
              variant="bordered"
              padding="md"
              interactive
              role="link"
              tabIndex={0}
              aria-label={t("settings.roles.openAria", { name: role.name })}
              onClick={() => navigate(role.id)}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  navigate(role.id);
                }
              }}
              className="flex min-h-[124px] flex-col gap-3 focus-visible:shadow-focus focus-visible:outline-none"
            >
              <div className="flex items-center justify-between gap-4">
                <div className="flex min-w-0 items-center gap-3">
                  <h3 className="truncate text-lg font-semibold text-ink">{role.name}</h3>
                  {role.isDefault ? <Badge tone="neutral">{t("settings.roles.default")}</Badge> : null}
                </div>
                {!role.isDefault ? (
                  <DropdownMenu>
                    <DropdownMenuTrigger asChild>
                      <IconButton variant="ghost" aria-label={t("settings.roles.actionsFor", { name: role.name })} onClick={(e) => e.stopPropagation()} className="-my-1">
                        <MoreHorizontal />
                      </IconButton>
                    </DropdownMenuTrigger>
                    <DropdownMenuContent onClick={(e) => e.stopPropagation()}>
                      <DropdownMenuItem icon={<Pencil />} onSelect={() => setDrawer({ mode: "edit", role })}>
                        {t("common.action.edit")}
                      </DropdownMenuItem>
                      <DropdownMenuSeparator />
                      <DropdownMenuItem icon={<Trash2 />} tone="danger" onSelect={() => setDeleting(role)}>
                        {t("common.action.delete")}
                      </DropdownMenuItem>
                    </DropdownMenuContent>
                  </DropdownMenu>
                ) : null}
              </div>
              <p className="line-clamp-2 text-sm font-medium text-ink-2">{role.description}</p>
              <p className="mt-auto text-xs font-semibold text-ink-3">
                {t("settings.roles.members", { count: formatInteger(role.memberIds.length) })}
              </p>
            </Card>
          ))}
        </div>
      ) : (
        <EmptyState
          illustration={<ShieldCheck className="size-12 text-ink-3" strokeWidth={1.25} />}
          title={t("settings.roles.emptyTitle")}
          description={t("settings.roles.emptyDescription")}
          action={
            <Button leadingIcon={<Plus />} onClick={() => setDrawer({ mode: "create" })}>
              {t("common.action.addNew")}
            </Button>
          }
        />
      )}

      <RoleDrawer open={drawer !== null} onOpenChange={(open) => !open && setDrawer(null)} role={drawer?.mode === "edit" ? drawer.role : null} />
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(open) => !open && setDeleting(null)}
        title={t("settings.roles.deleteTitle")}
        description={t("settings.roles.deleteDescription", { name: deleting?.name ?? t("settings.roles.thisRole"), count: formatInteger(deleting?.memberIds.length ?? 0) })}
        confirmLabel={t("common.confirm.delete")}
        cancelLabel={t("common.confirm.cancel")}
        loading={remove.isPending}
        onConfirm={confirmDelete}
      />
    </SettingsCard>
  );
}
