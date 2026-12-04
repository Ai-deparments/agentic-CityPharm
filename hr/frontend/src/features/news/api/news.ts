// Typed async services for News, over /api/hr/news/* (hrapp/apps/hr/documents).
// The server's numeric ids become strings here: the pages keep them in routes and compare them as text.
import { get, post } from "@/lib/http";
import type { NewsArticle, NewsShare, NewsStatus } from "../data/news";

export interface NewsListParams {
  q?: string;
  status?: NewsStatus | "";
  from?: string | null;
  to?: string | null;
}

export interface NewsInput {
  title: string;
  body: string;
  share: NewsShare;
  status: NewsStatus;
  coverUrl?: string | null;
}

interface WireNews extends Omit<NewsArticle, "id" | "authorId" | "authorName"> {
  id: number;
  authorId: string | null;
  authorName?: string | null;
}

const toArticle = (row: WireNews): NewsArticle => ({
  id: String(row.id),
  title: row.title,
  body: row.body,
  authorId: row.authorId ?? "",
  authorName: row.authorName ?? "",
  status: row.status,
  share: row.share,
  coverUrl: row.coverUrl,
  date: row.date,
  createdAt: row.createdAt,
  updatedAt: row.updatedAt,
});

const at = (id: string) => encodeURIComponent(id);

export const stripHtml = (html: string) => html.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim();

export async function listNews(params: NewsListParams = {}): Promise<NewsArticle[]> {
  const { items } = await get<{ items: WireNews[] }>("news", { q: params.q?.trim(), status: params.status, from: params.from, to: params.to });
  return items.map(toArticle);
}

export async function getNews(id: string): Promise<NewsArticle> {
  return toArticle(await get<WireNews>(`news/${at(id)}`));
}

export async function createNews(input: NewsInput): Promise<NewsArticle> {
  return toArticle(await post<WireNews>("news/create", { ...input, title: input.title.trim(), coverUrl: input.coverUrl ?? null }));
}

export async function updateNews(id: string, input: Partial<NewsInput>): Promise<NewsArticle> {
  const body = { ...input, ...(input.title !== undefined ? { title: input.title.trim() } : {}) };
  return toArticle(await post<WireNews>(`news/${at(id)}/update`, body));
}

export async function deleteNews(id: string): Promise<void> {
  await post(`news/${at(id)}/delete`);
}
