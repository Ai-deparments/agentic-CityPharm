// Authentication for the HR pages (auth agent; docs/integration/SECURITY_PLAN.md §1). The HR bundle has no sign-in,
// sign-up, password-reset or OTP screen of its own: the platform's /login is the only door. Every /auth/* address
// (kept so old links and the shell's redirects still resolve) lands on this gate, which asks the session who is
// signed in and either returns to the HR page that was wanted or opens /login?next=/hr/….
import { useEffect, type ReactNode } from "react";
import { Navigate, useLocation } from "react-router";
import { StandaloneSkeleton } from "@/app/routes/feature-boundary";
import { Button } from "@/components/ui";
import { goToLogin, safePath, useSession } from "@/lib/session";

/** Where the person was heading, kept across the trip to /login (a path of this site only; never a credential). */
const WANTED_KEY = "hr.auth.wanted";

function insideHr(path: unknown): string | null {
  const safe = typeof path === "string" ? safePath(path) : null;
  return safe && !safe.startsWith("/auth") ? safe : null;
}

function remembered(): string | null {
  try {
    return insideHr(sessionStorage.getItem(WANTED_KEY));
  } catch {
    return null;
  }
}

function remember(path: string | null) {
  try {
    if (path) sessionStorage.setItem(WANTED_KEY, path);
    else sessionStorage.removeItem(WANTED_KEY);
  } catch {
    /* storage unavailable: the person lands on the HR home page instead */
  }
}

export default function AuthFeature() {
  const location = useLocation();
  const status = useSession((state) => state.status);
  const load = useSession((state) => state.load);
  const signOut = useSession((state) => state.signOut);
  const from = insideHr((location.state as { from?: unknown } | null)?.from);
  const wanted = from ?? remembered();

  useEffect(() => {
    if (from) remember(from);
  }, [from]);

  useEffect(() => {
    if (status === "anonymous") goToLogin(wanted);
    if (status === "ready") remember(null);
  }, [status, wanted]);

  if (status === "ready") return <Navigate to={wanted ?? "/"} replace />;
  if (status === "forbidden") {
    return (
      <Notice title="HR boʻlimiga ruxsat yoʻq" text="Bu hisobga HR sahifalarini ochish huquqi berilmagan. Kompaniya egasidan HR rolini soʻrang.">
        <Button asChild variant="secondary">
          <a href="/">Bosh sahifaga</a>
        </Button>
        <Button onClick={signOut}>Boshqa hisob bilan kirish</Button>
      </Notice>
    );
  }
  if (status === "error") {
    return (
      <Notice title="Server bilan bogʻlanib boʻlmadi" text="Hisobingizni tekshirib boʻlmadi. Birozdan soʻng qayta urinib koʻring.">
        <Button onClick={() => void load()}>Qayta urinish</Button>
      </Notice>
    );
  }
  return <StandaloneSkeleton />;
}

function Notice({ title, text, children }: { title: string; text: string; children: ReactNode }) {
  return (
    <main className="flex min-h-dvh items-center justify-center bg-app p-8">
      <div className="w-full max-w-md rounded-2xl bg-surface p-8" role="alert">
        <h1 className="text-xl font-semibold text-ink">{title}</h1>
        <p className="mt-3 text-sm font-medium text-ink-2">{text}</p>
        <div className="mt-8 flex flex-wrap gap-3">{children}</div>
      </div>
    </main>
  );
}
