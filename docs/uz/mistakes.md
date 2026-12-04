# Odatiy xatolar va to'g'ri yo'l

Asl nusxa (ingliz tilida): [../mistakes.md](../mistakes.md). Farq bo'lsa, o'shanisi to'g'ri. `../` bilan boshlanadigan havolalar inglizcha sahifalarga olib boradi.

Jamoalar va ularning Claude'i uchun. Har qanday vazifani tugatishdan oldin ishni shu ro'yxat bilan solishtiring.
Kimdir shulardan birini so'rasa, bu qaysi qator ekanini ayting va uning o'rniga to'g'ri yo'lni qiling. Ularning
ko'pini mashina ham ushlaydi (oxirgi ustun): Claude Code hook'i (`.claude/settings.json`), commit hook'i (uni
`make install` o'rnatadi), `make pr-check`, testlar yoki `agentco plan`.

## Narsalar qayerga boradi

| Xato | To'g'ri yo'l | Kim ushlaydi |
|---|---|---|
| `agentco/` ni (yadroni) mijoz uchun o'zgartirish | Uning qatlamini toping ([recipes.md](recipes.md)). Yadro haqiqatan o'zgarishi kerak bo'lsa: platforma jamoasiga issue (mijozga nima kerak, nega buni package, connector yoki marketplace qila olmaydi) | hook, commit hook, pr-check |
| `frontend/` ni (bizning veb sahifalarimizni) bitta mijoz uchun o'zgartirish | Uni har bir mijoz oladi. Mijozning o'z UI'si — HTTP API ustidagi ilova, ularning repozitoriysida ([recipes.md](recipes.md#mijozning-oz-uisi)) | hook, commit hook, pr-check |
| `.github/`, `scripts/`, `bin/`, `install.sh`, `Makefile`, `pyproject.toml`, `CLAUDE.md` ni o'zgartirish | Ular platforma jamoasiniki: issue | hook, commit hook, pr-check |
| Mahsulot uchun connector (POS, CRM, buxgalteriya) hozircha faqat shu mijoz ishlatgani uchun `client-<id>/packages/` ga qo'yilgan | So'rang: bu tizimni boshqa kompaniya ham sotib olishi mumkinmi? Ha → `marketplace/connectors/`, pull request orqali | review |
| Faqat shu kompaniya uchun qurilgan tizim marketplace'ga qo'yilgan | Uning connector'i `client-<id>/packages/` dagi package'ga boradi | review |
| Platforma kodini mijoz repozitoriysiga yoki mijoz kodini platformaga nusxalash | Mijoz repozitoriysida faqat `company.yaml`, `packages/` bo'ladi. Umumiy kod marketplace'ga mijozning qismlarisiz ko'chadi | review |
| `client-<id>` da ochilgan Claude'dan platformani tahrirlash | Marketplace ishi uchun Claude'ni `Agentic` papkasida oching | mijoz papkasining o'z hook'i |
| Yangi ma'lumot turini mavjud shartnoma (contract) javobiga tiqishtirish | Avval yangi capability shartnomasi (`marketplace/capabilities/`), keyin connector | testlar (shartnomalar) |
| Aniq bir tizimdan (`billz:…`) so'raydigan agent | Agentlar capability'dan so'raydi (`pos:sales_summary`); tizimni kompaniya tanlaydi | katalog tekshiruvi, testlar |

## Ma'lumot, kalitlar va maxfiylik

