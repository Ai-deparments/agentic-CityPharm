import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { ArrowRightLeft, Ban, Check, ExternalLink, MessageSquareText, Mic, Send, X } from "lucide-react";
import { toast } from "sonner";
import { HttpError } from "@/lib/http";
import { formatDateTime } from "@/lib/format";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { Modal } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { Textarea } from "@/components/ui/input";
import { Separator, Skeleton } from "@/components/ui/misc";
import { ProgressBar } from "@/components/ui/progress-bar";
import { Select } from "@/components/ui/select";
import { ConfirmDialog } from "@/components/shared/dialogs";
import { EmptyState } from "@/components/shared/empty-state";
import { KeyValueGrid } from "@/components/shared/key-value-grid";
import { Page, PageHeader } from "@/components/shared/page";
import { tEnum, useT } from "@/i18n";
import type { Answer, CardDetail } from "../api/yollash-api";
import { CARD_LIVE_MS, useAssignCard, useCard, useDecideCard, useDraftMessage, useJobOptions, useMarkDeclined, useSendNowOutreach } from "../api/yollash-hooks";
import { InviteDialog } from "../components/InviteDialog";
import { NowContacts, NowDuplicates, NowInviteBlock, NowLine, NowOpinionBlock, NowQuestions } from "../components/RecruiterNow";
import { RecruiterTalk } from "../components/RecruiterTalk";
import { AiRatingBadge, HozirBadge, LoadError, OriginBadge, OutreachStatusBadge, StageBadge, errorMessage, fullName, safeHref, telegramHref } from "../components/yollash-ui";

const external = { target: "_blank", rel: "noopener noreferrer" } as const;
const linkClass = "inline-flex items-center gap-1.5 rounded-sm text-brand underline-offset-2 hover:underline";

/** Recruitment → a candidate's card (`/recruitment/card/:cardId`): AI score, interview transcript, contacts, HR's decision. */
export function CandidateCardPage() {
  const t = useT();
  const { cardId } = useParams();
  const id = cardId && /^\d+$/.test(cardId) ? Number(cardId) : null;
  const card = useCard(id, true); // live: the recruiter talks to the person while HR reads (01.12)

  if (id === null || (card.error instanceof HttpError && card.error.status === 404)) {
    return (
      <Page>
        <EmptyState
          size="lg"
          framed
          title={t("yollash.card.notFoundTitle")}
          description={t("yollash.card.notFoundDescription")}
          action={
            <Button asChild>
              <Link to="/recruitment/inbound">{t("yollash.card.backToInbound")}</Link>
            </Button>
          }
        />
      </Page>
    );
  }
  if (card.isError) {
    return (
      <Page>
        <PageHeader title={t("yollash.card.notFoundTitle")} backTo="/recruitment/inbound" />
        <LoadError error={card.error} onRetry={() => void card.refetch()} />
      </Page>
    );
  }
  if (!card.data) return <CardSkeleton />;
  return <CardView card={card.data} />;
}

function CardSkeleton() {
  return (
    <Page aria-busy>
      <div>
        <Skeleton className="h-7 w-64" />
        <Skeleton className="mt-3 h-4 w-80" />
      </div>
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-[minmax(0,1fr)_420px]">
        <Skeleton shape="block" className="h-[420px] rounded-card" />
        <Skeleton shape="block" className="h-[420px] rounded-card" />
      </div>
    </Page>
  );
}

