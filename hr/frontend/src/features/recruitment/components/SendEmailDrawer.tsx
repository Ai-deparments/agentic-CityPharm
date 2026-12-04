import { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { Avatar } from "@/components/ui/avatar";
import { Button } from "@/components/ui/button";
import { Drawer } from "@/components/ui/drawer";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { RichTextEditor } from "@/components/shared/rich-text-editor";
import { useT } from "@/i18n";
import { useJob, useSendEmail, useTemplates } from "../api/hooks";
import { candidateName, type Candidate } from "../data/types";
import { renderTemplate } from "../data/helpers";

export interface SendEmailDrawerProps {
  candidate: Candidate | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

/** "Send Email to Candidate" (frame 64): template select fills the subject and body; To shows the recipient chip. */
export function SendEmailDrawer({ candidate, open, onOpenChange }: SendEmailDrawerProps) {
  const t = useT();
  const templates = useTemplates();
  const job = useJob(candidate?.jobId);
  const send = useSendEmail();
  const [templateId, setTemplateId] = useState("");
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [errors, setErrors] = useState<{ templateId?: string; subject?: string; body?: string }>({});

  const options = useMemo(() => (templates.data ?? []).map((t) => ({ value: t.id, label: t.name })), [templates.data]);

  // Default to the template that matches the candidate's stage, else Auto Confirmation.
  useEffect(() => {
    if (!open || !candidate || !templates.data) return;
    const match = templates.data.find((t) => t.stageId === candidate.stageId) ?? templates.data.find((t) => t.id === "tpl-auto-confirmation") ?? templates.data[0];
    setTemplateId(match?.id ?? "");
    setErrors({});
  }, [open, candidate, templates.data]);

  useEffect(() => {
    const template = templates.data?.find((t) => t.id === templateId);
    if (!template) return;
    setSubject(renderTemplate(template.subject, candidate, job.data));
    setBody(renderTemplate(template.body, candidate, job.data));
  }, [templateId, templates.data, candidate, job.data]);

  const submit = () => {
    if (!candidate) return;
    const next: typeof errors = {};
    if (!templateId) next.templateId = t("recruitment.sendEmail.validation.template");
    if (!subject.trim()) next.subject = t("recruitment.sendEmail.validation.subject");
    if (!body.trim()) next.body = t("recruitment.sendEmail.validation.body");
    setErrors(next);
    if (Object.keys(next).length > 0) return;
    send.mutate(
      { id: candidate.id, templateId, subject: subject.trim(), body },
      {
        onSuccess: (saved) => {
          onOpenChange(false);
          const telegram = saved.emails[0]?.delivery === "TELEGRAM_QUEUED";
          toast.success(t(telegram ? "recruitment.sendEmail.sentTelegram" : "recruitment.sendEmail.recorded", { name: candidateName(candidate) }));
        },
        onError: () => toast.error(t("recruitment.sendEmail.error")),
      },
    );
  };

  return (
    <Drawer
      open={open}
      onOpenChange={(next) => !send.isPending && onOpenChange(next)}
      size="lg"
      title={t("recruitment.sendEmail.title")}
      onSubmit={(event) => {
        event.preventDefault();
        submit();
      }}
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)} disabled={send.isPending}>
            {t("common.action.back")}
          </Button>
          <Button type="submit" loading={send.isPending}>
            {t("common.action.send")}
          </Button>
        </>
      }
    >
      <Field label={t("recruitment.sendEmail.template")} required error={errors.templateId}>
        <Select options={options} value={templateId} onValueChange={setTemplateId} placeholder={t("recruitment.sendEmail.selectTemplate")} disabled={templates.isLoading} />
      </Field>
      <div className="mt-7 overflow-hidden rounded-card border border-line">
        <div className="flex min-h-[72px] items-center gap-4 border-b border-line px-6 py-4 text-sm font-medium text-ink">
          <span>{t("recruitment.sendEmail.to")}</span>
          {candidate ? (
            <span className="inline-flex items-center gap-2 rounded-full bg-subtle py-1 pl-1 pr-3 text-xs font-semibold text-ink">
              <Avatar name={candidateName(candidate)} tint={candidate.avatarTint} size="xs" />
              {candidateName(candidate)}
            </span>
          ) : null}
        </div>
        <div className="flex items-center gap-3 border-b border-line px-6 text-sm font-medium text-ink">
          <label htmlFor="send-email-subject" className="shrink-0">
            {t("recruitment.sendEmail.subject")}
          </label>
          <Input
            id="send-email-subject"
            value={subject}
            onChange={(event) => setSubject(event.target.value)}
            placeholder={t("recruitment.sendEmail.subjectPlaceholder")}
            invalid={Boolean(errors.subject)}
            size="sm"
            wrapperClassName="h-[60px] flex-1 border-0 bg-transparent px-0 shadow-none focus-within:shadow-none"
            aria-invalid={Boolean(errors.subject) || undefined}
          />
        </div>
        <RichTextEditor value={body} onChange={setBody} minHeight={360} invalid={Boolean(errors.body)} className="rounded-none border-0 [&_p+p]:mt-4!" aria-label={t("recruitment.sendEmail.bodyAria")} />
      </div>
      {errors.subject || errors.body ? <p className="mt-2 text-xs font-medium text-danger">{errors.subject ?? errors.body}</p> : null}
      <p className="mt-4 rounded-sm bg-subtle px-4 py-3 text-xs font-medium leading-5 text-ink-2">{t("recruitment.sendEmail.channelNote")}</p>
    </Drawer>
  );
}
