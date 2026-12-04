/* The owner's business page (docs/business-home.md): three big numbers, what needs attention (only when something is
   wrong), a second row; a tap opens what is behind a number; Customize shapes this account's own page. It reads only
   what the runtime collected (GET /api/business) and loads again by itself when a newer reading is kept (the stream). */
import { useCallback, useEffect, useRef, useState } from "react";
import { heldKey } from "../../../lib/api";
import { fill } from "../../../lib/i18n";
import { errorText } from "../bits";
import { useMonitor, type ViewProps } from "../context";
import { BlockDetailDialog } from "./BlockDetail";
import { CardView } from "./Card";
import { CustomizeDialog } from "./Customize";
import { Heart } from "./Heart";
import { homeTexts } from "./texts";
import type { BusinessPage, Card, LayoutEntry, ProviderStatus } from "./types";

export function HomeView({ active, visit }: ViewProps) {
  const { lang, server, openModal, closeModal, toast, problem } = useMonitor();
  const s = homeTexts[lang];
  const [page, setPage] = useState<BusinessPage | null>(null);
  const [heart, setHeart] = useState<ProviderStatus | null>(null);
  const langRef = useRef(lang);
  langRef.current = lang;

  const load = useCallback(() => {
    server.get<BusinessPage>("/api/business", langRef.current)
      .then(setPage, (err) => problem("business", err));
  }, [server, problem]);

  useEffect(() => {
    if (active) load();
  }, [active, visit, lang, load]);

  // the heart: whether Claude is connected, read again every minute (the server's own check runs every 15)
  const loadHeart = useCallback(() => {
    server.get<ProviderStatus>("/api/business/provider", langRef.current).then(setHeart, () => setHeart(null));
  }, [server]);
  useEffect(() => {
    if (!active) return;
    loadHeart();
    const every = setInterval(loadHeart, 60_000);
    return () => clearInterval(every);
  }, [active, visit, loadHeart]);
  const heartCard = heart && <Heart status={heart} onChange={setHeart} />;

  useEffect(() => {
    if (!active) return;
    const key = heldKey();
    const source = new EventSource(`/api/business/stream${key ? `?t=${encodeURIComponent(key)}` : ""}`);
    source.onmessage = (message: MessageEvent<string>) => {
      try {
        if ((JSON.parse(message.data) as { type?: string }).type === "pulse") load();
      } catch {
        /* not ours */
      }
    };
    return () => source.close();
  }, [active, load]);

  const open = (card: Card) => openModal(<BlockDetailDialog card={card} />, { wide: true });
  const save = async (blocks: LayoutEntry[]) => {
    try {
      const next = await server.post<BusinessPage>("/api/business/layout", { blocks }, lang);
      setPage(next);
      closeModal();
      toast(s.saved);
    } catch (err) {
      throw new Error(errorText(err));
    }
  };

  return (
    <div className="hm" id="home-page">
      <div className="hm-head">
        {page && !page.empty && (
          <button type="button" className="btn sm" onClick={() => openModal(<CustomizeDialog page={page} save={save} />)}>
            {s.customize}
          </button>
        )}
      </div>
      {heart && !heart.connected && heartCard}
      {page?.empty && (
        <div className="empty">
          <p>{s.empty}</p>
          <a className="btn primary" href="#connections">{s.openConnections}</a>
        </div>
      )}
      {page?.empty && heart?.connected && heartCard}
      {page && !page.empty && page.waiting.length > 0 && (
        <p className="hm-waiting">
          {fill(s.waiting, { names: page.waiting.map((w) => w.name).join(", ") })}{" · "}
          <a href="#connections">{s.openConnections}</a>
        </p>
      )}
      {page && !page.empty && (
        <>
          <div className="hm-top">{page.top.map((c) => <CardView key={c.id} card={c} big onOpen={open} />)}</div>
          {heart?.connected && heartCard}
          {page.attention.length > 0 && (
            <div className="hm-attention" id="hm-attention">
              <h2>{s.attention}</h2>
              <div className="hm-row">{page.attention.map((c) => <CardView key={c.id} card={c} onOpen={open} />)}</div>
            </div>
          )}
          {page.second.length > 0 && (
            <div className="hm-second" id="hm-second">
              <h2>{s.more}</h2>
              <div className="hm-row">{page.second.map((c) => <CardView key={c.id} card={c} onOpen={open} />)}</div>
            </div>
          )}
        </>
      )}
    </div>
  );
}
