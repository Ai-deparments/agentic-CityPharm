// Ish haqi → Xodimlar ish haqi (owner 20.11): every employee of the month in one dense table (sticky head and first
// column, numbers right-aligned), own columns and hidden ones, a bonus from the row, the total of any column following
// the filters, "Oyni yopish" in three steps, and the month's archive (edit requests, finance's decision, the journal).
// Every figure comes from the server (sheet.compute): the page never adds money up itself.
import { useMemo, useState } from "react";
import { useSearchParams } from "react-router";
import { ChevronLeft, ChevronRight, CircleHelp, Columns3, Download, FileClock, History, Lock, LockOpen, Pencil, Plus, X } from "lucide-react";
import { toast } from "sonner";
import { Alert, Avatar, Button, Drawer, Input, Popover, PopoverContent, PopoverTrigger, Select, Textarea, Tooltip, toOptions } from "@/components/ui";
import { DataTable, type DataTableColumn, PersonCell } from "@/components/shared";
import { Card } from "@/components/ui/card";
import { Page, PageHeader } from "@/components/shared/page";
import { EmptyState } from "@/components/shared/empty-state";
import { useLocaleStore, useT } from "@/i18n";
import { HttpError } from "@/lib/http";
import { formatDate, formatDateTime, formatInteger } from "@/lib/format";
import { currentMonthRange } from "@/lib/company-date";
import { cn } from "@/lib/cn";
import { useSession } from "@/lib/session";
import {
  type Sheet,
  type SheetColumn,
  type SheetFilters,
  type SheetRow,
  useAddBonus,
  useCancelBonus,
  useFinishEdit,
  useSetCell,
  useSheet,
  useSheetChanges,
} from "../api/sheet-api";
import { CloseMonthDialog } from "../components/sheet/close-month-dialog";
import { ColumnsDialog } from "../components/sheet/columns-dialog";
import { RequestEditDialog } from "../components/sheet/request-edit-dialog";
import { JournalDrawer } from "../components/sheet/journal-drawer";
import { SheetGrid } from "../components/sheet/sheet-grid";

const MONTH = /^\d{4}-\d{2}$/;
const NUMERIC = new Set(["money", "int", "percent", "number"]);

/** Text cells kept short so the money fits at 1440: "Chilonzor filiali" → "Chilonzor" (the full name on hover). */
function shortText(key: string, value: string) {
  return key === "filial" ? value.replace(/\s+filiali$/i, "") : value;
}

function shiftMonth(month: string, by: number): string {
  const [y, m] = month.split("-").map(Number);
  const d = new Date(Date.UTC(y, m - 1 + by, 1));
  return `${d.getUTCFullYear()}-${String(d.getUTCMonth() + 1).padStart(2, "0")}`;
}

export function formatCell(type: SheetColumn["type"], value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === "") return "—";
  if (typeof value === "string") return value;
  if (value === 0 && (type === "money" || type === "int")) return "—";
  if (type === "money") return formatInteger(value);
  if (type === "percent") return `${String(Math.round(value * 100) / 100).replace(".", ",")}%`;
  if (type === "number") return String(Math.round(value * 100) / 100).replace(".", ",");
  return formatInteger(value);
}

export function errorText(error: unknown, fallback: string): string {
  if (error instanceof HttpError) {
    const field = Object.values(error.fields ?? {})[0];
    return field && field.length > 12 ? field : error.message || fallback;
  }
  return fallback;
}

