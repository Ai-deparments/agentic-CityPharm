/* The detail panel (monitor.html aside#detail, monitor.js openItem/renderDetail/loadEarlier): the question the address
   names (…&item=<id>) in full, read from the server whenever another question opens, and again — quietly, at most every
   900 ms — while the stream says it changes. Previous and Next walk the Live list; the frame closes the panel on
   Escape, a click on the scrim, or a route without a question. A reading that cannot be drawn shows why in the panel
   (Boundary), as the old try/catch around renderDetail did; the Live list's card takes each reading once it is drawn.
   Unlike the old page: a reading that arrives after a newer one is dropped, the question before never shows under
   another's title (nor its ids are copied), a re-read that was waiting is forgotten when the question changes, and the
   earlier messages are asked for once at a time. */
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { Icon } from "../../../components/Icon";
import { fill } from "../../../lib/i18n";
import { errorText } from "../bits";
import { useMonitor } from "../context";
import { pick, shownIds } from "../feed";
import { Boundary, ErrorBanner } from "./Boundary";
import { Question, type OpenState } from "./Question";
import type { DetailItem, EarlierMessage } from "./types";

const REFRESH_AFTER = 900;

/** What the panel holds for the open question: nothing yet (the skeleton), the question, or why it could not be read. */
interface Shown {
  id: number;
  item: DetailItem | null;
  error: string | null;
  open: OpenState;
  earlier: EarlierMessage[] | null;
}

export function DetailPanel() {
  const { t, lang, route, feed, step, closeItem, server, itemChanged, mergeCard, toast } = useMonitor();
  const id = route.item;
  const [shown, setShown] = useState<Shown | null>(null);
  const idRef = useRef(id);
  idRef.current = id;
  const langRef = useRef(lang);
  langRef.current = lang;
  const seq = useRef(0);                                     // the latest request: an older answer is dropped
  const timer = useRef<number | null>(null);
  const shownOpen = useRef<{ id: number; open: OpenState } | null>(null);
  const earlierFor = useRef<number | null>(null);            // the earlier messages being read (one request at a time)
  const body = useRef<HTMLDivElement>(null);

  const load = useCallback(async (want: number) => {
    const mine = ++seq.current;
    try {
      const item = await server.get<DetailItem>(`/api/monitor/item?id=${want}`, langRef.current);
      if (mine !== seq.current || idRef.current !== want) return;
      const before = shownOpen.current;
      setShown((old) => (old && old.id === want
        ? { ...old, item, error: null, open: before && before.id === want ? before.open : {} } : old));
    } catch (err) {
      if (mine !== seq.current || idRef.current !== want) return;
      setShown((old) => (old && old.id === want ? { ...old, error: errorText(err) } : old));
    }
  }, [server]);
  const loadRef = useRef(load);
  loadRef.current = load;

  useEffect(() => {                                          // another question (or none): read it, from the skeleton
    if (timer.current !== null) window.clearTimeout(timer.current);
    timer.current = null;
    earlierFor.current = null;
    if (!id) {
      seq.current += 1;
      setShown(null);
      return;
    }
    setShown({ id, item: null, error: null, open: {}, earlier: null });
    if (body.current) body.current.scrollTop = 0;
    void loadRef.current(id);
  }, [id]);

  const changes = useRef(itemChanged);
  useEffect(() => {                                          // it changed on the server: read it again, quietly
    if (itemChanged === changes.current) return;
    changes.current = itemChanged;
    if (!idRef.current || timer.current !== null) return;
    timer.current = window.setTimeout(() => {
      timer.current = null;
      if (idRef.current) void loadRef.current(idRef.current);
    }, REFRESH_AFTER);
  }, [itemChanged]);

  useEffect(() => () => {
    if (timer.current !== null) window.clearTimeout(timer.current);
  }, []);

  // the Live list's card takes what was read, once it is drawn (the old page merged it after renderDetail, so a reading
  // that could not be drawn never reached the card either)
  const shownItem = useCallback((item: DetailItem) => mergeCard(item.id, pick(item)), [mergeCard]);

  const toggle = useCallback((key: string, isOpen: boolean) => {
    setShown((old) => (old && old.open[key] !== isOpen ? { ...old, open: { ...old.open, [key]: isOpen } } : old));
  }, []);

  const loadEarlier = useCallback(async () => {
    const want = idRef.current;
    if (!want || earlierFor.current === want) return;
    earlierFor.current = want;
    try {
      const data = await server.get<{ messages?: EarlierMessage[] }>(`/api/monitor/context?id=${want}`, langRef.current);
      if (idRef.current !== want) return;
      const messages = Array.isArray(data.messages) ? data.messages : [];
      setShown((old) => (old && old.id === want ? { ...old, earlier: messages } : old));
    } catch (err) {
      toast(errorText(err));
    } finally {
      if (earlierFor.current === want) earlierFor.current = null;
    }
  }, [server, toast]);

  const current = shown && id && shown.id === id ? shown : null;
  const copy = useCallback(() => {
    const item = current?.item;
    if (!item) return;
    const text = `message ${item.id} · conversation ${item.conversation} · runs ${(item.runs ?? []).map((r) => r.id).join(",")}`;
    let done: Promise<void>;
    try {
      done = navigator.clipboard.writeText(text);
    } catch {
      done = Promise.reject(new Error("no clipboard"));
    }
    done.then(() => toast(t.copied), () => toast(text));
  }, [current?.item, toast, t]);

  const ids = shownIds(feed);
  const at = id ? ids.indexOf(id) : -1;
  const hasPrev = at > 0;
  const hasNext = at >= 0 && at + 1 < ids.length;

  let content: ReactNode = null;
  if (current?.error !== null && current?.error !== undefined) {
    content = <ErrorBanner text={current.error} />;
  } else if (current?.item) {
    content = (
      <Boundary reset={current.item}>
        <Question item={current.item} earlier={current.earlier} open={current.open} onToggle={toggle}
                  onEarlier={() => void loadEarlier()} onCopy={copy} onShown={shownItem}
                  shownOpen={shownOpen} />
      </Boundary>
    );
  } else if (id) {
    content = (
      <>
        <div className="sk l1" />
        <div className="sk l2" />
        <div className="sk l3" />
      </>
    );
  }

  return (
    <aside className="detail" id="detail" hidden={!id} aria-label={t.questionLabel}>
      <div className="dbar">
        <span className="title" id="detail-title">{id ? fill(t.question, { id }) : ""}</span>
        <button className="icon-btn" id="prev" type="button" aria-label={t.prev} title={t.prev} disabled={!hasPrev}
                onClick={() => step(-1)}>
          <span><Icon name="up" /></span>
        </button>
        <button className="icon-btn" id="next" type="button" aria-label={t.next} title={t.next}
                disabled={at < 0 || (!hasNext && feed.done)} onClick={() => step(1)}>
          <span><Icon name="down" /></span>
        </button>
        <button className="icon-btn" id="close" type="button" aria-label={t.close} title={t.close} onClick={closeItem}>
          <span><Icon name="close" /></span>
        </button>
      </div>
      <div className="dbody" id="detail-body" ref={body}>{content}</div>
    </aside>
  );
}
