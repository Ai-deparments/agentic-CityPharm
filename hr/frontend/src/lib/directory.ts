// The company's real reference lists, read once from the server and shared by every HR page: the people this account
// may see (GET /api/hr/employees — the server applies its ALL/TEAM/SELF scope), departments, offices, job titles and
// work schedules (GET /api/hr/departments|offices|job-titles|work-schedules, hr.settings.view).
//
// Two ways to read it:
//   - `useDirectory()` in components: re-renders when the lists change (after an employee is added or edited);
//   - `employeeById(id)` / `currentEmployee()` anywhere (adapters, helpers): a synchronous lookup in the last answer.
//     The shell waits for the first answer before it draws a page, so these are filled when a page renders.
// `employeeById` takes the server's numeric id (as text or number); a former mock id (`emp-001`, the row's legacyId)
// still finds the person as a fallback. A list this account may not read (403) is simply empty: names then come from
// the employees the account does see.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { get } from "@/lib/http";
import { useSession } from "@/lib/session";
import type { AvatarTint, Employee, EmployeeStatus, EmploymentType } from "@/data/people";

export interface DirectoryItem {
  id: string;
  name: string;
}

export interface DirectorySchedule extends DirectoryItem {
  isDefault: boolean;
  /** Working days, Monday first: `true` when the day is worked. */
  days: boolean[];
  /** Hours per week (minutes per day × worked days). */
  hoursPerWeek: number;
  /** "Dushanba – Juma". */
  daysLabel: string;
}

export interface Directory {
  employees: Employee[];
  departments: DirectoryItem[];
  offices: DirectoryItem[];
  jobTitles: DirectoryItem[];
  schedules: DirectorySchedule[];
  /** The signed-in person's own employee record, when the account has one. */
  me: Employee | null;
  /** The company's name (Settings → Company), "" when this account may not read it. */
  company: string;
  /** True once the server has answered at least once. */
  ready: boolean;
}

export const DIRECTORY_KEY = ["hr", "directory"] as const;

const EMPTY: Directory = { employees: [], departments: [], offices: [], jobTitles: [], schedules: [], me: null, company: "", ready: false };

// ------------------------------------------------------------------ what the server sends
interface ApiEmployee {
  id: number;
  legacyId: string | null;
  employeeNo: string;
  name: string;
  email: string;
  phone: string;
  jobTitle: string;
  department: string;
  office: string;
  status: string;
  employmentType: string;
  gender: Employee["gender"] | null;
  managerId: number | null;
  joinDate: string | null;
  accountStatus: Employee["accountStatus"];
  avatarTint: AvatarTint;
}
interface ApiNamed { id: number; name?: string; title?: string }
interface ApiSchedule { id: number; name: string; isDefault: boolean; days: { enabled: boolean; minutes: number }[] }

const STATUS_IN: Record<string, EmployeeStatus> = { ONBOARDING: "ON_BOARDING" };
const TYPE_IN: Record<string, EmploymentType> = { FULLTIME: "Fulltime", PARTTIME: "Parttime", CONTRACTOR: "Contractor" };

export function employeeFromApi(raw: ApiEmployee): Employee {
  return {
    id: String(raw.id),
    legacyId: raw.legacyId,
    employeeNo: raw.employeeNo,
    name: raw.name,
    email: raw.email,
    phone: raw.phone,
    jobTitle: raw.jobTitle,
    department: raw.department,
    office: raw.office,
    status: STATUS_IN[raw.status] ?? (raw.status as EmployeeStatus),
    employmentType: TYPE_IN[raw.employmentType] ?? (raw.employmentType as EmploymentType),
    gender: raw.gender ?? ("" as Employee["gender"]),
    managerId: raw.managerId === null || raw.managerId === undefined ? null : String(raw.managerId),
    joinDate: raw.joinDate ?? "",
    birthDate: "",
    accountStatus: raw.accountStatus,
    avatarTint: raw.avatarTint,
  };
}

