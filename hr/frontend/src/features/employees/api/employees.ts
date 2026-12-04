// The employees module's calls to the platform (/api/hr/employees…, hrapp/apps/hr/employees). Components never touch
// this file directly; they go through `hooks.ts`. The server speaks its own enums (ONBOARDING, FULLTIME) and numeric
// ids; this file turns its answers into the `EmployeeRecord` the components read and back again:
//   - a person's `id` and `managerId` are the server's numeric ids as text (the ids `@/lib/directory` looks people up
//     by); the server also accepts a former mock id (emp-001) in a path;
//   - a section the signed-in person may not see (personal info, address, job information, documents…) is absent from
//     the answer and comes out empty here;
//   - `payroll` belongs to the payroll module: this module only leaves it empty (no amounts are known here).
import { download, get, post, upload } from "@/lib/http";
import { workingDays } from "@/lib/directory";
import type { Employee } from "@/data/people";
import type {
  ContractEntry,
  DocumentKind,
  EmployeeDocument,
  EmployeeFilters,
  EmployeeRecord,
  EmployeeStatus,
  EmploymentType,
  JobTimelineEntry,
  WorkSchedule,
} from "../data/types";

// ------------------------------------------------------------------ what the server sends
type Id = string | number;

interface ApiSchedule { id: number; name: string; hoursPerWeek: number; startTime: string; endTime: string; daysOff: number[] }
interface ApiJobEvent { id: number; legacyId: string | null; effectiveDate: string; jobTitle: string; positionType: string; employmentType: string; lineManager: string }
interface ApiContract { id: number; legacyId: string | null; number: string; name: string; type: string; startDate: string; endDate: string | null }
interface ApiDocument { id: number; legacyId: string | null; kind: DocumentKind; name: string; sizeKb: number; uploadedAt: string; hasFile?: boolean }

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
  managerRef: string | null;
  joinDate: string | null;
  accountStatus: Employee["accountStatus"];
  avatarTint: Employee["avatarTint"];
  // sections, each present only with its permission
  legalName?: string;
  birthDate?: string | null;
  nationality?: string;
  maritalStatus?: EmployeeRecord["maritalStatus"];
  personalTaxId?: string;
  socialInsurance?: string;
  healthInsurance?: string;
  timezone?: string;
  birthdayVisibility?: EmployeeRecord["birthdayVisibility"];
  address?: EmployeeRecord["address"];
  emergencyContact?: EmployeeRecord["emergencyContact"];
  jobTimeline?: ApiJobEvent[];
  contracts?: ApiContract[];
  workSchedule?: ApiSchedule;
  documents?: ApiDocument[];
  /** The staff list row behind this person (/api/staff), sent only to staff.view holders. */
  staffId?: number | null;
  workPhone?: string;
  source?: "odoo" | "manual";
  locked?: string[];
  odooArchived?: boolean;
}

// ------------------------------------------------------------------ enums and ids, both ways
const STATUS_IN: Record<string, EmployeeStatus> = { ONBOARDING: "ON_BOARDING" };
const STATUS_OUT: Record<string, string> = { ON_BOARDING: "ONBOARDING" };
const TYPE_IN: Record<string, EmploymentType> = { FULLTIME: "Fulltime", PARTTIME: "Parttime", CONTRACTOR: "Contractor" };
const TYPE_OUT: Record<string, string> = { Fulltime: "FULLTIME", Parttime: "PARTTIME", Contractor: "CONTRACTOR" };

const statusIn = (value: string) => STATUS_IN[value] ?? (value as EmployeeStatus);
const statusOut = (value: string) => STATUS_OUT[value] ?? value;
const typeIn = (value: string) => TYPE_IN[value] ?? (value as EmploymentType);
const typeOut = (value: string) => TYPE_OUT[value] ?? value;
const idOf = (row: { id: number; legacyId: string | null }) => row.legacyId ?? String(row.id);
const ref = (id: Id) => encodeURIComponent(String(id));

