import { useEffect } from "react";
import { Controller, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { toast } from "sonner";
import { t, useT } from "@/i18n";
import { Check } from "lucide-react";
import { Button, Field, Input, Select, Skeleton, Textarea } from "@/components/ui";
import { FormGrid } from "@/components/shared";
import { useCompany, useUpdateCompany } from "../api/queries";
import { PHONE_CODES } from "../data/seed";
import { SettingsCard } from "../components/SettingsCard";
import { SettingsErrorState } from "../components/SettingsStates";

const WEBSITE = /^(https?:\/\/)?([\w-]+\.)+[a-z]{2,}(\/\S*)?$/i;

const schema = z.object({
  name: z.string().trim().min(2, t("settings.company.validation.name")),
  website: z.string().trim().regex(WEBSITE, t("settings.company.validation.website")),
  phoneCode: z.string().min(1, t("settings.company.validation.phoneCode")),
  phone: z.string().trim().regex(/^\d{6,15}$/, t("settings.company.validation.phone")),
  email: z.email(t("common.validation.email")),
  overview: z.string().trim().max(1000, t("settings.company.validation.overview")),
});
type FormValues = z.infer<typeof schema>;

/** Frame 107 — Company Info form. */
export function CompanyInfoPage() {
  const t = useT();
  const company = useCompany();
  const update = useUpdateCompany();
  const {
    register,
    control,
    handleSubmit,
    reset,
    watch,
    formState: { errors },
  } = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: { name: "", website: "", phoneCode: "+998", phone: "", email: "", overview: "" },
  });

  useEffect(() => {
    if (company.data) {
      const { id: _id, ...values } = company.data;
      reset(values);
    }
  }, [company.data, reset]);

  const website = watch("website");
  const websiteValid = WEBSITE.test(website ?? "");

  const save = handleSubmit((values) =>
    update.mutate(values, {
      onSuccess: () => toast.success(t("settings.company.toast.saved")),
      onError: (error) => toast.error(error instanceof Error ? error.message : t("settings.company.toast.saveFailed")),
    }),
  );

  return (
    <SettingsCard title={t("settings.company.title")}>
      {company.isLoading ? (
        <CompanyInfoSkeleton />
      ) : company.isError ? (
        <SettingsErrorState onRetry={() => company.refetch()} />
      ) : (
        <form noValidate onSubmit={save} className="flex flex-col gap-7">
          <FormGrid columns={2}>
            <Field label={t("settings.company.name")} required error={errors.name?.message}>
              <Input placeholder={t("settings.company.namePlaceholder")} autoComplete="organization" {...register("name")} />
            </Field>
            <Field label={t("settings.company.website")} required error={errors.website?.message}>
              <Input
                placeholder={t("settings.company.websitePlaceholder")}
                inputMode="url"
                autoComplete="url"
                trailing={websiteValid ? <Check className="text-ink" strokeWidth={2} aria-label={t("settings.company.websiteValid")} /> : undefined}
                {...register("website")}
              />
            </Field>
            <Field label={t("settings.company.contactNumber")} required error={errors.phone?.message ?? errors.phoneCode?.message}>
              <div className="flex gap-4">
                <Controller
                  control={control}
                  name="phoneCode"
                  render={({ field }) => (
                    <Select aria-label={t("settings.company.countryCode")} options={PHONE_CODES} value={field.value} onValueChange={field.onChange} onBlur={field.onBlur} className="w-[120px] shrink-0" />
                  )}
                />
                <Input placeholder={t("settings.company.phonePlaceholder")} inputMode="numeric" autoComplete="tel-national" wrapperClassName="flex-1" {...register("phone")} />
              </div>
            </Field>
            <Field label={t("settings.company.contactEmail")} required error={errors.email?.message}>
              <Input type="email" placeholder={t("settings.company.emailPlaceholder")} autoComplete="email" {...register("email")} />
            </Field>
            <Field label={t("settings.company.overview")} error={errors.overview?.message} className="col-span-full">
              <Textarea rows={4} placeholder={t("settings.company.overviewPlaceholder")} {...register("overview")} />
            </Field>
          </FormGrid>
          <div>
            <Button type="submit" loading={update.isPending} className="min-w-[166px]">
              {t("common.action.save")}
            </Button>
          </div>
        </form>
      )}
    </SettingsCard>
  );
}

function CompanyInfoSkeleton() {
  return (
    <div className="flex flex-col gap-7" aria-busy>
      <div className="grid grid-cols-2 gap-x-6 gap-y-7">
        {Array.from({ length: 4 }).map((_, i) => (
          <div key={i} className="flex flex-col gap-2.5">
            <Skeleton className="h-3.5 w-32" />
            <Skeleton shape="block" className="h-[52px] w-full" />
          </div>
        ))}
        <div className="col-span-full flex flex-col gap-2.5">
          <Skeleton className="h-3.5 w-36" />
          <Skeleton shape="block" className="h-[124px] w-full" />
        </div>
      </div>
      <Skeleton shape="block" className="h-14 w-[166px]" />
    </div>
  );
}
