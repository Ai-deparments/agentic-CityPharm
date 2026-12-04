// Styled 404 (rendered inside the shell) and the last-resort error screen for the router itself.
import { Link, isRouteErrorResponse, useRouteError } from "react-router";
import { Compass, TriangleAlert } from "lucide-react";
import { cn } from "@/lib/cn";
import { useT } from "@/i18n";
import { focusRing } from "../layout/styles";

const primaryButton =
  "inline-flex h-12 items-center rounded-xl bg-navy-900 px-6 text-sm font-semibold text-white transition-colors duration-150 hover:bg-navy-800";
const secondaryButton =
  "inline-flex h-12 items-center rounded-xl border border-line-strong px-6 text-sm font-semibold text-ink transition-colors duration-150 hover:bg-subtle";

export function NotFoundPage() {
  const t = useT();
  return (
    <div className="flex min-h-full items-start justify-center p-8 pt-16">
      <div className="w-full max-w-[520px] rounded-2xl bg-surface px-10 py-12 text-center shadow-[0_6px_16px_-10px_rgba(18,24,40,0.08)]">
        <span className="mx-auto flex size-16 items-center justify-center rounded-full border border-line text-brand">
          <Compass size={28} strokeWidth={1.5} aria-hidden="true" />
        </span>
        <p className="mt-6 text-[32px] font-bold leading-none text-ink">404</p>
        <h1 className="mt-3 text-xl font-semibold text-ink">{t("shell.notFound.title")}</h1>
        <p className="mx-auto mt-3 max-w-[360px] text-sm leading-relaxed text-ink-2">
          {t("shell.notFound.description")}
        </p>
        <div className="mt-8 flex flex-wrap items-center justify-center gap-3">
          <Link to="/" className={cn(primaryButton, focusRing)}>
            {t("shell.notFound.backHome")}
          </Link>
          <Link to="/help" className={cn(secondaryButton, focusRing)}>
            {t("shell.nav.help")}
          </Link>
        </div>
      </div>
    </div>
  );
}

/** Reached only if routing itself fails; feature crashes are contained by `LazyFeature` long before this. */
export function RootErrorPage() {
  const t = useT();
  const error = useRouteError();
  const title = isRouteErrorResponse(error) ? `${error.status} ${error.statusText}` : t("common.state.error");
  const detail = import.meta.env.DEV && error instanceof Error ? error.message : null;
  return (
    <div className="flex min-h-dvh items-center justify-center bg-app p-8">
      <div className="w-full max-w-[480px] rounded-2xl bg-surface p-10 text-center shadow-[0_6px_16px_-10px_rgba(18,24,40,0.08)]" role="alert">
        <span className="mx-auto flex size-14 items-center justify-center rounded-full bg-danger-soft text-danger">
          <TriangleAlert size={24} strokeWidth={1.5} aria-hidden="true" />
        </span>
        <h1 className="mt-5 text-xl font-bold text-ink">{title}</h1>
        <p className="mt-2 text-sm leading-relaxed text-ink-2">
          {t("shell.rootError.description")}
        </p>
        {detail && (
          <p className="mt-4 max-h-24 overflow-auto rounded-xl bg-subtle px-3 py-2 text-left font-mono text-xs text-ink-2">
            {detail}
          </p>
        )}
        <div className="mt-6 flex flex-wrap items-center justify-center gap-3">
          <button type="button" onClick={() => window.location.reload()} className={cn(primaryButton, focusRing)}>
            {t("common.action.reload")}
          </button>
          <a href="/" className={cn(secondaryButton, focusRing)}>
            {t("shell.notFound.backHome")}
          </a>
        </div>
      </div>
    </div>
  );
}
