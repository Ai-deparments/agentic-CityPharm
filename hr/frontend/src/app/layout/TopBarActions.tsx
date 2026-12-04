// Right-hand cluster of the top bar: messages link, notification popover, account menu.
import { Suspense, lazy, useEffect, useState, type ComponentType } from "react";
import { Link, useLocation, useNavigate } from "react-router";
import { AnimatePresence, motion } from "motion/react";
import { Bell, ChevronDown, LogOut, Mail, Settings, UserRound } from "lucide-react";
import { DropdownMenu, Popover } from "radix-ui";
import { type AvatarTint } from "@/data/people";
import { currentEmployeeId, employeeById } from "@/lib/directory";
import { cn } from "@/lib/cn";
import { useT } from "@/i18n";
import { initials } from "@/lib/format";
import { useSession } from "@/lib/session";
import { isPathUnder } from "../nav";
import { FeatureErrorBoundary } from "../routes/feature-boundary";
import { focusRing, menuItem, menuSurface, popMotion, popShadow } from "./styles";

const iconButton =
  "relative flex size-11 shrink-0 items-center justify-center rounded-full text-ink transition-colors duration-150 hover:bg-subtle";

function UnreadDot() {
  return (
    <span
      aria-hidden="true"
      className="absolute right-2 top-2 size-2 rounded-full bg-danger ring-[1.5px] ring-surface"
    />
  );
}

export function MessagesLink() {
  const t = useT();
  const { pathname } = useLocation();
  const current = isPathUnder(pathname, "/messages");
  return (
    <Link
      to="/messages"
      aria-label={t("shell.topBar.messages")}
      aria-current={current ? "page" : undefined}
      className={cn(iconButton, focusRing)}
    >
      <Mail size={22} strokeWidth={1.6} aria-hidden="true" />
      <UnreadDot />
    </Link>
  );
}

/* ----------------------------------- notifications ----------------------------------- */

type PopoverContent = ComponentType<{ onNavigate?: () => void }>;
const loadPopover = () => import("@/features/notifications/popover");

function PopoverSkeleton() {
  const t = useT();
  return (
    <div className="p-6" role="status" aria-label={t("shell.topBar.loadingNotifications")}>
      <div className="h-5 w-32 animate-pulse rounded-md bg-disabled" />
      {[0, 1, 2].map((key) => (
        <div key={key} className="mt-6 flex items-center gap-4">
          <div className="size-12 shrink-0 animate-pulse rounded-full bg-disabled" />
          <div className="flex-1">
            <div className="h-4 w-2/3 animate-pulse rounded-md bg-disabled" />
            <div className="mt-2 h-3 w-full animate-pulse rounded-md bg-disabled" />
          </div>
        </div>
      ))}
    </div>
  );
}

export function NotificationsButton() {
  const t = useT();
  const { pathname } = useLocation();
  const [open, setOpen] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [Content, setContent] = useState<PopoverContent>(() => lazy(loadPopover));

  // Any navigation (from inside the popover or elsewhere) dismisses it.
  useEffect(() => setOpen(false), [pathname]);

  return (
    <Popover.Root open={open} onOpenChange={setOpen}>
      <Popover.Trigger asChild>
        <button
          type="button"
          aria-label={t("shell.topBar.notifications")}
          className={cn(iconButton, focusRing)}
        >
          <Bell size={22} strokeWidth={1.6} aria-hidden="true" />
          <UnreadDot />
        </button>
      </Popover.Trigger>
      <AnimatePresence>
        {open && (
          <Popover.Portal forceMount>
            <Popover.Content asChild forceMount side="bottom" align="end" alignOffset={4} sideOffset={6} collisionPadding={16}>
              <motion.div
                {...popMotion}
                aria-label={t("shell.topBar.notificationsPanel")}
                className={cn(
                  "z-50 max-h-[calc(100dvh-96px)] w-[400px] max-w-[calc(100vw-32px)] overflow-y-auto rounded-2xl bg-surface outline-none",
                  popShadow,
                )}
              >
                <FeatureErrorBoundary
                  name={t("shell.search.page.notifications")}
                  size="compact"
                  resetKey={String(attempt)}
                  onRetry={() => {
                    setContent(() => lazy(loadPopover));
                    setAttempt((value) => value + 1);
                  }}
                >
                  <Suspense fallback={<PopoverSkeleton />}>
                    <Content onNavigate={() => setOpen(false)} />
                  </Suspense>
                </FeatureErrorBoundary>
              </motion.div>
            </Popover.Content>
          </Popover.Portal>
        )}
      </AnimatePresence>
    </Popover.Root>
  );
}

