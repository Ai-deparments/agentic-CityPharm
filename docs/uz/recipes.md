# Retseptlar: har bir ish turi, qadamma-qadam

Asl nusxa (ingliz tilida): [../recipes.md](../recipes.md). Farq bo'lsa, o'shanisi to'g'ri. `../` bilan boshlanadigan havolalar inglizcha sahifalarga olib boradi.

Jamoalar va ularning Claude'i uchun. Har bir retsept qadamlarni, nimani o'zgartirishingizni, nimani hech qachon
o'zgartirmasligingizni va qanday tekshirishni aytadi. Retseptda boshqacha yozilmagan bo'lsa, buyruqlar `Agentic`
papkasidan (sizning fork'ingiz) bajariladi; `<id>` — mijozning qisqa id'si, `<x>` — siz yaratayotgan narsa. Qaysi
retsept ekanini bilmaysizmi? Claude'ingizdan so'rang: "bu docs/recipes.md dagi qaysi retsept?" Ularning ortidagi
qoidalar: [../teams.md](../teams.md); odatiy xatolar: [mistakes.md](mistakes.md).

Har bir retsept bir xil tugaydi: pull request'dan oldin `make pr-check` (tekshiruvlar, keyin barcha testlar).

## Platformaning eng yangi versiyasini oling

Har bir vazifadan oldin. Fork o'zini o'zi hech qachon yangilamaydi.

1. `git checkout main && git pull upstream main && git push origin main` (yoki GitHub'da **Sync fork**).
2. Ochiq branch bo'lsa: `git checkout <branch> && git merge main`.

Hech qachon: `main` da commit qilmang. Tekshirish: `make test` hamon o'tadi.

## Yangi mijoz

1. `./bin/agentco new ../client-<id>`: 7 ta savol (nom, shablon, til, tavsif, filiallar, toifalar, egasi). U
   `../client-<id>/` ni yozadi: `company.yaml`, `packages/`, `CLAUDE.md` va kompaniyaning o'z ma'lumotini git'ga
   kiritmaydigan himoyalar.
2. `cd ../client-<id> && git add -A && git commit -m "client-<id>: first plan"` (faqat kod: `company.yaml`
   kompaniyaniki va hech qachon commit qilinmaydi), keyin
   `gh repo create Ai-deparments/client-<id> --private --source . --push`. GitHub'da: Settings → Collaborators and
   teams: jamoadoshlaringiz (Write), `platform` (Read).
3. `company.yaml` ni mijoz sotib olgan narsa bilan to'ldiring: bo'limlar, agentlarning sozlamalari, tizimlar
   ([../departments.md](../departments.md)). Ularning odamlari, har biri kimdan so'rashi mumkinligi, guruhlar, rollar
   va filiallar keyinroq serverning veb sahifalarida sozlanadi ([../permissions.md](../permissions.md),
   [../staff.md](../staff.md)): hech qachon git'da emas.
4. `cd ../Agentic && ./bin/agentco plan ../client-<id>/company.yaml` — birorta xato qolmaguncha.

O'zgartiriladi: faqat `client-<id>/`. Hech qachon: `company.yaml` da kalit, `Agentic` ichida mijoz papkasi, git'da
`company.yaml`, odamlar yoki hujjatlar (qoralama serverga o'rnatuvchining zip'ida boradi; qolgani uning veb
sahifalarida sozlanadi).
Tekshirish: `agentco plan`.

## Bitta mijoz uchun agent xulqini o'zgartirish

Ularning so'zlari, qoidalari, boshqa ism, qattiqroq chegara: hammasi ularning `company.yaml` ida, hech qachon agent
faylida emas.

```yaml
departments:
  savdo:
    agents:
      head:
        persona: Dilnoza                # u ishlatadigan ism
        prompt_extra: "Prices are in UZS; never promise delivery the same day."
        authority: {spend_limit_uzs: 2000000}   # shu summagacha o'zi; undan yuqorisini odam tasdiqlaydi
        schedules: [...]                # o'zining muntazam hisobotlari
        answers_from: company           # company | law | web
```

Uzun qoidalar, narxlar ro'yxati, SOP'lar: serverning **Bilimlar** sahifasida yuklanadigan hujjatlar, hech qachon
git'da emas ([../data.md](../data.md)).
Hech qachon: bitta mijoz uchun `marketplace/departments/…` ni tahrirlamang (har bir mijozniki o'zgarib ketadi).
Tekshirish: `agentco plan`.
(Agentni erkin o'zgartirish uchun uni mijoz loyihasiga nusxalash loyihalangan, lekin hali qurilmagan.)

## Bo'lim yoki agentlarni yoqish va o'chirish

Buni faqat bizning `installer` veb akkauntimiz qiladi: **Bo'limlar** sahifasida yoki terminalda
`./bin/agentco add <department|dept.agent> --company ../client-<id>/company.yaml` (o'chirish uchun `remove`).
Mijozning o'z akkauntlari buni qila olmaydi ([../departments.md](../departments.md)). Tekshirish: `agentco plan`.

## Mahsulotni ulash (POS, CRM, buxgalteriya… kam tanilgani ham)

Bu tizimni boshqa kompaniya ham sotib olishi mumkinmi? Ha → shu retsept. Yo'q → keyingisi.

1. U allaqachon bormi? `ls marketplace/connectors/`, [../integrations.md](../integrations.md) → The systems, one by
   one.
2. `git checkout -b connector-<x>`
3. `./bin/agentco make connector <x> --capability crm --base-url https://api.<x>.com --auth bearer`: sinov javoblari
   allaqachon ishlaydigan tayyor skelet.
4. Claude'ingiz bilan haqiqiy chaqiruvlarni tizim ishlab chiqaruvchisining rasmiy API hujjatlaridan `tools.py` ga
   yozing. Har bir tool o'z shartnomasi (contract) shaklida javob beradi (`marketplace/capabilities/<cap>.yaml`).
   `connector.yaml` ga `EXPLORE` (uning faqat o'qiydigan endpoint'lari) va `env_help` (sozlash sahifasi har bir kalit
   uchun nima so'rashi) qo'shing.
5. Mijozning kaliti kompyuteringizda bo'lganda: `./bin/agentco check <x> --real`. Har bir savol bir marta beriladi.
6. `make web-catalog docs`, keyin `Ai-deparments/Agentic` ga pull request.

O'zgartiriladi: `marketplace/connectors/<x>/` va uning [../integrations.md](../integrations.md) dagi qatori.
Hech qachon: `write: true`, `preview: true` va `dry_run` siz write tool; saytdan ma'lumot tortib olish (scraping) yoki
saytga login qilib kirish; kodda kalit. Tekshirish: `agentco check <x> --real`, `make pr-check`.

## Faqat shu mijozda bor tizimni ulash (ularning o'z ichki API'si)

1. `./bin/agentco make package <id>-<x> --into ../client-<id>/packages`
2. Connector'ni package ichiga qo'ying, `marketplace/packages/spreadsheets/connectors/sheets/` kabi (package
   sozlamalari unga `<ID>_CONFIG` sifatida, kompaniya papkasi `COMPANY_DIR` sifatida yetib boradi).
3. `./bin/agentco add <id>-<x> --company ../client-<id>/company.yaml`

O'zgartiriladi: faqat `client-<id>/packages/`. Tekshirish: `agentco plan`,
`agentco check <x> --real --company ../client-<id>/company.yaml`.

## Hech bir shartnoma qamramaydigan ma'lumot turi (klinika qabullari, transport vositalari…)

1. Avval shartnoma: `marketplace/capabilities/<cap>.yaml`: uning savollari, ularning argumentlari, javob shakllari,
   sinov javoblari, `fresh_hours`. Qo'shni fayldan nusxa oling.
2. Keyin uning uchun connector (yuqoridagi mahsulot retsepti).

Tekshirish: `tests/test_contracts.py` (`make test` ichida) shartnomani va har bir connector javoblarini unga
solishtirib tekshiradi.

## Mavjud bo'limga yangi agent

1. `./bin/agentco make agent <dept>.<x>` (yoki `marketplace/departments/<dept>/agents/` dagi qo'shni agentdan nusxa
   oling).
2. Uning prompti `en` va `uz` da, personasi, rahbari bo'lim boshlig'i bo'lmasa `reports_to`, faqat kerakli tool'lar
   (capability savollari, builtin'lar).
3. `make web-catalog docs`, pull request.

Mijoz uni `departments: {<dept>: {agents: {<x>: on}}}` bilan oladi (agar u odatda yoqilgan bo'lmasa).
Hech qachon: hech bir connector xizmat qilmaydigan capability uchun tool'lar. Tekshirish: `make test` (katalog
tekshiruvi) ([../extending.md](../extending.md)).

## Yangi bo'lim

1. `./bin/agentco make department <x>`: `department.yaml`, `agents/head.yaml`, ishchi agentlar.
2. Mos keladigan soha shablonlarida uni taklif qiling (`marketplace/packs/*.yaml`).
3. `make web-catalog docs`, pull request. ([../extending.md](../extending.md), [../marketplace.md](../marketplace.md))

## Faqat shu mijozga kerak funksiya (ularning hisoboti, bot buyrug'i, kunlik ish, bazadagi o'z jadvallari)

1. `./bin/agentco make package <id>-<x> --into ../client-<id>/packages`
2. `package.yaml` uning tool'larini, sozlamalarini va `features:` ni e'lon qiladi; `provider.py` ularni hook'lar
   bilan amalga oshiradi (tool'lar, muntazam ishlar, bot buyruqlari, bazadagi jadvallar, tasdiqlangan guruhlarga
   xabarlar): [../framework.md](../framework.md).
3. `./bin/agentco add <id>-<x> --company ../client-<id>/company.yaml`

O'zgartiriladi: faqat `client-<id>/packages/`. Ikkinchi mijozga ham kerak bo'lganda: uni birinchi mijozning
qismlarisiz, pull request orqali `marketplace/packages/` ga ko'chiring. Tekshirish: `agentco plan`.

## Har bir mijoz xohlaydigan funksiya

Yuqoridagining o'zi, faqat `./bin/agentco make package <x>` bilan (`marketplace/packages/` ga), branch va pull
request bilan. Uni olib kelishi kerak bo'lgan soha shablonlariga qo'shing (`packs/*.yaml` → `packages:`).

## Mijozning o'z UI'si

Bizning veb sahifalarimiz (`frontend/`) har bir mijoz uchun bir xil: ularni hech qachon bitta mijoz uchun
o'zgartirmang. Mijozning o'z ilovasi, sayti yoki dashboard'i ularning repozitoriysida yashaydi va platforma bilan API
front orqali gaplashadi:

1. `./bin/agentco front add <app> --api --entry cx --reach cx,taminot --label "Website" --company ../client-<id>/company.yaml`
   (kalit o'sha kompaniyaning `.env` iga yoziladi).
2. Ilova kimlar nomidan gapira olishi: o'sha buyruqdagi `--acts-for` yoki `company.yaml` dagi front ostida `acts_for`.
   Internetda: `./bin/agentco front public` (Caddy orqali HTTPS).
3. Ilova API'dan foydalanadi: agentlar, savol berish, suhbatlar, tasdiqlashlar ([../fronts.md](../fronts.md)).

API'da xom biznes raqamlari yo'q; yangi endpoint — yadro o'zgarishi (issue).
(Mijozning bizning veb sahifalarimiz ichidagi o'z sahifalari va vidjetlari loyihalangan, lekin hali qurilmagan.)

## Mijoz serveriga o'rnatish

[Mijozga o'rnatish](install-for-a-client.md) (inglizcha: [../install-for-a-client.md](../install-for-a-client.md)).
Qisqacha: reja platforma jamoasiga; serverda deploy key (uni platforma jamoasi qo'shadi, faqat o'qish uchun),
`Agentic` ni `~/agent-company` ga `git clone`, `install.sh --yes --web`; sozlash sahifasida kompaniya zip'i, kalitlar,
Telegram, ishga tushirish; keyin `./bin/agentco doctor` va egasiga uning veb akkaunti, bot foydalanuvchilari va biznes
sahifasini topshirish. Mijozning o'z kompyuterida (bizning serverimiz emas): git umuman yo'q, clone o'rniga platforma
jamoasining `make template` dan chiqqan zip'i. Hech qachon fork'dan o'rnatmang va hech qachon biror odamning GitHub
logini bilan o'rnatmang.

## Mijoz serverini yangilash

Platforma jamoasi yangi versiya chiqqanini aytganda, serverda `~/agent-company` ichida: `./bin/agentco backup`,
`git pull` (mijozning o'z kompyuterida: yangi zip, papka ustiga `unzip -o`), `./install.sh --no-setup`,
`./bin/agentco restart` (kompaniyalar boshqa joyda yashaydi, ularga tegilmaydi).
Serverdagi `~/agent-company` fayllarini hech qachon o'zgartirmang. Baza ishga tushganda o'zini o'zi yangilaydi
([../setup.md](../setup.md) → Updating the platform).

## Yadroni o'zgartirish kerakdek ko'rinsa

Uni o'zingiz qurmang. `Ai-deparments/Agentic` da issue oching (Issues → New issue):

- Mijozga nima kerak, ularning o'z so'zlari bilan.
- Nega buni package, connector, shartnoma yoki `company.yaml` qila olmaydi.
- Nimalarni sinab ko'rdingiz.

Platforma jamoasi buni har bir mijoz uchun mumkin qiladigan hook, sozlama yoki sahifa bilan javob beradi.

## Pull request'dan oldin

1. `make pr-check`. U platforma fayllarini, kalitlarni, `.env` fayllarni, haqiqiy kompaniya papkalarini va eskirgan
   katalogni rad etadi, o'zbekchasi yo'q inglizcha matn va doc'i yangilanmagan o'zgarishlar haqida ogohlantiradi,
   keyin barcha testlarni ishga tushiradi.
2. `git push -u origin <branch>`, keyin `gh pr create --repo Ai-deparments/Agentic --base main`.
3. Tavsifda: mijoz nima so'ragani, qaysi retsept, qanday tekshirganingiz.
