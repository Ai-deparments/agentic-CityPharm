// A settings page under /settings/* (ux-0412): a «back to all settings» head naming its card of the Settings map, the
// card's other pages on the left (when it has more than one), the page itself on the right. The map is /settings.
import { Outlet, useLocation } from "react-router";
import { useT } from "@/i18n";
import { Page, PageHeader, SectionNav, SplitLayout } from "@/components/shared";
import { mayOpen } from "@/app/nav";
import { useCan } from "@/app/use-nav";
import { settingsCardFor } from "../data/map";

export function SettingsLayout() {
  const t = useT();
  const can = useCan();
  const { pathname } = useLocation();
  const card = settingsCardFor(pathname);
  const links = (card?.links ?? []).filter((link) => mayOpen(link.to, can));
  const current = links.find((link) => pathname === link.to || pathname.startsWith(`${link.to}/`));

  return (
    <Page>
      <PageHeader
        backTo={card ? `/settings#${card.id}` : "/settings"}
        title={card?.title ?? t("settings.page.title")}
        subtitle={card?.hint ?? t("settings.map.subtitle")}
      />
      {links.length > 1 ? (
        <SplitLayout
          aside={
            <SectionNav
              aria-label={card?.title}
              items={links.map((link) => ({ value: link.to, label: link.label, to: link.to }))}
              value={current?.to ?? ""}
            />
          }
        >
          <Outlet />
        </SplitLayout>
      ) : (
        <div className="flex w-full max-w-5xl flex-col gap-6">
          <Outlet />
        </div>
      )}
    </Page>
  );
}
