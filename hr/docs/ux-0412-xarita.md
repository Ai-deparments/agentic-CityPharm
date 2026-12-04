# Карта интерфейса HR-кабинета: до и после (ux-0412)

Ветка `ux-0412` от `c07f7a6`. Затронут только фронт (`frontend/`) и тексты i18n. Бэкенд и миграции не менялись.
Источник правды — код: меню и вкладки разделов лежат в `frontend/src/app/nav.ts`, карта настроек — в
`frontend/src/features/settings/data/map.ts`. Если этот текст разошёлся с кодом, верить коду.

Скриншоты лежат в the stand folder (`skrin-ux-0412/`, not in git): `oldin/` (до) и `keyin/` (после). Ширина 1440 и 390,
светлая и тёмная тема, uz и ru. Снимки с суффиксом `-katta` сделаны в режиме «Katta shrift».

## 1. Как было (c07f7a6)

### Меню
- Слева стояли сворачиваемые группы: Xodimlar, Nazorat roʻyxati, Taʼtil va ruxsatlar, Davomat, Ish haqi,
  Ishga qabul qilish, Samaradorlik и AI agentlar. Открыта была только группа текущей страницы, остальное скрыто.
- Полоса прокрутки меню была невидимой. У «Ishga qabul qilish» 7–9 пунктов: «Bot arizalari», «Rezerv»,
  «Xabarlar navbati» и «Darslar» уходили за край, и прокрутить к ним было нечем видимым.
- В свёрнутом виде (rail) оставались одни иконки, без подписей.
- Наверху стояли ссылки Hujjatlar, Yangiliklar, Ish haqi varaqasi и Hisobotlar. Ниже 1280 px они складывались
  в меню «Sahifalar».
- Шрифт в меню был 14 px, подпункты ниже 44 px по высоте.

### Повторы
- «Sozlamalar» было подпунктом в 5 группах (Davomat, Taʼtil, Ish haqi, Ishga qabul, Nazorat roʻyxati) и ещё
  отдельным пунктом внизу. Это 6 разных мест с одним и тем же словом.
- Заголовок страницы повторял название группы: «Ishga qabul qilish» → страница «Ishga qabul qilish».
- На странице «Smena» заголовок «Smena» не совпадал с пунктом меню. На «Jamoa davomati» и «Xodimlar davomati»
  подзаголовки были пустые: «…davomatini boshqaring».
- Ссылка `/settings` молча уводила на `/company`.

### Непонятные названия
- «AI agentlar»: внутри не агенты, а материалы и уроки для ботов.
- «Samaradorlik»: заглушка «modul hali loyihalanmagan», но стояла в меню как рабочий раздел.
- «Nazorat roʻyxati — …»: канцелярит вместо «Vazifalar», «Yangi xodimlar», «Ishdan ketayotganlar».
- «Davrlar va arxiv», «Rekruter jonli», «Maʼlumotnoma» и «Agentlar materiallari»: не говорят, что внутри.
- Сокращения и жаргон без пояснения: «Qoʻlga», «Bonus/KPI», «Davomatni tasdiqlash davri»,
  «Oylik maoshni hisoblash asosi».

### Спрятанные настройки
Настройки были разбросаны по 9 адресам, и общего входа к ним не было:
- `/attendance/settings`
- `/time-off/settings`
- `/payroll/settings` и `/payroll/rules`
- `/recruitment/settings/{workflow,tags,templates,bot}`
- `/checklist/settings`
- `/settings/*` (11 разделов, свой поиск)
- `/settings/hh`

«Hisob qoidalari» (KPI, staj, kechikish) были видны только изнутри Ish haqi. Настройки бота рекрутера можно было
найти только через Ishga qabul → Sozlamalar → Bot.

### Где 3+ клика
- Правила KPI: Ish haqi (открыть группу) → Sozlamalar → вкладка «Hisob qoidalari» → «Savdo foizi».
- Бот рекрутера: Ishga qabul (открыть) → прокрутить невидимую полосу → Sozlamalar → Bot.
- Ish haqi varaqasi на телефоне: Menyu → «Sahifalar» → Ish haqi varaqasi.
- Ответить на заявку на отпуск с главной: блок «Bugun» → ссылка → список → заявка. Кнопки-глагола не было.

### Доступность
- Серый текст `#9aa0ad` на белом давал контраст около 2,6:1. Норма — 4,5:1.
- Размер шрифта изменить было нельзя.
- На 390 px страницы вакансий и настроек выходили за край на 22 px. Фильтры «Yangiliklar» были шире экрана
  на 48 px, вкладки «Xabarlar navbati» — на 238 px.

## 2. Как стало

### Меню (решение: плоский список + вкладки на странице)
Почему не сворачиваемые группы:
- группы прятали пункты, и человек не видел, что они есть;
- «Sozlamalar» дублировалось в каждой группе;
- в свёрнутом виде пропадали подписи.

Теперь:
- Слева один плоский список из 11 разделов и, внизу, «Yordam» и «Sozlamalar». Каждый пункт с иконкой и словом,
  16 px, высотой 48 px. Текущий раздел залит фирменным цветом. Режима «только иконки» нет.
