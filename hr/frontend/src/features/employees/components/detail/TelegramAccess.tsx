// The person's access to the company's Telegram bot, on their profile card: whether their account is bound, the
// one-time `t.me/<bot>?start=emp_…` link that binds it (the Staff page's own invite: POST /api/staff/invite, valid
// 7 days, shown once — only its hash is kept), and unbinding. The row is the platform's staff list (GET /api/staff,
// `staff.view`); inviting and unbinding need `staff.manage`. Hiding is convenience: the server refuses either way.
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Copy, Link2Off, Send } from "lucide-react";
import { toast } from "sonner";
import { useT } from "@/i18n";
import { HttpError, platformGet, platformPost } from "@/lib/http";
import { formatDate } from "@/lib/format";
import { useSession } from "@/lib/session";
import { Badge, Button, Input, Modal } from "@/components/ui";
import { ConfirmDialog } from "@/components/shared";

interface StaffRow {
  id: number;
  full_name: string;
  status: string;
  bound: boolean;
  telegram_name: string;
  invited: boolean;
  invite_expires: string | null;
}

interface Invite {
  link: string;
  days: number;
  expires: string | null;
}

const staffKey = (id: number) => ["staff", "row", id] as const;

async function staffRow(id: number): Promise<StaffRow | null> {
  const answer = await platformGet<{ employees: StaffRow[] }>("staff");
  return answer.employees.find((row) => row.id === id) ?? null;
}

const errorText = (error: unknown, fallback: string) => (error instanceof HttpError && error.message ? error.message : fallback);

function TelegramIcon() {
  return (
    <svg viewBox="0 0 24 24" className="size-[18px]" fill="currentColor" aria-hidden>
      <path d="M21.4 4.6 18.3 19.2c-.2 1-.8 1.3-1.7.8l-4.6-3.4-2.2 2.1c-.2.2-.5.5-1 .5l.4-4.7 8.5-7.7c.4-.3-.1-.5-.6-.2L6.6 13.2 2.1 11.8c-1-.3-1-1 .2-1.5L20 3.5c.8-.3 1.6.2 1.4 1.1Z" />
    </svg>
  );
}

export function TelegramAccess({ staffId }: { staffId: number | null | undefined }) {
  const t = useT();
  const me = useSession((state) => state.me);
  const mayView = Boolean(me?.can("staff.view"));
  const mayManage = Boolean(me?.can("staff.manage"));
  const client = useQueryClient();
  const [invite, setInvite] = useState<Invite | null>(null);
  const [copied, setCopied] = useState(false);
  const [confirmUnbind, setConfirmUnbind] = useState(false);

  const id = typeof staffId === "number" ? staffId : null;
  const row = useQuery({ queryKey: staffKey(id ?? 0), queryFn: () => staffRow(id ?? 0), enabled: mayView && id !== null, retry: false });
  const refresh = () => client.invalidateQueries({ queryKey: ["staff"] });

  const sendInvite = useMutation({
    mutationFn: () => platformPost<Invite>("staff/invite", { id }),
    onSuccess: (answer) => {
      setCopied(false);
      setInvite(answer);
      void refresh();
    },
    onError: (error) => toast.error(errorText(error, t("employees.telegram.inviteError"))),
  });
  const unbind = useMutation({
    mutationFn: () => platformPost("staff/unbind", { id }),
    onSuccess: () => {
      setConfirmUnbind(false);
      toast.success(t("employees.telegram.unbound"));
      void refresh();
    },
    onError: (error) => toast.error(errorText(error, t("employees.telegram.unbindError"))),
  });

  if (!mayView || id === null) return null;
  const person = row.data;

  const copy = async () => {
    if (!invite) return;
    try {
      await navigator.clipboard.writeText(invite.link);
      setCopied(true);
      toast.success(t("employees.telegram.copied"));
    } catch {
      toast.error(t("employees.telegram.copyError"));
    }
  };

  let chip = <Badge tone="neutral" caps={false} size="lg">{t("employees.telegram.notBound")}</Badge>;
  if (person?.bound) {
    chip = (
      <Badge tone="success" caps={false} size="lg">
        {person.telegram_name ? t("employees.telegram.boundAs", { name: person.telegram_name }) : t("employees.telegram.bound")}
      </Badge>
    );
  } else if (person?.invited) {
    chip = (
      <Badge tone="warn" caps={false} size="lg">
        {t("employees.telegram.invited", { date: formatDate(person.invite_expires) })}
      </Badge>
    );
  }

  const active = person?.status === "active";

  return (
    <section aria-labelledby="telegram-access-title" className="flex flex-col gap-3">
      <div className="flex items-center gap-2.5">
        <span className="inline-flex text-info">
          <TelegramIcon />
        </span>
        <h3 id="telegram-access-title" className="text-sm font-bold text-ink">
          {t("employees.telegram.title")}
        </h3>
      </div>
      {row.isLoading ? (
        <p className="text-sm font-medium text-ink-3">{t("employees.telegram.loading")}</p>
      ) : row.isError ? (
        <p className="text-sm font-medium text-danger">{t("employees.telegram.loadError")}</p>
      ) : !person ? (
        <p className="text-sm font-medium text-ink-3">{t("employees.telegram.noRow")}</p>
      ) : (
        <>
          <div>{chip}</div>
          {!active ? <p className="text-xs font-medium text-ink-3">{t("employees.telegram.left")}</p> : null}
          {mayManage && active && !person.bound ? (
            <Button variant="outline" size="sm" fullWidth leadingIcon={<Send />} loading={sendInvite.isPending} onClick={() => sendInvite.mutate()}>
              {person.invited ? t("employees.telegram.reinvite") : t("employees.telegram.invite")}
            </Button>
          ) : null}
          {mayManage && person.bound ? (
            <Button variant="ghost" size="sm" fullWidth leadingIcon={<Link2Off />} className="text-danger" onClick={() => setConfirmUnbind(true)}>
              {t("employees.telegram.unbind")}
            </Button>
          ) : null}
        </>
      )}

      <Modal
        open={invite !== null}
        onOpenChange={(open) => !open && setInvite(null)}
        title={t("employees.telegram.linkTitle")}
        description={t("employees.telegram.linkDescription", { name: person?.full_name ?? "", days: invite?.days ?? 7 })}
        showClose
        footer={
          <>
            <Button variant="outline" onClick={() => setInvite(null)}>
              {t("employees.telegram.close")}
            </Button>
            <Button leadingIcon={copied ? <Check /> : <Copy />} onClick={() => void copy()}>
              {copied ? t("employees.telegram.copiedShort") : t("employees.telegram.copy")}
            </Button>
          </>
        }
      >
        <Input readOnly value={invite?.link ?? ""} aria-label={t("employees.telegram.linkTitle")} onFocus={(event) => event.currentTarget.select()} className="font-mono text-sm" />
        <p className="mt-3 text-sm font-medium text-ink-3">{t("employees.telegram.linkHint", { days: invite?.days ?? 7 })}</p>
      </Modal>

      <ConfirmDialog
        open={confirmUnbind}
        onOpenChange={setConfirmUnbind}
        title={t("employees.telegram.unbindTitle", { name: person?.full_name ?? "" })}
        description={t("employees.telegram.unbindDescription")}
        confirmLabel={t("employees.telegram.unbindConfirm")}
        loading={unbind.isPending}
        hideIcon
        onConfirm={() => unbind.mutate()}
      />
    </section>
  );
}
