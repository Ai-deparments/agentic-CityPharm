# Agent Company'ni mijozga o'rnatish

AI kompaniyani mijoz serveriga o'rnatadigan odam uchun qadamma-qadam qo'llanma. **Dasturlash bilish shart emas**:
serverda shu sahifadan uchta qatorni qo'yasiz, qolgan hammasi o'z brauzeringizdagi sozlash sahifasida tugmalarni bosish.
English: [../install-for-a-client.md](../install-for-a-client.md).

Oxirida mijozning o'z serverida o'z AI kompaniyasi bo'ladi: egasi va xodimlari Telegram botga yozadi, AI bo'limlar javob
beradi, hammasi mijozning o'z bazasida saqlanadi va har kecha zaxiralanadi. Egasining veb sahifalari ham bo'ladi —
**monitoring**: kim nima so'ragani va unga qanday javob berilgani, kompaniyaning tizimlari, jadvallari, hujjatlari va
bo'limlari. Ular doim ishlaydi, domen bo'lsa esa egasi ularni istalgan joydan, telefondan ham ochadi.

**Vaqt:** taxminan 2 soat ish: 15 daqiqa ofisda, 30 daqiqa serverda, taxminan bir soat mijozning egasi bilan (ularning
ma'lumotlari va veb sahifalar). Mijozni kutish (server, Claude kaliti, to'lov, tizimlarining kalitlari) bunga
qo'shiladi.

## Kim nima qiladi

| Kim | Nima qiladi | Qayerda |
|---|---|---|
| **Litsenziya egasi** (bizning ofis: imzo kalitimiz turgan yagona kompyuter) | mijoz kompaniyasini tayyorlaydi, narxini hisoblaydi, to'lovdan keyin litsenziyani imzolaydi | A qism, bizning kompyuter |
| **O'rnatuvchi** (siz) | serverni ijaraga oladi yoki oladi, o'rnatadi, Telegramni ulaydi, egasiga topshiradi | B, C, D qismlar, mijoz serveri |
| **Mijozning egasi** | pastdagi ro'yxatdagi narsalarni beradi, Telegramini ulaydi, xodimlarini taklif qiladi, veb sahifalarni oladi | C qism |

## Ro'yxat: boshlashdan oldin shularni oling

