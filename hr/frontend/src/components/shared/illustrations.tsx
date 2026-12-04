import type { SVGProps } from "react";
import { t } from "@/i18n";

/** Inline illustrations in the reference style: dark outline with brand-green accents. Colours follow the theme tokens. */

const INK = "var(--color-ink)";
const GREEN = "var(--color-brand)";
const SOFT = "var(--color-brand-soft)";
const PAPER = "var(--color-surface)";

export type IllustrationProps = SVGProps<SVGSVGElement>;

/** Laptop with a magnifier — empty lists and "nothing found" (reference frames 78, 96). */
export function EmptyIllustration(props: IllustrationProps) {
  const tile = (x: number, y: number, key: string) => (
    <g key={key} transform={`translate(${x} ${y})`}>
      <rect width="22" height="18" rx="2.5" fill={PAPER} stroke={INK} strokeWidth="1.4" />
      <circle cx="7" cy="7" r="2.4" fill={GREEN} />
      <path d="M3.6 14.2c.5-2.6 6.3-2.6 6.8 0" stroke={GREEN} strokeWidth="1.4" strokeLinecap="round" />
      <path d="M13 6h5.5M13 10h4" stroke={INK} strokeWidth="1.2" strokeLinecap="round" />
    </g>
  );
  return (
    <svg viewBox="0 0 220 190" fill="none" role="img" aria-label={t("common.empty.title")} {...props}>
      {/* note under the laptop */}
      <g transform="rotate(-28 44 150)">
        <rect x="18" y="140" width="56" height="26" rx="2" fill={SOFT} stroke={GREEN} strokeWidth="1.4" />
        <path d="M26 149h20M26 156h32" stroke={GREEN} strokeWidth="1.4" strokeLinecap="round" />
      </g>
      {/* laptop base */}
      <path d="M34 122 138 96l56 34-104 30z" fill={PAPER} stroke={INK} strokeWidth="1.8" strokeLinejoin="round" />
      <path d="M90 160v6l104-30v-6" stroke={INK} strokeWidth="1.8" strokeLinejoin="round" />
      <path d="M34 122v6l56 38" stroke={INK} strokeWidth="1.8" strokeLinejoin="round" />
      {/* keys */}
      <g stroke={INK} strokeWidth="1.3" strokeLinecap="round">
        <path d="m62 121 78-20M70 127l78-20M78 133l78-20M86 139l78-20M94 145l78-20" />
      </g>
      <path d="m108 150 30-8 8 5-30 8z" fill={SOFT} stroke={INK} strokeWidth="1.3" strokeLinejoin="round" />
      {/* screen */}
      <path d="M40 40c0-3 2-5.500 5-6.200L128 14c3.500-.800 6 1.200 6 4.500V96L40 120z" fill={PAPER} stroke={INK} strokeWidth="1.8" strokeLinejoin="round" />
      <g transform="skewY(-13.500) translate(0 12)">
        {tile(50, 46, "a")}
        {tile(78, 46, "b")}
        {tile(50, 70, "c")}
        {tile(78, 70, "d")}
        {tile(50, 94, "e")}
        {tile(78, 94, "f")}
      </g>
      {/* magnifier */}
      <circle cx="140" cy="38" r="26" fill={SOFT} stroke={INK} strokeWidth="2" />
      <circle cx="140" cy="38" r="19" fill={PAPER} stroke={INK} strokeWidth="1.4" />
      <circle cx="133" cy="33" r="4" fill={GREEN} />
      <path d="M127 46c1-5 11-5 12 0" stroke={GREEN} strokeWidth="1.800" strokeLinecap="round" />
      <path d="M143 30h8M143 36h6M143 42h8" stroke={INK} strokeWidth="1.4" strokeLinecap="round" />
      <path d="m158 57 12 13" stroke={INK} strokeWidth="5" strokeLinecap="round" />
      {/* hand */}
      <path
        d="M166 66c6-3 13-2 18 3l14 13c3 3 3 7 1 10l-8 12-20-12c-5-3-9-8-10-14"
        fill={PAPER}
        stroke={INK}
        strokeWidth="1.800"
        strokeLinejoin="round"
        strokeLinecap="round"
      />
      <path d="m191 104 12-20 9 5-11 21z" fill={PAPER} stroke={INK} strokeWidth="1.800" strokeLinejoin="round" />
      <path d="M170 76c4 0 8 2 10 6" stroke={INK} strokeWidth="1.4" strokeLinecap="round" />
    </svg>
  );
}

