/* Words this view needs beyond the old page's (texts.ts): the singular forms it lacked — it said "1 people" and
   "Signed out of 1 devices". Named after the plural's key with a 1, as texts.ts does; Uzbek has no singular after a
   number, so its forms are the plural's text for one. */
import type { Lang } from "../../../lib/i18n";

const en = {
  peopleCount1: "1 person",
  signedOutN1: "Signed out of 1 device",
  deptHead: "Departments",
  deptOnly: "Only some departments",
  deptOnlyAbout: "Only the ticked departments' conversations, AI staff and pages; nothing that shows the whole company "
    + "and no managing, whatever their role. Unticked: every department.",
  deptNone: "Tick at least one department, or untick “Only some departments”.",
  deptBtn: "Departments",
  deptTitle: "Departments {name} sees",
  deptEvery: "All",
};

const uz: typeof en = {
  peopleCount1: "1 kishi",
  signedOutN1: "1 ta qurilmadan chiqarildi",
  deptHead: "Bo‘limlar",
  deptOnly: "Faqat ayrim bo‘limlar",
  deptOnlyAbout: "Faqat belgilangan bo‘limlarning suhbatlari, AI xodimlari va sahifalari; roli qanday bo‘lmasin, butun "
    + "kompaniyani ko‘rsatadigan narsa va boshqaruv yo‘q. Belgilanmasa: barcha bo‘limlar.",
  deptNone: "Kamida bitta bo‘limni belgilang yoki «Faqat ayrim bo‘limlar» belgisini olib tashlang.",
  deptBtn: "Bo‘limlar",
  deptTitle: "{name} ko‘radigan bo‘limlar",
  deptEvery: "Hammasi",
};

export const moreTexts: Record<Lang, typeof en> = { en, uz };
