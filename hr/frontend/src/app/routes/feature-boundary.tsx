// Lazy feature mounting with containment: a crash or a failed import inside one feature renders an
// error card in place (with retry) and never takes down the shell or the other modules.
import {
  Component,
  Suspense,
  lazy,
  useState,
  type ComponentType,
  type ErrorInfo,
  type LazyExoticComponent,
  type ReactNode,
} from "react";
import { useLocation } from "react-router";
import { RotateCw, TriangleAlert } from "lucide-react";
import { cn } from "@/lib/cn";
import { t } from "@/i18n";
import { focusRing } from "../layout/styles";

export type FeatureLoader = () => Promise<{ default: ComponentType }>;

/* ----------------------------------- skeletons ----------------------------------- */

function Bone({ className }: { className?: string }) {
  return <div className={cn("animate-pulse rounded-lg bg-disabled motion-reduce:animate-none", className)} />;
}

/** Light placeholder in the shape of a typical page: title, subtitle, a row of cards and a table card. */
export function PageSkeleton() {
  return (
    <div className="p-8" role="status" aria-label={t("shell.loading.page")}>
      <Bone className="h-7 w-48" />
      <Bone className="mt-3 h-4 w-64" />
      <div className="mt-8 grid grid-cols-1 gap-6 md:grid-cols-3">
        {[0, 1, 2].map((key) => (
          <div key={key} className="rounded-2xl bg-surface p-6">
            <Bone className="size-12 rounded-full" />
            <Bone className="mt-5 h-5 w-2/3" />
            <Bone className="mt-3 h-4 w-1/2" />
          </div>
        ))}
      </div>
      <div className="mt-6 rounded-2xl bg-surface p-6">
        <Bone className="h-5 w-40" />
        {[0, 1, 2, 3, 4].map((key) => (
          <Bone key={key} className="mt-4 h-10 w-full" />
        ))}
      </div>
    </div>
  );
}

/** Neutral full-viewport placeholder for pages rendered outside the shell (auth, onboarding, checkout). */
export function StandaloneSkeleton() {
  return (
    <div className="flex min-h-dvh items-center justify-center bg-app p-8" role="status" aria-label={t("shell.loading.page")}>
      <div className="w-full max-w-md rounded-2xl bg-surface p-8">
        <Bone className="h-7 w-40" />
        <Bone className="mt-3 h-4 w-56" />
        <Bone className="mt-8 h-12 w-full rounded-xl" />
        <Bone className="mt-4 h-12 w-full rounded-xl" />
        <Bone className="mt-6 h-14 w-full rounded-xl" />
      </div>
    </div>
  );
}

/* ----------------------------------- error card ----------------------------------- */

interface ErrorCardProps {
  name: string;
  error: unknown;
  onRetry: () => void;
  /** "page" centres the card in the content area; "compact" fits inside a popover. */
  size?: "page" | "compact";
}

export function FeatureErrorCard({ name, error, onRetry, size = "page" }: ErrorCardProps) {
  const compact = size === "compact";
  // The raw message helps while developing; production users only get the plain explanation (no stack, ever).
  const detail = import.meta.env.DEV && error instanceof Error ? error.message : null;
  return (
    <div className={compact ? "p-2" : "flex min-h-full items-start justify-center p-8 pt-16"} role="alert">
      <div className={cn("w-full rounded-2xl bg-surface text-center", compact ? "p-4" : "max-w-[480px] p-10")}>
        <span className="mx-auto flex size-14 items-center justify-center rounded-full bg-danger-soft text-danger">
          <TriangleAlert size={24} strokeWidth={1.5} aria-hidden="true" />
        </span>
        <h2 className={cn("mt-5 font-bold text-ink", compact ? "text-base" : "text-xl")}>
          {t("shell.featureError.title", { name })}
        </h2>
        <p className="mt-2 text-sm leading-relaxed text-ink-2">
          {t("shell.featureError.description")}
        </p>
        {detail && (
          <p className="mt-4 max-h-24 overflow-auto rounded-xl bg-subtle px-3 py-2 text-left font-mono text-xs text-ink-2">
            {detail}
          </p>
        )}
        <div className="mt-6 flex flex-wrap items-center justify-center gap-3">
          <button
            type="button"
            onClick={onRetry}
            className={cn(
              "flex h-12 items-center gap-2 rounded-xl bg-navy-900 px-5 text-sm font-semibold text-white transition-colors duration-150 hover:bg-navy-800",
              focusRing,
            )}
          >
            <RotateCw size={16} strokeWidth={1.75} aria-hidden="true" />
            {t("common.action.tryAgain")}
          </button>
          {!compact && (
            <button
              type="button"
              onClick={() => window.location.reload()}
              className={cn(
                "flex h-12 items-center rounded-xl border border-line-strong px-5 text-sm font-semibold text-ink transition-colors duration-150 hover:bg-subtle",
                focusRing,
              )}
            >
              {t("common.action.reload")}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

/* ----------------------------------- boundary ----------------------------------- */

interface BoundaryProps {
  name: string;
  /** Changing this value clears a previous error (used to recover when the user navigates on). */
  resetKey: string;
  onRetry: () => void;
  size?: "page" | "compact";
  children: ReactNode;
}

interface BoundaryState {
  error: unknown;
  hasError: boolean;
}

export class FeatureErrorBoundary extends Component<BoundaryProps, BoundaryState> {
  state: BoundaryState = { error: null, hasError: false };

  static getDerivedStateFromError(error: unknown): BoundaryState {
    return { error, hasError: true };
  }

  componentDidCatch(error: unknown, info: ErrorInfo) {
    console.error(`[shell] "${this.props.name}" crashed`, error, info.componentStack);
  }

  componentDidUpdate(previous: BoundaryProps) {
    if (this.state.hasError && previous.resetKey !== this.props.resetKey) this.reset();
  }

  reset = () => this.setState({ error: null, hasError: false });

  render() {
    if (!this.state.hasError) return this.props.children;
    return (
      <FeatureErrorCard
        name={this.props.name}
        error={this.state.error}
        size={this.props.size}
        onRetry={() => {
          this.props.onRetry();
          this.reset();
        }}
      />
    );
  }
}

/* ----------------------------------- lazy mount ----------------------------------- */

// One lazy component per feature, kept across route changes so a module that is already loaded
// renders synchronously (no skeleton flash). "Try again" drops the entry to re-run the import.
const lazyCache = new Map<string, LazyExoticComponent<ComponentType>>();

function lazyFor(name: string, load: FeatureLoader) {
  const cached = lazyCache.get(name);
  if (cached) return cached;
  const created = lazy(load);
  lazyCache.set(name, created);
  return created;
}

interface LazyFeatureProps {
  /** Human name shown in the error card; also the cache key, so it must be unique per feature. */
  name: string;
  load: FeatureLoader;
  fallback?: ReactNode;
  size?: "page" | "compact";
  /** Extra value that clears an error when it changes; defaults to the current pathname. */
  resetKey?: string;
}

export function LazyFeature({ name, load, fallback, size, resetKey }: LazyFeatureProps) {
  const { pathname } = useLocation();
  const [attempt, setAttempt] = useState(0);
  const Feature = lazyFor(name, load);
  return (
    <FeatureErrorBoundary
      name={name}
      size={size}
      resetKey={`${resetKey ?? pathname}#${attempt}`}
      onRetry={() => {
        lazyCache.delete(name);
        setAttempt((value) => value + 1);
      }}
    >
      <Suspense fallback={fallback ?? <PageSkeleton />}>
        <Feature />
      </Suspense>
    </FeatureErrorBoundary>
  );
}