| Xato | To'g'ri yo'l | Kim ushlaydi |
|---|---|---|
| git'dagi faylda (`company.yaml`, kod, doc, test) kalit, token yoki parol | Kalitlar faqat serverning `.env` ida yashaydi (`envfile.write_env`, sozlash, **Ulanishlar** sahifasi). Kodda: faqat o'zgaruvchining nomi | pr-check |
| `.env` faylni commit qilish | Hech qachon; git uni ataylab e'tiborsiz qoldiradi | `.gitignore`, pr-check |
| Mijoz repozitoriysida `company.yaml` (2026-10-30 dan oldin yaratilganlari uni hali kuzatadi) | U kompaniyaniki: `git rm --cached company.yaml`, keyin `.gitignore` va `.githooks/pre-commit` ni platformaning `agentco/client_folder/` papkasidan (`gitignore`, `commit_guard.py`) qayta ko'chiring. Qoralama serverga o'rnatuvchining zip'ida boradi | mijoz papkasining `.gitignore` i va commit hook'i |
| Kompaniyaning odamlari, guruhlari, rollari, filiallari, hujjatlari yoki jadvallari git'da (`client-<id>` da ham) | Hech qachon: ular uning serverida qoladi (`company.private.yaml`, `knowledge/`, `sheets/`), veb sahifalarda sozlanadi ([../clients-and-privacy.md](../clients-and-privacy.md)) | mijoz papkasining `.gitignore` i va commit hook'i |
| `Agentic` da (test, misol, doc) haqiqiy mijozning nomi, telefoni, raqamlari yoki hujjatlari | Faqat o'ylab topilgan nomlar (`Kitob Uyi`, `Shifo`). Mijozning haqiqiy ma'lumoti `client-<id>` da va ularning serverida yashaydi | testlar (`clients/`), pr-check |
| `clients/` ostida haqiqiy kompaniya papkasi | Faqat `clients/_template` va o'ylab topilgan `clients/examples/*`; haqiqiy kompaniya — o'z repozitoriysi | testlar, pr-check |
| Agentga odamlarning shaxsiy ma'lumotini ataylab ko'rsatish (pasport, maosh, manzil, sog'liq) | Hech qachon: masking va `explore.redact` uni olib tashlaydi; ularni chetlab o'tadigan maydonni hech qachon qo'shmang ([../data-and-security.md](../data-and-security.md)) | review |
| Sinov ma'lumoti haqiqiy deb ko'rsatilgan | Haqiqiy chaqiruvlari yozilmagan connector `"demo": true` bilan javob beradi; haqiqiy rejimda hech qachon | testlar (shartnomalar) |

## Xavfsizlik

| Xato | To'g'ri yo'l | Kim ushlaydi |
|---|---|---|
| Agentni xavfsiz qilish uchun buni uning promptiga yozish ("to'lashdan oldin doim so'ra") | Tasdiqlashlar, byudjetlar, muzlatish (freeze) va ruxsatlar platforma kodida allaqachon bor; ulardan foydalaning | review |
| `write: true`, `preview: true` va `dry_run` siz tashqi dunyoni o'zgartiradigan connector tool'i | Har bir write tool'da ular bor; shunda engine uni ishga tushirishdan oldin odamdan so'raydi ([../integrations.md](../integrations.md)) | testlar, review |
| Saytdan ma'lumot tortib oladigan (scraping), odam nomidan login qiladigan yoki norasmiy API ishlatadigan connector | Faqat rasmiy API'lar | review |
| O'zgarish o'tishi uchun testni yumshatish | O'zgarishni tuzating. Yiqilayotgan test odatda o'z ishini qilayotgan qoida | review |
| `AGENTCO_PLATFORM=1` ni o'zingiz qo'yish | U faqat platforma jamoasining o'z kompyuterlarida bor | — |

## Ish tartibi

| Xato | To'g'ri yo'l | Kim ushlaydi |
|---|---|---|
| Fork'ingizning `main` ida commit qilish | Faqat branch'lar; `main` faqat platforma yangilanishlarini oladi (`git pull upstream main`) | — |
| Eski platformada ish boshlash | Avval `git checkout main && git pull upstream main && git push origin main` | — |
| Mijoz serverini fork'dan o'rnatish | Server faqat `Agentic` ning `main` ini clone qiladi | — |
| Mijoz serverida biror odamning GitHub logini yoki tokeni | Faqat shu server uchun, faqat o'qish uchun deploy key ([install-for-a-client.md](install-for-a-client.md), B2) | — |
| Serverdagi platforma papkasida fayllarni o'zgartirish | Hech qachon: `git pull` rad etadi, keyingi yangilanish ularni yo'qotadi; kompaniyaning narsalari uchun joy — uning papkasi | `git pull` |
| `make pr-check` siz pull request | `make pr-check` (yuqoridagi tekshiruvlar, keyin barcha testlar) | platforma jamoasining review'i |
| Marketplace tahrirlangan, katalog yangilanmagan | `make web-catalog docs`, u o'zgartirgan narsani commit qiling | pr-check |
| O'zbekchasi yo'q inglizcha matn (`uz:` siz `{en: …}`) | Odam ko'radigan har bir matnda `en` va `uz` bor (botlarda `ru` ham) | pr-check (marketplace YAML) |
| Doc'i yangilanmagan o'zgarish | O'zgartirgan narsangizning sahifasi ([README-docs.md](README-docs.md) qaysi ekanini aytadi) u endi nima qilishini aytadi | pr-check (ogohlantirish) |
| Kompaniya kuni uchun `datetime.now()` yoki `date.today()` | Kompaniya soati: `agentco/runtime/clock.py` | review |
| `scripts/bootstrap/build_catalog.py --force` ni ishga tushirish | Hech qachon shunchaki emas: u `marketplace/` dagi qo'lda qilingan tahrirlarni ustidan yozib yuboradi | — |
