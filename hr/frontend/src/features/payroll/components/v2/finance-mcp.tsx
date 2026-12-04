// Finance MCP: a read-only door for the finance agent into calculated / closed payroll months. The page shows the
// address, the environment variable the agent reads, whether a token is set (never its value) and the last calls.
// A generated token is shown once, in a dialog, and never again.
import { useState, type FormEvent } from "react";
import { Copy, KeyRound, RefreshCw, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { CardHeader } from "@/components/ui/card";
import { Modal } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { IconButton } from "@/components/ui/icon-button";
import { Input, PasswordInput } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/misc";
import { ConfirmDialog } from "@/components/shared/dialogs";
import { EmptyState } from "@/components/shared/empty-state";
import { KeyValueGrid } from "@/components/shared/key-value-grid";
import { useT } from "@/i18n";
import type { FinanceMcpTokenRequest } from "../../data/types-v2";
import { MiniTable } from "../mini-table";
import { useFinanceMcp, useSetFinanceMcpToken } from "../../api/queries-v2";
import { copyText, dateTimeLabel, toastError } from "../../lib/v2";

const MIN_TOKEN = 32;

function CopyValue({ value, label }: { value: string; label: string }) {
  return (
    <span className="flex min-w-0 items-center gap-2">
      <code className="min-w-0 break-all rounded-sm bg-subtle px-2 py-1 font-mono text-xs text-ink">{value}</code>
      <IconButton variant="ghost" tone="neutral" aria-label={label} onClick={() => copyText(value)}>
        <Copy />
      </IconButton>
    </span>
  );
}

export function FinanceMcpSection() {
  const t = useT();
  const state = useFinanceMcp();
  const mutation = useSetFinanceMcpToken();
  const [own, setOwn] = useState("");
  const [ownSubmitted, setOwnSubmitted] = useState(false);
  const [shownToken, setShownToken] = useState<string | null>(null);
  const [confirm, setConfirm] = useState<"generate" | "clear" | null>(null);
  const [busy, setBusy] = useState<"generate" | "own" | "clear" | null>(null);

  /** Closes the one-time token dialog and drops the token from the mutation's memory too. */
  const closeToken = () => {
    setShownToken(null);
    mutation.reset();
  };

  const send = (request: FinanceMcpTokenRequest, kind: "generate" | "own" | "clear") => {
    setBusy(kind);
    mutation.mutate(request, {
      onSuccess: (answer) => {
        if (kind === "generate" && answer.token) setShownToken(answer.token);
        if (kind === "own") {
          setOwn("");
          setOwnSubmitted(false);
          toast.success(t("payrollV2.mcp.toast.ownSet"));
        }
        if (kind === "clear") toast.success(t("payrollV2.mcp.toast.cleared"));
        setConfirm(null);
      },
      onError: (error) => {
        toastError(error);
        setConfirm(null);
      },
      onSettled: () => setBusy(null),
    });
  };

  const ownError = ownSubmitted && own.trim().length < MIN_TOKEN ? t("payrollV2.mcp.ownTooShort", { min: MIN_TOKEN }) : undefined;
  const submitOwn = (event: FormEvent) => {
    event.preventDefault();
    setOwnSubmitted(true);
    if (own.trim().length < MIN_TOKEN) return;
    send({ token: own.trim() }, "own");
  };

  if (state.isError) {
    return (
      <div className="flex flex-col gap-7">
        <CardHeader title={t("payrollV2.mcp.title")} description={t("payrollV2.mcp.description")} />
        <EmptyState size="sm" title={t("payrollV2.state.loadError")} action={<Button size="sm" onClick={() => state.refetch()}>{t("payrollV2.action.retry")}</Button>} />
      </div>
    );
  }

  const data = state.data;
  const address = data ? `${window.location.origin}${data.url}` : "";

  return (
    <div className="flex flex-col gap-7">
      <CardHeader title={t("payrollV2.mcp.title")} description={t("payrollV2.mcp.description")} />
      <Alert tone="info">{t("payrollV2.mcp.explain")}</Alert>

      {!data ? (
        <div className="flex flex-col gap-4" aria-busy>
          <Skeleton className="h-4 w-2/3" />
          <Skeleton className="h-4 w-1/2" />
          <Skeleton className="h-4 w-1/3" />
        </div>
      ) : (
        <KeyValueGrid
          columns={1}
          labelWidth={180}
          items={[
            { label: t("payrollV2.mcp.address"), value: <CopyValue value={address} label={t("payrollV2.mcp.copyAddress")} /> },
            { label: t("payrollV2.mcp.envVar"), value: <CopyValue value={data.envVar} label={t("payrollV2.mcp.copyEnvVar")} /> },
            {
              label: t("payrollV2.mcp.token"),
              value: (
                <span className="flex flex-wrap items-center gap-2">
                  <Badge tone={data.tokenSet ? "success" : "warn"}>{data.tokenSet ? t("payrollV2.mcp.tokenSet") : t("payrollV2.mcp.tokenNotSet")}</Badge>
                  {data.tokenSet && data.fingerprint ? (
                    <span className="text-xs font-medium text-ink-3">{t("payrollV2.mcp.fingerprint", { value: data.fingerprint })}</span>
                  ) : null}
                </span>
              ),
            },
          ]}
        />
      )}

      <div className="flex flex-wrap gap-3">
        <Button
          size="md"
          leadingIcon={data?.tokenSet ? <RefreshCw /> : <KeyRound />}
          loading={busy === "generate"}
          disabled={!data || busy !== null}
          onClick={() => (data?.tokenSet ? setConfirm("generate") : send({ generate: true }, "generate"))}
        >
          {data?.tokenSet ? t("payrollV2.mcp.regenerate") : t("payrollV2.mcp.generate")}
        </Button>
        {data?.tokenSet ? (
          <Button size="md" variant="outline" leadingIcon={<Trash2 />} disabled={busy !== null} onClick={() => setConfirm("clear")} className="text-danger">
            {t("payrollV2.mcp.clear")}
          </Button>
        ) : null}
      </div>

      <form onSubmit={submitOwn} noValidate className="flex flex-col gap-4 rounded-card border border-line p-5">
        <div>
          <h3 className="text-base font-semibold text-ink">{t("payrollV2.mcp.ownTitle")}</h3>
          <p className="mt-1 text-sm font-medium text-ink-2">{t("payrollV2.mcp.ownDescription", { min: MIN_TOKEN })}</p>
        </div>
        <div className="flex flex-col items-start gap-4 sm:flex-row">
          <Field label={t("payrollV2.mcp.ownLabel")} error={ownError} className="w-full sm:flex-1">
            <PasswordInput value={own} onChange={(event) => setOwn(event.target.value)} autoComplete="new-password" spellCheck={false} />
          </Field>
          <Button type="submit" size="md" className="sm:mt-[30px]" loading={busy === "own"} disabled={busy !== null}>
            {t("payrollV2.mcp.ownSubmit")}
          </Button>
        </div>
      </form>

      <section aria-labelledby="mcp-calls-title" className="flex flex-col gap-3">
        <h3 id="mcp-calls-title" className="text-base font-semibold text-ink">
          {t("payrollV2.mcp.callsTitle")}
        </h3>
        <MiniTable
          rows={data?.lastCalls ?? []}
          rowKey={(call, index) => `${call.at}-${index}`}
          emptyLabel={t("payrollV2.mcp.callsEmpty")}
          columns={[
            { id: "at", header: t("payrollV2.mcp.callAt"), cell: (call) => dateTimeLabel(call.at), width: "180px" },
            { id: "tool", header: t("payrollV2.mcp.callTool"), cell: (call) => <code className="font-mono text-xs">{call.tool}</code> },
            {
              id: "ok",
              header: t("payrollV2.mcp.callOk"),
              align: "right",
              cell: (call) => <Badge tone={call.ok ? "success" : "danger"}>{call.ok ? t("payrollV2.mcp.ok") : t("payrollV2.mcp.failed")}</Badge>,
            },
          ]}
        />
      </section>

      <ConfirmDialog
        open={confirm === "generate"}
        onOpenChange={(open) => !open && setConfirm(null)}
        tone="primary"
        title={t("payrollV2.mcp.regenerateTitle")}
        description={t("payrollV2.mcp.regenerateDescription")}
        confirmLabel={t("payrollV2.mcp.regenerate")}
        cancelLabel={t("payrollV2.action.cancel")}
        loading={busy === "generate"}
        onConfirm={() => send({ generate: true }, "generate")}
      />
      <ConfirmDialog
        open={confirm === "clear"}
        onOpenChange={(open) => !open && setConfirm(null)}
        title={t("payrollV2.mcp.clearTitle")}
        description={t("payrollV2.mcp.clearDescription")}
        confirmLabel={t("payrollV2.mcp.clear")}
        cancelLabel={t("payrollV2.action.cancel")}
        loading={busy === "clear"}
        onConfirm={() => send({ clear: true }, "clear")}
      />

      <Modal
        open={shownToken !== null}
        onOpenChange={(open) => !open && closeToken()}
        dismissible={false}
        title={t("payrollV2.mcp.newTokenTitle")}
        footer={
          <Button onClick={closeToken}>{t("payrollV2.mcp.newTokenDone")}</Button>
        }
      >
        <div className="flex flex-col gap-5">
          <Alert tone="warn">{t("payrollV2.mcp.newTokenWarning")}</Alert>
          <Field label={t("payrollV2.mcp.newTokenLabel")}>
            <Input
              readOnly
              value={shownToken ?? ""}
              className="font-mono text-xs"
              onFocus={(event) => event.currentTarget.select()}
              trailing={
                <IconButton variant="ghost" tone="neutral" aria-label={t("payrollV2.mcp.copyToken")} onClick={() => shownToken && copyText(shownToken)}>
                  <Copy />
                </IconButton>
              }
            />
          </Field>
          {data ? <p className="text-xs font-medium text-ink-2">{t("payrollV2.mcp.newTokenWhere", { envVar: data.envVar })}</p> : null}
        </div>
      </Modal>
    </div>
  );
}
