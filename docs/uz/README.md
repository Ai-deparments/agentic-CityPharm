# Agent Kompaniya

Istalgan biznes uchun AI kompaniya, mijozning o'z serveriga o'rnatiladi: tepada CEO va COO agentlari, ostida esa faqat
mijoz pul to'laydigan bo'limlar — HR, ta'minot, moliya, savdo, marketing, sifat, yuridik, tahlil. Egasi va xodimlar u
bilan Telegram'da (yoki mijozning o'z ilovasi orqali) gaplashadi. Har bir agent o'z vositalari, xarajat chegaralari va
har bir odamning ruxsatlari doirasida ishlaydi — bu kodda nazorat qilinadi — va har bir xabar mijozning o'z bazasida
saqlanadi.

> English: [../../README.md](../../README.md)

## Qayerdan boshlash

| Nima qilmoqchisiz | O'qing |
|---|---|
| **mijozga o'rnatish** — dasturlash shart emas | [Mijozga o'rnatish](install-for-a-client.md) |
| **sotish**: mijoz nima oladi, taklif, litsenziya | [Litsenziyalar va takliflar](../licenses.md) (inglizcha) |
| egasi yoki xodim sifatida har kuni **foydalanish** | pastdagi [Telegram'da foydalanish](#telegramda-foydalanish) |
| platformani **dasturlash** | [Agent Company'ni dasturlash](../developers.md) (inglizcha) |

## Mijoz nima oladi

- **Bo'limlar bo'yicha AI xodimlar.** Tanlash uchun 19 ta bo'lim va 100 ta agent, sahifada birma-bir yoqiladi va
  o'chiriladi: bir nechtasi bilan boshlang, keyin qo'shing ([../departments.md](../departments.md), inglizcha). Chakana
  savdo, fastfud, quyosh energiyasi uchun va boshqa har qanday biznes uchun umumiy (`general`) tayyor shablonlar. Har bir agentning roli, rahbari, vositalari va xarajat
  chegarasi bor.
- **Avvalo Telegram.** Hamma uchun bitta bot yoki har bo'limga alohida bot; `/hr …` to'g'ridan-to'g'ri HR ga boradi;
  xodimlar guruhlari; ovozli xabarlar, kompaniya xohlasa ularga ovoz bilan javob ham (Gemini); marketing agenti yasagan
  rasm va videolar fayl bo'lib keladi.
- **Mijozning o'z tizimlari va hujjatlari.** BILLZ, MoySklad, iiko, 1C, Odoo, Bitrix24, bank ko'chirmalari, Instagram,
  Metricool va Meta reklamasi, hh.uz va boshqalar uchun konnektorlar; mijozning akkaunti ulanmaguncha har biri aniq belgilangan
  sinov ma'lumotlari bilan javob beradi. Egasi tizimni veb sahifada ulaydi: kalit saqlanishidan oldin tekshiriladi.
  Excel yoki CSV da yuritiladigan savdo, qoldiq va narxlar ham, API siz, o'sha savollarga javob beradi. Word, Excel va
  PDF hujjatlar o'sha sahifalarga tashlanadi, sahifa esa agent ulardan nima topishini ko'rsatadi
  ([../data.md](../data.md), inglizcha).
- **Nazorat promptda emas, kodda.** Kim qaysi bo'limdan so'rashi mumkin; tashqarida biror narsa o'zgarishidan oldin
  tasdiq; kunlik AI byudjeti (API kalitda); shaxsiy ma'lumotlar modelga yetmaydi (niqoblanadi); bir buyruq bilan barcha
  amallarni to'xtatish (`/freeze`).
- **Xotira va nazorat.** Har bir xabar saqlanadi; agentlar suhbatni eslaydi; egasi kim nima so'rayotganini va nima
  shubhali ekanini ko'radi; xabarlarni faqat kompaniya o'chiradi.
- **Tugmalar bilan o'rnatiladi, keyin o'zi ishlaydi.** Serverda bitta qator, keyin brauzerda sozlash sahifasi: ofisdan
  kelgan kompaniyani yuklang, Claude kalitini qo'shing, botni ulang, tekshirib ishga tushiring. Avtomatik ishga tushish,
  tiklanishi tekshiriladigan har kechagi zaxira nusxalar va har bir muammoni tuzatish yo'li bilan tushuntiradigan to'liq
  tekshiruv.

## Qanday tuzilgan

```
 BIZNING OFIS                                     MIJOZ SERVERI  (har mijozga bitta server)
 ────────────                                     ─────────────────────────────────────────
 agent-company/       shu repozitoriy             ~/agent-company/          platforma: har mijoz uchun bir xil
   marketplace/       sotishimiz mumkin bo'lgan   ~/agentco/client-acme/    shu mijoz: company.yaml, .env (kalitlar),
                      hamma narsa                                            knowledge/, license.json, backups/
 clients/client-acme/
   company.yaml       nima sotib olgani    ───►   PostgreSQL  agentco_acme  har bir xabar, javob va xarajat
                                                  veb sahifalar (doim)      monitoring, ma'lumotlar, bo'limlar ◄── xodimlar, kirib
   license.json       kalitimiz bilan imzolangan  runtime (avtomatik)       botlar + API + jadval + agentlar ──► Claude
                                                          ▲
                                                  Telegram'dagi egasi va xodimlar, mijozning ilovalari
```

Platforma — qismlari tayyor freymvork: PHP → Laravel → kutubxonalar → Filament → CRM qanday bo'lsa, bu yerda ham Claude →
**yadro** (`agentco/`) → **paketlar va konnektorlar** → **bo'limlar va soha shablonlari** (`marketplace/`) →
**mijozning `company.yaml`, hujjatlari va o'z paketlari** → uning AI kompaniyasi. Yangi mijoz asosan yoqib-o'chirishlardan
iborat:

```bash
./bin/agentco new ~/clients/client-acme       # kompaniya, 7 ta savoldan (yoki Claude bilan --describe "…")
./bin/agentco add hr knowledge --company ~/clients/client-acme/company.yaml
./bin/agentco remove marketing --company ~/clients/client-acme/company.yaml
```

## Telegram'da foydalanish

- **Shunchaki yozing** — COO javob beradi va kerak bo'lsa ishni bo'limlarga topshiradi.
- **To'g'ridan-to'g'ri bo'limga:** `/yuridik Ijara shartnomasini tekshir`, `/moliya …`, `/taminot …` (ism bilan ham:
  `/jamshid …`). Chatda `/` yozsangiz, bo'limlar menyusi chiqadi; `/help` — qo'llanma.
- **Guruhlarda** botni belgilang (`@bot …`) — o'sha guruh bo'limining rahbari javob beradi.
- **Xotira:** agent suhbatni eslaydi (qayta ishga tushgandan keyin ham); `/new` yangi suhbat boshlaydi. Botga yozilgan
  xabarlar kompaniya tomonidan saqlanadi va ko'rib chiqilishi mumkin; ularni botdan hech kim o'chira olmaydi.
- **Tasdiqlar:** `/approve 12` yoki `/reject 12` — egasi yoki belgilangan tasdiqlovchi.
- **Odam qo'shish:** egasi botga shaxsiy chatda `/invite Aziz Karimov, Ta'minot menejeri, taminot` yozadi — oxirgi qism
  Aziz kimdan so'rashi mumkinligini aytadi (bo'limlar, agentlar yoki hammasi uchun `hammasi`). Bir martalik havola
  chiqadi (7 kun); Aziz uni ochib Start bossa, faqat ruxsat berilgan narsani so'ray oladi.
- **Kim nimani so'rashi mumkin:** serverda `./bin/agentco people`; o'zgartirish: `./bin/agentco people set "Aziz"
  --can-ask taminot,data`; olib tashlash: `./bin/agentco people remove "Aziz"`. Ruxsatlar kodda tekshiriladi: Aziz'ning
  savoli bilan ishlayotgan agent ham faqat Aziz'ga ruxsat berilgan agentlarga topshiriq bera oladi
  ([../permissions.md](../permissions.md), inglizcha).

## Dasturchilar uchun tez boshlash

```bash
brew install postgresql@17 && brew services start postgresql@17      # Linux: sudo apt-get install -y postgresql
git clone https://github.com/Ai-deparments/Agentic.git agent-company && cd agent-company
./install.sh --no-setup        # hammasi .venv ga
make install                   # + test vositalari (pytest), o'sha .venv ga
make test                      # taxminan 720 ta test, bir necha daqiqa, API kalit kerak emas
./bin/agentco setup            # sinash uchun kompaniya: "AI qanday ishlaydi?" → obuna, sinov uchun bepul
./bin/agentco ui               # brauzerda monitoring: kim nimani, qayerda so'radi va qanday javob oldi — jonli
./bin/agentco users            # veb akkauntlar va ularning rollari (add, passwd, role, disable …): docs/web-access.md
```

Python 3.10+ (Django 5.2 LTS: [../decisions/015-django.md](../decisions/015-django.md), inglizcha). Veb sahifalar
React'da, bizning ofisda yig'iladi va repozitoriyga qo'shiladi: Node 22+ faqat ularni o'zgartirish uchun kerak
(`frontend/README.md`, faqat repozitoriyda; o'rnatish zip'ida yo'q); mijoz serverida hech narsa yig'ilmaydi.

Monitoringning **Bo'limlar** sahifasi bo'limlar va AI xodimlarni yoqadi va o'chiradi (faqat installer roli bilan, ya'ni biz): [../departments.md](../departments.md)
(inglizcha). **Ma'lumotlar** bo'limi kompaniya tizimlarini ulaydi va hujjatlarini qabul qiladi:
[../data.md](../data.md) (inglizcha).

Keyin [../developers.md](../developers.md) ni o'qing (inglizcha): kod xaritasi, bitta xabarning yo'li, bo'lim, konnektor
yoki jadval qo'shish va har bir o'zgarish rioya qiladigan qoidalar.

## Hujjatlar

O'zbekchada: [install-for-a-client.md](install-for-a-client.md) — o'rnatish to'liq, qadamma-qadam. Qolganlari inglizcha:

| Ishlatish | Qurish |
|---|---|
| [setup.md](../setup.md) — sozlash ustasi, kundalik buyruqlar | [developers.md](../developers.md) — dasturchi shundan boshlaydi |
| [licenses.md](../licenses.md) — takliflar, litsenziyalar, uzaytirish | [framework.md](../framework.md) — qatlamlar, paketlar |
| [fronts.md](../fronts.md) — qo'shimcha botlar, ilovalar uchun HTTP API | [architecture.md](../architecture.md) — tashkiliy daraxt, so'rovning yo'li |
| [permissions.md](../permissions.md) — kim kimdan so'rashi mumkin | [decisions/](../decisions/README.md) — nega shunday qurilgan (Django: 015) |
| [conversations.md](../conversations.md) — xotira, xabarlarni ko'rib chiqish, saqlash muddati | [integrations.md](../integrations.md) — mijoz tizimini ulash |
| [backups.md](../backups.md), [database.md](../database.md) — zaxira, baza | [load-testing.md](../load-testing.md) — 5 million xabar bilan o'lchangan |
| [web-access.md](../web-access.md) — veb akkauntlar, rollar, sahifalar domenda; [data.md](../data.md), [departments.md](../departments.md) | `frontend/README.md` — veb sahifalar (React; faqat repozitoriyda) |
| [voice.md](../voice.md), [marketing.md](../marketing.md) | [clients-and-privacy.md](../clients-and-privacy.md) — mijozlar bir-birini ko'rmaydi |

## Hozir nima ishlaydi va nima hali yo'q (v0.4)

| Ishlaydi | Hali yo'q |
|---|---|
| Har mijoz uchun bo'limlar, alohida agentlar, filiallar bo'yicha nusxalar, soha shablonlari; xatolar, ogohlantirishlar va oylik xarajat bilan reja | DWH va dashboardlar |
| O'rnatish: bitta buyruq, keyin sozlash ustasi brauzerdagi sahifada (SSH tunnel orqali) yoki terminalda; avtomatik ishga tushish, `status` va `doctor`; har kompaniyaning versiyalangan sxemali o'z PostgreSQL bazasi; `backup check` bilan har kechagi zaxira, o'sha yoki yangi serverga tiklash | Zaxirani serverdan tashqariga nusxalash kompaniyaning o'z sozlamasi (`copy_command`): standart holatda yo'q |
| Xodimlar uchun veb sahifalar, doim ishlaydi: rollar bilan kirish, monitoring (jonli), Ma'lumotlar (ulanishlar, jadvallar, hujjatlar), Bo'limlar, Bot foydalanuvchilari, sinov taxtasi, sozlash sahifasi, faqat o'qiladigan back office; kompaniyaning o'z domenida Caddy orqali HTTPS bilan. Django 5.2 LTS, sahifalar React'da, bizning ofisda yig'iladi: serverga faqat Python 3.10+ va PostgreSQL kerak | Agentlar bilan veb chat uchun Telegram orqali kirish |
| Javoblar kodda tekshiriladi: har bir agent o'z manbalaridan javob beradi (kompaniya ma'lumotlari, qonun, internet); javobdagi raqamlar va qonun moddalari manba qaytargan narsa bo'lishi shart, aks holda javob bir marta tuzatiladi, keyin belgilanadi | lex.uz'da API yo'q: kodekslarni odam saqlaydi, o'zgarishlar uning rasmiy RSS'idan keladi |
| Runtime: vositalar sikli, daraxt bo'ylab topshiriq, tasdiqlar (Telegram'da Tasdiqlash / Rad etish tugmalari bilan), xarajat chegaralari, kunlik byudjet, jadval, Telegram guruhlari, ovozli xabarlar va ovozli javoblar, mijoz ilovalari uchun HTTP API, har kompaniyaga bitta runtime | |
| Suhbatlar: har bir xabar saqlanadi; agentlar suhbatni eslaydi va eski xabarlarni qidiradi; xabarlarni faqat kompaniya o'chiradi; kim nima so'rayotganini ko'rish uchun view'lar, shubhali so'rovlar belgilanadi; qayta ishga tushganda hech narsa yo'qolmaydi, ilova qayta so'raganda ikki marta pul to'lanmaydi; 5 million xabar bilan o'lchangan | AI bilan mavzu va xavf belgilari; juda uzun suhbatlarning qisqacha mazmuni |
| Sotish: `agentco quote` mijoz yoqqan narsalarni narxlaydi; bo'limlarni faqat bizning installer akkauntimiz yoqadi | Litsenziyalar 2026-10-20 dan o'chirilgan (kod qoldi, hech narsa tekshirilmaydi): himoya platforma qayerda ishlashidan keladi |
| Mijoz tizimlari: 17 ta imkoniyatning hammasiga shartnoma, har biriga sinov ma'lumotlari, BILLZ, MoySklad, Odoo (buxgalteriya, xarajatlar, kassa va bank, loyihalar), hh.uz, Instagram, Metricool, Meta reklamasi, Higgsfield, nutqni matnga aylantirish, iiko, 1C, amoCRM, Faktura.uz, Didox, Verifix, Hikvision va EZVIZ uchun haqiqiy rejim | Bitrix24 va banklar uchun haqiqiy chaqiruvlar (har biri bir necha soat); haqiqiy rejimni jonli kalit bilan ishlatish (hammasi rasmiy hujjatlardan yozilgan va soxta API'larda tekshirilgan) |
| Marketing: Instagram statistikasi, izohlar va joylash; Metricool kalendari va har bir tarmoq raqamlari (postlar tasdiqdan keyin rejalashtiriladi); tasdiq va chegaralar bilan Meta reklamasi; Higgsfield'dan rasm va videolar fayl bo'lib keladi; copywriter va marketing qo'llanmasi (ishlayotgan jamoa usullari) | Rustam'ning uzun video studiyasi |
| Open Executive ixtiyoriy CEO qatlami sifatida MCP orqali ulangan | Bu ulanish hali to'liq sinovdan o'tmagan |
