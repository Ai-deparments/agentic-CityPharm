import { useT } from "@/i18n";
import { useState } from "react";
import { Globe, Plus } from "lucide-react";
import { Button, Skeleton } from "@/components/ui";
import { EmptyState } from "@/components/shared";
import { useDepartments } from "../api/queries";
import { SettingsCard } from "../components/SettingsCard";
import { SettingsErrorState } from "../components/SettingsStates";
import { OrgTree } from "../components/OrgTree";
import { DepartmentDrawer, type DepartmentDrawerState } from "../components/DepartmentDrawer";

/** Frames 109–110 — Department org tree with the "Add New Department" drawer. */
export function DepartmentsPage() {
  const t = useT();
  const departments = useDepartments();
  const [drawer, setDrawer] = useState<DepartmentDrawerState>(null);

  return (
    <SettingsCard title={t("settings.departments.title")}>
      {departments.isLoading ? (
        <TreeSkeleton />
      ) : departments.isError ? (
        <SettingsErrorState onRetry={() => departments.refetch()} />
      ) : departments.data && departments.data.length > 0 ? (
        <OrgTree
          departments={departments.data}
          onEdit={(department) => setDrawer({ mode: "edit", department })}
          onAddChild={(parent) => setDrawer({ mode: "create", parent })}
        />
      ) : (
        <EmptyState
          illustration={<Globe className="size-12 text-ink-3" strokeWidth={1.25} />}
          title={t("settings.departments.emptyTitle")}
          description={t("settings.departments.emptyDescription")}
          action={
            <Button leadingIcon={<Plus />} onClick={() => setDrawer({ mode: "create", parent: null })}>
              {t("common.action.addNew")}
            </Button>
          }
        />
      )}
      <DepartmentDrawer state={drawer} onClose={() => setDrawer(null)} departments={departments.data ?? []} />
    </SettingsCard>
  );
}

function TreeSkeleton() {
  return (
    <div className="flex flex-col items-center gap-8 py-2" aria-busy>
      <Skeleton shape="block" className="h-[52px] w-[150px] rounded-control" />
      <div className="flex gap-4">
        {[76, 130, 150, 140, 110, 96].map((w, i) => (
          <Skeleton key={i} shape="block" className="h-[52px] rounded-control" style={{ width: w }} />
        ))}
      </div>
      <div className="flex gap-4">
        <Skeleton shape="block" className="h-[52px] w-[150px] rounded-control" />
        <Skeleton shape="block" className="h-[52px] w-[120px] rounded-control" />
      </div>
    </div>
  );
}
