// Sales import for the sales percent: a file (.xlsx / .csv, up to 10 MB) and a month are checked first (dry run): the
// server guesses the seller / amount / date columns, matches sellers to employees and refuses closed months. It also
// shows, never saves, the importer's own sales and (for a manager) those of anyone but a direct report, and the rows
// whose amount reads two ways ("0.500"): while there is one, "Save" waits for a fixed file. Changing a column runs the
// check again; "Save" stores the same with dryRun=0. Below: the figures already saved for a month.
import { useMemo, useRef, useState } from "react";
import { RefreshCw, Save } from "lucide-react";
import { toast } from "sonner";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { CardHeader } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { DataTable, type DataTableColumn } from "@/components/shared/data-table";
import { EmptyState } from "@/components/shared/empty-state";
import { FormGrid } from "@/components/shared/page";
import { FileField } from "@/components/shared/upload";
import { useT } from "@/i18n";
import { formatInteger } from "@/lib/format";
import type { SalesFigure, SalesImportAnswer, SalesMapping } from "../../data/types-v2";
import { useImportSales, useSalesFigures } from "../../api/queries-v2";
import { currentMonth, monthLabel, parseCount, som, somUnit, toastError } from "../../lib/v2";
import { MonthSelect } from "./fields";

type Matched = SalesImportAnswer["matched"][number];
type Unmatched = SalesImportAnswer["unmatched"][number];
type Refused = NonNullable<SalesImportAnswer["refused"]>[number];
type BadRow = NonNullable<SalesImportAnswer["badRows"]>[number];

const mappingOf = (answer: SalesImportAnswer): SalesMapping => ({
  seller: answer.mapping.seller ?? "",
  amount: answer.mapping.amount ?? "",
  date: answer.mapping.date ?? "",
});

const sampleText = (answer: SalesImportAnswer | null, column: string) => {
  if (!answer || !column) return undefined;
  const values = (answer.samples[column] ?? []).filter((value) => value !== null && value !== undefined && String(value).trim() !== "").slice(0, 3);
  return values.length ? values.map((value) => String(value)).join(", ") : undefined;
};

