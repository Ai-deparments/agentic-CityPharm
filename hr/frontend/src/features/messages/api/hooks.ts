import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { listConversations, listMessages, markConversationRead, sendMessage, toggleReaction, type SendMessageInput } from "./messages";

export const messageKeys = {
  all: ["messages"] as const,
  conversations: (params: { q?: string; unreadOnly?: boolean }) => ["messages", "conversations", params] as const,
  thread: (conversationId: string) => ["messages", "thread", conversationId] as const,
};

export function useConversations(params: { q?: string; unreadOnly?: boolean }) {
  return useQuery({ queryKey: messageKeys.conversations(params), queryFn: () => listConversations(params) });
}

export function useThread(conversationId: string | null) {
  return useQuery({
    queryKey: messageKeys.thread(conversationId ?? ""),
    queryFn: () => listMessages(conversationId ?? ""),
    enabled: Boolean(conversationId),
    // Picks up the other side's "read" receipt and their new messages (no push channel yet).
    refetchInterval: 5000,
  });
}

export function useSendMessage() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (input: SendMessageInput) => sendMessage(input),
    onSuccess: (_, input) => {
      void client.invalidateQueries({ queryKey: messageKeys.thread(input.conversationId) });
      void client.invalidateQueries({ queryKey: ["messages", "conversations"] });
    },
  });
}

export function useMarkConversationRead() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (conversationId: string) => markConversationRead(conversationId),
    onSuccess: () => client.invalidateQueries({ queryKey: ["messages", "conversations"] }),
  });
}

export function useToggleReaction(conversationId: string | null) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ messageId, emoji }: { messageId: string; emoji: string }) => toggleReaction(messageId, emoji),
    onSuccess: () => client.invalidateQueries({ queryKey: messageKeys.thread(conversationId ?? "") }),
  });
}
