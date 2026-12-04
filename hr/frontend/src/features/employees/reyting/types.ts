// The rating's answers (GET /api/hr/reyting, /api/hr/reyting/<ref>: hrapp/apps/hr/reyting). Every number is the
// server's: the page draws them and never counts.
export type Pair = { uz: string; ru: string };
export type AxisStatus = "ok" | "no_data" | "not_connected" | "info";
export type Grade = "alo" | "yaxshi" | "orta" | "past";
export type FactKind = "int" | "money" | "percent" | "minutes" | "text" | "date";

export interface AxisMeta {
  key: string;
  module: string;
  label: Pair;
  formula: Pair;
  money: boolean;
  scored: boolean;
  /** The HR page it is read from; {ref} = the person, {month} = YYYY-MM. */
  link: string;
}

export interface Fact {
  key: string;
  label: Pair;
  value: number | string | null;
  kind: FactKind;
}

export interface AxisValue {
  status: AxisStatus;
  score: number | null;
  facts: Fact[];
  note: Pair | null;
}

export interface RatedPerson {
  id: number;
  ref: string;
  name: string;
  job: string;
  office: string;
  officeId: number | null;
  department: string;
  departmentId: number | null;
  avatarUrl: string;
  hiredAt: string | null;
  status: string;
  score: number | null;
  grade: Grade | null;
  counted: number;
  axes: Record<string, AxisValue>;
}

interface Head {
  month: string;
  label: Pair;
  today: string;
  axes: AxisMeta[];
}

export interface Rating extends Head {
  people: RatedPerson[];
  count: number;
  countAll: number;
  grades: Record<Grade, number>;
  noScore: number;
  options: { offices: { id: number; name: string }[]; departments: { id: number; name: string }[] };
}

export interface RatingOne extends Head {
  person: RatedPerson;
}

export type RatingSort = "score" | "-score" | "name";
