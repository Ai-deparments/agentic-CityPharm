import { useMemo, useState, type ReactNode } from "react";
import { useNavigate, useParams } from "react-router";
import { Archive, Bot, Lock, Mail, MoreVertical, Pencil, Plus, Trash2, UserPlus } from "lucide-react";
import { toast } from "sonner";
import { formatDate } from "@/lib/format";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { IconButton } from "@/components/ui/icon-button";
import { SearchInput } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/misc";
import { Select } from "@/components/ui/select";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { DataTable, type DataTableColumn } from "@/components/shared/data-table";
import { ConfirmDialog } from "@/components/shared/dialogs";
import { EmptyState } from "@/components/shared/empty-state";
import { FilterBar, FilterItem } from "@/components/shared/filter-bar";
import { Page, PageHeader, SplitLayout } from "@/components/shared/page";
import { SectionNav } from "@/components/shared/section-nav";
import { t, tEnum, useT } from "@/i18n";
import { useCreateTag, useDeleteTag, useDeleteTemplate, useRenameTag, useStages, useTags, useTemplates } from "../api/hooks";
import type { TagWithCount } from "../api/recruitment-api";
import type { EmailTemplate, Tag } from "../data/types";
import { stageName } from "../data/helpers";
import { EmailTemplateDrawer } from "../components/EmailTemplateDrawer";
import { HiringWorkflowEditor } from "../components/HiringWorkflowEditor";
import { NameModal } from "../components/NameModal";
import { BotSettingsSection } from "../components/BotSettingsSection";

type Section = "workflow" | "tags" | "templates" | "bot";
const SECTIONS: { value: Section; label: string; subtitle: string; icon: ReactNode }[] = [
  { value: "workflow", label: t("recruitment.settings.workflow"), subtitle: t("recruitment.settings.workflowSubtitle"), icon: <UserPlus /> },
  { value: "tags", label: t("recruitment.settings.tags"), subtitle: t("recruitment.settings.tags"), icon: <Archive /> },
  { value: "templates", label: t("recruitment.settings.templates"), subtitle: t("recruitment.settings.templates"), icon: <Mail /> },
  { value: "bot", label: t("yollash.settings.section"), subtitle: t("yollash.settings.subtitle"), icon: <Bot /> },
];
const isSection = (value: string | undefined): value is Section => SECTIONS.some((s) => s.value === value);

/** Recruitment → Settings (frames 73–76). */
export function RecruitmentSettingsPage() {
  const t = useT();
  const { section: param } = useParams();
  const navigate = useNavigate();
  const section: Section = isSection(param) ? param : "workflow";
  const meta = SECTIONS.find((s) => s.value === section) ?? SECTIONS[0];

  return (
    <Page>
      <PageHeader title={t("recruitment.settings.title")} subtitle={meta?.subtitle} />
      <SplitLayout aside={<SectionNav aria-label={t("recruitment.settings.nav")} items={SECTIONS} value={section} onValueChange={(next) => navigate(`/recruitment/settings/${next}`)} />}>
        {section === "workflow" ? <WorkflowSection /> : null}
        {section === "tags" ? <TagsSection /> : null}
        {section === "templates" ? <TemplatesSection /> : null}
        {section === "bot" ? <BotSettingsSection /> : null}
      </SplitLayout>
    </Page>
  );
}

/* ---------- Hiring Workflow (frame 73) ---------- */

function WorkflowSection() {
  const t = useT();
  const [creating, setCreating] = useState(false);
  return (
    <Card className="flex flex-col gap-8 p-8">
      <CardHeader
        title={t("recruitment.settings.workflow")}
        size="lg"
        actions={
          <Button leadingIcon={<Plus />} onClick={() => setCreating(true)}>
            {t("recruitment.settings.newStage")}
          </Button>
        }
      />
      <HiringWorkflowEditor creating={creating} onCreatingChange={setCreating} />
    </Card>
  );
}

/* ---------- Tag & Resource (frame 74; the Resource tab mirrors the Tag tab) ---------- */

