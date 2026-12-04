// The office's attendance place in one block (owner 24.11): devices, QR, geofence, address, radius, the point on the map,
// policy. One component for both forms that edit it — Settings → Offices (create and edit the office) and Davomat
// sozlamalari → Joylashuv va siyosat — so the rules and the map live once. Controlled: `value` / `onChange`.
import { useMemo, useState } from "react";
import { LocateFixed } from "lucide-react";
import { z } from "zod";
import { Button, Checkbox, Field, FieldError, Input, Select, Switch } from "@/components/ui";
import { t as translate, tEnum, useT } from "@/i18n";
import { LOCATION_POLICIES, type AttendanceLocation, type ClockDevice, type LocationPolicy } from "../data/types";
import { formatGeoPoint, parseGeoPoint, type GeoPoint } from "../data/geo-point";
import { GeoMap } from "./geo-map";

export interface GeoZoneValues {
  devices: ClockDevice[];
  qrCode: boolean;
  geofencing: boolean;
  address: string;
  radiusKm: string;
  policy: LocationPolicy;
  /** "41.2756, 69.2034" — the text field, in step with the pin. */
  point: string;
}

export type GeoZoneInput = Pick<AttendanceLocation, "devices" | "qrCode" | "geofencing" | "address" | "radiusKm" | "policy"> & {
  latitude: number | null;
  longitude: number | null;
};

export const GEO_ZONE_EMPTY: GeoZoneValues = { devices: ["DESKTOP", "MOBILE"], qrCode: true, geofencing: true, address: "", radiusKm: "0.15", policy: "DENY_OUTSIDE", point: "" };

/** The point field and the link field read alike: coordinates, or a Google / Yandex link. */
const pointOf = (text: string): GeoPoint | null => {
  const parsed = parseGeoPoint(text);
  return parsed.ok ? parsed.point : null;
};

/** The block's rules; the address is required in the attendance panel, optional in the office's form. */
export const buildGeoZoneSchema = ({ requireAddress }: { requireAddress: boolean }) =>
  z.object({
    devices: z.array(z.enum(["DESKTOP", "MOBILE"])).min(1, translate("attendance.location.devicesRequired")),
    qrCode: z.boolean(),
    geofencing: z.boolean(),
    address: requireAddress ? z.string().trim().min(1, translate("attendance.location.addressRequired")) : z.string(),
    radiusKm: z.string().refine((v) => Number(v) > 0 && Number(v) <= 50, translate("attendance.location.radiusRange")),
    policy: z.enum(["DENY_OUTSIDE", "ALLOW_WITH_NOTE", "ALLOW_ANYWHERE"]),
    point: z.string().refine((v) => v.trim() === "" || pointOf(v) !== null, translate("attendance.location.pointInvalid")),
  });

/** A saved place → the block's values (an office without a place → the defaults). */
export function geoZoneFrom(location: Partial<AttendanceLocation> | null | undefined): GeoZoneValues {
  if (!location) return GEO_ZONE_EMPTY;
  return {
    devices: location.devices?.length ? location.devices : GEO_ZONE_EMPTY.devices,
    qrCode: location.qrCode ?? GEO_ZONE_EMPTY.qrCode,
    geofencing: location.geofencing ?? GEO_ZONE_EMPTY.geofencing,
    address: location.address ?? "",
    radiusKm: location.radiusKm != null ? String(location.radiusKm) : GEO_ZONE_EMPTY.radiusKm,
    policy: location.policy ?? GEO_ZONE_EMPTY.policy,
    point: location.latitude != null && location.longitude != null ? formatGeoPoint([location.latitude, location.longitude]) : "",
  };
}

/** The block's values → what the server takes (attendance/locations and an office's `geo`). */
export function geoZoneInput({ point, radiusKm, address, ...rest }: GeoZoneValues): GeoZoneInput {
  const at = pointOf(point);
  return { ...rest, address: address.trim(), radiusKm: Number(radiusKm), latitude: at ? at[0] : null, longitude: at ? at[1] : null };
}

type Errors = Partial<Record<keyof GeoZoneValues, { message?: string } | undefined>>;

export interface GeoZoneFieldsProps {
  value: GeoZoneValues;
  onChange: (next: GeoZoneValues) => void;
  errors?: Errors;
  requireAddress?: boolean;
}

