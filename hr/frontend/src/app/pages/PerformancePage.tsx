// "/performance" — the reference lists Performance in the sidebar but contains no Performance screens.
// Rather than invent a module, this page says so plainly and points to the data that does exist.
import { Link } from "react-router";
import { ArrowRight, ChartNoAxesCombined, TrendingUp, Users } from "lucide-react";
import { cn } from "@/lib/cn";
import { useT, type MessageKey } from "@/i18n";
import { focusRing } from "../layout/styles";

const RELATED: readonly { to: string; icon: typeof Users; title: MessageKey; text: MessageKey }[] = [
  { to: "/reports", icon: ChartNoAxesCombined, title: "shell.topLinks.reports", text: "shell.performance.reportsText" },
  { to: "/employees", icon: Users, title: "shell.nav.employees.manage", text: "shell.performance.employeesText" },
];

export function PerformancePage() {
  const t = useT();
  return (
    <div className="p-8">
      <h1 className="text-2xl font-bold text-ink">{t("shell.performance.title")}</h1>
      <p className="mt-2 text-sm text-ink-2">{t("shell.performance.subtitle")}</p>

      <section className="mt-8 rounded-2xl bg-surface px-8 py-14 text-center shadow-[0_6px_16px_-10px_rgba(18,24,40,0.08)]">
        <span className="mx-auto flex size-16 items-center justify-center rounded-full border border-line text-brand">
          <TrendingUp size={28} strokeWidth={1.5} aria-hidden="true" />
        </span>
        <span className="mt-6 inline-flex h-6 items-center rounded-md bg-warn-soft px-2.5 text-[10px] font-bold uppercase tracking-[0.08em] text-warn">
          {t("shell.performance.noDesign")}
        </span>
        <h2 className="mt-4 text-xl font-semibold text-ink">{t("shell.performance.notDesignedTitle")}</h2>
        <p className="mx-auto mt-3 max-w-[520px] text-sm leading-relaxed text-ink-2">
          {t("shell.performance.notDesignedText")}
        </p>
      </section>

      <h2 className="mt-8 text-base font-semibold text-ink">{t("shell.performance.available")}</h2>
      <div className="mt-4 grid grid-cols-1 gap-6 md:grid-cols-2">
        {RELATED.map(({ to, icon: Icon, title, text }) => (
          <Link
            key={to}
            to={to}
            className={cn(
              "group flex items-center gap-5 rounded-2xl bg-surface p-6 shadow-[0_6px_16px_-10px_rgba(18,24,40,0.08)] transition-shadow duration-150 hover:shadow-[0_12px_28px_-14px_rgba(18,24,40,0.18)]",
              focusRing,
            )}
          >
            <span className="flex size-12 shrink-0 items-center justify-center rounded-full border border-line text-brand">
              <Icon size={20} strokeWidth={1.5} aria-hidden="true" />
            </span>
            <span className="min-w-0 flex-1">
              <span className="block text-base font-semibold text-ink">{t(title)}</span>
              <span className="mt-1 block text-sm text-ink-2">{t(text)}</span>
            </span>
            <ArrowRight
              size={20}
              strokeWidth={1.5}
              aria-hidden="true"
              className="shrink-0 text-ink-3 transition-transform duration-150 group-hover:translate-x-1 group-hover:text-ink"
            />
          </Link>
        ))}
      </div>
    </div>
  );
}
