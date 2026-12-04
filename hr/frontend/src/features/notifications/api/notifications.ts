// Notifications over HTTP: /api/hr/notifications/* (hrapp/apps/hr/comms). Always the signed-in person's own.
import { get, post } from "@/lib/http";
import type { Notification, NotificationKind, NotificationPreference } from "../data/notifications";

export interface NotificationListParams {
  q?: string;
  /** Number of most recent items (popover). */
  limit?: number;
  unreadOnly?: boolean;
}

interface NotificationRow {
  id: number;
  kind: NotificationKind;
  title: string;
  description: string;
  createdAt: string;
  read: boolean;
}

interface PreferenceRow {
  id: string;
  title: string;
  description: string;
  enabled: boolean;
}

// Components key and compare notifications by a string id; the server's id is a number.
const toNotification = (row: NotificationRow): Notification => ({
  id: String(row.id),
  kind: row.kind,
  title: row.title,
  description: row.description,
  createdAt: row.createdAt,
  read: row.read,
});

const toPreference = (row: PreferenceRow): NotificationPreference => ({ id: row.id, title: row.title, description: row.description, enabled: row.enabled });

export async function listNotifications(params: NotificationListParams = {}): Promise<Notification[]> {
  const body = await get<{ items: NotificationRow[] }>("notifications", { q: params.q?.trim(), limit: params.limit, unreadOnly: params.unreadOnly || undefined });
  return body.items.map(toNotification);
}

export async function countUnread(): Promise<number> {
  const body = await get<{ unread: number }>("notifications", { limit: 1 });
  return body.unread;
}

export async function markNotificationRead(id: string, read = true): Promise<Notification> {
  return toNotification(await post<NotificationRow>(`notifications/${encodeURIComponent(id)}/read`, { read }));
}

export async function markAllNotificationsRead(): Promise<number> {
  const body = await post<{ count: number }>("notifications/read-all");
  return body.count;
}

export async function listPreferences(): Promise<NotificationPreference[]> {
  const body = await get<{ items: PreferenceRow[] }>("notifications/preferences");
  return body.items.map(toPreference);
}

export async function savePreferences(next: readonly NotificationPreference[]): Promise<NotificationPreference[]> {
  const body = await post<{ items: PreferenceRow[] }>("notifications/preferences", { items: next.map((pref) => ({ id: pref.id, enabled: pref.enabled })) });
  return body.items.map(toPreference);
}
