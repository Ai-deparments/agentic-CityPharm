// The reserve from job sites ("zaxira"): «Zaxira uchun» vacancies, the resume sources with their switches, the daily
// digest's settings and HR's own «Zaxiraga qoʻshish» — /api/hr/recruitment/zaxira/* (hrapp/apps/hr/recruitment/zaxira).
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { get, post } from "@/lib/http";

const BASE = "recruitment/zaxira";

export interface ReserveProfile {
  id: number;
  title: string;
  city: string;
  district: string;
  experienceMin: number | null;
  experienceMax: number | null;
  salaryFrom: number | null;
  salaryTo: number | null;
  keywords: string;
  mustHave: string;
  note: string;
  enabled: boolean;
  /** Reserve people who fit it now (the digest's lowest score and up); null when it is off. */
  fits: number | null;
  createdAt: string | null;
  updatedAt: string | null;
}

export type ReserveProfileInput = Partial<Omit<ReserveProfile, "id" | "fits" | "createdAt" | "updatedAt">>;

export interface ProfileMatch {
  id: number;
  name: string;
  headline: string;
  city: string;
  score: number;
  why: string;
  whyRu: string;
  from: string;
  url: string;
  offered: string | null;
}

export interface SiteInfo {
  key: string;
  title: string;
  how: "api" | "pages" | "manual";
  allowed: boolean;
  /** The site's rules forbid it: on only by the owner's decision. */
  warn?: boolean;
  /** Always on (HR's own page). */
  always?: boolean;
  hardCap: number;
  defaultLimit: number | null;
  about: { uz: string; ru: string };
  enabled: boolean;
  dayLimit: number | null;
  requestsToday: number;
  lastRunAt: string | null;
  lastResult: string;
  channels: string;
  pausedUntil: string | null;
}

export interface NotAllowedSite {
  key: string;
  title: string;
  why: { uz: string; ru: string };
  way: { uz: string; ru: string };
}

export interface ReserveSettings {
  digestOn: boolean;
  digestAt: string;
  digestSize: number;
  digestMinScore: number;
  reserveDays: number;
  digestLastDay: string | null;
  proxy: boolean;
  sites: SiteInfo[];
  notAllowed: NotAllowedSite[];
}

export interface ReserveSettingsInput {
  digestOn?: boolean;
  digestAt?: string;
  digestSize?: number;
  digestMinScore?: number;
  reserveDays?: number;
  sites?: { key: string; enabled?: boolean; dayLimit?: number | null; channels?: string }[];
}

export interface ParsedResume {
  title: string;
  name: string;
  city: string;
  district: string;
  experienceYears: number | null;
  salary: number | null;
  skills: string;
  phone: string;
  telegram: string;
}

export interface ManualInput {
  url: string;
  text: string;
  fields?: Partial<Record<keyof ParsedResume, string | number | null>>;
}

export const listProfiles = () => get<{ items: ReserveProfile[] }>(`${BASE}/profiles`);
export const getProfile = (id: number) => get<ReserveProfile>(`${BASE}/profiles/${id}`);
export const createProfile = (input: ReserveProfileInput) => post<ReserveProfile>(`${BASE}/profiles/create`, input);
export const updateProfile = (id: number, input: ReserveProfileInput) => post<ReserveProfile>(`${BASE}/profiles/${id}`, input);
export const profileMatches = (id: number) => get<{ total: number; items: ProfileMatch[] }>(`${BASE}/profiles/${id}/matches`);
export const getSettings = () => get<ReserveSettings>(`${BASE}/settings`);
export const saveSettings = (input: ReserveSettingsInput) => post<ReserveSettings>(`${BASE}/settings`, input);
export const readManual = (input: ManualInput) => post<{ parsed: ParsedResume; summary: string }>(`${BASE}/manual/read`, input);
export const saveManual = (input: ManualInput) =>
  post<{ outcome: "new" | "known" | "seen" | "skipped"; candidateId: number | null }>(`${BASE}/manual/save`, input);

// ---------- hooks (every key starts with "recruitment": one invalidation refreshes the reserve lists too) ----------

export const zaxiraKeys = {
  profiles: () => ["recruitment", "zaxira", "profiles"] as const,
  profile: (id: number) => ["recruitment", "zaxira", "profile", id] as const,
  matches: (id: number) => ["recruitment", "zaxira", "matches", id] as const,
  settings: () => ["recruitment", "zaxira", "settings"] as const,
};

function useInvalidate() {
  const client = useQueryClient();
  return () => client.invalidateQueries({ queryKey: ["recruitment"] });
}

export const useProfiles = () => useQuery({ queryKey: zaxiraKeys.profiles(), queryFn: listProfiles, placeholderData: keepPreviousData });
export const useProfile = (id: number | null) =>
  useQuery({ queryKey: zaxiraKeys.profile(id ?? 0), queryFn: () => getProfile(id ?? 0), enabled: id !== null, retry: false });
export const useMatches = (id: number | null) =>
  useQuery({ queryKey: zaxiraKeys.matches(id ?? 0), queryFn: () => profileMatches(id ?? 0), enabled: id !== null });
export const useReserveSettings = () => useQuery({ queryKey: zaxiraKeys.settings(), queryFn: getSettings });

export function useSaveProfile() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: ({ id, input }: { id: number | null; input: ReserveProfileInput }) => (id ? updateProfile(id, input) : createProfile(input)),
    onSuccess: invalidate,
  });
}

export function useSaveReserveSettings() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: saveSettings,
    onSuccess: (data) => client.setQueryData(zaxiraKeys.settings(), data),
  });
}

export const useReadManual = () => useMutation({ mutationFn: readManual });

export function useSaveManual() {
  const invalidate = useInvalidate();
  return useMutation({ mutationFn: saveManual, onSuccess: invalidate });
}
