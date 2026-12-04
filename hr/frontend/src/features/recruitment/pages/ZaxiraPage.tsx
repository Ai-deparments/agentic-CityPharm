import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { ExternalLink, Pencil, Plus, UserPlus } from "lucide-react";
import { toast } from "sonner";
import { HttpError } from "@/lib/http";
import { formatDate, formatDateTime, formatInteger } from "@/lib/format";
import { useLocaleStore, useT } from "@/i18n";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { Input, Textarea } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/misc";
import { SegmentedControl } from "@/components/ui/segmented-control";
import { Switch } from "@/components/ui/switch";
import { EmptyState } from "@/components/shared/empty-state";
import { Page, PageHeader } from "@/components/shared/page";
import { useJobs } from "../api/hooks";
import {
  useMatches,
  useProfile,
  useProfiles,
  useReadManual,
  useReserveSettings,
  useSaveManual,
  useSaveProfile,
  useSaveReserveSettings,
  type ParsedResume,
  type ReserveProfile,
  type ReserveProfileInput,
  type ReserveSettings,
  type SiteInfo,
} from "../api/zaxira-api";
import { LoadError } from "../components/yollash-ui";

// Large and plain on purpose: an older HR person works here (the owner, 04.12). Full pages, no modals.
const big = "text-base leading-7";
const label = "text-base font-semibold text-ink";

function useLang(): "uz" | "ru" {
  const locale = useLocaleStore((s) => s.locale);
  return locale === "ru" ? "ru" : "uz";
}

const money = (v: number | null) => (v == null ? "" : formatInteger(v));

function rangeText(lo: number | null, hi: number | null, unit: (v: string) => string): string {
  if (lo == null && hi == null) return "";
  if (lo != null && hi != null) return unit(`${money(lo)}–${money(hi)}`);
  return unit(lo != null ? `${money(lo)}+` : `≤ ${money(hi)}`);
}

/* ---------- Ishga qabul → Zaxira saytlardan ---------- */

type Tab = "reserve" | "open";

export function ZaxiraPage() {
  const t = useT();
  const navigate = useNavigate();
  const [tab, setTab] = useState<Tab>("reserve");
  return (
    <Page>
      <PageHeader
        title={t("zaxira.title")}
        subtitle={t("zaxira.subtitle")}
        actions={
          <>
            <Button variant="secondary" size="lg" leadingIcon={<UserPlus />} onClick={() => navigate("/recruitment/zaxira/add")}>
              {t("zaxira.addResume")}
            </Button>
            <Button size="lg" leadingIcon={<Plus />} onClick={() => navigate("/recruitment/zaxira/new")}>
              {t("zaxira.add")}
            </Button>
          </>
        }
      />
      <SegmentedControl<Tab>
        aria-label={t("zaxira.title")}
        value={tab}
        onValueChange={setTab}
        options={[
          { value: "reserve", label: t("zaxira.tab.reserve") },
          { value: "open", label: t("zaxira.tab.open") },
        ]}
        className="self-start"
      />
      {tab === "reserve" ? <ReserveProfiles /> : <OpenJobs />}
      <SettingsBlock />
    </Page>
  );
}

function ReserveProfiles() {
  const t = useT();
  const navigate = useNavigate();
  const profiles = useProfiles();
  const save = useSaveProfile();
  if (profiles.isError) return <Card className="p-8"><LoadError error={profiles.error} onRetry={() => void profiles.refetch()} /></Card>;
  if (!profiles.data) return <Card className="flex flex-col gap-4 p-8" aria-busy><Skeleton className="h-6 w-56" /><Skeleton shape="block" className="h-24 w-full" /></Card>;
  const rows = profiles.data.items;
  if (rows.length === 0)
    return (
      <EmptyState
        framed
        title={t("zaxira.empty.title")}
        description={t("zaxira.empty.text")}
        action={<Button size="lg" leadingIcon={<Plus />} onClick={() => navigate("/recruitment/zaxira/new")}>{t("zaxira.add")}</Button>}
      />
    );
  return (
    <ul className="flex flex-col gap-4">
      {rows.map((p) => (
        <li key={p.id}>
          <ProfileRow
            profile={p}
            pending={save.isPending && save.variables?.id === p.id}
            onToggle={() =>
              save.mutate({ id: p.id, input: { enabled: !p.enabled } }, { onError: () => toast.error(t("zaxira.saveError")) })
            }
          />
        </li>
      ))}
    </ul>
  );
}

