import { forwardRef, useState, type HTMLAttributes } from "react";
import type { AvatarTint } from "@/data/people";
import { initials } from "@/lib/format";
import { cn } from "@/lib/cn";
import { t } from "@/i18n";

export type AvatarSize = "xs" | "sm" | "md" | "lg" | "xl" | "2xl";

const SIZE: Record<AvatarSize, string> = {
  xs: "size-6 text-[9px]",
  sm: "size-8 text-[11px]",
  md: "size-10 text-[13px]",
  lg: "size-12 text-sm",
  xl: "size-16 text-lg",
  "2xl": "size-24 text-[28px]",
};

const DOT: Record<AvatarSize, string> = {
  xs: "size-2 border",
  sm: "size-2.5 border-[1.5px]",
  md: "size-3 border-2",
  lg: "size-3 border-2",
  xl: "size-3.5 border-2",
  "2xl": "size-4 border-2",
};

const TINT: Record<AvatarTint, string> = {
  green: "bg-brand-soft text-brand",
  blue: "bg-info-soft text-info",
  violet: "bg-violet-soft text-violet",
  orange: "bg-orange-soft text-orange",
  teal: "bg-teal-soft text-[#12a594]",
  yellow: "bg-yellow-soft text-warn",
};

const TINTS: AvatarTint[] = ["green", "blue", "violet", "orange", "teal", "yellow"];

/** Stable tint for a name when the record has no `avatarTint`. */
export function tintFor(name: string): AvatarTint {
  let hash = 0;
  for (let i = 0; i < name.length; i += 1) hash = (hash * 31 + name.charCodeAt(i)) >>> 0;
  return TINTS[hash % TINTS.length];
}

export interface AvatarProps extends HTMLAttributes<HTMLSpanElement> {
  /** Full name: used for initials, alt text and the fallback tint. */
  name: string;
  /** Optional photo URL. Falls back to initials if it fails to load. */
  src?: string | null;
  /** Pass `employee.avatarTint`. */
  tint?: AvatarTint;
  /** xs 24 (table rows) · sm 32 · md 40 · lg 48 · xl 64 · 2xl 96 (profile card) */
  size?: AvatarSize;
  /** true = green dot, false = gray dot, undefined = no dot. */
  online?: boolean;
}

export const Avatar = forwardRef<HTMLSpanElement, AvatarProps>(function Avatar(
  { name, src, tint, size = "md", online, className, ...props },
  ref,
) {
  const [failed, setFailed] = useState(false);
  const showImage = Boolean(src) && !failed;
  return (
    <span ref={ref} className={cn("relative inline-flex shrink-0", className)} {...props}>
      <span
        className={cn(
          "grid place-items-center overflow-hidden rounded-full font-bold uppercase leading-none tracking-wide",
          SIZE[size],
          TINT[tint ?? tintFor(name)],
        )}
        role="img"
        aria-label={name}
      >
        {showImage ? (
          <img src={src ?? undefined} alt="" className="size-full object-cover" onError={() => setFailed(true)} draggable={false} />
        ) : (
          <span aria-hidden>{initials(name)}</span>
        )}
      </span>
      {online !== undefined ? (
        <span
          className={cn("absolute bottom-0 right-0 rounded-full border-surface", DOT[size], online ? "bg-brand" : "bg-line-strong")}
          aria-label={online ? t("components.avatar.online") : t("components.avatar.offline")}
        />
      ) : null}
    </span>
  );
});

export interface AvatarStackPerson {
  name: string;
  src?: string | null;
  tint?: AvatarTint;
}

export interface AvatarStackProps extends HTMLAttributes<HTMLDivElement> {
  people: readonly AvatarStackPerson[];
  /** Avatars shown before the "+N" chip. Default 3. */
  max?: number;
  size?: AvatarSize;
}

export function AvatarStack({ people, max = 3, size = "sm", className, ...props }: AvatarStackProps) {
  const shown = people.slice(0, max);
  const rest = people.length - shown.length;
  return (
    <div className={cn("flex items-center", className)} {...props}>
      {shown.map((person, index) => (
        <Avatar
          key={`${person.name}-${index}`}
          name={person.name}
          src={person.src}
          tint={person.tint}
          size={size}
          className={cn("rounded-full ring-2 ring-surface", index > 0 && "-ml-2")}
        />
      ))}
      {rest > 0 ? (
        <span className={cn("-ml-2 grid place-items-center rounded-full bg-subtle font-bold text-ink-2 ring-2 ring-surface", SIZE[size])}>
          +{rest}
        </span>
      ) : null}
    </div>
  );
}