const scheduleIn = (ws: ApiSchedule | undefined): WorkSchedule =>
  ws ? { name: ws.name, days: workingDays(ws.daysOff), hoursPerWeek: ws.hoursPerWeek } : { name: "", days: "", hoursPerWeek: 0 };

function recordIn(raw: ApiEmployee): EmployeeRecord {
  const joinDate = raw.joinDate ?? "";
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
    status: statusIn(raw.status),
    employmentType: typeIn(raw.employmentType),
    gender: raw.gender ?? ("" as Employee["gender"]), // not known, or not shown to this person: never guessed
    managerId: raw.managerId === null || raw.managerId === undefined ? raw.managerRef : String(raw.managerId),
    joinDate,
    birthDate: raw.birthDate ?? "",
    accountStatus: raw.accountStatus,
    avatarTint: raw.avatarTint,
    legalName: raw.legalName ?? "",
    maritalStatus: raw.maritalStatus ?? null,
    nationality: raw.nationality ?? "",
    personalTaxId: raw.personalTaxId ?? "",
    socialInsurance: raw.socialInsurance ?? "",
    healthInsurance: raw.healthInsurance ?? "",
    timezone: raw.timezone ?? "",
    birthdayVisibility: raw.birthdayVisibility ?? "EVERYONE",
    address: raw.address ?? { primary: "", country: "", state: "", city: "", postCode: "" },
    emergencyContact: raw.emergencyContact ?? { fullName: "", phone: "" },
    jobTimeline: (raw.jobTimeline ?? []).map(
      (e): JobTimelineEntry => ({ id: idOf(e), effectiveDate: e.effectiveDate, jobTitle: e.jobTitle, positionType: e.positionType, employmentType: typeIn(e.employmentType), lineManager: e.lineManager }),
    ),
    contracts: (raw.contracts ?? []).map((c): ContractEntry => ({ id: idOf(c), number: c.number, name: c.name, type: c.type, startDate: c.startDate, endDate: c.endDate })),
    workSchedule: scheduleIn(raw.workSchedule),
    payroll: { salary: 0, recurring: [], oneOff: [], offset: 0, jobDate: joinDate, geofencingDate: null, lastWorkingDate: null },
    documents: (raw.documents ?? []).map((d): EmployeeDocument => ({ id: idOf(d), kind: d.kind, name: d.name, sizeKb: d.sizeKb, uploadedAt: d.uploadedAt, hasFile: Boolean(d.hasFile) })),
    staffId: raw.staffId ?? null,
    workPhone: raw.workPhone ?? "",
    source: raw.source ?? "manual",
    locked: raw.locked ?? [],
    odooArchived: Boolean(raw.odooArchived),
  };
}

// Fields of the record the server changes through `employees/<id>/update`; the rest are read-only there
// (id, name, status, payroll and the three lists have their own calls).
const UPDATABLE = [
  "email", "phone", "jobTitle", "department", "office", "managerId", "joinDate", "birthDate", "gender", "employeeNo", "accountStatus", "avatarTint",
  "legalName", "maritalStatus", "nationality", "personalTaxId", "socialInsurance", "healthInsurance", "timezone", "birthdayVisibility",
  "address", "emergencyContact",
] as const satisfies readonly (keyof EmployeeRecord)[];

function patchOut(patch: Partial<EmployeeRecord>): Record<string, unknown> {
  const body: Record<string, unknown> = {};
  for (const key of UPDATABLE) if (patch[key] !== undefined) body[key] = patch[key];
  if (patch.employmentType !== undefined) body.employmentType = typeOut(patch.employmentType);
  if (patch.workSchedule !== undefined) body.workSchedule = { name: patch.workSchedule.name };
  if (patch.name !== undefined) {
    const [first = "", ...rest] = patch.name.trim().split(/\s+/);
    body.firstName = first;
    if (rest.length) body.lastName = rest.join(" ");
  }
  return body;
}