export function SalesImportSection() {
  const t = useT();
  const mutation = useImportSales();
  const [month, setMonth] = useState(currentMonth());
  const [file, setFile] = useState<File | null>(null);
  const [answer, setAnswer] = useState<SalesImportAnswer | null>(null);
  const [mapping, setMapping] = useState<SalesMapping | null>(null);
  const [sheet, setSheet] = useState<string | undefined>(undefined);
  const [headerRow, setHeaderRow] = useState("");
  const [pending, setPending] = useState<"check" | "save" | null>(null);
  const [savedMonth, setSavedMonth] = useState(currentMonth());
  const request = useRef(0);

  /** Runs the check (or the save) with the current choices plus `next`; an answer to an older request is dropped. */
  const run = (dryRun: boolean, next: { file?: File | null; month?: string; mapping?: SalesMapping | null; sheet?: string; headerRow?: string } = {}) => {
    const chosenFile = next.file !== undefined ? next.file : file;
    if (!chosenFile) return;
    const chosenMonth = next.month ?? month;
    const chosenMapping = next.mapping !== undefined ? next.mapping : mapping;
    const chosenSheet = next.sheet !== undefined ? next.sheet : sheet;
    const chosenHeader = parseCount(next.headerRow ?? headerRow);
    const id = (request.current += 1);
    setPending(dryRun ? "check" : "save");
    mutation.mutate(
      {
        file: chosenFile,
        month: chosenMonth,
        dryRun,
        sheet: chosenSheet || undefined,
        headerRow: chosenHeader !== null && chosenHeader > 0 ? chosenHeader : undefined,
        mapping: chosenMapping ?? undefined,
      },
      {
        onSuccess: (result) => {
          if (id !== request.current) return;
          setAnswer(result);
          setMapping(mappingOf(result));
          setSheet(result.sheet || undefined);
          setHeaderRow(result.headerRow ? String(result.headerRow) : "");
          if (result.saved) {
            toast.success(t("payrollV2.import.toast.saved", { month: monthLabel(chosenMonth), id: result.importId ?? "—" }));
            setSavedMonth(chosenMonth);
          }
        },
        onError: (error) => {
          if (id !== request.current) return;
          toastError(error);
        },
        onSettled: () => {
          if (id === request.current) setPending(null);
        },
      },
    );
  };

  const chooseFile = (next: File | null) => {
    setFile(next);
    setAnswer(null);
    setMapping(null);
    setSheet(undefined);
    setHeaderRow("");
    if (next) run(true, { file: next, mapping: null, sheet: "", headerRow: "" });
  };

  const chooseMonth = (next: string) => {
    setMonth(next);
    if (file) run(true, { month: next });
  };

  const chooseColumn = (key: keyof SalesMapping, column: string) => {
    const next = { ...(mapping ?? { seller: "", amount: "", date: "" }), [key]: column };
    setMapping(next);
    if (next.seller && next.amount) run(true, { mapping: next });
  };

  const headers = useMemo(() => [...new Set((answer?.headers ?? []).filter((header) => header.trim() !== ""))], [answer?.headers]);
  const columnOptions = headers.map((header) => ({ value: header, label: header }));
  const refused = answer?.refused ?? [];
  const badRows = answer?.badRows ?? [];
  const badCount = answer?.badRowsCount ?? badRows.length;
  const canSave = Boolean(
    file && answer && !answer.saved && answer.matched.length > 0 && badCount === 0 && mapping?.seller && mapping.amount && pending === null,
  );
  const matchedTotal = answer?.matched.reduce((sum, row) => sum + row.amount, 0) ?? 0;
  const unmatchedTotal = answer?.unmatched.reduce((sum, row) => sum + row.amount, 0) ?? 0;

  const matchedColumns = useMemo<DataTableColumn<Matched>[]>(
    () => [
      { id: "name", header: t("payrollV2.field.employee"), accessor: "name", minWidth: 180 },
      { id: "employeeNo", header: t("payrollV2.import.column.employeeNo"), accessor: "employeeNo", minWidth: 100 },
      { id: "month", header: t("payrollV2.import.column.month"), accessor: "month", minWidth: 120, cell: (row) => monthLabel(row.month) },
      { id: "rows", header: t("payrollV2.import.column.rows"), accessor: "rows", align: "right", minWidth: 80, cell: (row) => formatInteger(row.rows) },
      { id: "amount", header: t("payrollV2.import.column.amount"), accessor: "amount", align: "right", minWidth: 130, cell: (row) => som(row.amount) },
    ],
    [t],
  );
  const refusedColumns = useMemo<DataTableColumn<Refused>[]>(
    () => [
      { id: "name", header: t("payrollV2.field.employee"), accessor: "name", minWidth: 180 },
      { id: "month", header: t("payrollV2.import.column.month"), accessor: "month", minWidth: 120, cell: (row) => monthLabel(row.month) },
      { id: "reason", header: t("payrollV2.import.column.reason"), accessor: "reason", minWidth: 170, cell: (row) => t(`payrollV2.import.refusedReason.${row.reason}`) },
      { id: "amount", header: t("payrollV2.import.column.amount"), accessor: "amount", align: "right", minWidth: 130, cell: (row) => som(row.amount) },
    ],
    [t],
  );
  const badColumns = useMemo<DataTableColumn<BadRow>[]>(
    () => [
      { id: "row", header: t("payrollV2.import.column.row"), accessor: "row", align: "right", minWidth: 80, cell: (row) => formatInteger(row.row) },
      { id: "seller", header: t("payrollV2.import.column.seller"), accessor: "seller", minWidth: 200 },
      { id: "value", header: t("payrollV2.import.column.value"), accessor: "value", minWidth: 140, cell: (row) => <span className="font-mono">{row.value}</span> },
      {
        id: "reason",
        header: t("payrollV2.import.column.reason"),
        accessor: "reason",
        minWidth: 180,
        cell: (row) => t(row.reason === "unreadable" ? "payrollV2.import.badReason.unreadable" : "payrollV2.import.badReason.ambiguous"),
      },
    ],
    [t],
  );
  const unmatchedColumns = useMemo<DataTableColumn<Unmatched>[]>(
    () => [
      { id: "seller", header: t("payrollV2.import.column.seller"), accessor: "seller", minWidth: 200 },
      { id: "rows", header: t("payrollV2.import.column.rows"), accessor: "rows", align: "right", minWidth: 80, cell: (row) => formatInteger(row.rows) },
      { id: "amount", header: t("payrollV2.import.column.amount"), accessor: "amount", align: "right", minWidth: 130, cell: (row) => som(row.amount) },
    ],
    [t],
  );

  return (
    <div className="flex flex-col gap-7">
      <CardHeader title={t("payrollV2.import.title")} description={t("payrollV2.import.description")} />

      <FormGrid columns={2}>
        <Field label={t("payrollV2.import.month")} required hint={t("payrollV2.import.monthHint")}>
          <MonthSelect value={month} onValueChange={chooseMonth} back={24} ahead={1} />
        </Field>
        <Field label={t("payrollV2.import.file")} required hint={t("payrollV2.import.fileHint")}>
          <FileField value={file} onChange={chooseFile} accept=".xlsx,.csv" maxSizeMb={10} placeholder={t("payrollV2.import.filePlaceholder")} />
        </Field>
      </FormGrid>

      {pending === "check" && !answer ? <p className="text-sm font-medium text-ink-2" aria-live="polite">{t("payrollV2.import.checking")}</p> : null}

      {answer ? (
        <section aria-labelledby="sales-import-columns" className="flex flex-col gap-5 rounded-card border border-line p-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h3 id="sales-import-columns" className="text-base font-semibold text-ink">
              {t("payrollV2.import.columns")}
            </h3>
            <Button variant="outline" size="sm" leadingIcon={<RefreshCw />} loading={pending === "check"} disabled={pending !== null} onClick={() => run(true)}>
              {t("payrollV2.import.recheck")}
            </Button>
          </div>
          <FormGrid columns={answer.sheets.length > 1 ? 3 : 2}>
            {answer.sheets.length > 1 ? (
              <Field label={t("payrollV2.import.sheet")}>
                <Select
                  options={answer.sheets.map((name) => ({ value: name, label: name }))}
                  value={sheet ?? ""}
                  onValueChange={(next) => {
                    setSheet(next);
                    setMapping(null);
                    run(true, { sheet: next, mapping: null, headerRow: "" });
                  }}
                />
              </Field>
            ) : null}
            <Field label={t("payrollV2.import.headerRow")} hint={t("payrollV2.import.headerRowHint")}>
              <Input
                inputMode="numeric"
                value={headerRow}
                onChange={(event) => setHeaderRow(event.target.value)}
                onBlur={() => {
                  const value = parseCount(headerRow);
                  if (value !== null && value > 0 && value !== answer.headerRow) run(true, { headerRow, mapping: null });
                }}
              />
            </Field>
          </FormGrid>
          <FormGrid columns={3}>
            <Field label={t("payrollV2.import.map.seller")} required hint={sampleText(answer, mapping?.seller ?? "") && t("payrollV2.import.sample", { values: sampleText(answer, mapping?.seller ?? "") ?? "" })}>
              <Select options={columnOptions} value={mapping?.seller ?? ""} onValueChange={(value) => chooseColumn("seller", value)} placeholder={t("payrollV2.import.chooseColumn")} />
            </Field>
            <Field label={t("payrollV2.import.map.amount")} required hint={sampleText(answer, mapping?.amount ?? "") && t("payrollV2.import.sample", { values: sampleText(answer, mapping?.amount ?? "") ?? "" })}>
              <Select options={columnOptions} value={mapping?.amount ?? ""} onValueChange={(value) => chooseColumn("amount", value)} placeholder={t("payrollV2.import.chooseColumn")} />
            </Field>
            <Field
              label={t("payrollV2.import.map.date")}
              hint={sampleText(answer, mapping?.date ?? "") ? t("payrollV2.import.sample", { values: sampleText(answer, mapping?.date ?? "") ?? "" }) : t("payrollV2.import.map.dateHint")}
            >
              <Select options={[{ value: "", label: t("payrollV2.import.noDateColumn") }, ...columnOptions]} value={mapping?.date ?? ""} onValueChange={(value) => chooseColumn("date", value)} />
            </Field>
          </FormGrid>
          {headers.length === 0 ? <Alert tone="warn">{t("payrollV2.import.noHeaders")}</Alert> : null}

          <div className="flex flex-wrap gap-2" aria-live="polite">
            <Badge tone="neutral" caps={false} size="lg">
              {t("payrollV2.import.summary.rows", { count: formatInteger(answer.rows) })}
            </Badge>
            <Badge tone="success" caps={false} size="lg">
              {t("payrollV2.import.summary.matched", { count: formatInteger(answer.matched.length), amount: somUnit(matchedTotal) })}
            </Badge>
            <Badge tone={answer.unmatched.length ? "warn" : "neutral"} caps={false} size="lg">
              {t("payrollV2.import.summary.unmatched", { count: formatInteger(answer.unmatched.length), amount: somUnit(unmatchedTotal) })}
            </Badge>
            {refused.length ? (
              <Badge tone="danger" caps={false} size="lg">
                {t("payrollV2.import.summary.refused", { count: formatInteger(refused.length) })}
              </Badge>
            ) : null}
            {badCount ? (
              <Badge tone="danger" caps={false} size="lg">
                {t("payrollV2.import.summary.badRows", { count: formatInteger(badCount) })}
              </Badge>
            ) : null}
            {answer.months.length ? (
              <Badge tone="info" caps={false} size="lg">
                {t("payrollV2.import.summary.months", { months: answer.months.map(monthLabel).join(", ") })}
              </Badge>
            ) : null}
          </div>

          {answer.closedMonths.length ? (
            <Alert tone="danger">{t("payrollV2.import.closedMonths", { months: answer.closedMonths.map(monthLabel).join(", ") })}</Alert>
          ) : null}
          {answer.saved ? <Alert tone="success">{t("payrollV2.import.savedNote", { id: answer.importId ?? "—" })}</Alert> : null}

          <div className="flex flex-col gap-3">
            <h4 className="text-sm font-semibold text-ink">{t("payrollV2.import.matchedTitle")}</h4>
            <DataTable
              aria-label={t("payrollV2.import.matchedTitle")}
              columns={matchedColumns}
              data={answer.matched}
              getRowId={(row) => `${row.employeeId}-${row.month}`}
              density="sm"
              defaultPageSize={10}
              pageSizeOptions={[10, 25, 50]}
              minWidth={640}
              empty={<EmptyState size="sm" title={t("payrollV2.import.matchedEmpty")} />}
            />
          </div>

          {badCount ? (
            <div className="flex flex-col gap-3">
              <h4 className="text-sm font-semibold text-ink">{t("payrollV2.import.badRowsTitle")}</h4>
              <Alert tone="danger">
                {t("payrollV2.import.badRowsNote")}
                {badCount > badRows.length ? ` ${t("payrollV2.import.badRowsMore", { count: formatInteger(badCount), shown: formatInteger(badRows.length) })}` : ""}
              </Alert>
              <DataTable
                aria-label={t("payrollV2.import.badRowsTitle")}
                columns={badColumns}
                data={badRows}
                getRowId={(row) => String(row.row)}
                density="sm"
                defaultPageSize={10}
                pageSizeOptions={[10, 25, 50]}
                minWidth={480}
              />
            </div>
          ) : null}

          {refused.length ? (
            <div className="flex flex-col gap-3">
              <h4 className="text-sm font-semibold text-ink">{t("payrollV2.import.refusedTitle")}</h4>
              <Alert tone="warn">{t("payrollV2.import.refusedNote")}</Alert>
              <DataTable
                aria-label={t("payrollV2.import.refusedTitle")}
                columns={refusedColumns}
                data={refused}
                getRowId={(row) => `${row.employeeId}-${row.month}`}
                density="sm"
                defaultPageSize={10}
                pageSizeOptions={[10, 25, 50]}
                minWidth={600}
              />
            </div>
          ) : null}

          {answer.unmatched.length ? (
            <div className="flex flex-col gap-3">
              <h4 className="text-sm font-semibold text-ink">{t("payrollV2.import.unmatchedTitle")}</h4>
              <Alert tone="warn">{t("payrollV2.import.unmatchedNote")}</Alert>
              <DataTable
                aria-label={t("payrollV2.import.unmatchedTitle")}
                columns={unmatchedColumns}
                data={answer.unmatched}
                getRowId={(row) => row.seller}
                density="sm"
                defaultPageSize={10}
                pageSizeOptions={[10, 25, 50]}
                minWidth={480}
              />
            </div>
          ) : null}

          <div className="flex flex-wrap items-center justify-end gap-3 border-t border-line pt-5">
            <p className="mr-auto text-xs font-medium text-ink-3">{t("payrollV2.import.saveHint")}</p>
            <Button size="md" leadingIcon={<Save />} loading={pending === "save"} disabled={!canSave} onClick={() => run(false)}>
              {t("payrollV2.action.save")}
            </Button>
          </div>
        </section>
      ) : null}

      <SavedSales month={savedMonth} onMonthChange={setSavedMonth} />
    </div>
  );
}

