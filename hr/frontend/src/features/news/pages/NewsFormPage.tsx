import { useEffect, useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { useNavigate, useParams } from "react-router";
import { toast } from "sonner";
import { z } from "zod";
import { Button, Card, Field, Input, Select, Skeleton } from "@/components/ui";
import { EmptyState, FileField, Page, PageHeader, RichTextEditor } from "@/components/shared";
import { t, useT } from "@/i18n";
import { useCreateNews, useNewsArticle, useUpdateNews } from "../api/hooks";
import { SHARE_VALUES, shareOptions, type NewsArticle, type NewsStatus } from "../data/news";

const schema = z.object({
  title: z.string().trim().min(1, t("news.validation.titleRequired")).max(120, t("news.validation.titleTooLong")),
  share: z.enum(SHARE_VALUES, { message: t("news.validation.shareRequired") }),
  body: z.string().min(1, t("news.validation.bodyRequired")),
});

type FormValues = z.infer<typeof schema>;

const readAsDataUrl = (file: File) =>
  new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(new Error(t("news.error.coverRead")));
    reader.readAsDataURL(file);
  });

/** Frames 94 (edit) and 95 (create). The same form; the footer buttons differ. */
export function NewsFormPage({ mode }: { mode: "create" | "edit" }) {
  const t = useT();
  const { newsId } = useParams<{ newsId: string }>();
  const navigate = useNavigate();
  const { data: article, isLoading, isError, error } = useNewsArticle(mode === "edit" ? newsId : undefined);

  if (mode === "edit" && isLoading) {
    return (
      <Page>
        <Card padding="lg" aria-busy="true" aria-label={t("news.form.loading")}>
          <Skeleton className="h-7 w-44" />
          <div className="mt-8 rounded-card border border-line p-7">
            <Skeleton className="h-3.5 w-16" />
            <Skeleton shape="block" className="mt-3 h-[52px] w-full" />
            <Skeleton className="mt-7 h-3.5 w-20" />
            <Skeleton shape="block" className="mt-3 h-[280px] w-full" />
          </div>
        </Card>
      </Page>
    );
  }

  if (mode === "edit" && (isError || !article)) {
    return (
      <Page>
        <Card padding="lg">
          <PageHeader title={t("news.form.editTitle")} backTo="/news" />
          <EmptyState
            className="mt-6"
            framed
            title={t("news.error.notFoundTitle")}
            description={error instanceof Error ? error.message : t("news.error.notFound")}
            action={
              <Button variant="secondary" onClick={() => navigate("/news")}>
                {t("news.action.backToList")}
              </Button>
            }
          />
        </Card>
      </Page>
    );
  }

  return <NewsForm mode={mode} article={article} />;
}

