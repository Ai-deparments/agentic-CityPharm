/* The procurement pages' words, in the engine's two languages (uz, ru). */
export interface TmTexts {
  demo: string; demoNote: string; asOf: string; branches: string; suppliersN: string; failed: string; retry: string;
  more: string; less: string; none: string;
  runOut: string; orderFor: string; lost: string; lostSub: string; soon: string; soonSub: string; plan: string;
  orderToday: string; product: string; daysLeft: string; qty: string; sum: string; salesByDay: string; revenue: string;
  branchesTitle: string; branch: string; stockSum: string; revenue30: string; profit30: string; outOfStock: string; idleSum: string;
  orderTitle: string; budget: string; fit: string; clear: string; rule: (lead: string, safety: string, cover: string) => string;
  stock: string; daily: string; orderQty: string; price: string; lostIfNot: string; soonTitle: string; orderBy: string;
  abcTitle: string; abcList: string; items: string; all: string; cls: string; sold30: string;
  idleMoney: string; idleItems: string; deadTitle: string; deadList: string; category: string; supplier: string; arrived: string; days: string;
  weOwe: string; theyOwe: string; docs: string; suppliersTitle: string; bought: string; share: string; deliveries: string;
  lastDelivery: string; pay: string; date: string; doc: string; dearer: string; prevPrice: string; lastPrice: string; overpaid: string;
}

const uz: TmTexts = {
  demo: "Demo", demoNote: "Namuna maʼlumot. Haqiqiy raqamlar hisob tizimi ulangandan keyin chiqadi.",
  asOf: "Maʼlumot:", branches: "Filiallar", suppliersN: "Yetkazib beruvchilar",
  failed: "Taʼminot raqamlarini olib boʻlmadi.", retry: "Qayta urinish",
  more: "Hammasini koʻrsatish", less: "Qisqartirish", none: "Hozircha yoʻq.",
  runOut: "Tugayotgan tovarlar", orderFor: "buyurtma:", lost: "Yoʻqotilishi mumkin foyda", lostSub: "agar bugun buyurtma qilinmasa",
  soon: "Bir haftada tugaydi", soonSub: "hali vaqt bor, kuzatib boring", plan: "Bugungi reja",
  orderToday: "Bugun buyurtma qilish kerak", product: "Tovar", daysLeft: "Necha kunga yetadi", qty: "Soni", sum: "Summa",
  salesByDay: "Kunlik savdo (60 kun)", revenue: "Tushum",
  branchesTitle: "Filiallar (30 kun)", branch: "Filial", stockSum: "Qoldiq, soʻm", revenue30: "Tushum", profit30: "Foyda",
  outOfStock: "Tugagan", idleSum: "Harakatsiz",
  orderTitle: "Nima buyurtma qilish", budget: "Pul cheklovi, soʻm", fit: "Shu summaga sigʻdirish", clear: "Tozalash",
  rule: (lead, safety, cover) => `Hisob: yetkazish ${lead} kun + zaxira ${safety} kun; kelgandan keyin ${cover} kunga yetadigan miqdor.`,
  stock: "Qoldiq", daily: "Kuniga", orderQty: "Buyurtma", price: "Narx", lostIfNot: "Olinmasa yoʻqotish",
  soonTitle: "Yaqinda tugaydi", orderBy: "Qachongacha buyurtma",
  abcTitle: "Foydani kim keltiradi", abcList: "Tovarlar sinf boʻyicha", items: "ta", all: "Hammasi", cls: "Sinf", sold30: "Sotildi (30 kun)",
  idleMoney: "Harakatsiz tovardagi pul", idleItems: "Pozitsiyalar", deadTitle: "Harakatsiz tovar", deadList: "Roʻyxat",
  category: "Turkum", supplier: "Yetkazib beruvchi", arrived: "Kelgan", days: "Kun",
  weOwe: "Bizning qarzimiz", theyOwe: "Bizga qarz", docs: "hujjat", suppliersTitle: "Yetkazib beruvchilar (yil)",
  bought: "Xarid", share: "Ulush", deliveries: "Kirimlar", lastDelivery: "Oxirgi kirim", pay: "Toʻlov", date: "Sana", doc: "Hujjat",
  dearer: "Qimmatlashgan xaridlar", prevPrice: "Oldingi narx", lastPrice: "Oxirgi narx", overpaid: "Ortiqcha",
};

const ru: TmTexts = {
  demo: "Демо", demoNote: "Пример данных. Настоящие цифры появятся после подключения учётной системы.",
  asOf: "Данные на", branches: "Филиалы", suppliersN: "Поставщики",
  failed: "Не удалось получить цифры снабжения.", retry: "Повторить",
  more: "Показать все", less: "Свернуть", none: "Пока нет.",
  runOut: "Товар заканчивается", orderFor: "заказ на", lost: "Можно потерять прибыли", lostSub: "если не заказать сегодня",
  soon: "Закончится за неделю", soonSub: "время ещё есть, следите", plan: "План на сегодня",
  orderToday: "Заказать сегодня", product: "Товар", daysLeft: "На сколько дней хватит", qty: "Кол-во", sum: "Сумма",
  salesByDay: "Продажи по дням (60 дней)", revenue: "Выручка",
  branchesTitle: "Филиалы (30 дней)", branch: "Филиал", stockSum: "Остаток, сум", revenue30: "Выручка", profit30: "Прибыль",
  outOfStock: "Закончилось", idleSum: "Без движения",
  orderTitle: "Что заказать", budget: "Лимит денег, сум", fit: "Уложить в эту сумму", clear: "Сбросить",
  rule: (lead, safety, cover) => `Расчёт: доставка ${lead} дн. + запас ${safety} дн.; после прихода хватит на ${cover} дн.`,
  stock: "Остаток", daily: "В день", orderQty: "Заказ", price: "Цена", lostIfNot: "Потеря без заказа",
  soonTitle: "Скоро закончится", orderBy: "Заказать до",
  abcTitle: "Кто приносит прибыль", abcList: "Товары по классам", items: "шт.", all: "Все", cls: "Класс", sold30: "Продано (30 дн.)",
  idleMoney: "Деньги в товаре без движения", idleItems: "Позиций", deadTitle: "Товар без движения", deadList: "Список",
  category: "Категория", supplier: "Поставщик", arrived: "Пришёл", days: "Дней",
  weOwe: "Мы должны", theyOwe: "Должны нам", docs: "док.", suppliersTitle: "Поставщики (год)",
  bought: "Закуплено", share: "Доля", deliveries: "Приходов", lastDelivery: "Последний приход", pay: "Оплата", date: "Дата", doc: "Документ",
  dearer: "Подорожавшие закупки", prevPrice: "Прежняя цена", lastPrice: "Последняя цена", overpaid: "Переплата",
};

export const tmTexts: Record<"uz" | "ru", TmTexts> = { uz, ru };
