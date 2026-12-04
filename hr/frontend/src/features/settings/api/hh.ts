// Settings → hh.uz: the application's keys from dev.hh.ru and the employer's connection through hh's OAuth
// (hrapp/hh/web.py). The keys are typed here and never come back: the server says only whether each is set.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { get, post } from "@/lib/http";

export type HhKey = "HH_CLIENT_ID" | "HH_CLIENT_SECRET";

export interface HhOverview {
  keys: Record<HhKey, boolean>;
  redirectUri: string;
  /** the company's other system (rauf) signed in on hh and this HR only reads its token (HH_TOKEN_SOURCE=rauf); null = not used */
  rauf: { connected: boolean; employerName?: string; expiresAt?: string | null; expired?: boolean } | null;
  canEdit: boolean;
  connected: boolean;
  status?: "connected" | "reconnect";
  problem?: string;
  employerId?: string;
  employerName?: string;
  connectedAt?: string | null;
  connectedBy?: string;
  expiresAt?: string | null;
  refreshedAt?: string | null;
}

export const hhKeys = { all: ["settings", "hh"] as const };

export function useHh() {
  return useQuery({ queryKey: hhKeys.all, queryFn: () => get<HhOverview>("hh") });
}

export function useHhSaveKeys() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (values: Partial<Record<HhKey, string>>) => post<{ keys: Record<HhKey, boolean> }>("hh/keys", values),
    onSettled: () => qc.invalidateQueries({ queryKey: hhKeys.all }),
  });
}

/** The address on hh.ru to open: the server keeps a one-time state for this session. */
export function useHhStart() {
  return useMutation({ mutationFn: () => post<{ url: string }>("hh/start") });
}

export function useHhDisconnect() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => post<{ connected: boolean }>("hh/disconnect"),
    onSettled: () => qc.invalidateQueries({ queryKey: hhKeys.all }),
  });
}
