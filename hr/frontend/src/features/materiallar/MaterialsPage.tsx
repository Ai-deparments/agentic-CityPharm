// /materiallar: each HR agent's own files. HR uploads a PDF/Word/Excel/text for one agent (company info for every
// agent), picks a kind and, for onboarding, a job title; the server reads the text once and only that agent searches it.
import { useMemo, useState } from "react";
import { Trash2, Upload } from "lucide-react";
import { toast } from "sonner";
import { Badge, Button, Card, CardHeader, Field, IconButton, Input, Select } from "@/components/ui";
import { ConfirmDialog, DataTable, EmptyState, FileField, Page, PageHeader, type DataTableColumn } from "@/components/shared";
import { useCan } from "@/app/use-nav";
import { HttpError } from "@/lib/http";
import { useMaterials, useRemoveMaterial, useUploadMaterial, type AgentKey, type KindKey, type Material } from "./api";
import { errorText, formatDate, formatSize, LangSwitch } from "./common";
import { label, useTx } from "./texts";

const AGENTS: readonly AgentKey[] = ["head", "recruiter", "onboarding", "payroll", "analyst"];
const KINDS_FOR: Record<string, readonly KindKey[]> = {
  onboarding: ["lesson", "skills", "requirements", "script"],
  default: ["script", "requirements", "skills"],
};

