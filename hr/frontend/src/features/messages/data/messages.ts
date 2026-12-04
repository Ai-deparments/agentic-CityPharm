// Types for Messages (frames 129–130). Contacts come from the server; "me" marks the signed-in person's messages.

export type MessageKind = "text" | "voice" | "image";
export type MessageStatus = "sent" | "delivered" | "read";

export interface Conversation {
  id: string;
  /** Employee id of the other participant. */
  participantId: string;
  /** The other participant's name as the server sends it (the directory may not list them). */
  participantName: string;
  online: boolean;
  /** "09:40" / "Kecha" / "Dushanba" — label for the chat header when offline (last activity). */
  lastSeen: string;
  unreadCount: number;
  /** ISO datetime of the last message, for ordering and the "2 daqiqa oldin" label. */
  lastMessageAt: string;
}

export interface Message {
  id: string;
  conversationId: string;
  senderId: string;
  kind: MessageKind;
  text?: string;
  /** Voice message length in seconds. */
  durationSec?: number;
  /** Image data URL / asset URL for image messages. */
  imageUrl?: string;
  /** Emoji reactions on this message. */
  reactions: string[];
  sentAt: string;
  status: MessageStatus;
}

/** The sender id the adapter gives the signed-in person's own messages (the server marks them `isMine`). */
export const ME = "me";
export const REACTIONS = ["😍", "😀", "❤️", "👍", "👏"] as const;

/** The picture of a seeded image message (the server stores only its path). */
export const OFFICE_IMAGE =
  "data:image/svg+xml;utf8," +
  encodeURIComponent(
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 220"><defs><linearGradient id="s" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#dfe9f3"/><stop offset="1" stop-color="#f4f6f8"/></linearGradient><linearGradient id="f" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#c8b9a6"/><stop offset="1" stop-color="#a8977f"/></linearGradient></defs><rect width="400" height="220" fill="url(#s)"/><g fill="#c9d6e4" opacity=".8"><rect x="18" y="20" width="78" height="96" rx="4"/><rect x="112" y="20" width="78" height="96" rx="4"/><rect x="206" y="20" width="78" height="96" rx="4"/><rect x="300" y="20" width="82" height="96" rx="4"/></g><rect y="150" width="400" height="70" fill="url(#f)"/><rect x="40" y="128" width="320" height="30" rx="6" fill="#e9eef3"/><g><circle cx="110" cy="112" r="16" fill="#3f4b5f"/><rect x="88" y="128" width="44" height="40" rx="10" fill="#2f6b4f"/><circle cx="200" cy="104" r="17" fill="#5a4636"/><rect x="176" y="121" width="48" height="44" rx="10" fill="#3c6fb0"/><circle cx="292" cy="110" r="16" fill="#6b4f3a"/><rect x="270" y="126" width="44" height="40" rx="10" fill="#6d7a8c"/></g><rect x="150" y="96" width="60" height="38" rx="4" fill="#cfd8e2"/><rect x="146" y="132" width="68" height="4" rx="2" fill="#9fb0c3"/></svg>`,
  );
