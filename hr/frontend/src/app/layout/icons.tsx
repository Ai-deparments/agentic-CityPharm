// Shell-only glyphs drawn to match the reference where lucide has no close equivalent.
// All accept the same props as lucide icons so they can be mixed freely in `app/nav.ts`.
import { useState, type SVGProps } from "react";
import { cn } from "@/lib/cn";
import { LOGO_URL, useBrand } from "@/lib/brand";

export interface ShellIconProps extends Omit<SVGProps<SVGSVGElement>, "ref"> {
  size?: number | string;
  strokeWidth?: number | string;
}

function Base({ size = 24, strokeWidth = 1.5, children, ...rest }: ShellIconProps) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={strokeWidth}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      {...rest}
    >
      {children}
    </svg>
  );
}

/** The company's mark (src/lib/brand.ts): its logo picture (/brand/logo) when it has one, else its 1–3 letters in a
 *  square of the brand colour (the square takes `currentColor`; the letters white or ink, whichever reads on it). */
export function LogoMark({ className }: { className?: string }) {
  const brand = useBrand();
  const [broken, setBroken] = useState(false);
  if (brand.logo && !broken) {
    return (
      <img src={LOGO_URL} alt="" aria-hidden="true" width={28} height={28} onError={() => setBroken(true)}
           className={cn("size-7 shrink-0 rounded-[7px] object-contain dark:ring-1 dark:ring-white/25", className)} />
    );
  }
  const letters = brand.short.slice(0, 3);
  const fontSize = letters.length >= 3 ? 9.5 : letters.length === 2 ? 12.5 : 15;
  return (
    <svg width="28" height="28" viewBox="0 0 28 28" aria-hidden="true" className={cn("shrink-0", className)}>
      <rect width="28" height="28" rx="7" fill="currentColor" />
      <text x="14" y={14 + fontSize * 0.37} textAnchor="middle" style={{ fill: "var(--brand-on, #fff)" }} fontSize={fontSize}
            fontWeight="800" letterSpacing="-0.3" fontFamily="'Manrope Variable', ui-sans-serif, system-ui, sans-serif">{letters}</text>
    </svg>
  );
}

/** Clipboard with two text lines (sidebar "Checklist"). */
export function ChecklistIcon(props: ShellIconProps) {
  return (
    <Base {...props}>
      <path d="M8.5 4.5H7a4 4 0 0 0-4 4v9a4 4 0 0 0 4 4h10a4 4 0 0 0 4-4v-9a4 4 0 0 0-4-4h-1.5" />
      <rect x="8.5" y="2.5" width="7" height="4" rx="1.5" />
      <path d="M8 12h7" />
      <path d="M8 16h4.5" />
    </Base>
  );
}

/** Stopwatch with a top button and an upright hand (sidebar "Time Off"). */
export function TimeOffIcon(props: ShellIconProps) {
  return (
    <Base {...props}>
      <path d="M9.5 1.5h5" />
      <circle cx="12" cy="13.5" r="9.25" />
      <path d="M12 8.5v5" />
    </Base>
  );
}

/** Calendar with a single day dot (sidebar "Attendance"). */
export function AttendanceIcon(props: ShellIconProps) {
  return (
    <Base {...props}>
      <path d="M8 2v4" />
      <path d="M16 2v4" />
      <rect x="3" y="4" width="18" height="18" rx="2" />
      <path d="M3 10h18" />
      <circle cx="12" cy="16" r="1" fill="currentColor" stroke="none" />
    </Base>
  );
}

/** Pay card with an open corner and a small plus (sidebar "Payroll"). */
export function PayrollIcon(props: ShellIconProps) {
  return (
    <Base {...props}>
      <path d="M15 5H5a3 3 0 0 0-3 3v9a3 3 0 0 0 3 3h14a3 3 0 0 0 3-3v-5.5" />
      <path d="M6 10.5h5.5" />
      <path d="M6 14.5h2.5" />
      <path d="M20 2v5" />
      <path d="M17.5 4.5h5" />
    </Base>
  );
}

/** Solid sun with short rays, as drawn in the theme switch. */
export function SunIcon({ size = 16, className }: { size?: number | string; className?: string }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="currentColor"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      aria-hidden="true"
      className={className}
    >
      <circle cx="12" cy="12" r="5.5" stroke="none" />
      <path d="M12 1.75v1M12 21.25v1M1.75 12h1M21.25 12h1M4.75 4.75l.7.7M18.55 18.55l.7.7M4.75 19.25l.7-.7M18.55 5.45l.7-.7" fill="none" />
    </svg>
  );
}

/** Wide, shallow chevron used on sidebar rows (14 × 7 at size 24). */
export function RowChevron(props: ShellIconProps) {
  return (
    <Base {...props}>
      <path d="M5 9l7 7 7-7" />
    </Base>
  );
}

/** "<<" collapse glyph with the wider spacing drawn in the reference. */
export function CollapseIcon(props: ShellIconProps) {
  return (
    <Base strokeWidth={1.6} {...props}>
      <path d="M9 7.5 4.5 12 9 16.5" />
      <path d="M19 7.5 14.5 12l4.5 4.5" />
    </Base>
  );
}
