/* Words the Departments view needs beyond the old page's (texts.ts): the singular forms the old page lacked
   ("1 departments", "1 of them run"), and the license's states in words — the old line showed the server's English
   token ("License: grace (…)", "License: invalid ()") in both languages. The sentences are the ones the terminal
   already says (setup_text lic.st.*). Uzbek has no singular after a number, so its forms repeat the plural's text.
   And what the page says when a 200 brings something it cannot read (shape.ts), which the old page did not handle;
   and, to whoever may not switch (agents.manage is the installer's alone: permissions.INSTALLER_ONLY), who does. */
import type { Lang } from "../../../lib/i18n";

const en = {
  orgTotal1: "1 department · {a} AI staff on",
  orgRunning1: "1 of them runs: the license leaves out {x}",
  orgLicenseGrace: "License ended on {d}: the company stops on {stop} unless it is renewed",
  orgLicenseEnded: "License ended on {d}: the company is stopped",
  orgLicenseInvalid: "The license cannot be used: the company does not start",
  orgBadAnswer: "The server’s answer could not be read. Try again in a moment.",
  orgBadApply: "The server’s answer could not be read, so it is not known whether the changes were made. The page is read again: check the departments, then apply again if needed.",
  orgInstaller: "Departments are switched on and off by your installer.",
};

const uz: typeof en = {
  orgTotal1: "1 ta bo‘lim · {a} ta AI xodim yoqilgan",
  orgRunning1: "ulardan 1 tasi ishlaydi: litsenziya {x} tasini qoldiradi",
  orgLicenseGrace: "Litsenziya {d} kuni tugagan: uzaytirilmasa, kompaniya {stop} kuni to‘xtaydi",
  orgLicenseEnded: "Litsenziya {d} kuni tugagan: kompaniya to‘xtagan",
  orgLicenseInvalid: "Litsenziyadan foydalanib bo‘lmaydi: kompaniya ishga tushmaydi",
  orgBadAnswer: "Server javobini o‘qib bo‘lmadi. Birozdan keyin qayta urinib ko‘ring.",
  orgBadApply: "Server javobini o‘qib bo‘lmadi, shuning uchun o‘zgarishlar qo‘llangani yoki qo‘llanmagani noma’lum. Sahifa qayta o‘qiladi: bo‘limlarni tekshirib, kerak bo‘lsa, yana qo‘llang.",
  orgInstaller: "Bo‘limlarni o‘rnatuvchingiz yoqadi va o‘chiradi.",
};

export type DeptTexts = typeof en;

export const moreTexts: Record<Lang, DeptTexts> = { en, uz };
