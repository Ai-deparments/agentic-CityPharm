// "Soʻrovlar": the person's own attendance corrections (with HR's answer). Leave has its own tab (LeaveView, 03.12).
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { FilePenLine, Inbox } from "lucide-react";
import { api, keys } from "@/api/client";
import type { Correction } from "@/api/types";
import { Button, Card, EmptyState, ErrorState, SkeletonCards } from "@/components/ui";
import { CorrectionPill, SectionTitle } from "@/components/bits";
import { t } from "@/i18n";
import { formatDate } from "@/lib/format";
import { CorrectionSheet } from "./CorrectionSheet";

export function askedTimes(c: Correction): string {
  const parts = [c.clockIn && `${t("corr.clockIn").toLowerCase()} ${c.clockIn}`, c.clockOut && `${t("corr.clockOut").toLowerCase()} ${c.clockOut}`].filter(Boolean);
  return parts.length ? parts.join(", ") : "—";
}

export function RequestsView({ today }: { today: string }) {
  const query = useQuery({ queryKey: keys.requests, queryFn: api.requests });
  const [open, setOpen] = useState(false);

  return (
    <>
      <Button onClick={() => setOpen(true)}><FilePenLine size={18} aria-hidden />{t("corr.new")}</Button>
      {query.isError && <ErrorState onRetry={() => void query.refetch()} />}
      {query.isPending && <div className="mt-4"><SkeletonCards count={2} /></div>}
      {query.data && (
        <>
          <SectionTitle>{t("req.corrections")}</SectionTitle>
          {query.data.corrections.length === 0 ? (
            <EmptyState icon={<Inbox size={28} aria-hidden />} text={t("req.noCorrections")} />
          ) : (
            <div className="flex flex-col gap-2.5">
              {query.data.corrections.map((c) => (
                <Card key={c.id} className="animate-item">
                  <div className="flex items-center gap-2">
                    <p className="flex-1 text-[15px] font-bold">{formatDate(c.date)}</p>
                    <CorrectionPill status={c.status} />
                  </div>
                  <p className="mt-1 text-[13px] font-semibold text-ink-2">{t(`corr.kind.${c.kind}`)} · {t("corr.asked", { times: askedTimes(c) })}</p>
                  <p className="mt-2">{c.reason}</p>
                  {c.decisionNote && <p className="mt-2 rounded-control bg-subtle px-3 py-2 text-[13px] text-ink-2">{t("corr.hrNote", { note: c.decisionNote })}</p>}
                </Card>
              ))}
            </div>
          )}
        </>
      )}
      {open && <CorrectionSheet date={today} maxDate={today} onClose={() => setOpen(false)} />}
    </>
  );
}
