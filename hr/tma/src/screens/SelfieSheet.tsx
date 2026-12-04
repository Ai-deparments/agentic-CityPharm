// The selfie before «Keldim» / «Ketdim» (owner 21.11): the system camera opens from a real tap on a <label> (iOS opens
// a file input only from the person's own tap — never from Telegram's MainButton callback), the picture is made small
// here (lib/photo.ts) and shown; the mark is sent only with it.
import { useId, useState, type ChangeEvent } from "react";
import { Camera, CircleAlert, RotateCcw } from "lucide-react";
import { BottomSheet } from "@/components/BottomSheet";
import { Button } from "@/components/ui";
import { t } from "@/i18n";
import { cn } from "@/lib/cn";
import { compressPhoto, takenRecently } from "@/lib/photo";
import { tg } from "@/lib/telegram";

export interface SelfieSheetProps {
  kind: "in" | "out";
  sending: boolean;
  onSend: (photo: string) => void;
  onClose: () => void;
}

function CameraLabel({ id, secondary, children }: { id: string; secondary?: boolean; children: React.ReactNode }) {
  return (
    <label
      htmlFor={id}
      className={cn(
        "press relative flex h-12 w-full cursor-pointer items-center justify-center gap-2 rounded-control px-4 text-[15px] font-semibold",
        secondary ? "border border-line bg-surface text-ink" : "bg-primary text-primary-fg",
      )}
    >
      {children}
    </label>
  );
}

export function SelfieSheet({ kind, sending, onSend, onClose }: SelfieSheetProps) {
  const id = useId();
  const [preview, setPreview] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const picked = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = "";                       // the same picture again still fires change
    if (!file) return;
    setError(null);
    if (!takenRecently(file)) {
      setError(t("photo.old"));
      tg.haptic("error");
      return;
    }
    setBusy(true);
    try {
      setPreview(await compressPhoto(file));
    } catch {
      setError(t("photo.failed"));
      tg.haptic("error");
    } finally {
      setBusy(false);
    }
  };

  return (
    <BottomSheet title={t(kind === "in" ? "photo.titleIn" : "photo.titleOut")} onClose={onClose}>
      <input id={id} type="file" accept="image/*" capture="user" className="sr-only" onChange={(e) => void picked(e)} tabIndex={-1} />
      {preview ? (
        <img src={preview} alt={t("photo.previewAlt")} className="mx-auto aspect-[3/4] w-full max-w-[320px] rounded-card bg-neutral-soft object-cover" />
      ) : (
        <div className="flex flex-col items-center gap-3 py-4 text-center">
          <div className="grid size-16 place-items-center rounded-full bg-neutral-soft text-ink-2"><Camera size={28} aria-hidden /></div>
          <p className="max-w-[300px] text-ink-2">{t("photo.hint")}</p>
        </div>
      )}
      {error && (
        <p role="alert" className="mt-3 flex gap-2 rounded-card bg-danger-soft p-3 text-[14px] text-danger">
          <CircleAlert size={18} aria-hidden className="mt-0.5 shrink-0" />
          <span className="text-ink">{error}</span>
        </p>
      )}
      <div className="mt-4 flex flex-col gap-2 pb-3">
        {preview ? (
          <>
            <Button pending={sending} onClick={() => onSend(preview)}>{t(kind === "in" ? "today.keldim" : "today.ketdim")}</Button>
            {!sending && <CameraLabel id={id} secondary><RotateCcw size={18} aria-hidden />{t("photo.retake")}</CameraLabel>}
          </>
        ) : (
          <CameraLabel id={id}>{busy ? t("photo.preparing") : <><Camera size={18} aria-hidden />{t("photo.take")}</>}</CameraLabel>
        )}
      </div>
    </BottomSheet>
  );
}
