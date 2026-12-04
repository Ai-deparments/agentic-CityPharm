// «Katta shrift» (ux-0412): one switch that makes every text and button of the cabinet a quarter bigger, kept in this
// browser. In the top bar from 640 px up; on a phone it is a full row of the menu, so the top bar keeps its room.
import { ALargeSmall } from "lucide-react";
import { cn } from "@/lib/cn";
import { useT } from "@/i18n";
import { useShellUi } from "../ui-store";
import { focusRing } from "./styles";

export function TextSizeButton({ wide = false, className }: { wide?: boolean; className?: string }) {
  const t = useT();
  const large = useShellUi((state) => state.textSize === "large");
  const setTextSize = useShellUi((state) => state.setTextSize);
  return (
    <button
      type="button"
      aria-pressed={large}
      onClick={() => setTextSize(large ? "normal" : "large")}
      title={t("shell.topBar.bigText.hint")}
      className={cn(
        "flex shrink-0 items-center gap-2 rounded-xl border px-3 text-base font-semibold transition-colors duration-150",
        wide ? "h-12 w-full justify-center" : "h-11",
        large ? "border-primary bg-primary text-primary-fg" : "border-line-strong bg-surface text-ink hover:bg-subtle",
        focusRing,
        className,
      )}
    >
      <ALargeSmall size={22} strokeWidth={1.75} aria-hidden="true" />
      {t("shell.topBar.bigText")}
    </button>
  );
}