function TagsSection() {
  const t = useT();
  const [tab, setTab] = useState<Tag["kind"]>("TAG");
  const tags = useTags(tab);
  const create = useCreateTag();
  const rename = useRenameTag();
  const remove = useDeleteTag();
  const [creating, setCreating] = useState(false);
  const [renaming, setRenaming] = useState<TagWithCount | null>(null);
  const [deleting, setDeleting] = useState<TagWithCount | null>(null);
  // "Teg" / "Manba" — capitalised for titles, lower-case inside sentences.
  const Noun = tEnum("recruitment.tags.noun", tab);
  const noun = Noun.toLowerCase();

  return (
    <Card className="flex flex-col gap-6 p-8">
      <CardHeader
        title={t("recruitment.settings.tags")}
        size="lg"
        actions={
          <Button leadingIcon={<Plus />} onClick={() => setCreating(true)}>
            {t("recruitment.tags.new", { noun })}
          </Button>
        }
      />
      <Tabs value={tab} onValueChange={setTab}>
        <TabsList>
          <TabsTrigger value="TAG">{tEnum("recruitment.tags.tab", "TAG")}</TabsTrigger>
          <TabsTrigger value="SOURCE">{tEnum("recruitment.tags.tab", "SOURCE")}</TabsTrigger>
        </TabsList>
      </Tabs>
      {tags.isLoading ? (
        <div className="grid grid-cols-1 gap-6 md:grid-cols-2" aria-busy>
          {Array.from({ length: 4 }, (_, i) => (
            <Skeleton key={i} shape="block" className="h-[116px] rounded-card" />
          ))}
        </div>
      ) : (tags.data ?? []).length === 0 ? (
        <EmptyState
          title={t("recruitment.tags.emptyTitle", { noun })}
          description={t("recruitment.tags.emptyDescription", { noun })}
          action={
            <Button leadingIcon={<Plus />} onClick={() => setCreating(true)}>
              {t("recruitment.tags.new", { noun })}
            </Button>
          }
        />
      ) : (
        <ul className="grid grid-cols-1 gap-6 md:grid-cols-2">
          {(tags.data ?? []).map((tag) => (
            <li key={tag.id} className="flex items-start justify-between gap-4 rounded-card border border-line px-6 pb-6 pt-5">
              <div className="min-w-0">
                <p className="truncate text-lg font-semibold text-ink">{tag.name}</p>
                <p className="mt-3 text-sm font-medium text-ink-2">{t("recruitment.tags.candidates", { count: tag.candidateCount })}</p>
              </div>
              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <IconButton variant="ghost" size="md" aria-label={t("recruitment.actionsFor", { name: tag.name })} className="-mr-2 -mt-1 text-ink-3">
                    <MoreVertical />
                  </IconButton>
                </DropdownMenuTrigger>
                <DropdownMenuContent>
                  <DropdownMenuItem icon={<Pencil />} onSelect={() => setRenaming(tag)}>
                    {t("recruitment.settings.rename")}
                  </DropdownMenuItem>
                  <DropdownMenuSeparator />
                  <DropdownMenuItem icon={<Trash2 />} tone="danger" onSelect={() => setDeleting(tag)}>
                    {t("common.action.delete")}
                  </DropdownMenuItem>
                </DropdownMenuContent>
              </DropdownMenu>
            </li>
          ))}
        </ul>
      )}

      <NameModal
        open={creating}
        onOpenChange={setCreating}
        title={t("recruitment.tags.new", { noun })}
        label={t("recruitment.tags.name", { noun: Noun })}
        placeholder={tab === "TAG" ? t("recruitment.tags.tagPlaceholder") : t("recruitment.tags.sourcePlaceholder")}
        submitLabel={t("common.action.create")}
        loading={create.isPending}
        onSubmit={(name) =>
          create.mutate(
            { kind: tab, name },
            {
              onSuccess: () => {
                setCreating(false);
                toast.success(t("recruitment.tags.created", { noun: Noun, name }));
              },
              onError: () => toast.error(t("recruitment.tags.createError", { noun: Noun })),
            },
          )
        }
      />
      <NameModal
        open={Boolean(renaming)}
        onOpenChange={(open) => !open && setRenaming(null)}
        title={t("recruitment.tags.rename", { noun: Noun })}
        label={t("recruitment.tags.name", { noun: Noun })}
        initialValue={renaming?.name ?? ""}
        loading={rename.isPending}
        onSubmit={(name) =>
          renaming &&
          rename.mutate(
            { id: renaming.id, name },
            {
              onSuccess: () => {
                setRenaming(null);
                toast.success(t("recruitment.tags.renamed", { noun: Noun }));
              },
              onError: () => toast.error(t("recruitment.tags.renameError", { noun: Noun })),
            },
          )
        }
      />
      <ConfirmDialog
        open={Boolean(deleting)}
        onOpenChange={(open) => !open && setDeleting(null)}
        title={t("recruitment.tags.deleteTitle", { noun: Noun })}
        description={t("recruitment.tags.deleteDescription", { name: deleting?.name ?? "", count: deleting?.candidateCount ?? 0 })}
        loading={remove.isPending}
        onConfirm={() =>
          deleting &&
          remove.mutate(deleting.id, {
            onSuccess: () => {
              setDeleting(null);
              toast.success(t("recruitment.tags.deleted", { noun: Noun }));
            },
            onError: () => toast.error(t("recruitment.tags.deleteError", { noun: Noun })),
          })
        }
      />
    </Card>
  );
}

