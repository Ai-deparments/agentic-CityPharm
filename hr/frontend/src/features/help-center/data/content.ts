// Help Center copy (Uzbek). Structure follows frames 131–135; wording is natural Uzbek seed content rather than a word-for-word
// translation. Items beyond the visible part of a frame are plausible continuations.
import { Building2, CircleDollarSign, CircleHelp, Forward, MessageSquareText, Phone, Settings, Star, Users } from "lucide-react";
import { t } from "@/i18n";
import type { ArticleSection, FaqItem, HelpCategory, RelatedLink, ShortcutItem } from "./types";

const category = (id: string, icon: HelpCategory["icon"], to: string): HelpCategory => ({
  id,
  // Keys are `help-center.category.<id>.title|description`; the cast keeps the id list the single source of truth.
  title: t(`help-center.category.${id}.title` as "help-center.category.faq.title"),
  description: t(`help-center.category.${id}.description` as "help-center.category.faq.description"),
  icon,
  to,
});

export const HELP_CATEGORIES: readonly HelpCategory[] = [
  category("get-started", Users, "/help/faq"),
  category("faq", CircleHelp, "/help/faq"),
  category("employee-profile", Building2, "/employees"),
  category("checklists", Star, "/checklist"),
  category("keyboard-shortcuts", Forward, "/help/keyboard-shortcuts"),
  category("contact-support", Phone, "/help/contact-support"),
  category("pricing-plan", CircleDollarSign, "/settings/subscription"),
  category("company-news", MessageSquareText, "/news"),
  category("integrations", Settings, "/settings/integrations"),
];

export const FAQ_SEED: readonly FaqItem[] = [
  {
    id: "faq-1",
    question: "HR boshqaruv platformasi nima?",
    answer:
      "HR boshqaruv platformasi — bu kadrlar boʻlimining kundalik ishlarini avtomatlashtiruvchi dasturiy yechim: ish haqini hisoblash, xodimlar maʼlumotlarini yuritish, taʼtil va davomatni nazorat qilish hamda samaradorlikni baholash bir joyda olib boriladi.",
    updatedAt: "2023-10-02",
    likes: 30,
    liked: false,
  },
  {
    id: "faq-2",
    question: "HR platformasidan foydalanishning afzalliklari qanday?",
    answer:
      "Platforma vaqtni tejaydi, xatolarni kamaytiradi va HR jarayonlarining samaradorligini oshiradi. Shuningdek, xodimlar va HR oʻrtasidagi aloqani yaxshilaydi, qonunchilik talablariga rioya qilishni osonlashtiradi va HR koʻrsatkichlari boʻyicha tahlil beradi.",
    updatedAt: "2023-10-02",
    likes: 44,
    liked: false,
  },
  {
    id: "faq-3",
    question: "Tashkilotim uchun mos HR platformasini qanday tanlayman?",
    answer:
      "Platforma tanlashda tashkilotingizning ehtiyojlari, byudjeti va maqsadlaridan kelib chiqing. Turli yechimlarni imkoniyatlari, qulayligi, texnik yordami, xavfsizligi va boshqa tizimlar bilan integratsiyasi boʻyicha solishtiring.",
    updatedAt: "2023-10-02",
    likes: 52,
    liked: false,
  },
  {
    id: "faq-4",
    question: "HR platformasini joriy qilish qanday kechadi?",
    answer:
      "Joriy qilish odatda tizimni sozlash, parametrlarni belgilash, maʼlumotlarni koʻchirish va xodimlarni oʻqitishdan iborat. Oʻtish silliq kechishi uchun platforma yetkazib beruvchisi ishga kiritish boʻyicha yordam va hujjatlar taqdim etadi.",
    updatedAt: "2023-10-02",
    likes: 27,
    liked: false,
  },
  {
    id: "faq-5",
    question: "Xodimlarni {app}ʼga qanday taklif qilaman?",
    answer:
      "Xodimlar → Xodimlarni boshqarish boʻlimini oching va «Yangi qoʻshish» orqali profil yarating. Hisob holati «Taklif kerak» boʻlgan xodimlarga hisobni faollashtirish va parol oʻrnatish uchun bir martalik havolali xat yuboriladi.",
    updatedAt: "2023-10-16",
    likes: 18,
    liked: false,
  },
  {
    id: "faq-6",
    question: "Ish haqi va hisobotlarni eksport qilish mumkinmi?",
    answer:
      "Ha. Har bir hisobot sahifasida «Maʼlumotlarni yuklab olish» tugmasi bor — u filtrlangan jadvalni CSV fayl sifatida yuklaydi. Ish haqi roʻyxatida esa tanlangan toʻlov davri uchun «Yuklab olish» tugmasi mavjud.",
    updatedAt: "2023-10-16",
    likes: 21,
    liked: false,
  },
  {
    id: "faq-7",
    question: "Taʼtil soʻrovlarini kim tasdiqlaydi?",
    answer:
      "Soʻrovlar xodimning bevosita rahbariga yuboriladi. HR administratorlari Taʼtil → Jamoa taʼtillari boʻlimidan istalgan soʻrovni tasdiqlashi yoki rad etishi mumkin; har bir taʼtil turi boʻyicha siyosat Taʼtil → Sozlamalar boʻlimida belgilanadi.",
    updatedAt: "2023-10-23",
    likes: 15,
    liked: false,
  },
  {
    id: "faq-8",
    question: "Maʼlumotlarim xavfsizmi?",
    answer:
      "Barcha maʼlumotlar uzatishda ham, saqlashda ham shifrlanadi, kirish rollar boʻyicha cheklanadi va har bir oʻzgarish audit jurnaliga yoziladi. Toʻliq maʼlumot uchun Yordam markazidagi Maxfiylik siyosatini oʻqing.",
    updatedAt: "2023-10-30",
    likes: 39,
    liked: false,
  },
];

