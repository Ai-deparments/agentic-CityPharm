import { Badge, type BadgeTone } from "@/components/ui/badge";
import { taskTypeLabel, type TaskType } from "../data/types";

const TONE: Record<TaskType, BadgeTone> = { CHECKLIST: "success", UPLOAD: "orange", EMPLOYEE_INFORMATION: "info" };

/** Solid uppercase type badge: CHECKLIST green, UPLOAD orange, EMPLOYEE INFORMATION blue (frame 90). */
export function TaskTypeBadge({ type, className }: { type: TaskType; className?: string }) {
  return (
    <Badge variant="solid" tone={TONE[type]} className={className}>
      {taskTypeLabel(type)}
    </Badge>
  );
}