function ProfileRow({ profile: p, pending, onToggle }: { profile: ReserveProfile; pending: boolean; onToggle: () => void }) {
  const t = useT();
  const exp = rangeText(p.experienceMin, p.experienceMax, (v) => t("zaxira.years", { v }));
  const pay = rangeText(p.salaryFrom, p.salaryTo, (v) => v);
  const place = [p.city, p.district].filter(Boolean).join(", ") || t("zaxira.city.any");
  return (
    <Card className={`flex flex-col gap-4 p-6 md:flex-row md:items-center md:justify-between ${p.enabled ? "" : "opacity-70"}`}>
      <div className="flex min-w-0 flex-col gap-2">
        <div className="flex flex-wrap items-center gap-3">
          <Link to={`/recruitment/zaxira/${p.id}`} className="text-xl font-bold text-ink hover:underline">
            {p.title}
          </Link>
          <Badge tone={p.enabled ? "success" : "neutral"} variant="tinted" size="lg" caps={false}>
            {p.enabled ? t("zaxira.on") : t("zaxira.off")}
          </Badge>
        </div>
        <p className={`${big} text-ink-2`}>
          {place} · {exp ? t("zaxira.exp", { v: exp }) : t("zaxira.exp.any")} · {pay ? t("zaxira.pay", { v: pay }) : t("zaxira.pay.any")}
        </p>
        {p.keywords ? <p className={`${big} text-ink-2`}>{p.keywords}</p> : null}
        {p.fits != null ? <p className="text-base font-semibold text-brand">{t("zaxira.fits", { n: p.fits })}</p> : null}
      </div>
      <div className="flex shrink-0 flex-wrap gap-3">
        <Button variant="secondary" size="lg" leadingIcon={<Pencil />} asChild>
          <Link to={`/recruitment/zaxira/${p.id}`}>{t("zaxira.edit")}</Link>
        </Button>
        <Button variant={p.enabled ? "secondary" : "primary"} size="lg" loading={pending} onClick={onToggle}>
          {p.enabled ? t("zaxira.turnOff") : t("zaxira.turnOn")}
        </Button>
      </div>
    </Card>
  );
}

function OpenJobs() {
  const t = useT();
  const jobs = useJobs();
  const open = (jobs.data ?? []).filter((j) => j.status === "ACTIVE");
  return (
    <Card className="flex flex-col gap-4 p-6">
      <p className={`${big} text-ink-2`}>{t("zaxira.open.text")}</p>
      {jobs.isLoading ? (
        <Skeleton shape="block" className="h-20 w-full" />
      ) : open.length === 0 ? (
        <p className={big}>{t("zaxira.open.none")}</p>
      ) : (
        <ul className="flex flex-col divide-y divide-line">
          {open.map((j) => (
            <li key={j.id} className="flex items-center justify-between gap-4 py-3">
              <Link to={`/recruitment/jobs/${j.id}`} className="text-lg font-semibold text-ink hover:underline">{j.title}</Link>
              <span className="text-base text-ink-2">{j.candidateCount}</span>
            </li>
          ))}
        </ul>
      )}
      <Button variant="secondary" size="lg" className="self-start" asChild>
        <Link to="/recruitment/jobs">{t("zaxira.open.go")}</Link>
      </Button>
    </Card>
  );
}

/* ---------- the digest and the sources ---------- */

function SettingsBlock() {
  const settings = useReserveSettings();
  if (settings.isError) return <Card className="p-8"><LoadError error={settings.error} onRetry={() => void settings.refetch()} /></Card>;
  if (!settings.data) return <Card className="p-8" aria-busy><Skeleton shape="block" className="h-40 w-full" /></Card>;
  return (
    <>
      <DigestCard key={`${settings.data.digestAt}-${settings.data.digestSize}-${settings.data.digestOn}`} settings={settings.data} />
      <SourcesCard settings={settings.data} />
      <NotAllowedCard settings={settings.data} />
    </>
  );
}

