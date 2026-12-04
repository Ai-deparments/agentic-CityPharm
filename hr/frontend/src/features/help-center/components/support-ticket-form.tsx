import { useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Send } from "lucide-react";
import { Button, Field, Input, Select, Textarea } from "@/components/ui";
import { FormGrid, SuccessDialog } from "@/components/shared";
import { t, tEnum, useT } from "@/i18n";
import { useSession } from "@/lib/session";
import { useSubmitTicket } from "../api/hooks";
import { TICKET_CATEGORIES } from "../data/types";

const schema = z.object({
  email: z.string().trim().min(1, t("common.validation.required")).email(t("common.validation.email")),
  category: z.enum(TICKET_CATEGORIES, { message: t("help-center.form.categoryRequired") }),
  subject: z
    .string()
    .trim()
    .min(4, t("common.validation.minLength", { min: 4 }))
    .max(120, t("common.validation.maxLength", { max: 120 })),
  message: z
    .string()
    .trim()
    .min(20, t("common.validation.minLength", { min: 20 }))
    .max(2000, t("common.validation.maxLength", { max: 2000 })),
});

const CATEGORY_OPTIONS = TICKET_CATEGORIES.map((value) => ({ value, label: tEnum("help-center.ticketCategory", value) }));

type FormValues = z.infer<typeof schema>;

/** "So'rov yuborish" form (no reference frame: built from the kit's form conventions). */
export function SupportTicketForm() {
  const t = useT();
  const user = useSession((state) => state.user);
  const submit = useSubmitTicket();
  const [reference, setReference] = useState<string | null>(null);
  const {
    control,
    register,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: { email: user?.email ?? "", category: undefined, subject: "", message: "" },
  });

  const onSubmit = handleSubmit((values) =>
    submit.mutate(values, {
      onSuccess: (ticket) => {
        setReference(ticket.reference);
        reset({ email: values.email, category: undefined, subject: "", message: "" });
      },
    }),
  );

  return (
    <>
      <form onSubmit={onSubmit} noValidate className="flex flex-col gap-7" aria-label={t("help-center.form.aria")}>
        <FormGrid columns={2}>
          <Field label={t("help-center.form.email")} required error={errors.email?.message}>
            <Input type="email" placeholder={t("help-center.form.emailPlaceholder")} autoComplete="email" {...register("email")} />
          </Field>
          <Field label={t("help-center.form.category")} required error={errors.category?.message}>
            <Controller
              control={control}
              name="category"
              render={({ field }) => (
                <Select options={CATEGORY_OPTIONS} value={field.value ?? ""} onValueChange={field.onChange} onBlur={field.onBlur} placeholder={t("help-center.form.categoryPlaceholder")} />
              )}
            />
          </Field>
          <Field label={t("help-center.form.subject")} required error={errors.subject?.message} className="col-span-full">
            <Input placeholder={t("help-center.form.subjectPlaceholder")} {...register("subject")} />
          </Field>
          <Field label={t("help-center.form.message")} required error={errors.message?.message} className="col-span-full" hint={t("help-center.form.messageHint")}>
            <Textarea rows={5} placeholder={t("help-center.form.messagePlaceholder")} {...register("message")} />
          </Field>
        </FormGrid>
        <div className="flex justify-end">
          <Button type="submit" leadingIcon={<Send />} loading={submit.isPending}>
            {t("help-center.form.submit")}
          </Button>
        </div>
      </form>
      <SuccessDialog
        open={reference !== null}
        onOpenChange={(open) => !open && setReference(null)}
        title={t("help-center.form.successTitle")}
        description={t("help-center.form.successDescription", { reference: reference ?? "" })}
        actionLabel={t("common.action.done")}
      />
    </>
  );
}
