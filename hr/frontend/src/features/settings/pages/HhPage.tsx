import { useEffect, useState } from "react";
import { useSearchParams } from "react-router";
import { toast } from "sonner";
import { Link2, Unlink } from "lucide-react";
import { useLocaleStore, useT, type MessageKey } from "@/i18n";
import { Alert, Badge, Button, Card, Field, Input } from "@/components/ui";
import { ConfirmDialog } from "@/components/shared";
import { SettingsCard } from "../components/SettingsCard";
import { CardListSkeleton, SettingsErrorState } from "../components/SettingsStates";
import { useHh, useHhDisconnect, useHhSaveKeys, useHhStart, type HhKey, type HhOverview } from "../api/hh";

const KEYS: readonly HhKey[] = ["HH_CLIENT_ID", "HH_CLIENT_SECRET"];
/** What hh's return (?hh=…, hrapp/hh/web.py) means, in the page's words. */
const RESULTS = ["ok", "state", "denied", "hh_error", "hh_refused", "not_employer", "network", "bad_answer", "keys_missing", "forbidden"] as const;
type Result = (typeof RESULTS)[number];

function when(iso: string | null | undefined, locale: string): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleString(locale === "ru" ? "ru-RU" : "uz-UZ", { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });
}

/** Settings → hh.uz: the application's keys (typed, never shown back), «hh.uz ulash» through hh's OAuth, and the employer connected. */
export function HhPage() {
  const t = useT();
  const page = useHh();
  const [params, setParams] = useSearchParams();

  // hh sent the browser back here with ?hh=<result>: said once, then taken off the address
  useEffect(() => {
    const result = params.get("hh");
    if (!result) return;
    const known = (RESULTS as readonly string[]).includes(result) ? (result as Result) : "hh_error";
    if (known === "ok") toast.success(t("settings.hh.result.ok"));
    else toast.error(t(`settings.hh.result.${known}` as MessageKey));
    const next = new URLSearchParams(params);
    next.delete("hh");
    setParams(next, { replace: true });
  }, [params, setParams, t]);

  if (page.isLoading) {
    return (
      <SettingsCard title={t("settings.hh.title")}>
        <CardListSkeleton count={2} height={120} />
      </SettingsCard>
    );
  }
  if (page.isError || !page.data) {
    return (
      <SettingsCard title={t("settings.hh.title")}>
        <SettingsErrorState onRetry={() => page.refetch()} />
      </SettingsCard>
    );
  }
  const data = page.data;
  return (
    <SettingsCard title={t("settings.hh.title")} description={t("settings.hh.description")}>
      <div className="flex flex-col gap-7">
        <Connection data={data} />
        <Keys data={data} />
        <Steps data={data} />
      </div>
    </SettingsCard>
  );
}