function SavedSales({ month, onMonthChange }: { month: string; onMonthChange: (month: string) => void }) {
  const t = useT();
  const figures = useSalesFigures(month);
  const total = (figures.data ?? []).reduce((sum, row) => sum + row.amount, 0);
  const columns = useMemo<DataTableColumn<SalesFigure>[]>(
    () => [
      { id: "name", header: t("payrollV2.field.employee"), accessor: "name", minWidth: 180 },
      { id: "employeeNo", header: t("payrollV2.import.column.employeeNo"), accessor: "employeeNo", minWidth: 100 },
      { id: "importId", header: t("payrollV2.import.column.importId"), accessor: "importId", minWidth: 90, cell: (row) => (row.importId === null ? t("payrollV2.import.manual") : `#${row.importId}`) },
      { id: "amount", header: t("payrollV2.import.column.amount"), accessor: "amount", align: "right", minWidth: 140, cell: (row) => som(row.amount) },
    ],
    [t],
  );

  return (
    <section aria-labelledby="sales-saved-title" className="flex flex-col gap-4 border-t border-line pt-7">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h3 id="sales-saved-title" className="text-base font-semibold text-ink">
            {t("payrollV2.import.savedTitle")}
          </h3>
          <p className="mt-1 text-sm font-medium text-ink-2">{t("payrollV2.import.savedTotal", { amount: somUnit(total) })}</p>
        </div>
        <div className="w-full sm:w-56">
          <MonthSelect size="sm" aria-label={t("payrollV2.import.savedMonthAria")} value={month} onValueChange={onMonthChange} back={24} ahead={1} />
        </div>
      </div>
      {figures.isError ? (
        <EmptyState size="sm" title={t("payrollV2.state.loadError")} action={<Button size="sm" onClick={() => figures.refetch()}>{t("payrollV2.action.retry")}</Button>} />
      ) : (
        <DataTable
          aria-label={t("payrollV2.import.savedTitle")}
          columns={columns}
          data={figures.data ?? []}
          getRowId={(row) => `${row.employeeId}-${row.month}`}
          loading={figures.isPending}
          density="sm"
          defaultPageSize={10}
          pageSizeOptions={[10, 25, 50]}
          minWidth={560}
          empty={<EmptyState size="sm" title={t("payrollV2.import.savedEmpty", { month: monthLabel(month) })} />}
        />
      )}
    </section>
  );
}
