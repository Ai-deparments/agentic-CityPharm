// ORG Chart (frame 31): one card, title + divider, centred tree built from `managerId`.
import { useLayoutEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router";
import { Minus, Plus } from "lucide-react";

import { namesOf, useDirectory } from "@/lib/directory";
import { useT } from "@/i18n";
import { cn } from "@/lib/cn";
import { Avatar, Button, Card, CardHeader, Skeleton } from "@/components/ui";
import { EmptyState, Page } from "@/components/shared";
import { useAllEmployees } from "../api/hooks";
import type { EmployeeRecord } from "../data/types";
import "../components/org-chart.css";

interface TreeNode {
  employee: EmployeeRecord;
  children: TreeNode[];
}

function buildTree(people: readonly EmployeeRecord[]): TreeNode[] {
  const ids = new Set(people.map((p) => p.id));
  const byManager = new Map<string | null, EmployeeRecord[]>();
  for (const person of people) {
    // People whose manager was deleted become roots instead of disappearing.
    const key = person.managerId && ids.has(person.managerId) ? person.managerId : null;
    byManager.set(key, [...(byManager.get(key) ?? []), person]);
  }
  const grow = (employee: EmployeeRecord): TreeNode => ({ employee, children: (byManager.get(employee.id) ?? []).map(grow) });
  return (byManager.get(null) ?? []).map(grow);
}

function ToggleButton({ expanded, onClick, label }: { expanded: boolean; onClick: () => void; label: string }) {
  const t = useT();
  return (
    <button
      type="button"
      aria-expanded={expanded}
      aria-label={expanded ? t("employees.orgChart.collapse", { name: label }) : t("employees.orgChart.expand", { name: label })}
      onClick={onClick}
      className="absolute -bottom-2.5 left-1/2 z-10 grid size-5 -translate-x-1/2 place-items-center rounded-full bg-brand text-white shadow-[0_0_0_3px_var(--color-surface)] transition-[transform,background-color] duration-150 ease-out hover:bg-brand-hover active:scale-95 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand"
    >
      {expanded ? <Minus className="size-3" strokeWidth={2.5} aria-hidden /> : <Plus className="size-3" strokeWidth={2.5} aria-hidden />}
    </button>
  );
}

function PersonNode({ node, expanded, onToggle }: { node: TreeNode; expanded: Set<string>; onToggle: (id: string) => void }) {
  const { employee, children } = node;
  const open = expanded.has(employee.id);
  return (
    <li>
      <div className="relative w-[136px] rounded-card border border-line bg-surface px-2 pb-6 pt-5 text-center">
        <Link to={`/employees/${employee.id}`} className="group/node block rounded-sm outline-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand">
          <Avatar name={employee.name} tint={employee.avatarTint} size="lg" className="mx-auto" />
          <p className="mt-3 truncate text-sm font-semibold leading-5 text-ink group-hover/node:text-brand">{employee.name}</p>
          <p className="mt-0.5 truncate text-xs font-medium leading-4 text-ink-2">{employee.jobTitle || "-"}</p>
          <p className="mt-3 truncate text-[11px] font-medium leading-4 text-ink-3">{employee.office}</p>
        </Link>
        {children.length > 0 ? <ToggleButton expanded={open} onClick={() => onToggle(employee.id)} label={employee.name} /> : null}
      </div>
      {children.length > 0 && open ? (
        <ul>
          {children.map((child) => (
            <PersonNode key={child.employee.id} node={child} expanded={expanded} onToggle={onToggle} />
          ))}
        </ul>
      ) : null}
    </li>
  );
}

export function OrgChartPage() {
  const directory = useDirectory();
  const OFFICES = namesOf(directory.offices);
  const t = useT();
  const { data: people = [], isLoading, isError, refetch } = useAllEmployees();
  const roots = useMemo(() => buildTree(people), [people]);
  const [rootOpen, setRootOpen] = useState(true);
  // Frame 31: company root expanded, the executives on one row, and only the executive who manages the
  // Project Manager expanded (1 → 4 → 2). Deeper levels open on click.
  const defaultExpanded = useMemo(() => {
    const projectManager = people.find((p) => p.jobTitle === "Loyiha menejeri");
    const executive = roots.find((r) => r.employee.id === projectManager?.managerId) ?? roots.find((r) => r.children.length > 0);
    return new Set(executive ? [executive.employee.id] : []);
  }, [people, roots]);
  const [expanded, setExpanded] = useState<Set<string> | null>(null);
  const expandedIds = expanded ?? defaultExpanded;
  const scrollRef = useRef<HTMLDivElement>(null);
  // Wide trees overflow the card: start with the root centred instead of the left-most branch.
  useLayoutEffect(() => {
    const el = scrollRef.current;
    if (el) el.scrollLeft = Math.max(0, (el.scrollWidth - el.clientWidth) / 2);
  }, [people.length, rootOpen]);
  const toggle = (id: string) =>
    setExpanded((current) => {
      const next = new Set(current ?? expandedIds);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  return (
    <Page>
      <Card>
        <CardHeader title={t("employees.orgChart.title")} divider />
        {isError ? (
          <EmptyState title={t("employees.orgChart.errorTitle")} description={t("employees.directory.errorDescription")} action={<Button onClick={() => refetch()}>{t("common.action.tryAgain")}</Button>} />
        ) : isLoading ? (
          <div className="flex flex-col items-center gap-7 py-10">
            <Skeleton shape="block" className="h-11 w-[120px] rounded-card" />
            <div className="flex gap-5">
              {Array.from({ length: 4 }, (_, i) => (
                <Skeleton key={i} shape="block" className="h-[160px] w-[136px] rounded-card" />
              ))}
            </div>
          </div>
        ) : people.length === 0 ? (
          <EmptyState title={t("employees.empty.title")} description={t("employees.orgChart.emptyDescription")} />
        ) : (
          <div ref={scrollRef} className="overflow-x-auto pb-4 pt-10">
            <div className={cn("hr-org mx-auto w-max min-w-full")}>
              <ul>
                <li>
                  <div className="relative rounded-card border border-line bg-surface px-7 py-3.5 text-sm font-semibold text-ink">
                    {OFFICES[0]}
                    <ToggleButton expanded={rootOpen} onClick={() => setRootOpen((o) => !o)} label={OFFICES[0]} />
                  </div>
                  {rootOpen ? (
                    <ul>
                      {roots.map((node) => (
                        <PersonNode key={node.employee.id} node={node} expanded={expandedIds} onToggle={toggle} />
                      ))}
                    </ul>
                  ) : null}
                </li>
              </ul>
            </div>
          </div>
        )}
      </Card>
    </Page>
  );
}
