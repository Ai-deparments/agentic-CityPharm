import { useMemo, useState, type FormEvent, type ReactNode } from "react";
import { Bot, Plus, Search, Send, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { HttpError } from "@/lib/http";
import { formatDateTime } from "@/lib/format";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { IconButton } from "@/components/ui/icon-button";
import { Input, Textarea } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/misc";
import { SegmentedControl } from "@/components/ui/segmented-control";
import { Select } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { DataTable, type DataTableColumn } from "@/components/shared/data-table";
import { ConfirmDialog } from "@/components/shared/dialogs";
import { EmptyState } from "@/components/shared/empty-state";
import { FormGrid } from "@/components/shared/page";
import { tEnum, useT, type MessageKey } from "@/i18n";
import type { BotSettings, BotSettingsInput, OutreachMode, Source, SourceKind } from "../api/yollash-api";
import { useBotSettings, useCreateSource, useDeleteSource, useSaveBotSettings, useSources, useToggleSource } from "../api/yollash-hooks";
import { LoadError, errorMessage } from "./yollash-ui";

const MODES: OutreachMode[] = ["APPROVE", "AUTO"];
const SOURCE_KINDS: SourceKind[] = ["TG_CHANNEL", "TG_GROUP", "HH_SEARCH", "OTHER"];
/** Private invite links (t.me/+…, t.me/joinchat/…) are never added: only public channels and groups. */
const PRIVATE_INVITE = /(^\+)|((t\.me|telegram\.me|telegram\.dog)\/(\+|joinchat\/))/i;
const TIME = /^([01]\d|2[0-3]):[0-5]\d$/;
const codeClass = "rounded-sm bg-subtle px-1.5 py-0.5 font-mono text-xs font-semibold text-ink";

/** Recruitment → Settings → "Bot va manbalar": what is connected, the sending rules, and where candidates are looked for. */
export function BotSettingsSection() {
  const t = useT();
  const settings = useBotSettings();
  return (
    <div className="flex flex-col gap-6">
      {settings.isError ? (
        <Card className="p-8">
          <LoadError error={settings.error} onRetry={() => void settings.refetch()} />
        </Card>
      ) : !settings.data ? (
        <Card className="flex flex-col gap-4 p-8" aria-busy>
          <Skeleton className="h-6 w-56" />
          <Skeleton shape="block" className="h-40 w-full rounded-card" />
          <span className="sr-only">{t("yollash.settings.status")}</span>
        </Card>
      ) : (
        <>
          <StatusCard settings={settings.data} />
          <TgSearchCard settings={settings.data} />
          <RulesCard key={rulesKey(settings.data)} settings={settings.data} />
          <TalkCard key={talkKey(settings.data)} settings={settings.data} />
        </>
      )}
      <SourcesCard />
    </div>
  );
}

/* ---------- What is connected ---------- */

function StatusCard({ settings }: { settings: BotSettings }) {
  const t = useT();
  const botVar = settings.botEnvVar || "HR_CANDIDATE_BOT_TOKEN";
  const [before, after] = t("yollash.settings.botHint", { code: "\u0000" }).split("\u0000");
  return (
    <Card className="flex flex-col gap-6 p-8">
      <CardHeader title={t("yollash.settings.status")} size="lg" />
      <ul className="flex flex-col divide-y divide-line">
        {/* Candidates write to the recruiter's account; the candidate bot shows only where one is connected (01.12). */}
        {settings.botConfigured && (
          <StatusRow icon={<Bot />} title={t("yollash.settings.bot")} ok okLabel={t("yollash.settings.connected")} offLabel={t("yollash.settings.notConnected")}>
            {before}
            <code className={codeClass}>{botVar}</code>
            {after}
          </StatusRow>
        )}
        <StatusRow icon={<Send />} title={t("yollash.settings.account")} ok={settings.accountConfigured} okLabel={t("yollash.settings.connected")} offLabel={t("yollash.settings.notConnected")}>
          <span className="flex flex-col gap-2.5">
            <span>{t("yollash.settings.accountHint")}</span>
            <span className="flex flex-wrap gap-2">
              {settings.accountEnvVars.map((name) => (
                <code key={name} className={codeClass}>
                  {name}
                </code>
              ))}
            </span>
            <span className="flex items-center gap-2.5">
              {t("yollash.settings.telethon")}
              <Badge tone={settings.telethonInstalled ? "success" : "danger"} caps={false}>
                {settings.telethonInstalled ? t("yollash.settings.installed") : t("yollash.settings.notInstalled")}
              </Badge>
            </span>
          </span>
        </StatusRow>
        <StatusRow icon={<Search />} title={t("yollash.settings.hh")} ok={settings.hhConfigured} okLabel={t("yollash.settings.connected")} offLabel={t("yollash.settings.notConnected")}>
          {t("yollash.settings.hhHint")}
        </StatusRow>
      </ul>
    </Card>
  );
}

function StatusRow({ icon, title, ok, okLabel, offLabel, children }: { icon: ReactNode; title: string; ok: boolean; okLabel: string; offLabel: string; children: ReactNode }) {
  return (
    <li className="flex items-start gap-4 py-5 first:pt-0 last:pb-0">
      <span className="grid size-10 shrink-0 place-items-center rounded-full bg-subtle text-ink [&_svg]:size-5 [&_svg]:stroke-[1.75]" aria-hidden>
        {icon}
      </span>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-3">
          <p className="text-base font-semibold text-ink">{title}</p>
          <Badge tone={ok ? "success" : "danger"}>{ok ? okLabel : offLabel}</Badge>
        </div>
        <div className="mt-1.5 text-sm font-medium leading-6 text-ink-2">{children}</div>
      </div>
    </li>
  );
}

/* ---------- The Telegram search: one switch (30.11, off by default — the reserve from hh.uz only) ---------- */

function TgSearchCard({ settings }: { settings: BotSettings }) {
  const t = useT();
  const save = useSaveBotSettings();
  const on = settings.tgSearchOn ?? false;
  const flip = (next: boolean) =>
    save.mutate(
      { tgSearchOn: next },
      {
        onSuccess: () => toast.success(t(next ? "yollash.tgSearch.savedOn" : "yollash.tgSearch.savedOff")),
        onError: (error) => toast.error(errorMessage(error, t("yollash.settings.saveError"))),
      },
    );
  const when = settings.tgSearchChangedAt ? formatDateTime(settings.tgSearchChangedAt) : "";
  const changed = !when
    ? t("yollash.tgSearch.never")
    : settings.tgSearchChangedBy
      ? t("yollash.tgSearch.changed", { who: settings.tgSearchChangedBy, when })
      : t("yollash.tgSearch.changedAt", { when });
  return (
    <Card className="flex flex-col gap-5 p-8">
      <div className="flex flex-wrap items-center gap-3">
        <CardHeader title={t("yollash.tgSearch.title")} size="lg" />
        <Badge tone={on ? "success" : "neutral"}>{on ? t("yollash.tgSearch.on") : t("yollash.tgSearch.off")}</Badge>
      </div>
      <Field label={t("yollash.tgSearch.label")} hint={t("yollash.tgSearch.hint")}>
        <Switch checked={on} disabled={save.isPending} onCheckedChange={flip} aria-label={t("yollash.tgSearch.label")} />
      </Field>
      <p className="text-xs font-medium leading-5 text-ink-3">{changed}</p>
    </Card>
  );
}

/* ---------- Sending rules ---------- */

interface RulesForm {
  outreachMode: OutreachMode;
  perHour: string;
  perDay: string;
  quietFrom: string;
  quietTo: string;
  quietOn: boolean;
  hardNightOn: boolean;
  retentionDays: string;
  passScore: string;
}
type RulesField = Exclude<keyof RulesForm, "outreachMode" | "quietOn" | "hardNightOn">;

const toForm = (s: BotSettings): RulesForm => ({
  outreachMode: s.outreachMode,
  perHour: String(s.perHour),
  perDay: String(s.perDay),
  quietFrom: (s.quietFrom || "").slice(0, 5),
  quietTo: (s.quietTo || "").slice(0, 5),
  quietOn: s.quietOn ?? true,
  hardNightOn: s.hardNightOn ?? true,
  retentionDays: String(s.retentionDays),
  passScore: String(s.passScore),
});

/** The form starts again from the server's values whenever those change (after a save, or elsewhere). */
const rulesKey = (s: BotSettings) => JSON.stringify(toForm(s));

const wholeNumber = (value: string) => (/^\d+$/.test(value.trim()) ? Number(value.trim()) : null);

function RulesCard({ settings }: { settings: BotSettings }) {
  const t = useT();
  const save = useSaveBotSettings();
  const [form, setForm] = useState<RulesForm>(() => toForm(settings));
  const [errors, setErrors] = useState<Partial<Record<keyof RulesForm, string>>>({});
  const flip = (field: "quietOn" | "hardNightOn", value: boolean) => setForm((current) => ({ ...current, [field]: value }));
  const set = (field: keyof RulesForm, value: string) => {
    setForm((current) => ({ ...current, [field]: value }));
    setErrors((current) => ({ ...current, [field]: undefined }));
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const found: Partial<Record<keyof RulesForm, string>> = {};
    const numbers: Partial<Record<RulesField, number>> = {};
    const caps: Partial<Record<RulesField, number>> = { perHour: settings.hardPerHour, perDay: settings.hardPerDay };
    for (const field of ["perHour", "perDay", "retentionDays", "passScore"] as const) {
      const value = wholeNumber(form[field]);
      const cap = caps[field];
      if (value === null) found[field] = t("yollash.settings.invalidNumber");
      else if (cap !== undefined && value > cap) found[field] = t("yollash.settings.overCap", { n: cap });
      else numbers[field] = value;
    }
    if (form.quietOn) for (const field of ["quietFrom", "quietTo"] as const) if (!TIME.test(form[field])) found[field] = t("yollash.settings.invalidTime");
    setErrors(found);
    if (Object.keys(found).length) return;
    const input: BotSettingsInput = {
      outreachMode: form.outreachMode,
      perHour: numbers.perHour,
      perDay: numbers.perDay,
      ...(TIME.test(form.quietFrom) && TIME.test(form.quietTo) ? { quietFrom: form.quietFrom, quietTo: form.quietTo } : {}),
      quietOn: form.quietOn,
      hardNightOn: form.hardNightOn,
      retentionDays: numbers.retentionDays,
      passScore: numbers.passScore,
    };
    save.mutate(input, {
      onSuccess: () => toast.success(t("yollash.settings.saved")),
      onError: (error) => {
        if (error instanceof HttpError && Object.keys(error.fields).length) setErrors(error.fields as Partial<Record<keyof RulesForm, string>>);
        toast.error(errorMessage(error, t("yollash.settings.saveError")));
      },
    });
  };

  const numberField = (field: RulesField, label: MessageKey, hint: ReactNode, max?: number) => (
    <Field label={t(label)} hint={hint} error={errors[field]}>
      <Input type="number" inputMode="numeric" min={0} max={max} step={1} value={form[field]} onChange={(event) => set(field, event.target.value)} />
    </Field>
  );

  return (
    <Card className="flex flex-col gap-6 p-8">
      <CardHeader title={t("yollash.settings.form")} size="lg" />
      <form onSubmit={submit} className="flex flex-col gap-7" noValidate>
        <Field label={t("yollash.settings.mode")} hint={tEnum("yollash.settings.modeHint", form.outreachMode)}>
          <SegmentedControl
            aria-label={t("yollash.settings.mode")}
            value={form.outreachMode}
            onValueChange={(mode) => set("outreachMode", mode)}
            options={MODES.map((mode) => ({ value: mode, label: tEnum("yollash.mode", mode) }))}
            className="self-start"
          />
        </Field>
        {form.outreachMode === "AUTO" ? <Alert tone="warn">{t("yollash.outreach.autoNote")}</Alert> : null}
        <FormGrid columns={2}>
          {numberField("perHour", "yollash.settings.perHour", t("yollash.settings.hardCap", { n: settings.hardPerHour }), settings.hardPerHour)}
          {numberField("perDay", "yollash.settings.perDay", t("yollash.settings.hardCap", { n: settings.hardPerDay }), settings.hardPerDay)}
          <Field label={t("yollash.settings.quietOn")} hint={t("yollash.settings.quietOnHint")}>
            <Switch checked={form.quietOn} onCheckedChange={(on) => flip("quietOn", on)} aria-label={t("yollash.settings.quietOn")} />
          </Field>
          <Field label={t("yollash.settings.hardNightOn")} hint={t("yollash.settings.hardNightHint")}>
            <Switch checked={form.hardNightOn} onCheckedChange={(on) => flip("hardNightOn", on)} aria-label={t("yollash.settings.hardNightOn")} />
          </Field>
          {form.quietOn ? (
            <>
              <Field label={t("yollash.settings.quietFrom")} hint={t("yollash.settings.quietHint")} error={errors.quietFrom}>
                <Input type="time" step={60} value={form.quietFrom} onChange={(event) => set("quietFrom", event.target.value)} />
              </Field>
              <Field label={t("yollash.settings.quietTo")} hint={t("yollash.settings.quietHint")} error={errors.quietTo}>
                <Input type="time" step={60} value={form.quietTo} onChange={(event) => set("quietTo", event.target.value)} />
              </Field>
            </>
          ) : null}
          {numberField("retentionDays", "yollash.settings.retention", t("yollash.settings.retentionHint"))}
          {numberField("passScore", "yollash.settings.passScore", t("yollash.settings.passScoreHint"))}
        </FormGrid>
        <div className="flex justify-end">
          <Button type="submit" loading={save.isPending}>
            {t("common.action.save")}
          </Button>
        </div>
      </form>
    </Card>
  );
}

/* ---------- The recruiter's words, the competitors, the meeting link (04.12) ---------- */

interface TalkForm {
  uz: string;
  ru: string;
  address: string;
  competitors: string;
  meetLink: string;
}

const toTalk = (s: BotSettings): TalkForm => ({
  uz: (s.recruiterWords?.uz ?? []).join(", "),
  ru: (s.recruiterWords?.ru ?? []).join(", "),
  address: (s.recruiterWords?.address ?? []).join(", "),
  competitors: (s.competitors ?? []).map((c) => [c.name, ...c.variants].join(" | ")).join("\n"),
  meetLink: s.meetLink ?? "",
});
const talkKey = (s: BotSettings) => JSON.stringify(toTalk(s));
const words = (value: string) => value.split(",").map((w) => w.trim()).filter(Boolean);

function TalkCard({ settings }: { settings: BotSettings }) {
  const t = useT();
  const save = useSaveBotSettings();
  const [form, setForm] = useState<TalkForm>(() => toTalk(settings));
  const [errors, setErrors] = useState<Partial<Record<string, string>>>({});
  const set = (field: keyof TalkForm, value: string) => {
    setForm((current) => ({ ...current, [field]: value }));
    setErrors((current) => ({ ...current, [field]: undefined }));
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const competitors = form.competitors
      .split("\n")
      .map((line) => line.split("|").map((w) => w.trim()).filter(Boolean))
      .filter((bits) => bits.length)
      .map(([name, ...variants]) => ({ name, variants }));
    const input: BotSettingsInput = {
      recruiterWords: { uz: words(form.uz), ru: words(form.ru), address: words(form.address) },
      competitors,
      meetLink: form.meetLink.trim(),
    };
    save.mutate(input, {
      onSuccess: () => toast.success(t("yollash.settings.saved")),
      onError: (error) => {
        if (error instanceof HttpError && Object.keys(error.fields).length) setErrors(error.fields as Partial<Record<string, string>>);
        toast.error(errorMessage(error, t("yollash.settings.saveError")));
      },
    });
  };

  return (
    <Card className="flex flex-col gap-6 p-8">
      <CardHeader title={t("yollash.settings.talk")} size="lg" />
      <form onSubmit={submit} className="flex flex-col gap-7" noValidate>
        <FormGrid columns={2}>
          <Field label={t("yollash.settings.wordsUz")} hint={t("yollash.settings.wordsHint")} error={errors.recruiterWords}>
            <Input value={form.uz} onChange={(event) => set("uz", event.target.value)} />
          </Field>
          <Field label={t("yollash.settings.wordsRu")} hint={t("yollash.settings.wordsHint")}>
            <Input value={form.ru} onChange={(event) => set("ru", event.target.value)} />
          </Field>
          <Field label={t("yollash.settings.wordsAddress")} hint={t("yollash.settings.addressHint")}>
            <Input value={form.address} onChange={(event) => set("address", event.target.value)} />
          </Field>
          <Field label={t("yollash.settings.meetLink")} hint={t("yollash.settings.meetLinkHint")} error={errors.meetLink}>
            <Input type="url" inputMode="url" placeholder="https://meet.google.com/…" value={form.meetLink} onChange={(event) => set("meetLink", event.target.value)} />
          </Field>
        </FormGrid>
        <Field label={t("yollash.settings.competitors")} hint={t("yollash.settings.competitorsHint")} error={errors.competitors}>
          <Textarea rows={5} value={form.competitors} placeholder={"Korzinka | Корзинка\nMakro"} onChange={(event) => set("competitors", event.target.value)} />
        </Field>
        <div className="flex justify-end">
          <Button type="submit" loading={save.isPending}>
            {t("common.action.save")}
          </Button>
        </div>
      </form>
    </Card>
  );
}

/* ---------- Where candidates are looked for ---------- */

function SourcesCard() {
  const t = useT();
  const settings = useBotSettings();
  const sources = useSources();
  const create = useCreateSource();
  const toggle = useToggleSource();
  const remove = useDeleteSource();
  const [kind, setKind] = useState<SourceKind>("TG_CHANNEL");
  const [handle, setHandle] = useState("");
  const [note, setNote] = useState("");
  const [handleError, setHandleError] = useState<string | null>(null);
  const [deleting, setDeleting] = useState<Source | null>(null);

  const add = (event: FormEvent) => {
    event.preventDefault();
    const value = handle.trim();
    if (!value) return setHandleError(t("yollash.sources.handleRequired"));
    if ((kind === "TG_CHANNEL" || kind === "TG_GROUP") && PRIVATE_INVITE.test(value)) return setHandleError(t("yollash.sources.privateLink"));
    create.mutate(
      { kind, handle: value, note: note.trim() || undefined },
      {
        onSuccess: () => {
          setHandle("");
          setNote("");
          setHandleError(null);
          toast.success(t("yollash.sources.added"));
        },
        onError: (error) => {
          if (error instanceof HttpError && error.fields.handle) setHandleError(error.fields.handle);
          toast.error(errorMessage(error, t("yollash.sources.addError")));
        },
      },
    );
  };

  const flip = (source: Source) =>
    toggle.mutate(source.id, {
      onSuccess: (next) => toast.success(t(next.enabled ? "yollash.sources.toggledOn" : "yollash.sources.toggledOff", { handle: next.handle })),
      onError: (error) => toast.error(errorMessage(error, t("yollash.sources.toggleError"))),
    });

  const columns = useMemo<DataTableColumn<Source>[]>(
    () => [
      { id: "kind", header: t("yollash.sources.kind"), accessor: "kind", minWidth: 150, cell: (row) => tEnum("yollash.sourceKind", row.kind) },
      { id: "handle", header: t("yollash.sources.handle"), accessor: "handle", minWidth: 170, cell: (row) => <span className="break-all font-semibold">{row.handle}</span> },
      {
        id: "title",
        header: t("yollash.sources.name"),
        accessor: "title",
        minWidth: 150,
        cell: (row) => (
          <span className="block max-w-[220px] whitespace-normal leading-5">
            {row.title || "—"}
            {row.note ? <span className="block text-ink-3">{row.note}</span> : null}
          </span>
        ),
      },
      {
        id: "enabled",
        header: t("yollash.sources.enabled"),
        accessor: "enabled",
        width: 96,
        cell: (row) => (
          <Switch
            aria-label={t("yollash.sources.toggleAria", { handle: row.handle })}
            checked={row.enabled}
            disabled={toggle.isPending && toggle.variables === row.id}
            onCheckedChange={() => flip(row)}
          />
        ),
      },
      {
        id: "joined",
        header: t("yollash.sources.joined"),
        accessor: "joined",
        minWidth: 100,
        cell: (row) => <Badge tone={row.joined ? "success" : "neutral"}>{row.joined ? t("yollash.sources.joinedYes") : t("yollash.sources.joinedNo")}</Badge>,
      },
      {
        id: "lastCheckedAt",
        header: t("yollash.sources.lastChecked"),
        accessor: (row) => row.lastCheckedAt ?? undefined,
        minWidth: 130,
        cell: (row) => (row.lastCheckedAt ? formatDateTime(row.lastCheckedAt) : <span className="text-ink-3">{t("yollash.never")}</span>),
      },
      {
        id: "actions",
        header: t("common.label.action"),
        align: "right",
        width: 72,
        cell: (row) => (
          <IconButton tone="delete" aria-label={t("yollash.sources.deleteAria", { handle: row.handle })} onClick={() => setDeleting(row)}>
            <Trash2 />
          </IconButton>
        ),
      },
    ],
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [t, toggle.isPending, toggle.variables],
  );

  return (
    <Card className="flex flex-col gap-6 p-8">
      <CardHeader title={t("yollash.sources.title")} size="lg" />
      {settings.data && !settings.data.tgSearchOn ? <Alert tone="info">{t("yollash.tgSearch.offNote")}</Alert> : null}
      <form onSubmit={add} className="flex flex-col gap-5" noValidate>
        <FormGrid columns={3}>
          <Field label={t("yollash.sources.kind")} required>
            <Select
              value={kind}
              onValueChange={(value) => {
                setKind(value as SourceKind);
                setHandleError(null);
              }}
              options={SOURCE_KINDS.map((value) => ({ value, label: tEnum("yollash.sourceKind", value) }))}
            />
          </Field>
          <Field label={t("yollash.sources.handle")} required error={handleError}>
            <Input
              placeholder={tEnum("yollash.sources.placeholder", kind)}
              value={handle}
              maxLength={200}
              onChange={(event) => {
                setHandle(event.target.value);
                setHandleError(null);
              }}
            />
          </Field>
          <Field label={t("yollash.sources.note")}>
            <Input placeholder={t("yollash.sources.notePlaceholder")} value={note} maxLength={300} onChange={(event) => setNote(event.target.value)} />
          </Field>
        </FormGrid>
        <div className="flex flex-wrap items-start justify-between gap-4">
          <p className="min-w-0 flex-1 basis-[360px] text-xs font-medium leading-5 text-ink-3">{t("yollash.sources.publicOnly")}</p>
          <Button type="submit" leadingIcon={<Plus />} loading={create.isPending}>
            {t("yollash.sources.add")}
          </Button>
        </div>
      </form>
      {sources.isError ? <LoadError error={sources.error} onRetry={() => void sources.refetch()} /> : null}
      <DataTable
        columns={columns}
        data={sources.data ?? []}
        loading={sources.isLoading}
        footer="pages"
        minWidth={860}
        aria-label={t("yollash.sources.aria")}
        empty={<EmptyState size="sm" title={t("yollash.sources.emptyTitle")} description={t("yollash.sources.emptyDescription")} />}
      />
      <ConfirmDialog
        open={Boolean(deleting)}
        onOpenChange={(open) => !open && setDeleting(null)}
        title={t("yollash.sources.deleteTitle")}
        description={t("yollash.sources.deleteDescription", { handle: deleting?.handle ?? "" })}
        loading={remove.isPending}
        onConfirm={() =>
          deleting &&
          remove.mutate(deleting.id, {
            onSuccess: () => {
              setDeleting(null);
              toast.success(t("yollash.sources.deleted"));
            },
            onError: (error) => toast.error(errorMessage(error, t("yollash.sources.deleteError"))),
          })
        }
      />
    </Card>
  );
}
