// Settings → Types & Policies (frame 42): stack of type cards; "+ New Type" (frame 43) and "+ New Policy" (frame 44) drawers.
import { useState } from "react";
import { Plus } from "lucide-react";
import { toast } from "sonner";
import { Button, Card, CardHeader, Skeleton } from "@/components/ui";
import { ConfirmDialog, EmptyState } from "@/components/shared";
import { useT } from "@/i18n";
import { useDeleteLeaveType, useDeletePolicy, useLeaveTypes, usePolicies } from "../api/queries";
import type { LeavePolicy, LeaveType } from "../data/types";
import { PolicyDrawer } from "./policy-drawer";
import { TypeCard } from "./type-card";
import { TypeDrawer } from "./type-drawer";

type Deleting = { kind: "type"; type: LeaveType } | { kind: "policy"; policy: LeavePolicy } | null;

export function TypesSection() {
  const t = useT();
  const types = useLeaveTypes();
  const policies = usePolicies();
  const deleteType = useDeleteLeaveType();
  const deletePolicy = useDeletePolicy();

  const [typeDrawer, setTypeDrawer] = useState<{ open: boolean; type: LeaveType | null }>({ open: false, type: null });
  const [policyDrawer, setPolicyDrawer] = useState<{ open: boolean; policy: LeavePolicy | null; typeId: string | null }>({ open: false, policy: null, typeId: null });
  const [deleting, setDeleting] = useState<Deleting>(null);

  const loading = types.isLoading || policies.isLoading;
  const openNewType = () => setTypeDrawer({ open: true, type: null });
  const openNewPolicy = (typeId: string | null = null) => setPolicyDrawer({ open: true, policy: null, typeId });

  const confirmDelete = () => {
    if (!deleting) return;
    const done = (message: string) => {
      toast.success(message);
      setDeleting(null);
    };
    if (deleting.kind === "type") {
      deleteType.mutate(deleting.type.id, { onSuccess: () => done(t("time-off.toast.typeDeleted")), onError: () => toast.error(t("time-off.toast.typeDeleteFailed")) });
    } else {
      deletePolicy.mutate(deleting.policy.id, { onSuccess: () => done(t("time-off.toast.policyDeleted")), onError: () => toast.error(t("time-off.toast.policyDeleteFailed")) });
    }
  };

  return (
    <>
      <Card className="flex flex-col gap-6">
        <CardHeader
          title={t("time-off.types.title")}
          actions={
            <>
              <Button variant="outline" leadingIcon={<Plus />} onClick={openNewType}>
                {t("time-off.types.newType")}
              </Button>
              <Button leadingIcon={<Plus />} onClick={() => openNewPolicy()}>
                {t("time-off.types.newPolicy")}
              </Button>
            </>
          }
        />
        {loading ? (
          <div className="flex flex-col gap-6">
            {Array.from({ length: 3 }, (_, i) => (
              <Skeleton key={i} shape="block" className="h-[188px] w-full" />
            ))}
          </div>
        ) : (types.data ?? []).length === 0 ? (
          <EmptyState
            title={t("time-off.types.emptyTitle")}
            description={t("time-off.types.emptyDescription")}
            action={
              <Button leadingIcon={<Plus />} onClick={openNewType}>
                {t("time-off.types.newType")}
              </Button>
            }
          />
        ) : (
          <div className="flex flex-col gap-6">
            {(types.data ?? []).map((type) => (
              <TypeCard
                key={type.id}
                type={type}
                policies={(policies.data ?? []).filter((policy) => policy.typeId === type.id)}
                onEditType={(tp) => setTypeDrawer({ open: true, type: tp })}
                onDeleteType={(tp) => setDeleting({ kind: "type", type: tp })}
                onAddPolicy={(tp) => openNewPolicy(tp.id)}
                onEditPolicy={(p) => setPolicyDrawer({ open: true, policy: p, typeId: p.typeId })}
                onDeletePolicy={(p) => setDeleting({ kind: "policy", policy: p })}
              />
            ))}
          </div>
        )}
      </Card>

      <TypeDrawer open={typeDrawer.open} onOpenChange={(open) => setTypeDrawer((s) => ({ ...s, open }))} type={typeDrawer.type} />
      <PolicyDrawer
        open={policyDrawer.open}
        onOpenChange={(open) => setPolicyDrawer((s) => ({ ...s, open }))}
        policy={policyDrawer.policy}
        defaultTypeId={policyDrawer.typeId}
        types={types.data}
      />

      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(open) => !open && setDeleting(null)}
        title={deleting?.kind === "type" ? t("time-off.confirm.deleteTypeTitle") : t("time-off.confirm.deletePolicyTitle")}
        description={
          deleting?.kind === "type"
            ? t("time-off.confirm.deleteTypeDescription", { name: deleting.type.name })
            : deleting?.kind === "policy"
              ? t("time-off.confirm.deletePolicyDescription", { name: deleting.policy.name })
              : undefined
        }
        confirmLabel={t("common.confirm.delete")}
        cancelLabel={t("common.confirm.cancel")}
        loading={deleteType.isPending || deletePolicy.isPending}
        onConfirm={confirmDelete}
      />
    </>
  );
}
