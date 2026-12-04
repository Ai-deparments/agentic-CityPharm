// Russian messages for auth; a key missing here falls back to Uzbek.
export const auth = {
  // Общая рекламная панель (синий блок входа и зелёная панель регистрации)
  "auth.panel.headline": "Усильте свою команду уже сегодня.",
  "auth.panel.tagline": "Поможем вести HR-процессы легко и быстро",

  // Подвал
  "auth.footer.copyright": "© {year} {owner}. Все права защищены.",
  "auth.footer.terms": "Условия использования",
  "auth.footer.privacy": "Политика конфиденциальности",

  "auth.label.password": "Пароль",

  // Вход
  "auth.login.title": "Сначала войдите в свою учётную запись",
  "auth.login.emailPlaceholder": "Зарегистрированная электронная почта",
  "auth.login.passwordPlaceholder": "Пароль от учётной записи",
  "auth.login.remember": "Запомнить меня",
  "auth.login.forgot": "Забыли пароль?",
  "auth.login.submit": "Войти",
  "auth.login.orWith": "или войдите через",
  "auth.login.newHere": "Впервые здесь?",
  "auth.login.createAccount": "Зарегистрироваться",
  "auth.login.welcome": "Добро пожаловать, {name}!",
  "auth.login.failed": "Не удалось войти. Повторите попытку.",

  // Соцсети
  "auth.social.signedIn": "Вход выполнен через {provider}",
  "auth.social.unavailable": "Вход через {provider} пока недоступен",

  // Регистрация
  "auth.signup.title": "Упростите управление сотрудниками уже сегодня!",
  "auth.signup.subtitle": "Начните бесплатно уже сегодня!",
  "auth.signup.name": "Имя",
  "auth.signup.namePlaceholder": "Ваше полное имя",
  "auth.signup.workEmail": "Рабочая электронная почта",
  "auth.signup.emailPlaceholder": "example@company.com",
  "auth.signup.passwordPlaceholder": "Пароль для вашей учётной записи",
  "auth.signup.submit": "Создать учётную запись",
  "auth.signup.orWith": "или зарегистрируйтесь через",
  "auth.signup.haveAccount": "Уже есть учётная запись?",
  "auth.signup.loginHere": "Войти",
  "auth.signup.created": "Учётная запись создана! Теперь настроим рабочее пространство.",
  "auth.signup.failed": "Не удалось создать учётную запись. Повторите попытку.",
  "auth.signup.validation.name": "Введите полное имя",
  "auth.signup.validation.email": "Неверная рабочая электронная почта",

  // Восстановление пароля
  "auth.forgot.title": "Восстановление пароля",
  "auth.forgot.description": "Введите свою электронную почту — мы отправим инструкции по восстановлению пароля.",
  "auth.forgot.email": "Зарегистрированная электронная почта",
  "auth.forgot.emailPlaceholder": "Зарегистрированная электронная почта",
  "auth.forgot.submit": "Восстановить пароль",
  "auth.forgot.backToLogin": "Вернуться ко входу",
  "auth.forgot.sent": "Код подтверждения отправлен на {email}",
  "auth.forgot.failed": "Не удалось отправить инструкции. Повторите попытку.",

  // Одноразовый код
  "auth.otp.title": "Подтверждение кода",
  "auth.otp.description": "Введите {length}-значный код, отправленный на указанный адрес.",
  "auth.otp.wrongEmail": "Не тот адрес?",
  "auth.otp.resend": "Отправить ещё раз",
  "auth.otp.resent": "Код отправлен повторно",
  "auth.otp.submit": "Подтвердить",
  "auth.otp.verified": "Код подтверждён",
  "auth.otp.groupLabel": "Одноразовый код",
  "auth.otp.digitLabel": "Цифра {index} из {length}",

  // Смена пароля
  "auth.updatePassword.title": "Смена пароля",
  "auth.updatePassword.description": "Задайте новый пароль не короче 8 символов, с буквами и цифрами",
  "auth.updatePassword.newPassword": "Новый пароль",
  "auth.updatePassword.newPasswordPlaceholder": "Ваш новый пароль",
  "auth.updatePassword.confirm": "Подтвердите новый пароль",
  "auth.updatePassword.confirmPlaceholder": "Повторите новый пароль",
  "auth.updatePassword.submit": "Подтвердить",
  "auth.updatePassword.updated": "Пароль обновлён",
  "auth.updatePassword.failed": "Не удалось обновить пароль. Повторите попытку.",
  "auth.updatePassword.validation.required": "Введите новый пароль",
  "auth.updatePassword.validation.rules": "Пароль пока не соответствует всем требованиям",
  "auth.updatePassword.validation.confirmRequired": "Повторите новый пароль",
  "auth.updatePassword.rulesLabel": "Требования к паролю",
  "auth.updatePassword.ruleMet": "выполнено",
  "auth.updatePassword.ruleNotMet": "не выполнено",

  // Правила пароля (data/accounts.ts, сетка 2 × 2)
  "auth.passwordRule.length": "8 символов",
  "auth.passwordRule.number": "Цифра (0-9)",
  "auth.passwordRule.upper": "Заглавная буква (A-Z)",
  "auth.passwordRule.lower": "Строчная буква (a-z)",

  // Успех
  "auth.success.title": "Пароль успешно изменён",
  "auth.success.description": "Всегда помните пароль от своей учётной записи {app}!",
  "auth.success.backToLogin": "Вернуться ко входу",

  // Ошибки API (api/auth.ts)
  "auth.error.notRegistered": "Эта электронная почта не зарегистрирована, проверьте адрес",
  "auth.error.wrongPassword": "Неверный пароль, повторите попытку",
  "auth.error.duplicateEmail": "Учётная запись с этой электронной почтой уже существует, выберите вход",
  "auth.error.otp": "Введите {length}-значный код, который вам отправили",

  // Макет панели управления на панели регистрации (декоративный)
  "auth.mockup.dashboard": "Панель управления",
  "auth.mockup.nav.employees": "Сотрудники",
  "auth.mockup.nav.checklist": "Чек-лист",
  "auth.mockup.nav.timeOff": "Отпуск",
  "auth.mockup.nav.attendance": "Посещаемость",
  "auth.mockup.nav.payroll": "Зарплата",
  "auth.mockup.nav.performance": "Эффективность",
  "auth.mockup.nav.recruitment": "Найм",
  "auth.mockup.helpCenter": "Центр помощи",
  "auth.mockup.settings": "Настройки",
  "auth.mockup.search": "Поиск…",
  "auth.mockup.documents": "Документы",
  "auth.mockup.news": "Новости",
  "auth.mockup.payslip": "Расчётный лист",
  "auth.mockup.greeting": "Здравствуйте, Дилноза",
  "auth.mockup.greetingHint": "Ваш HR-отчёт на сегодняшний день",
  "auth.mockup.stat.total": "Всего сотрудников",
  "auth.mockup.stat.applicants": "Кандидаты",
  "auth.mockup.stat.new": "Новые сотрудники",
  "auth.mockup.stat.resigned": "Уволившиеся",
  "auth.mockup.teamPerformance": "Эффективность команды",
  "auth.mockup.projectTeam": "Проектная команда",
  "auth.mockup.productTeam": "Продуктовая команда",
  "auth.mockup.searchEmployee": "Поиск сотрудника",
} as const satisfies Record<string, string>;
