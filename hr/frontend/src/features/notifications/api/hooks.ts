import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { NotificationPreference } from "../data/notifications";
import { listNotifications, listPreferences, markAllNotificationsRead, markNotificationRead, savePreferences, type NotificationListParams } from "./notifications";

export const notificationKeys = {
  all: ["notifications"] as const,
  list: (params: NotificationListParams) => ["notifications", "list", params] as const,
  preferences: ["notifications", "preferences"] as const,
};

export function useNotifications(params: NotificationListParams = {}) {
  return useQuery({ queryKey: notificationKeys.list(params), queryFn: () => listNotifications(params) });
}

export function useMarkRead() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, read = true }: { id: string; read?: boolean }) => markNotificationRead(id, read),
    onSuccess: () => client.invalidateQueries({ queryKey: notificationKeys.all }),
  });
}

export function useMarkAllRead() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => markAllNotificationsRead(),
    onSuccess: () => client.invalidateQueries({ queryKey: notificationKeys.all }),
  });
}

export function usePreferences() {
  return useQuery({ queryKey: notificationKeys.preferences, queryFn: listPreferences });
}

export function useSavePreferences() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (next: readonly NotificationPreference[]) => savePreferences(next),
    onSuccess: (saved) => client.setQueryData(notificationKeys.preferences, saved),
  });
}
