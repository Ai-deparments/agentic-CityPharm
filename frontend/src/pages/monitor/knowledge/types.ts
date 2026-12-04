/* What the server answers about the documents the agents read (agentco/apps/pages/services/data.py Data.documents, Data.search,
   Data.read_now; docs/data.md). Every sentence in it is in the language the request asked for (?lang=). */

/** GET /api/data/documents */
export interface KnowledgeList {
  documents: KnowledgeDoc[];
  /** Passages read, all files together (the knowledge package's count, also of files changed since). */
  passages: number;
  /** The suffixes the agents read: [".md", ".txt", ".csv", ".docx", ".xlsx", ".pdf"]. */
  types: string[];
  /** The company's departments by name, then Laws ({id: "law"}) last. */
  departments: { id: string; name: string }[];
}

export type DocState = "read" | "waiting" | "empty" | "problem" | "unreadable";

export interface KnowledgeDoc {
  /** Inside knowledge/, with "/": "price.csv", "hr/rules.md", "law/Mehnat kodeksi.pdf". */
  path: string;
  name: string;
  /** Bytes. */
  size: number;
  /** Seconds since the epoch. */
  modified: number;
  /** "" (everyone), a department's id, or "law". */
  department: string;
  /** The department's name, "Laws (…)" for law, "" for everyone. */
  department_name: string;
  state: DocState | string;
  passages: number;
  /** Why it could not be read (state "problem"), else null. */
  problem: string | null;
}

/** GET /api/data/documents/search?q=&dept= */
export interface KnowledgeSearch {
  /** What was searched: the question's words longer than two letters, joined by " | " ("" when there was none). */
  query: string;
  top?: number;
  results: SearchHit[];
}

export interface SearchHit {
  /** "hr/rules.md", "law/x.pdf", or "note:YYYY-MM-DD" (what an agent saved). */
  source: string;
  title: string | null;
  text: string;
  score: number;
  /** One of the passages an agent gets with this question. */
  used: boolean;
}

/** POST /api/data/documents/read */
export interface ReadAnswer {
  message: string;
  detail?: string[];
}
