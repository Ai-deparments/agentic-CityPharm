# Hujjatlar xaritasi

Asl nusxa (ingliz tilida): [../README.md](../README.md). Farq bo'lsa, o'shanisi to'g'ri. `../` bilan boshlanadigan havolalar inglizcha sahifalarga olib boradi.

Avval shuni o'qing, odam bo'lsangiz ham, AI bo'lsangiz ham: u qaysi sahifa qaysi savolga javob berishini aytadi.
Qoidalar [CLAUDE.md](../../CLAUDE.md) da, qadamma-qadam ish [recipes.md](recipes.md) da, odatiy xatolar va ularning
to'g'ri yo'li [mistakes.md](mistakes.md) da. Sahifa va kod bir-biriga zid bo'lsa, kod to'g'ri: buni ayting va
sahifani tuzating.

## Shu yerdan boshlang

| Siz kimsiz | O'qing, shu tartibda |
|---|---|
| Sotadigan va o'rnatadigan jamoa (yoki uning Claude'i) | [teams.md](../teams.md) → [recipes.md](recipes.md) → [mistakes.md](mistakes.md) → pastdagi ro'yxatdan vazifangiz sahifasi |
| Platforma jamoasi | [CLAUDE.md](../../CLAUDE.md) → [architecture.md](../architecture.md) → [developers.md](../developers.md) → [decisions/](../decisions/) |
| Mijoz serveriga o'rnatuvchi | [install-for-a-client.md](install-for-a-client.md) ([inglizcha](../install-for-a-client.md)) → [setup.md](../setup.md) → [backups.md](../backups.md) |

## Nimani qayerda o'zgartirish

| Papka | Bu nima | Kim o'zgartiradi | O'qing |
|---|---|---|---|
| `agentco/` | yadro: engine, ruxsatlar, tasdiqlashlar, byudjetlar, front'lar, baza, veb sahifalar serveri | faqat platforma jamoasi | [architecture.md](../architecture.md), [developers.md](../developers.md) |
| `frontend/` | veb sahifalar (React), har bir mijoz uchun bir xil | faqat platforma jamoasi | [web-access.md](../web-access.md) |
| `marketplace/departments/` | bo'limlar va agentlar (YAML) | jamoalar, pull request orqali | [extending.md](../extending.md), [departments.md](../departments.md), [marketplace.md](../marketplace.md) |
| `marketplace/capabilities/` | shartnomalar (contracts): har bir ma'lumot turi uchun savollar va javob shakllari | jamoalar, pull request orqali | [integrations.md](../integrations.md) |
| `marketplace/connectors/` | har bir mahsulot tizimi uchun bitta papka (BILLZ, iiko, amoCRM…) | jamoalar, pull request orqali | [integrations.md](../integrations.md), [extending.md](../extending.md) |
| `marketplace/packages/` | istalgan mijoz yoqishi mumkin bo'lgan funksiyalar | jamoalar, pull request orqali | [framework.md](../framework.md), [extending.md](../extending.md) |
| `marketplace/packs/` | soha shablonlari (fast-food, retail-clothing, solar, general) | jamoalar, pull request orqali | [extending.md](../extending.md) |
| `client-<id>/` (o'z repozitoriysi) | jamoalar bitta mijoz uchun quradigan narsa: `company.yaml`, `packages/` (kompaniyaning o'z ma'lumoti hech qachon emas) | o'sha mijozning jamoasi | [teams.md](../teams.md), [recipes.md](recipes.md), [framework.md](../framework.md) → Private business logic |
| `clients/` | faqat `_template` va o'ylab topilgan misollar | platforma jamoasi | [clients-and-privacy.md](../clients-and-privacy.md) |
| `tests/` | testlar | qo'shgan narsangiz uchun o'z testingizni qo'shing | [developers.md](../developers.md) |
| `web/` | ofisimizning katalogi, avtomatik yaratiladi | `make web-catalog` | [marketplace.md](../marketplace.md) |
| `.github/`, `scripts/`, `bin/`, `install.sh`, `Makefile` | build, o'rnatish, tekshiruvlar | faqat platforma jamoasi | [developers.md](../developers.md) |

## Savollar va ularning sahifasi

**Platforma**
- Bu nima va qanday tuzilgan? [framework.md](../framework.md), [architecture.md](../architecture.md)
- Nega biror narsa shunday qaror qilingan? [decisions/](../decisions/)
- Keyin nima bo'ladi? [roadmap.md](../roadmap.md); loyihalar [superpowers/specs/](../superpowers/specs/) da
- Har bir qism qayerdan kelgan? [provenance.md](../provenance.md) (avtomatik yaratiladi)

**Odamlar va kirish huquqi**
- Kim kimdan so'rashi mumkin; rollar; tasdiqlashlar; muzlatish (freeze): [permissions.md](../permissions.md)
- Botlar, Telegram guruhlari, mijoz ilovalari uchun HTTP API, MCP: [fronts.md](../fronts.md)
- Veb akkauntlar, kirish, veb rollar (owner, admin, installer…): [web-access.md](../web-access.md)
- Xodimlar ro'yxati, filiallar, ish vaqti: [staff.md](../staff.md)
- Check-in orqali davomat: [attendance.md](../attendance.md)
- Ovozli xabarlar va ovozli javoblar: [voice.md](../voice.md)

**Agentlar va bo'limlar**
- Bo'limlar va agentlar, ularni yoqish va o'chirish: [departments.md](../departments.md)
- Agent, bo'lim, connector, package, shablon qo'shish: [extending.md](../extending.md), [recipes.md](recipes.md)
- Marketplace fayllarining formatlari: [marketplace.md](../marketplace.md)
- Marketing (reklama, rasmlar, xarajat chegaralari): [marketing.md](../marketing.md)
- Open Executive: [openexecutive.md](../openexecutive.md)

**Ma'lumotlar**
- Kompaniya tizimlarini ulash; shartnomalar; explore; biznes sahifasidagi raqamlar: [integrations.md](../integrations.md)
- Veb sahifalardagi kalitlar, jadvallar va hujjatlar: [data.md](../data.md)
- Suhbatlardan nima saqlanadi: [conversations.md](../conversations.md)
- Shaxsiy ma'lumotlar, masking, model hech qachon ko'rmaydigan narsalar, xavfsizlik: [data-and-security.md](../data-and-security.md)
- Mijozlar hech qachon hech narsani bir-biri bilan bo'lishmaydi: [clients-and-privacy.md](../clients-and-privacy.md)
- Baza, uning sxemasi va yangilanishlari: [database.md](../database.md)
- Zaxira nusxalar va tiklash: [backups.md](../backups.md)

**Egasi**
- Egasining biznes sahifasi: [business-home.md](../business-home.md)

**O'rnatish va ishlatish**
- Mijozga o'rnatish: [install-for-a-client.md](install-for-a-client.md); sozlash, ishga tushirish, holat, yangilash:
  [setup.md](../setup.md); kompaniyani tayyorlashning boshqa yo'llari: [install-a-company.md](../install-a-company.md)
- Litsenziyalar va takliflar (litsenziyalar o'chirilgan): [licenses.md](../licenses.md)
- Yuklama testi: [load-testing.md](../load-testing.md)

## Bu xaritani to'g'ri saqlash

Yangi sahifa o'sha pull request'ning o'zida shu yerda qator oladi. Biror sahifani noto'g'ri qilib qo'yadigan o'zgarish
o'sha pull request'da sahifani ham tuzatadi (marketplace o'zgarib, birorta sahifa o'zgarmasa, `make pr-check`
ogohlantiradi).
