// Settings → Compensation. NO REFERENCE FRAME: the tab is named in frames 56–57 but never shown.
// Modest version from existing primitives: overtime rules (two selects) + the list of compensation components with switches.
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { Select } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { FormGrid } from "@/components/shared/page";
import { t, useT } from "@/i18n";
import type { PayrollSettings } from "../data/types";
import { useUpdatePayrollSettings } from "../api/queries";

const MULTIPLIERS = ["1.25", "1.5", "2", "2.5"].map((value) => ({ value, label: t("payroll.compensation.multiplier", { value: value.replace(".", ",") }) }));
const ROUNDING = [
  { value: "15", label: t("payroll.compensation.rounding15") },
  { value: "30", label: t("payroll.compensation.rounding30") },
  { value: "60", label: t("payroll.compensation.rounding60") },
];

type Draft = Pick<PayrollSettings, "overtimeMultiplier" | "overtimeRounding" | "components">;
const toDraft = (settings: PayrollSettings): Draft => ({
  overtimeMultiplier: settings.overtimeMultiplier,
  overtimeRounding: settings.overtimeRounding,
  components: settings.components.map((component) => ({ ...component })),
});
const same = (a: Draft, b: Draft) => JSON.stringify(a) === JSON.stringify(b);

export function CompensationSettingsForm({ settings }: { settings: PayrollSettings }) {
  const t = useT();
  const update = useUpdatePayrollSettings();
  const [draft, setDraft] = useState<Draft>(() => toDraft(settings));

  useEffect(() => {
    setDraft(toDraft(settings));
  }, [settings]);

  const dirty = !same(draft, toDraft(settings));

  const toggle = (key: string, field: "enabled" | "taxable", value: boolean) =>
    setDraft((current) => ({
      ...current,
      components: current.components.map((component) => (component.key === key ? { ...component, [field]: value } : component)),
    }));

  const save = () =>
    update.mutate(draft, {
      onSuccess: () => toast.success(t("payroll.compensation.toast.saved")),
      onError: () => toast.error(t("payroll.settings.toast.saveFailed")),
    });

  return (
    <div className="flex flex-col gap-7">
      <h2 className="text-xl font-semibold text-ink">{t("payroll.compensation.title")}</h2>
      <FormGrid columns={2}>
        <Field label={t("payroll.compensation.overtimeRate")} required hint={t("payroll.compensation.overtimeRateHint")}>
          <Select options={MULTIPLIERS} value={draft.overtimeMultiplier} onValueChange={(value) => setDraft({ ...draft, overtimeMultiplier: value })} />
        </Field>
        <Field label={t("payroll.compensation.rounding")} required>
          <Select options={ROUNDING} value={draft.overtimeRounding} onValueChange={(value) => setDraft({ ...draft, overtimeRounding: value })} />
        </Field>
      </FormGrid>

      <div className="flex flex-col gap-4">
        <div>
          <h3 className="text-base font-semibold text-ink">{t("payroll.compensation.componentsTitle")}</h3>
          <p className="mt-1 text-sm font-medium text-ink-2">{t("payroll.compensation.componentsDescription")}</p>
        </div>
        <ul className="flex flex-col divide-y divide-line rounded-card border border-line">
          {draft.components.map((component) => (
            <li key={component.key} className="flex flex-wrap items-center justify-between gap-4 px-6 py-4">
              <div className="flex min-w-0 items-center gap-3">
                <span className="text-sm font-semibold text-ink">{component.label}</span>
                <Badge tone={component.taxable ? "warn" : "neutral"} size="sm">
                  {component.taxable ? t("payroll.compensation.taxable") : t("payroll.compensation.nonTaxable")}
                </Badge>
              </div>
              <div className="flex items-center gap-6">
                <Switch label={t("payroll.compensation.taxable")} checked={component.taxable} onCheckedChange={(value) => toggle(component.key, "taxable", value)} disabled={!component.enabled} />
                <Switch label={t("payroll.compensation.enabled")} checked={component.enabled} onCheckedChange={(value) => toggle(component.key, "enabled", value)} />
              </div>
            </li>
          ))}
        </ul>
      </div>

      <div className="flex justify-end gap-4 border-t border-line pt-6">
        <Button variant="secondary" size="md" className="min-w-[132px]" disabled={!dirty || update.isPending} onClick={() => setDraft(toDraft(settings))}>
          {t("common.action.cancel")}
        </Button>
        <Button size="md" className="min-w-[132px]" loading={update.isPending} disabled={!dirty} onClick={save}>
          {t("common.action.saveChanges")}
        </Button>
      </div>
    </div>
  );
}