function CardView({ card }: { card: CardDetail }) {
  const t = useT();
  const navigate = useNavigate();
  const decide = useDecideCard();
  const [hiring, setHiring] = useState(false);
  const [inviting, setInviting] = useState(false);
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState("");
  const name = fullName(card);
  const isReserve = card.jobId === null;
  const canDecide = card.decision === "" && !isReserve;

  // Back to where HR came from; opened from a link, back to the list the card belongs to.
  const back = () => {
    const idx = (window.history.state as { idx?: number } | null)?.idx ?? 0;
    if (idx > 0) navigate(-1);
    else navigate(isReserve ? "/recruitment/reserve" : "/recruitment/inbound");
  };

  const hire = () =>
    decide.mutate(
      { id: card.id, decision: "hire" },
      {
        onSuccess: () => {
          setHiring(false);
          toast.success(t("yollash.card.hired"));
        },
        onError: (error) => toast.error(errorMessage(error, t("yollash.card.hireError"))),
      },
    );

  const reject = () =>
    decide.mutate(
      { id: card.id, decision: "reject", reason: reason.trim() || undefined },
      {
        onSuccess: () => {
          setRejecting(false);
          setReason("");
          toast.success(t("yollash.card.rejected"));
        },
        onError: (error) => toast.error(errorMessage(error, t("yollash.card.rejectError"))),
      },
    );

  return (
    <Page>
      <PageHeader
        title={name}
        onBack={back}
        subtitle={
          <span className="flex flex-wrap items-center gap-2.5">
            <span>{card.jobTitle ?? t("yollash.card.noJob")}</span>
            <StageBadge kind={card.stageKind} name={card.stageName} />
            <OriginBadge origin={card.origin} />
            <span className="text-ink-3">{card.key}</span>
          </span>
        }
        actions={
          canDecide ? (
            <>
              <Button variant="secondary" leadingIcon={<X />} onClick={() => setRejecting(true)}>
                {t("yollash.card.reject")}
              </Button>
              <Button variant="secondary" leadingIcon={<Send />} onClick={() => setInviting(true)}>
                {t("yollash.invite.button")}
              </Button>
              <Button leadingIcon={<Check />} onClick={() => setHiring(true)}>
                {t("yollash.card.hire")}
              </Button>
            </>
          ) : undefined
        }
      />

      {card.decision === "HIRED" ? <Alert tone="success" title={t("yollash.card.decisionHired")} /> : null}
      {card.decision === "REJECTED" ? (
        <Alert tone="danger" title={t("yollash.card.decisionRejected")}>
          {card.rejectReason ? t("yollash.card.rejectReason", { reason: card.rejectReason }) : null}
        </Alert>
      ) : null}

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-[minmax(0,1fr)_420px]">
        <div className="flex min-w-0 flex-col gap-6">
          {card.now ? <NowCard card={card} /> : null}
          <ScoreCard card={card} />
          {card.now?.interview ? <QuestionsCard card={card} /> : <InterviewCard answers={card.answers} />}
          <TalkCard card={card} />
        </div>
        <div className="flex min-w-0 flex-col gap-6">
          {card.now ? <ContactsCard card={card} /> : null}
          <InfoCard card={card} />
          {isReserve ? <ReserveCard card={card} /> : null}
          {card.decision === "HIRED" || card.onboarding.status ? <OnboardingCard card={card} /> : null}
          <OutreachCard card={card} />
          <EventsCard card={card} />
        </div>
      </div>

      {canDecide ? <InviteDialog candidateId={card.id} open={inviting} onOpenChange={setInviting} /> : null}
      <ConfirmDialog
        open={hiring}
        onOpenChange={setHiring}
        tone="primary"
        title={t("yollash.card.hireTitle")}
        description={t("yollash.card.hireDescription")}
        confirmLabel={t("yollash.card.hire")}
        loading={decide.isPending}
        onConfirm={hire}
      />
      <Modal
        open={rejecting}
        onOpenChange={(open) => !decide.isPending && setRejecting(open)}
        title={t("yollash.card.rejectTitle")}
        description={t("yollash.card.rejectDescription")}
        onSubmit={(event) => {
          event.preventDefault();
          reject();
        }}
        footer={
          <>
            <Button variant="secondary" onClick={() => setRejecting(false)} disabled={decide.isPending}>
              {t("common.action.cancel")}
            </Button>
            <Button type="submit" variant="danger" loading={decide.isPending}>
              {t("yollash.card.reject")}
            </Button>
          </>
        }
      >
        <Field label={t("yollash.card.reason")}>
          <Textarea rows={3} maxLength={1000} placeholder={t("yollash.card.reasonPlaceholder")} value={reason} onChange={(event) => setReason(event.target.value)} />
        </Field>
      </Modal>
    </Page>
  );
}

/* ---------- AI score ---------- */

/* ---------- Where the candidate is now (01.12): one line, the duplicates, the invitation ---------- */

function NowCard({ card }: { card: CardDetail }) {
  const t = useT();
  const now = card.now;
  if (!now) return null;
  return (
    <Card className="flex flex-col gap-5">
      <CardHeader title={t("yollash.now.title")} description={t("yollash.now.subtitle", { seconds: Math.round(CARD_LIVE_MS / 1000) })} />
      <NowLine now={now} />
      <NowDuplicates now={now} />
      {now.invite ? (
        <>
          <Separator />
          <p className="text-sm font-semibold text-ink">{t("yollash.now.invite")}</p>
          <NowInviteBlock invite={now.invite} />
        </>
      ) : null}
    </Card>
  );
}

