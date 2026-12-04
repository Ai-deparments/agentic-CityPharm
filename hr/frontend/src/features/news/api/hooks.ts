import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { createNews, deleteNews, getNews, listNews, updateNews, type NewsInput, type NewsListParams } from "./news";

export const newsKeys = {
  all: ["news"] as const,
  list: (params: NewsListParams) => ["news", "list", params] as const,
  detail: (id: string) => ["news", "detail", id] as const,
};

export function useNewsList(params: NewsListParams) {
  return useQuery({ queryKey: newsKeys.list(params), queryFn: () => listNews(params) });
}

export function useNewsArticle(id: string | undefined) {
  return useQuery({ queryKey: newsKeys.detail(id ?? ""), queryFn: () => getNews(id ?? ""), enabled: Boolean(id) });
}

export function useCreateNews() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (input: NewsInput) => createNews(input),
    onSuccess: () => client.invalidateQueries({ queryKey: newsKeys.all }),
  });
}

export function useUpdateNews() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, input }: { id: string; input: Partial<NewsInput> }) => updateNews(id, input),
    onSuccess: () => client.invalidateQueries({ queryKey: newsKeys.all }),
  });
}

export function useDeleteNews() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => deleteNews(id),
    onSuccess: () => client.invalidateQueries({ queryKey: newsKeys.all }),
  });
}