export function GeoZoneFields({ value, onChange, errors, requireAddress = true }: GeoZoneFieldsProps) {
  const t = useT();
  const policyOptions = useMemo(() => LOCATION_POLICIES.map((p) => ({ value: p, label: tEnum("attendance.policy", p) })), [t]);
  const [link, setLink] = useState("");
  const [notice, setNotice] = useState("");
  const [locating, setLocating] = useState(false);
  const [focusKey, setFocusKey] = useState(0);

  const set = <K extends keyof GeoZoneValues>(key: K, next: GeoZoneValues[K]) => onChange({ ...value, [key]: next });
  const toggleDevice = (device: ClockDevice, on: boolean) =>
    set("devices", on ? Array.from(new Set([...value.devices, device])) : value.devices.filter((d) => d !== device));

  const point = pointOf(value.point);
  const radius = Number(value.radiusKm);
  const placePoint = (p: GeoPoint, fly: boolean) => {
    setNotice("");
    onChange({ ...value, point: formatGeoPoint(p) });
    if (fly) setFocusKey((k) => k + 1);
  };

  const applyLink = (text: string) => {
    const parsed = parseGeoPoint(text);
    if (parsed.ok) {
      placePoint(parsed.point, true);
      setLink("");
      return;
    }
    if (parsed.reason !== "empty") setNotice(t(parsed.reason === "short" ? "attendance.location.linkShort" : "attendance.location.linkInvalid"));
  };

  const locate = () => {
    setNotice("");
    if (typeof navigator === "undefined" || !navigator.geolocation || !window.isSecureContext) {
      setNotice(t("attendance.location.geoDenied"));
      return;
    }
    setLocating(true);
    navigator.geolocation.getCurrentPosition(
      (p) => {
        setLocating(false);
        placePoint([p.coords.latitude, p.coords.longitude], true);
      },
      () => {
        setLocating(false);
        setNotice(t("attendance.location.geoDenied"));
      },
      { enableHighAccuracy: true, timeout: 10000 },
    );
  };

  return (
    <div className="flex min-w-0 flex-col gap-7">
      <Field label={t("attendance.location.devices")} required error={errors?.devices?.message}>
        <div className="flex flex-wrap gap-x-8 gap-y-3 pt-1">
          <Checkbox label={tEnum("attendance.device", "DESKTOP")} checked={value.devices.includes("DESKTOP")} onCheckedChange={(on) => toggleDevice("DESKTOP", on)} />
          <Checkbox label={tEnum("attendance.device", "MOBILE")} checked={value.devices.includes("MOBILE")} onCheckedChange={(on) => toggleDevice("MOBILE", on)} />
        </div>
      </Field>
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 sm:gap-6">
        <Switch label={t("attendance.location.qrCode")} labelSide="right" checked={value.qrCode} onCheckedChange={(on) => set("qrCode", on)} />
        <Switch label={t("attendance.location.geofencing")} labelSide="right" checked={value.geofencing} onCheckedChange={(on) => set("geofencing", on)} />
      </div>
      <Field label={t("attendance.location.address")} required={requireAddress} error={errors?.address?.message}>
        <Input placeholder={t("attendance.location.addressPlaceholder")} value={value.address} onChange={(e) => set("address", e.target.value)} />
      </Field>
      <Field label={t("attendance.location.radius")} required hint={t("attendance.location.radiusHint")} error={errors?.radiusKm?.message}>
        <Input
          type="number"
          step="0.01"
          min="0.01"
          max="50"
          inputMode="decimal"
          trailing={<span className="text-sm text-ink-3">km</span>}
          value={value.radiusKm}
          onChange={(e) => set("radiusKm", e.target.value)}
        />
      </Field>

      <div className="flex min-w-0 flex-col gap-3">
        <span className="text-sm font-medium leading-5 text-ink">{t("attendance.location.map")}</span>
        <div className="flex min-w-0 flex-col gap-2 sm:flex-row">
          <div className="flex min-w-0 flex-1 gap-2">
            <Input
              size="sm"
              wrapperClassName="min-w-0 flex-1"
              aria-label={t("attendance.location.link")}
              placeholder={t("attendance.location.linkPlaceholder")}
              value={link}
              onChange={(e) => setLink(e.target.value)}
              onPaste={(e) => {
                const text = e.clipboardData.getData("text");
                if (text && parseGeoPoint(text).ok) {
                  e.preventDefault();
                  applyLink(text);
                }
              }}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  applyLink(link);
                }
              }}
            />
            <Button variant="secondary" size="sm" onClick={() => applyLink(link)} disabled={!link.trim()}>
              {t("attendance.location.linkApply")}
            </Button>
          </div>
          <Button variant="secondary" size="sm" leadingIcon={<LocateFixed />} onClick={locate} loading={locating}>
            {locating ? t("attendance.location.locating") : t("attendance.location.myLocation")}
          </Button>
        </div>
        <GeoMap
          point={point}
          radiusKm={Number.isFinite(radius) ? radius : null}
          onPick={(p) => placePoint(p, false)}
          focusKey={focusKey}
          label={t("attendance.location.map")}
          className="h-[260px] sm:h-[300px]"
        />
        {notice ? <FieldError>{notice}</FieldError> : null}
        <p className="text-xs leading-4 text-ink-3">{t("attendance.location.mapHint")}</p>
      </div>

      <Field label={t("attendance.location.point")} hint={t("attendance.location.pointHint")} error={errors?.point?.message}>
        <Input placeholder="41.2756, 69.2034" inputMode="decimal" value={value.point} onChange={(e) => set("point", e.target.value)} onBlur={() => point && set("point", formatGeoPoint(point))} />
      </Field>
      <Field label={t("attendance.location.policy")} required error={errors?.policy?.message}>
        <Select options={policyOptions} value={value.policy} onValueChange={(p) => set("policy", p as LocationPolicy)} />
      </Field>
    </div>
  );
}
