// Types for Notifications (frames 126–128) and the Notification Setting page (frame 127). Seed content lives in ./notifications.seed.ts (Uzbek).

export type NotificationKind = "alert" | "system" | "people";

export interface Notification {
  id: string;
  kind: NotificationKind;
  title: string;
  description: string;
  /** ISO datetime. */
  createdAt: string;
  read: boolean;
}

export interface NotificationPreference {
  id: string;
  title: string;
  description: string;
  enabled: boolean;
}

