import { useEffect, useMemo, useState } from "react";
import {
  DndContext,
  DragOverlay,
  KeyboardSensor,
  PointerSensor,
  closestCorners,
  pointerWithin,
  rectIntersection,
  useDroppable,
  useSensor,
  useSensors,
  type CollisionDetection,
  type DragEndEvent,
  type DragOverEvent,
  type DragStartEvent,
} from "@dnd-kit/core";
import { SortableContext, arrayMove, sortableKeyboardCoordinates, useSortable, verticalListSortingStrategy } from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import { AtSign, Mail, MessageSquare, MoreHorizontal, Plus, Trash2, UserRound } from "lucide-react";
import { cn } from "@/lib/cn";
import { Avatar } from "@/components/ui/avatar";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { IconButton } from "@/components/ui/icon-button";
import { Skeleton } from "@/components/ui/misc";
import { useT } from "@/i18n";
import { candidateName, type Candidate, type Stage } from "../data/types";

export interface CandidateKanbanProps {
  candidates: readonly Candidate[];
  stages: readonly Stage[];
  loading?: boolean;
  onMove: (candidate: Candidate, stageId: string) => void;
  onOpen: (candidate: Candidate) => void;
  onEmail: (candidate: Candidate) => void;
  onDelete: (candidate: Candidate) => void;
  onAdd: (stageId: string) => void;
  /** Cap the column height and scroll inside it (all-candidates board). */
  columnMaxHeight?: number;
}

type Board = Record<string, string[]>;

const buildBoard = (stages: readonly Stage[], candidates: readonly Candidate[]): Board =>
  Object.fromEntries(stages.map((s) => [s.id, candidates.filter((c) => c.stageId === s.id).map((c) => c.id)]));

/** Pipeline view (frame 61): one light-gray column per stage, draggable candidate cards, lifted + tilted drag overlay. */
export function CandidateKanban({ candidates, stages, loading = false, onMove, onOpen, onEmail, onDelete, onAdd, columnMaxHeight }: CandidateKanbanProps) {
  const t = useT();
  const byId = useMemo(() => new Map(candidates.map((c) => [c.id, c])), [candidates]);
  const [board, setBoard] = useState<Board>(() => buildBoard(stages, candidates));
  const [activeId, setActiveId] = useState<string | null>(null);
  const [overStage, setOverStage] = useState<string | null>(null);

  // Re-sync from the server data whenever we are not mid-drag.
  useEffect(() => {
    if (!activeId) setBoard(buildBoard(stages, candidates));
  }, [stages, candidates, activeId]);

  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 6 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }),
  );

  const stageOf = (id: string): string | undefined => {
    if (id in board) return id;
    return Object.keys(board).find((stageId) => board[stageId]?.includes(id));
  };

  // Prefer the column under the pointer; fall back to closest corners for keyboard dragging.
  const collision: CollisionDetection = (args) => {
    const within = pointerWithin(args);
    if (within.length > 0) return within;
    const intersecting = rectIntersection(args);
    return intersecting.length > 0 ? intersecting : closestCorners(args);
  };

  const handleDragStart = ({ active }: DragStartEvent) => {
    setActiveId(String(active.id));
    setOverStage(stageOf(String(active.id)) ?? null);
  };

  const handleDragOver = ({ active, over }: DragOverEvent) => {
    if (!over) return;
    const id = String(active.id);
    const from = stageOf(id);
    const to = stageOf(String(over.id));
    if (!from || !to) return;
    setOverStage(to);
    if (from === to) return;
    setBoard((prev) => {
      const source = (prev[from] ?? []).filter((x) => x !== id);
      const target = [...(prev[to] ?? [])];
      const overIndex = target.indexOf(String(over.id));
      const insertAt = overIndex === -1 ? target.length : overIndex;
      target.splice(insertAt, 0, id);
      return { ...prev, [from]: source, [to]: target };
    });
  };

  const handleDragEnd = ({ active, over }: DragEndEvent) => {
    const id = String(active.id);
    const candidate = byId.get(id);
    const to = over ? stageOf(String(over.id)) : undefined;
    if (over && to) {
      setBoard((prev) => {
        const list = prev[to] ?? [];
        const from = list.indexOf(id);
        const overIndex = list.indexOf(String(over.id));
        return from !== -1 && overIndex !== -1 && from !== overIndex ? { ...prev, [to]: arrayMove(list, from, overIndex) } : prev;
      });
      if (candidate && candidate.stageId !== to) onMove(candidate, to);
    }
    setActiveId(null);
    setOverStage(null);
  };

  const handleDragCancel = () => {
    setBoard(buildBoard(stages, candidates));
    setActiveId(null);
    setOverStage(null);
  };

  const active = activeId ? byId.get(activeId) : undefined;

  if (loading) {
    return (
      <div className="flex gap-6 overflow-x-auto pb-2" aria-busy>
        {Array.from({ length: 4 }, (_, i) => (
          <div key={i} className="flex w-[292px] shrink-0 flex-col gap-4 rounded-card bg-subtle p-5">
            <div className="flex items-center gap-3">
              <Skeleton className="h-4 w-24" />
              <Skeleton shape="block" className="size-6 rounded-sm" />
            </div>
            {Array.from({ length: 3 - (i % 2) }, (_, j) => (
              <Skeleton key={j} shape="block" className="h-[120px] w-full rounded-card bg-surface" />
            ))}
          </div>
        ))}
      </div>
    );
  }

  return (
    <DndContext sensors={sensors} collisionDetection={collision} onDragStart={handleDragStart} onDragOver={handleDragOver} onDragEnd={handleDragEnd} onDragCancel={handleDragCancel}>
      <div className="flex gap-6 overflow-x-auto pb-2 [scrollbar-width:thin]" role="list" aria-label={t("recruitment.kanban.aria")}>
        {stages.map((stage) => (
          <Column
            key={stage.id}
            stage={stage}
            ids={board[stage.id] ?? []}
            byId={byId}
            activeId={activeId}
            highlighted={Boolean(activeId) && overStage === stage.id && stageOf(activeId ?? "") !== undefined && byId.get(activeId ?? "")?.stageId !== stage.id}
            onOpen={onOpen}
            onEmail={onEmail}
            onDelete={onDelete}
            onAdd={() => onAdd(stage.id)}
            maxHeight={columnMaxHeight}
          />
        ))}
      </div>
      <DragOverlay dropAnimation={{ duration: 220, easing: "cubic-bezier(0.22, 1, 0.36, 1)" }}>
        {active ? (
          <div className="w-[252px] rotate-[4deg] cursor-grabbing">
            <CandidateCardBody candidate={active} lifted />
          </div>
        ) : null}
      </DragOverlay>
    </DndContext>
  );
}

