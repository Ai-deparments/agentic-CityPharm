/* Words the Spreadsheets view needs beyond the old page's (texts.ts): the refusal of a file too large, said before it
   is sent — the server's own sentence for it (setup_text web.too_big). Sent, such a file was refused only after the
   whole upload, or ended as the browser's "Failed to fetch" (spec §9.11, A2). And a Google sheet as a table's source:
   its address and range, read with the Google key saved on the Connections page. */
import type { Lang } from "../../../lib/i18n";

const en = {
  shTooBig: "The file is too large (over {mb} MB).",
  shFrom: "Where the table is",
  shFromFile: "A file (.xlsx, .csv)",
  shFromGoogle: "A Google sheet",
  shStepGoogle: "1. The Google sheet",
  shAddress: "The sheet's address",
  shAddressHint: "Open the sheet in Google Sheets and copy the address from the browser.",
  shRange: "Range (optional)",
  shRangeHint: "Sheet1!A1:Z — empty: the whole first sheet.",
  shRead: "Read the sheet",
  shReading: "Reading the Google sheet…",
  shReadOk: "Read “{title}”.",
  shShareFirst: "Share the sheet with {email} as Viewer (Share → add the e-mail → Viewer), then read it here.",
  shNoKey: "Google Sheets is not connected yet: add the Google key on the Connections page first.",
  shToConnections: "Open Connections",
  shOpenGoogle: "Open in Google Sheets",
  shReadAgo: "read {t}",
};

const uz: typeof en = {
  shTooBig: "Fayl juda katta ({mb} MB dan ortiq).",
  shFrom: "Jadval qayerda",
  shFromFile: "Fayl (.xlsx, .csv)",
  shFromGoogle: "Google jadvali",
  shStepGoogle: "1. Google jadvali",
  shAddress: "Jadval manzili",
  shAddressHint: "Jadvalni Google Sheets’da oching va manzilni brauzerdan nusxalang.",
  shRange: "Oraliq (ixtiyoriy)",
  shRangeHint: "Sheet1!A1:Z — bo‘sh: birinchi varaq to‘liq.",
  shRead: "Jadvalni o‘qish",
  shReading: "Google jadvali o‘qilmoqda…",
  shReadOk: "“{title}” o‘qildi.",
  shShareFirst: "Jadvalni {email} ga Viewer (ko‘ruvchi) qilib ulashing (Share → e-pochtani qo‘shing → Viewer), so‘ng shu yerda o‘qing.",
  shNoKey: "Google Sheets hali ulanmagan: avval Google kalitini Ulanishlar sahifasida qo‘shing.",
  shToConnections: "Ulanishlarni ochish",
  shOpenGoogle: "Google Sheets’da ochish",
  shReadAgo: "o‘qilgan {t}",
};

export const moreTexts: Record<Lang, typeof en> = { en, uz };
