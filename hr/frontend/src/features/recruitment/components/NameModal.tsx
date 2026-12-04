import { useEffect } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { t, useT } from "@/i18n";

const schema = z.object({ name: z.string().trim().min(2, t("common.validation.minLength", { min: 2 })).max(40, t("common.validation.maxLength", { max: 40 })) });
type Values = z.infer<typeof schema>;

export interface NameModalProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  label: string;
  placeholder?: string;
  initialValue?: string;
  submitLabel?: string;
  loading?: boolean;
  onSubmit: (name: string) => void;
}

/** Small "one field" modal used for New Stage / Rename Stage / New Tag / New Source (no reference frame; kit Modal). */
export function NameModal({ open, onOpenChange, title, label, placeholder, initialValue = "", submitLabel, loading = false, onSubmit }: NameModalProps) {
  const tt = useT();
  const { register, handleSubmit, reset, formState } = useForm<Values>({ resolver: zodResolver(schema), defaultValues: { name: initialValue } });
  useEffect(() => {
    if (open) reset({ name: initialValue });
  }, [open, initialValue, reset]);
  return (
    <Modal
      open={open}
      onOpenChange={onOpenChange}
      title={title}
      onSubmit={handleSubmit((values) => onSubmit(values.name))}
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)} disabled={loading}>
            {tt("common.action.cancel")}
          </Button>
          <Button type="submit" loading={loading}>
            {submitLabel ?? tt("common.action.save")}
          </Button>
        </>
      }
    >
      <Field label={label} required error={formState.errors.name?.message}>
        <Input placeholder={placeholder} autoFocus {...register("name")} />
      </Field>
    </Modal>
  );
}
