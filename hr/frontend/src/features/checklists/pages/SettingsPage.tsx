// Checklist → Setting (frames 88, 89): template categories (left) + template list with create / edit / delete (right).
import { useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { toast } from "sonner";
import { Eye, Hourglass, Pencil, Plus, Trash2, UserMinus, UserPlus } from "lucide-react";
import { useT } from "@/i18n";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { IconButton } from "@/components/ui/icon-button";
import { Skeleton } from "@/components/ui/misc";
import { ConfirmDialog } from "@/components/shared/dialogs";
import { EmptyState } from "@/components/shared/empty-state";
import { Page, PageHeader, SplitLayout } from "@/components/shared/page";
import { SectionNav } from "@/components/shared/section-nav";
import { TemplateFormDrawer, type TemplateFormValues } from "../components/TemplateFormDrawer";
import { useDeleteTemplate, useSaveTemplate, useTemplates } from "../api/hooks";
import { TEMPLATE_KINDS, type ChecklistKind, type ChecklistTemplate, type TemplateKind } from "../data/types";

export const settingsPath = (kind: ChecklistKind) => (kind === "onboarding" || kind === "manual" ? "/checklist/settings" : `/checklist/settings?type=${kind}`);

export function SettingsPage() {
  const t = useT();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const asked = params.get("type") as TemplateKind | null;
  const kind: TemplateKind = asked && TEMPLATE_KINDS.includes(asked) ? asked : "onboarding";
  const { data, isLoading, isError, refetch } = useTemplates(kind);
  const save = useSaveTemplate();
  const remove = useDeleteTemplate();
  const [formOpen, setFormOpen] = useState(false);
  const [editing, setEditing] = useState<ChecklistTemplate | null>(null);
  const [deleting, setDeleting] = useState<ChecklistTemplate | null>(null);

  const initial = useMemo<TemplateFormValues | null>(() => (editing ? { name: editing.name, description: editing.description, isDefault: editing.isDefault } : null), [editing]);

  const openCreate = () => {
    setEditing(null);
    setFormOpen(true);
  };
  const openEdit = (template: ChecklistTemplate) => {
    setEditing(template);
    setFormOpen(true);
  };

  const submit = (values: TemplateFormValues) =>
    save.mutate(
      { id: editing?.id, kind, input: values },
      {
        onSuccess: () => {
          toast.success(editing ? t("checklists.settings.toast.updated") : t("checklists.settings.toast.created"), { description: values.name });
          setFormOpen(false);
          setEditing(null);
        },
        onError: () => toast.error(t("checklists.settings.toast.saveError")),
      },
    );

  const confirmDelete = () => {
    if (!deleting) return;
    const name = deleting.name;
    remove.mutate(deleting.id, {
      onSuccess: () => {
        toast.success(t("checklists.settings.toast.deleted"), { description: name });
        setDeleting(null);
      },
      onError: () => toast.error(t("checklists.settings.toast.deleteError")),
    });
  };

  const templates = data ?? [];

  return (
    <Page>
      <PageHeader title={t("checklists.settings.title")} subtitle={t(`checklists.settings.category.${kind}`)} />
      <SplitLayout
        aside={
          <SectionNav<TemplateKind>
            aria-label={t("checklists.settings.navAria")}
            value={kind}
            onValueChange={(next) => setParams(next === "onboarding" ? {} : { type: next })}
            items={[
              { value: "onboarding", label: t("checklists.settings.list.onboarding"), icon: <UserPlus /> },
              { value: "probation", label: t("checklists.settings.list.probation"), icon: <Hourglass /> },
              { value: "offboarding", label: t("checklists.settings.list.offboarding"), icon: <UserMinus /> },
            ]}
          />
        }
      >
        <Card className="flex flex-col gap-6">
          <CardHeader
            title={t(`checklists.settings.list.${kind}`)}
            description={t(`checklists.settings.what.${kind}`)}
            actions={
              <Button leadingIcon={<Plus />} onClick={openCreate}>
                {t("checklists.settings.newTemplate")}
              </Button>
            }
          />
          {isLoading ? (
            <div className="flex flex-col gap-6" aria-busy>
              {Array.from({ length: 2 }, (_, index) => (
                <div key={index} className="flex h-[114px] items-center justify-between rounded-card border border-line px-6">
                  <div className="flex flex-col gap-3">
                    <Skeleton className="h-4 w-40" />
                    <Skeleton className="h-3 w-64" />
                  </div>
                  <div className="flex gap-2">
                    <Skeleton shape="block" className="size-8" />
                    <Skeleton shape="block" className="size-8" />
                    <Skeleton shape="block" className="size-8" />
                  </div>
                </div>
              ))}
            </div>
          ) : isError ? (
            <EmptyState
              title={t("checklists.settings.error.title")}
              description={t("checklists.settings.error.description")}
              action={
                <button type="button" className="text-sm font-semibold text-brand" onClick={() => refetch()}>
                  {t("common.action.tryAgain")}
                </button>
              }
            />
          ) : templates.length === 0 ? (
            <EmptyState
              title={t(`checklists.settings.empty.${kind}`)}
              description={t("checklists.settings.empty.description")}
              action={
                <Button leadingIcon={<Plus />} onClick={openCreate}>
                  {t("checklists.settings.newTemplate")}
                </Button>
              }
            />
          ) : (
            <ul className="flex flex-col gap-6">
              {templates.map((template) => (
                <li key={template.id}>
                  <Card variant="bordered" className="flex items-center justify-between gap-6 px-6 py-7">
                    <div className="min-w-0">
                      <div className="flex items-center gap-2.5">
                        <h3 className="truncate text-lg font-semibold leading-6 text-ink">{template.name}</h3>
                        {template.isDefault ? <Badge tone="success">{t("checklists.settings.default")}</Badge> : null}
                      </div>
                      <p className="mt-2.5 truncate text-xs font-medium text-ink-3">{template.description || t("checklists.common.noDescription")}</p>
                    </div>
                    <div className="flex shrink-0 items-center gap-2.5">
                      <IconButton tone="view" aria-label={t("checklists.settings.viewAria", { name: template.name })} onClick={() => navigate(`templates/${template.id}`)}>
                        <Eye />
                      </IconButton>
                      <IconButton tone="edit" aria-label={t("checklists.settings.editAria", { name: template.name })} onClick={() => openEdit(template)}>
                        <Pencil />
                      </IconButton>
                      <IconButton tone="delete" aria-label={t("checklists.settings.deleteAria", { name: template.name })} onClick={() => setDeleting(template)}>
                        <Trash2 />
                      </IconButton>
                    </div>
                  </Card>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </SplitLayout>

      <TemplateFormDrawer open={formOpen} onOpenChange={(open) => (open ? setFormOpen(true) : (setFormOpen(false), setEditing(null)))} initial={initial} saving={save.isPending} onSubmit={submit} />
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(open) => !open && setDeleting(null)}
        title={t("checklists.settings.delete.title")}
        description={t("checklists.settings.delete.description", { name: deleting?.name ?? "" })}
        loading={remove.isPending}
        onConfirm={confirmDelete}
      />
    </Page>
  );
}
