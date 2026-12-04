// The HR pages' session (auth agent; docs/integration/SECURITY_PLAN.md §1). There is no sign-in here: the platform's
// /login is the only door and its HttpOnly session cookie the only credential. This store only mirrors what
// GET /api/hr/me answers (the account, its HR employee record, its scope, its permissions) so the pages can greet the
// person and hide what they may not do. Hiding is convenience: the server decides every request.
// Nothing is kept in localStorage; a reload asks the server again.
import { create } from "zustand";
import { HttpError, me as fetchMe, type HrMe } from "@/lib/http";

export interface SessionUser {
  /** The HR employee's id as the pages know it (legacy id, else the numeric id); `user-<n>` for an account without one. */
  id: string;
  name: string;
  email: string;
  /** The first web role's key (hr_admin, hr_specialist, hr_manager, hr_employee, owner…). */
  role: string;
  /** Always true: a company is set up on the platform, not by an HR wizard. Kept for the shell's check. */
  onboarded: boolean;
}

/** loading: asking the server · ready: signed in with HR access · anonymous: signed out (the browser is on its way to
 *  /login) · forbidden: signed in, without `hr.pages` · error: the server could not be asked. */
export type SessionStatus = "loading" | "ready" | "anonymous" | "forbidden" | "error";

interface SessionState {
  user: SessionUser | null;
  status: SessionStatus;
  /** The server's full answer: roles, permissions, scope, the linked employee. Null until `ready`. */
  me: HrMe | null;
  /** Whether the signed-in account holds this permission (false while loading). */
  can: (permission: string) => boolean;
  /** Asks the server who is signed in; calls made while one is running share it. */
  load: () => Promise<SessionUser | null>;
  /** In-memory patch of what the pages show (e.g. a changed name); never a way to gain access. */
  update: (patch: Partial<SessionUser>) => void;
  /** Ends the platform session (POST /api/auth/logout), then opens the platform's sign-in page. */
  signOut: () => void;
}

const HR_BASE = "/hr";

/** A path inside this site, as the platform's own `next` check reads it: one leading slash, no backslash or space. */
export function safePath(path: string | null | undefined): string | null {
  return path && /^\/(?![/\\])[^\s\\]*$/.test(path) ? path : null;
}

/** The platform's sign-in page, returning to an HR page afterwards. `to` is a router path (without /hr). */
export function loginUrl(to: string | null | undefined = null): string {
  const inside = safePath(to);
  const back = inside && !inside.startsWith("/auth") ? `${HR_BASE}${inside === "/" ? "" : inside}` : HR_BASE;
  return `/login?next=${encodeURIComponent(back)}`;
}

/** Leaves the HR pages for the platform's sign-in page. */
export function goToLogin(to: string | null | undefined = null): void {
  window.location.assign(loginUrl(to));
}

type MeAnswer = HrMe & { user: HrMe["user"] & { email?: string | null } };

function toUser(answer: MeAnswer): SessionUser {
  const { user, employee } = answer;
  const fullName = employee ? `${employee.firstName} ${employee.lastName}`.trim() : "";
  return {
    id: employee ? (employee.legacyId ?? String(employee.id)) : `user-${user.id}`,
    name: fullName || user.displayName || user.username,
    email: user.email ?? "",
    role: user.roles[0] ?? "",
    onboarded: true,
  };
}

let pending: Promise<SessionUser | null> | null = null;

/** The platform's sign-out: its CSRF value comes with /api/auth/me, the change is a JSON POST (as lib/http does). */
async function platformLogout(): Promise<void> {
  const who = await fetch("/api/auth/me", { credentials: "same-origin", headers: { accept: "application/json" } });
  if (who.status === 401) return; // already signed out
  const { csrf = "" } = (await who.json().catch(() => ({}))) as { csrf?: string };
  const response = await fetch("/api/auth/logout", {
    method: "POST",
    credentials: "same-origin",
    headers: { "content-type": "application/json", accept: "application/json", "X-CSRF-Token": csrf },
    body: "{}",
  });
  if (!response.ok && response.status !== 401) throw new HttpError(response.status, "auth.logout", "Chiqish amalga oshmadi");
}

export const useSession = create<SessionState>((set, get) => ({
  user: null,
  status: "loading",
  me: null,
  can: (permission) => get().me?.can(permission) ?? false,
  load: () => {
    if (pending) return pending;
    set({ status: "loading" });
    pending = fetchMe()
      .then((answer) => {
        const user = toUser(answer as MeAnswer);
        set({ user, me: answer, status: "ready" });
        return user;
      })
      .catch((error: unknown) => {
        // 401: lib/http has already sent the browser to /login?next=<this page>.
        const status = error instanceof HttpError ? error.status : 0;
        set({ user: null, me: null, status: status === 401 ? "anonymous" : status === 403 ? "forbidden" : "error" });
        return null;
      })
      .finally(() => {
        pending = null;
      });
    return pending;
  },
  update: (patch) => {
    const current = get().user;
    if (current) set({ user: { ...current, ...patch } });
  },
  signOut: () => {
    // The pages go blank at once (`loading` keeps the gate from bouncing back in); the cookie ends on the server.
    set({ user: null, me: null, status: "loading" });
    platformLogout().then(
      () => {
        set({ status: "anonymous" });
        goToLogin();
      },
      () => void get().load(), // the session is still alive: show it again rather than pretend it ended
    );
  },
}));

// Asked once as the pages start, so the shell has its answer as early as possible.
void useSession.getState().load();
