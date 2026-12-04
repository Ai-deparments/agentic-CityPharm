import { useEffect } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { toast } from "sonner";
import { t, useT } from "@/i18n";
import { useNavigate } from "react-router";
import { Button, Drawer, Field, Input } from "@/components/ui";
import { FormGrid } from "@/components/shared";
import { useRoleMutations } from "../api/queries";
import type { Role } from "../data/types";

const schema = z.object({
  name: z.string().trim().min(2, t("settings.roles.validation.name")).max(40, t("common.validation.maxLength", { max: 40 })),
  description: z.string().trim().max(160, t("common.validation.maxLength", { max: 160 })),
});
type FormValues = z.infer<typeof schema>;

export interface RoleDrawerProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  role: Role | null;
}

/** Frame 116 — "Add New Role" drawer (Role Name*, Description). Creating opens the new role's permission matrix. */
export function RoleDrawer({ open, onOpenChange, role }: RoleDrawerProps) {
  const t = useT();
  const navigate = useNavigate();
  const { create, update } = useRoleMutations(role?.id);
  const {
    register,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<FormValues>({ resolver: zodResolver(schema), defaultValues: { name: "", description: "" } });

  useEffect(() => {
    if (open) reset(role ? { name: role.name, description: role.description } : { name: "", description: "" });
  }, [open, role, reset]);

  const pending = create.isPending || update.isPending;

  const submit = handleSubmit((values) => {
    if (role) {
      update.mutate(
        { id: role.id, patch: values },
        {
          onSuccess: (saved) => {
            toast.success(t("settings.roles.toast.updated", { name: saved.name }));
            onOpenChange(false);
          },
          onError: () => toast.error(t("settings.roles.toast.updateFailed")),
        },
      );
    } else {
      create.mutate(values, {
        onSuccess: (saved) => {
          toast.success(t("settings.roles.toast.created", { name: saved.name }), { description: t("settings.roles.toast.createdDescription") });
          onOpenChange(false);
          navigate(`/settings/permissions/${saved.id}`);
        },
        onError: () => toast.error(t("settings.roles.toast.createFailed")),
      });
    }
  });

  return (
    <Drawer
      open={open}
      onOpenChange={onOpenChange}
      title={role ? t("settings.roles.drawer.editTitle") : t("settings.roles.drawer.createTitle")}
      onSubmit={submit}
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)} disabled={pending}>
            {t("common.action.cancel")}
          </Button>
          <Button type="submit" loading={pending}>
            {role ? t("common.action.save") : t("common.action.create")}
          </Button>
        </>
      }
    >
      <FormGrid>
        <Field label={t("settings.roles.drawer.name")} required error={errors.name?.message}>
          <Input placeholder={t("settings.roles.drawer.namePlaceholder")} autoFocus {...register("name")} />
        </Field>
        <Field label={t("common.label.description")} error={errors.description?.message}>
          <Input placeholder={t("settings.roles.drawer.descriptionPlaceholder")} {...register("description")} />
        </Field>
      </FormGrid>
    </Drawer>
  );
}
