// The three rule forms of /payroll/rules: sales percent with KPI tiers, seniority bonuses, lateness fines.
// Each saves only its own keys (POST payroll/rules); tiers and seniority rows replace the whole list.
import { useState, type FormEvent, type ReactNode } from "react";
import { Plus, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { CardHeader } from "@/components/ui/card";
import { Field, FieldError } from "@/components/ui/field";
import { IconButton } from "@/components/ui/icon-button";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { FormGrid } from "@/components/shared/page";
import { tEnum, useT } from "@/i18n";
import type { LatenessUnit, PayrollRules, PayrollRulesUpdate, SeniorityRepeat } from "../../data/types-v2";
import { useSavePayrollRules } from "../../api/queries-v2";
import { parseCount, parsePercent, parseSom, somInput, toastError } from "../../lib/v2";
import { PercentInput, SomInput } from "./fields";

let uidCounter = 0;
const uid = () => `row-${(uidCounter += 1)}`;

const validPercent = (text: string) => {
  const value = parsePercent(text);
  return value !== null && Number(value) > 0 && Number(value) <= 100 ? value : null;
};

function FormFooter({ saving, onReset }: { saving: boolean; onReset: () => void }) {
  const t = useT();
  return (
    <div className="flex flex-wrap justify-end gap-3 border-t border-line pt-6">
      <Button variant="secondary" size="md" onClick={onReset} disabled={saving}>
        {t("payrollV2.rules.reset")}
      </Button>
      <Button type="submit" size="md" loading={saving}>
        {t("payrollV2.action.save")}
      </Button>
    </div>
  );
}

/** Saves a slice of the rules and hands the server's answer back so the form shows what was stored. */
function useRulesSave() {
  const t = useT();
  const save = useSavePayrollRules();
  const run = (patch: PayrollRulesUpdate, onSaved: (rules: PayrollRules) => void) =>
    save.mutate(patch, {
      onSuccess: (rules) => {
        onSaved(rules);
        toast.success(t("payrollV2.rules.toast.saved"));
      },
      onError: (error) => toastError(error),
    });
  return { run, saving: save.isPending };
}

function RowsHeader({ children }: { children: ReactNode }) {
  return <div className="hidden grid-cols-[1fr_200px_40px] gap-4 px-1 text-xs font-semibold text-ink-2 sm:grid">{children}</div>;
}

// ---------------------------------------------------------------- sales percent + KPI tiers
interface TierRow {
  uid: string;
  id?: number;
  minSales: string;
  percent: string;
}

const tiersOf = (rules: PayrollRules): TierRow[] =>
  [...rules.kpiTiers].sort((a, b) => a.minSales - b.minSales).map((tier) => ({ uid: uid(), id: tier.id, minSales: somInput(tier.minSales), percent: tier.percent }));

export function SalesKpiForm({ rules }: { rules: PayrollRules }) {
  const t = useT();
  const { run, saving } = useRulesSave();
  const [enabled, setEnabled] = useState(rules.sales?.enabled ?? false);
  const [percent, setPercent] = useState(rules.sales?.percent ?? "");
  const [labelUz, setLabelUz] = useState(rules.sales?.labelUz ?? t("payrollV2.rules.sales.defaultLabelUz"));
  const [labelRu, setLabelRu] = useState(rules.sales?.labelRu ?? t("payrollV2.rules.sales.defaultLabelRu"));
  const [tiers, setTiers] = useState<TierRow[]>(() => tiersOf(rules));
  const [submitted, setSubmitted] = useState(false);

  const reset = (from: PayrollRules) => {
    setEnabled(from.sales?.enabled ?? false);
    setPercent(from.sales?.percent ?? "");
    setLabelUz(from.sales?.labelUz ?? t("payrollV2.rules.sales.defaultLabelUz"));
    setLabelRu(from.sales?.labelRu ?? t("payrollV2.rules.sales.defaultLabelRu"));
    setTiers(tiersOf(from));
    setSubmitted(false);
  };

  const percentValue = percent.trim() ? validPercent(percent) : null;
  const percentError = !submitted ? undefined : enabled && !percent.trim() ? t("payrollV2.validation.required") : percent.trim() && percentValue === null ? t("payrollV2.validation.percent") : undefined;
  const thresholds = tiers.map((tier) => parseSom(tier.minSales));
  const tierErrors = tiers.map((tier, index) => {
    if (!submitted) return undefined;
    const minor = thresholds[index];
    if (minor === null || minor === undefined || minor <= 0) return t("payrollV2.rules.kpi.thresholdInvalid");
    if (validPercent(tier.percent) === null) return t("payrollV2.validation.percent");
    if (thresholds.findIndex((other) => other === minor) !== index) return t("payrollV2.rules.kpi.duplicate");
    return undefined;
  });
  const labelError = submitted && !labelUz.trim() ? t("payrollV2.validation.required") : undefined;

  const submit = (event: FormEvent) => {
    event.preventDefault();
    setSubmitted(true);
    const sameThreshold = thresholds.some((value, index) => value !== null && thresholds.indexOf(value) !== index);
    const badTier = tiers.some((tier, index) => {
      const minor = thresholds[index];
      return minor === null || minor === undefined || minor <= 0 || validPercent(tier.percent) === null;
    });
    if ((enabled && percentValue === null) || (percent.trim() && percentValue === null) || badTier || sameThreshold || !labelUz.trim()) return;
    const kpiTiers = tiers
      .map((tier, index) => ({ ...(tier.id !== undefined ? { id: tier.id } : {}), minSales: thresholds[index] as number, percent: validPercent(tier.percent) as string }))
      .sort((a, b) => a.minSales - b.minSales);
    run(
      {
        sales: { ...(rules.sales?.key ? { key: rules.sales.key } : {}), enabled, percent: percentValue ?? "0", labelUz: labelUz.trim(), labelRu: labelRu.trim() },
        kpiTiers,
      },
      reset,
    );
  };

  const setTier = (key: string, patch: Partial<TierRow>) => setTiers((current) => current.map((tier) => (tier.uid === key ? { ...tier, ...patch } : tier)));

  return (
    <form onSubmit={submit} noValidate className="flex flex-col gap-7">
      <CardHeader title={t("payrollV2.rules.sales.title")} description={t("payrollV2.rules.sales.description")} />
      <Alert tone="info">{t("payrollV2.rules.sales.hint")}</Alert>
      <Switch label={t("payrollV2.rules.sales.enabled")} labelSide="right" checked={enabled} onCheckedChange={setEnabled} />
      <FormGrid columns={3}>
        <Field label={t("payrollV2.rules.sales.percent")} required={enabled} error={percentError} hint={t("payrollV2.rules.sales.percentHint")}>
          <PercentInput value={percent} onChange={(event) => setPercent(event.target.value)} />
        </Field>
        <Field label={t("payrollV2.field.labelUz")} required error={labelError}>
          <Input value={labelUz} onChange={(event) => setLabelUz(event.target.value)} maxLength={120} />
        </Field>
        <Field label={t("payrollV2.field.labelRu")}>
          <Input value={labelRu} onChange={(event) => setLabelRu(event.target.value)} maxLength={120} />
        </Field>
      </FormGrid>

      <section aria-labelledby="kpi-tiers-title" className="flex flex-col gap-4">
        <div>
          <h3 id="kpi-tiers-title" className="text-base font-semibold text-ink">
            {t("payrollV2.rules.kpi.title")}
          </h3>
          <p className="mt-1 text-sm font-medium text-ink-2">{t("payrollV2.rules.kpi.hint")}</p>
        </div>
        {tiers.length === 0 ? <p className="text-sm font-medium text-ink-3">{t("payrollV2.rules.kpi.empty")}</p> : null}
        {tiers.length > 0 ? (
          <RowsHeader>
            <span>{t("payrollV2.rules.kpi.minSales")}</span>
            <span>{t("payrollV2.rules.kpi.percent")}</span>
            <span />
          </RowsHeader>
        ) : null}
        <ul className="flex flex-col gap-4">
          {tiers.map((tier, index) => (
            <li key={tier.uid} className="flex flex-col gap-2">
              <div className="grid grid-cols-1 items-center gap-4 sm:grid-cols-[1fr_200px_40px]">
                <SomInput
                  aria-label={t("payrollV2.rules.kpi.minSalesAria", { n: index + 1 })}
                  invalid={Boolean(tierErrors[index])}
                  value={tier.minSales}
                  onChange={(event) => setTier(tier.uid, { minSales: event.target.value })}
                />
                <PercentInput
                  aria-label={t("payrollV2.rules.kpi.percentAria", { n: index + 1 })}
                  invalid={Boolean(tierErrors[index])}
                  value={tier.percent}
                  onChange={(event) => setTier(tier.uid, { percent: event.target.value })}
                />
                <IconButton tone="delete" variant="soft" size="md" aria-label={t("payrollV2.rules.kpi.removeAria", { n: index + 1 })} onClick={() => setTiers((current) => current.filter((row) => row.uid !== tier.uid))}>
                  <Trash2 />
                </IconButton>
              </div>
              <FieldError>{tierErrors[index]}</FieldError>
            </li>
          ))}
        </ul>
        <div>
          <Button variant="outline" size="sm" leadingIcon={<Plus />} onClick={() => setTiers((current) => [...current, { uid: uid(), minSales: "", percent: "" }])}>
            {t("payrollV2.rules.kpi.add")}
          </Button>
        </div>
      </section>
      <FormFooter saving={saving} onReset={() => reset(rules)} />
    </form>
  );
}

// ---------------------------------------------------------------- seniority
interface SeniorityRow {
  uid: string;
  id?: number;
  months: string;
  amount: string;
  repeat: SeniorityRepeat;
  label: string;
}

const seniorityOf = (rules: PayrollRules): SeniorityRow[] =>
  [...rules.seniority]
    .sort((a, b) => a.months - b.months)
    .map((rule) => ({ uid: uid(), id: rule.id, months: String(rule.months), amount: somInput(rule.amount), repeat: rule.repeat, label: rule.label }));

export function SeniorityForm({ rules }: { rules: PayrollRules }) {
  const t = useT();
  const { run, saving } = useRulesSave();
  const [rows, setRows] = useState<SeniorityRow[]>(() => seniorityOf(rules));
  const [submitted, setSubmitted] = useState(false);
  const repeatOptions = (["MONTHLY", "ONCE"] as const).map((value) => ({ value, label: tEnum("payrollV2.repeat", value) }));

  const reset = (from: PayrollRules) => {
    setRows(seniorityOf(from));
    setSubmitted(false);
  };

  const rowError = (row: SeniorityRow) => {
    const months = parseCount(row.months);
    if (months === null || months <= 0) return t("payrollV2.rules.seniority.monthsInvalid");
    const amount = parseSom(row.amount);
    if (amount === null || amount <= 0) return t("payrollV2.validation.somPositive");
    if (!row.label.trim()) return t("payrollV2.rules.seniority.labelRequired");
    return undefined;
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    setSubmitted(true);
    if (rows.some((row) => rowError(row))) return;
    run(
      {
        seniority: rows.map((row) => ({
          ...(row.id !== undefined ? { id: row.id } : {}),
          months: parseCount(row.months) as number,
          amount: parseSom(row.amount) as number,
          repeat: row.repeat,
          label: row.label.trim(),
        })),
      },
      reset,
    );
  };

  const setRow = (key: string, patch: Partial<SeniorityRow>) => setRows((current) => current.map((row) => (row.uid === key ? { ...row, ...patch } : row)));

  return (
    <form onSubmit={submit} noValidate className="flex flex-col gap-7">
      <CardHeader title={t("payrollV2.rules.seniority.title")} description={t("payrollV2.rules.seniority.description")} />
      <Alert tone="info">{t("payrollV2.rules.seniority.hint")}</Alert>
      {rows.length === 0 ? <p className="text-sm font-medium text-ink-3">{t("payrollV2.rules.seniority.empty")}</p> : null}
      <ul className="flex flex-col gap-4">
        {rows.map((row, index) => {
          const error = submitted ? rowError(row) : undefined;
          return (
            <li key={row.uid} className="flex flex-col gap-2 rounded-card border border-line p-4">
              <div className="grid grid-cols-1 items-end gap-4 sm:grid-cols-2 lg:grid-cols-[120px_1fr_170px_1.3fr_auto]">
                <Field label={t("payrollV2.rules.seniority.months")}>
                  <Input inputMode="numeric" value={row.months} invalid={Boolean(error)} onChange={(event) => setRow(row.uid, { months: event.target.value })} />
                </Field>
                <Field label={t("payrollV2.field.amount")}>
                  <SomInput value={row.amount} invalid={Boolean(error)} onChange={(event) => setRow(row.uid, { amount: event.target.value })} />
                </Field>
                <Field label={t("payrollV2.rules.seniority.repeat")}>
                  <Select<SeniorityRepeat> options={repeatOptions} value={row.repeat} onValueChange={(value) => setRow(row.uid, { repeat: value })} />
                </Field>
                <Field label={t("payrollV2.rules.seniority.label")}>
                  <Input value={row.label} invalid={Boolean(error)} maxLength={120} onChange={(event) => setRow(row.uid, { label: event.target.value })} />
                </Field>
                <IconButton tone="delete" variant="soft" size="lg" aria-label={t("payrollV2.rules.seniority.removeAria", { n: index + 1 })} onClick={() => setRows((current) => current.filter((item) => item.uid !== row.uid))}>
                  <Trash2 />
                </IconButton>
              </div>
              <FieldError>{error}</FieldError>
            </li>
          );
        })}
      </ul>
      <div>
        <Button
          variant="outline"
          size="sm"
          leadingIcon={<Plus />}
          onClick={() => setRows((current) => [...current, { uid: uid(), months: "", amount: "", repeat: "MONTHLY", label: "" }])}
        >
          {t("payrollV2.rules.seniority.add")}
        </Button>
      </div>
      <FormFooter saving={saving} onReset={() => reset(rules)} />
    </form>
  );
}

// ---------------------------------------------------------------- lateness
export function LatenessForm({ rules }: { rules: PayrollRules }) {
  const t = useT();
  const { run, saving } = useRulesSave();
  const [enabled, setEnabled] = useState(rules.lateness.enabled);
  const [unit, setUnit] = useState<LatenessUnit>(rules.lateness.unit);
  const [amount, setAmount] = useState(somInput(rules.lateness.amount));
  const [grace, setGrace] = useState(String(rules.lateness.graceMinutes));
  const [cap, setCap] = useState(somInput(rules.lateness.monthlyCap));
  const [labelUz, setLabelUz] = useState(rules.lateness.labelUz);
  const [labelRu, setLabelRu] = useState(rules.lateness.labelRu);
  const [submitted, setSubmitted] = useState(false);
  const unitOptions = (["MINUTE", "HOUR", "DAY"] as const).map((value) => ({ value, label: tEnum("payrollV2.latenessUnit", value) }));

  const reset = (from: PayrollRules) => {
    setEnabled(from.lateness.enabled);
    setUnit(from.lateness.unit);
    setAmount(somInput(from.lateness.amount));
    setGrace(String(from.lateness.graceMinutes));
    setCap(somInput(from.lateness.monthlyCap));
    setLabelUz(from.lateness.labelUz);
    setLabelRu(from.lateness.labelRu);
    setSubmitted(false);
  };

  const amountMinor = parseSom(amount);
  const graceValue = parseCount(grace);
  const capMinor = cap.trim() ? parseSom(cap) : 0;
  const errors = {
    amount: submitted && (amountMinor === null || (enabled && amountMinor <= 0)) ? t("payrollV2.validation.somPositive") : undefined,
    grace: submitted && (graceValue === null || graceValue > 1440) ? t("payrollV2.rules.lateness.graceInvalid") : undefined,
    cap: submitted && capMinor === null ? t("payrollV2.validation.som") : undefined,
    labelUz: submitted && !labelUz.trim() ? t("payrollV2.validation.required") : undefined,
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    setSubmitted(true);
    if (amountMinor === null || (enabled && amountMinor <= 0) || graceValue === null || graceValue > 1440 || capMinor === null || !labelUz.trim()) return;
    run({ lateness: { enabled, unit, amount: amountMinor, graceMinutes: graceValue, monthlyCap: capMinor, labelUz: labelUz.trim(), labelRu: labelRu.trim() } }, reset);
  };

  return (
    <form onSubmit={submit} noValidate className="flex flex-col gap-7">
      <CardHeader title={t("payrollV2.rules.lateness.title")} description={t("payrollV2.rules.lateness.description")} />
      <Alert tone="info">{t("payrollV2.rules.lateness.hint")}</Alert>
      <Switch label={t("payrollV2.rules.lateness.enabled")} labelSide="right" checked={enabled} onCheckedChange={setEnabled} />
      <FormGrid columns={2}>
        <Field label={t("payrollV2.rules.lateness.unit")}>
          <Select<LatenessUnit> options={unitOptions} value={unit} onValueChange={setUnit} />
        </Field>
        <Field label={t("payrollV2.rules.lateness.amount", { unit: tEnum("payrollV2.latenessUnit", unit).toLowerCase() })} required error={errors.amount}>
          <SomInput value={amount} onChange={(event) => setAmount(event.target.value)} />
        </Field>
        <Field label={t("payrollV2.rules.lateness.grace")} error={errors.grace} hint={t("payrollV2.rules.lateness.graceHint")}>
          <Input inputMode="numeric" value={grace} onChange={(event) => setGrace(event.target.value)} />
        </Field>
        <Field label={t("payrollV2.rules.lateness.cap")} error={errors.cap} hint={t("payrollV2.rules.lateness.capHint")}>
          <SomInput value={cap} onChange={(event) => setCap(event.target.value)} />
        </Field>
        <Field label={t("payrollV2.field.labelUz")} required error={errors.labelUz}>
          <Input value={labelUz} onChange={(event) => setLabelUz(event.target.value)} maxLength={120} />
        </Field>
        <Field label={t("payrollV2.field.labelRu")}>
          <Input value={labelRu} onChange={(event) => setLabelRu(event.target.value)} maxLength={120} />
        </Field>
      </FormGrid>
      <FormFooter saving={saving} onReset={() => reset(rules)} />
    </form>
  );
}
