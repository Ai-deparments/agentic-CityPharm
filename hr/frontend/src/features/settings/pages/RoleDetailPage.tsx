import { useMemo, useState } from "react";
import { Navigate, useNavigate, useParams, useSearchParams } from "react-router";
import { toast } from "sonner";
import { tEnum, useT } from "@/i18n";
import { ChevronDown, ChevronLeft, Lock, Pencil, Trash2, UserPlus } from "lucide-react";
import { employeeById, type Employee } from "@/data/people";
import { employeeOr, useDirectory } from "@/lib/directory";
import { cn } from "@/lib/cn";
import {
  Avatar,
  Badge,
  Card,
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
  IconButton,
  Popover,
  PopoverAnchor,
  PopoverContent,
  SearchInput,
  Select,
  Skeleton,
  Tabs,
  TabsList,
  TabsTrigger,
  Tooltip,
} from "@/components/ui";
import { ConfirmDialog, DataTable, EmptyState, PersonCell, type DataTableColumn } from "@/components/shared";
import { useRole, useRoleMutations } from "../api/queries";
import { PERMISSION_LEVELS, PERMISSION_SECTIONS } from "../data/seed";
import type { PermissionLevel, PermissionScope, Role } from "../data/types";
import { SettingsErrorState } from "../components/SettingsStates";

type Tab = "permission" | "member";

const SCOPES: PermissionScope[] = ["all", "team", "self"];
const SCOPE_OPTIONS = SCOPES.map((value) => ({ value, label: tEnum("settings.permissionScope", value) }));
const levelLabel = (level: PermissionLevel) => tEnum("settings.permissionLevel", level);
const sectionLabel = (section: string) => tEnum("settings.permissionSection", section);

/** Frames 114–115 — role detail: Permission tab (scope + section matrix) and Member tab (add-member search + table). */
export function RoleDetailPage() {
  const t = useT();
  const { roleId = "" } = useParams();
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const tab: Tab = params.get("tab") === "member" ? "member" : "permission";
  const role = useRole(roleId);

  if (role.isError) {
    return <Navigate to="/settings/permissions" replace />;
  }

  return (
    <Card padding="md" className="flex flex-col">
      <div className="flex items-center gap-3">
        <IconButton variant="ghost" size="md" aria-label={t("settings.roleDetail.back")} className="-ml-2 text-ink-3" onClick={() => navigate("/settings/permissions")}>
          <ChevronLeft />
        </IconButton>
        <div className="min-w-0">
          {role.data ? (
            <>
              <div className="flex items-center gap-3">
                <h2 className="text-xl font-semibold text-ink">{role.data.name}</h2>
                {role.data.isDefault ? <Badge tone="neutral">{t("settings.roles.default")}</Badge> : null}
              </div>
              <p className="mt-2 text-sm font-medium text-ink-2">{role.data.description}</p>
            </>
          ) : (
            <div className="flex flex-col gap-3" aria-busy>
              <Skeleton className="h-5 w-40" />
              <Skeleton className="h-3.5 w-[420px]" />
            </div>
          )}
        </div>
      </div>

      <Tabs value={tab} onValueChange={(next) => setParams(next === "member" ? { tab: "member" } : {}, { replace: true })} className="mt-6">
        <TabsList>
          <TabsTrigger value="permission">{t("settings.roleDetail.tab.permission")}</TabsTrigger>
          <TabsTrigger value="member">{t("settings.roleDetail.tab.member")}</TabsTrigger>
        </TabsList>
      </Tabs>

      <div className="pt-6">
        {role.isLoading ? (
          <Skeleton shape="block" className="h-[480px] w-full rounded-card" />
        ) : role.data ? (
          tab === "permission" ? (
            <PermissionTab role={role.data} />
          ) : (
            <MemberTab role={role.data} />
          )
        ) : (
          <SettingsErrorState onRetry={() => role.refetch()} />
        )}
      </div>
    </Card>
  );
}

// ---------------------------------------------------------------- Permission tab

interface PermissionRow {
  id: string;
  section: string;
  level: PermissionLevel;
}

