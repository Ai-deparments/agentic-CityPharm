// Russian messages for onboarding; a key missing here falls back to Uzbek.
export const onboarding = {
  // Каркас
  "onboarding.layout.progress": "Шаг {step} из {total}",
  "onboarding.layout.chat": "Чат со службой поддержки",
  "onboarding.layout.chatToast": "Живой чат откроется, когда ваше рабочее пространство будет готово. А пока пишите через страницу «Служба поддержки» в Центре помощи.",
  "onboarding.layout.goBack": "Назад",

  // Тексты шагов (левая колонка)
  "onboarding.step1.heading": "Нам нужна информация о компании",
  "onboarding.step2.heading": "Теперь создадим рабочее пространство для вашей команды.",
  "onboarding.step3.heading": "Какую должность вы занимаете в компании?",
  "onboarding.step4.heading": "Для чего вы будете использовать {app}?",
  "onboarding.step.helper": "Эти данные нужны, чтобы мы предложили решения, подходящие по масштабу вашей компании",

  // Шаг 1 — компания
  "onboarding.company.title": "Введите название компании",
  "onboarding.company.name": "Название компании",
  "onboarding.company.namePlaceholder": "Название вашей компании",
  "onboarding.company.domain": "Домен компании",
  "onboarding.company.domainPlaceholder": "vashakompaniya",
  "onboarding.company.domainSuffix": "Окончание домена {suffix}",
  "onboarding.company.domainHint": "Мы создадим для вас уникальный адрес компании для входа в {app}",
  "onboarding.company.sizeTitle": "Какого размера ваша компания?",
  "onboarding.company.sizeLabel": "Размер компании",

  // Шаг 2 — отрасль
  "onboarding.industry.domain": "Имя домена",
  "onboarding.industry.domainAria": "Домен вашего рабочего пространства",
  "onboarding.industry.hide": "Скрыть домен",
  "onboarding.industry.show": "Показать домен",
  "onboarding.industry.title": "В какой сфере вы работаете?",
  "onboarding.industry.label": "Сфера",
  "onboarding.industry.Crypto": "Крипто",
  "onboarding.industry.E-Commerce": "Электронная коммерция",
  "onboarding.industry.Fintech": "Финтех",
  "onboarding.industry.Health Tech": "Медицинские технологии",
  "onboarding.industry.Software Outsourcing": "Программный аутсорсинг",

  // Шаг 3 — должность
  "onboarding.role.domainCaption": "Ваш домен",
  "onboarding.role.title": "Выберите свою должность",
  "onboarding.role.label": "Ваша должность",
  "onboarding.role.CEO/Owner/Founder": "Директор / Владелец / Основатель",
  "onboarding.role.HR Manager": "HR-менеджер",
  "onboarding.role.HR Staff": "HR-сотрудник",
  "onboarding.role.IT/Tech Manager": "IT-менеджер",
  "onboarding.role.IT/Tech Staff": "IT-сотрудник",
  "onboarding.role.Other": "Другое",
  "onboarding.role.custom": "Укажите свою роль",
  "onboarding.role.customPlaceholder": "например, ведущий дизайнер",

  // Шаг 4 — цель использования
  "onboarding.useCase.title": "Выберите то, что подходит вам",
  "onboarding.useCase.label": "Основная цель",
  "onboarding.useCase.onboarding.title": "Адаптация новых сотрудников",
  "onboarding.useCase.onboarding.description": "Хочу последовательно и системно вводить в работу много новых сотрудников.",
  "onboarding.useCase.time-tracking.title": "Онлайн-учёт времени",
  "onboarding.useCase.time-tracking.description": "Хочу отслеживать и утверждать посещаемость и отпуска онлайн из любой точки.",
  "onboarding.useCase.performance.title": "Управление эффективностью",
  "onboarding.useCase.performance.description": "Хочу постоянно и объективно управлять эффективностью сотрудников.",
  "onboarding.useCase.engagement.title": "Вовлечённость сотрудников",
  "onboarding.useCase.engagement.description": "Хочу, чтобы мои сотрудники были счастливы, активны, вовлечены и полны энергии.",
  "onboarding.useCase.recruitment.title": "Найм",
  "onboarding.useCase.recruitment.description": "Хочу нанимать лучших специалистов, чтобы улучшить бизнес-результаты и бренд работодателя.",

  // Валидация (wizard-schema.ts)
  "onboarding.validation.companyName": "Введите название компании",
  "onboarding.validation.domain": "Введите имя домена",
  "onboarding.validation.domainFormat": "Используйте только строчные латинские буквы, цифры и дефис",
  "onboarding.validation.size": "Выберите размер компании",
  "onboarding.validation.industry": "Выберите свою сферу",
  "onboarding.validation.role": "Выберите свою должность",
  "onboarding.validation.useCase": "Выберите, для чего вы в основном будете использовать {app}",
  "onboarding.validation.customRole": "Укажите свою должность",

  // Завершение
  "onboarding.toast.ready": "Рабочее пространство {company} готово. Добро пожаловать в {app}!",
  "onboarding.toast.failed": "Не удалось создать рабочее пространство. Повторите попытку.",
} as const satisfies Record<string, string>;
