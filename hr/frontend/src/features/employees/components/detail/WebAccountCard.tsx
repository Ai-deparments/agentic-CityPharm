// Which web account is this employee (03.12): the HR person's own account bound to their employee record, so the
// tasks for «HR», the Mini App's HR board and «not one's own request» know who they are. Shown with hr.settings.edit
// (the server checks it again: GET/POST /api/hr/employees/<id>/web-account); an account is bound to one person only.
import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Badge, Button, Select } from "@/components/ui";
import { useT } from "@/i18n";
import { HttpError, get, post } from "@/lib/http";
import { useSession } from "@/lib/session";
import { SectionCard } from "./SectionCard";

interface Account {
  id: number;
  username: string;
  displayName: string;
  status: string;
}

interface AccountState {
  linked: Account | null;
  options: Account[];
}

const key = (id: string) => ["employees", "web-account", id] as const;

export function WebAccountCard({ employeeId }: { employeeId: string }) {
  const t = useT();
  const me = useSession((state) => state.me);
  const allowed = Boolean(me?.can("hr.settings.edit"));
  const client = useQueryClient();
  const path = `employees/${encodeURIComponent(employeeId)}/web-account`;
  const state = useQuery({ queryKey: key(employeeId), queryFn: () => get<AccountState>(path), enabled: allowed, retry: false });
  const [choice, setChoice] = useState("");
  useEffect(() => setChoice(""), [state.data?.linked?.id]);

  const save = useMutation({
    mutationFn: (userId: number | null) => post<AccountState>(path, { userId }),
    onSuccess: (next, userId) => {
      client.setQueryData(key(employeeId), next);
      toast.success(userId === null ? t("employees.account.unlinked") : t("employees.account.linked"));
    },
    onError: (error) => toast.error(error instanceof HttpError && error.message ? error.message : t("employees.account.error")),
  });

  if (!allowed) return null;
  const linked = state.data?.linked ?? null;
  const options = (state.data?.options ?? []).map((a) => ({ value: String(a.id), label: `${a.displayName} (${a.username})` }));

  return (
    <SectionCard title={t("employees.account.title")}>
      <p className="mb-4 text-sm text-ink-2">{t("employees.account.hint")}</p>
      {linked ? (
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex min-w-0 items-center gap-3">
            <span className="truncate font-semibold text-ink">{linked.displayName}</span>
            <span className="text-sm text-ink-3">{linked.username}</span>
            {linked.status !== "active" ? <Badge tone="warn" caps={false} size="sm">{t("employees.account.disabled")}</Badge> : null}
          </div>
          <Button variant="secondary" size="sm" loading={save.isPending} onClick={() => save.mutate(null)}>
            {t("employees.account.unlink")}
          </Button>
        </div>
      ) : options.length === 0 ? (
        <p className="text-sm text-ink-3">{state.isLoading ? "…" : t("employees.account.none")}</p>
      ) : (
        <div className="flex flex-wrap items-center gap-3">
          <Select
            className="w-[320px]"
            aria-label={t("employees.account.pick")}
            placeholder={t("employees.account.pick")}
            options={options}
            value={choice}
            onValueChange={setChoice}
          />
          <Button size="sm" disabled={!choice} loading={save.isPending} onClick={() => save.mutate(Number(choice))}>
            {t("employees.account.link")}
          </Button>
        </div>
      )}
    </SectionCard>
  );
}
