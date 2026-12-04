// Add / edit an attendance location (no reference frame — fields mirror the key/value card of frame 51). The place's
// fields and the map are the shared block (geo-zone-fields.tsx), the same one the office's own form shows.
import { useEffect, useMemo } from "react";
import { Controller, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Button, Drawer, Field, Select } from "@/components/ui";
import { FormGrid } from "@/components/shared";
import { OFFICES } from "@/data/people";
import { t as translate, useT } from "@/i18n";
import type { AttendanceLocation } from "../data/types";
import { buildGeoZoneSchema, GEO_ZONE_EMPTY, geoZoneFrom, geoZoneInput, GeoZoneFields } from "./geo-zone-fields";

const buildSchema = () =>
  z.object({
    name: z.string().min(1, translate("attendance.location.nameRequired")),
    geo: buildGeoZoneSchema({ requireAddress: true }),
  });
type FormValues = z.infer<ReturnType<typeof buildSchema>>;

const EMPTY: FormValues = { name: "", geo: GEO_ZONE_EMPTY };

export interface LocationDrawerProps {
  open: boolean;
  location: AttendanceLocation | null;
  loading?: boolean;
  onOpenChange: (open: boolean) => void;
  onSave: (input: Omit<AttendanceLocation, "id">) => void;
}

export function LocationDrawer({ open, location, loading = false, onOpenChange, onSave }: LocationDrawerProps) {
  const t = useT();
  const schema = useMemo(buildSchema, [t]);
  const nameOptions = useMemo(() => OFFICES.map((office) => ({ value: office, label: office })), [open]); // eslint-disable-line react-hooks/exhaustive-deps
  const {
    control,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<FormValues>({ resolver: zodResolver(schema), defaultValues: EMPTY });

  useEffect(() => {
    if (open) reset(location ? { name: location.name, geo: geoZoneFrom(location) } : EMPTY);
  }, [open, location, reset]);

  return (
    <Drawer
      open={open}
      onOpenChange={onOpenChange}
      size="md"
      title={location ? t("attendance.location.edit") : t("attendance.location.add")}
      description={t("attendance.location.drawerDescription")}
      onSubmit={handleSubmit(({ name, geo }) => onSave({ name, ...geoZoneInput(geo) }))}
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)} disabled={loading}>
            {t("common.action.cancel")}
          </Button>
          <Button type="submit" loading={loading}>
            {location ? t("common.action.save") : t("common.action.add")}
          </Button>
        </>
      }
    >
      <FormGrid>
        <Field label={t("common.label.office")} required error={errors.name?.message}>
          <Controller control={control} name="name" render={({ field }) => <Select options={nameOptions} placeholder={t("attendance.location.selectOffice")} value={field.value} onValueChange={field.onChange} onBlur={field.onBlur} />} />
        </Field>
        <Controller control={control} name="geo" render={({ field }) => <GeoZoneFields value={field.value} onChange={field.onChange} errors={errors.geo} />} />
      </FormGrid>
    </Drawer>
  );
}
