import type { ReactNode } from "react";
import { employeeById } from "@/data/people";
import { t, tEnum, useT, type MessageKey } from "@/i18n";
import { Avatar } from "@/components/ui/avatar";
import { Skeleton } from "@/components/ui/misc";
import { EmptyState } from "@/components/shared/empty-state";
import type { Activity, Stage } from "../data/types";
import { actorName, stageName, timeAgo } from "../data/helpers";

export interface ActivityFeedProps {
  items: readonly Activity[];
  stages: readonly Stage[];
  loading?: boolean;
  /** Prefix each line with the candidate name (job history drawer). */
  candidateNames?: Map<string, string>;
}

/** Stage-move log (frame 65): avatar, bold actor, sentence with bold stage names, optional Reason line, relative time. */
export function ActivityFeed({ items, stages, loading = false, candidateNames }: ActivityFeedProps) {
  const t = useT();
  if (loading) {
    return (
      <ul className="flex flex-col gap-7" aria-busy>
        {Array.from({ length: 3 }, (_, i) => (
          <li key={i} className="flex gap-4">
            <Skeleton shape="circle" className="size-12" />
            <div className="flex-1 pt-1">
              <Skeleton className="h-3.5 w-3/4" />
              <Skeleton className="mt-3 h-3 w-16" />
            </div>
          </li>
        ))}
      </ul>
    );
  }
  if (items.length === 0) {
    return <EmptyState size="sm" title={t("recruitment.activity.emptyTitle")} description={t("recruitment.activity.emptyDescription")} />;
  }
  return (
    <ul className="flex flex-col gap-7">
      {items.map((item) => {
        const actor = employeeById(item.actorId);
        const subject = candidateNames?.get(item.candidateId);
        return (
          <li key={item.id} className="flex gap-4">
            <Avatar name={actorName(item.actorId)} tint={actor?.avatarTint} size="lg" />
            <div className="min-w-0 flex-1 pt-0.5">
              <p className="text-sm font-medium leading-6 text-ink">
                <span className="font-semibold">{actorName(item.actorId)}</span> <Sentence item={item} stages={stages} subject={subject} />
              </p>
              {item.reason ? (
                <p className="mt-0.5 text-xs font-medium leading-5 text-ink">
                  <span className="text-ink-3">{t("recruitment.activity.reason")}</span> <span className="ml-1">{item.reason}</span>
                </p>
              ) : null}
              <p className="mt-0.5 text-xs font-medium text-ink-3">{timeAgo(item.at)}</p>
            </div>
          </li>
        );
      })}
    </ul>
  );
}

/** Renders a dictionary template, replacing `{param}` placeholders with React nodes (so stage names can be bold). */
function Template({ id, params }: { id: MessageKey; params: Record<string, ReactNode> }) {
  const parts = t(id).split(/(\{\w+\})/g);
  return (
    <>
      {parts.map((part, i) => {
        const match = /^\{(\w+)\}$/.exec(part);
        if (!match) return part;
        const name = match[1] ?? "";
        return <span key={i}>{name in params ? params[name] : part}</span>;
      })}
    </>
  );
}

const Strong = ({ children }: { children: ReactNode }) => <span className="font-semibold">{children}</span>;

function Sentence({ item, stages, subject }: { item: Activity; stages: readonly Stage[]; subject?: string }) {
  // Uzbek needs the object in the accusative ("nomzodni") or dative ("nomzodga") depending on the verb.
  const who = (kase: "acc" | "dat") =>
    subject ? <Template id={kase === "acc" ? "recruitment.activity.who.accNamed" : "recruitment.activity.who.datNamed"} params={{ name: <Strong>{subject}</Strong> }} /> : t(kase === "acc" ? "recruitment.activity.who.acc" : "recruitment.activity.who.dat");
  switch (item.kind) {
    case "STAGE_MOVED":
      return (
        <Template
          id="recruitment.activity.stageMoved"
          params={{ who: who("acc"), from: <Strong>{stageName(stages, item.fromStageId)}</Strong>, to: <Strong>{stageName(stages, item.toStageId)}</Strong> }}
        />
      );
    case "EMAIL_SENT":
      return <Template id="recruitment.activity.emailSent" params={{ who: who("dat"), subject: <Strong>{item.detail}</Strong> }} />;
    case "EVALUATED":
      return <Template id="recruitment.activity.evaluated" params={{ who: who("acc"), rating: <Strong>{tEnum("recruitment.rating", item.detail)}</Strong> }} />;
    case "COMMENTED":
      return <Template id="recruitment.activity.commented" params={{ who: who("dat") }} />;
    case "CREATED":
    default:
      return (
        <>
          <Template id="recruitment.activity.created" params={{ who: who("acc") }} /> {item.detail ? <span className="text-ink-2">· {item.detail}</span> : null}
        </>
      );
  }
}
