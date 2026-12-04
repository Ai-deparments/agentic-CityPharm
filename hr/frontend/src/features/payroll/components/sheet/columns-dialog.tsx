// "Ustunlar" (owner 20.11: "сделай понятным"): one list of the table's columns — a switch to show or hide each, drag to
// change the order, and for own columns the months they belong to ("faqat shu oy" / "shu oy va keyingi oylar"). A new
// column is made step by step: name and kind (a number typed per person, a formula, or a percent of a column) → the
// value (the formula field colours and suggests as you type, examples in one click, a live preview on three people) →
// added to "Qoʻlga" or not, which months → a last look → Saqlash. A closed month is never touched: it keeps its columns.
import { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { GripVertical, Plus, Trash2 } from "lucide-react";
import { Badge, Button, Field, Input, Modal, RadioCard, RadioCardGroup, Select, Stepper, Switch } from "@/components/ui";
import { useLocaleStore, useT } from "@/i18n";
import { formatInteger } from "@/lib/format";
import { cn } from "@/lib/cn";
import { type ColumnScope, type CustomColumnInput, type FormulaPreview, type Sheet, checkFormula, useSaveSheetConfig } from "../../api/sheet-api";
import { errorText } from "../../pages/salary-sheet-page";
import { type FormulaColumn, FormulaEditor, localError } from "./formula-editor";

const FORMULA_KEYS = ["oklad", "ish_kuni", "kelmagan", "ushlanma", "oklad_davomat", "bonus", "kpi_foiz", "kpi", "karta", "naqd", "qolga"];
const AFTER_TOTAL = new Set(["qolga", "karta", "naqd"]);
const PERCENT_OF = ["oklad", "oklad_davomat", "bonus", "kpi", "qolga"];

type Kind = "manual" | "formula" | "percent";
interface Draft {
  label: string;
  kind: Kind;
  formula: string;
  percentOf: string;
  percent: string;
  addToTotal: boolean;
  scope: ColumnScope;
}
const EMPTY: Draft = { label: "", kind: "manual", formula: "=", percentOf: "oklad", percent: "5", addToTotal: false, scope: "month" };

const UZ = ["Yanvar", "Fevral", "Mart", "Aprel", "May", "Iyun", "Iyul", "Avgust", "Sentabr", "Oktabr", "Noyabr", "Dekabr"];
const RU = ["январь", "февраль", "март", "апрель", "май", "июнь", "июль", "август", "сентябрь", "октябрь", "ноябрь", "декабрь"];

function monthName(month: string, locale: string) {
  const [y, m] = month.split("-").map(Number);
  return `${(locale === "ru" ? RU : UZ)[m - 1] ?? month} ${y}`;
}

export function ColumnsDialog({ sheet, canAdmin, onClose }: { sheet: Sheet; canAdmin: boolean; onClose: () => void }) {
  const t = useT();
  const locale = useLocaleStore((s) => s.locale);
  const save = useSaveSheetConfig();
  const label = (key: string) => {
    const c = sheet.columns.find((x) => x.key === key);
    return c ? (locale === "ru" ? c.ru : c.uz) : key;
  };
  const [custom, setCustom] = useState<(CustomColumnInput & { here?: boolean })[]>(sheet.allCustom ?? []);
  const [hidden, setHidden] = useState<string[]>(sheet.columns.filter((c) => c.hidden).map((c) => c.key));
  const [order, setOrder] = useState<string[]>(() => {
    const here = sheet.columns.map((c) => c.key);
    return [...here, ...(sheet.allCustom ?? []).map((c) => c.key ?? "").filter((k) => k && !here.includes(k))];
  });
  const [kpi, setKpi] = useState(String(sheet.kpiPercent));
  const [adding, setAdding] = useState(false);
  const [drag, setDrag] = useState<string | null>(null);

  const toggle = (key: string, show: boolean) => setHidden((h) => (show ? h.filter((k) => k !== key) : [...h, key]));
  const move = (from: string, to: string) =>
    setOrder((o) => {
      if (from === to) return o;
      const next = o.filter((k) => k !== from);
      next.splice(next.indexOf(to), 0, from);
      return next;
    });
  const persist = (list: CustomColumnInput[], extraOrder: string[] = order, after?: () => void) =>
    save.mutate(
      { month: sheet.month, hidden, customColumns: list.map(({ here: _h, ...c }: CustomColumnInput & { here?: boolean }) => c), order: extraOrder, ...(canAdmin ? { kpiPercent: kpi } : {}) },
      {
        onSuccess: () => {
          toast.success(t("payrollSheet.cfg.saved"));
          (after ?? onClose)();
        },
        onError: (e) => toast.error(errorText(e, t("payrollV2.error.validation"))),
      },
    );

  const rows = order
    .map((key) => {
      const own = custom.find((c) => c.key === key);
      const base = sheet.columns.find((c) => c.key === key && !c.custom);
      return own ? { key, own } : base ? { key, base } : null;
    })
    .filter(Boolean) as { key: string; own?: CustomColumnInput & { here?: boolean }; base?: Sheet["columns"][number] }[];

  if (adding) {
    return (
      <AddColumn
        sheet={sheet}
        custom={custom}
        label={label}
        saving={save.isPending}
        onBack={() => setAdding(false)}
        onSave={(col) => {
          const list = [...custom, col];
          persist(list, order, onClose);
        }}
      />
    );
  }

  return (
    <Modal
      open
      size="xl"
      showClose
      onOpenChange={(o) => !o && onClose()}
      title={t("payrollSheet.cfg.title")}
      description={t("payrollSheet.cfg.descMonth", { month: monthName(sheet.month, locale) })}
      footer={
        <>
          <Button type="button" variant="outline" onClick={onClose}>{t("payrollV2.action.cancel")}</Button>
          <Button type="button" loading={save.isPending} onClick={() => persist(custom)}>{t("payrollV2.action.save")}</Button>
        </>
      }
    >
      <div className="flex max-h-[62vh] flex-col gap-5 overflow-y-auto pr-1">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="text-sm text-ink-2">{t("payrollSheet.cfg.listHint")}</p>
          <Button type="button" leadingIcon={<Plus />} onClick={() => setAdding(true)}>{t("payrollSheet.cfg.add")}</Button>
        </div>
        <ul className="divide-y divide-line rounded-control border border-line">
          {rows.map(({ key, own, base }) => {
            const shown = !hidden.includes(key);
            const away = own && own.here === false;
            return (
              <li
                key={key}
                draggable
                onDragStart={() => setDrag(key)}
                onDragOver={(e) => {
                  e.preventDefault();
                  if (drag) move(drag, key);
                }}
                onDragEnd={() => setDrag(null)}
                className={cn("flex flex-wrap items-center gap-3 px-3 py-2.5 sm:flex-nowrap", drag === key && "bg-subtle")}
              >
                <GripVertical className="size-4 shrink-0 cursor-grab text-ink-3" aria-label={t("payrollSheet.cfg.drag")} />
                <div className="min-w-0 flex-1">
                  <p className={cn("truncate text-sm font-semibold", away ? "text-ink-3" : "text-ink")}>{own ? own.label : label(key)}</p>
                  <p className="truncate text-xs text-ink-3">
                    {own
                      ? [
                          t(own.kind === "formula" ? "payrollSheet.cfg.kindFormula" : "payrollSheet.cfg.kindManual"),
                          own.kind === "formula" ? own.formula : null,
                          away ? t("payrollSheet.cfg.notThisMonth") : null,
                        ]
                          .filter(Boolean)
                          .join(" · ")
                      : base?.editOpen
                        ? t("payrollSheet.cfg.kindEditable")
                        : base?.type === "text"
                          ? t("payrollSheet.cfg.kindInfo")
                          : t("payrollSheet.cfg.kindBase")}
                  </p>
                </div>
                {own ? (
                  own.from ? (
                    <Select
                      size="sm"
                      className="w-[220px]"
                      aria-label={t("payrollSheet.cfg.months")}
                      value={own.scope ?? "onward"}
                      onValueChange={(v) => setCustom((l) => l.map((c) => (c.key === key ? { ...c, scope: v as ColumnScope } : c)))}
                      options={[
                        { value: "month", label: t("payrollSheet.cfg.scopeMonthOnly", { month: monthName(own.from, locale) }) },
                        { value: "onward", label: t("payrollSheet.cfg.scopeFrom", { month: monthName(own.from, locale) }) },
                      ]}
                    />
                  ) : (
                    <Badge tone="neutral" caps={false} size="sm">{t("payrollSheet.cfg.scopeAll")}</Badge>
                  )
                ) : null}
                {own ? (
                  <Select
                    size="sm"
                    className="w-[200px]"
                    aria-label={t("payrollSheet.cfg.addToTotal")}
                    value={own.addToTotal ? "yes" : "no"}
                    onValueChange={(v) => setCustom((l) => l.map((c) => (c.key === key ? { ...c, addToTotal: v === "yes" } : c)))}
                    options={[
                      { value: "yes", label: t("payrollSheet.cfg.inTotal") },
                      { value: "no", label: t("payrollSheet.cfg.notInTotal") },
                    ]}
                  />
                ) : null}
                <Switch checked={shown} disabled={key === "qolga"} onCheckedChange={(v) => toggle(key, v)} aria-label={t("payrollSheet.cfg.show")} />
                {own ? (
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    aria-label={t("payrollSheet.cfg.remove")}
                    leadingIcon={<Trash2 />}
                    onClick={() => setCustom((l) => l.filter((c) => c.key !== key))}
                  />
                ) : (
                  <span className="w-9" />
                )}
              </li>
            );
          })}
        </ul>
        {canAdmin ? (
          <Field label={t("payrollSheet.cfg.kpi")} hint={t("payrollSheet.cfg.kpiHint")} className="max-w-[420px]">
            <Input size="sm" inputMode="decimal" value={kpi} onChange={(e) => setKpi(e.target.value)} trailing={<span className="text-ink-3">%</span>} />
          </Field>
        ) : null}
      </div>
    </Modal>
  );
}

const EXAMPLES = [
  { f: "=oklad*0.1", uz: "Okladning 10%", ru: "10% оклада" },
  { f: "=bonus+kpi", uz: "Bonus va KPI birga", ru: "Бонус и KPI вместе" },
  { f: "=ROUND(oklad/ish_kuni; 0)", uz: "Bir kunlik maosh", ru: "Оплата за день" },
  { f: "=IF(kelmagan=0; 300000; 0)", uz: "Kelmaganlik boʻlmasa 300 000", ru: "300 000, если нет пропусков" },
];

function AddColumn({
  sheet,
  custom,
  label,
  saving,
  onBack,
  onSave,
}: {
  sheet: Sheet;
  custom: CustomColumnInput[];
  label: (k: string) => string;
  saving: boolean;
  onBack: () => void;
  onSave: (c: CustomColumnInput) => void;
}) {
  const t = useT();
  const locale = useLocaleStore((s) => s.locale);
  const [step, setStep] = useState(0);
  const [d, setD] = useState<Draft>(EMPTY);
  const [server, setServer] = useState<{ error?: string; preview?: FormulaPreview[]; busy?: boolean }>({});
  const set = (patch: Partial<Draft>) => setD((x) => ({ ...x, ...patch }));
  const here = custom.filter((c) => (c as { here?: boolean }).here !== false);
  const columns: FormulaColumn[] = useMemo(
    () =>
      [...FORMULA_KEYS.map((k) => ({ key: k, label: label(k) })), ...here.map((c) => ({ key: c.key ?? "", label: c.label }))].filter(
        (c) => c.key && !(d.addToTotal && AFTER_TOTAL.has(c.key)),
      ),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [d.addToTotal, custom],
  );
  const known = useMemo(() => new Set(columns.map((c) => c.key)), [columns]);
  const text = d.kind === "percent" ? `=${d.percentOf}*${(Number(d.percent.replace(",", ".")) || 0) / 100}` : d.formula;
  const local = d.kind === "manual" ? null : localError(text, known, t);
  const column: CustomColumnInput = {
    label: d.label.trim(),
    kind: d.kind === "manual" ? "manual" : "formula",
    format: "money",
    addToTotal: d.addToTotal,
    scope: d.scope,
    from: sheet.month,
    ...(d.kind === "manual" ? {} : { formula: text }),
  };

  // the server's check and the preview on three people, a moment after typing stops
  useEffect(() => {
    if (d.kind === "manual" || local) {
      setServer({});
      return;
    }
    let live = true;
    setServer((s) => ({ ...s, busy: true }));
    const id = setTimeout(() => {
      checkFormula(text, here, sheet.month, { ...column, label: column.label || "x" })
        .then((r) => live && setServer({ error: r.ok ? undefined : r.error, preview: r.preview }))
        .catch(() => live && setServer({}));
    }, 350);
    return () => {
      live = false;
      clearTimeout(id);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [text, d.kind, d.addToTotal, local]);

  const problem = d.kind === "manual" ? null : (local ?? server.error ?? null);
  const can = [Boolean(d.label.trim()), !problem, true, !problem && Boolean(d.label.trim())];
  const steps = [{ label: t("payrollSheet.add.s1") }, { label: t("payrollSheet.add.s2") }, { label: t("payrollSheet.add.s3") }, { label: t("payrollSheet.add.s4") }];
  const month = monthName(sheet.month, locale);

  return (
    <Modal
      open
      size="xl"
      showClose
      onOpenChange={(o) => !o && onBack()}
      title={t("payrollSheet.cfg.add")}
      description={t("payrollSheet.add.desc", { month })}
      footer={
        <>
          <Button type="button" variant="outline" onClick={() => (step === 0 ? onBack() : setStep(step - 1))}>
            {step === 0 ? t("payrollV2.action.cancel") : t("payrollSheet.add.back")}
          </Button>
          {step < 3 ? (
            <Button type="button" disabled={!can[step]} onClick={() => setStep(step + 1)}>{t("payrollSheet.add.next")}</Button>
          ) : (
            <Button type="button" loading={saving} disabled={!can[3]} onClick={() => onSave(column)}>{t("payrollV2.action.save")}</Button>
          )}
        </>
      }
    >
      <div className="flex max-h-[62vh] flex-col gap-5 overflow-y-auto pr-1">
        <Stepper steps={steps} current={step} size="sm" onStepClick={(i) => i < step && setStep(i)} />

        {step === 0 ? (
          <>
            <Field label={t("payrollSheet.add.name")}>
              <Input autoFocus value={d.label} placeholder={t("payrollSheet.add.namePh")} onChange={(e) => set({ label: e.target.value })} />
            </Field>
            <Field label={t("payrollSheet.add.kind")}>
              <RadioCardGroup value={d.kind} onValueChange={(v) => set({ kind: v as Kind })} columns={3}>
                <RadioCard value="manual" label={t("payrollSheet.add.manual")} description={t("payrollSheet.add.manualHint")} />
                <RadioCard value="formula" label={t("payrollSheet.add.formula")} description={t("payrollSheet.add.formulaHint")} />
                <RadioCard value="percent" label={t("payrollSheet.add.percent")} description={t("payrollSheet.add.percentHint")} />
              </RadioCardGroup>
            </Field>
          </>
        ) : null}

        {step === 1 ? (
          <div className="flex items-center justify-between gap-4 rounded-control border border-line px-4 py-3">
            <div>
              <p className="text-sm font-semibold text-ink">{t("payrollSheet.cfg.addToTotal")}</p>
              <p className="text-xs text-ink-3">{t(d.addToTotal ? "payrollSheet.add.totalYesHint" : "payrollSheet.add.totalNoHint")}</p>
            </div>
            <Switch
              checked={d.addToTotal}
              aria-label={t("payrollSheet.cfg.addToTotal")}
              onCheckedChange={(v) => set(v && AFTER_TOTAL.has(d.percentOf) ? { addToTotal: v, percentOf: "oklad" } : { addToTotal: v })}
            />
          </div>
        ) : null}

        {step === 1 ? (
          d.kind === "manual" ? (
            <p className="rounded-control border border-line bg-subtle px-4 py-3 text-sm text-ink-2">{t("payrollSheet.add.manualStep")}</p>
          ) : d.kind === "percent" ? (
            <>
              <div className="flex flex-wrap items-end gap-3">
                <Field label={t("payrollSheet.add.percentValue")} className="w-[140px]">
                  <Input inputMode="decimal" value={d.percent} onChange={(e) => set({ percent: e.target.value })} trailing={<span className="text-ink-3">%</span>} />
                </Field>
                <Field label={t("payrollSheet.add.percentOf")} className="w-[260px]">
                  <Select
                    value={d.percentOf}
                    onValueChange={(v) => set({ percentOf: v })}
                    options={PERCENT_OF.filter((k) => !(d.addToTotal && AFTER_TOTAL.has(k))).map((k) => ({ value: k, label: label(k) }))}
                  />
                </Field>
              </div>
              <p className="text-xs text-ink-3">{t("payrollSheet.add.becomes")}: <span className="font-mono text-ink-2">{text}</span></p>
              <Preview rows={server.preview} busy={server.busy} />
            </>
          ) : (
            <>
              <Field label={t("payrollSheet.add.formula")}>
                <FormulaEditor value={d.formula} onChange={(v) => set({ formula: v })} columns={columns} invalid={Boolean(problem) && d.formula.trim() !== "="} locale={locale} />
              </Field>
              <div className="-mt-2 flex min-h-5 items-center gap-4 text-xs">
                {problem && d.formula.trim() !== "=" ? (
                  <span className="font-semibold text-danger">{problem}</span>
                ) : !problem ? (
                  <span className="font-semibold text-[#12a594]">✓ {t("payrollSheet.cfg.formulaOk")}</span>
                ) : (
                  <span className="text-ink-3">{t("payrollSheet.fx.start")}</span>
                )}
                <span className="ml-auto flex items-center gap-3 text-ink-3">
                  <span><span className="font-semibold text-brand">oklad</span> {t("payrollSheet.fx.legendCol")}</span>
                  <span><span className="font-semibold text-violet">ROUND</span> {t("payrollSheet.fx.legendFn")}</span>
                  <span><span className="text-orange">0.1</span> {t("payrollSheet.fx.legendNum")}</span>
                </span>
              </div>
              <div className="flex flex-wrap gap-2">
                <span className="self-center text-xs font-semibold text-ink-3">{t("payrollSheet.fx.examples")}:</span>
                {EXAMPLES.map((x) => (
                  <Button key={x.f} type="button" size="sm" variant="secondary" onClick={() => set({ formula: x.f })} title={x.f}>
                    {locale === "ru" ? x.ru : x.uz}
                  </Button>
                ))}
              </div>
              <Preview rows={server.preview} busy={server.busy} />
            </>
          )
        ) : null}

        {step === 2 ? (
          <>
            <Field label={t("payrollSheet.add.months")}>
              <RadioCardGroup value={d.scope} onValueChange={(v) => set({ scope: v as ColumnScope })} columns={2}>
                <RadioCard value="month" label={t("payrollSheet.cfg.scopeMonthOnly", { month })} description={t("payrollSheet.add.scopeMonthHint")} />
                <RadioCard value="onward" label={t("payrollSheet.cfg.scopeFrom", { month })} description={t("payrollSheet.add.scopeOnwardHint")} />
              </RadioCardGroup>
            </Field>
            <p className="text-xs text-ink-3">{t("payrollSheet.add.closedNever")}</p>
            {problem ? <p className="text-xs font-semibold text-danger">{problem}</p> : null}
          </>
        ) : null}

        {step === 3 ? (
          <>
            <dl className="divide-y divide-line rounded-control border border-line text-sm">
              {[
                [t("payrollSheet.add.name"), d.label],
                [t("payrollSheet.add.kind"), t(d.kind === "manual" ? "payrollSheet.add.manual" : d.kind === "percent" ? "payrollSheet.add.percent" : "payrollSheet.add.formula")],
                ...(d.kind === "manual" ? [] : [[t("payrollSheet.add.formula"), text]]),
                [t("payrollSheet.add.total"), t(d.addToTotal ? "payrollSheet.add.totalYes" : "payrollSheet.add.totalNo")],
                [t("payrollSheet.add.months"), d.scope === "month" ? t("payrollSheet.cfg.scopeMonthOnly", { month }) : t("payrollSheet.cfg.scopeFrom", { month })],
              ].map(([k, v]) => (
                <div key={k} className="flex items-center justify-between gap-4 px-4 py-2.5">
                  <dt className="text-ink-3">{k}</dt>
                  <dd className={cn("text-right font-semibold text-ink", k === t("payrollSheet.add.formula") && "font-mono")}>{v}</dd>
                </div>
              ))}
            </dl>
            {d.kind === "manual" ? <p className="text-sm text-ink-2">{t("payrollSheet.add.manualStep")}</p> : <Preview rows={server.preview} busy={server.busy} />}
            {problem ? <p className="text-xs font-semibold text-danger">{problem}</p> : null}
          </>
        ) : null}
      </div>
    </Modal>
  );
}

function Preview({ rows, busy }: { rows?: FormulaPreview[]; busy?: boolean }) {
  const t = useT();
  if (!rows?.length) return busy ? <p className="text-xs text-ink-3">{t("payrollSheet.fx.counting")}</p> : null;
  return (
    <div>
      <p className="mb-2 text-xs font-semibold text-ink-3">{t("payrollSheet.fx.preview")}</p>
      <table className="w-full text-[13px]">
        <thead>
          <tr className="bg-app text-xs font-semibold text-ink-2">
            <th className="h-9 rounded-l-control px-3 text-left">{t("payrollSheet.col.employee")}</th>
            <th className="h-9 px-3 text-right">{t("payrollSheet.fx.value")}</th>
            <th className="h-9 rounded-r-control px-3 text-right">Qoʻlga</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.name} className="border-b border-line">
              <td className="h-10 px-3 font-medium text-ink">{r.name}</td>
              <td className="px-3 text-right font-semibold tabular-nums text-ink">{r.value === null ? "—" : formatInteger(r.value)}</td>
              <td className="px-3 text-right tabular-nums text-ink-2">
                {r.qolga !== r.qolgaBefore ? (
                  <>
                    <span className="text-ink-3 line-through">{formatInteger(r.qolgaBefore)}</span> → <span className="font-semibold text-ink">{formatInteger(r.qolga)}</span>
                  </>
                ) : (
                  formatInteger(r.qolga)
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