function PermissionTab({ role }: { role: Role }) {
  const t = useT();
  const { setPermission, setScope } = useRoleMutations(role.id);
  const rows = useMemo<PermissionRow[]>(() => PERMISSION_SECTIONS.map((section) => ({ id: section, section, level: role.permissions[section] ?? "none" })), [role.permissions]);

  const columns = useMemo<DataTableColumn<PermissionRow>[]>(
    () => [
      { id: "section", header: t("settings.roleDetail.column.section"), accessor: (row) => sectionLabel(row.section), sortable: false },
      {
        id: "level",
        header: t("settings.roleDetail.column.permission"),
        align: "right",
        width: 220,
        cell: (row) => (
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <button
                type="button"
                aria-label={t("settings.roleDetail.permissionAria", { section: sectionLabel(row.section), level: levelLabel(row.level) })}
                className="group/level inline-flex h-9 items-center gap-2 rounded-sm px-2 text-sm font-medium text-ink outline-none transition-colors duration-150 hover:bg-subtle focus-visible:shadow-focus data-[state=open]:bg-subtle"
              >
                <Pencil className="size-4 text-ink-3" strokeWidth={1.75} aria-hidden />
                <span className={cn("min-w-[72px] whitespace-nowrap text-left", row.level === "none" && "text-ink-3")}>{levelLabel(row.level)}</span>
                <ChevronDown className="size-4 text-ink-3 transition-transform duration-200 group-data-[state=open]/level:rotate-180" strokeWidth={1.75} aria-hidden />
              </button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="min-w-[180px]">
              <DropdownMenuRadioGroup
                value={row.level}
                onValueChange={(value) =>
                  setPermission.mutate(
                    { id: role.id, section: row.section, level: value as PermissionLevel },
                    { onSuccess: () => toast.success(`${sectionLabel(row.section)}: ${levelLabel(value as PermissionLevel)}`) },
                  )
                }
              >
                {PERMISSION_LEVELS.map((level) => (
                  <DropdownMenuRadioItem key={level} value={level}>
                    {levelLabel(level)}
                  </DropdownMenuRadioItem>
                ))}
              </DropdownMenuRadioGroup>
            </DropdownMenuContent>
          </DropdownMenu>
        ),
      },
    ],
    [role.id, setPermission, t],
  );

  return (
    <div className="flex flex-col gap-6">
      <Card variant="bordered" padding="md" className="flex items-start justify-between gap-6">
        <div className="min-w-0">
          <h3 className="text-lg font-semibold text-ink">{t("settings.roleDetail.scopeTitle")}</h3>
          <Select
            aria-label={t("settings.roleDetail.scopeAria")}
            options={SCOPE_OPTIONS}
            value={role.scope}
            onValueChange={(scope) =>
              role.isDefault
                ? toast.info(t("settings.roleDetail.scopeLockedToast"))
                : setScope.mutate({ id: role.id, scope }, { onSuccess: () => toast.success(t("settings.roleDetail.scopeUpdated")) })
            }
            className="mt-4 w-[250px]"
          />
        </div>
        {role.isDefault ? (
          <Tooltip content={t("settings.roleDetail.lockTooltip")}>
            <span
              tabIndex={0}
              aria-label={t("settings.roleDetail.lockAria")}
              className="mt-3 grid size-16 shrink-0 place-items-center rounded-full border-[6px] border-yellow bg-surface text-ink outline-none focus-visible:shadow-focus"
            >
              <Lock className="size-5" strokeWidth={2.25} aria-hidden />
            </span>
          </Tooltip>
        ) : null}
      </Card>
      <DataTable aria-label={t("settings.roleDetail.permissionsTableAria", { name: role.name })} columns={columns} data={rows} footer="none" defaultPageSize={50} density="md" />
    </div>
  );
}

// ---------------------------------------------------------------- Member tab

interface MemberRow {
  id: string;
  employee: Employee;
}