export function SalarySheetPage() {
  const t = useT();
  const locale = useLocaleStore((s) => s.locale);
  const [params, setParams] = useSearchParams();
  const thisMonth = currentMonthRange().from.slice(0, 7);
  const month = MONTH.test(params.get("month") ?? "") ? (params.get("month") as string) : thisMonth;
  const filters: SheetFilters = { filial: params.get("filial") ?? "", bolim: params.get("bolim") ?? "", lavozim: params.get("lavozim") ?? "" };
  const query = useSheet(month, filters);
  const sheet = query.data;
  const canEdit = useSession((s) => s.can("hr.payroll.edit"));
  const canAdmin = useSession((s) => s.can("hr.payroll_admin.edit"));
  const canDecide = useSession((s) => s.can("hr.payroll_finance.edit"));
  const [totalKey, setTotalKey] = useState<string | null>(null);
  const [dialog, setDialog] = useState<null | "columns" | "close" | "request">(null);
  const [journalOpen, setJournalOpen] = useState(false);
  const [personId, setPersonId] = useState<number | null>(null);
  const finish = useFinishEdit();

  const set = (patch: Record<string, string>) => {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(patch)) {
      if (v) next.set(k, v);
      else next.delete(k);
    }
    setParams(next, { replace: true });
  };

  const label = (c: SheetColumn) => (locale === "ru" ? c.ru : c.uz);
  const visible = useMemo(() => {
    const shown = sheet ? sheet.columns.filter((c) => !c.hidden) : [];
    return [...shown.filter((c) => c.key !== "qolga"), ...shown.filter((c) => c.key === "qolga")];    // "in hand" pinned last
  }, [sheet]);
  const numericCols = useMemo(() => (sheet ? sheet.columns.filter((c) => NUMERIC.has(c.type)) : []), [sheet]);
  const selected = totalKey && numericCols.some((c) => c.key === totalKey) ? totalKey : (sheet?.defaultTotal ?? "qolga");
  const selectedCol = numericCols.find((c) => c.key === selected);
  const closed = sheet?.status === "CLOSED";
  const editable = (c: SheetColumn) => canEdit && sheet && (closed ? sheet.editing && c.editClosed : c.editOpen);
  const filtered = Boolean(filters.filial || filters.bolim || filters.lavozim);

  const finishEdit = () =>
    finish.mutate({ month }, { onSuccess: () => toast.success(t("payrollSheet.req.finished")), onError: (e) => toast.error(errorText(e, t("payrollV2.error.generic"))) });

  return (
    <Page className="gap-5">
      <Card className="flex min-w-0 flex-col gap-5">
        <PageHeader
          title={t("payrollSheet.title")}
          subtitle={sheet ? t("payrollSheet.subtitle", { month: locale === "ru" ? sheet.label.ru : sheet.label.uz, count: sheet.countAll }) : " "}
          actions={
            <div className="flex items-center gap-1 rounded-full border border-line bg-surface p-1 max-sm:w-full max-sm:justify-between">
              <button type="button" aria-label={t("payrollSheet.prevMonth")} className="grid size-9 place-items-center rounded-full text-ink-2 transition-colors duration-150 hover:bg-subtle hover:text-ink active:scale-[0.97]" onClick={() => set({ month: shiftMonth(month, -1) })}>
                <ChevronLeft className="size-4" />
              </button>
              <span className="min-w-[132px] text-center text-sm font-semibold text-ink">{sheet ? (locale === "ru" ? sheet.label.ru : sheet.label.uz) : month}</span>
              <button type="button" aria-label={t("payrollSheet.nextMonth")} className="grid size-9 place-items-center rounded-full text-ink-2 transition-colors duration-150 hover:bg-subtle hover:text-ink active:scale-[0.97] disabled:opacity-40" disabled={month >= thisMonth} onClick={() => set({ month: shiftMonth(month, 1) })}>
                <ChevronRight className="size-4" />
              </button>
            </div>
          }
        />

        {sheet ? (
          <MonthState sheet={sheet} canEdit={canEdit} canDecide={canDecide}>
            {closed ? (
              <Button size="sm" variant="secondary" leadingIcon={<History />} onClick={() => setJournalOpen(true)}>
                {t(canDecide && sheet.pendingRequest ? "payrollSheet.journal.decide" : "payrollSheet.journal.button")}
                {sheet.pendingRequest ? <span className="ml-1 size-2 rounded-full bg-warn" aria-hidden /> : null}
              </Button>
            ) : null}
            {canEdit && !closed ? (
              <Button size="sm" variant="secondary" leadingIcon={<Columns3 />} className="max-sm:flex-1" onClick={() => setDialog("columns")}>
                {t("payrollSheet.columns")}
              </Button>
            ) : null}
            {canEdit && !closed ? (
              <Button size="sm" leadingIcon={<Lock />} className="max-sm:flex-1" onClick={() => setDialog("close")}>
                {t("payrollSheet.close")}
              </Button>
            ) : null}
            {canEdit && closed && !sheet.editing && !sheet.pendingRequest ? (
              <Button size="sm" variant="secondary" leadingIcon={<Pencil />} onClick={() => setDialog("request")}>
                {t("payrollSheet.requestEdit")}
              </Button>
            ) : null}
            {canEdit && closed && sheet.editing ? (
              <Button size="sm" loading={finish.isPending} onClick={finishEdit}>
                {t("payrollSheet.finishEdit")}
              </Button>
            ) : null}
          </MonthState>
        ) : null}

        {sheet ? (
          <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
            <div className="-mx-1 flex items-center gap-2 overflow-x-auto px-1 pb-1 [scrollbar-width:none] lg:pb-0" role="group" aria-label={t("payrollSheet.filter.all")}>
              {(["filial", "bolim", "lavozim"] as const).map((key) => (
                <div key={key} className={cn("shrink-0", key === "lavozim" ? "w-[188px]" : "w-[168px]")}>
                  <Select
                    size="sm"
                    aria-label={t(`payrollSheet.filter.${key}`)}
                    value={filters[key] ?? ""}
                    onValueChange={(v) => set({ [key]: v })}
                    options={toOptions(sheet.options[key], t(`payrollSheet.filter.all.${key}`))}
                    className={cn("rounded-full", filters[key] && "border-brand bg-[var(--hr-brand-soft)] font-semibold text-ink")}
                  />
                </div>
              ))}
              {filtered ? (
                <button type="button" onClick={() => set({ filial: "", bolim: "", lavozim: "" })}
                  className="inline-flex h-9 shrink-0 items-center gap-1.5 rounded-full px-3 text-[13px] font-semibold text-ink-2 transition-colors duration-150 hover:bg-subtle hover:text-ink">
                  <X className="size-3.5" aria-hidden /> {t("payrollSheet.filter.reset")}
                </button>
              ) : null}
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <Legend sheet={sheet} canEdit={canEdit} />
              <Button
                size="sm"
                variant="secondary"
                leadingIcon={<Download />}
                title={t(filtered ? "payrollSheet.export.hintFiltered" : "payrollSheet.export.hint")}
                onClick={() => {
                  const q = new URLSearchParams({ month, lang: locale });
                  for (const k of ["filial", "bolim", "lavozim"] as const) if (filters[k]) q.set(k, filters[k]);
                  window.location.assign(`/api/hr/payroll/sheet/export?${q}`);
                }}
              >
                {t("payrollSheet.export")}
              </Button>
            </div>
          </div>
        ) : null}

        {sheet ? (
          <div className="flex flex-wrap items-center gap-x-6 gap-y-3 rounded-2xl bg-subtle px-4 py-3 sm:px-5">
            <div className="min-w-0">
              <div className="w-[208px]">
                <Select
                  size="sm"
                  aria-label={t("payrollSheet.total.of")}
                  value={selectedCol?.key ?? ""}
                  onValueChange={setTotalKey}
                  options={numericCols.map((c) => ({ value: c.key, label: `${t("payrollSheet.total.label")}: ${shortLabel(c, locale)}` }))}
                  className="rounded-full bg-surface"
                />
              </div>
            </div>
            <p className="whitespace-nowrap text-2xl font-bold tabular-nums text-ink" data-testid="sheet-total">
              {selectedCol ? formatCell(selectedCol.type, sheet.totals[selectedCol.key]) : "—"}
              {selectedCol?.type === "money" ? <span className="ml-1.5 text-sm font-semibold text-ink-3">{t("common.money.currency")}</span> : null}
              {selectedCol?.type === "percent" ? <span className="ml-1.5 text-sm font-medium text-ink-3">{t("payrollSheet.total.avg")}</span> : null}
            </p>
            <p className="text-sm text-ink-2 sm:ml-auto">
              {t("payrollSheet.total.people", { count: sheet.count })}
              {filtered ? <span className="text-ink-3"> · {t("payrollSheet.total.filtered", { all: sheet.countAll })}</span> : null}
            </p>
          </div>
        ) : null}
        {query.isError ? (
          <Alert tone="danger">{t("payrollSheet.loadError")}</Alert>
        ) : !sheet ? (
          <DataTable columns={[]} data={[]} loading footer="none" />
        ) : sheet.rows.length === 0 ? (
          <EmptyState size="sm" title={t("payrollSheet.empty")} description={t("payrollSheet.emptyHint")} />
        ) : (
          <SheetTable sheet={sheet} columns={visible} onPick={setTotalKey} editable={editable} month={month} canEdit={canEdit} onPerson={(r) => setPersonId(r.employeeId)} />
        )}
        <p className="text-xs font-medium text-ink-3">{t("payrollSheet.total.hint")} {t("payrollSheet.mcpNote")}</p>
      </Card>

      {sheet ? <PersonDrawer sheet={sheet} employeeId={personId} onClose={() => setPersonId(null)} editable={editable} canEdit={canEdit} /> : null}
      {sheet ? <JournalDrawer sheet={sheet} open={journalOpen} onOpenChange={setJournalOpen} canDecide={canDecide} columnLabel={(k) => columnName(sheet, k, locale)} /> : null}

      {sheet && dialog === "columns" ? <ColumnsDialog sheet={sheet} canAdmin={canAdmin} onClose={() => setDialog(null)} /> : null}
      {sheet && dialog === "close" ? <CloseMonthDialog sheet={sheet} onClose={() => setDialog(null)} /> : null}
      {sheet && dialog === "request" ? <RequestEditDialog month={month} label={locale === "ru" ? sheet.label.ru : sheet.label.uz} onClose={() => setDialog(null)} /> : null}
    </Page>
  );
}

