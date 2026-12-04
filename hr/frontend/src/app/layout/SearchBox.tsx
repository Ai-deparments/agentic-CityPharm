// Global search: ⌘F / Ctrl+F focuses the field (on a phone, under 640 px, only a search button: tapping it lays the
// field over the top bar; the ⌘F hint is not shown there); results are the pages of a static index (app/nav.ts) and the people
// the server finds for the query (within this account's scope); Enter or click navigates.
import { useEffect, useId, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { useNavigate } from "react-router";
import { AnimatePresence, motion } from "motion/react";
import { CornerDownLeft, FileText, Search } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { get } from "@/lib/http";
import { cn } from "@/lib/cn";
import { useT } from "@/i18n";
import { initials } from "@/lib/format";
import { SEARCH_PAGES, mayOpen } from "../nav";
import { useSession } from "@/lib/session";
import { focusRing, popMotion, popShadow } from "./styles";

interface SearchResult {
  id: string;
  kind: "page" | "person";
  label: string;
  hint: string;
  to: string;
}

const MAX_PER_GROUP = 5;
const SUGGESTED = ["/employees", "/time-off/requests", "/attendance/smena", "/recruitment/jobs", "/reports"];

function pageResult(page: (typeof SEARCH_PAGES)[number]): SearchResult {
  return { id: `page:${page.to}`, kind: "page", label: page.label, hint: page.section, to: page.to };
}

/** Pages matching the query (people come from the server: `usePeopleResults`). */
function buildResults(rawQuery: string): SearchResult[] {
  const query = rawQuery.trim().toLowerCase();
  const me = useSession.getState().me;                       // pages this account may not open are not offered
  const PAGES = SEARCH_PAGES.filter((page) => mayOpen(page.to, (permission) => me?.can(permission) ?? false));
  if (!query) {
    return PAGES.filter((page) => SUGGESTED.includes(page.to)).map(pageResult);
  }
  const startsFirst = (a: string, b: string) =>
    Number(b.toLowerCase().startsWith(query)) - Number(a.toLowerCase().startsWith(query));

  const pages = PAGES.filter((page) => `${page.label} ${page.section}`.toLowerCase().includes(query))
    .slice()
    .sort((a, b) => startsFirst(a.label, b.label))
    .slice(0, MAX_PER_GROUP)
    .map(pageResult);

  return pages;
}

interface PersonHit { id: number; name: string; jobTitle: string; department: string }

/** People matching the query, searched by the server (GET /api/hr/employees?query=…, within this account's scope). */
function usePeopleResults(rawQuery: string): SearchResult[] {
  const query = rawQuery.trim();
  const [debounced, setDebounced] = useState(query);
  useEffect(() => {
    const timer = window.setTimeout(() => setDebounced(query), 200);
    return () => window.clearTimeout(timer);
  }, [query]);
  const found = useQuery({
    queryKey: ["hr", "search", "people", debounced],
    queryFn: () => get<{ items: PersonHit[] }>("employees", { query: debounced, pageSize: MAX_PER_GROUP }),
    enabled: debounced.length > 0,
    staleTime: 30_000,
  });
  if (!query || !found.data) return [];
  return found.data.items.map(
    (person): SearchResult => ({
      id: `person:${person.id}`,
      kind: "person",
      label: person.name,
      hint: [person.jobTitle, person.department].filter(Boolean).join(" · "),
      to: `/employees/${person.id}`,
    }),
  );
}

const isMac = typeof navigator !== "undefined" && /Mac|iPhone|iPad/i.test(navigator.userAgent);

export function SearchBox({ className }: { className?: string }) {
  const t = useT();
  const navigate = useNavigate();
  const rootRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const listId = useId();
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false); // under 640 px: the field is shown only after the button
  const [activeIndex, setActiveIndex] = useState(0);

  const pages = useMemo(() => buildResults(query), [query]);
  const people = usePeopleResults(query);
  const results = useMemo(() => [...pages, ...people], [pages, people]);
  const hasQuery = query.trim().length > 0;

  useEffect(() => {
    const onKeyDown = (event: globalThis.KeyboardEvent) => {
      const combo = (event.metaKey || event.ctrlKey) && !event.altKey && !event.shiftKey;
      if (combo && event.key.toLowerCase() === "f") {
        event.preventDefault();
        inputRef.current?.focus();
        inputRef.current?.select();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: PointerEvent) => {
      if (event.target instanceof Node && !rootRef.current?.contains(event.target)) setOpen(false);
    };
    document.addEventListener("pointerdown", onPointerDown);
    return () => document.removeEventListener("pointerdown", onPointerDown);
  }, [open]);

  // The field is display:none on a phone until the button is tapped: focus it once it is shown.
  useEffect(() => {
    if (mobileOpen) inputRef.current?.focus();
  }, [mobileOpen]);

  const go = (result: SearchResult) => {
    setOpen(false);
    setMobileOpen(false);
    setQuery("");
    setActiveIndex(0);
    inputRef.current?.blur();
    navigate(result.to);
  };

  const onInputKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      if (!open) {
        setOpen(true);
        return;
      }
      if (results.length === 0) return;
      const step = event.key === "ArrowDown" ? 1 : -1;
      setActiveIndex((index) => (index + step + results.length) % results.length);
    } else if (event.key === "Enter") {
      const result = results[activeIndex];
      if (open && result) {
        event.preventDefault();
        go(result);
      }
    } else if (event.key === "Escape") {
      if (open) {
        event.preventDefault();
        setOpen(false);
      } else {
        setMobileOpen(false);
        inputRef.current?.blur();
      }
    }
  };

  const optionId = (index: number) => `${listId}-option-${index}`;
  // "«query» bo'yicha … topilmadi." — the query is rendered bold, so the message is split around its placeholder.
  const [noMatchBefore = "", noMatchAfter = ""] = t("shell.search.noMatch", { query: "\u0000" }).split("\u0000");

  return (
    <div
      ref={rootRef}
      className={cn("relative max-sm:static", className)}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) {
          setOpen(false);
          setMobileOpen(false);
        }
      }}
    >
      <button
        type="button"
        aria-label={t("shell.search.label")}
        onClick={() => {
          setMobileOpen(true);
          setOpen(true);
        }}
        className={cn(
          "flex size-10 items-center justify-center rounded-full text-ink transition-colors duration-150 hover:bg-subtle sm:hidden",
          focusRing,
          mobileOpen && "invisible",
        )}
      >
        <Search size={22} strokeWidth={1.5} aria-hidden="true" />
      </button>
      <label
        className={cn(
          "flex h-12 w-full cursor-text items-center rounded-xl bg-subtle pl-3.5 pr-2 transition-shadow duration-150 focus-within:ring-1 focus-within:ring-brand/50",
          mobileOpen ? "max-sm:absolute max-sm:inset-x-4 max-sm:top-1/2 max-sm:z-30 max-sm:w-auto max-sm:-translate-y-1/2" : "max-sm:hidden",
        )}
      >
        <Search size={22} strokeWidth={1.5} className="shrink-0 text-ink" aria-hidden="true" />
        <input
          ref={inputRef}
          type="text"
          role="combobox"
          aria-label={t("shell.search.label")}
          aria-expanded={open}
          aria-controls={listId}
          aria-autocomplete="list"
          aria-activedescendant={open && results[activeIndex] ? optionId(activeIndex) : undefined}
          autoComplete="off"
          spellCheck={false}
          placeholder={t("shell.search.placeholder")}
          value={query}
          onChange={(event) => {
            setQuery(event.target.value);
            setActiveIndex(0);
            setOpen(true);
          }}
          onFocus={() => setOpen(true)}
          onKeyDown={onInputKeyDown}
          className="ml-[9px] h-full min-w-0 flex-1 bg-transparent text-sm font-medium text-ink outline-none placeholder:font-normal placeholder:text-ink-3"
        />
        <kbd className="ml-2 flex h-8 max-sm:hidden min-w-[50px] shrink-0 items-center justify-center gap-1.5 rounded-lg bg-surface px-2.5 font-sans text-sm font-bold text-ink">
          <span className={isMac ? "text-base leading-none" : undefined}>{isMac ? "⌘" : "Ctrl"}</span>
          <span>F</span>
        </kbd>
      </label>

      <AnimatePresence>
        {open && (
          <motion.div
            {...popMotion}
            className={cn(
              "absolute left-0 top-[calc(100%+8px)] z-50 max-sm:left-4 w-[400px] max-w-[calc(100vw-32px)] rounded-2xl bg-surface p-2",
              popShadow,
            )}
          >
            <p className="px-3 pb-1.5 pt-2 text-xs font-semibold text-ink-3">
              {hasQuery ? t("shell.search.results") : t("shell.search.jumpTo")}
            </p>
            <ul id={listId} role="listbox" aria-label={t("shell.search.resultsList")}>
              {results.map((result, index) => (
                <li
                  key={result.id}
                  id={optionId(index)}
                  role="option"
                  aria-selected={index === activeIndex}
                  onMouseDown={(event) => event.preventDefault()}
                  onMouseEnter={() => setActiveIndex(index)}
                  onClick={() => go(result)}
                  className={cn(
                    "flex h-14 cursor-pointer items-center gap-3 rounded-xl px-3 transition-colors duration-100",
                    index === activeIndex && "bg-subtle",
                  )}
                >
                  {result.kind === "person" ? (
                    <span className="flex size-9 shrink-0 items-center justify-center rounded-full bg-brand-soft text-xs font-bold text-brand">
                      {initials(result.label)}
                    </span>
                  ) : (
                    <span className="flex size-9 shrink-0 items-center justify-center rounded-full border border-line text-ink-2">
                      <FileText size={16} strokeWidth={1.5} aria-hidden="true" />
                    </span>
                  )}
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm font-semibold text-ink">{result.label}</span>
                    <span className="block truncate text-xs font-medium text-ink-3">{result.hint}</span>
                  </span>
                  {index === activeIndex && (
                    <CornerDownLeft size={16} strokeWidth={1.5} className="shrink-0 text-ink-3" aria-hidden="true" />
                  )}
                </li>
              ))}
            </ul>
            {results.length === 0 && (
              <p className="px-3 pb-4 pt-2 text-sm text-ink-2">
                {noMatchBefore}
                <span className="font-semibold text-ink">«{query.trim()}»</span>
                {noMatchAfter}
              </p>
            )}
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