function MemberTab({ role }: { role: Role }) {
  const directory = useDirectory();
  const EMPLOYEES = directory.employees;
  const t = useT();
  const { addMember, removeMember } = useRoleMutations(role.id);
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const [removing, setRemoving] = useState<Employee | null>(null);

  const members = useMemo<MemberRow[]>(
    // An account without an HR employee record (or outside this account's directory) keeps the name the server sent.
    () =>
      role.memberIds
        .map((id, i) => employeeOr(id, (role as { members?: { displayName: string }[] }).members?.[i]?.displayName))
        .filter((e): e is Employee => Boolean(e))
        .map((employee) => ({ id: employee.id, employee })),
    [role],
  );

  const candidates = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return [];
    return EMPLOYEES.filter((e) => !role.memberIds.includes(e.id) && (e.name.toLowerCase().includes(q) || e.email.toLowerCase().includes(q))).slice(0, 6);
  }, [query, role.memberIds, EMPLOYEES]);

  const add = (employee: Employee) => {
    addMember.mutate(
      { id: role.id, employeeId: employee.id },
      {
        onSuccess: () => {
          toast.success(t("settings.roleDetail.toast.added", { name: employee.name, role: role.name }));
          setQuery("");
          setOpen(false);
        },
        onError: () => toast.error(t("settings.roleDetail.toast.addFailed")),
      },
    );
  };

  const confirmRemove = () => {
    if (!removing) return;
    removeMember.mutate(
      { id: role.id, employeeId: removing.id },
      {
        onSuccess: () => {
          toast.success(t("settings.roleDetail.toast.removed", { name: removing.name, role: role.name }));
          setRemoving(null);
        },
        onError: () => toast.error(t("settings.roleDetail.toast.removeFailed")),
      },
    );
  };

  const columns = useMemo<DataTableColumn<MemberRow>[]>(
    () => [
      {
        id: "member",
        header: t("settings.roleDetail.column.member"),
        accessor: (row) => row.employee.name,
        sortable: false,
        minWidth: 260,
        cell: (row) => <PersonCell name={row.employee.name} avatar={<Avatar name={row.employee.name} tint={row.employee.avatarTint} size="xs" />} />,
      },
      { id: "email", header: t("common.label.email"), accessor: (row) => row.employee.email, sortable: false },
      {
        id: "actions",
        header: t("common.label.action"),
        align: "right",
        width: 100,
        cell: (row) => (
          <span className="flex justify-end">
            <IconButton tone="delete" aria-label={t("settings.roleDetail.removeAria", { name: row.employee.name })} onClick={() => setRemoving(row.employee)}>
              <Trash2 />
            </IconButton>
          </span>
        ),
      },
    ],
    [t],
  );

  return (
    <div className="flex flex-col gap-6">
      <Card variant="bordered" padding="md" className="flex items-center justify-between gap-6">
        <h3 className="whitespace-nowrap text-lg font-semibold text-ink">{t("settings.roleDetail.addMember")}</h3>
        <Popover open={open && candidates.length > 0} onOpenChange={setOpen}>
          <PopoverAnchor asChild>
            <div className="w-[430px]">
              <SearchInput
                aria-label={t("settings.roleDetail.searchMember")}
                placeholder={t("settings.roleDetail.searchMember")}
                value={query}
                onValueChange={(v) => {
                  setQuery(v);
                  setOpen(true);
                }}
                onFocus={() => setOpen(true)}
                autoComplete="off"
              />
            </div>
          </PopoverAnchor>
          <PopoverContent align="end" padding="sm" className="w-[430px]" onOpenAutoFocus={(e) => e.preventDefault()}>
            <ul role="listbox" aria-label={t("settings.roleDetail.candidatesAria")} className="flex flex-col">
              {candidates.map((employee) => (
                <li key={employee.id}>
                  <button
                    type="button"
                    role="option"
                    aria-selected={false}
                    onClick={() => add(employee)}
                    className="flex w-full items-center justify-between gap-3 rounded-sm px-3 py-2 text-left outline-none transition-colors duration-150 hover:bg-subtle focus-visible:bg-subtle"
                  >
                    <PersonCell name={employee.name} secondary={employee.email} avatar={<Avatar name={employee.name} tint={employee.avatarTint} size="sm" />} />
                    <UserPlus className="size-4 text-brand" aria-hidden />
                  </button>
                </li>
              ))}
            </ul>
          </PopoverContent>
        </Popover>
      </Card>
      <DataTable
        aria-label={t("settings.roleDetail.membersTableAria", { name: role.name })}
        columns={columns}
        data={members}
        footer="pages"
        defaultPageSize={5}
        density="md"
        entityLabel={t("settings.roleDetail.memberEntity")}
        empty={<EmptyState size="sm" title={t("settings.roleDetail.emptyMembersTitle")} description={t("settings.roleDetail.emptyMembersDescription")} />}
      />
      <ConfirmDialog
        open={removing !== null}
        onOpenChange={(next) => !next && setRemoving(null)}
        title={t("settings.roleDetail.removeTitle")}
        description={t("settings.roleDetail.removeDescription", { name: removing?.name ?? t("settings.roleDetail.thisMember"), role: role.name })}
        confirmLabel={t("common.action.remove")}
        cancelLabel={t("common.confirm.cancel")}
        loading={removeMember.isPending}
        onConfirm={confirmRemove}
      />
    </div>
  );
}
