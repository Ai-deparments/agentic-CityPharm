import { useEffect, useState } from "react";
import { DndContext, KeyboardSensor, PointerSensor, closestCenter, useSensor, useSensors, type DragEndEvent } from "@dnd-kit/core";
import { SortableContext, arrayMove, sortableKeyboardCoordinates, useSortable, verticalListSortingStrategy } from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import { Check, Equal, Lock, MoreVertical, Pencil, Trash2 } from "lucide-react";
import { cn } from "@/lib/cn";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { IconButton } from "@/components/ui/icon-button";
import { Skeleton } from "@/components/ui/misc";
import { useT, type MessageKey } from "@/i18n";
import { STAGE_ROLES, type Stage, type StageRole } from "../data/types";

export interface StageListProps {
  stages: readonly Stage[];
  loading?: boolean;
  onReorder: (orderedIds: string[]) => void;
  onRename: (stage: Stage) => void;
  onDelete: (stage: Stage) => void;
  /** A custom stage's behaviour picked from its menu; absent = the menu has no roles. */
  onRole?: (stage: Stage, role: StageRole) => void;
  className?: string;
}

/** The gray line under a stage: what happens there by itself (a system stage by its kind, a custom one by its role). */
function whatHappens(stage: Stage): MessageKey {
  if (stage.kind && stage.kind !== "CUSTOM") return `recruitment.settings.auto.${stage.kind}`;
  return `recruitment.settings.auto.role.${stage.role || "manual"}`;
}

/**
 * Hiring workflow list (frames 68, 73): locked stages show a lock, editable stages a drag handle and a kebab.
 * Editable stages can be reordered among themselves; locked stages keep their position.
 */
export function StageList({ stages, loading = false, onReorder, onRename, onDelete, onRole, className }: StageListProps) {
  const t = useT();
  const [items, setItems] = useState(() => stages.map((s) => s.id));
  useEffect(() => setItems(stages.map((s) => s.id)), [stages]);

  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 4 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }),
  );
  const byId = new Map(stages.map((s) => [s.id, s]));

  const handleDragEnd = (event: DragEndEvent) => {
    const { active, over } = event;
    if (!over || active.id === over.id) return;
    const from = items.indexOf(String(active.id));
    const to = items.indexOf(String(over.id));
    if (from === -1 || to === -1) return;
    // A locked stage can never change position: clamp the target inside the editable block.
    const editable = items.map((id, i) => (byId.get(id)?.locked ? -1 : i)).filter((i) => i !== -1);
    const first = editable[0] ?? from;
    const last = editable[editable.length - 1] ?? from;
    const target = Math.min(Math.max(to, first), last);
    if (target === from) return;
    const next = arrayMove(items, from, target);
    setItems(next);
    onReorder(next);
  };

  if (loading) {
    return (
      <ul className={cn("overflow-hidden rounded-control border border-line", className)} aria-busy>
        {Array.from({ length: 7 }, (_, i) => (
          <li key={i} className="flex h-[62px] items-center gap-4 border-b border-line px-5 last:border-b-0">
            <Skeleton shape="circle" className="size-4" />
            <Skeleton className="h-3 w-28" />
          </li>
        ))}
      </ul>
    );
  }

  return (
    <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={handleDragEnd}>
      <SortableContext items={items} strategy={verticalListSortingStrategy}>
        <ul className={cn("overflow-hidden rounded-control border border-line bg-surface", className)} aria-label={t("recruitment.settings.stagesAria")}>
          {items.map((id) => {
            const stage = byId.get(id);
            return stage ? (
              <StageRow key={id} stage={stage} onRename={() => onRename(stage)} onDelete={() => onDelete(stage)} onRole={onRole ? (role) => onRole(stage, role) : undefined} />
            ) : null;
          })}
        </ul>
      </SortableContext>
    </DndContext>
  );
}

function StageRow({ stage, onRename, onDelete, onRole }: { stage: Stage; onRename: () => void; onDelete: () => void; onRole?: (role: StageRole) => void }) {
  const t = useT();
  const { attributes, listeners, setNodeRef, setActivatorNodeRef, transform, transition, isDragging } = useSortable({ id: stage.id, disabled: stage.locked });
  return (
    <li
      ref={setNodeRef}
      style={{ transform: CSS.Transform.toString(transform), transition }}
      className={cn(
        "relative flex min-h-[62px] items-center gap-4 border-b border-line bg-surface py-2.5 pl-5 pr-3 text-sm font-medium text-ink last:border-b-0",
        isDragging && "z-10 shadow-raised",
      )}
    >
      {stage.locked ? (
        <span className="grid size-5 shrink-0 place-items-center text-ink-3" aria-label={t("recruitment.settings.lockedStage")} title={t("recruitment.settings.lockedHint")}>
          <Lock className="size-4" strokeWidth={1.75} aria-hidden />
        </span>
      ) : (
        <button
          ref={setActivatorNodeRef}
          type="button"
          aria-label={t("recruitment.settings.dragStage", { name: stage.name })}
          className={cn(
            "grid size-5 shrink-0 cursor-grab place-items-center rounded-sm text-ink-3 outline-none transition-colors duration-150 hover:text-ink focus-visible:shadow-focus active:cursor-grabbing",
            isDragging && "cursor-grabbing text-ink",
          )}
          {...attributes}
          {...listeners}
        >
          <Equal className="size-4" strokeWidth={2} aria-hidden />
        </button>
      )}
      <span className="flex min-w-0 flex-1 flex-col gap-1">
        <span className="flex items-center gap-2">
          <span className="truncate">{stage.name}</span>
          {stage.role ? <span className="shrink-0 rounded-[6px] bg-subtle px-2 py-0.5 text-[10px] font-bold text-ink-2">{t(`recruitment.settings.role.${stage.role}`)}</span> : null}
        </span>
        <span className="text-xs font-medium text-ink-3">{t(whatHappens(stage))}</span>
      </span>
      {!stage.locked ? (
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <IconButton variant="ghost" size="md" aria-label={t("recruitment.actionsFor", { name: stage.name })} className="text-ink-3">
              <MoreVertical />
            </IconButton>
          </DropdownMenuTrigger>
          <DropdownMenuContent>
            <DropdownMenuItem icon={<Pencil />} onSelect={onRename}>
              {t("recruitment.settings.rename")}
            </DropdownMenuItem>
            {onRole ? (
              <>
                <DropdownMenuSeparator />
                {STAGE_ROLES.map((role) => (
                  <DropdownMenuItem key={role || "manual"} icon={(stage.role ?? "") === role ? <Check /> : <span />} onSelect={() => onRole(role)}>
                    {t(`recruitment.settings.roleMenu.${role || "manual"}`)}
                  </DropdownMenuItem>
                ))}
              </>
            ) : null}
            <DropdownMenuSeparator />
            <DropdownMenuItem icon={<Trash2 />} tone="danger" onSelect={onDelete}>
              {t("common.action.delete")}
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      ) : null}
    </li>
  );
}