/** Short one-line headers (owner 20.11); the long wording goes to the "?" hint. */
const SHORT: Record<string, { uz: string; ru: string }> = {
  filial: { uz: "Filial / Boʻlim", ru: "Филиал / отдел" },
  oklad: { uz: "Oklad", ru: "Оклад" },
  kelmagan: { uz: "Kelmagan", ru: "Пропуски" },
  oklad_davomat: { uz: "Davomat boʻyicha", ru: "По посещаемости" },
  bonus: { uz: "Bonus", ru: "Бонус" },
  kpi: { uz: "KPI", ru: "KPI" },
  karta: { uz: "Kartada", ru: "На карте" },
  qolga: { uz: "Qoʻlga", ru: "На руки" },
};
const NOSORT = new Set(["kelmagan", "oklad_davomat", "kpi", "karta"]);
const HINT = new Set(["kelmagan", "oklad_davomat", "kpi", "karta", "qolga"]);

function shortLabel(c: SheetColumn, locale: string) {
  const s = SHORT[c.key];
  return s ? (locale === "ru" ? s.ru : s.uz) : locale === "ru" ? c.ru : c.uz;
}

function HeaderHint({ text }: { text: string }) {
  return (
    <Tooltip content={text}>
      <span tabIndex={-1} className="inline-grid size-3.5 place-items-center rounded-full text-ink-3 hover:text-ink" aria-label={text}>
        <CircleHelp className="size-3.5" aria-hidden />
      </span>
    </Tooltip>
  );
}

/** The month's table on its own grid (sheet-grid.tsx: pinned head, name, «Qoʻlga» and totals row) with the totals as
 * the last band. Dense enough for 1440 without sideways scrolling: the position under the name, branch and department
 * in one cell, absent / working days in one, the KPI percent under the KPI amount. Each stays its own column for
 * hiding, filters and the API. */
