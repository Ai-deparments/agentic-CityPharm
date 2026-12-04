// OWNER: module agent (Agent 04). Uzbek messages for the onboarding wizard. Keys: `onboarding.<area>.<item>`. Do not redefine `common.*` keys.
export const onboarding = {
  // Layout
  "onboarding.layout.progress": "{total} qadamdan {step}-si",
  "onboarding.layout.chat": "Yordam xizmati bilan suhbat",
  "onboarding.layout.chatToast": "Jonli chat ish maydoningiz tayyor boʻlgach ochiladi. Hozircha Yordam markazidagi «Yordam xizmati» sahifasi orqali yozing.",
  "onboarding.layout.goBack": "Orqaga",

  // Step copy (left column)
  "onboarding.step1.heading": "Kompaniya haqida maʼlumot kerak",
  "onboarding.step2.heading": "Endi jamoangiz uchun ish maydoni yaratamiz.",
  "onboarding.step3.heading": "Kompaniyada qanday lavozimdasiz?",
  "onboarding.step4.heading": "{app}ʼni nima uchun ishlatasiz?",
  "onboarding.step.helper": "Bu maʼlumotlar kompaniyangiz hajmiga mos yechimlarni taklif qilishimiz uchun kerak",

  // Step 1 — company
  "onboarding.company.title": "Kompaniyangiz nomini kiriting",
  "onboarding.company.name": "Kompaniya nomi",
  "onboarding.company.namePlaceholder": "Kompaniyangiz nomi",
  "onboarding.company.domain": "Kompaniya domeni",
  "onboarding.company.domainPlaceholder": "kompaniyangiz",
  "onboarding.company.domainSuffix": "Domen qoʻshimchasi {suffix}",
  "onboarding.company.domainHint": "Siz uchun {app}ʼga kirish uchun noyob kompaniya manzili yaratamiz",
  "onboarding.company.sizeTitle": "Kompaniyangiz hajmi qanday?",
  "onboarding.company.sizeLabel": "Kompaniya hajmi",

  // Step 2 — industry
  "onboarding.industry.domain": "Domen nomi",
  "onboarding.industry.domainAria": "Ish maydoningiz domeni",
  "onboarding.industry.hide": "Domenni yashirish",
  "onboarding.industry.show": "Domenni koʻrsatish",
  "onboarding.industry.title": "Qaysi sohada faoliyat yuritasiz?",
  "onboarding.industry.label": "Soha",
  "onboarding.industry.Crypto": "Kripto",
  "onboarding.industry.E-Commerce": "Elektron tijorat",
  "onboarding.industry.Fintech": "Fintech",
  "onboarding.industry.Health Tech": "Tibbiyot texnologiyalari",
  "onboarding.industry.Software Outsourcing": "Dasturiy autsorsing",

  // Step 3 — role
  "onboarding.role.domainCaption": "Sizning domeningiz",
  "onboarding.role.title": "Lavozimingizni tanlang",
  "onboarding.role.label": "Sizning lavozimingiz",
  "onboarding.role.CEO/Owner/Founder": "Direktor / Egasi / Asoschi",
  "onboarding.role.HR Manager": "HR menejer",
  "onboarding.role.HR Staff": "HR xodimi",
  "onboarding.role.IT/Tech Manager": "IT menejer",
  "onboarding.role.IT/Tech Staff": "IT xodimi",
  "onboarding.role.Other": "Boshqa",
  "onboarding.role.custom": "Rolingizni kiriting",
  "onboarding.role.customPlaceholder": "masalan, Bosh dizayner",

  // Step 4 — use case
  "onboarding.useCase.title": "Ehtiyojingizga mosini tanlang",
  "onboarding.useCase.label": "Asosiy maqsad",
  "onboarding.useCase.onboarding.title": "Yangi xodimlarni ishga kiritish",
  "onboarding.useCase.onboarding.description": "Koʻplab yangi xodimlarni izchil va tizimli tarzda ishga kiritmoqchiman.",
  "onboarding.useCase.time-tracking.title": "Onlayn vaqt hisobi",
  "onboarding.useCase.time-tracking.description": "Davomat va taʼtillarni istalgan joydan onlayn kuzatib, tasdiqlamoqchiman.",
  "onboarding.useCase.performance.title": "Samaradorlikni boshqarish",
  "onboarding.useCase.performance.description": "Xodimlar samaradorligini doimiy va xolis tarzda boshqarib bormoqchiman.",
  "onboarding.useCase.engagement.title": "Xodimlar jalb etilganligi",
  "onboarding.useCase.engagement.description": "Xodimlarim baxtli, faol, jalb etilgan va gʻayratli boʻlishini istayman.",
  "onboarding.useCase.recruitment.title": "Ishga qabul qilish",
  "onboarding.useCase.recruitment.description": "Biznes natijalari va ish beruvchi brendini kuchaytirish uchun eng yaxshi mutaxassislarni yollamoqchiman.",

  // Validation (wizard-schema.ts)
  "onboarding.validation.companyName": "Kompaniya nomini kiriting",
  "onboarding.validation.domain": "Domen nomini kiriting",
  "onboarding.validation.domainFormat": "Faqat kichik lotin harflari, raqamlar va defis ishlating",
  "onboarding.validation.size": "Kompaniyangiz hajmini tanlang",
  "onboarding.validation.industry": "Sohangizni tanlang",
  "onboarding.validation.role": "Lavozimingizni tanlang",
  "onboarding.validation.useCase": "{app}ʼdan asosan nima uchun foydalanishingizni tanlang",
  "onboarding.validation.customRole": "Lavozimingizni yozing",

  // Finish
  "onboarding.toast.ready": "{company} ish maydoni tayyor. {app}ʼga xush kelibsiz!",
  "onboarding.toast.failed": "Ish maydonini yaratib boʻlmadi. Qayta urinib koʻring.",
} as const satisfies Record<string, string>;
