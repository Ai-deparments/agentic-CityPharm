// Small presentational primitives. Sizes follow UX §2.2: controls 48 px, cards r16, controls r12, tap target ≥ 44 px.
import type { ButtonHTMLAttributes, InputHTMLAttributes, ReactNode, TextareaHTMLAttributes } from "react";
import { CircleAlert } from "lucide-react";
import { cn } from "@/lib/cn";
import { LOGO_URL, useBrand } from "@/lib/brand";
import { t } from "@/i18n";

type ButtonVariant = "primary" | "secondary" | "ghost" | "danger-ghost";

export function Button({ variant = "primary", pending = false, className, children, disabled, ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: ButtonVariant; pending?: boolean }) {
  return (
    <button
      type="button"
      aria-busy={pending || undefined}
      disabled={disabled || pending}
      className={cn(
        "press relative flex h-12 w-full items-center justify-center gap-2 overflow-hidden rounded-control px-4 text-[15px] font-semibold disabled:opacity-50",
        variant === "primary" && "bg-primary text-primary-fg",
        variant === "secondary" && "border border-line bg-surface text-ink",
        variant === "ghost" && "text-ink-2",
        variant === "danger-ghost" && "text-danger",
        className,
      )}
      {...rest}
    >
      {children}
      {pending && <span aria-hidden className="skeleton absolute inset-x-0 bottom-0 h-[3px] rounded-none opacity-80" />}
    </button>
  );
}

export function Card({ className, children }: { className?: string; children: ReactNode }) {
  return <div className={cn("rounded-card bg-surface p-4 shadow-card", className)}>{children}</div>;
}

export type Tone = "neutral" | "success" | "danger" | "info";
const toneClass: Record<Tone, string> = {
  neutral: "bg-neutral-soft text-ink-2",
  success: "bg-brand-soft text-brand",
  danger: "bg-danger-soft text-danger",
  info: "bg-violet-soft text-violet",
};

export function Pill({ tone = "neutral", children }: { tone?: Tone; children: ReactNode }) {
  return <span className={cn("inline-flex h-6 items-center whitespace-nowrap rounded-full px-2.5 text-[11px] font-bold uppercase tracking-wide", toneClass[tone])}>{children}</span>;
}


export const Skeleton = ({ className }: { className?: string }) => <div aria-hidden className={cn("skeleton", className)} />;

export function SkeletonCards({ count = 4 }: { count?: number }) {
  return (
    <div role="status" aria-label={t("app.loading")} className="flex flex-col gap-3">
      {Array.from({ length: count }, (_, i) => (
        <Card key={i}>
          <Skeleton className="h-5 w-3/5" />
          <Skeleton className="mt-3 h-4 w-2/5" />
          <div className="mt-4 flex gap-2">
            <Skeleton className="h-6 w-24 rounded-full" />
            <Skeleton className="h-6 w-28 rounded-full" />
          </div>
        </Card>
      ))}
    </div>
  );
}

export function EmptyState({ icon, text, action }: { icon: ReactNode; text: string; action?: ReactNode }) {
  return (
    <div className="animate-fade flex flex-col items-center px-6 py-14 text-center">
      <div className="grid size-16 place-items-center rounded-full bg-neutral-soft text-ink-3">{icon}</div>
      <p className="mt-4 max-w-[280px] text-[15px] text-ink-2">{text}</p>
      {action && <div className="mt-5 w-full max-w-[240px]">{action}</div>}
    </div>
  );
}

export function ErrorState({ onRetry }: { onRetry: () => void }) {
  return (
    <div role="alert" className="animate-fade flex flex-col items-center px-6 py-14 text-center">
      <div className="grid size-16 place-items-center rounded-full bg-danger-soft text-danger"><CircleAlert size={28} aria-hidden /></div>
      <h2 className="mt-4 text-base font-semibold">{t("error.server.title")}</h2>
      <p className="mt-1 max-w-[280px] text-ink-2">{t("error.server.body")}</p>
      <div className="mt-5 w-full max-w-[240px]"><Button variant="secondary" onClick={onRetry}>{t("common.retry")}</Button></div>
    </div>
  );
}

export function Field({ label, required, optional, error, htmlFor, children }: { label: string; required?: boolean; optional?: boolean; error?: string; htmlFor?: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={htmlFor} className="text-[13px] font-semibold">
        {label}
        {required && <span className="text-danger"> *</span>}
        {optional && <span className="font-medium text-ink-3"> ({t("common.optional")})</span>}
      </label>
      {children}
      <p aria-live="polite" className={cn("min-h-0 text-[13px] text-danger", !error && "hidden")}>{error}</p>
    </div>
  );
}

const controlClass = (invalid?: boolean) => cn("w-full rounded-control border bg-surface px-4 text-[15px] outline-none transition-shadow placeholder:text-ink-3 focus:border-brand focus:shadow-[0_0_0_3px_color-mix(in_srgb,var(--color-brand)_16%,transparent)]", invalid ? "border-danger" : "border-line");

export const TextInput = ({ invalid, className, ...rest }: InputHTMLAttributes<HTMLInputElement> & { invalid?: boolean }) => <input aria-invalid={invalid || undefined} className={cn(controlClass(invalid), "h-12", className)} {...rest} />;

export const TextArea = ({ invalid, className, ...rest }: TextareaHTMLAttributes<HTMLTextAreaElement> & { invalid?: boolean }) => <textarea aria-invalid={invalid || undefined} className={cn(controlClass(invalid), "min-h-[140px] resize-none py-3", className)} {...rest} />;

/** The company's mark (lib/brand.ts): its logo picture when it has one, else its letters on the brand colour. */
export function CompanyMark({ size = 20 }: { name?: string; size?: number }) {
  const brand = useBrand();
  if (brand.logo) return <img src={LOGO_URL} alt="" aria-hidden width={size} height={size} className="inline-block shrink-0 rounded-full object-contain" />;
  return (
    <span aria-hidden style={{ width: size, height: size, fontSize: Math.round(size * (brand.short.length > 1 ? 0.36 : 0.46)) }} className="inline-grid shrink-0 place-items-center rounded-full bg-brand font-bold text-brand-on">
      {brand.short.toUpperCase()}
    </span>
  );
}
