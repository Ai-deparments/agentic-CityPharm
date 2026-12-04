import type { AgentMode } from "./use-live";

/** Rauf, the recruiter, drawn in our own SVG (no picture from the web): a person behind a laptop. What he does shows in
 * small ways — the hands tap when he types, the eyes go along a line when he reads, dots rise when he thinks, a sheet
 * with ticks when he grades. Centred on (0, 0), about 132 × 132. The motion is CSS (live.css) and stops for people who
 * ask for less motion. */
export function RaufAgent({ mode }: { mode: AgentMode }) {
  const pose = mode === "heard" ? "reading" : mode === "graded" ? "grading" : mode === "done" || mode === "first" || mode === "invited" || mode === "hr" ? "send" : mode;
  return (
    <g className={`rauf rauf--${pose}`} aria-hidden="true">
      {/* the seat's shadow */}
      <ellipse className="rauf-floor" cx="0" cy="62" rx="58" ry="6" />
      {/* torso: the shirt and its collar */}
      <path className="rauf-shirt" d="M-44 62 C-44 26 -30 14 0 14 C30 14 44 26 44 62 Z" />
      <path className="rauf-collar" d="M-11 15 L0 29 L11 15 Z" />
      {/* neck and head */}
      <rect className="rauf-skin" x="-7" y="4" width="14" height="13" rx="4" />
      <circle className="rauf-skin" cx="0" cy="-16" r="23" />
      <path className="rauf-hair" d="M-23 -18 C-24 -38 -10 -44 2 -43 C16 -43 25 -34 23 -19 C18 -27 9 -31 -1 -31 C-11 -31 -18 -27 -23 -18 Z" />
      <circle className="rauf-skin" cx="-23" cy="-14" r="4" />
      <circle className="rauf-skin" cx="23" cy="-14" r="4" />
      {/* eyes: their own group moves (reading, thinking); the lids blink */}
      <g className="rauf-eyes">
        <ellipse className="rauf-eye" cx="-8" cy="-15" rx="2.6" ry="3" />
        <ellipse className="rauf-eye" cx="8" cy="-15" rx="2.6" ry="3" />
      </g>
      <g className="rauf-lids">
        <rect className="rauf-skin" x="-11.5" y="-19" width="7" height="4" />
        <rect className="rauf-skin" x="4.5" y="-19" width="7" height="4" />
      </g>
      <path className="rauf-brow" d="M-12 -22 Q-8 -24.5 -4 -22" />
      <path className="rauf-brow" d="M4 -22 Q8 -24.5 12 -22" />
      <path className="rauf-mouth" d="M-5 -4 Q0 0 5 -4" />
      {/* the laptop: its lid towards us, the hands at its edge */}
      <path className="rauf-laptop-base" d="M-40 60 L40 60 L46 66 L-46 66 Z" />
      <rect className="rauf-laptop" x="-34" y="26" width="68" height="36" rx="4" />
      <circle className="rauf-laptop-mark" cx="0" cy="44" r="3.2" />
      <g className="rauf-hand rauf-hand--l">
        <ellipse className="rauf-skin" cx="-24" cy="61" rx="7" ry="4.5" />
      </g>
      <g className="rauf-hand rauf-hand--r">
        <ellipse className="rauf-skin" cx="24" cy="61" rx="7" ry="4.5" />
      </g>
      {/* thinking: three dots rise over the head */}
      <g className="rauf-think">
        <circle cx="26" cy="-46" r="3" />
        <circle cx="35" cy="-55" r="3.6" />
        <circle cx="46" cy="-64" r="4.2" />
      </g>
      {/* grading: a sheet with ticks beside him */}
      <g className="rauf-sheet">
        <rect x="48" y="0" width="26" height="34" rx="3" />
        <path d="M53 9 l3 3 l5 -6 M53 18 l3 3 l5 -6 M53 27 l3 3 l5 -6" />
        <path className="rauf-sheet-line" d="M64 9 h6 M64 18 h6 M64 27 h6" />
      </g>
    </g>
  );
}
