/* How the board names an agent: its persona and job ("Zarina · HR manager"), a branch copy ("· Chilonzor"), the
   model it runs on, and two letters for its avatar. From /api/org (agentco/apps/core/site.Site.org_summary). */

export interface OrgAgent {
  name: string;
  persona?: string | null;
  role?: string;
  tier: string;
  model?: string | null;
  department: string;
  reports_to?: string | null;
  kind?: string | null;
  tools: string[];
}

export interface Department {
  id: string;
  name: string;
  color?: string | null;
  agents: string[];
}

export interface Org {
  company: string;
  language: string;
  lang: string;
  provider: string;
  departments: Department[];
  agents: Record<string, OrgAgent>;
  entry: string;
}

const MODELS: Record<string, string> = {
  "claude-opus-5-5": "Opus 5.5", "claude-opus-5": "Opus 5", "claude-sonnet-5": "Sonnet 5", "claude-haiku-4-5": "Haiku 4.5",
};

export function agentOf(org: Org | null, id: string): OrgAgent {
  return org?.agents[id] ?? { name: id, tier: "T2", department: "", tools: [] };
}

/** A branch copy's name: "kassir#chilonzor" → "chilonzor". */
export function copyOf(id: string): string {
  return id.includes("#") ? id.split("#")[1] : "";
}

export function who(org: Org | null, id: string): string {
  const a = agentOf(org, id);
  const copy = copyOf(id) ? ` · ${copyOf(id)}` : "";
  const named = a.persona && !a.name.toLowerCase().includes(a.persona.toLowerCase()) ? `${a.persona} · ${a.name}` : a.name;
  return named + copy;
}

export function modelLabel(a: OrgAgent): string {
  return a.kind === "job" ? "code" : (a.model && MODELS[a.model]) || a.model || "";
}

export function initials(org: Org | null, id: string): string {
  const a = agentOf(org, id);
  const words = (a.persona || a.name || id).replace(/[()]/g, " ").split(/\s+/).filter(Boolean);
  const first = (words[0] || "?")[0];
  const second = words[1] ? words[1][0] : (words[0] || "")[1] || "";
  return (first + second).toUpperCase();
}