function SheetTable({
  sheet,
  columns: all,
  onPick,
  editable,
  month,
  canEdit,
  onPerson,
}: {
  sheet: Sheet;
  columns: SheetColumn[];
  onPick: (k: string) => void;
  editable: (c: SheetColumn) => boolean | undefined | null | "" | Sheet;
  month: string;
  canEdit: boolean;
  onPerson: (r: SheetRow) => void;
}) {
  const t = useT();
  const locale = useLocaleStore((s) => s.locale);
  const closed = sheet.status === "CLOSED";
  const changed = useChangedCells(sheet, closed && (sheet.editing || sheet.edited));
  const has = (key: string) => all.some((c) => c.key === key);
  const byKey = (key: string) => sheet.columns.find((c) => c.key === key) as SheetColumn;
  const hint = (key: string) => t(`payrollSheet.hint.${key}` as "payrollSheet.hint.qolga", { pct: sheet.kpiPercent });
  const head = (c: SheetColumn) => (
    <span className="inline-flex max-w-[112px] items-center gap-1 text-balance">
      {shortLabel(c, locale)}
      {c.key === "karta" && sheet.onec === "1c_demo" ? <span className="text-[10px] font-medium text-ink-3">{t("payrollSheet.onecDemo")}</span> : null}
      {c.custom && c.kind === "formula" ? <span className="text-[10px] font-medium text-ink-3">fx</span> : null}
      {HINT.has(c.key) ? <HeaderHint text={hint(c.key)} /> : null}
    </span>
  );
  const money = (v: unknown) => <span className={cn(!v && "text-ink-3")}>{formatCell("money", v as number | null)}</span>;
  const total = (key: string) => (
    <button type="button" className="tabular-nums hover:underline" onClick={() => onPick(key)}>
      {formatCell(byKey(key)?.type ?? "money", sheet.totals[key])}
    </button>
  );
  const cell = (row: SheetRow, key: string, compact?: boolean) => (
    <CellContent compact={compact} row={row} column={byKey(key)} sheet={sheet} editable={Boolean(editable(byKey(key)))} month={month} closed={closed} canEdit={canEdit} changed={changed.get(`${row.employeeId}:${key}`)} />
  );

  const cols: DataTableColumn<SheetRow>[] = [
    {
      id: "employee",
      header: t("payrollSheet.col.employee"),
      accessor: (r) => r.name,
      minWidth: 168,
      cell: (r) => (
        <button type="button" className="block max-w-[150px] text-left sm:max-w-[184px] hover:[&_p:first-child]:text-brand" onClick={() => onPerson(r)} title={t("payrollSheet.person.open")}>
          <PersonCell
            name={r.name}
            secondary={[has("lavozim") ? r.values.lavozim : null, r.employeeNo, ...noteText(r.note, t)].filter(Boolean).join(" · ")}
            avatar={<Avatar name={r.name} size="xs" />}
          />
        </button>
      ),
    },
  ];
  const place = has("filial") || has("bolim");
  if (place) {
    cols.push({
      id: "filial",
      header: has("filial") && has("bolim") ? shortLabel(byKey("filial"), locale) : shortLabel(byKey(has("filial") ? "filial" : "bolim"), locale),
      accessor: (r) => `${r.values.filial ?? ""} ${r.values.bolim ?? ""}`,
      sortable: false,
      cell: (r) => (
        <div className="min-w-0 max-w-[118px]" title={[r.values.filial, r.values.bolim].filter(Boolean).join(" · ")}>
          {has("filial") ? <p className="truncate text-xs font-semibold text-ink">{shortText("filial", String(r.values.filial ?? "—"))}</p> : null}
          {has("bolim") ? <p className="truncate text-[11px] font-medium text-ink-3">{String(r.values.bolim ?? "—")}</p> : null}
        </div>
      ),
      className: "px-2.5",
      headerClassName: "px-2.5",
    });
  }
  const num = (c: SheetColumn, render?: (r: SheetRow) => React.ReactNode, footer?: boolean): DataTableColumn<SheetRow> => ({
    id: c.key,
    header: head(c),
    accessor: (r) => (typeof r.values[c.key] === "number" ? (r.values[c.key] as number) : null),
    align: "right",
    cell: render ?? ((r) => cell(r, c.key)),
    // "in hand" stays on screen when own columns make the table wider than the page (owner: money always visible)
    className: cn("whitespace-nowrap px-2 tabular-nums text-ink", c.key === "qolga" && "pl-4 pr-4 text-[14px] font-bold"),
    headerClassName: cn("px-2 leading-4", c.key === "qolga" && "pl-4 pr-4 text-ink"),
    sortable: footer !== false && !NOSORT.has(c.key),        // arrows only where sorting helps: room for the money at 1440
  });
  for (const c of all) {
    if (["filial", "bolim", "lavozim", "ish_kuni", "kpi_foiz", "ushlanma", "naqd", "qolga"].includes(c.key)) continue;
    if (c.key === "kelmagan") {
      cols.push(
        num(c, (r) => (
          <span title={r.noAttendance ? t("payrollSheet.noAttendanceShort") : undefined}>
            {r.noAttendance ? <span className="text-ink-3">—</span> : cell(r, "kelmagan")}
            {has("ish_kuni") ? <span className="text-ink-3"> / {formatInteger(Number(r.values.ish_kuni ?? 0))}</span> : null}
          </span>
        )),
      );
      continue;
    }
    if (c.key === "kpi") {
      cols.push(
        num(c, (r) => (
          <span className="inline-flex items-baseline justify-end gap-1.5">
            {money(r.values.kpi)}
            {has("kpi_foiz") ? <span className="text-[11px] font-medium text-ink-3">{cell(r, "kpi_foiz", true)}</span> : null}
          </span>
        )),
      );
      continue;
    }
    if (c.type === "text") continue;
    cols.push(num(c));
  }
  // the extra amounts, when switched on, before "in hand"
  for (const key of ["ushlanma", "naqd"]) if (has(key)) cols.push(num(byKey(key)));
  if (has("qolga")) cols.push(num(byKey("qolga")));

  const footerCells: Record<string, React.ReactNode> = {
    employee: (
      <span className="inline-flex items-baseline gap-2">
        {t("payrollSheet.total.label")}
        <span className="text-xs font-medium text-ink-2">{t("payrollSheet.total.people", { count: sheet.count })}</span>
      </span>
    ),
  };
  for (const c of cols) if (c.id !== "employee" && c.id !== "filial") footerCells[c.id] = total(c.id);

  return (
    <SheetGrid
      ariaLabel={t("payrollSheet.title")}
      columns={cols}
      rows={sheet.rows}
      rowId={(r) => String(r.employeeId)}
      footer={footerCells}
      pinLeft="employee"
      pinRight={has("qolga") ? "qolga" : undefined}
    />
  );
}

