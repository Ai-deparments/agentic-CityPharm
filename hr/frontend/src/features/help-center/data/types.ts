import type { ComponentType } from "react";

export interface HelpCategory {
  id: string;
  title: string;
  description: string;
  icon: ComponentType<{ className?: string; strokeWidth?: number | string }>;
  /** Router path. Help sub-pages are relative to `/help`; other modules are absolute. */
  to: string;
}

export interface FaqItem {
  id: string;
  question: string;
  answer: string;
  /** ISO date of the last edit. */
  updatedAt: string;
  likes: number;
  /** Whether the signed-in user liked it (persisted in the mock db). */
  liked: boolean;
}

export interface ShortcutItem {
  id: string;
  /** Key sequence, one entry per key: ["Alt", "Shift", "E"]. */
  windows: readonly string[];
  mac: readonly string[];
  action: string;
}

export interface ArticleSection {
  id: string;
  heading: string;
  body: string;
}

export interface RelatedLink {
  label: string;
  to: string;
}

export type TicketCategory = "Account" | "Employees" | "Payroll" | "Time Off" | "Attendance" | "Billing" | "Other";
export const TICKET_CATEGORIES: readonly TicketCategory[] = ["Account", "Employees", "Payroll", "Time Off", "Attendance", "Billing", "Other"];

export interface SupportTicketInput {
  email: string;
  category: TicketCategory;
  subject: string;
  message: string;
}

export interface SupportTicket extends SupportTicketInput {
  id: string;
  reference: string;
  createdAt: string;
}
