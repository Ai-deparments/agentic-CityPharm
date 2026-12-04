// Types + option lists for the News module (frames 92–96). Seed content lives in ./news.seed.ts (Uzbek).
import { t } from "@/i18n";

export type NewsStatus = "PUBLISHED" | "DRAFT";
export type NewsShare = "everyone" | "managers" | "department";

export interface NewsArticle {
  id: string;
  title: string;
  /** Sanitised HTML produced by RichTextEditor. */
  body: string;
  authorId: string;
  /** The author's name as the server sends it (an author outside this account's directory). */
  authorName: string;
  status: NewsStatus;
  share: NewsShare;
  /** Data URL or null; no reference frame shows a cover, so it is optional. */
  coverUrl: string | null;
  /** ISO date of publication (or last save for drafts). */
  date: string;
  createdAt: string;
  updatedAt: string;
}

export const SHARE_VALUES = ["everyone", "managers", "department"] as const satisfies readonly NewsShare[];

/** Select options for "Kimga ko'rsatish"; read at render time so the labels follow the active locale. */
export const shareOptions = (): { value: NewsShare; label: string }[] =>
  SHARE_VALUES.map((value) => ({ value, label: t(`news.share.${value}`) }));

