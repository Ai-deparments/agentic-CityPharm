import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { t } from "@/i18n";
import type { FaqItem, SupportTicketInput } from "../data/types";
import { helpKeys, listCategories, listFaqs, listPrivacySections, listShortcuts, submitSupportTicket, toggleFaqLike } from "./help-api";

export const useHelpCategories = (query: string) =>
  useQuery({ queryKey: helpKeys.categories(query), queryFn: () => listCategories(query), placeholderData: keepPreviousData });

export const useFaqs = (query: string) => useQuery({ queryKey: helpKeys.faqs(query), queryFn: () => listFaqs(query), placeholderData: keepPreviousData });

export const useShortcuts = (query: string) =>
  useQuery({ queryKey: helpKeys.shortcuts(query), queryFn: () => listShortcuts(query), placeholderData: keepPreviousData });

export const usePrivacySections = (query: string) =>
  useQuery({ queryKey: helpKeys.privacy(query), queryFn: () => listPrivacySections(query), placeholderData: keepPreviousData });

/** Optimistic like toggle: the count moves immediately and rolls back on failure. */
export function useToggleFaqLike(query: string) {
  const client = useQueryClient();
  const key = helpKeys.faqs(query);
  return useMutation({
    mutationFn: toggleFaqLike,
    onMutate: async (id) => {
      await client.cancelQueries({ queryKey: key });
      const previous = client.getQueryData<FaqItem[]>(key);
      client.setQueryData<FaqItem[]>(key, (rows) =>
        rows?.map((faq) => (faq.id === id ? { ...faq, liked: !faq.liked, likes: Math.max(0, faq.likes + (faq.liked ? -1 : 1)) } : faq)),
      );
      return { previous };
    },
    onError: (error: Error, _id, context) => {
      if (context?.previous) client.setQueryData(key, context.previous);
      toast.error(t("help-center.faq.feedbackError"), { description: error.message });
    },
    onSettled: () => void client.invalidateQueries({ queryKey: ["help", "faqs"] }),
  });
}

export function useSubmitTicket() {
  return useMutation({
    mutationFn: (input: SupportTicketInput) => submitSupportTicket(input),
    onSuccess: (ticket) =>
      toast.success(t("help-center.toast.ticketSent"), { description: t("help-center.toast.ticketSentDescription", { reference: ticket.reference, email: ticket.email }) }),
    onError: (error: Error) => toast.error(t("help-center.toast.ticketFailed"), { description: error.message }),
  });
}
