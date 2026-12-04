// The month's journal as a side panel (owner 20.11): who closed it and when, sent to finance, the edit requests with
// finance's answer (approve / reject with a note; the server never lets the asker decide), and every change with
// before and after. Nothing here is ever deleted; rejected and unused requests stay visible.
import { useState } from "react";
import { toast } from "sonner";
import { Check } from "lucide-react";
import { Badge, Button, Drawer, Input } from "@/components/ui";
import { useT } from "@/i18n";
import { formatDateTime, formatInteger } from "@/lib/format";
import { type EditRequest, type Sheet, useDecide, useEditRequests, useSheetChanges } from "../../api/sheet-api";
import { errorText } from "../../pages/salary-sheet-page";

const TONE = { PENDING: "warn", APPROVED: "info", REJECTED: "danger", DONE: "success" } as const;

export function JournalDrawer({ sheet, open, onOpenChange, canDecide, columnLabel }: { sheet: Sheet; open: boolean; onOpenChange: (o: boolean) => void; canDecide: boolean; columnLabel: (key: string) => string }) {
  const t = useT();
  const requests = useEditRequests(sheet.month);
  const changes = useSheetChanges(sheet.month, open);
  const reqs = requests.data?.items ?? [];
  const journal = changes.data?.items ?? [];
  const what = (column: string, after: string) =>
    column === "__close__"
      ? t("payrollSheet.arch.ev.close")
      : column === "__decision__"
        ? `${t("payrollSheet.arch.ev.decision")}: ${t(`payrollSheet.req.${after as EditRequest["status"]}`)}`
        : column === "__finish__"
          ? t("payrollSheet.arch.ev.finish")
          : columnLabel(column);
  return (
    <Drawer open={open} onOpenChange={onOpenChange} size="lg" title={t("payrollSheet.journal.title", { month: sheet.label.uz })} description={t("payrollSheet.journal.desc")}>
      <div className="flex flex-col gap-6">
        {sheet.status === "CLOSED" ? (
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1 rounded-control border border-line px-4 py-3 text-sm">
            <span className="text-ink-2">{t("payrollSheet.arch.closedBy", { by: sheet.closedBy, at: sheet.closedAt ? formatDateTime(sheet.closedAt) : "" })}</span>
            <span className="inline-flex items-center gap-1 font-medium text-success">
              <Check className="size-4" aria-hidden />
              {t("payrollSheet.arch.sentToFinance")}
            </span>
          </div>
        ) : null}
        <section>
          <p className="mb-2 text-sm font-bold text-ink">{t("payrollSheet.arch.requests")}</p>
          {reqs.length === 0 ? (
            <p className="text-sm text-ink-3">{t("payrollSheet.arch.noRequests")}</p>
          ) : (
            <ul className="divide-y divide-line rounded-control border border-line">
              {reqs.map((r) => (
                <RequestItem key={r.id} r={r} canDecide={canDecide} />
              ))}
            </ul>
          )}
        </section>
        <section>
          <p className="mb-2 text-sm font-bold text-ink">{t("payrollSheet.arch.journal")}</p>
          {journal.length === 0 ? (
            <p className="text-sm text-ink-3">{t("payrollSheet.arch.noJournal")}</p>
          ) : (
            <ul className="divide-y divide-line rounded-control border border-line">
              {journal.map((c) => (
                <li key={c.id} className="flex flex-col gap-0.5 px-4 py-2.5 text-[13px]">
                  <div className="flex flex-wrap items-baseline justify-between gap-2">
                    <span className="font-semibold text-ink">
                      {c.employee ? `${c.employee} · ` : ""}
                      {what(c.column, c.after)}
                      {c.requestId ? <span className="ml-1 text-xs font-medium text-ink-3">#{c.requestId}</span> : null}
                    </span>
                    <span className="text-xs text-ink-3">{c.by} · {formatDateTime(c.at)}</span>
                  </div>
                  {!c.column.startsWith("__") ? (
                    <span className="tabular-nums text-ink-2">
                      {num(c.before)} → <span className="font-semibold text-ink">{num(c.after)}</span>
                      {c.totalBefore !== null && c.totalAfter !== null && c.totalBefore !== c.totalAfter ? (
                        <span className="text-xs text-ink-3"> · {t("payrollSheet.journal.inHand")}: {formatInteger(c.totalBefore)} → {formatInteger(c.totalAfter)}</span>
                      ) : null}
                    </span>
                  ) : null}
                  {c.note ? <span className="text-xs text-ink-3">{c.note}</span> : null}
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </Drawer>
  );
}

function num(v: string) {
  if (!v) return "—";
  const n = Number(v);
  return Number.isFinite(n) ? formatInteger(n) : v;
}

function RequestItem({ r, canDecide }: { r: EditRequest; canDecide: boolean }) {
  const t = useT();
  const decide = useDecide();
  const [note, setNote] = useState("");
  const go = (decision: "approve" | "reject") =>
    decide.mutate({ id: r.id, decision, note }, { onSuccess: () => toast.success(t("payrollSheet.arch.decided")), onError: (e) => toast.error(errorText(e, t("payrollV2.error.generic"))) });
  return (
    <li className="flex flex-col gap-2 px-4 py-3">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span className="font-semibold text-ink">#{r.id} · {r.month}</span>
        <Badge tone={TONE[r.status]} caps={false} size="sm">{t(`payrollSheet.req.${r.status}`)}</Badge>
        {r.unused ? <Badge tone="neutral" caps={false} size="sm">{t("payrollSheet.arch.unused")}</Badge> : null}
        {r.changes ? <span className="text-xs text-ink-3">{t("payrollSheet.arch.changes", { n: r.changes })}</span> : null}
      </div>
      <p className="text-sm text-ink-2">{r.reason}</p>
      <p className="text-xs text-ink-3">
        {t("payrollSheet.arch.who", { by: r.requestedBy, at: formatDateTime(r.requestedAt) })}
        {r.decidedBy ? ` → ${t("payrollSheet.arch.who", { by: r.decidedBy, at: r.decidedAt ? formatDateTime(r.decidedAt) : "" })}` : ""}
        {r.decisionNote ? ` · «${r.decisionNote}»` : ""}
      </p>
      {canDecide && r.status === "PENDING" ? (
        <div className="flex flex-wrap items-center gap-2">
          <Input size="sm" className="min-w-[200px] flex-1" placeholder={t("payrollSheet.arch.note")} value={note} onChange={(e) => setNote(e.target.value)} />
          <Button size="sm" loading={decide.isPending} onClick={() => go("approve")}>{t("payrollSheet.arch.approve")}</Button>
          <Button size="sm" variant="outline" disabled={!note.trim()} onClick={() => go("reject")}>{t("payrollSheet.arch.reject")}</Button>
        </div>
      ) : null}
    </li>
  );
}