- Страницы раздела показаны большими вкладками в шапке страницы (`SectionBar`). Вкладки переносятся на новую
  строку, а не уезжают за край. Над вкладками — название раздела и одно предложение о том, что здесь делают.
- Названия разделов: Bosh sahifa, Xodimlar, Davomat, Taʼtillar, Ish haqi, Ishga qabul, Vazifalar, Hujjatlar,
  Yangiliklar, Hisobotlar, Yordamchilar.
- Новая страница — одна строка в `tabs` раздела в `nav.ts`. Например, вкладку «Rezerv» другого агента добавлять
  туда же.
- На телефоне кнопка «Menyu» подписана словом, у шторки есть «Yopish», внизу шторки стоит «Katta shrift».

### Sozlamalar — карта карточек
- `/settings` — это карта из 9 карточек: Kompaniya, Ish vaqti va davomat, Ish haqi, Taʼtillar,
  Ishga qabul va rekruter, Vazifalar, Bot va xabarlar, Foydalanuvchilar, Hisobim.
- У каждой карточки одна строка о том, что она настраивает, и большие кнопки на каждую страницу настроек.
  У кнопки есть короткая подпись: что там внутри.
- В каждом разделе справа вверху есть «Bu boʻlim sozlamalari». Кнопка ведёт либо прямо на настройки раздела,
  либо на его карточку на карте (`/settings#ish-haqi`). Карточка подсвечивается, и на неё переходит фокус.
- Внутри страницы настроек есть «назад» к своей карточке и соседние страницы той же карточки слева.

### Bosh sahifa
- Наверху блок «Bugun nima qilish kerak»: до 5 крупных строк из уже существующих данных (опоздали, не пришли,
  заявки на отпуск, исправления, новые кандидаты, незакрытый месяц, испытательный срок, дни рождения).
  В каждой строке: кто, сколько и чёрная кнопка-глагол («Javob berish», «Koʻrib chiqish», «Oyni yopish»…).
  Остальные строки открываются кнопкой «Yana N ta ish».
- Старый блок `TodayCard` удалён. Быстрые действия и цифры по деньгам стоят ниже.

### Подсказки
- Под названием каждого раздела стоит одна строка подсказки (`shell.hint.*`).
- Для непонятных слов есть «?» (`HelpTip`, область нажатия 44 px): у цифр Qoʻlga, Bonus/KPI, ushlanma и avans
  на главной, у «Davomatni tasdiqlash davri» и у «Oylik maoshni hisoblash asosi». У `Field` появился проп `tip`,
  поэтому «?» к новому полю добавляется одним словом.
- Кнопка «Yordam» стоит в шапке, с иконкой и словом.

### Названия (заголовок страницы = вкладка)
- Smena → Hozir ishda; Jamoa davomati → Mening jamoam; Xodimlar davomati → Barcha xodimlar.
- Xodimlar ish haqi → Oy jadvali; Davrlar va arxiv → Oylar arxivi.
- Rekruter jonli → Rekruter hozir; Darslar → Rekruter darslari.
- Ishga qabul qilish (на странице вакансий) → Vakansiyalar.
- Maʼlumotnoma → Kontaktlar; Xodimlar reytingi → Reyting.
- Nazorat roʻyxati — … → Vazifalar / Mening vazifalarim / Yangi xodimlar / Ishdan ketayotganlar.
- AI agentlar → Yordamchilar (страница «Materiallar»).
- Yordam markazi → Yordam.

Если заголовок страницы повторяет название раздела или вкладки над ним, он остаётся только для экранных
дикторов и второй раз не рисуется.

Пустые подзаголовки «…ni boshqaring» заменены на одну понятную фразу.

### Доступность
- Серый текст стал `#6b7181`: на белом это ≥4,5:1. Иконки стали `#7d8494`. Для тёмной темы цвета подняты
  отдельно.
- «Katta shrift» в шапке делает весь кабинет на 25 % крупнее и запоминается в браузере (`hr.textSize`).
  На телефоне эта кнопка стоит в шторке меню.
- Все кнопки меню, вкладок и шапки не меньше 44 px. Фокус с клавиатуры виден: синяя обводка.

### Ширина 390 и 1440
- Шапка, меню, вкладки, главная, карта настроек и страницы настроек проверены на 390 и 1440, в обычном и крупном
  шрифте: горизонтальной прокрутки нет.
- По дороге исправлено:
  - фильтры «Yangiliklar» на телефоне встают в столбик;
  - вкладки «Xabarlar navbati» поджаты;
  - пагинация переносится;
  - таблица задач при крупном шрифте прокручивается внутри себя;
  - email в «Kontaktlar» больше не вылезает.
- Широкие таблицы (Oy jadvali, nomzodlar) по-прежнему прокручиваются внутри своей карточки. Так задумано.

## 3. Что убрано из меню
- «Samaradorlik» убрана из меню: модуль — заглушка. Адрес `/performance` остался.
- «Sahifalar» в шапке убраны: те же страницы теперь пункты меню.
- Сворачивание меню (rail) убрано.