interface ColumnProps {
  stage: Stage;
  ids: string[];
  byId: Map<string, Candidate>;
  activeId: string | null;
  highlighted: boolean;
  onOpen: (c: Candidate) => void;
  onEmail: (c: Candidate) => void;
  onDelete: (c: Candidate) => void;
  onAdd: () => void;
  maxHeight?: number;
}

function Column({ stage, ids, byId, activeId, highlighted, onOpen, onEmail, onDelete, onAdd, maxHeight }: ColumnProps) {
  const t = useT();
  const { setNodeRef, isOver } = useDroppable({ id: stage.id });
  const showIndicator = highlighted || (isOver && Boolean(activeId));
  return (
    <section
      ref={setNodeRef}
      role="listitem"
      aria-label={t("recruitment.kanban.column", { stage: stage.name, count: ids.length })}
      style={maxHeight ? { maxHeight } : undefined}
      className={cn(
        "flex min-h-[560px] w-[292px] shrink-0 flex-col rounded-card bg-subtle p-5 transition-[box-shadow,background-color] duration-150 ease-out",
        showIndicator && "bg-brand-soft/60 shadow-[inset_0_0_0_2px_var(--color-brand)]",
      )}
    >
      <header className="flex items-center justify-between gap-3 pb-4">
        <div className="flex min-w-0 items-center gap-3">
          <h3 className="truncate text-base font-semibold text-ink">{stage.name}</h3>
          <span className="grid h-6 min-w-6 shrink-0 place-items-center rounded-[6px] border border-brand px-1 text-xs font-semibold text-brand" aria-hidden>
            {ids.length}
          </span>
        </div>
        <IconButton variant="ghost" size="md" aria-label={t("recruitment.kanban.addTo", { stage: stage.name })} onClick={onAdd} className="-mr-2">
          <Plus />
        </IconButton>
      </header>
      <SortableContext items={ids} strategy={verticalListSortingStrategy}>
        <div className={cn("flex flex-1 flex-col gap-4", maxHeight && "-mx-1 min-h-0 overflow-y-auto px-1 pb-1 [scrollbar-width:thin]")}>
          {ids.map((id) => {
            const candidate = byId.get(id);
            return candidate ? (
              <SortableCard key={id} candidate={candidate} ghost={activeId === id} onOpen={() => onOpen(candidate)} onEmail={() => onEmail(candidate)} onDelete={() => onDelete(candidate)} />
            ) : null;
          })}
          {ids.length === 0 ? (
            <div className={cn("grid flex-1 place-items-center rounded-card border border-dashed border-line-strong text-xs font-medium text-ink-3", showIndicator && "border-brand text-brand")}>
              {showIndicator ? t("recruitment.kanban.dropHere") : t("recruitment.kanban.empty")}
            </div>
          ) : null}
        </div>
      </SortableContext>
    </section>
  );
}

