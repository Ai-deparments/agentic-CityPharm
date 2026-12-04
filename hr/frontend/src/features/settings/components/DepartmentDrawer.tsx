import { useEffect, useMemo, useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { toast } from "sonner";
import { t, useT } from "@/i18n";
import { Trash2 } from "lucide-react";
import { Button, Drawer, Field, Input, Select } from "@/components/ui";
import { ConfirmDialog, FormGrid, fromOdooLive, isLocked, SourceBadge } from "@/components/shared";
import { useDepartmentMutations } from "../api/queries";
import type { Department } from "../data/types";

const schema = z.object({
  name: z.string().trim().min(2, t("settings.departments.validation.name")),
  parentId: z.string(),
  description: z.string().trim().max(200, t("settings.departments.validation.description")),
});
type FormValues = z.infer<typeof schema>;

export type DepartmentDrawerState = { mode: "create"; parent: Department | null } | { mode: "edit"; department: Department } | null;

export interface DepartmentDrawerProps {
  state: DepartmentDrawerState;
  onClose: () => void;
  departments: readonly Department[];
}

/** Collect a department and all of its descendants (they cannot become its parent). */
function subtreeIds(id: string, departments: readonly Department[]): Set<string> {
  const ids = new Set<string>([id]);
  let grew = true;
  while (grew) {
    grew = false;
    for (const d of departments) {
      if (d.parentId && ids.has(d.parentId) && !ids.has(d.id)) {
        ids.add(d.id);
        grew = true;
      }
    }
  }
  return ids;
}

/** Frame 110 — "Add New Department" drawer; also used for editing a node (pencil). */
export function DepartmentDrawer({ state, onClose, departments }: DepartmentDrawerProps) {
  const t = useT();
  const { create, update, remove } = useDepartmentMutations();
  const [confirmDelete, setConfirmDelete] = useState(false);
  const open = state !== null;
  const editing = state?.mode === "edit" ? state.department : null;
  const isRoot = editing !== null && editing.parentId === null;

  const {
    register,
    control,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<FormValues>({
    resolver: zodResolver(
      schema.refine((v) => isRoot || v.parentId.length > 0, { message: t("settings.departments.validation.parent"), path: ["parentId"] }),
    ),
    defaultValues: { name: "", parentId: "", description: "" },
  });

  useEffect(() => {
    if (!state) return;
    if (state.mode === "edit") {
      reset({ name: state.department.name, parentId: state.department.parentId ?? "", description: state.department.description });
    } else {
      reset({ name: "", parentId: state.parent?.id ?? "", description: "" });
    }
  }, [state, reset]);

  const parentOptions = useMemo(() => {
    const excluded = editing ? subtreeIds(editing.id, departments) : new Set<string>();
    return departments.filter((d) => !excluded.has(d.id)).map((d) => ({ value: d.id, label: d.name }));
  }, [departments, editing]);

  const pending = create.isPending || update.isPending;

  const submit = handleSubmit((values) => {
    const payload = { name: values.name, parentId: isRoot ? null : values.parentId, description: values.description };
    if (editing) {
      update.mutate(
        { id: editing.id, patch: payload },
        {
          onSuccess: (saved) => {
            toast.success(t("settings.departments.toast.updated", { name: saved.name }));
            onClose();
          },
          onError: () => toast.error(t("settings.departments.toast.updateFailed")),
        },
      );
    } else {
      create.mutate(payload, {
        onSuccess: (saved) => {
          toast.success(t("settings.departments.toast.created", { name: saved.name }));
          onClose();
        },
        onError: () => toast.error(t("settings.departments.toast.createFailed")),
      });
    }
  });

  const doDelete = () => {
    if (!editing) return;
    remove.mutate(editing.id, {
      onSuccess: () => {
        toast.success(t("settings.departments.toast.deleted", { name: editing.name }));
        setConfirmDelete(false);
        onClose();
      },
      onError: () => toast.error(t("settings.departments.toast.deleteFailed")),
    });
  };

  return (
    <>
      <Drawer
        open={open}
        onOpenChange={(next) => !next && onClose()}
        title={editing ? t("settings.departments.drawer.editTitle") : t("settings.departments.drawer.createTitle")}
        onSubmit={submit}
        footer={
          <>
            <Button variant="secondary" onClick={onClose} disabled={pending}>
              {t("common.action.cancel")}
            </Button>
            <Button type="submit" loading={pending}>
              {editing ? t("common.action.save") : t("common.action.create")}
            </Button>
          </>
        }
      >
        {editing ? (
          <div className="mb-4 flex items-center gap-2 text-sm text-ink-3">
            <SourceBadge mark={editing} />
            <span>{editing.source === "odoo" ? (editing.odooArchived ? t("common.source.archivedTip") : t("common.source.odooTip")) : t("common.source.manualTip")}</span>
          </div>
        ) : null}
        <FormGrid>
          <Field label={t("settings.departments.drawer.name")} required error={errors.name?.message} hint={isLocked(editing, "name") ? t("common.source.lockedHint") : undefined}>
            <Input placeholder={t("settings.departments.drawer.namePlaceholder")} readOnly={isLocked(editing, "name")} {...register("name")} />
          </Field>
          {!isRoot ? (
            <Field label={t("settings.departments.drawer.parent")} required error={errors.parentId?.message} hint={isLocked(editing, "parentId") ? t("common.source.lockedHint") : undefined}>
              <Controller
                control={control}
                name="parentId"
                render={({ field }) => <Select disabled={isLocked(editing, "parentId")} options={parentOptions} value={field.value} onValueChange={field.onChange} onBlur={field.onBlur} placeholder={t("settings.departments.drawer.parentPlaceholder")} />}
              />
            </Field>
          ) : null}
          <Field label={t("common.label.description")} error={errors.description?.message}>
            <Input placeholder={t("settings.departments.drawer.descriptionPlaceholder")} {...register("description")} />
          </Field>
          {editing && !isRoot && fromOdooLive(editing) ? (
            <p className="pt-1 text-sm text-ink-3">{t("common.source.deleteInOdoo")}</p>
          ) : editing && !isRoot ? (
            <div className="pt-1">
              <Button variant="ghost" size="sm" leadingIcon={<Trash2 />} className="text-danger hover:text-danger-hover" onClick={() => setConfirmDelete(true)}>
                {t("settings.departments.drawer.delete")}
              </Button>
            </div>
          ) : null}
        </FormGrid>
      </Drawer>
      <ConfirmDialog
        open={confirmDelete}
        onOpenChange={setConfirmDelete}
        title={t("settings.departments.deleteTitle")}
        description={t("settings.departments.deleteDescription", { name: editing?.name ?? t("settings.departments.thisDepartment") })}
        confirmLabel={t("common.confirm.delete")}
        cancelLabel={t("common.confirm.cancel")}
        loading={remove.isPending}
        onConfirm={doDelete}
      />
    </>
  );
}
