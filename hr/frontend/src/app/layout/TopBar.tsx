// Top bar (ux-0412): the menu button with its word on a phone, search, «Katta shrift» (bigger text, kept in this
// browser), a plain «Yordam» button, messages, notifications and the account. The section links that used to sit here
// are rows of the sidebar now, so nothing folds into a «Sahifalar» menu at any width.
import { Link, useLocation } from "react-router";
import { CircleHelp, Menu } from "lucide-react";
import { cn } from "@/lib/cn";
import { useT } from "@/i18n";
import { isPathUnder } from "../nav";
import { SearchBox } from "./SearchBox";
import { TextSizeButton } from "./TextSizeButton";
import { MessagesLink, NotificationsButton, UserMenu } from "./TopBarActions";
import { focusRing } from "./styles";

const button =
  "flex h-11 shrink-0 items-center gap-2 rounded-xl border px-3 text-base font-semibold transition-colors duration-150";


function HelpButton() {
  const t = useT();
  const { pathname } = useLocation();
  const current = isPathUnder(pathname, "/help");
  return (
    <Link
      to="/help"
      aria-current={current ? "page" : undefined}
      className={cn(
        button,
        "max-sm:hidden",
        current ? "border-primary bg-primary text-primary-fg" : "border-line-strong bg-surface text-ink hover:bg-subtle",
        focusRing,
      )}
    >
      <CircleHelp size={22} strokeWidth={1.75} aria-hidden="true" />
      {t("shell.nav.help")}
    </Link>
  );
}

interface TopBarProps {
  /** Present under 1024 px, where the sidebar is an off-canvas panel. */
  onOpenMenu?: () => void;
}

export function TopBar({ onOpenMenu }: TopBarProps) {
  const t = useT();
  return (
    <header className="relative z-20 flex h-20 shrink-0 items-center gap-2 border-b border-line bg-surface px-3 sm:gap-3 sm:px-8">
      {onOpenMenu && (
        <button
          type="button"
          onClick={onOpenMenu}
          className={cn(
            "-ml-1 flex h-11 shrink-0 items-center gap-1.5 rounded-xl px-2 text-base font-semibold text-ink transition-colors duration-150 hover:bg-subtle",
            focusRing,
          )}
        >
          <Menu size={24} strokeWidth={1.75} aria-hidden="true" />
          {t("shell.topBar.menu")}
        </button>
      )}

      <SearchBox className="min-w-0 flex-1 basis-40 max-sm:flex-none max-sm:basis-auto xl:w-[316px] xl:flex-none xl:basis-auto" />

      <div className="ml-auto flex shrink-0 items-center gap-1.5 sm:gap-3">
        {/* on a phone it is a full row in the menu instead, where its word fits */}
        <TextSizeButton className="max-sm:hidden" />
        <HelpButton />
        <MessagesLink />
        <NotificationsButton />
        <span className="w-0.5 sm:w-1" aria-hidden="true" />
        <UserMenu />
      </div>
    </header>
  );
}
