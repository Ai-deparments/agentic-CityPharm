// Left profile card of the detail page (frames 23–29): photo, name, status, contacts, links, Action menu.
import type { ReactNode } from "react";
import { Link, useNavigate } from "react-router";
import { ChevronDown, ChevronRight, Download, Globe, Mail, Pencil, Phone, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { employeeById } from "@/data/people";
import { useT } from "@/i18n";
import { fromOdooLive, SourceBadge } from "@/components/shared";
import { Avatar, Button, Card, DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger } from "@/components/ui";
import type { EmployeeRecord } from "../../data/types";
import { StatusMenu } from "../StatusMenu";
import { TelegramAccess } from "./TelegramAccess";

const shortTimezone = (tz: string) => tz.split(" ").slice(0, 2).join(" ");

function ContactRow({ icon, children }: { icon: ReactNode; children: ReactNode }) {
  return (
    <p className="flex min-w-0 items-center gap-3 text-sm font-semibold text-ink">
      <span className="inline-flex shrink-0 text-ink-3 [&_svg]:size-[18px]">{icon}</span>
      <span className="truncate">{children}</span>
    </p>
  );
}

function LinkRow({ label, to, children }: { label: string; to: string; children: ReactNode }) {
  return (
    <Link to={to} className="group/link flex items-center justify-between gap-3 rounded-sm py-1 outline-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand">
      <span className="min-w-0">
        <span className="block text-xs font-medium text-ink-3">{label}</span>
        <span className="mt-1 block text-sm font-semibold text-ink group-hover/link:text-brand">{children}</span>
      </span>
      <ChevronRight className="size-4 shrink-0 text-ink-3" strokeWidth={1.75} aria-hidden />
    </Link>
  );
}

export interface ProfileCardProps {
  employee: EmployeeRecord;
  onEdit: () => void;
  onDelete: () => void;
}

export function ProfileCard({ employee, onEdit, onDelete }: ProfileCardProps) {
  const t = useT();
  const navigate = useNavigate();
  const manager = employeeById(employee.managerId);

  return (
    <Card className="flex flex-col">
      <div className="flex flex-col items-center text-center">
        <Avatar name={employee.name} tint={employee.avatarTint} size="2xl" />
        <h2 className="mt-5 text-xl font-bold text-ink">{employee.name}</h2>
        <p className="mt-1.5 text-sm font-medium text-ink-3">{employee.jobTitle || "-"}</p>
        <StatusMenu employeeId={employee.id} employeeName={employee.name} status={employee.status} className="mt-4" />
        <SourceBadge mark={employee} className="mt-3" />
        {employee.source === "odoo" ? (
          <p className="mt-2 max-w-[260px] text-xs font-medium text-ink-3">{employee.odooArchived ? t("common.source.archivedTip") : t("common.source.odooTip")}</p>
        ) : null}
      </div>
      <span className="my-5 h-px w-full bg-line" aria-hidden />
      <div className="flex flex-col gap-4">
        <ContactRow icon={<Mail strokeWidth={1.75} />}>{employee.email}</ContactRow>
        <ContactRow icon={<Phone strokeWidth={1.75} />}>{employee.phone || "-"}</ContactRow>
        {employee.workPhone ? <ContactRow icon={<Phone strokeWidth={1.75} />}>{employee.workPhone}</ContactRow> : null}
        <ContactRow icon={<Globe strokeWidth={1.75} />}>{shortTimezone(employee.timezone)}</ContactRow>
      </div>
      <span className="my-5 h-px w-full bg-line" aria-hidden />
      <div className="flex flex-col gap-3">
        <LinkRow label={t("common.label.department")} to="/settings/departments">
          {employee.department}
        </LinkRow>
        <LinkRow label={t("common.label.office")} to="/settings/offices">
          {employee.office}
        </LinkRow>
        <LinkRow label={t("common.label.lineManager")} to={manager ? `/employees/${manager.id}` : "/employees"}>
          {manager ? (
            <span className="flex items-center gap-2.5">
              <Avatar name={manager.name} tint={manager.avatarTint} size="sm" />
              {manager.name}
            </span>
          ) : (
            "-"
          )}
        </LinkRow>
      </div>
      {typeof employee.staffId === "number" ? (
        <>
          <span className="my-5 h-px w-full bg-line" aria-hidden />
          <TelegramAccess staffId={employee.staffId} />
        </>
      ) : null}
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button fullWidth className="mt-6" trailingIcon={<ChevronDown />}>
            {t("employees.profile.action")}
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="center" className="w-[244px]">
          <DropdownMenuItem icon={<Pencil />} onSelect={onEdit}>
            {t("employees.profile.editProfile")}
          </DropdownMenuItem>
          <DropdownMenuItem icon={<Download />} onSelect={() => toast.success(t("employees.profile.downloadPreparing", { name: employee.name }))}>
            {t("employees.profile.downloadProfile")}
          </DropdownMenuItem>
          <DropdownMenuItem icon={<Globe />} onSelect={() => navigate("/employees/org-chart")}>
            {t("employees.profile.viewInOrgChart")}
          </DropdownMenuItem>
          <DropdownMenuSeparator />
          <DropdownMenuItem icon={<Trash2 />} tone="danger" onSelect={onDelete} disabled={fromOdooLive(employee)}>
            {fromOdooLive(employee) ? t("common.source.deleteInOdoo") : t("employees.profile.deleteEmployee")}
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
    </Card>
  );
}
