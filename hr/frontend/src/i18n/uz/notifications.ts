// OWNER: Agent 14. Uzbek messages for the notifications area. Keys: `notifications.<area>.<item>`. Do not redefine `common.*` keys.
export const notifications = {
  // Top-bar popover (frame 126)
  "notifications.popover.title": "Bildirishnomalar",
  "notifications.popover.options": "Bildirishnoma amallari",
  "notifications.popover.loadError": "Bildirishnomalarni yuklab boʻlmadi.",
  "notifications.popover.empty": "Yangi bildirishnoma yoʻq.",
  "notifications.popover.showAll": "Barcha bildirishnomalar",
  // Shared actions / toasts
  "notifications.action.markAllRead": "Barchasini oʻqilgan deb belgilash",
  "notifications.action.settings": "Bildirishnoma sozlamalari",
  "notifications.toast.markedRead": "{count} ta bildirishnoma oʻqilgan deb belgilandi",
  "notifications.toast.allRead": "Barcha bildirishnomalar allaqachon oʻqilgan",
  "notifications.toast.markError": "Bildirishnomalarni belgilab boʻlmadi",
  "notifications.toast.updateError": "Bildirishnomani yangilab boʻlmadi",
  // List page (frame 128)
  "notifications.page.title": "Bildirishnomalar",
  "notifications.page.subtitle": "Barcha bildirishnomalaringiz",
  "notifications.page.searchPlaceholder": "Nimani qidiryapsiz?",
  "notifications.page.searchAria": "Bildirishnomalarni qidirish",
  "notifications.page.loading": "Bildirishnomalar yuklanmoqda",
  "notifications.page.loadError": "Bildirishnomalarni yuklab boʻlmadi",
  "notifications.page.noMatchTitle": "Qidiruvga mos bildirishnoma topilmadi",
  "notifications.page.noMatchHint": "Boshqa soʻz bilan qidirib koʻring.",
  "notifications.page.clearSearch": "Qidiruvni tozalash",
  "notifications.page.emptyTitle": "Hammasi oʻqilgan",
  "notifications.page.emptyHint": "Yangi bildirishnomalar shu yerda koʻrinadi.",
  // Item
  "notifications.item.unread": "{title} (oʻqilmagan)",
  "notifications.time.now": "Hozir",
  "notifications.time.minutesAgo": "{n} daqiqa oldin",
  "notifications.time.hoursAgo": "{n} soat oldin",
  "notifications.time.yesterday": "Kecha",
  // Settings page (frame 127)
  "notifications.settings.title": "Bildirishnoma sozlamalari",
  "notifications.settings.subtitle": "Bildirishnomalaringizni sozlang",
  "notifications.settings.loading": "Sozlamalar yuklanmoqda",
  "notifications.settings.loadError": "Sozlamalarni yuklab boʻlmadi",
  "notifications.settings.saved": "Bildirishnoma sozlamalari saqlandi",
  "notifications.settings.savedHint": "{total} ta turdan {enabled} tasi yoqilgan.",
  "notifications.settings.saveError": "Sozlamalarni saqlab boʻlmadi",
} as const satisfies Record<string, string>;
