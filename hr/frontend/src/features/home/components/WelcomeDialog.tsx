import { useState } from "react";
import { useT } from "@/i18n";
import { useBrandStore } from "@/lib/brand";
import { Button, Modal } from "@/components/ui";
import { SuccessIllustration } from "@/components/shared";

const SEEN_KEY = "hr.welcome.seen";

const readSeen = () => {
  try {
    return localStorage.getItem(SEEN_KEY) === "1";
  } catch {
    return true;
  }
};

const writeSeen = () => {
  try {
    localStorage.setItem(SEEN_KEY, "1");
  } catch {
    /* storage unavailable: the dialog simply shows again next visit */
  }
};

/** Frame 18: one-time "<app>ʼga xush kelibsiz!" modal (the company's app name from its brand; shown once the server has said it) shown on the first visit after onboarding. No close icon; "Boshlaymiz!" dismisses. */
export function WelcomeDialog() {
  const t = useT();
  const [open, setOpen] = useState(() => !readSeen());
  const ready = useBrandStore((state) => state.ready); // never greet with a placeholder name

  const dismiss = () => {
    writeSeen();
    setOpen(false);
  };

  return (
    <Modal open={open && ready} onOpenChange={(next) => (next ? setOpen(true) : dismiss())} size="md" align="center" aria-label={t("home.welcome.title")}>
      <div className="flex flex-col items-center px-2 pb-2 pt-4 text-center">
        <SuccessIllustration className="w-[220px]" />
        <h2 className="mt-6 text-2xl font-bold text-ink">{t("home.welcome.title")}</h2>
        <p className="mt-3 max-w-[380px] text-base leading-relaxed text-ink-2">{t("home.welcome.body")}</p>
        <Button fullWidth size="lg" onClick={dismiss} className="mt-8">
          {t("home.welcome.cta")}
        </Button>
      </div>
    </Modal>
  );
}
