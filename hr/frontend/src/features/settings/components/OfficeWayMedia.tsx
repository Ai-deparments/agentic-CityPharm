// An office's way for a candidate invited to an interview here (2026-11-27): a picture and a video, uploaded at once
// and sent to the candidate by the recruiter (hrapp/apps/hr/recruitment/yollash/taklif.py).
import { useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { useT } from "@/i18n";
import { Button } from "@/components/ui";
import { post, upload } from "@/lib/http";
import { settingsKeys } from "../api/queries";

type Kind = "image" | "video";
interface Answer {
  hasImage?: boolean;
  hasVideo?: boolean;
}

export function OfficeWayMedia({ officeId, hasImage, hasVideo }: { officeId: string; hasImage: boolean; hasVideo: boolean }) {
  const t = useT();
  const client = useQueryClient();
  const [has, setHas] = useState<Record<Kind, boolean>>({ image: hasImage, video: hasVideo });
  const [busy, setBusy] = useState<Kind | null>(null);
  const [version, setVersion] = useState(0);

  const done = (answer: Answer) => {
    setHas({ image: !!answer.hasImage, video: !!answer.hasVideo });
    setVersion((v) => v + 1);
    void client.invalidateQueries({ queryKey: settingsKeys.offices() });
  };

  const send = async (kind: Kind, file: File) => {
    setBusy(kind);
    try {
      done(await upload<Answer>(`offices/${officeId}/media/${kind}/upload`, file));
      toast.success(t("settings.offices.way.saved"));
    } catch {
      toast.error(t("settings.offices.way.failed"));
    } finally {
      setBusy(null);
    }
  };

  const remove = async (kind: Kind) => {
    setBusy(kind);
    try {
      done(await post<Answer>(`offices/${officeId}/media/${kind}/remove`, {}));
    } catch {
      toast.error(t("settings.offices.way.failed"));
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="flex flex-col gap-4">
      <MediaRow kind="image" label={t("settings.offices.way.image")} accept="image/jpeg,image/png" has={has.image} busy={busy === "image"}
        href={`/api/hr/offices/${officeId}/media/image?v=${version}`} onPick={send} onRemove={remove} />
      <MediaRow kind="video" label={t("settings.offices.way.video")} accept="video/mp4" has={has.video} busy={busy === "video"}
        href={`/api/hr/offices/${officeId}/media/video?v=${version}`} onPick={send} onRemove={remove} />
    </div>
  );
}

function MediaRow({ kind, label, accept, has, busy, href, onPick, onRemove }: {
  kind: Kind; label: string; accept: string; has: boolean; busy: boolean; href: string;
  onPick: (kind: Kind, file: File) => void; onRemove: (kind: Kind) => void;
}) {
  const t = useT();
  const input = useRef<HTMLInputElement>(null);
  return (
    <div className="flex flex-col gap-2 rounded-md border border-line p-3">
      <span className="text-sm font-semibold text-ink">{label}</span>
      {has ? (
        kind === "image" ? (
          <img src={href} alt="" className="max-h-48 w-full rounded-md object-contain bg-subtle" />
        ) : (
          <video src={href} controls preload="metadata" className="max-h-56 w-full rounded-md bg-subtle" />
        )
      ) : null}
      <div className="flex flex-wrap items-center gap-2">
        {has ? (
          <a href={href} target="_blank" rel="noreferrer" className="text-sm font-semibold text-brand">{t("settings.offices.way.view")}</a>
        ) : (
          <span className="text-sm font-medium text-ink-3">{t("settings.offices.way.none")}</span>
        )}
        <span className="flex-1" />
        <input ref={input} type="file" accept={accept} className="hidden" onChange={(e) => {
          const file = e.target.files?.[0];
          e.target.value = "";
          if (file) onPick(kind, file);
        }} />
        <Button type="button" variant="secondary" size="sm" loading={busy} onClick={() => input.current?.click()}>
          {has ? t("settings.offices.way.replace") : t("settings.offices.way.upload")}
        </Button>
        {has ? (
          <Button type="button" variant="secondary" size="sm" disabled={busy} onClick={() => onRemove(kind)}>
            {t("settings.offices.way.remove")}
          </Button>
        ) : null}
      </div>
    </div>
  );
}