export function MaterialsPage() {
  const tx = useTx();
  const can = useCan();
  const editable = can("hr.settings.edit");
  const { data, isLoading, isError, error } = useMaterials();
  const uploadMaterial = useUploadMaterial();
  const removeMaterial = useRemoveMaterial();

  const [agent, setAgent] = useState<string>("head");
  const [kind, setKind] = useState<string>("script");
  const [role, setRole] = useState("");
  const [title, setTitle] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [filter, setFilter] = useState<string>("");
  const [removing, setRemoving] = useState<Material | null>(null);

  // Company info is one choice for every agent; a lesson and a job title belong to onboarding only.
  const kinds: readonly KindKey[] = [...(KINDS_FOR[agent] ?? KINDS_FOR.default), "company_info"];
  const onboarding = agent === "onboarding" && kind !== "company_info";
  const maxMb = Math.round((data?.maxBytes ?? 10 * 1024 * 1024) / 1024 / 1024);
  const accept = (data?.extensions ?? [".pdf", ".docx", ".xlsx", ".txt"]).join(",");

  const chooseAgent = (next: string) => {
    setAgent(next);
    const allowed = [...(KINDS_FOR[next] ?? KINDS_FOR.default), "company_info"];
    if (!allowed.includes(kind as KindKey)) setKind(allowed[0]);
  };

  const submit = () => {
    if (!file) return;
    const target = kind === "company_info" ? "all" : agent;
    uploadMaterial.mutate(
      { file, agent: target, kind, role: onboarding ? role.trim() : "", title: title.trim() },
      {
        onSuccess: (m) => {
          if (m.status === "failed") toast.warning(tx("materials.uploadedFailed"), { description: problemText(m.problem) });
          else toast.success(tx("materials.uploaded"), { description: m.title });
          setFile(null);
          setTitle("");
        },
        onError: (err) =>
          toast.error(tx("materials.uploadError"), {
            // a damaged file (refused, nothing kept): said in the page's language, else the server's words
            description: err instanceof HttpError && err.fields.file === "bad" ? tx("problem.file.damaged") : errorText(tx, err),
          }),
      },
    );
  };

  // A reading problem the page knows by name, else the general one ("file.bad", a code from hrapp/files.py).
  const problemText = (problem: string) => {
    const text = label(tx, "problem", problem);
    return text === problem ? tx("problem.other") : text;
  };

  const rows = useMemo(() => (data?.items ?? []).filter((m) => !filter || m.agent === filter), [data, filter]);

  const columns: DataTableColumn<Material>[] = [
    {
      id: "title",
      header: tx("materials.col.title"),
      accessor: "title",
      cell: (m) => (
        <div className="flex min-w-0 flex-col">
          <span className="truncate font-semibold text-ink">{m.title}</span>
          <span className="truncate text-xs text-ink-2">{m.fileName}</span>
        </div>
      ),
      minWidth: 220,
    },
    { id: "agent", header: tx("materials.col.agent"), accessor: "agent", cell: (m) => label(tx, "agent", m.agent) },
    { id: "kind", header: tx("materials.col.kind"), accessor: "kind", cell: (m) => <Badge tone="info">{label(tx, "kind", m.kind)}</Badge> },
    { id: "role", header: tx("materials.col.role"), accessor: "role", cell: (m) => m.role || "—" },
    {
      id: "status",
      header: tx("materials.col.status"),
      accessor: "status",
      cell: (m) =>
        m.status === "ready" ? (
          <Badge tone="success">{tx("materials.status.ready")}</Badge>
        ) : (
          <span className="inline-flex flex-col gap-1">
            <Badge tone="danger">{tx("materials.status.failed")}</Badge>
            <span className="text-xs text-ink-2">{problemText(m.problem)}</span>
          </span>
        ),
    },
    { id: "size", header: tx("materials.col.size"), accessor: "sizeBytes", cell: (m) => formatSize(m.sizeBytes), align: "right" },
    { id: "date", header: tx("materials.col.date"), accessor: "createdAt", cell: (m) => formatDate(m.createdAt) },
    ...(editable
      ? [
          {
            id: "actions",
            header: "",
            width: 56,
            cell: (m: Material) => (
              <IconButton aria-label={tx("materials.remove")} tone="delete" variant="soft" size="sm" onClick={() => setRemoving(m)}>
                <Trash2 />
              </IconButton>
            ),
          } satisfies DataTableColumn<Material>,
        ]
      : []),
  ];

  const agentOptions = AGENTS.map((value) => ({ value, label: label(tx, "agent", value) }));
  const filterOptions = [{ value: "", label: tx("materials.filter.every") }, ...agentOptions, { value: "all", label: label(tx, "kind", "company_info") }];

  return (
    <Page>
      <PageHeader title={tx("materials.title")} subtitle={tx("materials.subtitle")} actions={<LangSwitch />} />

      {editable ? (
        <Card className="flex flex-col gap-6" padding="lg">
          <CardHeader title={tx("materials.upload.title")} description={tx("materials.upload.hint", { mb: maxMb })} />
          <div className="grid grid-cols-1 gap-5 md:grid-cols-2 xl:grid-cols-3">
            <Field label={tx("materials.field.agent")} required>
              <Select options={agentOptions} value={agent} onValueChange={chooseAgent} disabled={kind === "company_info"} />
            </Field>
            <Field label={tx("materials.field.kind")} required hint={kind === "company_info" ? label(tx, "agent", "all") : undefined}>
              <Select options={kinds.map((value) => ({ value, label: label(tx, "kind", value) }))} value={kind} onValueChange={setKind} />
            </Field>
            {onboarding ? (
              <Field label={tx("materials.field.role")} hint={tx("materials.field.role.hint")} required={kind === "lesson"}>
                <Input value={role} maxLength={120} onChange={(e) => setRole(e.target.value)} list="hr-material-roles" />
              </Field>
            ) : null}
            <Field label={tx("materials.field.title")} hint={tx("materials.field.title.hint")}>
              <Input value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} />
            </Field>
            <Field label={tx("materials.field.file")} required>
              <FileField value={file} onChange={setFile} accept={accept} maxSizeMb={maxMb} />
            </Field>
          </div>
          <datalist id="hr-material-roles">
            {(data?.roles ?? []).map((r) => (
              <option key={r.role} value={r.role} />
            ))}
          </datalist>
          <div className="flex justify-end">
            <Button
              leadingIcon={<Upload />}
              loading={uploadMaterial.isPending}
              disabled={!file || (onboarding && kind === "lesson" && !role.trim())}
              onClick={submit}
            >
              {tx("materials.action.upload")}
            </Button>
          </div>
        </Card>
      ) : null}

      <Card className="flex flex-col gap-6" padding="lg">
        <CardHeader
          title={tx("materials.list.title")}
          actions={<Select aria-label={tx("materials.col.agent")} options={filterOptions} value={filter} onValueChange={setFilter} className="w-[220px]" />}
        />
        {isError ? (
          <EmptyState framed title={tx("common.error")} description={errorText(tx, error)} />
        ) : (
          <DataTable
            columns={columns}
            data={rows}
            loading={isLoading}
            getRowId={(m) => String(m.id)}
            empty={<EmptyState title={tx("materials.list.empty")} description={tx("materials.list.emptyHint")} />}
            defaultSort={{ id: "date", desc: true }}
          />
        )}
      </Card>

      <ConfirmDialog
        open={removing !== null}
        onOpenChange={(open) => !open && setRemoving(null)}
        title={tx("materials.remove.title")}
        description={removing ? tx("materials.remove.body", { title: removing.title }) : undefined}
        confirmLabel={tx("materials.remove")}
        cancelLabel={tx("common.close")}
        tone="danger"
        loading={removeMaterial.isPending}
        onConfirm={() => {
          if (!removing) return;
          removeMaterial.mutate(removing.id, {
            onSuccess: () => {
              toast.success(tx("materials.removed"));
              setRemoving(null);
            },
            onError: (err) => toast.error(tx("common.error"), { description: errorText(tx, err) }),
          });
        }}
      />
    </Page>
  );
}