function NewsForm({ mode, article }: { mode: "create" | "edit"; article: NewsArticle | undefined }) {
  const t = useT();
  const navigate = useNavigate();
  const create = useCreateNews();
  const update = useUpdateNews();
  const [cover, setCover] = useState<File | null>(null);
  const [coverUrl, setCoverUrl] = useState<string | null>(article?.coverUrl ?? null);
  const [pendingStatus, setPendingStatus] = useState<NewsStatus | null>(null);

  const {
    register,
    control,
    handleSubmit,
    formState: { errors },
  } = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: { title: article?.title ?? "", share: article?.share ?? "everyone", body: article?.body ?? "" },
  });

  useEffect(() => {
    if (!cover) return;
    let cancelled = false;
    readAsDataUrl(cover)
      .then((url) => !cancelled && setCoverUrl(url))
      .catch((err: Error) => toast.error(t("news.toast.coverError"), { description: err.message }));
    return () => {
      cancelled = true;
    };
  }, [cover, t]);

  const busy = create.isPending || update.isPending;
  const backTo = mode === "edit" && article ? `/news/${article.id}` : "/news";

  const submit = (status: NewsStatus) =>
    handleSubmit((values) => {
      setPendingStatus(status);
      const input = { ...values, status, coverUrl };
      if (mode === "edit" && article) {
        update.mutate(
          { id: article.id, input },
          {
            onSuccess: (saved) => {
              toast.success(t("news.toast.updated"), { description: t("news.toast.savedHint", { title: saved.title }) });
              navigate(`/news/${saved.id}`);
            },
            onError: (err) => toast.error(t("news.toast.saveError"), { description: err.message }),
            onSettled: () => setPendingStatus(null),
          },
        );
      } else {
        create.mutate(input, {
          onSuccess: (saved) => {
            const published = status === "PUBLISHED";
            toast.success(published ? t("news.toast.published") : t("news.toast.draftSaved"), {
              description: published ? t("news.toast.publishedHint", { title: saved.title }) : t("news.toast.draftSavedHint", { title: saved.title }),
            });
            navigate(`/news/${saved.id}`, { replace: true });
          },
          onError: (err) => toast.error(t("news.toast.createError"), { description: err.message }),
          onSettled: () => setPendingStatus(null),
        });
      }
    });

  return (
    <Page>
      <Card padding="lg">
        <PageHeader title={mode === "edit" ? t("news.form.editTitle") : t("news.form.createTitle")} backTo={backTo} />
        <form
          noValidate
          className="mt-7 rounded-card border border-line p-7"
          onSubmit={(event) => {
            event.preventDefault();
            void submit(mode === "edit" ? (article?.status ?? "PUBLISHED") : "PUBLISHED")();
          }}
        >
          <div className="grid grid-cols-1 gap-x-6 gap-y-7 md:grid-cols-[minmax(0,1fr)_224px]">
            <Field label={t("news.form.title")} required error={errors.title?.message}>
              <Input placeholder={t("news.form.titlePlaceholder")} maxLength={120} {...register("title")} />
            </Field>
            <Field label={t("news.form.share")} required error={errors.share?.message}>
              <Controller
                control={control}
                name="share"
                render={({ field }) => <Select options={shareOptions()} value={field.value} onValueChange={field.onChange} onBlur={field.onBlur} aria-label={t("news.form.share")} />}
              />
            </Field>
            <Field label={t("news.form.body")} required error={errors.body?.message} className="md:col-span-full">
              <Controller
                control={control}
                name="body"
                render={({ field }) => (
                  <RichTextEditor value={field.value} onChange={field.onChange} onBlur={field.onBlur} placeholder={t("news.form.bodyPlaceholder")} minHeight={mode === "edit" ? 420 : 150} />
                )}
              />
            </Field>
            <Field label={t("news.form.cover")} hint={t("news.form.coverHint")} className="md:col-span-full">
              <FileField
                accept="image/*"
                maxSizeMb={2}
                placeholder={t("news.form.coverPlaceholder")}
                fileName={coverUrl && !cover ? t("news.form.coverCurrent") : null}
                value={cover}
                onChange={(file) => {
                  setCover(file);
                  if (!file) setCoverUrl(null);
                }}
              />
            </Field>
          </div>

          <div className="mt-7 flex items-center gap-4">
            {mode === "edit" ? (
              <>
                <Button type="button" variant="secondary" className="min-w-[176px]" onClick={() => navigate(backTo)} disabled={busy}>
                  {t("common.action.cancel")}
                </Button>
                <Button type="submit" className="min-w-[176px]" loading={busy}>
                  {t("common.action.save")}
                </Button>
              </>
            ) : (
              <>
                <Button type="button" variant="secondary" className="min-w-[176px]" loading={busy && pendingStatus === "DRAFT"} disabled={busy && pendingStatus !== "DRAFT"} onClick={() => void submit("DRAFT")()}>
                  {t("news.form.saveDraft")}
                </Button>
                <Button type="submit" className="min-w-[176px]" loading={busy && pendingStatus === "PUBLISHED"} disabled={busy && pendingStatus !== "PUBLISHED"}>
                  {t("news.form.publish")}
                </Button>
              </>
            )}
          </div>
        </form>
      </Card>
    </Page>
  );
}
