import { useEffect, useMemo, useState, type ReactNode } from "react";
import { Check, Download, Mail, Pencil, Phone, Send } from "lucide-react";
import { toast } from "sonner";
import { employeeById } from "@/data/people";
import { formatDate } from "@/lib/format";
import { cn } from "@/lib/cn";
import { Avatar } from "@/components/ui/avatar";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/dialog";
import { Drawer } from "@/components/ui/drawer";
import { Field } from "@/components/ui/field";
import { IconButton } from "@/components/ui/icon-button";
import { Textarea } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/misc";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { EmptyState } from "@/components/shared/empty-state";
import { KeyValueGrid } from "@/components/shared/key-value-grid";
import { RichTextContent, RichTextEditor } from "@/components/shared/rich-text-editor";
import { t, tEnum, useT } from "@/i18n";
import { useActivities, useAddComment, useCandidate, useJob, useMoveCandidate, useStages, useSubmitEvaluation, useTags } from "../api/hooks";
import { candidateName, RATING_META, type Candidate, type Rating, type Stage } from "../data/types";
import { actorName, htmlToText, stageName, stageTone, timeAgo } from "../data/helpers";
import { HttpError } from "@/lib/http";
import { CARD_LIVE_MS, useCardLive } from "../api/yollash-hooks";
import { ActivityFeed } from "./ActivityFeed";
import { RecruiterTalk } from "./RecruiterTalk";
import { NowContacts, NowDuplicates, NowInviteBlock, NowLine, NowOpinionBlock, NowQuestions } from "./RecruiterNow";
import { AiRatingBadge, telegramHref } from "./yollash-ui";
import { StageDropdown } from "./StageDropdown";
import { saveCandidateFile } from "./candidate-files";

type Tab = "profile" | "email" | "evaluation" | "comments" | "activity";
const TABS: { value: Tab; label: string }[] = [
  { value: "profile", label: t("recruitment.drawer.tab.profile") },
  { value: "email", label: t("recruitment.drawer.tab.email") },
  { value: "evaluation", label: t("recruitment.drawer.tab.evaluation") },
  { value: "comments", label: t("recruitment.drawer.tab.comments") },
  { value: "activity", label: t("recruitment.drawer.tab.activity") },
];

export interface CandidateDrawerProps {
  candidateId: string | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onSendEmail: (candidate: Candidate) => void;
  initialTab?: Tab;
}