function ContactsCard({ card }: { card: CardDetail }) {
  const t = useT();
  if (!card.now) return null;
  return (
    <Card className="flex flex-col gap-5">
      <CardHeader title={t("yollash.now.contacts")} />
      <NowContacts now={card.now} candidateId={card.id} />
    </Card>
  );
}

function QuestionsCard({ card }: { card: CardDetail }) {
  const t = useT();
  return (
    <Card className="flex flex-col gap-5">
      <CardHeader title={t("yollash.now.interview")} />
      <NowQuestions interview={card.now?.interview ?? null} />
    </Card>
  );
}

/* ---------- The recruiter's conversation (the first message and the chat after it) ---------- */

function TalkCard({ card }: { card: CardDetail }) {
  const t = useT();
  return (
    <Card className="flex flex-col gap-5">
      <CardHeader title={t("yollash.talk.title")} description={t("yollash.talk.subtitle")} />
      <RecruiterTalk card={card} />
    </Card>
  );
}

function ScoreCard({ card }: { card: CardDetail }) {
  const t = useT();
  const graded = card.answers.filter((answer) => answer.points !== null).length;
  return (
    <Card className="flex flex-col gap-5">
      <CardHeader title={t("yollash.card.score")} />
      <div className="flex flex-wrap items-center gap-4">
        <p className="text-[40px] font-bold leading-none tabular-nums text-ink">
          {card.score ?? "—"}
          {card.score !== null ? <span className="text-xl font-semibold text-ink-3"> / {card.scoreMax}</span> : null}
        </p>
        <AiRatingBadge rating={card.aiRating} size="lg" />
      </div>
      {card.score !== null ? (
        <ProgressBar value={card.score} max={card.scoreMax || 100} size="md" />
      ) : graded > 0 ? (
        // some answers are graded, not all: never a total of the graded ones alone (decisions/018)
        <p className="text-sm font-medium text-ink-2">{t("yollash.card.partlyScored", { graded, total: card.answers.length })}</p>
      ) : (
        <p className="text-sm font-medium text-ink-2">{t("yollash.card.noScore")}</p>
      )}
      <Alert tone="info">{t("yollash.card.aiNote")}</Alert>
      {card.now ? (
        <div className="flex flex-col gap-2">
          <p className="text-sm font-semibold text-ink">{t("yollash.now.opinion")}</p>
          <NowOpinionBlock opinion={card.now.opinion} />
        </div>
      ) : null}
      {card.summary ? (
        <div>
          <p className="text-sm font-semibold text-ink">{t("yollash.card.summary")}</p>
          <p className="mt-1.5 whitespace-pre-wrap break-words text-sm leading-6 text-ink-2">{card.summary}</p>
        </div>
      ) : null}
    </Card>
  );
}

/* ---------- Interview transcript (every text is shown as plain text; React escapes it) ---------- */

function InterviewCard({ answers }: { answers: Answer[] }) {
  const t = useT();
  const ordered = [...answers].sort((a, b) => a.position - b.position);
  return (
    <Card className="flex flex-col gap-5">
      <CardHeader title={t("yollash.card.interview")} />
      {ordered.length === 0 ? (
        <p className="text-sm font-medium text-ink-2">{t("yollash.card.noAnswers")}</p>
      ) : (
        <ol className="flex flex-col gap-4">
          {ordered.map((answer) => (
            <AnswerItem key={answer.position} answer={answer} />
          ))}
        </ol>
      )}
    </Card>
  );
}