// ------------------------------------------------------------------ reads
const EVERYONE = 200; // the server's largest page

export async function listEmployees(filters: EmployeeFilters): Promise<EmployeeRecord[]> {
  const page = await get<{ items: ApiEmployee[] }>("employees", {
    query: filters.query.trim(),
    office: filters.office,
    jobTitle: filters.jobTitle,
    status: filters.status ? statusOut(filters.status) : "",
    source: filters.source,
    pageSize: EVERYONE,
  });
  return page.items.map(recordIn);
}

export async function listAllEmployees(): Promise<EmployeeRecord[]> {
  const page = await get<{ items: ApiEmployee[] }>("employees", { pageSize: EVERYONE });
  return page.items.map(recordIn);
}

export async function getEmployee(id: Id): Promise<EmployeeRecord> {
  return recordIn(await get<ApiEmployee>(`employees/${ref(id)}`));
}

// ------------------------------------------------------------------ changes
export interface CreateEmployeeInput {
  firstName: string;
  lastName: string;
  email: string;
  joinDate: string;
  phone?: string;
  jobTitle?: string;
  department?: string;
  office?: string;
  managerId?: string | null;
}

export async function createEmployee(input: CreateEmployeeInput): Promise<EmployeeRecord> {
  // everything the server takes at once, so a new person is complete without a second "edit" step (owner 20.11)
  const body = {
    firstName: input.firstName.trim(),
    lastName: input.lastName.trim(),
    email: input.email.trim(),
    joinDate: input.joinDate,
    phone: (input.phone ?? "").trim(),
    jobTitle: input.jobTitle ?? "",
    department: input.department ?? "",
    office: input.office ?? "",
    managerId: input.managerId || null,
  };
  return recordIn(await post<ApiEmployee>("employees", body));
}

export async function updateEmployee(id: Id, patch: Partial<EmployeeRecord>): Promise<EmployeeRecord> {
  let saved = recordIn(await post<ApiEmployee>(`employees/${ref(id)}/update`, patchOut(patch)));
  if (patch.status !== undefined && patch.status !== saved.status) saved = await setEmployeeStatus(id, patch.status);
  return saved;
}

export async function setEmployeeStatus(id: Id, status: EmployeeStatus): Promise<EmployeeRecord> {
  return recordIn(await post<ApiEmployee>(`employees/${ref(id)}/status`, { status: statusOut(status) }));
}

export async function deleteEmployee(id: Id): Promise<void> {
  await post<unknown>(`employees/${ref(id)}/delete`);
}

export async function addJobTimelineEntry(id: Id, entry: Omit<JobTimelineEntry, "id">): Promise<EmployeeRecord> {
  return recordIn(await post<ApiEmployee>(`employees/${ref(id)}/job-timeline`, { ...entry, employmentType: typeOut(entry.employmentType) }));
}

export async function addContract(id: Id, entry: Omit<ContractEntry, "id">): Promise<EmployeeRecord> {
  return recordIn(await post<ApiEmployee>(`employees/${ref(id)}/contracts`, entry));
}

/** Uploads the files themselves (multipart, one request each): the server checks and keeps the bytes. */
export async function addDocuments(id: Id, kind: DocumentKind, files: readonly File[]): Promise<EmployeeRecord> {
  let saved: ApiEmployee | null = null;
  for (const file of files) saved = await upload<ApiEmployee>(`employees/${ref(id)}/documents/upload`, file, { kind });
  if (!saved) throw new Error("no files");
  return recordIn(saved);
}

/** The document's bytes, saved to the person's computer under its name. */
export async function downloadDocument(id: Id, documentId: Id, name: string): Promise<void> {
  await download(`employees/${ref(id)}/documents/${ref(documentId)}/download`, name);
}

export async function removeDocument(id: Id, documentId: Id): Promise<EmployeeRecord> {
  return recordIn(await post<ApiEmployee>(`employees/${ref(id)}/documents/${ref(documentId)}/remove`));
}