| Nima | Kimdan | Izoh |
|---|---|---|
| Kompaniya nomi, biznes nima qilishi, filiallari | mijoz | 2-3 gap: nima sotadi, qayerda, nima qiynaydi |
| Qaysi bo'limlarni sotib olgani | taklif (A qism) | masalan HR, ta'minot, marketing |
| **Server** | ijaraga oling (yoki mijoz beradi) | Ubuntu **24.04 LTS** (22.04 ham bo'ladi), 2 CPU, **4 GB RAM**, 40 GB disk, internet. **O'zbekistonda** ijaraga oling: shaxsiy ma'lumotlar qonuni fuqarolar ma'lumotlarini mamlakat ichida saqlashni talab qiladi (shubha bo'lsa mijoz bilan tekshiring). Sizga beriladi: serverning **IP manzili**, **foydalanuvchi nomi** (ko'pincha `root`) va **parol** yoki kalit. **Ikki server** (ma'lumot ularnikida, kod bizda): avval [two-servers.md](two-servers.md) |
| **Claude API kaliti** | mijozning o'z Anthropic akkaunti (yoki bizniki, agar foydalanishni qayta sotsak) | console.anthropic.com → API keys → Create key. Har mijozga bitta kalit. Yangi kalit eng past chegaradan boshlanadi (daqiqasiga taxminan 50 ta so'rov): haqiqiy xodimlar ishlatishidan oldin keyingi darajaga o'tish uchun yetarli kredit qo'shing yoki litsenziya egasiga `concurrency: 4` qo'yishni ayting |
| **Telegram bot** | o'zingiz 2 daqiqada yaratasiz | Telegram → @BotFather → `/newbot` → nom (masalan "Acme AI") → `bot` bilan tugaydigan username → **token**ni nusxalang (`123456789:AAH…`) |
| **Egasining Telegrami bor telefoni** | egasi | B qismda egasi o'zini kompaniya egasi sifatida ulash uchun botga bitta xabar yuboradi |
| Tizimlarining kalitlari (BILLZ, MoySklad, hh.uz …) | mijoz | faqat hozir haqiqiy ma'lumot kerak bo'lsa; kalitsiz agentlar sinov ma'lumotlaridan foydalanadi va buni aytadi. C qismda **Ulanishlar** sahifasida ulanadi |
| Ularning **jadvallari** | mijoz | Excel yoki CSV da yuritiladigan savdo, qoldiq, narxlar yoki xarid buyurtmalari, API'li tizimi bo'lmasa: agentlar shulardan javob beradi (C qism, **Jadvallar** sahifasi; [../data.md](../data.md), inglizcha) |
| Ularning **hujjatlari** | mijoz | qoidalar, narxlar ro'yxati, yo'riqnomalar: Word, Excel, PDF, CSV, matn (C qism, **Bilimlar** sahifasi) |
| **Ovoz** (ixtiyoriy) | mijoz | xodimlar ovozli xabar yuborsa: ularni tushunish uchun **OpenRouter** kaliti (openrouter.ai → Settings → API Keys), bot ovoz bilan ham javob berishi uchun boshqa kalit shart emas (`openrouter-tts`), yoki `gemini-tts` uchun **Google AI Studio** kaliti (aistudio.google.com → Get API key). Mijoz ovozli xabarlar va javoblar shu xizmatlarga borishiga rozi bo'ladi ([../voice.md](../voice.md), inglizcha) |
| **API uchun domen** | mijoz | faqat ularning o'z ilovasi (sayt, mobil ilova, CRM) AI kompaniya bilan ishlasa: DNS **A yozuvi** server IP manziliga yo'naltirilgan `api.client.uz` kabi subdomen va hosting provayder firewall'ida ochiq **80 va 443** portlari ([../fronts.md](../fronts.md#on-the-internet-over-https)) |
| **Veb sahifalar uchun domen** | mijoz | faqat egasi veb sahifalarni istalgan joydan, telefondan ham ochmoqchi bo'lsa: DNS **A yozuvi** server IP manziliga yo'naltirilgan boshqa subdomen, masalan `admin.client.uz`, va o'sha 80 va 443 portlari. Usiz sahifalar SSH tunnel orqali ochiladi ([../web-access.md](../web-access.md#always-on-and-at-the-companys-own-address), inglizcha) |

API kalit o'rniga Claude obunasi faqat egasi shuni tanlasa: uning limitlari obunaning o'ziniki, Claude suhbatlardan
o'rganishi esa o'sha akkauntning maxfiylik sozlamasi ([../setup.md](../setup.md#the-claude-subscription-instead-of-an-api-key), inglizcha).
Har bir kalit va tokenni sir saqlang: guruh chatlarga, skrinshotlarga yoki murojaatlarga hech qachon qo'ymang.

---

## A qism — Ofisda (litsenziya egasi), 15 daqiqa

Hammasi imzo kalitimiz turgan kompyuterda, platforma papkasida.

**A1. Mijozning kompaniya papkasini yarating.** Papka nomi `client-` va kompaniyaning qisqa id'si: kichik harflar,
raqamlar va chiziqchalar (`client-acme`, `client-shifo-dorixona`).

```bash
cd ~/Projects/agent-company
./bin/agentco new ~/clients/client-acme
```

U 7 ta qisqa savol beradi: nom, soha (eng yaqinini tanlang), til, biznes nima qilishi, filiallar, mahsulot toifalari,
egasining ismi. Bo'limlar soha shablonidan, ularning tizimlari shablonning odatiy ulagichlaridan keladi (sinov
ma'lumotlari bilan); egasi keyinroq, bot orqali ulanadi. O'rnatish rejasi va `Written …/client-acme/company.yaml`
chiqishi kerak. Filiallar va toifalar shu yerda so'raladi, chunki agentlar har bir filial va toifa uchun nusxalanadi;
bo'limlar, tizimlar va ularning kalitlari keyinroq veb sahifalarda (**Bo'limlar**, **Ulanishlar**) yoki keyingi qadamda
o'zgartiriladi.

**A2. Aynan sotilgan narsani yoqing.** Bo'lim, agent va paketlarni qo'shing yoki olib tashlang:

```bash
./bin/agentco add hr --company ~/clients/client-acme/company.yaml
./bin/agentco remove marketing --company ~/clients/client-acme/company.yaml
./bin/agentco packages --company ~/clients/client-acme       # nima bor, yoqilganlari ● bilan
```

Ovozli xabarlar kerak bo'lsa: company.yaml dagi `voice:` bloki kim ovoz qabul qilishini aytadi, `connectors: speech:
{use: openrouter, mode: real}` uni tushunadi, `answer: voice` va `tts: {use: gemini-tts, mode: real}` esa ovoz bilan
javob beradi ([../voice.md](../voice.md), inglizcha). Kalitlar mijoz serverida kiritiladi (C qism, **Ulanishlar**).

**A3. Tekshiring.** `0 errors` bo'lishi shart. (Litsenziyalar qayta yoqilganda "No license yet" ogohlantirishi bu bosqichda normal.)

```bash
./bin/agentco plan ~/clients/client-acme
```

**A4. Narxini hisoblang.** Mijozga yuboriladigan taklif yoziladi: uning papkasida `quotes/Q-acme-<sana>.md`.

```bash
./bin/agentco quote --company ~/clients/client-acme
```

Birinchi marta u namunadan bizning narxlar ro'yxatimizni `~/.agentco-vendor/vendor.yaml` da yaratadi: u yerga haqiqiy
narxlarimiz va aloqa ma'lumotimizni yozing va `example: true` qatorini o'chiring ([../licenses.md](../licenses.md)).

**A5. O'tkazib yuboring: litsenziyalar o'chirilgan** (2026-10-20 dan, [licenses.md](../licenses.md)). Kompaniya litsenziyasiz o'rnatiladi va ishlaydi. Quyidagi qadamlar ular qayta yoqiladigan kun uchun qoldirilgan.

*(Yoqilganda) To'lovdan keyin: litsenziyani imzolang.* U aynan yoqilgan narsani, to'langan oylar uchun qamrab oladi.

```bash
./bin/agentco license issue --company ~/clients/client-acme --months 12
```

`License acme-… for Acme: valid until …` chiqadi va papkada `license.json` paydo bo'ladi.

**A6. O'rnatuvchi uchun kompaniya faylini tayyorlang.**

```bash
cd ~/clients && zip -r client-acme.zip client-acme
```

Platformaning o'zi zip qilinmaydi: bizning server uni GitHub'dan oladi (B2–B3), har doim `Agentic`'ning `main`
tarmog'idan, ya'ni platforma jamoasi chiqargan versiyani. **Mijozning o'z kompyuterida** (ular o'z joyida, kechayu
kunduz yoniq turadigan kompyuterda xohlasa; Ubuntu yoki macOS, Windows emas) git umuman bo'lmaydi: platforma jamoasi
`make template` ni ham ishga tushiradi, u faqat commit qilingan fayllardan, tarixsiz va ichki eslatmalarimizsiz
`../agent-company-v<versiya>.zip` yasaydi. Zip'da parol yo'q, lekin bu mijozning maxfiy ma'lumoti: guruh orqali
emas, to'g'ridan-to'g'ri yuboring.

---

## B qism — Mijoz serverida (o'rnatuvchi), 30 daqiqa

**B1. Serverga sozlash sahifasining tunneli bilan ulaning.** (`SERVER_IP` o'rniga server manzilini yozing.)

```bash
ssh -L 8200:127.0.0.1:8200 root@SERVER_IP
```

U server parolini so'raydi. Endi buyruq yoziladigan qatorda server nomi ko'rinadi: yozgan hamma narsangiz serverda
bajariladi. `-L 8200:127.0.0.1:8200` qismi serverdagi sozlash sahifasini o'z brauzeringizda, SSH ulanishi ichida
shifrlangan holda ochish imkonini beradi; bu sahifaga boshqa hech kim kira olmaydi. (Termius: hostning **Port
Forwarding** bo'limi → Local, 8200-port → 127.0.0.1:8200.)

**B2. Serverga platformani o'qishga ruxsat bering: deploy key, har bir serverga bir marta.**

```bash
ssh-keygen -t ed25519 -N "" -C "agentic-acme" -f ~/.ssh/agentic && cat ~/.ssh/agentic.pub
```

Chiqqan qatorni (`ssh-ed25519 AAAA… agentic-acme`) platforma jamoasiga yuboring. Ular uni `Ai-deparments/Agentic` →
Settings → Deploy keys → **Add deploy key** ga mijoz id'si nomi bilan qo'shadi, **Allow write access** o'chiq. Bu
kalit shu serverga faqat platformani o'qish imkonini beradi; o'sha sahifada o'chirilsa, server uzib qo'yiladi.
Mijoz serveriga hech qachon biror odamning GitHub logini yoki tokenini qo'ymang.

**B3. Yuklab olish va o'rnatish: bitta qator.**

```bash
git clone -c core.sshCommand="ssh -i ~/.ssh/agentic -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new" git@github.com:Ai-deparments/Agentic.git ~/agent-company && bash ~/agent-company/install.sh --yes --web --lang uz
```

**Mijozning o'z kompyuterida** B2 va clone'ni o'tkazib yuboring: zip'ni u yerga ko'chiring
(`scp agent-company-v*.zip root@SERVER_IP:~/`, yoki Termius/FileZilla bilan sudrab tashlang), keyin
`python3 -m zipfile -e agent-company-v*.zip ~ && bash ~/agent-company/install.sh --yes --web --lang uz`.

U platformani `~/agent-company` ga joylaydi, yetishmayotgan hamma narsani o'rnatadi (PostgreSQL ham: savollariga `--yes`
javob beradi; veb sahifalar tayyor holda keladi, serverda hech narsa yig'ilmaydi) va oxirida shuni chiqaradi:

```
Bu manzilni brauzerda oching:
  http://127.0.0.1:8200/setup#t=…
```

Sahifadan foydalanayotganda bu terminal oynasini yopmang. (`root` emasmisiz? Qator boshiga `sudo ` qo'shing. Serverda
`git` yo'qmi? Avval `apt-get install -y git`.)

**Kompaniya papkasi o'z repozitoriysidan** (bizning serverda, jamoalar uni `client-acme` da qurgan bo'lsa). B3
qatoridan oldin ikkinchi deploy key, bu safar mijoz repozitoriysi uchun (uning jamoasi uni `Ai-deparments/client-acme`
→ Settings → Deploy keys ga qo'shadi, write access o'chiq), keyin clone:

```bash
ssh-keygen -t ed25519 -N "" -C "client-acme" -f ~/.ssh/client && cat ~/.ssh/client.pub
git clone -c core.sshCommand="ssh -i ~/.ssh/client -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new" git@github.com:Ai-deparments/client-acme.git ~/agentco/client-acme
```

Klonda faqat jamoalarning kodi (paketlar, promptlar) bor: `company.yaml` kompaniyaniki va hech qachon git'da
bo'lmaydi, shuning uchun ofisdagi qoralamani bir marta ko'chiring:
`scp client-acme/company.yaml root@SERVER_IP:~/agentco/client-acme/` (u A6 zip'ida ham bor). B3 qatorining oxiriga
`--company ~/agentco/client-acme` qo'shing va sahifada **Kompaniya faylini yuklash** qadamini o'tkazib yuboring.
Shundan keyin sozlamalar faqat shu yerda o'zgartiriladi (`agentco add/remove`, veb sahifalar); kompaniyaning o'z
ma'lumoti (sozlamalar, odamlar, guruhlar, rollar, filiallar, hujjatlar, jadvallar, kalitlar) hech qachon git'ga
qaytmaydi. Jamoalarning keyingi kodini o'rnatish:
`git -C ~/agentco/client-acme pull`, keyin `./bin/agentco plan ~/agentco/client-acme` va
`./bin/agentco restart`: pull bu ma'lumotga hech qachon tegmaydi.

**B4. Brauzeringizda: qolgan hammasi.** Shu manzilni oching (butun qatorni, `#t=` dan keyingi qismi bilan: bu bir
martalik kalit). Sahifa kompaniyani so'raydi:

1. **Kompaniya faylini yuklash** → ofisdan kelgan `client-acme.zip` ni tanlang. Endi sahifada kompaniya va
   **Ishga tushirish** ro'yxati ko'rinadi, keyingi qadam ajratib ko'rsatilgan (litsenziyalar o'chirilgan ekan,
   *Litsenziya* qadami yo'q).
2. **Claude API kaliti → Kalit qo'shish.** Kalitni qo'ying (u yashirin qoladi), keyin dollarda **kunlik chegara**
   (20 dan boshlang). Kalit Anthropic'da o'sha zahoti tekshiriladi.
3. **Telegram bot va egasi → Ulash.** *Ha*, bot tokenini qo'ying. Keyin sahifada *"Endi EGASINING Telegram
   akkauntidan https://t.me/… ni oching va Start bosing"* chiqadi va **QR kod** ko'rinadi: egasi telefon kamerasini unga
   qaratadi, Telegram botni ochadi, u Start bosadi (egasi xonada yo'qmi? **Havolani nusxalash** ni bosing va unga
   yuboring). Sahifa uning ismini ko'rsatadi, siz *Ha* ni bosasiz. Bo'lim guruhlarini ham shu yerda ulash mumkin (yoki
   keyinroq).
4. **Mijoz tizimlari** — bu yerda hech narsa qilinmaydi: sahifa har bir tizimning holatini ko'rsatadi (sinov,
   haqiqiy, kalit yo'q). Ularning kalitlari egasi bilan veb sahifalarda kiritiladi (C qism, **Ulanishlar**), hujjatlari
   ham (**Bilimlar**), bo'limlardagi o'zgarishlar ham (**Bo'limlar**).
5. **Tekshirish va ishga tushirish.** U kompaniya bazasini yaratadi, hammasini tekshiradi, AI'ga birinchi savolni beradi
   (taxminan $0.02), kompaniyani ishga tushiradi va *"Bu server qayta yonganda avtomatik ishga tushsinmi?"* deb so'raydi
   — **Ha** ni bosing. Shu veb sahifalarni ham doim ishlab turadigan qiladi.
6. **Veb sahifalar → Akkauntlarni yaratish.** O'z foydalanuvchi nomingizni, ismingizni va parolni (ikki marta) yozing,
   keyin **Akkauntlarni yaratish**. Sahifa egasining va sizning veb akkauntingizni yaratadi va sizni o'zingiznikida
   kiritadi. Egasining **foydalanuvchi nomi** va **bir martalik paroli** bir marta ko'rsatiladi: ularni C qism uchun
   yozib qo'ying va faqat egasiga bering, hech qachon guruhga yoki skrinshotga emas. **Faqat egasiniki** siznikini
   yaratmaydi (keyin qanday yaratish B6 da).
7. **Veb sahifalar internetda** — faqat veb sahifalar uchun domen bo'lsa (ro'yxatdagi). **Internetga chiqarish**, domenni
   yozing (`admin.client.uz`): sahifa HTTPS sertifikatini o'zi, taxminan bir daqiqada oladi.

Hamma qadamda ✓ bo'lsa, sahifa **Hammasi tayyor** deydi. Yana bir marta **To'liq tekshiruv** ni bosing: har bir qator ✓
bo'lishi kerak, ✗ esa tuzatish yo'li bilan chiqadi. Topshirishdan oldin har bir ✗ tuzatilishi kerak.

**B5. Sahifani yoping.** Terminal oynasida Ctrl+C bosing. Kompaniya ishlashda davom etadi va server qayta yonganda o'zi
ishga tushadi. Veb sahifalar ham: sozlash sahifasini yopganingizdan taxminan 10 soniya o'tib ular o'sha manzilda o'zi
ishlay boshlaydi.

**B6. Veb akkauntlar va keyinroq qaytish.** 6-qadam ikkita veb akkaunt yaratdi:
- **Egasiniki**, sahifa ko'rsatgan bir martalik parol bilan: u faqat birinchi kirishda ishlaydi, keyin egasining o'z
  parolini so'raydi.
- **Sizniki** (owner va **installer** rollari), keyinroq qaytish uchun. Bo'limlar va agentlarni yoqish-o'chirish
  faqat bizning ishimiz: buni faqat installer roli bor akkaunt qiladi (egasining akkaunti Bo'limlar sahifasini ko'radi,
  lekin u yerda hech narsani o'zgartirmaydi; [../web-access.md](../web-access.md#departments-and-agents-are-ours),
  inglizcha). Egasi **Akkauntlar** sahifasida bu rolni bera olmaydi, shu rolli akkauntni o'zgartira, parolini
  tiklay yoki o'chira olmaydi; serverda buni `./bin/agentco users disable ISMINGIZ` qiladi.

Shundan keyin veb sahifalar hammadan kirishni so'raydi va `#t=…` manzili ularni endi ochmaydi. Ular serverda doim
ishlaydi. Keyinroq qaytish uchun (boshqa bot, biror o'zgarish) xuddi o'sha `ssh -L …` qatori bilan
ulaning, **http://127.0.0.1:8200/setup** ni oching va o'z akkauntingiz bilan kiring. Sozlash sahifasi faqat shu usulda
ochiladi: domenda hech qachon.

Biror narsa yetishmasa, serverda, `~/agent-company` ichida:

```bash
./bin/agentco users add ISMINGIZ --name "Ismingiz Familiyangiz" --role owner,installer --temporary   # siznikini, "Faqat egasiniki" bosilgan bo'lsa
./bin/agentco users role ISMINGIZ --role owner,installer        # siznikini, installer roli paydo bo'lishidan oldin o'rnatilgan kompaniyada
./bin/agentco users passwd EGASINING_NOMI --temporary           # egasi uchun yangi bir martalik parol
./bin/agentco users seed                                        # egasinikini, hech qanday akkaunt bo'lmasa
```

2026-10-23 dan oldin o'rnatilgan kompaniyada akkauntingizga admin roli berilgan, egasi va adminlari esa bo'limlarni
yoqib-o'chira olardi. Yangilanishdan keyin ular buni endi qila olmaydi; akkauntingizga ikkinchi qator bilan installer
rolini bering (boshqa papkadan: `--company <papka>`). `./bin/agentco users` har bir akkauntning rollarini ko'rsatadi.

Parol yaratadigan har bir qator uni bir marta chiqaradi.

**Brauzersiz.** Xuddi shu qadamlar terminalda menyu sifatida ham bor. `client-acme.zip` ni ham serverga ko'chiring va
oching: `mkdir -p ~/agentco && python3 -m zipfile -e client-acme.zip ~/agentco`, keyin
`bash ~/agent-company/install.sh --company ~/agentco/client-acme` va menyusiga javob bering: `1` Claude kaliti, `4` →
`1` bot va egasi, `6` tekshirish va ishga tushirish (tizimlar kalitlari va hujjatlar: veb sahifalarda, C qism). Kompaniya ishga tushgach, u egasining veb
foydalanuvchi nomi va bir martalik parolini chiqaradi; siznikini B6 ning birinchi qatori bilan yarating. Veb sahifalar
uchun domen: `4` → `7`. `./bin/agentco status` va `./bin/agentco doctor` tekshiradi.

---

## C qism — Egasiga topshirish, taxminan bir soat

1. **Egasi botga istalgan narsani yozadi** (masalan *"Salom, bugun nima qila olasan?"*). COO javob beradi. `/help`
   qanday ishlashini ko'rsatadi. `/hr …`, `/taminot …` to'g'ridan-to'g'ri bo'limga boradi.
2. **Egasi xodimlarni taklif qiladi** — botda, shaxsiy chatda:
   ```
   /invite Aziz Karimov, Kadrlar menejeri, hr
   ```
   Ya'ni: ism, lavozim va kimdan so'rashi mumkinligi (`hr taminot` kabi bo'limlar, alohida agentlar yoki hammasi uchun
   `hammasi`). Bot bir martalik havola beradi (7 kun amal qiladi); egasi uni Azizga yuboradi, Aziz uni ochib **Start**
   bosadi. Shundan keyin Aziz faqat ruxsat berilgan narsani so'ray oladi.

   **Yoki havolasiz:** odam botda **Start** bosadi (yoki unga biror narsa yozadi); bot unga so'rovi yuborilganini
   aytadi. Monitoring → **Bot foydalanuvchilari** → **Kutayotganlar** da uni @username bo'yicha toping va
   **Ruxsat berish** ni bosing: kompaniyadagi ismi, lavozimi va kimdan so'rashi mumkinligi. Bot unga ruxsat berilganini
   aytadi.
3. **Xodimlarga mijozning o'z so'zlari bilan ayting:** botga yozilgan xabarlar **kompaniya tomonidan saqlanadi va ko'rib
   chiqilishi mumkin**, ularni botdan hech kim o'chira olmaydi (bot buni `/help` da ham aytadi).
4. **Bo'lim guruhlari (ixtiyoriy):** botni xodimlar guruhiga qo'shing, keyin sozlash sahifasida (uni qayta ochish B6 da)
   → **Telegram bot va egasi** → guruhni bo'limiga ulang. Guruhlarda odamlar botni belgilaydi (`@acme_ai_bot …`) va o'sha
   bo'lim rahbari javob beradi.
5. **Veb sahifalar, egasi bilan birga.** Ular uchun domen bo'lsa, **https://admin.client.uz** ni oching (egasining
   telefonida ham). Bo'lmasa, o'z kompyuteringizdan `ssh -L 8200:127.0.0.1:8200 root@SERVER_IP` bilan ulaning va
   **http://127.0.0.1:8200** ni oching. Sahifalar doim ishlaydi: hech qanday buyruq kerak emas (tilni pastdagi
   **O'zbekcha** tugmasi almashtiradi). Egasi B4 dagi foydalanuvchi nomi va bir martalik parol bilan kiradi va o'z
   parolini tanlaydi. Menyuni birga ko'rib chiqing:
   - **Jonli**, **Xodimlar**, **Tahlil**: botga berilgan har bir savol, kim so'ragani, qaysi bo'lim va qanday javob
     bergani, qaysi manbalardan. **Ko'rib chiqing**, **Rad etilgan** va **Xatolar** qayta qarashga arziydiganlarni
     ko'rsatadi.
   - **Ulanishlar**: ularning tizimlari. **Ulash** tizim kalitini so'raydi, **Tekshirish** hech narsa saqlanmasdan oldin
     haqiqiy qatorlarni ko'rsatadi, keyin **Saqlash va haqiqiy ma'lumotga o'tish**. Kalitini bergan har bir tizim uchun
     shunday qiling.
   - **Jadvallar**: savdo, qoldiq, narxlar yoki xarid buyurtmalari uchun ularning Excel yoki CSV fayllari. Sahifa
     ustunlarni taxmin qiladi; **Tekshirish**, keyin **Saqlash va ishlatish**. Keyinchalik yangilab turish uchun faqat
     **Yangi faylni yuklash** kifoya.
   - **Bilimlar**: hujjatlarini tashlang, keyin xodimlari beradigan savol bilan **Agent nimani topadi?** ni sinab ko'ring.
     Yuridik bo'limni sotib olgan bo'lsa: **Kim uchun: Qonunlar** — ular ishlatadigan kodekslar, lex.uz dan saqlangan
     (har bir kodeks bitta fayl, uning nomi bilan: `Mehnat kodeksi.pdf`). Huquqshunos faqat ularga tayanadi, javoblar
     tekshiriladi.
   - **Bo'limlar**: nima yoqilganligi. Ular buni ko'radi, lekin o'zgartira olmaydi: yoqish-o'chirishni siz o'z
     akkauntingiz bilan qilasiz (unda installer roli bor). Hozircha foydalanmaydiganini o'chiring va qayta yoqish
     kerak bo'lsa, sizga murojaat qilishlarini ayting.
   - **Bot foydalanuvchilari**: botga yozgan hamma. Kutayotgan xodimlarga @username bo'yicha ruxsat bering, har biri
     kimdan so'rashini o'zgartiring yoki ruxsatni oling.
   - **Akkauntlar**: rahbarlari uchun veb akkauntlar. **Administrator** o'zgartira oladi; **Kuzatuvchi** faqat ko'radi.

   Har bir sahifa nima qilishi: [../data.md](../data.md), [../departments.md](../departments.md),
   [../web-access.md](../web-access.md) (inglizcha).

   Domen bo'lsa, egasi va u qo'shgan rahbarlar sahifalarni istalgan joydan ochib kiradi. Bo'lmasa, egasi har kuni
   botdan foydalanadi, sahifalarni esa kerak bo'lganda tunnel orqali ochadi. Ikkala holda ham sozlash sahifasi serverda,
   tunnel ortida qoladi.

Tayyor. Mijoz uchun yozib qo'ying: botning username'i, serverning IP manzili va egasining veb foydalanuvchi nomi
(parolni emas).

---

## D qism — Ishlashini ta'minlash

Ko'p narsa doim ishlaydigan veb sahifalarda. `ssh -L 8200:127.0.0.1:8200 root@SERVER_IP` bilan ulaning,
**http://127.0.0.1:8200** ni oching va veb akkauntingiz bilan kiring (B6). **Sozlash sahifasi** `/setup` da,
**monitoring** `/` da. Domenda (`https://admin.client.uz`), bo'lsa, monitoring bor, sozlash sahifasi yo'q. Buyruqlar
serverda, `~/agent-company` ichida bajariladi.

| Vazifa | Sahifalarda | Yoki terminalda |
|---|---|---|
| Hammasi joyidami? | sozlash sahifasi → ro'yxat, keyin **To'liq tekshiruv** | `./bin/agentco status`, `./bin/agentco doctor` |
| Nimadir noto'g'ri: barcha amallarni hozir to'xtatish | egasi botga `/freeze` yozadi (bekor qilish: `/unfreeze`): agentlar javob beradi, lekin hech narsa o'zgartirilmaydi, pul so'ralmaydi va sarflanmaydi ([permissions.md](../permissions.md#freeze-stop-every-action-at-once)) | `./bin/agentco freeze on`, `freeze off` |
| Hozir nima qilyapti? | sozlash sahifasi → **Jurnal** | `./bin/agentco logs -f` (kuzatishni to'xtatish uchun Ctrl+C) |
| Ishga tushirish, to'xtatish, qayta ishga tushirish | sozlash sahifasi → **Bugun** → tegishli tugmalar | `./bin/agentco restart` |
| Zaxira nusxalar | **Avtomatik**, har kecha: baza va kompaniya papkasi, 14 tasi saqlanadi, `~/agentco/client-acme/backups` da. Sozlash sahifasida: **Hozir zaxira olish**, **Eng yangisini tekshirish** (tiklanishini isbotlaydi) | `./bin/agentco backup list`, `./bin/agentco backup check` |
| Zaxiraning boshqa joydagi nusxasi | Bitta diskdagi zaxira disk bilan birga yo'qoladi. Dasturchidan bir marta `backup.copy_command` ni sozlashni so'rang (masalan rclone bilan bulutli xotiraga): [../backups.md](../backups.md) | |
| Litsenziyani uzaytirish | Litsenziyalar o'chirilgan ekan, hech narsa qilinmaydi (A5). Yoqilganda: litsenziya egasi yangisini imzolaydi va `license.json` ni yuboradi: sozlash sahifasi → **Litsenziya → Litsenziyani yuklash…**. Xuddi shu jamoa uchun qayta ishga tushirish shart emas | `./bin/agentco license install license.json` |
| Yana sotib olishadi (bo'lim) | Ofisda: `add` (A2), yangi taklif. Bu yerda: monitoring → **Bo'limlar** (installer akkauntingiz bilan kirib) → uni yoqing → **Qo'llash va qayta ishga tushirish** | `./bin/agentco add …`, `restart` |
| Foydalanilmaydiganini o'chirish (bo'lim yoki bitta agent) | monitoring → **Bo'limlar** → **Qo'llash va qayta ishga tushirish** ([../departments.md](../departments.md)) | `./bin/agentco remove hr.analyst`, `restart` |
| Kalit, kunlik chegara, botni o'zgartirish | sozlash sahifasi → **Claude API kaliti**, **Telegram bot va egasi** | `./bin/agentco setup` → menyu |
| Tizimni ulash (BILLZ, MoySklad, hh.uz …) | monitoring → **Ulanishlar** → **Ulash**, **Tekshirish**, saqlash | `./bin/agentco check billz --real` |
| Ularning Excel yoki CSV fayli ma'lumot sifatida | monitoring → **Jadvallar** ([../data.md](../data.md)) | |
| Kompaniya hujjatlarini qo'shish | monitoring → **Bilimlar** (yoki sozlash sahifasi → **Hujjatlar**), hamma uchun yoki bitta bo'lim uchun | ularni `~/agentco/client-acme/knowledge/` ga ko'chiring |
| Qonun o'zgardi | huquqshunos lex.uz dagi o'zgarishlar ro'yxatini o'qiydi; o'sha kodeksning yangi tahririni lex.uz dan saqlab, qayta qo'shing: monitoring → **Bilimlar** → **Kim uchun: Qonunlar** (eski faylning o'rnini oladi) | uni `~/agentco/client-acme/knowledge/law/` ga ko'chiring |
| Rahbarlar uchun veb akkauntlar | monitoring → **Akkauntlar** → **Akkaunt qo'shish** | `./bin/agentco users add ISM --role viewer --temporary` |
| Yangi xodim botda | u botda Start bosadi; monitoring → **Bot foydalanuvchilari** → **Ruxsat berish** (@username ni tekshiring) | botda `/invite` yoki `./bin/agentco invite ISM --can-ask hr` |
| Kimdir kimdan so'rashini o'zgartirish yoki ruxsatni olish | monitoring → **Bot foydalanuvchilari** → **Ruxsati borlar** → **O'zgartirish** yoki **Ruxsatni olish** | `./bin/agentco people set ISM --can-ask hr`, `./bin/agentco people remove ISM` |
| Kimdir veb parolini unutdi | monitoring → **Akkauntlar** → **Parolni tiklash** | `./bin/agentco users passwd ISM --temporary` |
| Ularning o'z ilovasiga AI kompaniya kerak | sozlash sahifasi → **Qo'shimcha botlar va API → API qo'shish** (kimlar nomidan so'ray olishi), keyin **API ni internetdan ochiq qilish**: domen, HTTPS'ni o'zi sozlaydi | `./bin/agentco front public app --domain api.client.uz` |
| Veb sahifalar istalgan joydan (domen) | sozlash sahifasi → **Veb sahifalar internetda → Internetga chiqarish** | `./bin/agentco ui public --domain admin.client.uz` (`--off` olib tashlaydi) |
| Kim nima so'rayotganini ko'rish | monitoring → **Jonli**, **Xodimlar**, **Tahlil**; noto'g'ri ko'ringanlar uchun **Ko'rib chiqing** | yoki bazani SSH orqali **TablePlus**'da (pastda) |
| Platformani yangilash | platforma jamoasi yangi versiya chiqqanini aytganda: `~/agent-company` ichida `./bin/agentco backup`, `git pull` (mijozning o'z kompyuterida: buning o'rniga yangi zip'ni ko'chirib `~/agent-company` ustiga `unzip -o` qiling), `./install.sh --no-setup`, `./bin/agentco restart`. Baza ishga tushganda avtomatik yangilanadi. Serverdagi `~/agent-company` fayllarini hech qachon o'zgartirmang: `git pull` rad etadi, keyingi yangilanish esa ularni yo'qotadi |

**Suhbatlarni ko'rish (TablePlus):** TablePlus'da → *Create a new connection* → **PostgreSQL** → **Over SSH**:

- *SSH*: serverning IP manzili, foydalanuvchi `root` (yoki sizniki), uning paroli.
- *Database*: hammasi kompaniya sozlamalarining bitta qatorida. Serverda
  `grep DATABASE_URL ~/agentco/client-acme/.env` ni ishga tushiring; u
  `postgresql://agentco_acme:PAROL@127.0.0.1:5432/agentco_acme` ko'rinishida bo'ladi, ya'ni: foydalanuvchi
  `agentco_acme` (`:` dan oldin), parol (`:` va `@` orasida), host `127.0.0.1`, port `5432`, baza `agentco_acme`
  (oxirgi `/` dan keyin). Bu parol sir: uni hech qachon chatga yubormang.
- Shu ulanish uchun faqat o'qish rejimini (safe mode) yoqing.

Keyin **Views** ni oching: `question_answers` (har bir savol javobi yonida), `activity` (oy, bo'lim, agent va xodim
bo'yicha), `flagged_messages` (sababi bilan e'tibor berishga arziydigan so'rovlar). Har birining ma'nosi:
[../conversations.md](../conversations.md#monitoring-what-people-ask-how-it-is-answered-what-looks-wrong).

---

## Biror narsa noto'g'ri bo'lsa

Har doim sozlash sahifasidagi **To'liq tekshiruv** dan (yoki `./bin/agentco doctor` dan) boshlang: u muammoni va uning
tuzatilishini aytadi.

| Ko'ryapsiz | Nima qilish kerak |
|---|---|
| *"Bu kompaniyaning litsenziyasi yo'q, shuning uchun u ishga tushmaydi."* (faqat litsenziyalar qayta yoqilganda) | `license.json` yo'q: uni litsenziya egasidan oling va sozlash sahifasida yuklang (**Litsenziya → Litsenziyani yuklash…**), keyin **Tekshirish va ishga tushirish** |
| Sahifa ochilmayapti: *"This site can't be reached"* | Tunnel yo'q: `ssh -L 8200:127.0.0.1:8200 …` bilan ulaning (B1). Baribir ochilmayaptimi? To'liq tekshiruv (`./bin/agentco doctor`) veb sahifalar ishlayotganini aytadi; `./bin/agentco service install` ularni doim ishlatadi. B3–B5 davomida `agentco setup --web` ishlayotgan oynani yopmang. Sahifada *"Terminalda chiqqan manzilni oching"* bo'lsa: manzilni to'liq, `#t=…` kaliti bilan oching (faqat B4 ning 6-qadamidan oldin) |
| `https://admin.client.uz` ochilmayapti | Domenning A yozuvi serverga yo'naltirilgan, 80 va 443 portlari ochiq bo'lishi kerak: to'liq tekshiruv buni sinaydi. Keyin yana `./bin/agentco ui public --domain admin.client.uz` |
| `https://admin.client.uz` da **Sozlash** yo'q | Ataylab: sozlash sahifasi faqat SSH tunnel orqali, http://127.0.0.1:8200/setup da ochiladi |
| Sahifa foydalanuvchi nomi va parol so'rayapti, `#t=…` manzili endi ishlamayapti | Veb akkauntlar paydo bo'lgach (B4, 6-qadam) bu normal: o'z akkauntingiz bilan kiring. Akkauntingiz yo'qmi? Serverda: `./bin/agentco users add ISM --role owner,installer --temporary` |
| Bo'limlar sahifasida hamma tugmalar o'chiq: "Bo'limlarni o'rnatuvchingiz yoqadi va o'chiradi." | Akkauntda installer roli yo'q (mijozning egasi va adminlarida u hech qachon bo'lmaydi). Bizniki: serverda `./bin/agentco users role BIZNING_AKKAUNT --role owner,installer`, keyin sahifani yangilang |
| *"Juda ko'p noto'g'ri parol. Bu akkaunt 15 daqiqaga bloklandi."* | 15 daqiqa kuting yoki serverda: `./bin/agentco users passwd ISM --temporary` (yangi bir martalik parol) |
| *"Bu akkaunt o'chirilgan. Egasiga murojaat qiling."* | Egasi uni qayta yoqadi: **Akkauntlar** sahifasi → **Yoqish**, yoki serverda `./bin/agentco users enable ISM` |
| Bot kimgadir javob bermayapti | Shaxsiy chatda faqat taklif qilinganlar javob oladi (ataylab shunday). `./bin/agentco people` ni tekshiring; u yerda bo'lmasa, egasi uni taklif qiladi (C qism). Hamma jimmi? Sozlash sahifasi ishlayotganini ko'rsatadi — to'xtagan bo'lsa → **Tekshirish va ishga tushirish** |
| Chatda *"Bugungi AI xarajat chegarasiga yetildi; ish ertaga davom etadi."* | Kunlik xarajat chegarasi tugadi. Oshirish uchun: sozlash sahifasidagi **Claude API kaliti** kunlik chegarani ham so'raydi |
| To'liq tekshiruvda Claude kaliti uchun ✗ | Kalit o'chirilgan yoki akkauntda kredit yo'q: yangi kalit / kredit, keyin sozlash sahifasida **Claude API kaliti** |
| Server qayta yongandan keyin ishlamayapti | `./bin/agentco service install` (avtomatik ishga tushishni yoqadi), keyin `./bin/agentco start` |
| PostgreSQL ishlamayapti | `systemctl start postgresql`, keyin `./bin/agentco restart` |
| Ko'p odam bir vaqtda yozganda javoblar sekin | To'lqinda bu normal: javoblar navbatga turadi. Har kuni takrorlansa, dasturchiga ayting ([../load-testing.md](../load-testing.md)) |
| Boshqa narsa | `./bin/agentco logs` (oxirgi qatorlar nima buzilganini aytadi) va `./bin/agentco doctor` natijasini dasturchiga yuboring — u hech qachon kalit yoki parolni ko'rsatmaydi |

## Bu sahifadagi so'zlar

| So'z | Ma'nosi |
|---|---|
| **Server** | data markazdagi doim ishlab turadigan kompyuter; mijozning AI kompaniyasi shunda yashaydi |
| **SSH** | o'z kompyuteringizdan serverda buyruq yozish usuli (`ssh root@IP`) |
| **SSH tunnel** | ssh qatoridagi `-L 8200:127.0.0.1:8200` qismi: brauzeringiz serverdagi sozlash sahifasiga shifrlangan SSH ulanishi orqali kiradi, boshqa hech kim kira olmaydi |
| **Sozlash sahifasi** | `agentco setup --web` manzilini chiqaradigan sahifa: butun o'rnatish va uni yuritish, tugmalar bilan. Keyin veb sahifalarning `/setup` i, faqat SSH tunnel orqali |
| **Monitoring** | kompaniyaning doim ishlaydigan veb sahifalari (`agentco ui` manzilini chiqaradi): kim nima so'rayotgani, jonli, hamda kompaniyaning ulanishlari, jadvallari, hujjatlari, bo'limlari va veb akkauntlari |
| **Veb akkaunt** | veb sahifalar uchun foydalanuvchi nomi va parol (Telegram uchun emas). Egasiniki sozlash oxirida (B4, 6-qadam) yaratiladi; qolganlarini egasi qo'shadi |
| **Domen**, **HTTPS** | serverga yo'naltirilgan `admin.client.uz` kabi nom; HTTPS — brauzerlar unga shifrlangan holda kiradigan usul, sertifikatni server o'zi oladi |
| **Bir martalik parol** | faqat birinchi kirish uchun parol; keyin sahifa o'z parolingizni so'raydi |
| **Terminal** | buyruqlar yoziladigan oyna (Mac'da Terminal, Windows'da PowerShell) |
| **Platforma papkasi** | `~/agent-company`: bizning dasturimiz, har mijoz uchun bir xil |
| **Kompaniya papkasi** | `~/agentco/client-<id>`: shu mijozning sozlamalari (`company.yaml`), kalitlari (`.env`), hujjatlari, zaxiralari, litsenziyasi |
| **Claude API kaliti** | kompaniyaga Claude'dan (AI) foydalanishga ruxsat beruvchi parol; har bir javob undan ozgina pul sarflaydi |
| **Bot tokeni** | Telegram botning paroli |
| **Litsenziya** | bizning imzolangan faylimiz (`license.json`): mijoz nima uchun va qachongacha to'lagani; 2026-10-20 dan o'chirilgan (A5) |
| **Baza (PostgreSQL)** | har bir xabar, javob va xarajat saqlanadigan joy; har mijozga bitta, uning serverida |
| **Zaxira nusxa** | baza va kompaniya papkasining har kechagi nusxasi, falokatdan keyin tiklash uchun |