/** Candidate detail drawer (frames 63, 65): portrait, name + stage badge, job, contacts, "Move To", and five tabs. */
export function CandidateDrawer({ candidateId, open, onOpenChange, onSendEmail, initialTab = "profile" }: CandidateDrawerProps) {
  const t = useT();
  const candidate = useCandidate(candidateId);
  const stages = useStages();
  const job = useJob(candidate.data?.jobId);
  const move = useMoveCandidate();
  const live = useCardLive(open ? candidateId : null); // the Telegram in the header (01.12); the same query as the first tab
  const tgName = live.data?.contacts.telegramUsername ?? "";
  const tgHref = tgName ? telegramHref(tgName) : null;
  const [tab, setTab] = useState<Tab>(initialTab);
  const [rejecting, setRejecting] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const [evalDraft, setEvalDraft] = useState<EvaluationDraft>(() => draftFor(undefined));

  useEffect(() => {
    if (open) setTab(initialTab);
  }, [open, candidateId, initialTab]);

  const c = candidate.data;
  const draftKey = `${c?.id ?? ""}:${c?.rating ?? ""}:${c?.evaluationNote ?? ""}`;
  useEffect(() => setEvalDraft(draftFor(c)), [draftKey]); // eslint-disable-line react-hooks/exhaustive-deps
  const stageList = stages.data ?? [];
  const stage = stageList.find((s) => s.id === c?.stageId);

  const doMove = (stageId: string, why?: string) => {
    if (!c) return;
    move.mutate(
      { id: c.id, toStageId: stageId, reason: why },
      {
        onSuccess: () => toast.success(t("recruitment.candidate.moved", { name: candidateName(c), stage: stageName(stageList, stageId) })),
        onError: () => toast.error(t("recruitment.candidate.moveError")),
      },
    );
  };

  const header = c ? (
    <div className="pb-1">
      <Avatar name={candidateName(c)} tint={c.avatarTint} size="2xl" className="[&>span]:size-[104px] [&>span]:text-[32px]" />
      <div className="mt-5 flex items-center gap-4">
        <h2 className="truncate text-[28px] font-bold leading-9 text-ink">{candidateName(c)}</h2>
        <Badge tone={stageTone(stage)}>{stage?.name ?? "-"}</Badge>
      </div>
      <div className="mt-1.5 text-sm font-medium text-ink-2">{job.data?.title ?? <Skeleton className="inline-block h-3 w-24 align-middle" />}</div>
      <div className="mt-4 flex items-end justify-between gap-6">
        <div className="flex flex-col gap-2.5 text-sm font-medium text-ink">
          <span className="inline-flex items-center gap-3">
            <Mail className="size-[18px] text-ink-3" strokeWidth={1.75} aria-hidden />
            <a href={`mailto:${c.email}`} className="rounded-sm hover:text-brand">
              {c.email}
            </a>
          </span>
          <span className="inline-flex items-center gap-3">
            <Phone className="size-[18px] text-ink-3" strokeWidth={1.75} aria-hidden />
            {c.phone}
          </span>
          {tgName ? (
            <span className="inline-flex items-center gap-3">
              <Send className="size-[18px] text-ink-3" strokeWidth={1.75} aria-hidden />
              {tgHref ? (
                <a href={tgHref} target="_blank" rel="noopener noreferrer" className="rounded-sm hover:text-brand">
                  @{tgName}
                </a>
              ) : (
                `@${tgName}`
              )}
            </span>
          ) : null}
        </div>
        <StageDropdown
          variant="button"
          stages={stageList}
          value={c.stageId}
          candidateName={candidateName(c)}
          disabled={move.isPending}
          onChange={(stageId) => (stageId === "st-rejected" ? setRejecting(stageId) : doMove(stageId))}
        />
      </div>
      <Tabs value={tab} onValueChange={setTab} className="mt-6">
        <TabsList>
          {TABS.map((t) => (
            <TabsTrigger key={t.value} value={t.value} className="min-w-0 px-5">
              {t.label}
            </TabsTrigger>
          ))}
        </TabsList>
      </Tabs>
    </div>
  ) : (
    <div className="pb-1" aria-busy>
      <Skeleton shape="circle" className="size-[104px]" />
      <Skeleton className="mt-6 h-6 w-56" />
      <Skeleton className="mt-3 h-3.5 w-28" />
      <Skeleton className="mt-6 h-3.5 w-44" />
      <Skeleton className="mt-3 h-3.5 w-36" />
      <Skeleton className="mt-8 h-9 w-full" />
    </div>
  );

  return (
    <>
      <Drawer
        open={open}
        onOpenChange={onOpenChange}
        size="lg"
        title={<span className="sr-only">{c ? candidateName(c) : t("recruitment.candidate.fallbackTitle")}</span>}
        subheader={header}
        footer={c && tab === "evaluation" ? <EvaluationFooter candidate={c} draft={evalDraft} onSubmitted={() => setEvalDraft((d) => ({ ...d, editing: false }))} /> : undefined}
      >
        {c ? (
          <div key={tab} className="animate-fade-in">
            {tab === "profile" ? <ProfileTab candidate={c} stages={stageList} jobTitle={job.data?.title ?? "-"} /> : null}
            {tab === "email" ? <EmailTab candidate={c} onSend={() => onSendEmail(c)} /> : null}
            {tab === "evaluation" ? <EvaluationTab draft={evalDraft} onChange={setEvalDraft} /> : null}
            {tab === "comments" ? <CommentsTab candidate={c} /> : null}
            {tab === "activity" ? <ActivityTab candidate={c} stages={stageList} /> : null}
          </div>
        ) : null}
      </Drawer>

      <Modal
        open={Boolean(rejecting)}
        onOpenChange={(next) => !next && setRejecting(null)}
        title={t("recruitment.drawer.rejectTitle")}
        description={t("recruitment.drawer.rejectDescription")}
        onSubmit={(event) => {
          event.preventDefault();
          if (rejecting) doMove(rejecting, reason.trim() || undefined);
          setRejecting(null);
          setReason("");
        }}
        footer={
          <>
            <Button variant="secondary" onClick={() => setRejecting(null)}>
              {t("common.action.cancel")}
            </Button>
            <Button type="submit" variant="danger">
              {t("common.action.reject")}
            </Button>
          </>
        }
      >
        <Field label={t("recruitment.drawer.reason")}>
          <Textarea rows={3} placeholder={t("recruitment.drawer.reasonPlaceholder")} value={reason} onChange={(event) => setReason(event.target.value)} />
        </Field>
      </Modal>
    </>
  );
}

/* ---------- Profile (no reference frame: a KeyValueGrid of the candidate record) ---------- */