function AnswerItem({ answer }: { answer: Answer }) {
  const t = useT();
  const voice = answer.via === "VOICE";
  const ViaIcon = voice ? Mic : MessageSquareText;
  const viaLabel = voice ? t("yollash.card.viaVoice") : t("yollash.card.viaText");
  return (
    <li className="flex flex-col gap-3 rounded-card border border-line p-5">
      <div className="flex items-start justify-between gap-4">
        <p className="min-w-0 whitespace-pre-wrap break-words text-sm font-semibold leading-6 text-ink">
          {answer.position}. {answer.question}
        </p>
        <span className="shrink-0 whitespace-nowrap rounded-sm bg-subtle px-2.5 py-1 text-sm font-bold tabular-nums text-ink">
          {answer.points ?? "—"} / {answer.maxPoints}
        </span>
      </div>
      {answer.criterion || answer.weight ? (
        <p className="flex flex-wrap gap-x-4 gap-y-1 text-xs font-medium text-ink-3">
          {answer.criterion ? <span>{t("yollash.card.criterion", { criterion: answer.criterion })}</span> : null}
          {answer.weight ? <span>{t("yollash.card.weight", { weight: answer.weight })}</span> : null}
        </p>
      ) : null}
      <div className="flex gap-3 rounded-control bg-subtle px-4 py-3">
        <ViaIcon className="mt-0.5 size-[18px] shrink-0 text-ink-3" strokeWidth={1.75} aria-label={viaLabel} role="img" />
        <p className="min-w-0 whitespace-pre-wrap break-words text-sm leading-6 text-ink">{answer.answer || <span className="text-ink-3">{t("yollash.card.noAnswer")}</span>}</p>
      </div>
      {answer.flagged ? (
        <Alert tone="warn" className="py-2.5">
          {t("yollash.card.flagged")}
        </Alert>
      ) : null}
      {answer.rationale ? (
        <p className="whitespace-pre-wrap break-words text-sm leading-6 text-ink-2">
          <span className="font-semibold text-ink">{t("yollash.card.rationale")}</span> {answer.rationale}
        </p>
      ) : null}
    </li>
  );
}

/* ---------- Contacts and profile ---------- */

function InfoCard({ card }: { card: CardDetail }) {
  const t = useT();
  const tg = card.telegramUsername ? telegramHref(card.telegramUsername) : null;
  const tgName = card.telegramUsername ? `@${card.telegramUsername.replace(/^@/, "")}` : "";
  const url = safeHref(card.externalUrl);
  return (
    <Card className="flex flex-col gap-5">
      <CardHeader title={t("yollash.card.info")} />
      <KeyValueGrid
        columns={1}
        labelWidth={150}
        items={[
          { label: t("common.label.phone"), value: card.phone },
          {
            label: t("yollash.card.telegram"),
            value: tg ? (
              <a href={tg} {...external} className={linkClass}>
                {tgName}
              </a>
            ) : (
              tgName
            ),
          },
          { label: t("common.label.email"), value: card.email },
          { label: t("yollash.col.city"), value: card.city },
          { label: t("yollash.col.headline"), value: card.headline },
          { label: t("yollash.col.skills"), value: card.skills ? <span className="whitespace-pre-wrap">{card.skills}</span> : "" },
          {
            label: t("yollash.card.link"),
            value: url ? (
              <a href={url} {...external} className={linkClass}>
                {t("yollash.card.openLink")}
                <ExternalLink className="size-3.5" aria-hidden />
              </a>
            ) : (
              card.externalUrl
            ),
          },
          { label: t("yollash.card.language"), value: card.language },
          { label: t("yollash.card.consent"), value: card.consentAt ? formatDateTime(card.consentAt) : t("yollash.card.noConsent") },
          { label: t("yollash.card.tags"), value: card.tags.join(", ") },
          { label: t("yollash.card.age"), value: card.age ?? "" },
          { label: t("yollash.card.gender"), value: card.gender ? tEnum("yollash.gender", card.gender.toUpperCase(), card.gender) : "" },
        ]}
      />
      <p className="text-xs font-medium text-ink-3">{t("yollash.card.forInfoNote")}</p>
    </Card>
  );
}

/* ---------- Reserve: into a vacancy, or a first message ---------- */

