// Russian messages for payslip; a key missing here falls back to Uzbek.
export const payslip = {
  // /payslip — "My payslips" page
  "payslip.list.title": "Расчётные листы",
  "payslip.list.subtitle": "Расчётные листы и история выплат: {name}",
  "payslip.list.yourAccount": "ваш аккаунт",
  "payslip.list.yearAria": "Год",
  "payslip.list.cardTitle": "Расчётные листы",
  "payslip.list.cardDescription": "Выберите месяц, чтобы увидеть начисления, удержания и сумму на руки",
  "payslip.list.tableAria": "Мои расчётные листы",
  "payslip.list.entity": "лист",
  "payslip.list.emptyTitle": "Листов пока нет",
  "payslip.list.emptyDescription": "За {year} год расчётных листов нет.",
  "payslip.list.viewAria": "Открыть расчётный лист за {period}",
  "payslip.list.downloadAria": "Скачать расчётный лист за {period}",

  // Stat tiles
  "payslip.stats.latestNet": "Последняя выплата",
  "payslip.stats.paidOn": "Выплачено {date}",
  "payslip.stats.yearNet": "Всего за {year} год",
  "payslip.stats.yearNetInfo": "Сумма всех выплаченных листов за выбранный год",
  "payslip.stats.count": "Листы",
  "payslip.stats.countInfo": "Выплачено: {paid} · в обработке: {processing}",

  // Table columns
  "payslip.column.period": "Период",
  "payslip.column.payDate": "Дата выплаты",
  "payslip.column.gross": "Начислено",
  "payslip.column.deductions": "Удержания",
  "payslip.column.net": "На руки",

  // Status enum
  "payslip.status.PAID": "Выплачено",
  "payslip.status.PROCESSING": "В обработке",

  // Detail drawer
  "payslip.drawer.title": "Расчётный лист — {period}",
  "payslip.drawer.titleEmpty": "Расчётный лист",
  "payslip.drawer.payDate": "Дата выплаты",
  "payslip.drawer.workedDays": "Отработано дней",
  "payslip.drawer.workedDaysValue": "{days} дн.",
  "payslip.drawer.overtime": "Сверхурочные",
  "payslip.drawer.paidTo": "Счёт выплаты",
  "payslip.drawer.earnings": "Начисления",
  "payslip.drawer.grossPay": "Всего начислено",
  "payslip.drawer.deductions": "Удержания",
  "payslip.drawer.totalDeductions": "Всего удержано",
  "payslip.drawer.netPay": "На руки",
  "payslip.drawer.toast.downloaded": "Лист за {period} скачан",
  "payslip.drawer.toast.downloadFailed": "Не удалось скачать лист. Попробуйте ещё раз.",

  // Durations
  "payslip.time.hoursMinutes": "{hours} ч {minutes} мин",

  // Plain-text file rendered for the demo download
  "payslip.file.title": "РАСЧЁТНЫЙ ЛИСТ",
  "payslip.file.payDate": "Дата выплаты",
  "payslip.file.earnings": "НАЧИСЛЕНИЯ",
  "payslip.file.grossPay": "Всего начислено",
  "payslip.file.deductions": "УДЕРЖАНИЯ",
  "payslip.file.totalDeductions": "Всего удержано",
  "payslip.file.netPay": "НА РУКИ",
} as const satisfies Record<string, string>;
