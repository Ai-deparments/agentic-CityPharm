// GET /api/hr/reyting and /api/hr/reyting/<ref> through TanStack Query (read only).
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { get } from "@/lib/http";
import type { Rating, RatingOne, RatingSort } from "./types";

export interface RatingFilters {
  month: string;
  office: string;
  department: string;
  q: string;
  sort: RatingSort;
}

export const ratingKeys = {
  list: (f: RatingFilters) => ["reyting", "list", f] as const,
  one: (ref: string, month: string) => ["reyting", "one", ref, month] as const,
};

export const useRating = (f: RatingFilters) =>
  useQuery({
    queryKey: ratingKeys.list(f),
    queryFn: () => get<Rating>("reyting", { month: f.month, office: f.office, department: f.department, q: f.q.trim(), sort: f.sort }),
    placeholderData: keepPreviousData,
  });

export const useRatingOne = (ref: string, month: string, enabled = true) =>
  useQuery({
    queryKey: ratingKeys.one(ref, month),
    queryFn: () => get<RatingOne>(`reyting/${encodeURIComponent(ref)}`, { month }),
    enabled: enabled && Boolean(ref),
    retry: false,
    placeholderData: keepPreviousData,
  });
