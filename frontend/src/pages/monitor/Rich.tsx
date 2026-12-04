/* An answer as the old page showed it (monitor.js rich/inline): each line a paragraph, "-", "•", "*", "1." and "1)"
   lines as a list, **bold**, links to http(s) addresses opened in a new tab — built as elements, never as HTML, so
   nothing a person or an agent wrote can become markup. */
import type { ReactNode } from "react";

/** Links as the server finds them for "Links in the answer" (agentco/apps/pages/services/monitor.py URL): http(s), up to a space,
 *  bracket or quote; a trailing . , ; : is the sentence's, not the link's. */
const URL_RE = /(https?:\/\/[^\s<>()"'\]]+)/g;

function bold(text: string, key: string): ReactNode[] {
  return text.split(/\*\*(.+?)\*\*/g).map((part, i) => (i % 2 ? <b key={`${key}b${i}`}>{part}</b> : part));
}

/** One line: its links and **bold**. */
export function Inline({ text }: { text: string }) {
  const out: ReactNode[] = [];
  String(text).split(URL_RE).forEach((part, i) => {
    if (i % 2) {
      const url = part.replace(/[.,;:]+$/, "");
      out.push(<a key={`a${i}`} href={url} target="_blank" rel="noopener noreferrer">{url}</a>, part.slice(url.length));
    } else {
      out.push(...bold(part, String(i)));
    }
  });
  return <>{out}</>;
}

/** A whole answer; nothing for an empty one (the caller says so). */
export function Rich({ text }: { text: string | null | undefined }) {
  const blocks: ReactNode[] = [];
  let items: ReactNode[] | null = null;
  const close = () => {
    if (items) blocks.push(<ul key={`u${blocks.length}`}>{items}</ul>);
    items = null;
  };
  String(text || "").split("\n").forEach((raw, i) => {
    const item = raw.match(/^\s*(?:[-•*]|\d+[.)])\s+(.*)$/);
    if (item) {
      (items ??= []).push(<li key={i}><Inline text={item[1]} /></li>);
      return;
    }
    close();
    if (raw.trim()) blocks.push(<p key={i}><Inline text={raw.replace(/^#+\s*/, "")} /></p>);
  });
  close();
  return <>{blocks}</>;
}

/** Whether Rich would show anything. */
export function hasText(text: string | null | undefined): boolean {
  return Boolean(String(text || "").trim());
}
