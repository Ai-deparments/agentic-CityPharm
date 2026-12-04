/* Text from the server with its web addresses as links (opened in a new tab, without telling the other site where the
   person came from). The rest stays text: nothing in it is ever read as HTML. */
const URL = /https?:\/\/[^\s<>"']+[^\s<>"'.,;:)]/g;

export function Linkify({ text }: { text: string }) {
  const parts: (string | { href: string })[] = [];
  let last = 0;
  for (const found of text.matchAll(URL)) {
    const at = found.index ?? 0;
    if (at > last) parts.push(text.slice(last, at));
    parts.push({ href: found[0] });
    last = at + found[0].length;
  }
  if (last < text.length) parts.push(text.slice(last));
  return (
    <>
      {parts.map((part, i) => (typeof part === "string" ? part
        : <a key={i} href={part.href} target="_blank" rel="noopener noreferrer">{part.href}</a>))}
    </>
  );
}