function DigestCard({ settings }: { settings: ReserveSettings }) {
  const t = useT();
  const save = useSaveReserveSettings();
  const [on, setOn] = useState(settings.digestOn);
  const [at, setAt] = useState(settings.digestAt);
  const [size, setSize] = useState(String(settings.digestSize));
  const [min, setMin] = useState(String(settings.digestMinScore));
  const [days, setDays] = useState(String(settings.reserveDays));
  const submit = () =>
    save.mutate(
      { digestOn: on, digestAt: at, digestSize: Number(size), digestMinScore: Number(min), reserveDays: Number(days) },
      { onSuccess: () => toast.success(t("zaxira.saved")), onError: () => toast.error(t("zaxira.saveError")) },
    );
  return (
    <Card className="flex flex-col gap-6 p-6 md:p-8">
      <CardHeader title={t("zaxira.digest.title")} description={<span className={big}>{t("zaxira.digest.text")}</span>} />
      <Switch checked={on} onCheckedChange={setOn} label={<span className={label}>{t("zaxira.digest.on")}</span>} labelSide="right" />
      <div className="grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-4">
        <Field label={<span className={label}>{t("zaxira.digest.at")}</span>}>
          <Input size="lg" type="time" value={at} onChange={(e) => setAt(e.target.value)} />
        </Field>
        <Field label={<span className={label}>{t("zaxira.digest.size")}</span>}>
          <Input size="lg" type="number" min={1} max={10} value={size} onChange={(e) => setSize(e.target.value)} />
        </Field>
        <Field label={<span className={label}>{t("zaxira.digest.min")}</span>}>
          <Input size="lg" type="number" min={0} max={100} value={min} onChange={(e) => setMin(e.target.value)} />
        </Field>
        <Field label={<span className={label}>{t("zaxira.digest.days")}</span>}>
          <Input size="lg" type="number" min={7} max={730} value={days} onChange={(e) => setDays(e.target.value)} />
        </Field>
      </div>
      <div className="flex flex-wrap items-center gap-4">
        <Button size="lg" loading={save.isPending} onClick={submit}>{t("zaxira.form.save")}</Button>
        {settings.digestLastDay ? <span className="text-base text-ink-2">{t("zaxira.digest.last", { v: formatDate(settings.digestLastDay) })}</span> : null}
      </div>
    </Card>
  );
}

function SourcesCard({ settings }: { settings: ReserveSettings }) {
  const t = useT();
  return (
    <Card className="flex flex-col gap-6 p-6 md:p-8">
      <CardHeader title={t("zaxira.sources.title")} description={<span className={big}>{t("zaxira.sources.text")}</span>} />
      <ul className="flex flex-col divide-y divide-line">
        {settings.sites.map((site) => (
          <li key={site.key} className="py-5 first:pt-0 last:pb-0">
            <SourceRow site={site} />
          </li>
        ))}
      </ul>
      <p className="text-base text-ink-2">{settings.proxy ? t("zaxira.sources.proxy.on") : t("zaxira.sources.proxy.off")}</p>
    </Card>
  );
}

