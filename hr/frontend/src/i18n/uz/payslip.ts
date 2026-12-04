// OWNER: module agent (Agent 10). Uzbek messages for the payslip area. Keys: `payslip.<area>.<item>`. Do not redefine `common.*` keys.
export const payslip = {
  // /payslip — "My payslips" page
  "payslip.list.title": "Ish haqi varaqalari",
  "payslip.list.subtitle": "{name} uchun ish haqi varaqalari va toʻlovlar tarixi",
  "payslip.list.yourAccount": "hisobingiz",
  "payslip.list.yearAria": "Yil",
  "payslip.list.cardTitle": "Ish haqi varaqalari",
  "payslip.list.cardDescription": "Hisoblanganlar, ushlanmalar va qoʻlga tegadigan summani koʻrish uchun oyni tanlang",
  "payslip.list.tableAria": "Mening ish haqi varaqalarim",
  "payslip.list.entity": "varaqa",
  "payslip.list.emptyTitle": "Hozircha varaqalar yoʻq",
  "payslip.list.emptyDescription": "{year} yil uchun ish haqi varaqalari yoʻq.",
  "payslip.list.viewAria": "{period} varaqasini koʻrish",
  "payslip.list.downloadAria": "{period} varaqasini yuklab olish",

  // Stat tiles
  "payslip.stats.latestNet": "Soʻnggi toʻlov",
  "payslip.stats.paidOn": "{date} da toʻlangan",
  "payslip.stats.yearNet": "{year} yil jami",
  "payslip.stats.yearNetInfo": "Tanlangan yildagi barcha toʻlangan varaqalar yigʻindisi",
  "payslip.stats.count": "Varaqalar",
  "payslip.stats.countInfo": "{paid} ta toʻlangan · {processing} ta jarayonda",

  // Table columns
  "payslip.column.period": "Davr",
  "payslip.column.payDate": "Toʻlov sanasi",
  "payslip.column.gross": "Hisoblangan",
  "payslip.column.deductions": "Ushlanmalar",
  "payslip.column.net": "Qoʻlga tegadigan",

  // Status enum
  "payslip.status.PAID": "Toʻlangan",
  "payslip.status.PROCESSING": "Jarayonda",

  // Detail drawer
  "payslip.drawer.title": "Ish haqi varaqasi — {period}",
  "payslip.drawer.titleEmpty": "Ish haqi varaqasi",
  "payslip.drawer.payDate": "Toʻlov sanasi",
  "payslip.drawer.workedDays": "Ishlangan kunlar",
  "payslip.drawer.workedDaysValue": "{days} kun",
  "payslip.drawer.overtime": "Qoʻshimcha ish",
  "payslip.drawer.paidTo": "Toʻlangan hisob",
  "payslip.drawer.earnings": "Hisoblanganlar",
  "payslip.drawer.grossPay": "Jami hisoblangan",
  "payslip.drawer.deductions": "Ushlanmalar",
  "payslip.drawer.totalDeductions": "Jami ushlanmalar",
  "payslip.drawer.netPay": "Qoʻlga tegadigan",
  "payslip.drawer.toast.downloaded": "{period} uchun varaqa yuklab olindi",
  "payslip.drawer.toast.downloadFailed": "Varaqani yuklab boʻlmadi. Qayta urinib koʻring.",

  // Durations
  "payslip.time.hoursMinutes": "{hours} soat {minutes} daq",

  // Plain-text file rendered for the demo download
  "payslip.file.title": "ISH HAQI VARAQASI",
  "payslip.file.payDate": "Toʻlov sanasi",
  "payslip.file.earnings": "HISOBLANGANLAR",
  "payslip.file.grossPay": "Jami hisoblangan",
  "payslip.file.deductions": "USHLANMALAR",
  "payslip.file.totalDeductions": "Jami ushlanmalar",
  "payslip.file.netPay": "QOʻLGA TEGADIGAN",
} as const satisfies Record<string, string>;