function ReserveCard({ card }: { card: CardDetail }) {
  const t = useT();
  const navigate = useNavigate();
  const jobs = useJobOptions();
  const assign = useAssignCard();
  const draft = useDraftMessage();
  const [jobId, setJobId] = useState("");
  const openJobs = (jobs.data ?? []).filter((job) => job.status !== "CLOSED");

  const moveIn = () => {
    const job = openJobs.find((j) => String(j.id) === jobId);
    if (!job) return;
    assign.mutate(
      { id: card.id, jobId: job.id },
      {
        onSuccess: () => toast.success(t("yollash.card.assigned", { job: job.title })),
        onError: (error) => toast.error(errorMessage(error, t("yollash.card.assignError"))),
      },
    );
  };

  const prepare = () =>
    draft.mutate(card.id, {
      onSuccess: () =>
        toast.success(t("yollash.card.drafted"), {
          action: { label: t("yollash.card.openQueue"), onClick: () => navigate("/recruitment/outreach") },
        }),
      onError: (error) =>
        error instanceof HttpError && error.code === "lookup_asked"
          ? toast.info(t("yollash.now.draftLookup"))
          : toast.error(errorMessage(error, t("yollash.card.draftError"))),
    });

  return (
    <Card className="flex flex-col gap-5">
      <CardHeader title={t("yollash.card.reserveTitle")} description={t("yollash.card.reserveHint")} />
      <Field label={t("yollash.col.job")}>
        <Select
          value={jobId}
          onValueChange={setJobId}
          placeholder={t("yollash.card.pickJob")}
          disabled={jobs.isLoading}
          options={openJobs.map((job) => ({ value: String(job.id), label: job.title }))}
        />
      </Field>
      <Button leadingIcon={<ArrowRightLeft />} disabled={!jobId} loading={assign.isPending} onClick={moveIn}>
        {t("yollash.card.assign")}
      </Button>
      <Separator />
      {card.declined ? (
        <Alert tone="warn">{t("yollash.card.declinedNote")}</Alert>
      ) : card.contactable || card.now?.contacts.lookupPossible ? (
        // only a phone: the button asks the recruiter account to find their Telegram first (409 lookup_asked)
        <Button variant="secondary" leadingIcon={<Send />} loading={draft.isPending} onClick={prepare}>
          {t("yollash.card.draft")}
        </Button>
      ) : (
        <Alert>{t("yollash.card.notContactable")}</Alert>
      )}
    </Card>
  );
}

/* ---------- Onboarding after the hire ---------- */

function OnboardingCard({ card }: { card: CardDetail }) {
  const t = useT();
  const { status, link, note } = card.onboarding;
  const href = safeHref(link);
  const tone = status === "STARTED" ? "success" : status === "FAILED" ? "danger" : "warn";
  return (
    <Card className="flex flex-col gap-4">
      <CardHeader title={t("yollash.card.onboarding")} actions={status ? <Badge tone={tone}>{tEnum("yollash.onboarding", status)}</Badge> : undefined} />
      {!status ? <p className="text-sm font-medium text-ink-2">{t("yollash.card.onboardingNone")}</p> : null}
      {link ? (
        <div className="text-sm">
          <p className="font-medium text-ink-3">{t("yollash.card.onboardingLink")}</p>
          {href ? (
            <a href={href} {...external} className={`${linkClass} mt-1 break-all font-semibold`}>
              {link}
              <ExternalLink className="size-3.5 shrink-0" aria-hidden />
            </a>
          ) : (
            <p className="mt-1 break-all font-semibold text-ink">{link}</p>
          )}
        </div>
      ) : null}
      {note ? <p className="whitespace-pre-wrap break-words text-sm text-ink-2">{note}</p> : null}
    </Card>
  );
}

/* ---------- Messages written to this person ---------- */