function SourceRow({ site }: { site: SiteInfo }) {
  const t = useT();
  const lang = useLang();
  const save = useSaveReserveSettings();
  const [limit, setLimit] = useState(site.dayLimit == null ? "" : String(site.dayLimit));
  const [channels, setChannels] = useState(site.channels);
  const send = (item: { enabled?: boolean; dayLimit?: number | null; channels?: string }) =>
    save.mutate({ sites: [{ key: site.key, ...item }] }, {
      onSuccess: () => toast.success(t("zaxira.saved")),
      onError: (e) => toast.error(e instanceof HttpError ? `${t("zaxira.saveError")}: ${Object.values(e.fields).join(", ") || e.message}` : t("zaxira.saveError")),
    });
  const how = t(`zaxira.sources.how.${site.how}` as "zaxira.sources.how.api");
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex flex-wrap items-center gap-3">
          <span className="text-xl font-bold text-ink">{site.title}</span>
          <Badge tone="neutral" variant="tinted" size="lg" caps={false}>{how}</Badge>
        </div>
        {site.always ? (
          <Badge tone="success" variant="tinted" size="lg" caps={false}>{t("zaxira.sources.always")}</Badge>
        ) : (
          <Switch
            checked={site.enabled}
            disabled={save.isPending}
            onCheckedChange={(on) => send({ enabled: on })}
            label={<span className={label}>{site.enabled ? t("zaxira.on") : t("zaxira.off")}</span>}
            aria-label={site.title}
          />
        )}
      </div>
      <p className={`${big} text-ink-2`}>{site.about[lang]}</p>
      {site.warn ? <Alert tone="warn" title={t("zaxira.sources.warnTitle")}>{t("zaxira.sources.warnText")}</Alert> : null}
      {site.hardCap > 0 ? (
        <div className="flex flex-wrap items-end gap-3">
          <Field label={<span className={label}>{t("zaxira.sources.limit", { n: site.hardCap })}</span>} className="w-full max-w-xs">
            <Input size="lg" type="number" min={0} max={site.hardCap} placeholder={String(site.defaultLimit ?? "")} value={limit} onChange={(e) => setLimit(e.target.value)} />
          </Field>
          <Button variant="secondary" size="lg" onClick={() => send({ dayLimit: limit === "" ? null : Number(limit) })}>{t("zaxira.form.save")}</Button>
        </div>
      ) : null}
      {site.key === "telegram" ? (
        <div className="flex flex-col gap-3">
          <Field label={<span className={label}>{t("zaxira.sources.channels")}</span>}>
            <Textarea rows={4} className="text-base" value={channels} onChange={(e) => setChannels(e.target.value)} placeholder={"@rezyume_uz\nt.me/ish_qidiraman"} />
          </Field>
          <Button variant="secondary" size="lg" className="self-start" onClick={() => send({ channels })}>{t("zaxira.form.save")}</Button>
        </div>
      ) : null}
      {!site.always ? (
        <div className="flex flex-col gap-1 text-base text-ink-2">
          {site.pausedUntil ? <span className="font-semibold text-danger">{t("zaxira.sources.paused", { v: formatDate(site.pausedUntil) })}</span> : null}
          <span>{site.lastRunAt ? t("zaxira.sources.last", { v: `${formatDateTime(site.lastRunAt)} — ${site.lastResult}` }) : t("zaxira.sources.never")}</span>
          {site.hardCap > 0 ? <span>{t("zaxira.sources.today", { n: site.requestsToday })}</span> : null}
        </div>
      ) : null}
    </div>
  );
}

function NotAllowedCard({ settings }: { settings: ReserveSettings }) {
  const t = useT();
  const lang = useLang();
  if (!settings.notAllowed.length) return null;
  return (
    <Card className="flex flex-col gap-6 p-6 md:p-8">
      <CardHeader title={t("zaxira.no.title")} description={<span className={big}>{t("zaxira.no.text")}</span>} />
      <ul className="flex flex-col divide-y divide-line">
        {settings.notAllowed.map((s) => (
          <li key={s.key} className="flex flex-col gap-1.5 py-4 first:pt-0 last:pb-0">
            <span className="text-lg font-bold text-ink">{s.title}</span>
            <span className={`${big} text-ink-2`}>{s.why[lang]}</span>
            <span className={`${big} text-ink`}>{t("zaxira.no.way", { v: s.way[lang] })}</span>
          </li>
        ))}
      </ul>
    </Card>
  );
}

/* ---------- a «Zaxira uchun» vacancy: a full page ---------- */

interface FormState {
  title: string;
  city: string;
  district: string;
  experienceMin: string;
  experienceMax: string;
  salaryFrom: string;
  salaryTo: string;
  keywords: string;
  mustHave: string;
  note: string;
  enabled: boolean;
}