/** A list the account may not read answers 403: it is then empty, not an error of the whole directory. */
async function itemsOr<T>(path: string, query: Record<string, string | number> = {}): Promise<T[]> {
  try {
    return (await get<{ items: T[] }>(path, query)).items;
  } catch {
    return [];
  }
}

/** Every person this account sees, page by page (the server answers at most 200 a page). */
async function everyone(): Promise<ApiEmployee[]> {
  const out: ApiEmployee[] = [];
  for (let page = 1; page <= 50; page += 1) {
    const answer = await get<{ items: ApiEmployee[]; total: number }>("employees", { pageSize: 200, page });
    out.push(...answer.items);
    if (answer.items.length === 0 || out.length >= answer.total) break;
  }
  return out;
}

const named = (rows: ApiNamed[]): DirectoryItem[] =>
  rows.map((r) => ({ id: String(r.id), name: (r.name ?? r.title ?? "").trim() })).filter((r) => r.name);

/** Names the people carry, for a list the account may not read itself. */
const fromPeople = (people: Employee[], key: "department" | "office" | "jobTitle"): DirectoryItem[] =>
  Array.from(new Set(people.map((p) => p[key]).filter(Boolean))).map((name) => ({ id: name, name }));

const WEEKDAYS = ["Dushanba", "Seshanba", "Chorshanba", "Payshanba", "Juma", "Shanba", "Yakshanba"] as const;

/** "Dushanba – Juma" from the days off (ISO weekday numbers); days that are not one run are listed. */
export function workingDays(daysOff: readonly number[]): string {
  const on = [1, 2, 3, 4, 5, 6, 7].filter((day) => !daysOff.includes(day));
  const first = on[0];
  const last = on[on.length - 1];
  if (first === undefined || last === undefined) return "";
  const name = (day: number) => WEEKDAYS[day - 1] ?? "";
  if (on.length === 1) return name(first);
  return last - first + 1 === on.length ? `${name(first)} – ${name(last)}` : on.map(name).join(", ");
}

const byName = (a: DirectoryItem, b: DirectoryItem) => a.name.localeCompare(b.name);

export async function fetchDirectory(): Promise<Directory> {
  // The company's lists are read behind hr.settings.view: an account without it (an employee) would only collect five
  // 403s on every page, so it is not asked and the names come from the people it may see. Unknown yet → ask.
  const session = useSession.getState();
  const lists = !session.me || session.can("hr.settings.view");
  const none = async <T,>(): Promise<T[]> => [];
  const [people, departments, offices, jobTitles, schedules, company] = await Promise.all([
    everyone().catch((): ApiEmployee[] => []),
    lists ? itemsOr<ApiNamed>("departments") : none<ApiNamed>(),
    lists ? itemsOr<ApiNamed>("offices") : none<ApiNamed>(),
    lists ? itemsOr<ApiNamed>("job-titles") : none<ApiNamed>(),
    lists ? itemsOr<ApiSchedule>("work-schedules") : none<ApiSchedule>(),
    lists ? get<{ name: string }>("company").then((c) => c.name ?? "", () => "") : Promise.resolve(""),
  ]);
  const employees = people.map(employeeFromApi).sort((a, b) => a.name.localeCompare(b.name));
  const pick = (rows: ApiNamed[], key: "department" | "office" | "jobTitle") => (rows.length ? named(rows) : fromPeople(employees, key)).sort(byName);
  const next: Directory = {
    employees,
    departments: pick(departments, "department"),
    offices: pick(offices, "office"),
    jobTitles: pick(jobTitles, "jobTitle"),
    schedules: schedules.map((s) => {
      const days = s.days.map((d) => d.enabled);
      const minutes = s.days.reduce((sum, d) => sum + (d.enabled ? d.minutes : 0), 0);
      const off = days.flatMap((on, i) => (on ? [] : [i + 1]));
      return { id: String(s.id), name: s.name, isDefault: s.isDefault, days, hoursPerWeek: Math.round((minutes / 60) * 10) / 10, daysLabel: workingDays(off) };
    }),
    me: null,
    company,
    ready: true,
  };
  publish(next);
  return state;
}

