// Documents tab (frames 27–28): Personal Documents (drop zone when empty) and Payslips tables.
import { useRef, useState } from "react";
import { FileDown, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { IconButton } from "@/components/ui";
import { t, useT } from "@/i18n";
import { ConfirmDialog, DataTable, UploadDropzone, type DataTableColumn } from "@/components/shared";
import { useAddDocuments, useRemoveDocument } from "../../api/hooks";
import { downloadDocument } from "../../api/employees";
import type { DocumentKind, EmployeeDocument, EmployeeRecord } from "../../data/types";
import { SectionCard } from "./SectionCard";

const ACCEPT = ".pdf,.docx,.xlsx,.jpg,.jpeg,.png";

async function downloadFile(employee: EmployeeRecord, doc: EmployeeDocument) {
  try {
    await downloadDocument(employee.id, doc.id, doc.name);
  } catch {
    toast.error(t("employees.documents.downloadError", { name: doc.name }));
  }
}

function DocumentSection({ employee, kind, title }: { employee: EmployeeRecord; kind: DocumentKind; title: string }) {
  const t = useT();
  const inputRef = useRef<HTMLInputElement>(null);
  const add = useAddDocuments();
  const remove = useRemoveDocument();
  const [deleting, setDeleting] = useState<EmployeeDocument | null>(null);
  const docs = employee.documents.filter((doc) => doc.kind === kind);

  const upload = (files: readonly File[]) => {
    if (files.length === 0) return;
    add.mutate(
      { id: employee.id, kind, files },
      {
        onSuccess: () => toast.success(t("employees.documents.uploaded", { count: files.length })),
        onError: (error) => toast.error(t("employees.documents.uploadError"), { description: error instanceof Error ? error.message : undefined }),
      },
    );
  };

  const columns: DataTableColumn<EmployeeDocument>[] = [
    { id: "name", header: t("employees.documents.documentName"), accessor: "name", sortable: false },
    {
      id: "actions",
      header: t("common.label.action"),
      align: "right",
      width: 120,
      cell: (doc) => (
        <span className="flex justify-end gap-2">
          <IconButton
            tone="edit"
            aria-label={t("employees.documents.downloadAria", { name: doc.name })}
            disabled={!doc.hasFile}
            title={doc.hasFile ? undefined : t("employees.documents.noFile")}
            onClick={() => void downloadFile(employee, doc)}
          >
            <FileDown />
          </IconButton>
          <IconButton tone="delete" aria-label={t("employees.documents.deleteAria", { name: doc.name })} onClick={() => setDeleting(doc)}>
            <Trash2 />
          </IconButton>
        </span>
      ),
    },
  ];

  return (
    <>
      <SectionCard title={title} action="add" actionLabel={t("employees.documents.uploadTo", { title })} onAction={() => inputRef.current?.click()} divider={false}>
        <input
          ref={inputRef}
          type="file"
          multiple
          accept={ACCEPT}
          className="sr-only"
          tabIndex={-1}
          aria-hidden
          onChange={(event) => {
            upload(Array.from(event.target.files ?? []));
            event.target.value = "";
          }}
        />
        {docs.length === 0 ? (
          <UploadDropzone
            value={[]}
            onChange={upload}
            accept={ACCEPT}
            maxSizeMb={10}
            disabled={add.isPending}
            title={t("employees.documents.dropTitle")}
            subtitle={t("employees.documents.dropSubtitle")}
            buttonLabel={t("common.action.uploadFile")} className="[&>div:first-child]:min-h-[380px] [&>div:first-child]:border-0" />
        ) : (
          <DataTable aria-label={title} columns={columns} data={docs} footer="none" density="sm" />
        )}
      </SectionCard>
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(open) => !open && setDeleting(null)}
        title={t("employees.documents.deleteTitle")}
        description={deleting ? t("employees.documents.deleteDescription", { name: deleting.name }) : undefined}
        confirmLabel={t("common.confirm.delete")}
        cancelLabel={t("common.confirm.cancel")}
        loading={remove.isPending}
        onConfirm={() => {
          if (!deleting) return;
          const name = deleting.name;
          remove.mutate({ id: employee.id, documentId: deleting.id }, { onSuccess: () => { setDeleting(null); toast.success(t("employees.documents.deleted", { name })); }, onError: () => toast.error(t("employees.documents.deleteError")) });
        }}
      />
    </>
  );
}

export function DocumentsTab({ employee }: { employee: EmployeeRecord }) {
  const t = useT();
  return (
    <>
      <DocumentSection employee={employee} kind="PERSONAL" title={t("employees.documents.personal")} />
      <DocumentSection employee={employee} kind="PAYSLIP" title={t("employees.documents.payslips")} />
    </>
  );
}
