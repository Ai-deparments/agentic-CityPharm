// Live counters on sidebar rows. "openTickets": the support tickets still open (GET /api/hr/help/tickets — the
// account's own, or everyone's for whoever answers tickets; the server decides which).
import { useQuery } from "@tanstack/react-query";
import { get } from "@/lib/http";
import type { NavSection } from "./nav";

function useOpenTickets(enabled: boolean): number {
  const query = useQuery({
    queryKey: ["help", "tickets", "open-count"],
    queryFn: async () => (await get<{ items: { status: string }[] }>("help/tickets")).items.filter((t) => t.status === "OPEN").length,
    enabled,
    staleTime: 60_000,
  });
  return query.data ?? 0;
}

/** The number a row shows: its live counter when above zero. */
export function useNavBadge(section: NavSection): number | undefined {
  const open = useOpenTickets(section.badgeKey === "openTickets");
  return section.badgeKey === "openTickets" && open > 0 ? open : undefined;
}
