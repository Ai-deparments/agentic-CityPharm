/* The emoji picker of the staff answer (Marketing → Messages): the button by the answer box opens it — the emoji a
   shop uses, by group, a search by words (Uzbek or English) and the ones this browser used last; a picked emoji goes
   where the cursor is and the picker stays open for the next. Esc or a click outside closes it. All built in
   (emojis.ts): nothing comes from the internet. */
import { useEffect, useRef, useState } from "react";
import { EMOJI_GROUPS, emojiName, findEmoji } from "./emojis";
import type { SellerTexts } from "./texts";

const RECENT_KEY = "agentco-seller-emoji";
const RECENT_MAX = 16;

function recent(): string[] {
  try {
    const kept: unknown = JSON.parse(localStorage.getItem(RECENT_KEY) || "[]");
    return Array.isArray(kept) ? kept.filter((x): x is string => typeof x === "string").slice(0, RECENT_MAX) : [];
  } catch {
    return [];
  }
}

function remember(emoji: string): string[] {
  const next = [emoji, ...recent().filter((x) => x !== emoji)].slice(0, RECENT_MAX);
  try {
    localStorage.setItem(RECENT_KEY, JSON.stringify(next));
  } catch {
    /* remembered for this visit only */
  }
  return next;
}

export function EmojiPicker({ s, disabled, onPick }: { s: SellerTexts; disabled?: boolean; onPick: (emoji: string) => void }) {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const [used, setUsed] = useState<string[]>(recent);
  const [group, setGroup] = useState<string>(() => (recent().length ? "recent" : EMOJI_GROUPS[0].id));
  const box = useRef<HTMLDivElement>(null);
  const search = useRef<HTMLInputElement>(null);
  const button = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return;
    search.current?.focus();
    const away = (e: MouseEvent) => {
      if (box.current && !box.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", away);
    return () => document.removeEventListener("mousedown", away);
  }, [open]);

  const pick = (emoji: string) => {
    setUsed(remember(emoji));
    onPick(emoji);
  };
  const found = q.trim() ? findEmoji(q) : null;
  const items = found ?? (group === "recent" ? used : EMOJI_GROUPS.find((g) => g.id === group)?.items.map(([e]) => e) ?? []);

  return (
    <div className="sd-emoji" ref={box} onKeyDown={(e) => {
      if (e.key === "Escape" && open) {
        e.stopPropagation();
        setOpen(false);
        button.current?.focus();
      }
    }}>
      <button ref={button} type="button" className="sd-emoji-btn" id="sd-emoji" aria-label={s.emoji} title={s.emoji}
              aria-expanded={open} aria-haspopup="dialog" disabled={disabled} onClick={() => setOpen((v) => !v)}>😊</button>
      {open && (
        <div className="sd-emoji-pop" role="dialog" aria-label={s.emoji}>
          <input ref={search} className="sd-emoji-q" type="search" placeholder={s.emojiSearch} aria-label={s.emojiSearch}
                 autoComplete="off" value={q} onChange={(e) => setQ(e.target.value)} />
          {!found && (
            <div className="sd-emoji-tabs" role="tablist">
              {used.length > 0 && (
                <button type="button" role="tab" data-group="recent" aria-selected={group === "recent"} aria-label={s.emojiRecent}
                        title={s.emojiRecent} onClick={() => setGroup("recent")}>🕘</button>
              )}
              {EMOJI_GROUPS.map((g) => (
                <button key={g.id} type="button" role="tab" data-group={g.id} aria-selected={group === g.id}
                        aria-label={s.emojiGroups[g.id]} title={s.emojiGroups[g.id]} onClick={() => setGroup(g.id)}>{g.icon}</button>
              ))}
            </div>
          )}
          <div className="sd-emoji-grid">
            {items.length ? items.map((e) => (
              <button key={e} type="button" data-emoji={e} aria-label={emojiName(e)} title={emojiName(e)} onClick={() => pick(e)}>{e}</button>
            )) : <div className="sd-emoji-none">{s.emojiNone}</div>}
          </div>
        </div>
      )}
    </div>
  );
}