function Connection({ data }: { data: HhOverview }) {
  const t = useT();
  const locale = useLocaleStore((s) => s.locale);
  const start = useHhStart();
  const disconnect = useHhDisconnect();
  const [confirm, setConfirm] = useState(false);
  const keysReady = data.keys.HH_CLIENT_ID && data.keys.HH_CLIENT_SECRET;

  const connect = () =>
    start.mutate(undefined, {
      onSuccess: ({ url }) => window.location.assign(url),
      onError: (e) => toast.error(e instanceof Error ? e.message : t("settings.hh.result.hh_error")),
    });

  const unlink = () =>
    disconnect.mutate(undefined, {
      onSuccess: () => {
        toast.success(t("settings.hh.disconnected"));
        setConfirm(false);
      },
      onError: (e) => toast.error(e instanceof Error ? e.message : t("settings.hh.result.hh_error")),
    });

  const reconnect = data.status === "reconnect";
  return (
    <Card variant="bordered" padding="md" className="flex flex-col gap-4">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <div className="flex items-center gap-3">
            <h3 className="text-base font-semibold text-ink">
              {data.connected ? t("settings.hh.connected", { name: data.employerName || "—" }) : reconnect ? t("settings.hh.reconnect.title") : t("settings.hh.notConnected")}
            </h3>
            <Badge tone={data.connected ? "success" : reconnect ? "danger" : "neutral"}>
              {t(data.connected ? "settings.hh.badge.on" : reconnect ? "settings.hh.badge.reconnect" : "settings.hh.badge.off")}
            </Badge>
          </div>
          {data.connected ? (
            <p className="mt-1.5 text-sm text-ink-2">
              {t("settings.hh.since", { at: when(data.connectedAt, locale), who: data.connectedBy || "—" })}
              {data.expiresAt ? ` ${t("settings.hh.renews", { at: when(data.expiresAt, locale) })}` : ""}
            </p>
          ) : reconnect ? (
            <p className="mt-1.5 text-sm text-danger">{t("settings.hh.reconnect.text", { why: data.problem || "—" })}</p>
          ) : (
            <>
              <p className="mt-1.5 text-sm text-ink-2">{t("settings.hh.notConnected.text")}</p>
              {data.rauf?.connected ? (
                <p className="mt-1.5 text-sm text-ink-2">
                  {t(data.rauf.expired ? "settings.hh.rauf.expired" : "settings.hh.rauf.on", { name: data.rauf.employerName || "—", at: when(data.rauf.expiresAt, locale) })}
                </p>
              ) : data.rauf ? (
                <p className="mt-1.5 text-sm text-ink-2">{t("settings.hh.rauf.off")}</p>
              ) : null}
            </>
          )}
        </div>
        {data.canEdit ? (
          <div className="flex shrink-0 items-center gap-2">
            {data.connected ? (
              <Button variant="outline" size="sm" leadingIcon={<Unlink />} onClick={() => setConfirm(true)}>
                {t("settings.hh.disconnect")}
              </Button>
            ) : null}
            <Button leadingIcon={<Link2 />} loading={start.isPending} disabled={!keysReady} onClick={connect}>
              {t(data.connected || reconnect ? "settings.hh.connectAgain" : "settings.hh.connect")}
            </Button>
          </div>
        ) : null}
      </div>
      {data.canEdit && !keysReady ? <Alert tone="info">{t("settings.hh.keysFirst")}</Alert> : null}
      {!data.canEdit ? <p className="text-sm text-ink-3">{t("settings.hh.ownerOnly")}</p> : null}
      <Alert tone="warn">{t("settings.hh.paid")}</Alert>
      <ConfirmDialog
        open={confirm}
        onOpenChange={setConfirm}
        tone="primary"
        hideIcon
        title={t("settings.hh.disconnect.title")}
        description={t("settings.hh.disconnect.text")}
        confirmLabel={t("settings.hh.disconnect")}
        cancelLabel={t("common.confirm.cancel")}
        loading={disconnect.isPending}
        onConfirm={unlink}
      />
    </Card>
  );
}

function Keys({ data }: { data: HhOverview }) {
  const t = useT();
  const save = useHhSaveKeys();
  const [values, setValues] = useState<Record<HhKey, string>>({ HH_CLIENT_ID: "", HH_CLIENT_SECRET: "" });
  const given = KEYS.filter((k) => values[k].trim());

  const submit = () =>
    save.mutate(Object.fromEntries(given.map((k) => [k, values[k].trim()])), {
      onSuccess: () => {
        toast.success(t("settings.hh.keys.saved"));
        setValues({ HH_CLIENT_ID: "", HH_CLIENT_SECRET: "" });
      },
      onError: (e) => toast.error(e instanceof Error ? e.message : t("settings.hh.keys.failed")),
    });

  return (
    <section className="flex flex-col gap-4">
      <h3 className="text-base font-semibold text-ink">{t("settings.hh.keys.title")}</h3>
      <div className="grid gap-4 sm:grid-cols-2">
        {KEYS.map((key) => (
          <Field key={key} label={t(`settings.hh.keys.${key}` as MessageKey)} hint={data.keys[key] ? t("settings.hh.keys.set") : t("settings.hh.keys.unset")}>
            <Input
              type={key === "HH_CLIENT_SECRET" ? "password" : "text"}
              autoComplete="off"
              spellCheck={false}
              disabled={!data.canEdit}
              placeholder={data.keys[key] ? "••••••••" : ""}
              value={values[key]}
              onChange={(e) => setValues((v) => ({ ...v, [key]: e.target.value }))}
            />
          </Field>
        ))}
      </div>
      {data.canEdit ? (
        <div>
          <Button variant="outline" loading={save.isPending} disabled={given.length === 0} onClick={submit}>
            {t("settings.hh.keys.save")}
          </Button>
        </div>
      ) : null}
    </section>
  );
}

function Steps({ data }: { data: HhOverview }) {
  const t = useT();
  return (
    <section className="flex flex-col gap-3">
      <h3 className="text-base font-semibold text-ink">{t("settings.hh.steps.title")}</h3>
      <ol className="flex list-decimal flex-col gap-2 pl-5 text-sm text-ink-2">
        <li>{t("settings.hh.steps.one")}</li>
        <li>{t("settings.hh.steps.two")}</li>
        <li>{t("settings.hh.steps.three")}</li>
      </ol>
      <p className="text-sm text-ink-2">
        {t("settings.hh.redirect")} <span className="break-all font-mono text-ink">{data.redirectUri}</span>
      </p>
    </section>
  );
}
