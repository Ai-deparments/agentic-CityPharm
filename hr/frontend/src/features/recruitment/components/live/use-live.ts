// The state of «Rekruter jonli»: the snapshot from the server, kept up to date by the live stream (server-sent events).
// The server pushes; the page only listens. When the stream breaks, EventSource reconnects by itself and the page takes
// a fresh snapshot, so nothing said meanwhile is lost from the picture (the tables are the record; the stream is news).
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { STREAM_URL, getLive, type FeedRow, type LiveEvent, type LiveNode, type Sector } from "../../api/live-api";
import { mergeFeed, newestFirst } from "./feed";

export type AgentMode = "idle" | "think" | "typing" | "reading" | "grading" | "heard" | "graded" | "done" | "hr" | "invited" | "first";
export interface AgentState {
  mode: AgentMode;
  candidate: number | null;
  q?: number;
}
export type End = "agent" | "hr" | number;
export interface Flight {
  id: number;
  from: End;
  to: End;
}
export type Connection = "connecting" | "live" | "offline";

const HOLD: Partial<Record<AgentMode, number>> = {
  think: 45_000, typing: 25_000, reading: 15_000, grading: 30_000,
  heard: 3_500, graded: 3_000, done: 4_000, hr: 3_500, invited: 3_500, first: 3_500,
};
const MOVES: Partial<Record<string, Sector>> = { done: "hr", invited: "invited", first: "waiting" };
const ACTIVE_MS = 90_000;

export function prefersReducedMotion(): boolean {
  return typeof window === "undefined" || typeof window.matchMedia !== "function"
    || window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

function flightOf(event: LiveEvent): Omit<Flight, "id"> | null {
  if (event.c === null && event.way !== "recruiter>hr") return null;
  if (event.way === "candidate>recruiter") return { from: event.c as number, to: "agent" };
  if (event.way === "recruiter>candidate") return { from: "agent", to: event.c as number };
  if (event.way === "recruiter>hr") return { from: "agent", to: "hr" };
  return null;
}

export function useLive() {
  const snapshot = useQuery({ queryKey: ["recruitment", "live"], queryFn: getLive, refetchInterval: 60_000 });
  const [nodes, setNodes] = useState<LiveNode[]>([]);
  const [feed, setFeed] = useState<FeedRow[]>([]);
  const [agent, setAgent] = useState<AgentState>({ mode: "idle", candidate: null });
  const [flights, setFlights] = useState<Flight[]>([]);
  const [connection, setConnection] = useState<Connection>("connecting");
  const [active, setActive] = useState<Record<number, number>>({});
  const [now, setNow] = useState(() => Date.now());
  const refetch = snapshot.refetch;
  const timer = useRef<number | undefined>(undefined);
  const nextId = useRef(1);
  const known = useRef<Set<number>>(new Set());
  const refetchSoon = useRef<number | undefined>(undefined);

  useEffect(() => {
    if (!snapshot.data) return;
    setNodes(snapshot.data.nodes);
    known.current = new Set(snapshot.data.nodes.map((n) => n.id));
    const taken = snapshot.data;
    setFeed((live) => mergeFeed(live, taken.feed, taken.now));
  }, [snapshot.data]);

  // quiet nodes turn grey on their own: the clock moves every 30 s
  useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now()), 30_000);
    return () => window.clearInterval(id);
  }, []);

  const later = useCallback(() => {
    window.clearTimeout(refetchSoon.current);
    refetchSoon.current = window.setTimeout(() => void refetch(), 1_500);
  }, [refetch]);

  const onEvent = useCallback((event: LiveEvent) => {
    const c = event.c;
    const stamp = new Date(event.at * 1000).toISOString();
    if (c !== null) {
      setActive((map) => ({ ...map, [c]: Date.now() }));
      if (!known.current.has(c)) later();                       // someone new on the picture: the server says where
      setNodes((list) => list.map((n) => {
        if (n.id !== c) return n;
        const moved = MOVES[event.k];
        return { ...n, lastAt: stamp, sector: moved ?? (event.k === "heard" && n.sector === "waiting" ? "talk" : n.sector),
                 q: event.k === "graded" && event.q ? event.q : n.q, of: event.of ?? n.of };
      }));
    }
    if (event.k === "think_end") {
      setAgent((a) => (a.mode === "think" ? { mode: "idle", candidate: null } : a));
    } else {
      const mode = (event.k === "sent" ? "idle" : event.k === "invite_failed" ? "idle" : event.k) as AgentMode;
      setAgent({ mode, candidate: c, q: event.q });
      window.clearTimeout(timer.current);
      const hold = HOLD[mode];
      if (hold) timer.current = window.setTimeout(() => setAgent({ mode: "idle", candidate: null }), hold);
    }
    const flight = flightOf(event);
    if (flight && !prefersReducedMotion()) {
      const id = nextId.current++;
      setFlights((list) => [...list.slice(-12), { id, ...flight }]);
    }
    if (!event.eph && event.k !== "sent") {
      setFeed((list) => newestFirst([{ kind: event.k, candidateId: c, at: stamp, name: "", q: event.q }, ...list]));
    }
  }, [later]);

  useEffect(() => {
    if (typeof EventSource === "undefined") {
      setConnection("offline");
      return;
    }
    let opened = false;
    const source = new EventSource(STREAM_URL);
    source.onmessage = (message) => {
      let data: Omit<Partial<LiveEvent>, "type"> & { type?: string };
      try {
        data = JSON.parse(message.data);
      } catch {
        return;
      }
      if (data.type === "hello") {
        setConnection("live");
        if (opened) void refetch();                              // back after a break: what happened meanwhile
        opened = true;
      } else if (data.type === "problem") {
        setConnection("offline");
      } else if (data.type === "live" && typeof data.k === "string") {
        onEvent(data as LiveEvent);
      }
    };
    source.onerror = () => setConnection((c) => (c === "offline" ? c : "connecting"));
    return () => {
      source.close();
      window.clearTimeout(timer.current);
      window.clearTimeout(refetchSoon.current);
    };
  }, [onEvent, refetch]);

  const landed = useCallback((id: number) => setFlights((list) => list.filter((f) => f.id !== id)), []);
  const recent = useMemo(() => {
    const out = new Set<number>();
    for (const [id, at] of Object.entries(active)) if (now - at < ACTIVE_MS || Date.now() - at < ACTIVE_MS) out.add(Number(id));
    return out;
  }, [active, now]);

  return { snapshot, nodes, feed, agent, flights, landed, connection, recent, now };
}