const combo = (...keys: string[]) => keys;

/** 21 shortcuts, as the reference copy promises; the first eight follow frame 134. */
export const SHORTCUTS: readonly ShortcutItem[] = [
  { id: "s-1", windows: combo("Alt", "/"), mac: combo("Option", "/"), action: "Umumiy qidiruv — xodimni topish" },
  { id: "s-2", windows: combo("Alt", "Shift", "0"), mac: combo("Option", "Shift", "0"), action: "Boshqaruv panelini ochish" },
  { id: "s-3", windows: combo("Alt", "Shift", "W"), mac: combo("Option", "Shift", "W"), action: "Yangiliklarni ochish" },
  { id: "s-4", windows: combo("Alt", "Shift", "E"), mac: combo("Option", "Shift", "E"), action: "Xodimlarni ochish" },
  { id: "s-5", windows: combo("Alt", "Shift", "L"), mac: combo("Option", "Shift", "L"), action: "Nazorat roʻyxatlarini ochish" },
  { id: "s-6", windows: combo("Alt", "Shift", "T"), mac: combo("Option", "Shift", "T"), action: "Taʼtil soʻrovlarini ochish" },
  { id: "s-7", windows: combo("Alt", "Shift", "C"), mac: combo("Option", "Shift", "C"), action: "Davomatni ochish" },
  { id: "s-8", windows: combo("Alt", "Shift", "P"), mac: combo("Option", "Shift", "P"), action: "Ish haqini ochish" },
  { id: "s-9", windows: combo("Alt", "Shift", "R"), mac: combo("Option", "Shift", "R"), action: "Ishga qabulni ochish" },
  { id: "s-10", windows: combo("Alt", "Shift", "D"), mac: combo("Option", "Shift", "D"), action: "Hujjatlarni ochish" },
  { id: "s-11", windows: combo("Alt", "Shift", "O"), mac: combo("Option", "Shift", "O"), action: "Hisobotlarni ochish" },
  { id: "s-12", windows: combo("Alt", "Shift", "S"), mac: combo("Option", "Shift", "S"), action: "Sozlamalarni ochish" },
  { id: "s-13", windows: combo("Alt", "Shift", "H"), mac: combo("Option", "Shift", "H"), action: "Yordam markazini ochish" },
  { id: "s-14", windows: combo("Alt", "Shift", "N"), mac: combo("Option", "Shift", "N"), action: "Bildirishnomalarni ochish" },
  { id: "s-15", windows: combo("Alt", "Shift", "M"), mac: combo("Option", "Shift", "M"), action: "Xabarlarni ochish" },
  { id: "s-16", windows: combo("Alt", "Shift", "A"), mac: combo("Option", "Shift", "A"), action: "Yangi xodim qoʻshish" },
  { id: "s-17", windows: combo("Alt", "Shift", "Q"), mac: combo("Option", "Shift", "Q"), action: "Taʼtil soʻrash" },
  { id: "s-18", windows: combo("Alt", "Shift", "I"), mac: combo("Option", "Shift", "I"), action: "Kelish / ketishni belgilash" },
  { id: "s-19", windows: combo("Alt", "["), mac: combo("Option", "["), action: "Yon panelni yigʻish yoki yoyish" },
  { id: "s-20", windows: combo("Alt", "Shift", "K"), mac: combo("Option", "Shift", "K"), action: "Yorugʻ / qorongʻi mavzuni almashtirish" },
  { id: "s-21", windows: combo("Esc"), mac: combo("Esc"), action: "Ochiq panel, oyna yoki menyuni yopish" },
];

export const SHORTCUT_NOTES: readonly string[] = [
  "Matn maydoni, qidiruv yoki muharrirda yozayotganingizda tezkor tugmalar vaqtincha ishlamaydi.",
  "MacOSʼda Windows ustunidagi Alt oʻrniga Option bosiladi; kombinatsiyaning qolgan qismi bir xil.",
  "Xuddi shu tugmalarni band qilgan brauzer kengaytmalari {app} tugmalaridan ustun turadi.",
];

