// Settings module — fixed option lists (Uzbek user-facing content; ids, enum values, brand names and e-mails unchanged).
// Money is in UZS (whole so'm); formulas (monthly = annual / 0.8) are preserved.
import type {
  CompanyInfo,
  Department,
  JobTitle,
  Office,
  PermissionLevel,
  Plan,
  Role,
  IntegrationCategory,
  Weekday,
  WorkSchedule,
} from "./types";

export const WEEKDAYS: Weekday[] = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

export const PHONE_CODES = [
  { value: "+998", label: "+998" },
  { value: "+7", label: "+7" },
  { value: "+62", label: "+62" },
  { value: "+1", label: "+1" },
  { value: "+44", label: "+44" },
  { value: "+65", label: "+65" },
];

export const COUNTRIES = ["Uzbekistan", "Indonesia", "Singapore", "Malaysia", "United States", "United Kingdom"] as const;

export const TIMEZONES = [
  "GMT +05:00 Tashkent",
  "GMT +07:00 Bangkok, Ha Noi, Jakarta",
  "GMT +08:00 Kuala Lumpur, Singapore",
  "GMT +00:00 London",
  "GMT -05:00 New York",
] as const;

export const PERMISSION_SECTIONS = [
  "Profile Picture",
  "Personal Info",
  "Address",
  "Emergency Contact",
  "Offboarding Details",
  "Bank Info",
  "Job Information",
  "Work Schedule",
  "Time Off",
  "Attendance",
  "Payroll",
  "Documents",
] as const;

export const PERMISSION_LEVELS: PermissionLevel[] = ["view_edit", "view", "none"];

export const INTEGRATION_CATEGORIES: IntegrationCategory[] = ["ats", "communication", "calendar", "payroll"];

export const PLANS: Plan[] = [
  {
    id: "essentials",
    name: "Essentials tarifi",
    tagline: "Asosiy HR jarayonlarini markazlashtirish va avtomatlashtirishni boshlang.",
    annualMonthlyPrice: 37_500,
    monthlyPrice: 46_875,
    features: ["Asosiy HR", "Taʼtil va davomat", "Masofaviy ishga kiritish", "Ishga qabul qilish", "Mobil ilova (xodim oʻz-oʻziga xizmat)", "Integratsiyalar"],
    trial: false,
  },
  {
    id: "perform",
    name: "Perform tarifi",
    tagline: "Xodimlaringiz samaradorligini chaqqon jamoalarda oshirishni boshlang.",
    badge: { label: "Tavsiya etiladi", tone: "success" },
    annualMonthlyPrice: 50_000,
    monthlyPrice: 62_500,
    lead: "Essentials tarifi + samaradorlikni boshqarish imkoniyatlari",
    features: ["Oʻz-oʻzini baholash", "Tashkiliy baholash", "Loyiha asosida baholash", "Avtomatik baholash jadvali", "Tayyor baholash shablonlari"],
    trial: true,
  },
  {
    id: "engage",
    name: "Engage tarifi",
    tagline: "Jalb etuvchi va taqsimlangan ish madaniyatini shakllantirishni boshlang.",
    badge: { label: "Eng foydali", tone: "orange" },
    annualMonthlyPrice: 75_000,
    monthlyPrice: 93_750,
    lead: "Perform tarifi + xodimlarni jalb etish imkoniyatlari",
    features: ["Hamkasblar fikri va eʼtirof", "Soʻrovnomalar va puls soʻrovlari", "Kompaniya ijtimoiy lentasi", "Qiziqish guruhlari", "Tezkor xabarlar"],
    trial: true,
  },
];

export const planById = (id: string | null | undefined) => PLANS.find((p) => p.id === id);