const EMPTY: FormState = { title: "", city: "", district: "", experienceMin: "", experienceMax: "", salaryFrom: "", salaryTo: "", keywords: "", mustHave: "", note: "", enabled: true };

const toForm = (p: ReserveProfile): FormState => ({
  title: p.title, city: p.city, district: p.district, keywords: p.keywords, mustHave: p.mustHave, note: p.note, enabled: p.enabled,
  experienceMin: p.experienceMin == null ? "" : String(p.experienceMin), experienceMax: p.experienceMax == null ? "" : String(p.experienceMax),
  salaryFrom: p.salaryFrom == null ? "" : String(p.salaryFrom), salaryTo: p.salaryTo == null ? "" : String(p.salaryTo),
});

const num = (v: string) => (v.trim() === "" ? null : Number(v.replace(/\s/g, "")));

export function ZaxiraFormPage() {
  const { profileId } = useParams();
  const id = profileId && /^\d+$/.test(profileId) ? Number(profileId) : null;
  const profile = useProfile(id);
  const t = useT();
  if (id !== null && profile.isError) return <Page><LoadError error={profile.error} onRetry={() => void profile.refetch()} /></Page>;
  if (id !== null && !profile.data) return <Page aria-busy><Skeleton shape="block" className="h-96 w-full" /></Page>;
  return (
    <Page>
      <PageHeader title={id ? t("zaxira.form.edit") : t("zaxira.form.new")} subtitle={t("zaxira.form.hint")} backTo="/recruitment/zaxira" />
      <ProfileForm key={id ?? "new"} id={id} initial={profile.data ? toForm(profile.data) : EMPTY} />
      {id ? <Matches id={id} /> : null}
    </Page>
  );
}

function ProfileForm({ id, initial }: { id: number | null; initial: FormState }) {
  const t = useT();
  const navigate = useNavigate();
  const save = useSaveProfile();
  const [f, setF] = useState<FormState>(initial);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const set = (k: keyof FormState) => (e: { target: { value: string } }) => setF((s) => ({ ...s, [k]: e.target.value }));
  const submit = () => {
    const input: ReserveProfileInput = {
      title: f.title, city: f.city, district: f.district, keywords: f.keywords, mustHave: f.mustHave, note: f.note, enabled: f.enabled,
      experienceMin: num(f.experienceMin), experienceMax: num(f.experienceMax), salaryFrom: num(f.salaryFrom), salaryTo: num(f.salaryTo),
    };
    save.mutate({ id, input }, {
      onSuccess: (p) => {
        toast.success(t("zaxira.form.saved"));
        setErrors({});
        if (!id) navigate(`/recruitment/zaxira/${p.id}`, { replace: true });
      },
      onError: (e) => {
        setErrors(e instanceof HttpError ? e.fields : {});
        toast.error(t("zaxira.form.error"));
      },
    });
  };
  const field = (k: keyof FormState, labelKey: Parameters<typeof t>[0], extra: { hint?: string; type?: string; required?: boolean } = {}) => (
    <Field label={<span className={label}>{t(labelKey)}</span>} required={extra.required} hint={extra.hint} error={errors[k]}>
      <Input size="lg" className="text-base" type={extra.type ?? "text"} inputMode={extra.type === "number" ? "numeric" : undefined} value={f[k] as string} onChange={set(k)} />
    </Field>
  );
  return (
    <Card className="flex flex-col gap-6 p-6 md:p-8">
      {field("title", "zaxira.form.title", { hint: t("zaxira.form.titleHint"), required: true })}
      <div className="grid grid-cols-1 gap-5 md:grid-cols-2">
        {field("city", "zaxira.form.city")}
        {field("district", "zaxira.form.district")}
        {field("experienceMin", "zaxira.form.expMin", { type: "number" })}
        {field("experienceMax", "zaxira.form.expMax", { type: "number" })}
        {field("salaryFrom", "zaxira.form.payFrom", { type: "number" })}
        {field("salaryTo", "zaxira.form.payTo", { type: "number" })}
      </div>
      {field("keywords", "zaxira.form.keywords", { hint: t("zaxira.form.keywordsHint") })}
      <Field label={<span className={label}>{t("zaxira.form.must")}</span>} hint={t("zaxira.form.mustHint")} error={errors.mustHave}>
        <Textarea rows={3} className="text-base" value={f.mustHave} onChange={set("mustHave")} />
      </Field>
      <Field label={<span className={label}>{t("zaxira.form.note")}</span>}>
        <Textarea rows={2} className="text-base" value={f.note} onChange={set("note")} />
      </Field>
      <Switch checked={f.enabled} onCheckedChange={(on) => setF((s) => ({ ...s, enabled: on }))} label={<span className={label}>{t("zaxira.form.enabled")}</span>} labelSide="right" />
      <div className="flex flex-wrap gap-4">
        <Button size="lg" loading={save.isPending} onClick={submit} disabled={f.title.trim().length < 2}>{t("zaxira.form.save")}</Button>
        <Button size="lg" variant="secondary" onClick={() => navigate("/recruitment/zaxira")}>{t("zaxira.form.back")}</Button>
      </div>
    </Card>
  );
}

