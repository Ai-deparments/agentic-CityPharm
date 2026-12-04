// «Sozlamalar» as a map (ux-0412): one card per thing a person sets up, each with one line of what it covers and a
// large button per page, wherever that page lives. Cards whose pages the account may not open are left out. A
// section's «Bu boʻlim sozlamalari» lands here on its card (/settings#<card>), scrolled to and marked.
import { useEffect, useRef, useState } from "react";
import { Link, useLocation } from "react-router";
import { ChevronRight } from "lucide-react";
import { useT } from "@/i18n";
import { cn } from "@/lib/cn";
import { Page, PageHeader } from "@/components/shared";
import { mayOpen } from "@/app/nav";
import { useCan } from "@/app/use-nav";
import { SETTINGS_MAP, type SettingsCard } from "../data/map";

function MapCard({ card, marked }: { card: SettingsCard; marked: boolean }) {
  const Icon = card.icon;
  const headingId = `settings-card-${card.id}`;
  return (
    <section
      id={card.id}
      aria-labelledby={headingId}
      className={cn(
        "flex min-w-0 scroll-mt-6 flex-col rounded-card border bg-surface p-5 shadow-card transition-[border-color] duration-300 sm:p-6",
        marked ? "border-brand" : "border-transparent",
      )}
    >
      <div className="flex items-start gap-4">
        <span aria-hidden className="grid size-12 shrink-0 place-items-center rounded-xl bg-brand-soft text-brand">
          <Icon size={24} strokeWidth={1.75} />
        </span>
        <div className="min-w-0">
          <h2 id={headingId} tabIndex={-1} className="text-xl font-bold leading-tight text-ink outline-none">{card.title}</h2>
          <p className="mt-1 text-base leading-snug text-ink-2">{card.hint}</p>
        </div>
      </div>
      <ul className="mt-5 flex flex-col gap-2">
        {card.links.map((link) => (
          <li key={link.to}>
            <Link
              to={link.to}
              className="group flex min-h-14 items-center gap-3 rounded-xl border border-line bg-surface px-4 py-2.5 transition-colors duration-150 hover:border-line-strong hover:bg-subtle focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand"
            >
              <span className="min-w-0 flex-1">
                <span className="block text-base font-semibold leading-tight text-ink">{link.label}</span>
                <span className="mt-0.5 block text-sm leading-snug text-ink-3">{link.hint}</span>
              </span>
              <ChevronRight className="size-5 shrink-0 text-ink-2 transition-transform duration-150 group-hover:translate-x-0.5" aria-hidden />
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function SettingsMapPage() {
  const t = useT();
  const can = useCan();
  const { hash } = useLocation();
  const [marked, setMarked] = useState<string | null>(null);
  const done = useRef<string | null>(null);

  const cards = SETTINGS_MAP.map((card) => ({ ...card, links: card.links.filter((link) => mayOpen(link.to, can)) })).filter(
    (card) => card.links.length > 0,
  );

  // Came from a section's «Bu boʻlim sozlamalari»: bring its card into view, move the focus to it, mark it a moment.
  useEffect(() => {
    const id = hash.replace(/^#/, "");
    if (!id || done.current === hash) return;
    done.current = hash;
    const card = document.getElementById(id);
    if (!card) return;
    card.scrollIntoView({ block: "start" });
    document.getElementById(`settings-card-${id}`)?.focus({ preventScroll: true });
    setMarked(id);
    const timer = window.setTimeout(() => setMarked(null), 2400);
    return () => window.clearTimeout(timer);
  }, [hash]);

  return (
    <Page>
      <PageHeader title={t("settings.page.title")} subtitle={t("settings.map.subtitle")} />
      <div className="grid grid-cols-1 items-start gap-4 sm:gap-6 xl:grid-cols-2">
        {cards.map((card) => (
          <MapCard key={card.id} card={card} marked={marked === card.id} />
        ))}
      </div>
    </Page>
  );
}
