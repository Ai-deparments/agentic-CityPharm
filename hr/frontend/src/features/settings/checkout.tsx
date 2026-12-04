// Standalone "Pay with card" page (reference frame 123). Rendered WITHOUT the app shell at /billing/checkout.
// Query params: ?plan=engage&employees=1&cycle=annual (defaults shown when missing).
import { useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { Controller, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { toast } from "sonner";
import { ChevronLeft } from "lucide-react";
import { useSession } from "@/lib/session";
import { cn } from "@/lib/cn";
import { Button, Field, Input, Select, toOptions } from "@/components/ui";
import { SuccessDialog } from "@/components/shared";
import { useCompany, useSubscribe } from "./api/queries";
import { t, tEnum, useT } from "@/i18n";
import { formatInteger, formatMoney } from "@/lib/format";
import { COUNTRIES, planById } from "./data/seed";
import { planUnitPrice } from "./components/PlanCard";
import type { BillingCycle } from "./data/types";

const CITIES: Record<string, string[]> = {
  Indonesia: ["Jakarta", "Semarang", "Bandung", "Surabaya"],
  Singapore: ["Singapore"],
  Malaysia: ["Kuala Lumpur", "Penang"],
  "United States": ["New York", "San Francisco", "Austin"],
  "United Kingdom": ["London", "Manchester"],
  Uzbekistan: ["Tashkent", "Samarkand"],
};
const PROVINCES: Record<string, string[]> = {
  Indonesia: ["DKI Jakarta", "Central Java", "West Java", "East Java"],
  Singapore: ["Central Region"],
  Malaysia: ["Selangor", "Penang"],
  "United States": ["NY", "CA", "TX"],
  "United Kingdom": ["Greater London", "Greater Manchester"],
  Uzbekistan: ["Tashkent", "Samarkand"],
};

const digits = (v: string) => v.replace(/\D/g, "");

function luhn(number: string): boolean {
  let sum = 0;
  let double = false;
  for (let i = number.length - 1; i >= 0; i -= 1) {
    let d = Number(number[i]);
    if (double) {
      d *= 2;
      if (d > 9) d -= 9;
    }
    sum += d;
    double = !double;
  }
  return sum % 10 === 0;
}

const schema = z.object({
  cardNumber: z
    .string()
    .transform(digits)
    .refine((v) => v.length >= 15 && v.length <= 16, t("settings.checkout.validation.cardNumber"))
    .refine(luhn, t("settings.checkout.validation.cardInvalid")),
  expiry: z.string().refine((v) => {
    const m = v.match(/^(\d{2})\s*\/\s*(\d{2})$/);
    if (!m) return false;
    const month = Number(m[1]);
    const year = 2000 + Number(m[2]);
    if (month < 1 || month > 12) return false;
    const now = new Date();
    return year > now.getFullYear() || (year === now.getFullYear() && month >= now.getMonth() + 1);
  }, t("settings.checkout.validation.expiry")),
  cvc: z.string().regex(/^\d{3,4}$/, t("settings.checkout.validation.cvc")),
  nameOnCard: z.string().trim().min(2, t("settings.checkout.validation.nameOnCard")),
  country: z.string().min(1, t("settings.checkout.validation.country")),
  address: z.string().trim().min(4, t("settings.checkout.validation.address")),
  city: z.string().min(1, t("settings.checkout.validation.city")),
  province: z.string().min(1, t("settings.checkout.validation.province")),
  postalCode: z.string().trim().regex(/^[A-Za-z0-9 -]{3,10}$/, t("settings.checkout.validation.postalCode")),
});
type FormValues = z.infer<typeof schema>;

const formatCard = (v: string) => digits(v).slice(0, 16).replace(/(\d{4})(?=\d)/g, "$1 ");
const formatExpiry = (v: string) => {
  const d = digits(v).slice(0, 4);
  return d.length > 2 ? `${d.slice(0, 2)}/${d.slice(2)}` : d;
};

export default function CheckoutPage() {
  const t = useT();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const plan = planById(params.get("plan")) ?? planById("engage")!;
  const employees = Math.max(1, Number(params.get("employees")) || 1);
  const cycle: BillingCycle = params.get("cycle") === "monthly" ? "monthly" : "annual";
  const unit = planUnitPrice(plan, cycle) * (cycle === "annual" ? 12 : 1);
  const subtotal = unit * employees;
  const planName = tEnum("settings.planId", plan.id, plan.name);
  const planBrand = tEnum("settings.planBrand", plan.id, plan.name);

  const [promoOpen, setPromoOpen] = useState(false);
  const [promo, setPromo] = useState("");
  const [discount, setDiscount] = useState(0);
  const [done, setDone] = useState(false);
  const subscribe = useSubscribe();
  const company = useCompany();
  const session = useSession((s) => s.user);

  const total = Math.max(0, subtotal - discount);

  const applyPromo = () => {
    const code = promo.trim().toUpperCase();
    if (code === "WELCOME20") {
      setDiscount(Math.round(subtotal * 0.2 * 100) / 100);
      toast.success(t("settings.checkout.promoApplied"), { description: t("settings.checkout.promoAppliedDescription") });
      setPromoOpen(false);
    } else if (code) {
      toast.error(t("settings.checkout.promoInvalid"));
    }
  };

  const {
    register,
    control,
    handleSubmit,
    setValue,
    watch,
    formState: { errors },
  } = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: { cardNumber: "", expiry: "", cvc: "", nameOnCard: "", country: "Uzbekistan", address: "", city: "", province: "", postalCode: "" },
  });
  const country = watch("country");
  const countryOptions = useMemo(() => COUNTRIES.map((value) => ({ value, label: tEnum("settings.country", value) })), []);
  const cityOptions = useMemo(() => toOptions(CITIES[country] ?? []), [country]);
  const provinceOptions = useMemo(() => toOptions(PROVINCES[country] ?? []), [country]);

  const submit = handleSubmit(() =>
    subscribe.mutate(
      { planId: plan.id, employees, price: total, cycle },
      { onSuccess: () => setDone(true), onError: () => toast.error(t("settings.checkout.paymentFailed")) },
    ),
  );

  const cycleLabel = cycle === "annual" ? t("settings.checkout.perYear") : t("settings.checkout.perMonth");

  return (
    <div className="grid min-h-dvh grid-cols-1 lg:grid-cols-2">
      {/* Order summary */}
      <aside className="relative overflow-hidden bg-brand text-white">
        <div aria-hidden className="pointer-events-none absolute inset-0">
          <div className="absolute -left-24 top-[18%] h-[520px] w-[420px] rotate-[18deg] rounded-[48px] bg-white/[0.035]" />
          <div className="absolute left-[32%] top-[48%] h-[420px] w-[360px] -rotate-[14deg] rounded-[48px] bg-black/[0.03]" />
        </div>
        <div className="relative mx-auto flex min-h-dvh w-full max-w-[560px] flex-col px-8 pb-10 pt-[120px] lg:pl-12">
          <button
            type="button"
            onClick={() => navigate("/settings/subscription")}
            aria-label={t("settings.checkout.back")}
            className="-ml-2 grid size-9 place-items-center rounded-full text-white outline-none transition-colors duration-150 hover:bg-white/10 focus-visible:bg-white/15"
          >
            <ChevronLeft className="size-5" strokeWidth={2.25} />
          </button>
          <p className="mt-6 text-lg font-medium text-white/90">{t("settings.checkout.subscribeTo", { plan: planBrand })}</p>
          <div className="mt-3 flex items-end gap-3">
            <span className="text-[44px] font-bold leading-none tracking-tight">{formatMoney(total)}</span>
            <span className="pb-1 text-[11px] font-semibold uppercase leading-[13px] tracking-wide text-white/70">{cycleLabel}</span>
          </div>

          <div className="mt-8 h-px bg-white/25" />
          <SummaryRow label={planName} value={formatMoney(subtotal)} />
          <SummaryRow muted label={cycle === "annual" ? t("settings.checkout.billedAnnually") : t("settings.checkout.billedMonthly")} value={`${t("settings.checkout.perEmployee", { price: formatMoney(unit) })}${employees > 1 ? ` × ${formatInteger(employees)}` : ""}`} />
          <SummaryRow label={t("settings.checkout.subtotal")} value={formatMoney(subtotal)} className="mt-4" />
          <div className="mt-6 h-px bg-white/25" />
          <div className="flex items-center justify-between gap-4 py-6">
            <div className="flex items-center gap-3">
              <span className="text-sm font-medium text-white/90">{t("settings.checkout.promo")}</span>
              {promoOpen ? (
                <span className="flex items-center gap-2">
                  <input
                    aria-label={t("settings.checkout.promo")}
                    value={promo}
                    onChange={(e) => setPromo(e.target.value)}
                    onKeyDown={(e) => e.key === "Enter" && applyPromo()}
                    placeholder="WELCOME20"
                    autoFocus
                    className="h-8 w-[130px] rounded-sm border border-white/40 bg-white/10 px-2.5 text-xs font-semibold uppercase text-white placeholder:text-white/40 focus:outline-none focus-visible:border-white"
                  />
                  <button type="button" onClick={applyPromo} className="h-8 rounded-sm bg-white px-3 text-xs font-bold text-brand transition-colors duration-150 hover:bg-white/90">
                    {t("common.action.apply")}
                  </button>
                </span>
              ) : (
                <button
                  type="button"
                  onClick={() => setPromoOpen(true)}
                  className="rounded-[6px] bg-white/20 px-2.5 py-1 text-[10px] font-bold uppercase tracking-[0.04em] text-white transition-colors duration-150 hover:bg-white/30 focus-visible:bg-white/30 focus-visible:outline-none"
                >
                  {discount > 0 ? t("settings.checkout.changeCode") : t("settings.checkout.inputCode")}
                </button>
              )}
            </div>
            <span className="text-sm font-semibold">{discount > 0 ? `-${formatMoney(discount)}` : formatMoney(0)}</span>
          </div>
          <div className="h-px bg-white/25" />
          <SummaryRow label={t("common.label.total")} value={formatMoney(total)} className="pt-6" />

          <p className="mt-auto pt-16 text-sm font-medium text-white/90">{t("settings.checkout.footer")}</p>
        </div>
      </aside>

      {/* Payment form */}
      <main className="bg-app">
        <form noValidate onSubmit={submit} className="mx-auto flex w-full max-w-[584px] flex-col px-8 pb-16 pt-[120px] lg:px-6">
          <h1 className="text-[32px] font-bold leading-10 text-ink">{t("settings.checkout.title")}</h1>
          <p className="mt-4 text-lg font-medium text-ink">
            {t("settings.checkout.email")} <span className="text-ink">{company.data?.email || session?.email || ""}</span>
          </p>

          <div className="mt-8 flex flex-col gap-7">
            <Field label={t("settings.checkout.cardInfo")} required error={errors.cardNumber?.message ?? errors.expiry?.message ?? errors.cvc?.message}>
              <div className="flex flex-col gap-3">
                <Input
                  placeholder="1234 1234 1234 1234"
                  inputMode="numeric"
                  autoComplete="cc-number"
                  invalid={Boolean(errors.cardNumber)}
                  {...register("cardNumber", { onChange: (e) => setValue("cardNumber", formatCard(e.target.value)) })}
                />
                <div className="grid grid-cols-2 gap-3">
                  <Input
                    id="checkout-expiry"
                    aria-label={t("settings.checkout.expiryAria")}
                    placeholder={t("settings.checkout.expiryPlaceholder")}
                    inputMode="numeric"
                    autoComplete="cc-exp"
                    invalid={Boolean(errors.expiry)}
                    {...register("expiry", { onChange: (e) => setValue("expiry", formatExpiry(e.target.value)) })}
                  />
                  <Input id="checkout-cvc" aria-label="CVC" placeholder="CVC" inputMode="numeric" autoComplete="cc-csc" maxLength={4} invalid={Boolean(errors.cvc)} {...register("cvc")} />
                </div>
              </div>
            </Field>

            <Field label={t("settings.checkout.nameOnCard")} required error={errors.nameOnCard?.message}>
              <Input placeholder={t("settings.checkout.namePlaceholder")} autoComplete="cc-name" {...register("nameOnCard")} />
            </Field>

            <Field label={t("settings.checkout.address")} required error={errors.country?.message ?? errors.address?.message ?? errors.city?.message ?? errors.province?.message ?? errors.postalCode?.message}>
              <div className="flex flex-col gap-3">
                <Controller
                  control={control}
                  name="country"
                  render={({ field }) => (
                    <Select
                      aria-label={t("settings.checkout.countryAria")}
                      options={countryOptions}
                      value={field.value}
                      onValueChange={(v) => {
                        field.onChange(v);
                        setValue("city", "");
                        setValue("province", "");
                      }}
                      invalid={Boolean(errors.country)}
                    />
                  )}
                />
                <Input id="checkout-address" aria-label={t("settings.checkout.streetAria")} placeholder={t("settings.checkout.addressPlaceholder")} autoComplete="street-address" invalid={Boolean(errors.address)} {...register("address")} />
                <Controller
                  control={control}
                  name="city"
                  render={({ field }) => <Select id="checkout-city" aria-label={t("settings.checkout.city")} options={cityOptions} value={field.value} onValueChange={field.onChange} placeholder={t("settings.checkout.city")} invalid={Boolean(errors.city)} />}
                />
                <div className="grid grid-cols-2 gap-3">
                  <Controller
                    control={control}
                    name="province"
                    render={({ field }) => (
                      <Select id="checkout-province" aria-label={t("settings.checkout.province")} options={provinceOptions} value={field.value} onValueChange={field.onChange} placeholder={t("settings.checkout.province")} invalid={Boolean(errors.province)} />
                    )}
                  />
                  <Input id="checkout-postal" aria-label={t("settings.checkout.postalCode")} placeholder={t("settings.checkout.postalCode")} autoComplete="postal-code" invalid={Boolean(errors.postalCode)} {...register("postalCode")} />
                </div>
              </div>
            </Field>
          </div>

          <Button type="submit" fullWidth loading={subscribe.isPending} className="mt-10">
            {t("settings.checkout.subscribe")}
          </Button>
          <p className="mt-6 text-xs font-medium leading-5 text-ink-3">
            {t("settings.checkout.legal")}
          </p>
        </form>
      </main>

      <SuccessDialog
        open={done}
        onOpenChange={setDone}
        title={t("settings.checkout.successTitle")}
        description={t("settings.checkout.successDescription", { plan: planBrand, count: formatInteger(employees), cycle: tEnum("settings.billingCycle", cycle).toLowerCase() })}
        actionLabel={t("settings.checkout.back")}
        onAction={() => navigate("/settings/subscription")}
      />
    </div>
  );
}

function SummaryRow({ label, value, muted = false, className }: { label: string; value: string; muted?: boolean; className?: string }) {
  return (
    <div className={cn("flex items-baseline justify-between gap-4", muted ? "mt-1.5 text-xs text-white/60" : "pt-6 text-sm text-white/95", className)}>
      <span className="font-medium">{label}</span>
      <span className={muted ? "font-medium" : "font-semibold"}>{value}</span>
    </div>
  );
}