/* ---------- Email Template (frames 75, 76) ---------- */

function TemplatesSection() {
  const t = useT();
  const [stageId, setStageId] = useState("");
  const [search, setSearch] = useState("");
  const stages = useStages();
  const templates = useTemplates({ stageId: stageId || undefined, search });
  const remove = useDeleteTemplate();
  const [drawer, setDrawer] = useState<{ open: boolean; template: EmailTemplate | null }>({ open: false, template: null });
  const [deleting, setDeleting] = useState<EmailTemplate | null>(null);
  const stageList = useMemo(() => stages.data ?? [], [stages.data]);

  const columns = useMemo<DataTableColumn<EmailTemplate>[]>(
    () => [
      {
        id: "name",
        header: t("common.label.name"),
        accessor: "name",
        minWidth: 190,
        cell: (row) => (
          <span className="flex items-center gap-3">
            <Mail className="size-[18px] shrink-0 text-ink-3" strokeWidth={1.75} aria-hidden />
            <span className="font-medium text-ink">{row.name}</span>
            {row.locked ? <Lock className="size-3.5 shrink-0 text-ink-3" strokeWidth={1.75} aria-label={t("recruitment.templates.systemTemplate")} /> : null}
          </span>
        ),
      },
      { id: "subject", header: t("recruitment.templates.subject"), accessor: "subject", sortable: false, minWidth: 200, cell: (row) => <span className="block max-w-[260px] whitespace-normal leading-5">{row.subject}</span> },
      { id: "stage", header: t("recruitment.templates.stage"), accessor: (row) => stageName(stageList, row.stageId), sortable: false, minWidth: 90 },
      { id: "lastModified", header: t("recruitment.templates.lastModified"), accessor: "lastModified", sortable: false, minWidth: 100, cell: (row) => formatDate(row.lastModified), headerClassName: "whitespace-normal leading-4 max-w-[90px]" },
      {
        id: "actions",
        header: t("common.label.action"),
        align: "right",
        width: 96,
        cell: (row) => (
          <span className="flex justify-end gap-2" onClick={(event) => event.stopPropagation()}>
            <IconButton tone="edit" aria-label={t("recruitment.table.edit", { name: row.name })} onClick={() => setDrawer({ open: true, template: row })}>
              <Pencil />
            </IconButton>
            {!row.locked ? (
              <IconButton tone="delete" aria-label={t("recruitment.table.delete", { name: row.name })} onClick={() => setDeleting(row)}>
                <Trash2 />
              </IconButton>
            ) : null}
          </span>
        ),
      },
    ],
    [t, stageList],
  );

  return (
    <Card className="flex flex-col gap-6 p-8">
      <CardHeader
        title={t("recruitment.settings.templates")}
        size="lg"
        actions={
          <Button leadingIcon={<Plus />} onClick={() => setDrawer({ open: true, template: null })}>
            {t("recruitment.templates.add")}
          </Button>
        }
      />
      <FilterBar>
        <FilterItem width={200}>
          <Select aria-label={t("recruitment.templates.stage")} value={stageId} onValueChange={setStageId} options={[{ value: "", label: t("recruitment.templates.allStages") }, ...stageList.map((s) => ({ value: s.id, label: s.name }))]} />
        </FilterItem>
        <FilterItem grow>
          <SearchInput placeholder={t("recruitment.search.placeholder")} value={search} onValueChange={setSearch} aria-label={t("recruitment.search.templates")} />
        </FilterItem>
      </FilterBar>
      <DataTable
        columns={columns}
        data={templates.data ?? []}
        loading={templates.isLoading || stages.isLoading}
        footer="pages"
        onRowClick={(row) => setDrawer({ open: true, template: row })}
        minWidth={640}
        aria-label={t("recruitment.templates.aria")}
        empty={<EmptyState size="sm" title={t("recruitment.templates.emptyTitle")} description={search || stageId ? t("recruitment.templates.emptyFiltered") : t("recruitment.templates.emptyDescription")} />}
      />
      <EmailTemplateDrawer open={drawer.open} onOpenChange={(open) => setDrawer((d) => ({ ...d, open }))} template={drawer.template} />
      <ConfirmDialog
        open={Boolean(deleting)}
        onOpenChange={(open) => !open && setDeleting(null)}
        title={t("recruitment.templates.deleteTitle")}
        description={t("recruitment.templates.deleteDescription", { name: deleting?.name ?? "" })}
        loading={remove.isPending}
        onConfirm={() =>
          deleting &&
          remove.mutate(deleting.id, {
            onSuccess: () => {
              setDeleting(null);
              toast.success(t("recruitment.templates.deleted"));
            },
            onError: () => toast.error(t("recruitment.templates.deleteError")),
          })
        }
      />
    </Card>
  );
}