// ------------------------------------------------------------------ the shared, synchronous copy
let state: Directory = EMPTY;
let index = new Map<string, Employee>();

function myEmployeeId(): string | null {
  const own = useSession.getState().me?.employee;
  return own ? String(own.id) : null;
}

function publish(next: Directory): void {
  index = new Map();
  for (const person of next.employees) {
    index.set(person.id, person);
    if (person.legacyId && !index.has(person.legacyId)) index.set(person.legacyId, person);
  }
  const mine = myEmployeeId();
  state = { ...next, me: mine ? (index.get(mine) ?? null) : null };
  LIVE_OFFICES.splice(0, LIVE_OFFICES.length, ...namesOf(state.offices));
  LIVE_DEPARTMENTS.splice(0, LIVE_DEPARTMENTS.length, ...namesOf(state.departments));
}

/** Live name lists for code that still reads plain arrays (documents/*); refilled in place by `publish`. */
export const LIVE_OFFICES: string[] = [];
export const LIVE_DEPARTMENTS: string[] = [];
/** The signed-in person, for code that still reads `CURRENT_USER.id`. */
export const CURRENT_USER = {
  get id(): string {
    return currentEmployeeId();
  },
};

/** The person with this server id (or, as a fallback, this former mock id); undefined when the account cannot see them. */
export function employeeById(id: string | number | null | undefined): Employee | undefined {
  if (id === null || id === undefined || id === "") return undefined;
  return index.get(String(id));
}

/** The person from the directory, else a bare record carrying the name a server answer sent with the row (a
 *  colleague outside this account's directory); undefined when neither is known. */
export function employeeOr(id: string | number | null | undefined, name: string | null | undefined): Employee | undefined {
  const found = employeeById(id);
  if (found || !name) return found;
  return {
    id: String(id ?? ""), legacyId: null, employeeNo: "", name, email: "", phone: "", jobTitle: "", department: "", office: "",
    status: "ACTIVE", employmentType: "Fulltime", gender: "" as Employee["gender"], managerId: null, joinDate: "", birthDate: "",
    accountStatus: "ACTIVATED", avatarTint: "green",
  };
}

/** The person's display name, or `fallback` when the account cannot see them. */
export const nameOf = (id: string | number | null | undefined, fallback = ""): string => employeeById(id)?.name ?? fallback;

/** Everyone in the last answer (sorted by name). */
export const allEmployees = (): Employee[] => state.employees;

/** The company's name ("" when unknown to this account). */
export const companyName = (): string => state.company;

/** The signed-in person's employee record (null for an account without one). */
export const currentEmployee = (): Employee | null => state.me;

/** The signed-in person's employee id as the server knows it ("" without an employee record). */
export const currentEmployeeId = (): string => myEmployeeId() ?? "";

/** The directory for components: re-renders when it changes. */
export function useDirectory(): Directory {
  return useDirectoryQuery().data ?? state;
}

const useDirectoryQuery = () => useQuery({ queryKey: DIRECTORY_KEY, queryFn: fetchDirectory, staleTime: 60_000 });

/** True until the first answer (or failure) — the shell waits on it. */
export const useDirectoryPending = (): boolean => useDirectoryQuery().isPending;

/** Call after a change to people or reference lists (employee added, renamed, moved; office created…). */
export function useRefreshDirectory(): () => Promise<void> {
  const client = useQueryClient();
  return () => client.invalidateQueries({ queryKey: DIRECTORY_KEY });
}

/** Select options from a directory list (value and label are the name: the server filters and stores by name). */
export const namesOf = (items: readonly DirectoryItem[]): string[] => items.map((i) => i.name);
