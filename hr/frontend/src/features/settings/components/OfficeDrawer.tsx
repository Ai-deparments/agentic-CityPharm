import { useEffect, useMemo } from "react";
import { Controller, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { toast } from "sonner";
import { t, tEnum, useT } from "@/i18n";
import { Button, Checkbox, Drawer, Field, Input, Select, Textarea, toOptions } from "@/components/ui";
import { FormGrid, isLocked } from "@/components/shared";
import { useOfficeMutations } from "../api/queries";
import { COUNTRIES, TIMEZONES } from "../data/seed";
import type { Office } from "../data/types";
import { OfficeWayMedia } from "./OfficeWayMedia";
import { buildGeoZoneSchema, GEO_ZONE_EMPTY, geoZoneFrom, geoZoneInput, GeoZoneFields } from "@/features/attendance/components/geo-zone-fields";

const schema = z.object({
  name: z.string().trim().min(2, t("settings.offices.validation.name")),
  country: z.string().min(1, t("settings.offices.validation.country")),
  timezone: z.string().min(1, t("settings.offices.validation.timezone")),
  employees: z.coerce.number<number>().int(t("settings.offices.validation.integer")).min(0, t("settings.offices.validation.negative")).max(100000, t("settings.offices.validation.tooLarge")),
  contactNumber: z.string().trim().regex(/^\+?\d{6,16}$/, t("settings.offices.validation.phone")),
  contactEmail: z.email(t("common.validation.email")),
  isHq: z.boolean(),
  active: z.boolean(),
  // the office's attendance place, set right here (owner 24.11): the address is optional — no point, no geofence yet
  geo: buildGeoZoneSchema({ requireAddress: false }),
  // how to get there: sent to a candidate invited to an interview here (2026-11-27)
  directions: z.string().max(3500).optional(),
});
type FormValues = z.infer<typeof schema>;

const EMPTY: FormValues = {
  name: "",
  country: "Uzbekistan",
  timezone: TIMEZONES[0],
  employees: 0,
  contactNumber: "",
  contactEmail: "",
  isHq: false,
  active: true,
  geo: GEO_ZONE_EMPTY,
  directions: "",
};

export interface OfficeDrawerProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** Office being edited; null = create. */
  office: Office | null;
  hasOffices: boolean;
}