/** Frame 133 shows the first five sections; the last three complete the "quyida ko'rsatilgan aloqa ma'lumotlari" reference. */
export const PRIVACY_SECTIONS: readonly ArticleSection[] = [
  {
    id: "introduction",
    heading: "Kirish",
    body: "{app} shaxsiy maʼlumotlaringiz maxfiyligini himoya qilish majburiyatini oladi. Ushbu Maxfiylik siyosati {app} platformasidan foydalanish jarayonida shaxsiy maʼlumotlaringizni qanday toʻplashimiz, ishlatishimiz va oshkor qilishimizni tushuntiradi. {app}ʼdan foydalanish orqali siz shaxsiy maʼlumotlaringizning ushbu siyosatga muvofiq toʻplanishi, ishlatilishi va oshkor qilinishiga rozilik bildirasiz.",
  },
  {
    id: "collection",
    heading: "Shaxsiy maʼlumotlarni toʻplash va ishlatish",
    body: "{app}ʼdan foydalanganingizda biz ismingiz, aloqa maʼlumotlaringiz, mehnat faoliyatingiz tarixi va boshqa HR bilan bogʻliq maʼlumotlarni toʻplaymiz. Bu maʼlumotlar HR xizmatlarini — ish haqini hisoblash, xodimlar maʼlumotlarini yuritish, taʼtil va davomatni boshqarish hamda samaradorlikni baholashni — taqdim etish uchun ishlatiladi.",
  },
  {
    id: "disclosure",
    heading: "Shaxsiy maʼlumotlarni oshkor qilish",
    body: "Biz shaxsiy maʼlumotlaringizni HR xizmatlarini koʻrsatishda yordam beradigan uchinchi tomon xizmat koʻrsatuvchilarga — masalan, ish haqi operatorlari, imtiyoz provayderlari va baholash tizimlari yetkazib beruvchilariga — taqdim etishimiz mumkin. Shuningdek, qonuniy talablarni, jumladan sud qarorlari yoki vakolatli organlar soʻrovlarini bajarish uchun maʼlumotlar oshkor qilinishi mumkin.",
  },
  {
    id: "security",
    heading: "Xavfsizlik",
    body: "Shaxsiy maʼlumotlaringizni ruxsatsiz kirish, ishlatish yoki oshkor qilishdan himoya qilish uchun oqilona choralar koʻramiz. Bunda shifrlash va tarmoq himoyasi kabi turli xavfsizlik vositalaridan foydalanamiz. Shu bilan birga, Internet orqali uzatiladigan hech qanday maʼlumot 100% xavfsiz deb kafolatlanmaydi, shuning uchun bizga yuboradigan maʼlumotlaringiz xavfsizligini toʻliq kafolatlay olmaymiz.",
  },
  {
    id: "access",
    heading: "Shaxsiy maʼlumotlarga kirish va ularni tuzatish",
    body: "Siz bizda saqlanayotgan shaxsiy maʼlumotlaringizni koʻrish va tuzatish huquqiga egasiz. Buning uchun {app}ʼdagi hisobingizga kiring yoki quyida koʻrsatilgan aloqa maʼlumotlari orqali biz bilan bogʻlaning.",
  },
  {
    id: "retention",
    heading: "Maʼlumotlarni saqlash muddati",
    body: "Shaxsiy maʼlumotlaringizni faqat xizmatlarimizni koʻrsatish hamda qonuniy va shartnomaviy majburiyatlarimizni bajarish uchun zarur boʻlgan muddatda saqlaymiz. Ish haqi va soliq hujjatlari qonunda belgilangan muddat davomida saqlanadi, soʻng xavfsiz tarzda oʻchiriladi.",
  },
  {
    id: "changes",
    heading: "Maxfiylik siyosatidagi oʻzgarishlar",
    body: "Ushbu Maxfiylik siyosati vaqti-vaqti bilan yangilanishi mumkin. Muhim oʻzgarishlar boʻlganda sizni {app} ichida xabardor qilamiz va sahifa yuqorisidagi sanani yangilaymiz. Oʻzgarishdan keyin {app}ʼdan foydalanishni davom ettirish yangilangan siyosatni qabul qilganingizni bildiradi.",
  },
  {
    id: "contact",
    heading: "Biz bilan bogʻlanish",
    body: "Ushbu Maxfiylik siyosati yoki shaxsiy maʼlumotlaringiz qanday ishlanishi haqida savollaringiz boʻlsa, maʼlumotlarni himoya qilish boʻyicha masʼul xodimimizga Yordam markazidagi Yordam xizmati sahifasi orqali yozing.",
  },
];


export const SUPPORT_RELATED: readonly RelatedLink[] = [
  { label: t("help-center.related.setupGuide"), to: "/help/faq" },
  { label: t("help-center.related.companyDomain"), to: "/settings/company" },
  { label: t("help-center.related.activateAccount"), to: "/settings/password" },
  { label: t("help-center.related.about"), to: "/help/privacy-policy" },
];