function OutreachCard({ card }: { card: CardDetail }) {
  const t = useT();
  const navigate = useNavigate();
  const declined = useMarkDeclined();
  const sendNow = useSendNowOutreach();
  const [asking, setAsking] = useState(false);
  const [hozirFor, setHozirFor] = useState<number | null>(null);
  const isReserve = card.jobId === null;
  // a reply that may be a "no" is never acted on by itself: it is a note here, and HR decides with this button
  const maybeNo = card.events.some((event) => event.kind === "outreach.maybe_declined");
  const canMark = !card.declined && Boolean(card.telegramUsername || card.contactable || card.outreach.length);

  const markDeclined = () =>
    declined.mutate(card.id, {
      onSuccess: (out) => {
        setAsking(false);
        toast.success(t(isReserve ? "yollash.card.declinedDeleted" : "yollash.card.declinedDone"));
        if ("deleted" in out) navigate("/recruitment/reserve", { replace: true });
      },
      onError: (error) => toast.error(errorMessage(error, t("yollash.card.declinedError"))),
    });

  const runSendNow = (id: number) =>
    sendNow.mutate([id], {
      onSuccess: (result) => {
        setHozirFor(null);
        toast.success(t("yollash.outreach.hozirDone", { n: result.sent_now }));
      },
      onError: (error) => toast.error(errorMessage(error, t("yollash.outreach.hozirError"))),
    });

  return (
    <Card className="flex flex-col gap-4">
      <CardHeader
        title={t("yollash.card.outreach")}
        actions={
          card.outreach.length ? (
            <Button variant="link" size="sm" asChild>
              <Link to="/recruitment/outreach">{t("yollash.card.openQueue")}</Link>
            </Button>
          ) : undefined
        }
      />
      {maybeNo && canMark ? <Alert tone="warn">{t("yollash.card.maybeDeclinedNote")}</Alert> : null}
      {canMark ? (
        <Button variant="secondary" leadingIcon={<Ban />} onClick={() => setAsking(true)}>
          {t("yollash.card.markDeclined")}
        </Button>
      ) : null}
      <ConfirmDialog
        open={asking}
        onOpenChange={(open) => !declined.isPending && setAsking(open)}
        tone="danger"
        title={t("yollash.card.markDeclinedTitle")}
        description={t(isReserve ? "yollash.card.markDeclinedReserve" : "yollash.card.markDeclinedApplicant")}
        confirmLabel={t("yollash.card.markDeclined")}
        loading={declined.isPending}
        onConfirm={markDeclined}
      />
      <ConfirmDialog
        open={hozirFor !== null}
        onOpenChange={(open) => !sendNow.isPending && !open && setHozirFor(null)}
        tone="primary"
        title={t("yollash.outreach.hozirTitle", { n: 1 })}
        description={t("yollash.outreach.hozirDescription")}
        confirmLabel={t("yollash.outreach.hozirOne")}
        cancelLabel={t("common.action.back")}
        loading={sendNow.isPending}
        onConfirm={() => hozirFor !== null && runSendNow(hozirFor)}
      />
      {card.outreach.length === 0 ? (
        <p className="text-sm font-medium text-ink-2">{t("yollash.card.noOutreach")}</p>
      ) : (
        <ul className="flex flex-col gap-3">
          {card.outreach.map((row) => (
            <li key={row.id} className="flex flex-col gap-2.5 rounded-card border border-line p-4">
              <div className="flex items-center justify-between gap-3">
                <span className="flex flex-wrap items-center gap-1.5">
                  <OutreachStatusBadge status={row.status} />
                  {row.hozir && (row.status === "APPROVED" || row.status === "SENDING") ? <HozirBadge /> : null}
                </span>
                <span className="text-xs font-medium text-ink-3">{formatDateTime(row.sentAt ?? row.approvedAt ?? row.createdAt)}</span>
              </div>
              <p className="whitespace-pre-wrap break-words text-sm leading-6 text-ink">{row.text}</p>
              {row.error ? <p className="text-xs font-medium text-danger">{row.error}</p> : null}
              {(row.status === "DRAFT" || row.status === "APPROVED") && !row.hozir && !card.declined ? (
                <Button variant="secondary" size="sm" leadingIcon={<Send />} className="self-start" onClick={() => setHozirFor(row.id)}>
                  {t("yollash.outreach.hozirOne")}
                </Button>
              ) : null}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

/* ---------- The card's log ---------- */

function EventsCard({ card }: { card: CardDetail }) {
  const t = useT();
  const events = [...card.events].sort((a, b) => b.at.localeCompare(a.at));
  return (
    <Card className="flex flex-col gap-4">
      <CardHeader title={t("yollash.card.events")} />
      {events.length === 0 ? (
        <p className="text-sm font-medium text-ink-2">{t("yollash.card.noEvents")}</p>
      ) : (
        <ol className="flex flex-col">
          {events.map((event, index) => (
            <li key={`${event.at}-${index}`} className="relative border-l border-line pb-4 pl-5 last:pb-0">
              <span className="absolute -left-[5px] top-1.5 size-2.5 rounded-full bg-line-strong" aria-hidden />
              <p className="text-xs font-medium text-ink-3">{formatDateTime(event.at)}</p>
              <p className="mt-0.5 text-sm font-semibold text-ink">{tEnum("yollash.event", event.kind, event.kind)}</p>
              {event.detail ? <p className="mt-0.5 whitespace-pre-wrap break-words text-sm text-ink-2">{event.detail}</p> : null}
            </li>
          ))}
        </ol>
      )}
    </Card>
  );
}
