/* Marketing → Connections (#marketing-connections, marketing.view): the brands (Brands.tsx: each brand's Instagram,
   page and ad account IDs, competitors and tokens, added and changed here by those who manage settings), then
   Readiness.tsx: what each brand lacks to launch ads and to post. Nothing else: every system the agents work with
   (Instagram, the ads, amoCRM, the sales system, voice, video…) is set once on Data → Connections, the same for every
   department (the owner, 2026-11-07), and a key is one for the whole company whichever card saved it. A token never
   comes back to the page: only whether it is saved. */
import { useCallback } from "react";
import type { System } from "../connections/types";
import { useMonitor, type ViewProps } from "../context";
import { BrandsSection } from "./Brands";
import { Readiness } from "./Readiness";
import { marketingTexts } from "./texts";

/** GET /api/marketing/connections: still answered for other readers; this page does not ask it any more. */
export interface BotState {
  set: boolean;
  state: "ok" | "warn" | "bad" | "off";
  code: string;
  bot?: string;
  pending?: number;
  detail?: string;
}

export interface MarketingConnectionsPage {
  bot?: BotState;
  systems: System[];
}

export function MarketingConnectionsView({ active, visit }: ViewProps) {
  const { lang, can } = useMonitor();
  const m = marketingTexts[lang];
  const changed = useCallback(() => undefined, []);         // a brand saved: the Brands block reads itself again
  return (
    <div id="marketing-connections-page">
      <p className="page-lead">{m.connLead}</p>
      <BrandsSection active={active} visit={visit} manage={can("settings.manage")} onChanged={changed} />
      <Readiness active={active} visit={visit} />
    </div>
  );
}
