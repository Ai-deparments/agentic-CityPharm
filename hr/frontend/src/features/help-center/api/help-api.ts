// Help Center services. FAQs (with likes) and support tickets are HTTP calls to /api/hr/help/* (hrapp/apps/hr/comms);
// the categories, keyboard shortcuts and the privacy text are the app's own static content.
import { get, post } from "@/lib/http";
import { withAppName } from "@/lib/brand";
import { HELP_CATEGORIES, PRIVACY_SECTIONS, SHORTCUTS } from "../data/content";
import type { ArticleSection, FaqItem, HelpCategory, ShortcutItem, SupportTicket, SupportTicketInput, TicketCategory } from "../data/types";

interface FaqRow {
  id: number;
  question: string;
  answer: string;
  updatedAt: string;
  likes: number;
  liked: boolean;
}

interface TicketRow {
  id: number;
  reference: string;
  email: string;
  category: TicketCategory;
  subject: string;
  message: string;
  createdAt: string;
}

// Components key FAQs by a string id; the server's id is a number.
const toFaq = (row: FaqRow): FaqItem => ({ id: String(row.id), question: row.question, answer: row.answer, updatedAt: row.updatedAt, likes: row.likes, liked: row.liked });

const toTicket = (row: TicketRow): SupportTicket => ({
  id: String(row.id),
  reference: row.reference,
  email: row.email,
  category: row.category,
  subject: row.subject,
  message: row.message,
  createdAt: row.createdAt,
});

export const helpKeys = {
  all: ["help"] as const,
  categories: (query: string) => ["help", "categories", query] as const,
  faqs: (query: string) => ["help", "faqs", query] as const,
  shortcuts: (query: string) => ["help", "shortcuts", query] as const,
  privacy: (query: string) => ["help", "privacy", query] as const,
};

const normalise = (value: string) => value.trim().toLowerCase();
const matches = (haystack: readonly string[], query: string) => {
  const needle = normalise(query);
  return !needle || haystack.some((text) => text.toLowerCase().includes(needle));
};

export async function listCategories(query = ""): Promise<HelpCategory[]> {
  return HELP_CATEGORIES.filter((category) => matches([category.title, category.description], query));
}

export async function listFaqs(query = ""): Promise<FaqItem[]> {
  const body = await get<{ items: FaqRow[] }>("help/faqs", { q: query.trim() });
  return body.items.map(toFaq);
}

/** Toggles the signed-in user's like; the counter follows. */
export async function toggleFaqLike(id: string): Promise<FaqItem> {
  return toFaq(await post<FaqRow>(`help/faqs/${encodeURIComponent(id)}/like`));
}

export async function listShortcuts(query = ""): Promise<ShortcutItem[]> {
  return SHORTCUTS.filter((shortcut) => matches([shortcut.action, shortcut.windows.join(" + "), shortcut.mac.join(" + ")], query));
}

export async function listPrivacySections(query = ""): Promise<ArticleSection[]> {
  return PRIVACY_SECTIONS.map((section) => ({ ...section, body: withAppName(section.body) })).filter((section) =>
    matches([section.heading, section.body], query),
  );
}

export async function submitSupportTicket(input: SupportTicketInput): Promise<SupportTicket> {
  return toTicket(await post<TicketRow>("help/tickets", input));
}