/** Green folder with a yellow arrow and floating documents — upload drop zones (frames 27, 72). */
export function UploadIllustration(props: IllustrationProps) {
  return (
    <svg viewBox="0 0 220 190" fill="none" role="img" aria-label={t("common.action.uploadFile")} {...props}>
      {/* floating picture, left */}
      <g transform="rotate(-10 44 62)">
        <rect x="24" y="46" width="40" height="32" rx="2" fill={PAPER} stroke={INK} strokeWidth="1.600" />
        <rect x="28" y="50" width="32" height="24" fill={SOFT} />
        <path d="m28 72 10-11 7 7 6-5 9 9z" fill={GREEN} />
        <circle cx="52" cy="56" r="2.600" fill={PAPER} stroke={INK} strokeWidth="1.2" />
      </g>
      {/* floating picture, top */}
      <g transform="rotate(-22 96 22)">
        <rect x="82" y="10" width="30" height="24" rx="2" fill={PAPER} stroke={INK} strokeWidth="1.600" />
        <path d="m85 31 8-9 5 5 4-3 7 7z" fill={GREEN} />
      </g>
      {/* document, top right */}
      <g transform="rotate(12 170 32)">
        <path d="M156 14h22l6 6v28h-28z" fill={PAPER} stroke={INK} strokeWidth="1.600" strokeLinejoin="round" />
        <path d="M161 24h16M161 30h18M161 36h18M161 42h12" stroke={INK} strokeWidth="1.2" strokeLinecap="round" />
      </g>
      {/* document, lower left */}
      <g transform="rotate(-18 40 118)">
        <rect x="28" y="102" width="24" height="32" rx="1.500" fill={PAPER} stroke={INK} strokeWidth="1.600" />
        <path d="M33 110h14M33 116h14M33 122h14M33 128h9" stroke={INK} strokeWidth="1.2" strokeLinecap="round" />
      </g>
      {/* folder back */}
      <path d="M70 98 118 84l10 8 44 6-8 76-88-22z" fill={GREEN} stroke={INK} strokeWidth="1.800" strokeLinejoin="round" />
      {/* arrow */}
      <path
        d="M112 44c22-8 44 4 44 26h12l-22 28-20-28h12c0-8-10-13-26-10z"
        fill="var(--color-yellow)"
        stroke={INK}
        strokeWidth="1.800"
        strokeLinejoin="round"
      />
      {/* folder front */}
      <path d="M62 104 150 118l42-14-30 72-88-22z" fill={GREEN} stroke={INK} strokeWidth="1.800" strokeLinejoin="round" />
      <path d="m150 118 12 58" stroke={INK} strokeWidth="1.800" strokeLinecap="round" />
      {/* squiggle */}
      <path d="M22 150c2 16 18 20 26 12 6-6-4-14-8-6-3 6 6 10 14 6" stroke={INK} strokeWidth="1.500" strokeLinecap="round" />
      <path d="m50 156 5 5-7 2" stroke={INK} strokeWidth="1.500" strokeLinecap="round" strokeLinejoin="round" />
      <circle cx="30" cy="34" r="3" fill={SOFT} />
      <circle cx="200" cy="96" r="3" fill={SOFT} />
    </svg>
  );
}

/** Green ring with a check and confetti — success dialogs and pages (frames 18, 69, auth). */
export function SuccessIllustration(props: IllustrationProps) {
  return (
    <svg viewBox="0 0 260 190" fill="none" role="img" aria-label={t("components.dialog.success")} {...props}>
      <circle cx="130" cy="94" r="62" fill={GREEN} />
      <circle cx="130" cy="94" r="38" fill={PAPER} />
      <path d="m116 95 10 10 19-21" stroke={GREEN} strokeWidth="5" strokeLinecap="round" strokeLinejoin="round" />
      {/* confetti */}
      <path d="m8 22 26 10-12 12z" fill="var(--color-info)" />
      <path d="M78 6c-8 3-9 14 0 17-4-5-4-12 0-17z" fill="var(--color-orange)" />
      <path d="m162 6 2.400 5 5.400.600-4 3.800 1 5.400-4.800-2.600-4.800 2.600 1-5.400-4-3.800 5.400-.600z" fill="var(--color-orange)" transform="scale(.7) translate(74 4)" />
      <path d="m226 46 3.400 7 7.600 1-5.600 5.400 1.400 7.600-6.800-3.600-6.800 3.600 1.400-7.600-5.600-5.400 7.600-1z" fill={GREEN} />
      <path d="M208 22c2-6 8-8 12-4m-10 10c3-5 9-6 12-2" stroke="var(--color-info)" strokeWidth="3" strokeLinecap="round" />
      <path d="M10 98c6-6 16-4 16 3 0 6-9 6-9 0m-9 1h28" stroke={GREEN} strokeWidth="3" strokeLinecap="round" />
      <path d="m36 164 5-10 5 8 5-10 5 7" stroke="var(--color-info)" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />
      <path d="M210 156c3 6 10 7 14 2" stroke="var(--color-info)" strokeWidth="4.500" strokeLinecap="round" />
      <circle cx="248" cy="92" r="6" fill="var(--color-danger-soft)" />
      <circle cx="242" cy="118" r="2.500" fill="var(--color-brand-soft)" />
    </svg>
  );
}
