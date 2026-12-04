// The shell's menus as the signed-in account may use them: tabs whose page needs a permission the account lacks are
// left out, and a section with no tab left is left out (nav.ts → PAGE_PERMISSIONS). Convenience only — the server
// refuses the request either way.
import { useMemo } from "react";
import { useSession } from "@/lib/session";
import { BOTTOM_NAV, MAIN_NAV, SEARCH_PAGES, mayOpen, type NavSection } from "./nav";

export function useCan(): (permission: string) => boolean {
  const me = useSession((state) => state.me);
  return useMemo(() => (permission: string) => me?.can(permission) ?? false, [me]);
}

export function useNav() {
  const can = useCan();
  return useMemo(() => {
    const open = (to: string) => mayOpen(to, can);
    const allowed = (sections: readonly NavSection[]) =>
      sections.flatMap((section): NavSection[] => {
        const tabs = section.tabs.filter((tab) => open(tab.to));
        if (tabs.length === 0) return [];
        const settings = section.settings && open(section.settings) ? section.settings : undefined;
        return [{ ...section, tabs, settings }];
      });
    return { main: allowed(MAIN_NAV), bottom: allowed(BOTTOM_NAV), searchPages: SEARCH_PAGES.filter((page) => open(page.to)) };
  }, [can]);
}
