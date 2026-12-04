import { useMemo, useState, type ReactNode } from "react";
import { Link, useNavigate } from "react-router";
import { Check, Moon, Send, Settings, Sun, X } from "lucide-react";
import { toast } from "sonner";
import { formatDateTime } from "@/lib/format";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/misc";
import { ProgressBar } from "@/components/ui/progress-bar";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { DataTable, type DataTableColumn } from "@/components/shared/data-table";
import { ConfirmDialog } from "@/components/shared/dialogs";
import { EmptyState } from "@/components/shared/empty-state";
import { Page, PageHeader } from "@/components/shared/page";
import { PersonCell } from "@/components/shared/person-cell";
import { Avatar } from "@/components/ui/avatar";
import { tEnum, useT } from "@/i18n";
import type { OutreachRow, OutreachStatus } from "../api/yollash-api";
import { useApproveOutreach, useCancelOutreach, useOutreach, useSendNowOutreach, useSettleOutreach } from "../api/yollash-hooks";
import { HozirBadge, LoadError, OutreachStatusBadge, errorMessage } from "../components/yollash-ui";

type Tab = "DRAFT" | "APPROVED" | "SENT" | "UNKNOWN" | "STOPPED";
const TABS: Tab[] = ["DRAFT", "APPROVED", "SENT", "UNKNOWN", "STOPPED"];
const STOPPED: readonly OutreachStatus[] = ["FAILED", "BLOCKED", "CANCELLED"];
/** Picked: drafts to approve or cancel, approved ones to cancel before they go, and sends whose outcome is unknown for
 * HR to settle (delivered, or not — only then may the person be written to again). */
const PICKABLE: readonly OutreachStatus[] = ["DRAFT", "APPROVED", "UNKNOWN"];
type Confirming = "approve" | "hozir" | "cancel" | "delivered" | "undelivered";

const inTab = (row: OutreachRow, tab: Tab) =>
  tab === "STOPPED" ? STOPPED.includes(row.status) : tab === "SENT" ? row.status === "SENT" || row.status === "SENDING" : row.status === tab;

