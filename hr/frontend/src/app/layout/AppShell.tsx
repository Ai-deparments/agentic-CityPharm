// The frame every in-app screen lives in: fixed sidebar + top bar, independently scrolling content. Inside the
// company's platform (its frame: lib/embedded.ts) the platform draws the menu and the logo, so neither the sidebar nor
// the top bar is drawn here: only the section's head with its tabs (SectionBar) and the page.
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { Navigate, Outlet, useLocation } from "react-router";
import { AnimatePresence, motion } from "motion/react";
import { Dialog } from "radix-ui";
import { useT } from "@/i18n";
import { useSession } from "@/lib/session";
import { useDirectoryPending } from "@/lib/directory";
import { EMBEDDED } from "@/lib/embedded";
import { EmptyState } from "@/components/shared";
import { mayOpen } from "../nav";
import { useCan } from "../use-nav";
import { StandaloneSkeleton } from "@/app/routes/feature-boundary";
import { DESKTOP_QUERY, useMediaQuery } from "../ui-store";
import { SectionBar } from "./SectionBar";
import { DrawerSidebar, Sidebar } from "./Sidebar";
import { TopBar } from "./TopBar";
import { EASE_IN, EASE_OUT } from "./styles";

/** Who is signed in comes from the server (src/lib/session.ts → /api/hr/me); every permission is checked there again. */
export function AppShell() {
  const user = useSession((state) => state.user);
  const status = useSession((state) => state.status);
  const location = useLocation();
  if (status === "loading") return <StandaloneSkeleton />;      // /api/hr/me has not answered yet
  if (!user) return <Navigate to="/auth/login" replace state={{ from: location.pathname }} />;
  if (!user.onboarded) return <Navigate to="/onboarding" replace />;
  return <DirectoryGate />;
}

/** The company's people and lists (src/lib/directory.ts) are read once before any page draws, so every
 *  `employeeById` on a page already finds the real people. A failed read still opens the pages (names stay empty). */
function DirectoryGate() {
  if (useDirectoryPending()) return <StandaloneSkeleton />;
  return <ShellLayout />;
}

function ShellLayout() {
  const t = useT();
  const { pathname } = useLocation();
  const can = useCan();
  const isDesktop = useMediaQuery(DESKTOP_QUERY);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const scrollRef = useRef<HTMLElement>(null);

  // Keyed on the top-level segment so switching tabs inside a module does not replay the transition.
  const segment = pathname.split("/")[1] ?? "";

  useLayoutEffect(() => {
    scrollRef.current?.scrollTo({ top: 0, left: 0 });
  }, [pathname]);

  useEffect(() => {
    setDrawerOpen(false);
  }, [pathname, isDesktop]);

  return (
    <div className="flex h-dvh overflow-hidden bg-app text-ink">
      <a
        href="#main-content"
        className="fixed left-4 top-4 z-[60] -translate-y-20 rounded-xl bg-navy-900 px-4 py-3 text-sm font-semibold text-white transition-transform duration-150 focus:translate-y-0"
      >
        {t("shell.skipToContent")}
      </a>

      {!EMBEDDED && isDesktop && <Sidebar />}

      {!EMBEDDED && !isDesktop && (
        <Dialog.Root open={drawerOpen} onOpenChange={setDrawerOpen}>
          <AnimatePresence>
            {drawerOpen && (
              <Dialog.Portal forceMount>
                <Dialog.Overlay asChild forceMount>
                  <motion.div
                    className="fixed inset-0 z-40 bg-black/50"
                    initial={{ opacity: 0 }}
                    animate={{ opacity: 1, transition: { duration: 0.24, ease: EASE_OUT } }}
                    exit={{ opacity: 0, transition: { duration: 0.2, ease: EASE_IN } }}
                  />
                </Dialog.Overlay>
                <Dialog.Content asChild forceMount aria-describedby={undefined}>
                  <motion.div
                    className="fixed inset-y-0 left-0 z-50 outline-none"
                    initial={{ x: "-100%" }}
                    animate={{ x: 0, transition: { duration: 0.28, ease: EASE_OUT } }}
                    exit={{ x: "-100%", transition: { duration: 0.22, ease: EASE_IN } }}
                  >
                    <Dialog.Title className="sr-only">{t("shell.sidebar.navigation")}</Dialog.Title>
                    <DrawerSidebar onNavigate={() => setDrawerOpen(false)} />
                  </motion.div>
                </Dialog.Content>
              </Dialog.Portal>
            )}
          </AnimatePresence>
        </Dialog.Root>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        {!EMBEDDED && <TopBar onOpenMenu={isDesktop ? undefined : () => setDrawerOpen(true)} />}
        <main
          id="main-content"
          ref={scrollRef}
          tabIndex={-1}
          className="relative min-h-0 flex-1 overflow-y-auto overflow-x-hidden bg-app outline-none"
        >
          <motion.div
            key={segment}
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.22, ease: EASE_OUT }}
            className="min-h-full"
          >
            <SectionBar />
            {mayOpen(pathname, can) ? (
              <Outlet />
            ) : (
              <EmptyState size="lg" title={t("shell.noAccess.title")} description={t("shell.noAccess.description")} />
            )}
          </motion.div>
        </main>
      </div>
    </div>
  );
}