function ProfileTab({ candidate, stages, jobTitle }: { candidate: Candidate; stages: readonly Stage[]; jobTitle: string }) {
  const t = useT();
  const sources = useTags("SOURCE");
  const tags = useTags("TAG");
  const source = sources.data?.find((s) => s.id === candidate.sourceId)?.name;
  const tagNames = (tags.data ?? []).filter((t) => candidate.tagIds.includes(t.id)).map((t) => t.name);
  return (
    <div className="flex flex-col gap-8">
      <RecruiterNowSection candidateId={candidate.id} />
      <KeyValueGrid
        labelWidth={140}
        items={[
          { label: t("common.label.fullName"), value: candidateName(candidate) },
          { label: t("recruitment.profile.appliedFor"), value: jobTitle },
          { label: t("common.label.email"), value: candidate.email },
          { label: t("common.label.phone"), value: candidate.phone },
          { label: t("recruitment.profile.currentStage"), value: stageName(stages, candidate.stageId) },
          { label: t("common.label.createdDate"), value: formatDate(candidate.createdAt) },
          { label: t("recruitment.profile.source"), value: source ?? "-" },
          { label: t("recruitment.profile.tags"), value: tagNames.length ? tagNames.join(", ") : "-" },
        ]}
      />
      <section>
        <h3 className="text-base font-semibold text-ink">{t("recruitment.profile.documents")}</h3>
        <ul className="mt-3 flex flex-col gap-2">
          {[
            { label: t("recruitment.profile.cv"), name: candidate.cvName, kind: "cv" as const, kept: candidate.cvKept },
            { label: t("recruitment.profile.photo"), name: candidate.photoName, kind: "photo" as const, kept: candidate.photoKept },
            { label: t("recruitment.profile.attachment"), name: candidate.attachmentName, kind: "attachment" as const, kept: candidate.attachmentKept },
          ].map((doc) => (
            <li key={doc.label} className="flex h-14 items-center justify-between gap-4 rounded-control border border-line px-4 text-sm">
              <span className="font-medium text-ink-2">{doc.label}</span>
              {doc.name ? (
                <span className="flex items-center gap-2 font-semibold text-ink">
                  {doc.name}
                  <IconButton
                    variant="ghost"
                    aria-label={t("recruitment.table.download", { name: doc.name })}
                    disabled={!doc.kept}
                    title={doc.kept ? undefined : t("recruitment.files.notKept")}
                    onClick={() => doc.name && void saveCandidateFile(candidate.id, doc.kind, doc.name)}
                  >
                    <Download />
                  </IconButton>
                </span>
              ) : (
                <span className="font-medium text-ink-3">{t("recruitment.profile.notUploaded")}</span>
              )}
            </li>
          ))}
        </ul>
      </section>
      <section>
        <h3 className="text-base font-semibold text-ink">{t("recruitment.profile.coverLetter")}</h3>
        <p className="mt-3 whitespace-pre-line text-sm font-medium leading-6 text-ink-2">{candidate.coverLetter || t("recruitment.profile.noCoverLetter")}</p>
      </section>
    </div>
  );
}

/* ---------- Everything about the recruiter's work in one place, live (01.12) ---------- */

function Block({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-3">
      <h3 className="text-base font-semibold text-ink">{title}</h3>
      {children}
    </section>
  );
}

/** The first tab's top: where the candidate is, their Telegram and contacts, the live conversation, the interview's
 * questions with their points, the AI's score and the recruiter's opinion, the invitation, the other cards of the same
 * person. Asked again every CARD_LIVE_MS; an account without the recruiting pages' right sees nothing of it. */
