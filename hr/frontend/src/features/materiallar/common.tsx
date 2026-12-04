// Bits both pages share: the language switch, dates, sizes, the lesson status badge.
import { Badge, SegmentedControl, type BadgeTone } from "@/components/ui";
import { HttpError } from "@/lib/http";
import type { LessonRow } from "./api";
import { useLang, useTx, type Lang, type Tx } from "./texts";

export function LangSwitch() {
  const tx = useTx();
  const lang = useLang((s) => s.lang);
  const setLang = useLang((s) => s.setLang);
  return (
    <SegmentedControl<Lang>
      size="sm"
      aria-label="Til / Язык"
      options={[
        { value: "uz", label: tx("lang.uz") },
        { value: "ru", label: tx("lang.ru") },
      ]}
      value={lang}
      onValueChange={setLang}
    />
  );
}

export function formatDate(iso: string | null, withTime = false): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  const pad = (n: number) => String(n).padStart(2, "0");
  const day = `${pad(d.getDate())}.${pad(d.getMonth() + 1)}.${d.getFullYear()}`;
  return withTime ? `${day} ${pad(d.getHours())}:${pad(d.getMinutes())}` : day;
}

export function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

export function formatMinutes(tx: Tx, minutes: number): string {
  return minutes % 60 === 0 ? tx("common.hours", { n: minutes / 60 }) : tx("common.minutes", { n: minutes });
}

export function errorText(tx: Tx, err: unknown): string {
  if (err instanceof HttpError) return err.message;
  return err instanceof Error ? err.message : tx("common.error");
}

const STATUS_TONE: Record<string, BadgeTone> = { waiting: "neutral", active: "info", testing: "violet", done: "success", cancelled: "neutral" };

/** Status of a lesson: done shows the code's verdict (passed / weak), waiting shows why it waits. */
export function LessonStatusBadge({ row }: { row: LessonRow }) {
  const tx = useTx();
  if (row.status === "done") {
    if (row.score === null) return <Badge tone="warn">{tx("problem.test.not_made")}</Badge>;
    return <Badge tone={row.weak ? "danger" : "success"}>{tx(row.weak ? "score.weak" : "score.passed")}</Badge>;
  }
  const text = tx(`status.${row.status}` as Parameters<Tx>[0]);
  return (
    <span className="inline-flex flex-col gap-1">
      <Badge tone={STATUS_TONE[row.status] ?? "neutral"}>{text}</Badge>
      {row.status === "waiting" && row.waitingReason ? (
        <span className="text-xs text-ink-2">{tx(`reason.${row.waitingReason}` as Parameters<Tx>[0])}</span>
      ) : null}
    </span>
  );
}
