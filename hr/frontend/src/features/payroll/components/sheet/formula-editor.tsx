// The formula field of "Ustunlar" (owner 20.11: "как в Google Sheets"): columns, functions and numbers in their own
// colours while typing, suggestions for columns and functions as you type, mistakes shown at once (an unknown column in
// red with a hint), and example formulas inserted in one click. The server's parser stays the judge (never eval);
// this only mirrors its token rules: numbers, names, + - * / ( ) , ; < > = <= >= <> !=.
import { useMemo, useRef, useState } from "react";
import { cn } from "@/lib/cn";
import { useT } from "@/i18n";

export const FUNCTIONS = [
  { name: "ROUND", uz: "yaxlitlash: ROUND(son; 0)", ru: "округление: ROUND(число; 0)" },
  { name: "IF", uz: "shart: IF(kelmagan>2; 0; 500000)", ru: "условие: IF(kelmagan>2; 0; 500000)" },
  { name: "MIN", uz: "eng kichigi: MIN(a; b)", ru: "наименьшее: MIN(a; b)" },
  { name: "MAX", uz: "eng kattasi: MAX(a; b)", ru: "наибольшее: MAX(a; b)" },
  { name: "SUM", uz: "yigʻindi: SUM(a; b; c)", ru: "сумма: SUM(a; b; c)" },
  { name: "ABS", uz: "musbat qiymat: ABS(son)", ru: "модуль: ABS(число)" },
] as const;
const FN = new Set<string>(FUNCTIONS.map((f) => f.name));

export interface FormulaColumn {
  key: string;
  label: string;
}

type Tok = { kind: "num" | "col" | "fn" | "bad" | "op" | "paren" | "space" | "junk"; text: string; at: number };

const TOKEN = /(\s+)|(\d+(?:[.,]\d+)?)|([A-Za-z_][A-Za-z0-9_]*)|(<=|>=|<>|!=|[-+*/,<>=;])|([()])/y;

export function tokenize(text: string, known: Set<string>): Tok[] {
  const out: Tok[] = [];
  let i = 0;
  while (i < text.length) {
    TOKEN.lastIndex = i;
    const m = TOKEN.exec(text);
    if (!m) {
      out.push({ kind: "junk", text: text[i], at: i });
      i += 1;
      continue;
    }
    const [all, space, num, name, op, paren] = m;
    const kind: Tok["kind"] = space
      ? "space"
      : num
        ? "num"
        : name
          ? FN.has(name.toUpperCase())
            ? "fn"
            : known.has(name.toLowerCase())
              ? "col"
              : "bad"
          : op
            ? "op"
            : paren
              ? "paren"
              : "junk";
    out.push({ kind, text: all, at: i });
    i += all.length;
  }
  return out;
}

/** The first mistake a person can fix while typing, in their words; null when it looks right. */
export function localError(text: string, known: Set<string>, t: ReturnType<typeof useT>): string | null {
  const body = text.trim().replace(/^=/, "");
  if (!body.trim()) return t("payrollSheet.fx.empty");
  const toks = tokenize(body, known);
  const junk = toks.find((x) => x.kind === "junk");
  if (junk) return t("payrollSheet.fx.junk", { ch: junk.text });
  const bad = toks.find((x) => x.kind === "bad");
  if (bad) {
    const near = [...known].find((k) => k.startsWith(bad.text.toLowerCase().slice(0, 3)));
    return near ? t("payrollSheet.fx.unknownNear", { name: bad.text, near }) : t("payrollSheet.fx.unknown", { name: bad.text });
  }
  let depth = 0;
  for (const x of toks) {
    if (x.text === "(") depth += 1;
    if (x.text === ")") depth -= 1;
    if (depth < 0) return t("payrollSheet.fx.parenClose");
  }
  if (depth > 0) return t("payrollSheet.fx.parenOpen");
  const solid = toks.filter((x) => x.kind !== "space");
  const last = solid[solid.length - 1];
  if (last && (last.kind === "op" || last.kind === "fn")) return t("payrollSheet.fx.unfinished");
  return null;
}

const COLOR: Record<Tok["kind"], string> = {
  col: "text-brand font-semibold",
  fn: "text-violet font-semibold",
  num: "text-orange",
  op: "text-ink-2",
  paren: "text-ink-2 font-semibold",
  bad: "text-danger underline decoration-wavy decoration-danger underline-offset-4",
  junk: "text-danger",
  space: "",
};

