// Create / edit one catalog entry of fines and bonuses: kind, names in both languages, a fixed amount or a percent,
// who may use it (empty = anyone who may edit payroll) and whether it is offered.
import { useEffect, useState, type FormEvent } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Modal } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { SegmentedControl } from "@/components/ui/segmented-control";
import { Switch } from "@/components/ui/switch";
import { FormGrid } from "@/components/shared/page";
import { tEnum, useT } from "@/i18n";
import type { AdjustmentKind, AdjustmentMethod, AdjustmentType, AdjustmentTypeInput } from "../../data/types-v2";
import { usePayrollRoles, useSaveAdjustmentType } from "../../api/queries-v2";
import { parsePercent, parseSom, somInput, toastError } from "../../lib/v2";
import { GroupField, PercentInput, SomInput } from "./fields";

export interface AdjustmentTypeDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** null = a new type. */
  editing: AdjustmentType | null;
}

export function AdjustmentTypeDialog({ open, onOpenChange, editing }: AdjustmentTypeDialogProps) {
  const t = useT();
  const save = useSaveAdjustmentType();
  const roles = usePayrollRoles();
  const [kind, setKind] = useState<AdjustmentKind>("FINE");
  const [labelUz, setLabelUz] = useState("");
  const [labelRu, setLabelRu] = useState("");
  const [method, setMethod] = useState<AdjustmentMethod>("FIXED");
  const [amount, setAmount] = useState("");
  const [percent, setPercent] = useState("");
  const [allowedRoles, setAllowedRoles] = useState<string[]>([]);
  const [active, setActive] = useState(true);
  const [submitted, setSubmitted] = useState(false);

  useEffect(() => {
    if (!open) return;
    setKind(editing?.kind ?? "FINE");
    setLabelUz(editing?.labelUz ?? "");
    setLabelRu(editing?.labelRu ?? "");
    setMethod(editing?.method ?? "FIXED");
    setAmount(editing && editing.method === "FIXED" ? somInput(editing.amount) : "");
    setPercent(editing && editing.method === "PERCENT" ? editing.percent : "");
    setAllowedRoles(editing?.allowedRoles ?? []);
    setActive(editing?.active ?? true);
    setSubmitted(false);
  }, [open, editing]);

  const minor = parseSom(amount);
  const pct = parsePercent(percent);
  const errors = {
    labelUz: submitted && !labelUz.trim() ? t("payrollV2.validation.required") : undefined,
    amount: submitted && method === "FIXED" && (minor === null || minor <= 0) ? t("payrollV2.validation.somPositive") : undefined,
    percent: submitted && method === "PERCENT" && (pct === null || Number(pct) <= 0 || Number(pct) > 100) ? t("payrollV2.validation.percent") : undefined,
  };

  const toggleRole = (key: string, checked: boolean) => setAllowedRoles((current) => (checked ? [...new Set([...current, key])] : current.filter((role) => role !== key)));

  const submit = (event: FormEvent) => {
    event.preventDefault();
    setSubmitted(true);
    if (!labelUz.trim()) return;
    if (method === "FIXED" && (minor === null || minor <= 0)) return;
    if (method === "PERCENT" && (pct === null || Number(pct) <= 0 || Number(pct) > 100)) return;
    const input: AdjustmentTypeInput = {
      kind,
      labelUz: labelUz.trim(),
      labelRu: labelRu.trim(),
      method,
      amount: method === "FIXED" && minor !== null ? minor : 0,
      percent: method === "PERCENT" && pct !== null ? pct : "0",
      allowedRoles,
      active,
    };
    save.mutate(
      { id: editing?.id, input },
      {
        onSuccess: () => {
          toast.success(editing ? t("payrollV2.catalog.toast.updated") : t("payrollV2.catalog.toast.created"));
          onOpenChange(false);
        },
        onError: (error) => toastError(error),
      },
    );
  };

  return (
    <Modal
      open={open}
      onOpenChange={(next) => !save.isPending && onOpenChange(next)}
      size="lg"
      title={editing ? t("payrollV2.catalog.dialog.editTitle") : t("payrollV2.catalog.dialog.newTitle")}
      description={t("payrollV2.catalog.dialog.description")}
      onSubmit={submit}
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)} disabled={save.isPending}>
            {t("payrollV2.action.cancel")}
          </Button>
          <Button type="submit" loading={save.isPending}>
            {t("payrollV2.action.save")}
          </Button>
        </>
      }
    >
      <FormGrid columns={2}>
        <GroupField label={t("payrollV2.catalog.field.kind")}>
          <SegmentedControl<AdjustmentKind>
            aria-label={t("payrollV2.catalog.field.kind")}
            value={kind}
            onValueChange={setKind}
            options={[
              { value: "FINE", label: tEnum("payrollV2.kind", "FINE") },
              { value: "BONUS", label: tEnum("payrollV2.kind", "BONUS") },
            ]}
          />
        </GroupField>
        <GroupField label={t("payrollV2.catalog.field.method")}>
          <SegmentedControl<AdjustmentMethod>
            aria-label={t("payrollV2.catalog.field.method")}
            value={method}
            onValueChange={setMethod}
            options={[
              { value: "FIXED", label: tEnum("payrollV2.method", "FIXED") },
              { value: "PERCENT", label: tEnum("payrollV2.method", "PERCENT") },
            ]}
          />
        </GroupField>
        <Field label={t("payrollV2.field.labelUz")} required error={errors.labelUz}>
          <Input value={labelUz} onChange={(event) => setLabelUz(event.target.value)} maxLength={120} />
        </Field>
        <Field label={t("payrollV2.field.labelRu")}>
          <Input value={labelRu} onChange={(event) => setLabelRu(event.target.value)} maxLength={120} />
        </Field>
        {method === "FIXED" ? (
          <Field label={t("payrollV2.field.amount")} required error={errors.amount} className="col-span-full">
            <SomInput value={amount} onChange={(event) => setAmount(event.target.value)} />
          </Field>
        ) : (
          <Field label={t("payrollV2.catalog.field.percent")} required error={errors.percent} hint={t("payrollV2.catalog.field.percentHint")} className="col-span-full">
            <PercentInput value={percent} onChange={(event) => setPercent(event.target.value)} />
          </Field>
        )}
        <GroupField label={t("payrollV2.catalog.field.roles")} hint={t("payrollV2.catalog.field.rolesHint")} className="col-span-full">
          {roles.isPending ? (
            <p className="text-sm font-medium text-ink-3">{t("payrollV2.state.loading")}</p>
          ) : roles.isError ? (
            <p className="text-sm font-medium text-danger">{t("payrollV2.catalog.field.rolesError")}</p>
          ) : (roles.data ?? []).length === 0 ? (
            <p className="text-sm font-medium text-ink-3">{t("payrollV2.catalog.field.noRoles")}</p>
          ) : (
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              {(roles.data ?? []).map((role) => (
                <Checkbox key={role.key} label={role.name} checked={allowedRoles.includes(role.key)} onCheckedChange={(checked) => toggleRole(role.key, checked)} />
              ))}
            </div>
          )}
        </GroupField>
        <div className="col-span-full">
          <Switch label={t("payrollV2.catalog.field.active")} labelSide="right" checked={active} onCheckedChange={setActive} />
        </div>
      </FormGrid>
    </Modal>
  );
}
