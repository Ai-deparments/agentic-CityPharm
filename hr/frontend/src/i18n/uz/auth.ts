// OWNER: module agent (Agent 04). Uzbek messages for the auth area. Keys: `auth.<area>.<item>`. Do not redefine `common.*` keys.
export const auth = {
  // Shared marketing panel (login navy block + signup green panel)
  "auth.panel.headline": "Jamoangizni bugun kuchaytiring.",
  "auth.panel.tagline": "HR jarayonlaringizni oson va tez yuritishga yordam beramiz",

  // Footer
  "auth.footer.copyright": "© {year} {owner}. Barcha huquqlar himoyalangan.",
  "auth.footer.terms": "Foydalanish shartlari",
  "auth.footer.privacy": "Maxfiylik siyosati",

  "auth.label.password": "Parol",

  // Login
  "auth.login.title": "Avval hisobingizga kiring",
  "auth.login.emailPlaceholder": "Roʻyxatdan oʻtgan elektron pochtangiz",
  "auth.login.passwordPlaceholder": "Hisobingiz paroli",
  "auth.login.remember": "Meni eslab qol",
  "auth.login.forgot": "Parolni unutdingizmi?",
  "auth.login.submit": "Kirish",
  "auth.login.orWith": "yoki quyidagi orqali kiring",
  "auth.login.newHere": "Yangimisiz?",
  "auth.login.createAccount": "Roʻyxatdan oʻtish",
  "auth.login.welcome": "Xush kelibsiz, {name}!",
  "auth.login.failed": "Kirib boʻlmadi. Qayta urinib koʻring.",

  // Social
  "auth.social.signedIn": "{provider} orqali kirildi",
  "auth.social.unavailable": "{provider} orqali kirish hozircha mavjud emas",

  // Signup
  "auth.signup.title": "Xodimlarni boshqarishni bugunoq osonlashtiring!",
  "auth.signup.subtitle": "Bugunoq bepul boshlang!",
  "auth.signup.name": "Ism",
  "auth.signup.namePlaceholder": "Toʻliq ismingiz",
  "auth.signup.workEmail": "Ish elektron pochtasi",
  "auth.signup.emailPlaceholder": "example@company.com",
  "auth.signup.passwordPlaceholder": "Hisobingiz uchun parol",
  "auth.signup.submit": "Hisob yaratish",
  "auth.signup.orWith": "yoki quyidagi orqali roʻyxatdan oʻting",
  "auth.signup.haveAccount": "Hisobingiz bormi?",
  "auth.signup.loginHere": "Kirish",
  "auth.signup.created": "Hisob yaratildi! Endi ish maydonini sozlaymiz.",
  "auth.signup.failed": "Hisob yaratib boʻlmadi. Qayta urinib koʻring.",
  "auth.signup.validation.name": "Toʻliq ismingizni kiriting",
  "auth.signup.validation.email": "Ish elektron pochtasi notoʻgʻri",

  // Forgot password
  "auth.forgot.title": "Parolni tiklash",
  "auth.forgot.description": "Elektron pochtangizni kiriting — parolni tiklash boʻyicha koʻrsatmalarni yuboramiz.",
  "auth.forgot.email": "Roʻyxatdan oʻtgan elektron pochta",
  "auth.forgot.emailPlaceholder": "Roʻyxatdan oʻtgan elektron pochtangiz",
  "auth.forgot.submit": "Parolni tiklash",
  "auth.forgot.backToLogin": "Kirishga qaytish",
  "auth.forgot.sent": "Tasdiqlash kodi {email} manziliga yuborildi",
  "auth.forgot.failed": "Koʻrsatmalarni yuborib boʻlmadi. Qayta urinib koʻring.",

  // OTP
  "auth.otp.title": "Kodni tasdiqlash",
  "auth.otp.description": "manziliga yuborilgan {length} xonali kodni kiriting.",
  "auth.otp.wrongEmail": "Notoʻgʻri email?",
  "auth.otp.resend": "Qayta yuborish",
  "auth.otp.resent": "Kod qayta yuborildi",
  "auth.otp.submit": "Tasdiqlash",
  "auth.otp.verified": "Kod tasdiqlandi",
  "auth.otp.groupLabel": "Bir martalik kod",
  "auth.otp.digitLabel": "{length} tadan {index}-raqam",

  // Update password
  "auth.updatePassword.title": "Parolni yangilash",
  "auth.updatePassword.description": "Kamida 8 ta belgidan iborat, harf va raqamlar aralash yangi parol oʻrnating",
  "auth.updatePassword.newPassword": "Yangi parol",
  "auth.updatePassword.newPasswordPlaceholder": "Yangi parolingiz",
  "auth.updatePassword.confirm": "Yangi parolni tasdiqlang",
  "auth.updatePassword.confirmPlaceholder": "Yangi parolni qayta kiriting",
  "auth.updatePassword.submit": "Tasdiqlash",
  "auth.updatePassword.updated": "Parol yangilandi",
  "auth.updatePassword.failed": "Parolni yangilab boʻlmadi. Qayta urinib koʻring.",
  "auth.updatePassword.validation.required": "Yangi parolni kiriting",
  "auth.updatePassword.validation.rules": "Parol hali barcha talablarga javob bermaydi",
  "auth.updatePassword.validation.confirmRequired": "Yangi parolni qayta kiriting",
  "auth.updatePassword.rulesLabel": "Parol talablari",
  "auth.updatePassword.ruleMet": "bajarildi",
  "auth.updatePassword.ruleNotMet": "bajarilmadi",

  // Password rules (data/accounts.ts, 2 × 2 grid)
  "auth.passwordRule.length": "8 ta belgi",
  "auth.passwordRule.number": "Raqam (0-9)",
  "auth.passwordRule.upper": "Bosh harf (A-Z)",
  "auth.passwordRule.lower": "Kichik harf (a-z)",

  // Success
  "auth.success.title": "Parolingiz muvaffaqiyatli oʻzgartirildi",
  "auth.success.description": "{app} hisobingiz parolini doim yodda tuting!",
  "auth.success.backToLogin": "Kirishga qaytish",

  // API errors (api/auth.ts)
  "auth.error.notRegistered": "Bu elektron pochta roʻyxatdan oʻtmagan, tekshirib koʻring",
  "auth.error.wrongPassword": "Parol notoʻgʻri, qayta urinib koʻring",
  "auth.error.duplicateEmail": "Bu elektron pochta bilan hisob allaqachon mavjud, kirishni tanlang",
  "auth.error.otp": "Sizga yuborilgan {length} xonali kodni kiriting",

  // Dashboard mock-up on the signup panel (decorative)
  "auth.mockup.dashboard": "Boshqaruv paneli",
  "auth.mockup.nav.employees": "Xodimlar",
  "auth.mockup.nav.checklist": "Nazorat roʻyxati",
  "auth.mockup.nav.timeOff": "Taʼtil",
  "auth.mockup.nav.attendance": "Davomat",
  "auth.mockup.nav.payroll": "Ish haqi",
  "auth.mockup.nav.performance": "Samaradorlik",
  "auth.mockup.nav.recruitment": "Ishga qabul",
  "auth.mockup.helpCenter": "Yordam markazi",
  "auth.mockup.settings": "Sozlamalar",
  "auth.mockup.search": "Qidirish…",
  "auth.mockup.documents": "Hujjatlar",
  "auth.mockup.news": "Yangiliklar",
  "auth.mockup.payslip": "Ish haqi varaqasi",
  "auth.mockup.greeting": "Salom, Dilnoza",
  "auth.mockup.greetingHint": "Bugungi kungacha boʻlgan HR hisobotingiz",
  "auth.mockup.stat.total": "Jami xodimlar",
  "auth.mockup.stat.applicants": "Nomzodlar",
  "auth.mockup.stat.new": "Yangi xodimlar",
  "auth.mockup.stat.resigned": "Ishdan ketganlar",
  "auth.mockup.teamPerformance": "Jamoa samaradorligi",
  "auth.mockup.projectTeam": "Loyiha jamoasi",
  "auth.mockup.productTeam": "Mahsulot jamoasi",
  "auth.mockup.searchEmployee": "Xodim qidirish",
} as const satisfies Record<string, string>;