export function FormulaEditor({
  value,
  onChange,
  columns,
  invalid,
  locale,
  id,
}: {
  value: string;
  onChange: (v: string) => void;
  columns: FormulaColumn[];
  invalid?: boolean;
  locale: string;
  id?: string;
}) {
  const t = useT();
  const input = useRef<HTMLInputElement>(null);
  const [caret, setCaret] = useState(0);
  const [scroll, setScroll] = useState(0);
  const [pick, setPick] = useState(0);
  const [closed, setClosed] = useState(false);
  const known = useMemo(() => new Set(columns.map((c) => c.key)), [columns]);
  const toks = useMemo(() => tokenize(value, known), [value, known]);

  // the word being typed right before the caret
  const before = value.slice(0, caret);
  const word = /[A-Za-z_][A-Za-z0-9_]*$/.exec(before)?.[0] ?? "";
  const startOfWord = caret - word.length;
  const empty = /(^=?\s*$)|[-+*/(,;<>=]\s*$/.test(before) && !word;
  const suggestions = useMemo(() => {
    if (closed) return [];
    const w = word.toLowerCase();
    if (!w && !empty) return [];
    const cols = columns
      .filter((c) => !w || c.key.startsWith(w) || c.label.toLowerCase().includes(w))
      .map((c) => ({ insert: c.key, title: c.key, note: c.label, kind: "col" as const }));
    const fns = w
      ? FUNCTIONS.filter((f) => f.name.toLowerCase().startsWith(w)).map((f) => ({ insert: `${f.name}(`, title: `${f.name}( )`, note: locale === "ru" ? f.ru : f.uz, kind: "fn" as const }))
      : [];
    const all = [...fns, ...cols];
    return all.length === 1 && all[0].insert.toLowerCase() === w ? [] : all.slice(0, 8);
  }, [closed, word, empty, columns, locale]);

  const insert = (text: string) => {
    const next = value.slice(0, startOfWord) + text + value.slice(caret);
    const at = startOfWord + text.length;
    onChange(next);
    setClosed(false);
    setPick(0);
    requestAnimationFrame(() => {
      input.current?.focus();
      input.current?.setSelectionRange(at, at);
      setCaret(at);
    });
  };
  const sync = () => {
    const el = input.current;
    if (!el) return;
    setCaret(el.selectionStart ?? el.value.length);
    setScroll(el.scrollLeft);
  };

  return (
    <div className="relative">
      <div
        className={cn(
          "relative h-12 overflow-hidden rounded-control border bg-surface font-mono text-[15px] focus-within:shadow-focus",
          invalid ? "border-danger" : "border-line focus-within:border-brand",
        )}
      >
        <div aria-hidden className="pointer-events-none absolute inset-0 flex items-center whitespace-pre px-4" style={{ transform: `translateX(${-scroll}px)` }}>
          {toks.map((x) => (
            <span key={x.at} className={COLOR[x.kind]}>
              {x.text}
            </span>
          ))}
        </div>
        <input
          ref={input}
          id={id}
          value={value}
          spellCheck={false}
          autoComplete="off"
          aria-invalid={invalid || undefined}
          className="relative h-full w-full bg-transparent px-4 text-transparent caret-ink outline-none selection:bg-brand/20"
          onChange={(e) => {
            onChange(e.target.value);
            setClosed(false);
            setPick(0);
            setCaret(e.target.selectionStart ?? e.target.value.length);
            setScroll(e.target.scrollLeft);
          }}
          onKeyUp={sync}
          onClick={sync}
          onScroll={sync}
          onBlur={() => setTimeout(() => setClosed(true), 150)}
          onFocus={() => setClosed(false)}
          onKeyDown={(e) => {
            if (!suggestions.length) return;
            if (e.key === "ArrowDown") {
              e.preventDefault();
              setPick((p) => (p + 1) % suggestions.length);
            } else if (e.key === "ArrowUp") {
              e.preventDefault();
              setPick((p) => (p - 1 + suggestions.length) % suggestions.length);
            } else if (e.key === "Enter" || e.key === "Tab") {
              e.preventDefault();
              insert(suggestions[pick].insert);
            } else if (e.key === "Escape") {
              e.preventDefault();
              e.stopPropagation();
              setClosed(true);
            }
          }}
        />
      </div>
      {suggestions.length ? (
        <ul role="listbox" className="absolute left-0 right-0 top-[52px] z-20 max-h-[240px] overflow-y-auto rounded-control border border-line bg-surface py-1 shadow-lg">
          {suggestions.map((s, i) => (
            <li key={s.insert} role="option" aria-selected={i === pick}>
              <button
                type="button"
                onMouseDown={(e) => {
                  e.preventDefault();
                  insert(s.insert);
                }}
                onMouseEnter={() => setPick(i)}
                className={cn("flex w-full items-baseline justify-between gap-3 px-4 py-2 text-left", i === pick && "bg-subtle")}
              >
                <span className={cn("font-mono text-sm", s.kind === "fn" ? "font-semibold text-violet" : "font-semibold text-brand")}>{s.title}</span>
                <span className="truncate text-xs text-ink-3">{s.note}</span>
              </button>
            </li>
          ))}
          <li className="border-t border-line px-4 pt-1.5 pb-1 text-[11px] text-ink-3">{t("payrollSheet.fx.keys")}</li>
        </ul>
      ) : null}
    </div>
  );
}
