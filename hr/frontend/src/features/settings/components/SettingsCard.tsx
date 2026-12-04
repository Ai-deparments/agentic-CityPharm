import type { ReactNode } from "react";
import { cn } from "@/lib/cn";
import { Card, CardHeader } from "@/components/ui";

export interface SettingsCardProps {
  title: ReactNode;
  description?: ReactNode;
  /** Right side of the title row: search, select, primary button. */
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
  bodyClassName?: string;
}

/** The white content card of every settings section: 20 px semibold title, thin divider, content. */
export function SettingsCard({ title, description, actions, children, className, bodyClassName }: SettingsCardProps) {
  return (
    <Card padding="md" className={cn("flex flex-col", className)}>
      <CardHeader title={title} description={description} actions={actions} divider className="min-h-14" />
      <div className={cn("pt-7", bodyClassName)}>{children}</div>
    </Card>
  );
}