function SortableCard({ candidate, ghost, onOpen, onEmail, onDelete }: { candidate: Candidate; ghost: boolean; onOpen: () => void; onEmail: () => void; onDelete: () => void }) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id: candidate.id });
  return (
    <div
      ref={setNodeRef}
      style={{ transform: CSS.Transform.toString(transform), transition }}
      className={cn("touch-none", (ghost || isDragging) && "opacity-40")}
      {...attributes}
      {...listeners}
    >
      <CandidateCardBody candidate={candidate} onOpen={onOpen} onEmail={onEmail} onDelete={onDelete} />
    </div>
  );
}

function CandidateCardBody({ candidate, lifted = false, onOpen, onEmail, onDelete }: { candidate: Candidate; lifted?: boolean; onOpen?: () => void; onEmail?: () => void; onDelete?: () => void }) {
  const t = useT();
  const name = candidateName(candidate);
  return (
    <article
      className={cn("rounded-card bg-surface p-4 text-left outline-none", lifted ? "shadow-modal" : "cursor-grab shadow-card transition-shadow duration-150 hover:shadow-raised active:cursor-grabbing")}
      onDoubleClick={onOpen}
    >
      <div className="flex items-center gap-3">
        <Avatar name={name} tint={candidate.avatarTint} size="md" />
        <div className="min-w-0">
          <p className="truncate text-sm font-semibold text-ink">{name}</p>
          <p className="truncate text-xs font-medium text-ink-3">{candidate.email}</p>
        </div>
      </div>
      <div className="mt-4 flex items-center justify-between">
        <div className="flex items-center gap-4 text-xs font-medium text-ink-3">
          <span className="inline-flex items-center gap-1.5" title={t("recruitment.kanban.comments")}>
            <MessageSquare className="size-4" strokeWidth={1.75} aria-hidden />
            <span className="sr-only">{t("recruitment.kanban.comments")}: </span>
            {candidate.comments.length}
          </span>
          <span className="inline-flex items-center gap-1.5" title={t("recruitment.kanban.emails")}>
            <AtSign className="size-4" strokeWidth={1.75} aria-hidden />
            <span className="sr-only">{t("recruitment.kanban.emails")}: </span>
            {candidate.emails.length}
          </span>
        </div>
        {onOpen ? (
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <IconButton variant="ghost" aria-label={t("recruitment.actionsFor", { name })} className="-mr-1.5 text-ink" onPointerDown={(event) => event.stopPropagation()}>
                <MoreHorizontal />
              </IconButton>
            </DropdownMenuTrigger>
            <DropdownMenuContent onPointerDown={(event) => event.stopPropagation()}>
              <DropdownMenuItem icon={<UserRound />} onSelect={onOpen}>
                {t("recruitment.kanban.viewProfile")}
              </DropdownMenuItem>
              <DropdownMenuItem icon={<Mail />} onSelect={onEmail}>
                {t("recruitment.kanban.sendEmail")}
              </DropdownMenuItem>
              <DropdownMenuSeparator />
              <DropdownMenuItem icon={<Trash2 />} tone="danger" onSelect={onDelete}>
                {t("common.action.delete")}
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        ) : (
          <span className="grid size-8 place-items-center text-ink" aria-hidden>
            <MoreHorizontal className="size-4" />
          </span>
        )}
      </div>
    </article>
  );
}