/** No reference frame exists for the office form — single-column drawer built from the office card fields (frame 108). */
export function OfficeDrawer({ open, onOpenChange, office, hasOffices }: OfficeDrawerProps) {
  const t = useT();
  const countryOptions = useMemo(() => COUNTRIES.map((value) => ({ value, label: tEnum("settings.country", value) })), []);
  const { create, update, setHq } = useOfficeMutations();
  const {
    register,
    control,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<FormValues>({ resolver: zodResolver(schema), defaultValues: EMPTY });

  useEffect(() => {
    if (!open) return;
    if (office) {
      const { id: _id, geo, hasImage: _i, hasVideo: _v, ...values } = office;
      reset({ ...EMPTY, ...values, directions: office.directions ?? "", geo: geoZoneFrom(geo) });
    } else {
      reset({ ...EMPTY, isHq: !hasOffices });
    }
  }, [open, office, reset, hasOffices]);

  const pending = create.isPending || update.isPending;

  const submit = handleSubmit(({ geo: zone, ...rest }) => {
    // the place is saved with the office once it has something of its own (a point or an address), or already exists
    const place = geoZoneInput(zone);
    const values = office?.geo || place.latitude != null || place.address ? { ...rest, geo: place } : rest;
    const afterHq = async (id: string) => {
      if (values.isHq) await setHq.mutateAsync(id);
    };
    if (office) {
      update.mutate(
        { id: office.id, patch: values },
        {
          onSuccess: async (saved) => {
            await afterHq(saved.id);
            toast.success(t("settings.offices.toast.updated", { name: saved.name }));
            onOpenChange(false);
          },
          onError: (error) => toast.error(t("settings.offices.toast.updateFailed"), { description: error.message }),
        },
      );
    } else {
      create.mutate(values, {
        onSuccess: async (saved) => {
          await afterHq(saved.id);
          toast.success(t("settings.offices.toast.created", { name: saved.name }));
          onOpenChange(false);
        },
        onError: (error) => toast.error(t("settings.offices.toast.createFailed"), { description: error.message }),
      });
    }
  });

  return (
    <Drawer
      open={open}
      onOpenChange={onOpenChange}
      size="md"
      title={office ? t("settings.offices.drawer.editTitle") : t("settings.offices.drawer.createTitle")}
      onSubmit={submit}
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)} disabled={pending}>
            {t("common.action.cancel")}
          </Button>
          <Button type="submit" loading={pending}>
            {office ? t("common.action.save") : t("common.action.create")}
          </Button>
        </>
      }
    >
      <FormGrid>
        <Field label={t("settings.offices.drawer.name")} required error={errors.name?.message} hint={isLocked(office, "name") ? t("common.source.lockedHint") : undefined}>
          <Input placeholder={t("settings.offices.drawer.namePlaceholder")} readOnly={isLocked(office, "name")} {...register("name")} />
        </Field>
        <Field label={t("settings.offices.drawer.country")} required error={errors.country?.message}>
          <Controller
            control={control}
            name="country"
            render={({ field }) => <Select options={countryOptions} value={field.value} onValueChange={field.onChange} onBlur={field.onBlur} placeholder={t("settings.offices.drawer.countryPlaceholder")} />}
          />
        </Field>
        <Field label={t("settings.offices.timezone")} required error={errors.timezone?.message}>
          <Controller
            control={control}
            name="timezone"
            render={({ field }) => <Select options={toOptions(TIMEZONES)} value={field.value} onValueChange={field.onChange} onBlur={field.onBlur} placeholder={t("settings.offices.drawer.timezonePlaceholder")} />}
          />
        </Field>
        <Field label={t("settings.offices.employees")} error={errors.employees?.message}>
          <Input type="number" min={0} inputMode="numeric" placeholder="0" {...register("employees")} />
        </Field>
        <Field label={t("settings.offices.contactNumber")} error={errors.contactNumber?.message}>
          <Input inputMode="tel" placeholder={t("settings.offices.drawer.contactPlaceholder")} {...register("contactNumber")} />
        </Field>
        <Field label={t("settings.offices.contactEmail")} error={errors.contactEmail?.message}>
          <Input type="email" placeholder={t("settings.offices.drawer.emailPlaceholder")} {...register("contactEmail")} />
        </Field>
        <div className="flex flex-col gap-4">
          <Controller control={control} name="isHq" render={({ field }) => <Checkbox label={t("settings.offices.drawer.setHq")} checked={field.value} onCheckedChange={field.onChange} />} />
          <Controller control={control} name="active" render={({ field }) => <Checkbox label={t("settings.offices.drawer.active")} checked={field.value} onCheckedChange={field.onChange} />} />
        </div>
        <section className="flex min-w-0 flex-col gap-7 border-t border-line pt-7" aria-labelledby="office-geo-title">
          <div>
            <h3 id="office-geo-title" className="text-lg font-semibold text-ink">
              {t("settings.offices.drawer.geoTitle")}
            </h3>
            <p className="mt-1 text-sm text-ink-2">{t("settings.offices.drawer.geoDescription")}</p>
          </div>
          <Controller control={control} name="geo" render={({ field }) => <GeoZoneFields value={field.value} onChange={field.onChange} errors={errors.geo} requireAddress={false} />} />
        </section>
        <section className="flex min-w-0 flex-col gap-5 border-t border-line pt-7" aria-labelledby="office-way-title">
          <h3 id="office-way-title" className="text-lg font-semibold text-ink">{t("settings.offices.way.title")}</h3>
          <Field label={t("settings.offices.way.directions")} hint={t("settings.offices.way.directionsHint")} error={errors.directions?.message}>
            <Textarea rows={4} {...register("directions")} />
          </Field>
          {office?.id ? (
            <OfficeWayMedia officeId={office.id} hasImage={!!office.hasImage} hasVideo={!!office.hasVideo} />
          ) : (
            <p className="text-sm text-ink-2">{t("settings.offices.way.afterCreate")}</p>
          )}
        </section>
      </FormGrid>
    </Drawer>
  );
}
