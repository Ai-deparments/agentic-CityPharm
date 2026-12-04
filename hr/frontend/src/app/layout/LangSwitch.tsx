// The language switch at the bottom of the sidebar: only the languages the company offers (its brand: src/lib/brand.ts);
// hidden when it offers one. The choice is kept in this browser
// (i18n LOCALE_KEY, shared with the sign-in page); the page reloads so every label is read again in the new language.
import { cn } from "@/lib/cn";
import { offeredLocales, useLocaleStore, useT, type Locale } from "@/i18n";
import { useBrand } from "@/lib/brand";
import { focusRing } from "./styles";

/** Each language in its own name, as people look for it. */
const ALL_OPTIONS: readonly { value: Locale; label: string; short: string }[] = [
  { value: "uz", label: "Oʻzbekcha", short: "UZ" },
  { value: "ru", label: "Русский", short: "RU" },
  { value: "en", label: "English", short: "EN" },
];

/** The switch's options: the company's languages that have a dictionary here, in the company's order. */
function useOptions() {
  const brand = useBrand();
  const offered = offeredLocales(brand);
  return offered.map((value) => ALL_OPTIONS.find((o) => o.value === value)).filter((o): o is (typeof ALL_OPTIONS)[number] => Boolean(o));
}

function choose(locale: Locale) {
  if (useLocaleStore.getState().locale === locale) return;
  useLocaleStore.getState().setLocale(locale);
  window.location.reload();
}

export function LangSwitch({ className }: { className?: string }) {
  const t = useT();
  const locale = useLocaleStore((state) => state.locale);
  const OPTIONS = useOptions();
  if (OPTIONS.length < 2) return null;
  return (
    <div role="radiogroup" aria-label={t("shell.lang.label")} className={cn("flex h-12 w-full rounded-full bg-subtle p-1", className)}>
      {OPTIONS.map(({ value, label }) => {
        const selected = locale === value;
        return (
          <button
            key={value}
            type="button"
            role="radio"
            aria-checked={selected}
            lang={value}
            onClick={() => choose(value)}
            className={cn(
              "flex h-10 flex-1 items-center justify-center rounded-full text-sm font-bold transition-colors duration-150",
              selected ? "bg-surface text-ink shadow-[0_1px_2px_rgba(18,24,40,0.08)]" : "text-ink-2 hover:text-ink",
              focusRing,
            )}
          >
            {label}
          </button>
        );
      })}
    </div>
  );
}