function Matches({ id }: { id: number }) {
  const t = useT();
  const lang = useLang();
  const matches = useMatches(id);
  return (
    <Card className="flex flex-col gap-5 p-6 md:p-8">
      <CardHeader title={t("zaxira.matches.title")} />
      {!matches.data ? (
        <Skeleton shape="block" className="h-24 w-full" />
      ) : matches.data.items.length === 0 ? (
        <p className={big}>{t("zaxira.matches.none")}</p>
      ) : (
        <ul className="flex flex-col divide-y divide-line">
          {matches.data.items.map((m) => (
            <li key={m.id} className="flex flex-col gap-2 py-4 first:pt-0 last:pb-0">
              <div className="flex flex-wrap items-center gap-3">
                <span className="text-lg font-bold text-ink">{m.name || m.headline}</span>
                <Badge tone="info" variant="tinted" size="lg" caps={false}>{t("zaxira.matches.score", { n: m.score })}</Badge>
                {m.offered ? <Badge tone="neutral" variant="tinted" caps={false}>{t("zaxira.matches.offered")}</Badge> : null}
              </div>
              <span className={`${big} text-ink-2`}>{[m.headline, m.city].filter(Boolean).join(" · ")}</span>
              <span className={`${big} text-ink`}>{lang === "ru" ? m.whyRu : m.why}</span>
              <div className="flex flex-wrap items-center gap-4 text-base">
                {m.from ? <span className="text-ink-2">{t("zaxira.matches.from", { v: m.from })}</span> : null}
                {m.url ? (
                  <a href={m.url} target="_blank" rel="noreferrer noopener" className="inline-flex items-center gap-1.5 font-semibold text-brand hover:underline">
                    {t("zaxira.matches.open")} <ExternalLink className="size-4" aria-hidden />
                  </a>
                ) : null}
                <Link to={`/recruitment/card/${m.id}`} className="font-semibold text-brand hover:underline">{t("zaxira.matches.card")}</Link>
              </div>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

/* ---------- «Zaxiraga qoʻshish»: a resume HR opened anywhere ---------- */

type Draft = Record<keyof ParsedResume, string>;
const toDraft = (p: ParsedResume): Draft => ({
  title: p.title ?? "", name: p.name ?? "", city: p.city ?? "", district: p.district ?? "",
  experienceYears: p.experienceYears == null ? "" : String(p.experienceYears), salary: p.salary == null ? "" : String(p.salary),
  skills: p.skills ?? "", phone: p.phone ?? "", telegram: p.telegram ?? "",
});

export function ZaxiraAddPage() {
  const t = useT();
  const [params] = useSearchParams();
  const [url, setUrl] = useState(params.get("u") ?? "");
  const [text, setText] = useState(params.get("t") ?? "");
  const [draft, setDraft] = useState<Draft | null>(null);
  const read = useReadManual();
  const save = useSaveManual();
  const doRead = () => read.mutate({ url, text }, {
    onSuccess: (out) => setDraft(toDraft(out.parsed)),
    onError: (e) => toast.error(e instanceof HttpError ? Object.values(e.fields).join(", ") || e.message : t("zaxira.saveError")),
  });
  const doSave = () => draft && save.mutate({ url, text, fields: draft }, {
    onSuccess: (out) => {
      toast.success(t(`zaxira.manual.${out.outcome}` as "zaxira.manual.new"));
      if (out.outcome !== "skipped") { setDraft(null); setUrl(""); setText(""); }
    },
    onError: () => toast.error(t("zaxira.saveError")),
  });
  const set = (k: keyof Draft) => (e: { target: { value: string } }) => setDraft((d) => (d ? { ...d, [k]: e.target.value } : d));
  const box = (k: keyof Draft, labelKey: Parameters<typeof t>[0]) => (
    <Field label={<span className={label}>{t(labelKey)}</span>}>
      <Input size="lg" className="text-base" value={draft?.[k] ?? ""} onChange={set(k)} />
    </Field>
  );
  return (
    <Page>
      <PageHeader title={t("zaxira.manual.title")} subtitle={t("zaxira.manual.text")} backTo="/recruitment/zaxira" />
      <Card className="flex flex-col gap-6 p-6 md:p-8">
        <Field label={<span className={label}>{t("zaxira.manual.url")}</span>}>
          <Input size="lg" className="text-base" type="url" placeholder="https://" value={url} onChange={(e) => setUrl(e.target.value)} />
        </Field>
        <Field label={<span className={label}>{t("zaxira.manual.body")}</span>} hint={t("zaxira.manual.bodyHint")}>
          <Textarea rows={8} className="text-base" value={text} onChange={(e) => setText(e.target.value)} />
        </Field>
        <Button size="lg" className="self-start" loading={read.isPending} disabled={!url.trim() && text.trim().length < 20} onClick={doRead}>
          {t("zaxira.manual.read")}
        </Button>
      </Card>
      {draft ? (
        <Card className="flex flex-col gap-6 p-6 md:p-8">
          <CardHeader title={t("zaxira.manual.check")} />
          <div className="grid grid-cols-1 gap-5 md:grid-cols-2">
            {box("title", "zaxira.form.title")}
            {box("name", "zaxira.manual.name")}
            {box("city", "zaxira.form.city")}
            {box("district", "zaxira.form.district")}
            {box("experienceYears", "zaxira.manual.exp")}
            {box("salary", "zaxira.manual.salary")}
            {box("phone", "zaxira.manual.phone")}
            {box("telegram", "zaxira.manual.telegram")}
          </div>
          {box("skills", "zaxira.manual.skills")}
          <Button size="lg" className="self-start" loading={save.isPending} disabled={(draft.title ?? "").trim().length < 2} onClick={doSave}>
            {t("zaxira.manual.save")}
          </Button>
        </Card>
      ) : null}
      <Bookmarklet />
    </Page>
  );
}

function Bookmarklet() {
  const t = useT();
  const ref = useRef<HTMLAnchorElement>(null);
  const code = useMemo(() => {
    const target = `${window.location.origin}/recruitment/zaxira/add`;
    // the page HR is on and the text they selected (no more than the URL can carry) open this page in a new tab
    return `javascript:(function(){var s=String(window.getSelection()||'').slice(0,6000);window.open('${target}?u='+encodeURIComponent(location.href)+'&t='+encodeURIComponent(s),'_blank');})();`;
  }, []);
  // React refuses javascript: in href; the link is set on the element itself
  useEffect(() => { ref.current?.setAttribute("href", code); }, [code]);
  return (
    <Card className="flex flex-col gap-4 p-6 md:p-8">
      <CardHeader title={t("zaxira.manual.bookmark")} />
      <p className={`${big} text-ink-2`}>{t("zaxira.manual.bookmarkText")}</p>
      <a ref={ref} className="self-start rounded-control border-2 border-dashed border-brand px-6 py-3 text-lg font-bold text-brand" onClick={(e) => e.preventDefault()} draggable>
        {t("zaxira.manual.bookmarkLink")}
      </a>
    </Card>
  );
}

