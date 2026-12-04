/* The HR pages inside the monitor (#hr?page=/employees): the company's HR service (hr/) framed here, signed in as this
   account through a one-minute link (services/hr.py → the HR service's /api/auth/sso). The HR service hides its own
   menu when framed: its sections are in this menu (Nav: HR_SECTIONS). */
import { useEffect, useState } from "react";
import { LoadingPanel } from "../bits";
import { useMonitor, type ViewProps } from "../context";

export interface HrSection { to: string; icon: "grid" | "people" | "clock" | "coin" | "adduser" | "check" | "doc" | "insights" | "setup"; label: Record<"uz" | "en", string> }

/** The HR service's sections (hr/frontend/src/app/nav.ts), as this menu lists them. */
export const HR_SECTIONS: HrSection[] = [
  { to: "/", icon: "grid", label: { uz: "HR bosh sahifa", en: "HR home" } },
  { to: "/employees", icon: "people", label: { uz: "Xodimlar", en: "Employees" } },
  { to: "/attendance/smena", icon: "clock", label: { uz: "Davomat", en: "Attendance" } },
  { to: "/time-off/requests", icon: "clock", label: { uz: "Taʼtillar", en: "Time off" } },
  { to: "/payroll/employee", icon: "coin", label: { uz: "Ish haqi", en: "Payroll" } },
  { to: "/recruitment/jobs", icon: "adduser", label: { uz: "Ishga qabul", en: "Hiring" } },
  { to: "/checklist/todos", icon: "check", label: { uz: "Vazifalar", en: "Tasks" } },
  { to: "/documents", icon: "doc", label: { uz: "Hujjatlar", en: "Documents" } },
  { to: "/reports", icon: "insights", label: { uz: "Hisobotlar", en: "Reports" } },
  { to: "/settings", icon: "setup", label: { uz: "HR sozlamalari", en: "HR settings" } },
];

const said = {
  uz: { off: "HR xizmati hali ulanmagan (HR_URL va HR_SSO_KEY sozlanmagan).", failed: "HR sahifasini ochib boʻlmadi.", retry: "Qayta urinish" },
  en: { off: "The HR service is not connected yet (HR_URL and HR_SSO_KEY are not set).", failed: "Could not open the HR page.", retry: "Try again" },
};

export function HrView({ active, visit }: ViewProps) {
  const { server, lang, route } = useMonitor();
  const to = route.view === "hr" && route.filters.page.startsWith("/") ? route.filters.page : "/";
  const [src, setSrc] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [again, setAgain] = useState(0);
  const w = said[lang === "uz" ? "uz" : "en"];
  useEffect(() => {
    if (!active) return;
    let live = true;
    setError("");
    server.get<{ url: string }>(`/api/hr-link?${new URLSearchParams({ to })}`, lang).then(
      (found) => { if (live) setSrc(found.url); },
      (err: unknown) => { if (live) setError(err instanceof Error && /not_connected|503/.test(err.message) ? w.off : w.failed); },
    );
    return () => { live = false; };
  }, [active, visit, to, server, lang, again, w.off, w.failed]);
  if (error) {
    return (
      <div className="tm-page" id="hr-page">
        <div className="tm-card tm-error"><p>{error}</p>
          <button type="button" className="btn" onClick={() => setAgain((n) => n + 1)}>{w.retry}</button></div>
      </div>
    );
  }
  if (!src) return <div className="tm-page" id="hr-page"><LoadingPanel /></div>;
  return (
    <div className="hr-frame-wrap" id="hr-page">
      <iframe key={src} className="hr-frame" src={src} title="HR" referrerPolicy="same-origin" />
    </div>
  );
}
