// Messages over HTTP: /api/hr/messages/* (hrapp/apps/hr/comms). Only the conversations the signed-in person takes part in.
import { get, post } from "@/lib/http";
import { ME, OFFICE_IMAGE, type Conversation, type Message, type MessageKind, type MessageStatus } from "../data/messages";

export interface ConversationSummary extends Conversation {
  lastMessage: Message | null;
}

interface MessageRow {
  id: number;
  conversationId: number;
  senderId: string | null;
  isMine: boolean;
  kind: string;
  text: string | null;
  imageUrl: string | null;
  durationSec: number | null;
  reactions: string[];
  sentAt: string;
  status: MessageStatus;
}

interface ConversationRow {
  id: number;
  participantId: string | null;
  participantName: string | null;
  online: boolean;
  lastSeen: string;
  unreadCount: number;
  lastMessageAt: string;
  lastMessage: MessageRow | null;
}

// The seed's picture is the frontend's own inline placeholder; the server keeps only its path.
const SEED_IMAGE_PATH = "/img/office-placeholder.svg";
const KINDS: readonly MessageKind[] = ["text", "voice", "image"];

// Components compare ids as strings and recognise the signed-in person's messages by `senderId === ME`.
const toMessage = (row: MessageRow): Message => ({
  id: String(row.id),
  conversationId: String(row.conversationId),
  senderId: row.isMine ? ME : (row.senderId ?? ""),
  kind: KINDS.includes(row.kind as MessageKind) ? (row.kind as MessageKind) : "text",
  text: row.text ?? undefined,
  durationSec: row.durationSec ?? undefined,
  imageUrl: row.imageUrl === SEED_IMAGE_PATH ? OFFICE_IMAGE : (row.imageUrl ?? undefined),
  reactions: row.reactions,
  sentAt: row.sentAt,
  status: row.status,
});

const toConversation = (row: ConversationRow): ConversationSummary => ({
  id: String(row.id),
  participantId: row.participantId ?? "",
  participantName: row.participantName ?? "",
  online: row.online,
  lastSeen: row.lastSeen,
  unreadCount: row.unreadCount,
  lastMessageAt: row.lastMessageAt,
  lastMessage: row.lastMessage ? toMessage(row.lastMessage) : null,
});

const conversationPath = (id: string) => `messages/conversations/${encodeURIComponent(id)}`;

export async function listConversations(params: { q?: string; unreadOnly?: boolean } = {}): Promise<ConversationSummary[]> {
  // `q` stays on the page: it filters by the participant's name, which the page already knows.
  const body = await get<{ items: ConversationRow[] }>("messages/conversations", { unreadOnly: params.unreadOnly || undefined });
  return body.items.map(toConversation);
}

export async function getConversation(id: string): Promise<Conversation> {
  return toConversation(await get<ConversationRow>(conversationPath(id)));
}

export async function listMessages(conversationId: string): Promise<Message[]> {
  const body = await get<{ items: MessageRow[] }>(`${conversationPath(conversationId)}/messages`);
  return body.items.map(toMessage);
}

export interface SendMessageInput {
  conversationId: string;
  kind: MessageKind;
  text?: string;
  imageUrl?: string;
  durationSec?: number;
}

export async function sendMessage(input: SendMessageInput): Promise<Message> {
  const row = await post<MessageRow>(`${conversationPath(input.conversationId)}/send`, {
    kind: input.kind,
    text: input.text?.trim() || undefined,
    imageUrl: input.imageUrl,
    durationSec: input.durationSec,
  });
  return toMessage(row);
}

export async function markConversationRead(conversationId: string): Promise<Conversation> {
  return toConversation(await post<ConversationRow>(`${conversationPath(conversationId)}/read`));
}

export async function toggleReaction(messageId: string, emoji: string): Promise<Message> {
  return toMessage(await post<MessageRow>(`messages/${encodeURIComponent(messageId)}/react`, { emoji }));
}