/** Cells changed after the month was closed: employee:column → first "before", last "after" (owner 20.11: yellow). */
function useChangedCells(sheet: Sheet, on: boolean) {
  const changes = useSheetChanges(sheet.month, on);
  return useMemo(() => {
    const map = new Map<string, { before: string; after: string }>();
    for (const c of [...(changes.data?.items ?? [])].sort((a, b) => a.id - b.id)) {
      if (c.employeeId === null || c.column.startsWith("__") || !c.requestId) continue;
      const k = `${c.employeeId}:${c.column}`;
      map.set(k, { before: map.get(k)?.before ?? c.before, after: c.after });
    }
    return map;
  }, [changes.data]);
}

/** A person's month on the side (owner 20.11): oklad → minus absences → + bonus + KPI + own columns = in hand, the
 * fields that can be changed right now, and this person's history in the month. */
function PersonDrawer({ sheet, employeeId, onClose, editable, canEdit }: { sheet: Sheet; employeeId: number | null; onClose: () => void; editable: (c: SheetColumn) => unknown; canEdit: boolean }) {
  const t = useT();
  const locale = useLocaleStore((s) => s.locale);
  const row = sheet.rows.find((r) => r.employeeId === employeeId);
  const changes = useSheetChanges(sheet.month, employeeId !== null);
  const closed = sheet.status === "CLOSED";
  if (!row) return null;
  const v = (k: string) => Number(row.values[k] ?? 0);
  const f = (n: number) => formatInteger(Math.round(n));
  const name = (k: string) => columnName(sheet, k, locale);
  const extra = sheet.columns.filter((c) => c.custom && c.addToTotal && v(c.key));
  const lines: [string, string, boolean?][] = [
    [name("oklad"), f(v("oklad"))],
    [
      `− ${name("kelmagan")}${row.noAttendance ? "" : `: ${v("kelmagan")} / ${v("ish_kuni")} ${t("payrollSheet.calc.day")}`}`,
      row.noAttendance ? t("payrollSheet.noAttendanceShort") : `− ${f(v("oklad") - v("oklad_davomat"))}`,
    ],
    [`= ${name("oklad_davomat")}`, f(v("oklad_davomat")), true],
    [`+ ${name("bonus")}`, v("bonus") ? f(v("bonus")) : "—"],
    [`+ KPI (${v("kpi_foiz")}%)`, v("kpi") ? f(v("kpi")) : "—"],
    ...extra.map((c): [string, string] => [`+ ${shortLabel(c, locale)}`, f(v(c.key))]),
  ];
  const fields = sheet.columns.filter((c) => c.type !== "text" && (editable(c) || (c.key === "bonus" && !closed)));
  const history = (changes.data?.items ?? []).filter((c) => c.employeeId === row.employeeId);
  return (
    <Drawer
      open={employeeId !== null}
      onOpenChange={(o) => !o && onClose()}
      size="md"
      title={row.name}
      description={[row.values.lavozim, row.values.filial, row.values.bolim, row.employeeNo].filter(Boolean).join(" · ")}
    >
      <div className="flex flex-col gap-6">
        <section>
          <p className="mb-2 text-sm font-bold text-ink">{t("payrollSheet.person.calc")}</p>
          <dl className="divide-y divide-line rounded-control border border-line text-[13px]">
            {lines.map(([k, val, strong]) => (
              <div key={k} className="flex items-center justify-between gap-3 px-4 py-2">
                <dt className={cn("text-ink-2", strong && "font-semibold text-ink")}>{k}</dt>
                <dd className={cn("tabular-nums text-ink", strong && "font-semibold")}>{val}</dd>
              </div>
            ))}
            <div className="flex items-center justify-between gap-3 bg-app px-4 py-2.5">
              <dt className="font-bold text-ink">= {name("qolga")}</dt>
              <dd className="text-[15px] font-bold tabular-nums text-ink">{f(v("qolga"))} <span className="text-xs font-medium text-ink-3">{t("common.money.currency")}</span></dd>
            </div>
            <div className="flex items-center justify-between gap-3 px-4 py-2 text-ink-3">
              <dt>{name("karta")}{sheet.onec === "1c_demo" ? ` · ${t("payrollSheet.onecDemo")}` : ""} / {name("naqd")}</dt>
              <dd className="tabular-nums">{f(v("karta"))} / {f(v("qolga") - v("karta"))}</dd>
            </div>
          </dl>
        </section>
        {fields.length && canEdit ? (
          <section>
            <p className="mb-2 text-sm font-bold text-ink">{t("payrollSheet.person.fields")}</p>
            <div className="divide-y divide-line rounded-control border border-line">
              {fields.map((c) => (
                <div key={c.key} className="flex items-center justify-between gap-3 px-4 py-2 text-[13px]">
                  <span className="text-ink-2">{shortLabel(c, locale)}</span>
                  <CellContent row={row} column={c} sheet={sheet} editable month={sheet.month} closed={closed} canEdit={canEdit} />
                </div>
              ))}
            </div>
          </section>
        ) : null}
        <section>
          <p className="mb-2 text-sm font-bold text-ink">{t("payrollSheet.person.history")}</p>
          {history.length === 0 ? (
            <p className="text-sm text-ink-3">{t("payrollSheet.person.noHistory")}</p>
          ) : (
            <ul className="divide-y divide-line rounded-control border border-line">
              {history.map((c) => (
                <li key={c.id} className="flex flex-wrap items-baseline justify-between gap-2 px-4 py-2 text-[13px]">
                  <span className="text-ink">
                    <span className="font-semibold">{name(c.column)}</span>: <span className="tabular-nums">{num(c.before)} → {num(c.after)}</span>
                  </span>
                  <span className="text-xs text-ink-3">{c.by} · {formatDateTime(c.at)}</span>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </Drawer>
  );
}

function columnName(sheet: Sheet, key: string, locale: string) {
  const c = sheet.columns.find((x) => x.key === key);
  return c ? shortLabel(c, locale) : key;
}

/** The month's state in one line (owner 26.11: «понятные состояния»): an icon, what it means for the person reading
 * it, and the actions that fit it. Open → green-quiet; closed → grey with the lock; editing by finance's leave → amber;
 * a request waiting → grey with a dot. */
function MonthState({ sheet, canEdit, canDecide, children }: { sheet: Sheet; canEdit: boolean; canDecide: boolean; children: React.ReactNode }) {
  const t = useT();
  const closed = sheet.status === "CLOSED";
  const date = sheet.closedAt ? formatDate(sheet.closedAt) : "";
  const kind = !closed ? "open" : sheet.editing ? "editing" : sheet.pendingRequest ? "pending" : "closed";
  const look = {
    open: { icon: <LockOpen />, ring: "bg-[var(--hr-ok-soft)] text-[var(--hr-ok)]", title: t("payrollSheet.status.open"), text: t(canEdit ? "payrollSheet.state.open" : "payrollSheet.state.openView") },
    closed: { icon: <Lock />, ring: "bg-disabled text-ink-2", title: t("payrollSheet.status.closedOn", { date }) + (sheet.edited ? ` · ${t("payrollSheet.status.edited")}` : ""), text: t("payrollSheet.banner.readOnly") },
    editing: { icon: <Pencil />, ring: "bg-[var(--hr-warn-soft)] text-[var(--hr-warn)]", title: t("payrollSheet.state.editingTitle"), text: t("payrollSheet.banner.editing") },
    pending: { icon: <FileClock />, ring: "bg-disabled text-ink-2", title: t("payrollSheet.state.pendingTitle"), text: t(canDecide ? "payrollSheet.banner.decide" : "payrollSheet.banner.pending") },
  }[kind];
  return (
    <div
      className={cn(
        "flex flex-col gap-3 rounded-2xl border px-4 py-3 sm:flex-row sm:items-center sm:justify-between",
        kind === "editing" ? "border-[color:var(--hr-warn)]/30 bg-[var(--hr-warn-soft)]" : "border-line bg-surface",
      )}
      data-state={kind}
    >
      <div className="flex min-w-0 items-start gap-3">
        <span className={cn("grid size-9 shrink-0 place-items-center rounded-full [&_svg]:size-4", look.ring)} aria-hidden>{look.icon}</span>
        <div className="min-w-0">
          <p className="text-sm font-semibold text-ink">{look.title}</p>
          <p className="text-[13px] leading-5 text-ink-2">{look.text}</p>
        </div>
      </div>
      <div className="flex shrink-0 flex-wrap items-center gap-2">{children}</div>
    </div>
  );
}

/** "✎ editable · ƒ calculated" — only where something can be changed right now. */
function Legend({ sheet, canEdit }: { sheet: Sheet; canEdit: boolean }) {
  const t = useT();
  const editing = canEdit && (sheet.status === "OPEN" || sheet.editing);
  if (!editing) return null;
  return (
    <p className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs font-medium text-ink-3 lg:mr-2">
      <span className="inline-flex items-center gap-1.5"><span className="inline-block h-3.5 w-6 rounded-[5px] border border-dashed border-line-strong" aria-hidden /> {t("payrollSheet.legend.edit")}</span>
      <span className="inline-flex items-center gap-1"><span className="font-serif italic">ƒ</span> {t("payrollSheet.legend.calcShort")}</span>
    </p>
  );
}

function noteText(note: string, t: ReturnType<typeof useT>) {
  return note
    .split(",")
    .filter(Boolean)
    .map((n) => (n.startsWith("hired:") ? t("payrollSheet.hiredFrom", { date: formatDate(n.slice(6)) }) : t("payrollSheet.leftOn", { date: formatDate(n.slice(5)) })));
}

/** How a calculated cell came out, in numbers ("7 000 000 − 1 kun × 333 333 = 6 666 667"). */
function explain(row: SheetRow, key: string, sheet: Sheet, t: ReturnType<typeof useT>): string {
  const v = (k: string) => Number(row.values[k] ?? 0);
  const f = (n: number) => formatInteger(Math.round(n));
  if (key === "oklad_davomat") {
    if (row.noAttendance) return t("payrollSheet.noAttendance");
    const days = v("ish_kuni") || 1;
    return v("kelmagan")
      ? `${f(v("oklad"))} − ${v("kelmagan")} ${t("payrollSheet.calc.day")} × ${f(v("oklad") / days)} = ${f(v("oklad_davomat"))}`
      : `${f(v("oklad"))} − 0 = ${f(v("oklad_davomat"))}`;
  }
  if (key === "kpi") return `${f(v("oklad_davomat"))} × ${v("kpi_foiz")}% = ${f(v("kpi"))}`;
  if (key === "naqd") return `${f(v("qolga"))} − ${f(v("karta"))} = ${f(v("naqd"))}`;
  if (key === "qolga") {
    const extra = sheet.columns.filter((c) => c.custom && c.addToTotal && v(c.key));
    const parts = [v("oklad_davomat"), v("bonus"), v("kpi"), ...extra.map((c) => v(c.key))].filter((n, i) => i === 0 || n);
    return `${parts.map(f).join(" + ")} = ${f(v("qolga"))}`;
  }
  const c = sheet.columns.find((x) => x.key === key);
  if (c?.kind === "formula") return `${c.formula} → ${formatCell(c.type, row.values[key])}`;
  return "";
}

const CALC = new Set(["oklad_davomat", "kpi", "naqd", "qolga"]);

function CellContent({ row, column, sheet, editable, month, closed, canEdit, changed, compact }: { compact?: boolean; row: SheetRow; column: SheetColumn; sheet: Sheet; editable: boolean; month: string; closed: boolean; canEdit: boolean; changed?: { before: string; after: string } }) {
  const t = useT();
  const value = row.values[column.key];
  const text = formatCell(column.type, value);
  if (column.key === "bonus" && !closed && canEdit) return <BonusCell row={row} month={month} canEdit={canEdit} />;
  if (editable) return <InlineCell compact={compact} row={row} column={column} month={month} text={text} closed={closed} kpiPercent={sheet.kpiPercent} changed={changed} />;
  const how = CALC.has(column.key) || column.kind === "formula" ? explain(row, column.key, sheet, t) : "";
  const body = <span className={cn((value === null || value === 0) && "text-ink-3", changed && "rounded-sm bg-warn-soft px-1")}>{text}</span>;
  const tip = changed ? `${t("payrollSheet.changed")}: ${num(changed.before)} → ${num(changed.after)}` : how;
  return tip ? (
    <Tooltip content={tip}>
      <span tabIndex={-1} className="cursor-default">{body}</span>
    </Tooltip>
  ) : (
    body
  );
}

function num(v: string) {
  if (!v) return "—";
  const n = Number(v);
  return Number.isFinite(n) ? formatInteger(n) : v;
}

/** An editable cell looks like a field: a thin frame, a pencil on hover; click, type, Enter saves, Esc cancels. */
function InlineCell({ row, column, month, text, closed, kpiPercent, changed, compact }: { compact?: boolean; row: SheetRow; column: SheetColumn; month: string; text: string; closed: boolean; kpiPercent: number; changed?: { before: string; after: string } }) {
  const t = useT();
  const save = useSetCell();
  const raw = row.values[column.key];
  const [editing, setEditing] = useState(false);
  const [value, setValue] = useState("");
  const start = () => {
    setValue(raw === null || raw === undefined ? "" : String(raw));
    setEditing(true);
  };
  const commit = () => {
    const next = value.trim() === "" ? null : value.trim().replace(/\s/g, "").replace(",", ".");
    if (String(raw ?? "") === String(next ?? "")) return setEditing(false);
    save.mutate(
      { month, employeeId: row.employeeId, column: column.key, value: next },
      {
        onSuccess: () => {
          toast.success(t("payrollSheet.cell.saved"));
          setEditing(false);
        },
        onError: (e) => toast.error(errorText(e, t("payrollV2.error.validation"))),
      },
    );
  };
  if (editing) {
    return (
      <input
        autoFocus
        inputMode="decimal"
        aria-label={`${column.uz} — ${row.name}`}
        className={cn(compact ? "h-6 w-[52px]" : "h-7 w-[92px]", "rounded-sm border border-brand bg-surface px-1.5 text-right text-xs font-semibold tabular-nums text-ink outline-none")}
        value={value}
        disabled={save.isPending}
        placeholder={column.key === "kpi_foiz" ? `${kpiPercent}` : ""}
        onChange={(e) => setValue(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter") commit();
          if (e.key === "Escape") setEditing(false);
        }}
        onBlur={() => setEditing(false)}
        onClick={(e) => e.stopPropagation()}
      />
    );
  }
  const title = changed ? `${t("payrollSheet.changed")}: ${num(changed.before)} → ${num(changed.after)}` : t("payrollSheet.cell.clickToEdit");
  if (compact) {
    // the KPI percent next to the amount: small, gray, dotted; a click changes it (owner 20.11: one line, no chip)
    return (
      <button
        type="button"
        title={title}
        onClick={(e) => {
          e.stopPropagation();
          start();
        }}
        className={cn("cursor-text tabular-nums text-ink-3 underline decoration-dotted underline-offset-2 hover:text-brand", changed && "rounded-sm bg-warn-soft px-0.5")}
      >
        {text}
      </button>
    );
  }
  return (
    <button
      type="button"
      title={title}
      onClick={(e) => {
        e.stopPropagation();
        start();
      }}
      className={cn(
        "group/cell relative inline-flex h-7 min-w-[56px] cursor-text items-center justify-end rounded-[7px] border border-dashed border-line-strong bg-transparent px-2 tabular-nums transition-colors duration-150 hover:border-solid hover:border-brand hover:bg-surface",
        closed && "border-warn/50",
        changed && "bg-warn-soft",
      )}
    >
      <Pencil className="absolute -left-4 size-3 text-ink-3 opacity-0 group-hover/cell:opacity-100" aria-hidden />
      <span className={cn((raw === null || raw === 0) && "text-ink-3")}>{text}</span>
    </button>
  );
}

function BonusCell({ row, month, canEdit }: { row: SheetRow; month: string; canEdit: boolean }) {
  const t = useT();
  const add = useAddBonus();
  const cancel = useCancelBonus();
  const [amount, setAmount] = useState("");
  const [reason, setReason] = useState("");
  const [open, setOpen] = useState(false);
  const total = Number(row.values.bonus ?? 0);
  const submit = () =>
    add.mutate(
      { month, employeeId: row.employeeId, amount: amount.replace(/\s/g, ""), reason },
      {
        onSuccess: () => {
          toast.success(t("payrollSheet.bonus.added"));
          setAmount("");
          setReason("");
          setOpen(false);
        },
        onError: (e) => toast.error(errorText(e, t("payrollV2.error.validation"))),
      },
    );
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <button
          type="button"
          onClick={(e) => e.stopPropagation()}
          className="group/cell relative inline-flex h-7 min-w-[56px] cursor-text items-center justify-end rounded-[7px] border border-dashed border-line-strong bg-transparent px-2 tabular-nums transition-colors duration-150 hover:border-solid hover:border-brand hover:bg-surface"
          aria-label={t("payrollSheet.bonus.title", { name: row.name })}
        >
          <Pencil className="absolute -left-4 size-3 text-ink-3 opacity-0 group-hover/cell:opacity-100" aria-hidden />
          <span className={cn(total === 0 && "text-ink-3")}>{total === 0 ? "—" : formatInteger(total)}</span>
        </button>
      </PopoverTrigger>
      <PopoverContent align="end" className="w-[340px]" onClick={(e) => e.stopPropagation()}>
        <p className="text-sm font-bold text-ink">{t("payrollSheet.bonus.title", { name: row.name })}</p>
        {canEdit ? (
          <form
            className="mt-3 flex flex-col gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              submit();
            }}
          >
            <Input size="sm" autoFocus inputMode="numeric" placeholder={t("payrollSheet.bonus.amount")} value={amount} onChange={(e) => setAmount(e.target.value)} aria-label={t("payrollSheet.bonus.amount")} />
            <Input size="sm" placeholder={t("payrollSheet.bonus.reasonPh")} value={reason} onChange={(e) => setReason(e.target.value)} aria-label={t("payrollSheet.bonus.reason")} />
            <Button type="submit" size="sm" loading={add.isPending} disabled={!amount || !reason.trim()}>
              {t("payrollSheet.bonus.add")}
            </Button>
          </form>
        ) : null}
        <p className="mt-4 text-xs font-semibold text-ink-3">{t("payrollSheet.bonus.given")}</p>
        {row.bonuses.length === 0 ? (
          <p className="mt-1 text-sm text-ink-3">{t("payrollSheet.bonus.none")}</p>
        ) : (
          <ul className="mt-1 divide-y divide-line">
            {row.bonuses.map((b) => (
              <li key={b.id} className="flex items-start justify-between gap-3 py-2 text-sm">
                <div className="min-w-0">
                  <div className="font-semibold tabular-nums text-ink">{formatInteger(b.amount)} {t("common.money.currency")}</div>
                  <div className="text-xs text-ink-2">{b.reason}</div>
                  <div className="text-[11px] text-ink-3">{b.by}, {formatDate(b.at)}</div>
                </div>
                {canEdit ? (
                  <Button variant="ghost" size="sm" className="h-7 px-2 text-xs" loading={cancel.isPending} onClick={() => cancel.mutate({ id: b.id }, { onSuccess: () => toast.success(t("payrollSheet.bonus.cancelled")) })}>
                    {t("payrollSheet.bonus.remove")}
                  </Button>
                ) : null}
              </li>
            ))}
          </ul>
        )}
      </PopoverContent>
    </Popover>
  );
}
