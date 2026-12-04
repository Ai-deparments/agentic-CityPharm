// Route table — implements CONTRACTS.md §4 exactly. Every feature is mounted lazily at `<base>/*`
// and renders its own relative <Routes>; the shell only decides where a feature lives.
import type { ReactNode } from "react";
import { createBrowserRouter, type RouteObject } from "react-router";
import { t } from "@/i18n";
import { AppShell } from "./layout/AppShell";
import { PerformancePage } from "./pages/PerformancePage";
import { NotFoundPage, RootErrorPage } from "./pages/StatusPages";
import { LazyFeature, StandaloneSkeleton, type FeatureLoader } from "./routes/feature-boundary";

/** Feature rendered in the shell's content area (skeleton while loading, error card on failure). */
const inShell = (name: string, load: FeatureLoader): ReactNode => <LazyFeature name={name} load={load} />;

/** Feature rendered as a full page, outside the sidebar / top bar frame. */
const standalone = (name: string, load: FeatureLoader): ReactNode => (
  <div className="min-h-dvh bg-app text-ink">
    <LazyFeature name={name} load={load} fallback={<StandaloneSkeleton />} />
  </div>
);

const shellRoutes: RouteObject[] = [
  { index: true, element: inShell(t("shell.nav.dashboard"), () => import("@/features/home")) },
  { path: "employees/*", element: inShell(t("shell.nav.employees"), () => import("@/features/employees")) },
  { path: "checklist/*", element: inShell(t("shell.nav.checklist"), () => import("@/features/checklists")) },
  { path: "time-off/*", element: inShell(t("shell.nav.timeOff"), () => import("@/features/time-off")) },
  { path: "attendance/*", element: inShell(t("shell.nav.attendance"), () => import("@/features/attendance")) },
  { path: "payroll/*", element: inShell(t("shell.nav.payroll"), () => import("@/features/payroll")) },
  { path: "payslip/*", element: inShell(t("shell.topLinks.payslip"), () => import("@/features/payslip")) },
  { path: "recruitment/*", element: inShell(t("shell.nav.recruitment"), () => import("@/features/recruitment")) },
  { path: "documents/*", element: inShell(t("shell.topLinks.documents"), () => import("@/features/documents")) },
  { path: "news/*", element: inShell(t("shell.topLinks.news"), () => import("@/features/news")) },
  { path: "reports/*", element: inShell(t("shell.topLinks.reports"), () => import("@/features/reports")) },
  { path: "settings/*", element: inShell(t("shell.nav.settings"), () => import("@/features/settings")) },
  { path: "notifications/*", element: inShell(t("shell.search.page.notifications"), () => import("@/features/notifications")) },
  { path: "messages/*", element: inShell(t("shell.search.page.messages"), () => import("@/features/messages")) },
  { path: "help/*", element: inShell(t("shell.nav.help"), () => import("@/features/help-center")) },
  { path: "materiallar/*", element: inShell(t("shell.nav.materials"), () => import("@/features/materiallar")) },
  { path: "performance", element: <PerformancePage /> },
  { path: "*", element: <NotFoundPage /> },
];

export const router = createBrowserRouter([
  {
    path: "/",
    element: <AppShell />,
    errorElement: <RootErrorPage />,
    children: shellRoutes,
  },
  // Outside the shell: full-page layouts owned by their features.
  {
    path: "/auth/*",
    element: standalone(t("shell.feature.signIn"), () => import("@/features/auth")),
    errorElement: <RootErrorPage />,
  },
  {
    path: "/onboarding/*",
    element: standalone(t("shell.feature.onboarding"), () => import("@/features/onboarding")),
    errorElement: <RootErrorPage />,
  },
  {
    path: "/billing/checkout",
    element: standalone(t("shell.feature.checkout"), () => import("@/features/settings/checkout")),
    errorElement: <RootErrorPage />,
  },
], { basename: "/hr" });