/** Recruitment → Xabarlar navbati: first messages to reserve candidates, approved by HR, sent by the server within limits. */
export function OutreachPage() {
  const t = useT();
  const navigate = useNavigate();
  const [tab, setTab] = useState<Tab>("DRAFT");
  const [picked, setPicked] = useState<string[]>([]);
  const [confirming, setConfirming] = useState<Confirming | null>(null);
  // "Toʻxtatilgan" spans three statuses: it reads the whole queue and keeps those.
  const outreach = useOutreach(tab === "STOPPED" ? undefined : tab);
  const approve = useApproveOutreach();
  const cancel = useCancelOutreach();
  const sendNow = useSendNowOutreach();
  const settle = useSettleOutreach();
  const rows = useMemo(() => (outreach.data?.items ?? []).filter((row) => inTab(row, tab)), [outreach.data, tab]);
  const selectable = tab === "DRAFT" || tab === "APPROVED" || tab === "UNKNOWN";
  // A row that left the list (sent, cancelled elsewhere) is no longer selected.
  const selectedIds = useMemo(
    () => picked.filter((id) => rows.some((row) => String(row.id) === id && PICKABLE.includes(row.status))),
    [picked, rows],
  );
  const ids = selectedIds.map(Number);
  const limits = outreach.data?.limits;
  const mode = outreach.data?.mode;

  const changeTab = (next: Tab) => {
    setTab(next);
    setPicked([]);
  };

  const columns = useMemo<DataTableColumn<OutreachRow>[]>(() => {
    const list: DataTableColumn<OutreachRow>[] = [
      {
        id: "candidate",
        header: t("yollash.col.name"),
        accessor: "candidateName",
        minWidth: 200,
        cell: (row) => <PersonCell name={row.candidateName} secondary={row.headline} avatar={<Avatar name={row.candidateName} size="xs" />} />,
      },
      {
        id: "text",
        header: t("yollash.col.message"),
        sortable: false,
        minWidth: 320,
        // Plain text, as written: React escapes it, nothing is ever read as HTML.
        cell: (row) => (
          <p className="line-clamp-2 max-w-[480px] whitespace-pre-line text-xs leading-5 text-ink" title={row.text}>
            {row.text}
          </p>
        ),
      },
      {
        id: "status",
        header: t("yollash.col.status"),
        accessor: "status",
        minWidth: 120,
        cell: (row) => (
          <span className="flex flex-wrap items-center gap-1.5">
            <OutreachStatusBadge status={row.status} />
            {row.hozir && (row.status === "APPROVED" || row.status === "SENDING") ? <HozirBadge /> : null}
          </span>
        ),
      },
      { id: "createdAt", header: t("yollash.col.created"), accessor: "createdAt", minWidth: 130, cell: (row) => formatDateTime(row.createdAt) },
    ];
    if (tab === "APPROVED") {
      list.push({ id: "approvedAt", header: t("yollash.col.approvedAt"), accessor: (row) => row.approvedAt ?? undefined, minWidth: 130, cell: (row) => (row.approvedAt ? formatDateTime(row.approvedAt) : "—") });
    }
    if (tab === "SENT" || tab === "UNKNOWN") {
      list.push({ id: "sentAt", header: t("yollash.col.sentAt"), accessor: (row) => row.sentAt ?? undefined, minWidth: 130, cell: (row) => (row.sentAt ? formatDateTime(row.sentAt) : "—") });
    }
    if (tab === "STOPPED") {
      list.push({
        id: "error",
        header: t("yollash.col.error"),
        sortable: false,
        minWidth: 200,
        cell: (row) => <span className="block max-w-[280px] whitespace-normal leading-5 text-ink-2">{row.error || "—"}</span>,
      });
    }
    return list;
  }, [t, tab]);

  const runApprove = () =>
    approve.mutate(ids, {
      onSuccess: (result) => {
        setConfirming(null);
        setPicked([]);
        toast.success(t("yollash.outreach.approved", { n: result.approved }));
      },
      onError: (error) => toast.error(errorMessage(error, t("yollash.outreach.approveError"))),
    });

  const runSendNow = () =>
    sendNow.mutate(ids, {
      onSuccess: (result) => {
        setConfirming(null);
        setPicked([]);
        toast.success(t("yollash.outreach.hozirDone", { n: result.sent_now }));
      },
      onError: (error) => toast.error(errorMessage(error, t("yollash.outreach.hozirError"))),
    });

  const runCancel = () =>
    cancel.mutate(ids, {
      onSuccess: (result) => {
        setConfirming(null);
        setPicked([]);
        toast.success(t("yollash.outreach.cancelled", { n: result.cancelled }));
      },
      onError: (error) => toast.error(errorMessage(error, t("yollash.outreach.cancelError"))),
    });

  const runSettle = (delivered: boolean) =>
    settle.mutate(
      { ids, delivered },
      {
        onSuccess: (result) => {
          setConfirming(null);
          setPicked([]);
          toast.success(t(delivered ? "yollash.outreach.deliveredDone" : "yollash.outreach.undeliveredDone", { n: result.settled }));
          if (result.kept) toast.info(t("yollash.outreach.keptAnswered", { n: result.kept }));
        },
        onError: (error) => toast.error(errorMessage(error, t("yollash.outreach.settleError"))),
      },
    );

  return (
    <Page>
      <PageHeader
        title={t("yollash.outreach.title")}
        subtitle={t("yollash.outreach.subtitle")}
        actions={
          <>
            {mode ? (
              <Badge tone={mode === "AUTO" ? "warn" : "info"} size="lg" caps={false}>
                {t("yollash.outreach.mode", { mode: tEnum("yollash.mode", mode) })}
              </Badge>
            ) : null}
            <Button variant="secondary" leadingIcon={<Settings />} asChild>
              <Link to="/recruitment/settings/bot">{t("yollash.outreach.settings")}</Link>
            </Button>
          </>
        }
      />

      <Alert tone="warn" title={t("yollash.outreach.warnTitle")}>
        {t("yollash.outreach.warn")}
      </Alert>
      {mode === "AUTO" ? <Alert tone="info">{t("yollash.outreach.autoNote")}</Alert> : null}

      <div className="grid grid-cols-1 gap-6 md:grid-cols-3">
        <LimitTile title={t("yollash.outreach.lastHour")} sent={limits?.sentLastHour} limit={limits?.perHour} />
        <LimitTile title={t("yollash.outreach.today")} sent={limits?.sentToday} limit={limits?.perDay} />
        <Card className="flex flex-col gap-3">
          <p className="text-sm font-semibold text-ink-2">{t("yollash.outreach.quiet")}</p>
          {limits ? (
            <p className="flex items-center gap-2.5 text-base font-bold text-ink">
              {limits.quietNow ? <Moon className="size-5 text-info" aria-hidden /> : <Sun className="size-5 text-warn" aria-hidden />}
              {limits.quietNow ? t("yollash.outreach.quietNow") : t("yollash.outreach.quietOff")}
            </p>
          ) : (
            <Skeleton className="h-5 w-48" />
          )}
          <p className="text-xs font-medium text-ink-3">{t("yollash.outreach.limitInfo")}</p>
        </Card>
      </div>

      <Card className="flex flex-col gap-6">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <Tabs value={tab} onValueChange={changeTab} className="min-w-0 max-w-full">
            <TabsList>
              {TABS.map((value) => (
                <TabsTrigger key={value} value={value}>
                  {tEnum("yollash.outreach.tab", value)}
                </TabsTrigger>
              ))}
            </TabsList>
          </Tabs>
          {tab === "UNKNOWN" ? (
            <div className="flex flex-wrap items-center gap-4">
              {ids.length ? <span className="text-sm font-medium text-ink-2">{t("yollash.outreach.selected", { n: ids.length })}</span> : null}
              <Button variant="secondary" leadingIcon={<X />} disabled={!ids.length} onClick={() => setConfirming("undelivered")}>
                {t("yollash.outreach.undeliveredSelected")}
              </Button>
              <Button leadingIcon={<Check />} disabled={!ids.length} onClick={() => setConfirming("delivered")}>
                {t("yollash.outreach.deliveredSelected")}
              </Button>
            </div>
          ) : selectable ? (
            <div className="flex flex-wrap items-center gap-4">
              {ids.length ? <span className="text-sm font-medium text-ink-2">{t("yollash.outreach.selected", { n: ids.length })}</span> : null}
              <Button variant="secondary" leadingIcon={<X />} disabled={!ids.length} onClick={() => setConfirming("cancel")}>
                {t("yollash.outreach.cancelSelected")}
              </Button>
              <Button variant="secondary" leadingIcon={<Send />} disabled={!ids.length} onClick={() => setConfirming("hozir")}>
                {t("yollash.outreach.hozirSelected")}
              </Button>
              {tab === "DRAFT" ? (
                <Button leadingIcon={<Check />} disabled={!ids.length} onClick={() => setConfirming("approve")}>
                  {t("yollash.outreach.approveSelected")}
                </Button>
              ) : null}
            </div>
          ) : null}
        </div>
        {tab === "UNKNOWN" ? (
          <Alert tone="warn" title={t("yollash.outreach.unknownTitle")}>
            {t("yollash.outreach.unknownNote")}
          </Alert>
        ) : null}
        {outreach.isError ? <LoadError error={outreach.error} onRetry={() => void outreach.refetch()} /> : null}
        <DataTable
          columns={columns}
          data={rows}
          getRowId={(row) => String(row.id)}
          loading={outreach.isLoading || outreach.isPlaceholderData}
          selectable={selectable}
          selectedIds={selectedIds}
          onSelectedIdsChange={setPicked}
          onRowClick={(row) => navigate(`/recruitment/card/${row.candidateId}`)}
          minWidth={900}
          aria-label={t("yollash.outreach.aria")}
          empty={<EmptyState size="sm" title={t("yollash.outreach.emptyTitle")} description={t("yollash.outreach.emptyDescription")} />}
        />
      </Card>

      <ConfirmDialog
        open={confirming === "approve"}
        onOpenChange={(open) => !open && setConfirming(null)}
        tone="primary"
        title={t("yollash.outreach.approveTitle", { n: ids.length })}
        description={t("yollash.outreach.approveDescription")}
        confirmLabel={t("common.action.approve")}
        loading={approve.isPending}
        onConfirm={runApprove}
      />
      <ConfirmDialog
        open={confirming === "hozir"}
        onOpenChange={(open) => !open && setConfirming(null)}
        tone="primary"
        title={t("yollash.outreach.hozirTitle", { n: ids.length })}
        description={t("yollash.outreach.hozirDescription")}
        confirmLabel={t("yollash.outreach.hozirSelected")}
        cancelLabel={t("common.action.back")}
        loading={sendNow.isPending}
        onConfirm={runSendNow}
      />
      <ConfirmDialog
        open={confirming === "cancel"}
        onOpenChange={(open) => !open && setConfirming(null)}
        hideIcon
        title={t("yollash.outreach.cancelTitle", { n: ids.length })}
        description={t("yollash.outreach.cancelDescription")}
        confirmLabel={t("yollash.outreach.cancelConfirm")}
        cancelLabel={t("common.action.back")}
        loading={cancel.isPending}
        onConfirm={runCancel}
      />
      <ConfirmDialog
        open={confirming === "delivered"}
        onOpenChange={(open) => !open && setConfirming(null)}
        tone="primary"
        title={t("yollash.outreach.deliveredTitle", { n: ids.length })}
        description={t("yollash.outreach.deliveredDescription")}
        confirmLabel={t("yollash.outreach.deliveredSelected")}
        cancelLabel={t("common.action.back")}
        loading={settle.isPending}
        onConfirm={() => runSettle(true)}
      />
      <ConfirmDialog
        open={confirming === "undelivered"}
        onOpenChange={(open) => !open && setConfirming(null)}
        hideIcon
        title={t("yollash.outreach.undeliveredTitle", { n: ids.length })}
        description={t("yollash.outreach.undeliveredDescription")}
        confirmLabel={t("yollash.outreach.undeliveredSelected")}
        cancelLabel={t("common.action.back")}
        loading={settle.isPending}
        onConfirm={() => runSettle(false)}
      />
    </Page>
  );
}

/** "12 / 20" with a bar that turns yellow near the limit and red at it. */
function LimitTile({ title, sent, limit }: { title: ReactNode; sent: number | undefined; limit: number | undefined }) {
  const known = sent !== undefined && limit !== undefined;
  const ratio = known && limit > 0 ? sent / limit : 0;
  return (
    <Card className="flex flex-col gap-3">
      <p className="text-sm font-semibold text-ink-2">{title}</p>
      {known ? (
        <>
          <p className="text-2xl font-bold tabular-nums text-ink">
            {sent} <span className="text-base font-semibold text-ink-3">/ {limit}</span>
          </p>
          <ProgressBar value={sent} max={limit || 1} size="md" tone={ratio >= 1 ? "danger" : ratio >= 0.7 ? "warn" : "success"} />
        </>
      ) : (
        <>
          <Skeleton className="h-6 w-20" />
          <Skeleton className="h-2 w-full" />
        </>
      )}
    </Card>
  );
}
