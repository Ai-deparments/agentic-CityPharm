import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { toast } from "sonner";
import { t, useT } from "@/i18n";
import { Button, Field, PasswordInput } from "@/components/ui";
import { FormGrid } from "@/components/shared";
import { useChangePassword } from "../api/queries";
import { SettingsCard } from "../components/SettingsCard";

const schema = z
  .object({
    oldPassword: z.string().min(1, t("settings.password.validation.old")),
    newPassword: z
      .string()
      .min(8, t("common.validation.minLength", { min: 8 }))
      .regex(/[A-Za-z]/, t("settings.password.validation.letter"))
      .regex(/\d/, t("settings.password.validation.number")),
    confirmPassword: z.string().min(1, t("settings.password.validation.confirm")),
  })
  .refine((v) => v.newPassword === v.confirmPassword, { message: t("common.validation.passwordMismatch"), path: ["confirmPassword"] })
  .refine((v) => v.newPassword !== v.oldPassword, { message: t("settings.password.validation.differ"), path: ["newPassword"] });
type FormValues = z.infer<typeof schema>;

/** Frame 124 — Change Password form. */
export function PasswordPage() {
  const t = useT();
  const change = useChangePassword();
  const {
    register,
    handleSubmit,
    reset,
    setError,
    formState: { errors },
  } = useForm<FormValues>({ resolver: zodResolver(schema), defaultValues: { oldPassword: "", newPassword: "", confirmPassword: "" } });

  const submit = handleSubmit((values) =>
    change.mutate(
      { oldPassword: values.oldPassword, newPassword: values.newPassword },
      {
        onSuccess: () => {
          toast.success(t("settings.password.toast.changed"), { description: t("settings.password.toast.changedDescription") });
          reset();
        },
        onError: (error) => {
          const message = error instanceof Error ? error.message : t("settings.password.toast.failed");
          setError("oldPassword", { message });
          toast.error(message);
        },
      },
    ),
  );

  return (
    <SettingsCard title={t("settings.password.title")}>
      <form noValidate onSubmit={submit} className="flex flex-col gap-7">
        <FormGrid>
          <Field label={t("settings.password.old")} required error={errors.oldPassword?.message}>
            <PasswordInput placeholder={t("settings.password.oldPlaceholder")} autoComplete="current-password" {...register("oldPassword")} />
          </Field>
          <Field label={t("settings.password.new")} required error={errors.newPassword?.message}>
            <PasswordInput placeholder={t("settings.password.newPlaceholder")} autoComplete="new-password" {...register("newPassword")} />
          </Field>
          <Field label={t("settings.password.confirm")} required error={errors.confirmPassword?.message}>
            <PasswordInput placeholder={t("settings.password.confirmPlaceholder")} autoComplete="new-password" {...register("confirmPassword")} />
          </Field>
        </FormGrid>
        <div>
          <Button type="submit" loading={change.isPending} className="min-w-[180px]">
            {t("common.action.save")}
          </Button>
        </div>
      </form>
    </SettingsCard>
  );
}
