import { useMemo } from "react";
import { SourceBadge } from "@/components/shared";
import { Pencil, Plus } from "lucide-react";
import { cn } from "@/lib/cn";
import { t } from "@/i18n";
import type { Department } from "../data/types";

export interface OrgTreeProps {
  departments: readonly Department[];
  onEdit: (department: Department) => void;
  onAddChild: (parent: Department) => void;
}

interface TreeNode {
  department: Department;
  children: TreeNode[];
}

function buildTree(departments: readonly Department[]): TreeNode[] {
  const byParent = new Map<string | null, Department[]>();
  const ids = new Set(departments.map((d) => d.id));
  for (const d of departments) {
    // Orphans (parent deleted) become roots.
    const key = d.parentId && ids.has(d.parentId) ? d.parentId : null;
    byParent.set(key, [...(byParent.get(key) ?? []), d]);
  }
  const grow = (parentId: string | null): TreeNode[] => (byParent.get(parentId) ?? []).map((department) => ({ department, children: grow(department.id) }));
  return grow(null);
}

/** Frame 109 — department org chart: bordered nodes with a navy pencil (edit) and a green "+" (add child), joined by thin connectors. */
export function OrgTree({ departments, onEdit, onAddChild }: OrgTreeProps) {
  const roots = useMemo(() => buildTree(departments), [departments]);
  return (
    <div className="overflow-x-auto pb-4 pt-1 [scrollbar-width:thin]">
      <ul className="flex min-w-max justify-center">
        {roots.map((node) => (
          <TreeBranch key={node.department.id} node={node} root onEdit={onEdit} onAddChild={onAddChild} />
        ))}
      </ul>
    </div>
  );
}

const CONNECTORS = cn(
  "before:absolute before:right-1/2 before:top-0 before:h-6 before:w-1/2 before:border-t before:border-line before:content-['']",
  "after:absolute after:left-1/2 after:top-0 after:h-6 after:w-1/2 after:border-l after:border-t after:border-line after:content-['']",
  "first:before:border-0 last:after:border-0 last:before:border-r last:before:rounded-tr-md first:after:rounded-tl-md",
  "only:pt-0 only:before:hidden only:after:hidden",
);

function TreeBranch({ node, root = false, onEdit, onAddChild }: { node: TreeNode; root?: boolean; onEdit: OrgTreeProps["onEdit"]; onAddChild: OrgTreeProps["onAddChild"] }) {
  const { department, children } = node;
  return (
    <li className={cn("relative flex flex-col items-center px-1", !root && cn("pt-6", CONNECTORS))}>
      <div className="relative z-[1] min-w-[76px] rounded-control border border-line bg-surface px-5 py-[17px] text-center text-sm font-bold text-ink">
        <span className="block whitespace-nowrap">{department.name}</span>
        <SourceBadge mark={department} className="mt-1.5" />
        <button
          type="button"
          aria-label={t("settings.departments.editAria", { name: department.name })}
          onClick={() => onEdit(department)}
          className="absolute -right-2 -top-2 grid size-5 place-items-center rounded-full bg-navy-900 text-white outline-none transition-transform duration-150 ease-out hover:scale-110 focus-visible:shadow-focus active:scale-95"
        >
          <Pencil className="size-2.5" strokeWidth={2.5} aria-hidden />
        </button>
        <button
          type="button"
          aria-label={t("settings.departments.addChildAria", { name: department.name })}
          onClick={() => onAddChild(department)}
          className="absolute -bottom-[11px] left-1/2 grid size-[22px] -translate-x-1/2 place-items-center rounded-full bg-brand text-white outline-none transition-transform duration-150 ease-out hover:scale-110 focus-visible:shadow-focus active:scale-95"
        >
          <Plus className="size-3" strokeWidth={3} aria-hidden />
        </button>
      </div>
      {children.length > 0 ? (
        <ul className="relative flex pt-6 before:absolute before:left-1/2 before:top-0 before:h-6 before:border-l before:border-line before:content-['']">
          {children.map((child) => (
            <TreeBranch key={child.department.id} node={child} onEdit={onEdit} onAddChild={onAddChild} />
          ))}
        </ul>
      ) : null}
    </li>
  );
}
