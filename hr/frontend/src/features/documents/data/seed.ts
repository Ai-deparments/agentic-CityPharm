import type { DocumentFile, DocumentFolder } from "./types";

const MB = 1024 * 1024;

// People: emp-021 Laylo Abdullayeva · emp-023 Dildora Fayziyeva · emp-003 Jamshid Rahimov · emp-011 Davron Sobirov · emp-022 Sardor Xolmatov · emp-024 Mohira Aliyeva
// Folder names / descriptions are user-facing seed content (Uzbek). Share targets must match `DEPARTMENTS` / `OFFICES` / `EMPLOYEE_GROUPS`.
export const FOLDER_SEED: readonly DocumentFolder[] = [
  {
    id: "fld-designer-essential",
    name: "Dizaynerlar uchun asosiy hujjatlar",
    description: "Yangi dizaynerlar uchun brend materiallari va dizayn yoʻriqnomalari",
    createdById: "emp-001",
    createdAt: "2023-03-28",
    share: { scope: "department", targets: ["Dizayn"] },
  },
  {
    id: "fld-essential-tax",
    name: "Soliq hujjatlari",
    description: "Soliq hisobotlari va toʻlovlar boʻyicha asosiy hujjatlar",
    createdById: "emp-021",
    createdAt: "2023-03-24",
    share: { scope: "everyone", targets: [] },
  },
  {
    id: "fld-project-manager",
    name: "Loyiha boshqaruvi",
    description: "",
    createdById: "emp-023",
    createdAt: "2023-01-21",
    share: { scope: "everyone", targets: [] },
  },
  {
    id: "fld-uiux-designer",
    name: "UI/UX dizayn",
    description: "UI/UX dizayn jamoasi uchun ish tartibi va standartlar",
    createdById: "emp-003",
    createdAt: "2023-01-10",
    share: { scope: "department", targets: ["Dizayn", "Mahsulot jamoasi"] },
  },
  {
    id: "fld-it-development",
    name: "IT ishlab chiqish",
    description: "IT ishlab chiqish jamoasi uchun ish tartibi va yoʻriqnomalar",
    createdById: "emp-011",
    createdAt: "2022-01-01",
    share: {
      scope: "employee-group",
      targets: ["Moslashuvdagi xodimlar", "Ishdan chiqayotgan xodimlar", "Sinov muddatidagi xodimlar", "Barcha xodimlar", "Toʻliq stavkali xodimlar"],
    },
  },
  {
    id: "fld-recruitment-kit",
    name: "Ishga qabul toʻplami",
    description: "Suhbat baholash varaqalari, taklif xati shablonlari va ishga olish nazorat roʻyxatlari",
    createdById: "emp-024",
    createdAt: "2022-11-14",
    share: { scope: "offices", targets: ["Bosh ofis"] },
  },
  {
    id: "fld-engineering-handbook",
    name: "Dasturchilar qoʻllanmasi",
    description: "",
    createdById: "emp-022",
    createdAt: "2022-08-02",
    share: { scope: "department", targets: ["IT"] },
  },
];

const pdf = (id: string, folderId: string, name: string, mb: number, uploadedById: string, uploadedAt: string): DocumentFile => ({
  id,
  folderId,
  name,
  kind: "pdf",
  sizeBytes: Math.round(mb * MB),
  uploadedById,
  uploadedAt,
});

// File names are not translated (brief: file names stay).
export const FILE_SEED: readonly DocumentFile[] = [
  pdf("file-tax-01", "fld-essential-tax", "Essential Tax 01.pdf", 1, "emp-021", "2023-03-24"),
  pdf("file-tax-02", "fld-essential-tax", "Essential Tax 02.pdf", 1.5, "emp-021", "2023-03-24"),
  pdf("file-tax-03", "fld-essential-tax", "Essential Tax 03.pdf", 2, "emp-021", "2023-03-25"),
  pdf("file-tax-04", "fld-essential-tax", "Essential Tax 04.pdf", 2, "emp-001", "2023-03-27"),
  pdf("file-tax-05", "fld-essential-tax", "Essential Tax 05.pdf", 2.5, "emp-001", "2023-03-28"),
  pdf("file-pm-01", "fld-project-manager", "Project Charter Template.pdf", 4.2, "emp-023", "2023-01-21"),
  { id: "file-pm-02", folderId: "fld-project-manager", name: "Sprint Planning Sheet.xlsx", kind: "sheet", sizeBytes: Math.round(6.1 * MB), uploadedById: "emp-023", uploadedAt: "2023-01-22" },
  { id: "file-pm-03", folderId: "fld-project-manager", name: "Stakeholder Map.docx", kind: "doc", sizeBytes: Math.round(4.7 * MB), uploadedById: "emp-001", uploadedAt: "2023-02-03" },
  pdf("file-ux-01", "fld-uiux-designer", "Design Review SOP.pdf", 5.5, "emp-003", "2023-01-10"),
  pdf("file-ux-02", "fld-uiux-designer", "Handoff Checklist.pdf", 5.5, "emp-002", "2023-01-12"),
  pdf("file-it-01", "fld-it-development", "Code Review SOP.pdf", 6, "emp-011", "2022-01-01"),
  pdf("file-it-02", "fld-it-development", "Incident Response Runbook.pdf", 4, "emp-011", "2022-01-05"),
  pdf("file-it-03", "fld-it-development", "Release Procedure.pdf", 5, "emp-022", "2022-02-14"),
  { id: "file-it-04", folderId: "fld-it-development", name: "Architecture Overview.png", kind: "image", sizeBytes: Math.round(5 * MB), uploadedById: "emp-022", uploadedAt: "2022-03-01" },
  pdf("file-rec-01", "fld-recruitment-kit", "Interview Scorecard.pdf", 0.8, "emp-024", "2022-11-14"),
  { id: "file-rec-02", folderId: "fld-recruitment-kit", name: "Offer Letter Template.docx", kind: "doc", sizeBytes: Math.round(1.2 * MB), uploadedById: "emp-024", uploadedAt: "2022-11-15" },
];