function RecruiterNowSection({ candidateId }: { candidateId: string }) {
  const t = useT();
  const live = useCardLive(candidateId);
  if (live.error instanceof HttpError && (live.error.status === 403 || live.error.status === 404)) return null;
  if (live.isError) return <p className="text-sm font-medium text-danger">{t("yollash.now.loadError")}</p>;
  if (!live.data) return <Skeleton className="h-40 w-full" />;
  const now = live.data;
  const graded = now.interview?.questions.some((q) => q.points !== null) ?? false;
  return (
    <div className="flex flex-col gap-7 rounded-card border border-line p-5">
      <section className="flex flex-col gap-2">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h3 className="text-base font-semibold text-ink">{t("yollash.now.title")}</h3>
          <span className="text-xs font-medium text-ink-3">{t("yollash.now.subtitle", { seconds: Math.round(CARD_LIVE_MS / 1000) })}</span>
        </div>
        <NowLine now={now} />
      </section>
      <NowDuplicates now={now} />
      <Block title={t("yollash.now.contacts")}>
        <NowContacts now={now} candidateId={now.id} />
      </Block>
      {now.invite ? (
        <Block title={t("yollash.now.invite")}>
          <NowInviteBlock invite={now.invite} />
        </Block>
      ) : null}
      <Block title={t("yollash.talk.title")}>
        <RecruiterTalk card={{ origin: now.origin ?? "MANUAL", outreach: now.outreach, dialog: now.dialog }} />
      </Block>
      {now.interview ? (
        <Block title={t("yollash.now.interview")}>
          <NowQuestions interview={now.interview} />
        </Block>
      ) : null}
      <Block title={t("yollash.now.score")}>
        <div className="flex flex-wrap items-center gap-3">
          <p className="text-2xl font-bold tabular-nums text-ink">
            {now.score ?? "—"}
            {now.score !== null ? <span className="text-base font-semibold text-ink-3"> / {now.scoreMax}</span> : null}
          </p>
          <AiRatingBadge rating={now.aiRating} />
        </div>
        {now.score === null && graded ? <p className="text-sm font-medium text-ink-2">{t("yollash.card.noScore")}</p> : null}
      </Block>
      <Block title={t("yollash.now.opinion")}>
        <NowOpinionBlock opinion={now.opinion} />
      </Block>
    </div>
  );
}

/* ---------- Email (no reference frame for the list; sending opens frame 64) ---------- */

