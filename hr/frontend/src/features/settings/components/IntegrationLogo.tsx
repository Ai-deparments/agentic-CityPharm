import type { Integration } from "../data/types";

/** 64 px round logo. The two reference logos (Workable "w", Lever slanted mark) are drawn inline; others use a letter. */
export function IntegrationLogo({ integration }: { integration: Integration }) {
  const { bg, glyph } = integration.logo;
  return (
    <span className="grid size-16 shrink-0 place-items-center rounded-full text-white" style={{ backgroundColor: bg }} aria-hidden>
      {glyph === "w" ? (
        <svg viewBox="0 0 40 40" className="size-9" fill="none" stroke="currentColor" strokeWidth={4} strokeLinecap="round" strokeLinejoin="round">
          <path d="M8 13c0 7 3 15 7 15s5-7 5-12c0 5 1 12 5 12s7-8 7-15" />
        </svg>
      ) : glyph === "lever" ? (
        <svg viewBox="0 0 40 40" className="size-9" fill="currentColor">
          <path d="M11 29.5 25.5 11a2.4 2.4 0 0 1 3.6 3.4L14.5 33H11z" />
          <path d="M20 33h8.5v-3.5L24 29z" opacity={0.9} />
        </svg>
      ) : (
        <span className="text-2xl font-extrabold leading-none">{glyph}</span>
      )}
    </span>
  );
}
