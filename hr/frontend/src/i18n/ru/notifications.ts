// Russian messages for notifications; a key missing here falls back to Uzbek.
export const notifications = {
  // Всплывающее окно в верхней панели
  "notifications.popover.title": "Уведомления",
  "notifications.popover.options": "Действия с уведомлениями",
  "notifications.popover.loadError": "Не удалось загрузить уведомления.",
  "notifications.popover.empty": "Новых уведомлений нет.",
  "notifications.popover.showAll": "Все уведомления",
  // Общие действия и всплывающие сообщения
  "notifications.action.markAllRead": "Отметить все как прочитанные",
  "notifications.action.settings": "Настройки уведомлений",
  "notifications.toast.markedRead": "Уведомлений отмечено как прочитанные: {count}",
  "notifications.toast.allRead": "Все уведомления уже прочитаны",
  "notifications.toast.markError": "Не удалось отметить уведомления",
  "notifications.toast.updateError": "Не удалось обновить уведомление",
  // Страница списка
  "notifications.page.title": "Уведомления",
  "notifications.page.subtitle": "Все ваши уведомления",
  "notifications.page.searchPlaceholder": "Что вы ищете?",
  "notifications.page.searchAria": "Поиск по уведомлениям",
  "notifications.page.loading": "Загрузка уведомлений",
  "notifications.page.loadError": "Не удалось загрузить уведомления",
  "notifications.page.noMatchTitle": "По запросу уведомлений не найдено",
  "notifications.page.noMatchHint": "Попробуйте другое слово.",
  "notifications.page.clearSearch": "Очистить поиск",
  "notifications.page.emptyTitle": "Всё прочитано",
  "notifications.page.emptyHint": "Новые уведомления появятся здесь.",
  // Элемент списка
  "notifications.item.unread": "{title} (не прочитано)",
  "notifications.time.now": "Сейчас",
  "notifications.time.minutesAgo": "{n} мин. назад",
  "notifications.time.hoursAgo": "{n} ч назад",
  "notifications.time.yesterday": "Вчера",
  // Страница настроек
  "notifications.settings.title": "Настройки уведомлений",
  "notifications.settings.subtitle": "Настройте свои уведомления",
  "notifications.settings.loading": "Загрузка настроек",
  "notifications.settings.loadError": "Не удалось загрузить настройки",
  "notifications.settings.saved": "Настройки уведомлений сохранены",
  "notifications.settings.savedHint": "Включено типов: {enabled} из {total}.",
  "notifications.settings.saveError": "Не удалось сохранить настройки",
} as const satisfies Record<string, string>;