function EmailTab({ candidate, onSend }: { candidate: Candidate; onSend: () => void }) {
  const t = useT();
  return (
    <div className="flex flex-col gap-6">
      <div className="flex items-center justify-between gap-4">
        <p className="text-sm font-medium text-ink-2">
          {candidate.emails.length === 0 ? t("recruitment.email.none") : t("recruitment.email.count", { count: candidate.emails.length })}
        </p>
        <Button size="md" leadingIcon={<Send />} onClick={onSend}>
          {t("recruitment.email.send")}
        </Button>
      </div>
      {candidate.emails.length === 0 ? (
        <EmptyState size="sm" title={t("recruitment.email.emptyTitle")} description={t("recruitment.email.emptyDescription")} />
      ) : (
        <ul className="flex flex-col gap-4">
          {candidate.emails.map((mail) => {
            const sender = employeeById(mail.sentById);
            return (
              <li key={mail.id} className="rounded-card border border-line p-5">
                <div className="flex items-start justify-between gap-4">
                  <div className="min-w-0">
                    <p className="truncate text-sm font-semibold text-ink">{mail.subject}</p>
                    <p className="mt-1 text-xs font-medium text-ink-3">
                      {t("recruitment.email.sentBy", { name: sender?.name ?? t("recruitment.hrTeam"), time: timeAgo(mail.at) })}
                    </p>
                  </div>
                  <Badge tone={mail.delivery === "TELEGRAM_SENT" ? "success" : mail.delivery === "TELEGRAM_FAILED" ? "danger" : mail.delivery === "TELEGRAM_QUEUED" ? "info" : "neutral"} size="sm">
                    {t(`recruitment.email.delivery.${mail.delivery ?? "RECORDED"}`)}
                  </Badge>
                </div>
                <p className="mt-3 line-clamp-3 text-sm font-medium leading-6 text-ink-2">{htmlToText(mail.body)}</p>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

/* ---------- Evaluation (frame 63) ---------- */

export interface EvaluationDraft {
  rating: Rating | null;
  note: string;
  editing: boolean;
}

export const draftFor = (candidate: Candidate | undefined): EvaluationDraft => ({
  rating: candidate?.rating ?? null,
  note: candidate?.evaluationNote ?? "",
  editing: true,
});

function EvaluationTab({ draft, onChange }: { draft: EvaluationDraft; onChange: (next: EvaluationDraft) => void }) {
  const t = useT();
  const editing = draft.editing;
  return (
    <div className="flex flex-col gap-5">
      <div className="flex items-center justify-between">
        <h3 className="text-xl font-semibold text-ink">{t("recruitment.evaluation.title")}</h3>
        <IconButton variant="ghost" size="md" aria-label={editing ? t("recruitment.evaluation.stopEditing") : t("recruitment.evaluation.edit")} onClick={() => onChange({ ...draft, editing: !editing })} className="text-ink-3">
          {editing ? <Check /> : <Pencil />}
        </IconButton>
      </div>
      <div role="radiogroup" aria-label={t("recruitment.evaluation.title")} className="grid grid-cols-5 gap-4 rounded-card bg-subtle p-4">
        {RATING_META.map((option) => {
          const selected = draft.rating === option.value;
          return (
            <button
              key={option.value}
              type="button"
              role="radio"
              aria-checked={selected}
              disabled={!editing}
              onClick={() => onChange({ ...draft, rating: option.value })}
              className={cn(
                "relative flex h-[120px] flex-col items-center justify-center gap-3 rounded-card border-2 bg-surface text-sm font-semibold text-ink outline-none transition-[border-color,transform,box-shadow] duration-150 ease-out",
                selected ? "border-brand" : "border-transparent",
                editing ? "hover:-translate-y-0.5 hover:shadow-raised focus-visible:shadow-focus" : "cursor-default",
                !editing && !selected && "opacity-60",
              )}
            >
              <span className="text-[32px] leading-none" aria-hidden>
                {option.emoji}
              </span>
              {tEnum("recruitment.rating", option.value)}
              {selected ? (
                <span className="absolute -bottom-2 -right-2 grid size-6 place-items-center rounded-full border-2 border-surface bg-brand text-white" aria-hidden>
                  <Check className="size-3.5" strokeWidth={3} />
                </span>
              ) : null}
            </button>
          );
        })}
      </div>
      {editing ? (
        <RichTextEditor value={draft.note} onChange={(note) => onChange({ ...draft, note })} placeholder={t("recruitment.evaluation.notePlaceholder")} minHeight={200} className="[&_p+p]:mt-3!" aria-label={t("recruitment.evaluation.noteAria")} />
      ) : (
        <div className="rounded-card border border-line p-5">
          {draft.note ? <RichTextContent html={draft.note} className="text-sm" /> : <p className="text-sm font-medium text-ink-3">{t("recruitment.evaluation.noNote")}</p>}
        </div>
      )}
    </div>
  );
}

function EvaluationFooter({ candidate, draft, onSubmitted }: { candidate: Candidate; draft: EvaluationDraft; onSubmitted: () => void }) {
  const t = useT();
  const submit = useSubmitEvaluation();
  if (!draft.editing) return null;
  return (
    <Button
      loading={submit.isPending}
      disabled={!draft.rating}
      onClick={() =>
        draft.rating &&
        submit.mutate(
          { id: candidate.id, rating: draft.rating, note: draft.note },
          {
            onSuccess: () => {
              onSubmitted();
              toast.success(t("recruitment.evaluation.submitted"));
            },
            onError: () => toast.error(t("recruitment.evaluation.submitError")),
          },
        )
      }
    >
      {t("common.action.submit")}
    </Button>
  );
}

/* ---------- Comments (no reference frame) ---------- */

function CommentsTab({ candidate }: { candidate: Candidate }) {
  const t = useT();
  const add = useAddComment();
  const [body, setBody] = useState("");
  return (
    <div className="flex flex-col gap-6">
      <form
        className="flex flex-col gap-3"
        onSubmit={(event) => {
          event.preventDefault();
          const text = body.trim();
          if (!text) return;
          add.mutate({ id: candidate.id, body: text }, { onSuccess: () => { setBody(""); toast.success(t("recruitment.comments.added")); }, onError: () => toast.error(t("recruitment.comments.addError")) });
        }}
      >
        <Field label={t("recruitment.comments.label")}>
          <Textarea rows={3} placeholder={t("recruitment.comments.placeholder")} value={body} onChange={(event) => setBody(event.target.value)} />
        </Field>
        <div className="flex justify-end">
          <Button type="submit" size="md" loading={add.isPending} disabled={!body.trim()}>
            {t("recruitment.comments.submit")}
          </Button>
        </div>
      </form>
      {candidate.comments.length === 0 ? (
        <EmptyState size="sm" title={t("recruitment.comments.emptyTitle")} description={t("recruitment.comments.emptyDescription")} />
      ) : (
        <ul className="flex flex-col gap-6">
          {[...candidate.comments].reverse().map((comment) => {
            const author = employeeById(comment.authorId);
            return (
              <li key={comment.id} className="flex gap-4">
                <Avatar name={actorName(comment.authorId)} tint={author?.avatarTint} size="lg" />
                <div className="min-w-0 flex-1">
                  <p className="text-sm font-semibold text-ink">
                    {actorName(comment.authorId)} <span className="ml-2 text-xs font-medium text-ink-3">{timeAgo(comment.at)}</span>
                  </p>
                  <p className="mt-1 text-sm font-medium leading-6 text-ink-2">{comment.body}</p>
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

/* ---------- Activity (frame 65) ---------- */

function ActivityTab({ candidate, stages }: { candidate: Candidate; stages: readonly Stage[] }) {
  const activities = useActivities({ candidateId: candidate.id });
  const items = useMemo(() => activities.data ?? [], [activities.data]);
  return <ActivityFeed items={items} stages={stages} loading={activities.isLoading} />;
}