/* ----------------------------------- account menu ----------------------------------- */

const TINT_CLASS: Record<AvatarTint, string> = {
  green: "bg-brand-soft text-brand",
  blue: "bg-info-soft text-info",
  violet: "bg-violet-soft text-violet",
  orange: "bg-warn-soft text-orange",
  teal: "bg-brand-soft text-teal",
  yellow: "bg-warn-soft text-warn",
};

export function UserMenu() {
  const t = useT();
  const navigate = useNavigate();
  const user = useSession((state) => state.user);
  const signOut = useSession((state) => state.signOut);
  const [open, setOpen] = useState(false);
  if (!user) return null;
  const myId = currentEmployeeId();

  const tint = TINT_CLASS[employeeById(myId || user.id)?.avatarTint ?? "green"];
  const avatar = (size: string) => (
    <span className={cn("flex shrink-0 items-center justify-center rounded-full font-bold", size, tint)}>
      {initials(user.name)}
    </span>
  );

  return (
    <DropdownMenu.Root open={open} onOpenChange={setOpen}>
      <DropdownMenu.Trigger asChild>
        <button
          type="button"
          aria-label={t("shell.topBar.accountMenu", { name: user.name })}
          className={cn("flex h-10 shrink-0 items-center gap-1.5 rounded-full", focusRing)}
        >
          {avatar("size-8 text-xs")}
          <ChevronDown
            size={16}
            strokeWidth={1.75}
            aria-hidden="true"
            className={cn("text-ink-2 transition-transform duration-200 ease-out max-sm:hidden", open && "rotate-180")}
          />
        </button>
      </DropdownMenu.Trigger>
      <AnimatePresence>
        {open && (
          <DropdownMenu.Portal forceMount>
            <DropdownMenu.Content asChild forceMount align="end" sideOffset={10} collisionPadding={16}>
              <motion.div {...popMotion} className={cn(menuSurface, "w-[264px]")}>
                <div className="flex items-center gap-3 px-3 pb-3 pt-2">
                  {avatar("size-10 text-sm")}
                  <div className="min-w-0">
                    <p className="truncate text-sm font-bold text-ink">{user.name}</p>
                    <p className="truncate text-xs font-medium text-ink-3">{user.email}</p>
                  </div>
                </div>
                <DropdownMenu.Separator className="mx-3 mb-2 h-px bg-line" />
                <DropdownMenu.Item asChild>
                  <Link to={myId ? `/employees/${myId}` : "/employees"} className={menuItem}>
                    <UserRound size={18} strokeWidth={1.5} className="text-icon" aria-hidden="true" />
                    {t("shell.account.profile")}
                  </Link>
                </DropdownMenu.Item>
                <DropdownMenu.Item asChild>
                  <Link to="/settings" className={menuItem}>
                    <Settings size={18} strokeWidth={1.5} className="text-icon" aria-hidden="true" />
                    {t("shell.nav.settings")}
                  </Link>
                </DropdownMenu.Item>
                <DropdownMenu.Separator className="mx-3 my-2 h-px bg-line" />
                <DropdownMenu.Item
                  className={cn(menuItem, "text-danger data-[highlighted]:bg-danger-soft")}
                  onSelect={() => {
                    signOut();
                    navigate("/auth/login", { replace: true });
                  }}
                >
                  <LogOut size={18} strokeWidth={1.5} aria-hidden="true" />
                  {t("shell.account.signOut")}
                </DropdownMenu.Item>
              </motion.div>
            </DropdownMenu.Content>
          </DropdownMenu.Portal>
        )}
      </AnimatePresence>
    </DropdownMenu.Root>
  );
}
