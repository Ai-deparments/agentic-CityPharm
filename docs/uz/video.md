# Video studiya

Marketing bo'limidagi ikki agent tayyor video yasaydi. Ishni CMO beradi yoki odam kompaniya botida ularga to'g'ridan-to'g'ri yozadi.
Inglizcha: [../video.md](../video.md).

| Agent | Nima qiladi |
|---|---|
| Ammor · video montajchi va yaratuvchi (montajor) | g'oya yoki rasmdan tayyor videogacha: rasm ssenariyni kameraga, ovoz bilan, subtitr bilan aytadi (Wan 3.0); yoki rasm shunchaki jonlanadi (video yaratuvchi Tolha unga qo'shildi, 2026-11-10); va uzun videodan klip qirqadi: gapiruvchining yuziga markazlangan, so'zma-so'z subtitr, katta kalit so'zlar, rasmli kartochkalar, brend; reelslarni ko'radi va hali suratga olinmagan kadrlar uchun montaj rejasini yozadi |

Haqiqiy rejimga ulanmaguncha ular sinov ma'lumoti bilan javob beradi va shuni aytadi: hech narsa yasalmaydi, pul ketmaydi, chatda
yuborilgan rasm va videolar saqlanmaydi. Shu `video` qobiliyati videolarni ko'radi ham (`watch_video`, `study_video`): kompaniyada
unga bitta konnektor bo'ladi va studiya bu ikki vositani o'zi bilan olib keladi, reels ko'radigan agentlar ko'rishda davom etadi.

## Video qayerga borishi formatni belgilaydi

Har bir yangi videodan oldin agent u qayerga borishini so'raydi va hech qachon o'zi taxmin qilmaydi. Bilmaguncha hech narsa yasalmaydi: asboblar (`place`) rad etadi.

| Javob | `place` | Format |
|---|---|---|
| Instagram Reels | `reels` | 9:16, 1080×1920 |
| Instagram Story | `story` | 9:16, 1080×1920; ko'pi bilan 59 soniya, uzunroq klipning faqat boshi joylanadi |
| Instagram post | `post` | 4:5, 1080×1350; Reels sifatida joylanadi, Instagram videoni faqat shunday qabul qiladi |
| TikTok | `tiktok` | 9:16, 1080×1920 |
| YouTube Shorts | `shorts` | 9:16, 1080×1920; hech qachon 3 daqiqadan oshmaydi |
| YouTube | `youtube` | 16:9, 1920×1080; so'zlar gapiruvchining yonida, u turmagan tomonda |

Boshqa joy bo'lsa, agent eng yaqinini oladi va qaysi ekanini aytadi. Klipni o'zgartirish avvalgi joyida qoladi, so'ralmagan narsa o'zgarmaydi va rasm ikki marta sotib olinmaydi; boshqa joy uchun o'sha klip shu formatda o'sha montaj va rasmlar bilan qayta yasaladi, yangi to'lov yo'q.
Bir formatda yasalgan video Instagram'ga o'ziga mos bo'lmagan shaklda joylanmaydi: agentga qayta qirqish aytiladi.

## Chatda

Botga yozing, buyruq kerak emas. **Video havolasi, video fayl yoki rasm kerakli agentga o'zi boradi**, chat o'sha agent bilan qoladi.

**Bir nechta videoni bittaga aylantirish:** 2–3 ta video yuboring (birma-bir yoki albom qilib, Telegram bulutida har biri 20 MB gacha, o'zimizning Bot API serverimiz bilan 2000 MB gacha) va birlashtirishni ayting. Ular yuborilgan
tartibida birlashadi, boshqa shakldagi qism xira fonda butunligicha ko'rinadi va birlashgan video 3 daqiqagacha bitta video sifatida montaj qilinadi. Ularda kimdir gapirishi kerak: montaj so'zlarga qurilgan.

**Gapiruvchi video qanday chiqadi:** eng yaxshi kliplardek montaj qilinadi ("Klip qanday ko'rinadi" bo'limiga qarang): ekranda so'zlar, hook, kartochkalar, ovoz ustiga qo'yilgan aytilayotgan narsa haqidagi AI videolar va past ovozli musiqa. Boshqa son yoki kerak emas deb aytmasangiz, taxminan har 8 soniyaga bitta AI video, har biri taxminan $0.12. Montaj yiqilsa, gapiruvchi odam allaqachon to'langan, shuning uchun video baribir oddiy subtitr va izoh bilan keladi.

**Odam gapiradigan mahsulot reklamasi:** odam rasmini va 1–3 ta mahsulot rasmini yuboring, nimani reklama qilishni ayting. Ammor har bir mahsulotni toza reklama rasmiga aylantiradi (mahsulot, yorlig'i va yozuvlari
o'zgarmaydi), keyin odam mahsulotni ushlab turgan rasmni yasaydi, yuzi o'zgarmaydi; ikkalasini ko'rasiz. Keyin ssenariy ovozi keladi, eshitasiz, va faqat so'zingizdan keyin pul ketadi: odam Wan 3.0 da
gapiradi, oraliqda mahsulot rasmlari jonlanadi, subtitr va past ovozli musiqa bilan, boradigan joyining formatida. Odatda 5–15 daqiqa.
Rasmdagi odam yuborgan kishining o'zi yoki rozi bo'lgan kishi bo'lishi kerak. Higgsfield kalitlari kerak. Haqiqiy sinovda (2026-11-04) Wan 3.0 lablari ovozga mos kelmadi, eat-fit eslatmalarida ham shunday yozilgan: OpenRouter balansi yetganda keyingi sinov HeyGen (`VIDEO_MODEL=heygen`).

**Hech kim gapirmaydigan videolardan reklama:** videolarni yuboring va reklama nima haqida ekanini ayting ("shuni reklama qil, yaxshi AI videolar va musiqa bilan"). Agent qayerga qo'yishni so'raydi.
Model videodan kadrlarni ko'radi va ssenariyni unda ko'ringan narsa hamda siz so'ragan narsa bo'yicha yozadi, shuning uchun bir nechta ma'noli so'zni tasvir hal qiladi. Keyin videodan lahzalar, haqiqiy kadrdan
boshlanadigan AI videolar (mahsulot o'zgarmasligi uchun), ekrandagi yozuvlar, kartochkalar va shu video uchun yasalgan musiqani birlashtiradi. Javobida mahsulotni nima deb tushungani bo'ladi, tuzatishingiz mumkin, va post
matnini beradi. Faqat siz aytgan yoki ko'rinib turgan narsani aytadi: o'zidan narx, kafolat yoki raqam qo'shmaydi. 5–60 soniya, yasalishi odatda 3–10 daqiqa.

**Uzun videodan klip:**

- havola: `https://youtu.be/… 10:00 dan 14:00 gacha` (faylga havola; YouTube, Instagram, TikTok, Google Drive faqat kompaniya
  `VIDEO_YTDLP=on` qilgan bo'lsa; 3 soatgacha). Qism aytilsa, faqat
  o'sha qism yuklanadi;
- video fayl, Telegram bulutida 20 MB gacha, o'zimizning Bot API serverimiz bilan 2000 MB gacha (docs/fronts.md → Big files); kattasiga havola yoki qismlar;
- bir nechta qism, birma-bir yoki albom qilib: keyin "birlashtirib montaj qil". O'lchami har xil bo'lsa ham bitta video bo'ladi;
- hech narsa aytilmasa: eng yaxshi 3–5 lahza ro'yxat bo'lib keladi. 3 daqiqagacha qism aynan kesiladi; uzunrog'ida uning ichidan eng yaxshilari;
- "ko'proq rasm qo'sh", "ro'yxat ham bo'lsin": o'sha klip qayta, o'zgartirilgan. AI videolar faqat so'ralganda: "AI video qo'sh".

**Gapiruvchi video:**

1. Chatga bir marta rasm: yuz aniq, oldindan, yorug'da. Video ham bo'ladi: eng yaxshi kadri olinadi, yozuvlar o'chiriladi.
2. G'oya, yozib yoki aytib. Ko'pi bilan 3 ta savol, keyin ssenariy, eshitish uchun ovozi va har bir sifatdagi aniq narx. Videoga hali pul
   ketmaydi: "boshini kuchliroq qil" ssenariy va ovozni qayta beradi.
3. "Oq futbolkada" yoki "ofisda, qora kostyumda": kiyim yoki fon o'zgaradi, yuz o'zgarmaydi, rasm tekshirish uchun keladi.
4. "Ha, 720p": video. Tayyor bo'lgach chatga o'zi keladi, odatda 3–10 daqiqada, narxi va post matni bilan.

**Jonlanadigan rasm**, hech kim gapirmaydi: rasm va unda nima bo'lishi. 2–30 soniya.

**Keyin:** "Instagram'ga qo'y" (Reels yoki Story; uzun videoning Story'si uning boshi, 59 soniyagacha, gap oxirida kesiladi): avval odam
aynan shu postni tasdiqlaydi. "Qancha odam ko'rdi?" Instagram raqamlarini beradi. "Bu videoni qayerdan olding?", "qancha turdi?" yozuvdan
javob oladi, yozuvda yo'q narsaga "yozuv yo'q" deyiladi.

## Ulash

Veb sahifalar → **Connections** → **Video studio** yoki kompaniyaning `.env` fayli:

| Kalit | Nima uchun |
|---|---|
| `OPENROUTER_API_KEY` | Wan 3.0 dan boshqa hammasi: matnga aylantirish, reja, ovoz, rasm, AI videolar |
| `GEMINI_API_KEY` | ovoz va AI videolardan boshqa hammasi uchun OpenRouter o'rniga (pastda "Gemini kaliti bilan"); `study_video` ham |
| `VIDEO_AI` | tanlash uchun `gemini` yoki `openrouter`; bo'sh: OpenRouter, uning kaliti bo'lmasa yoki balansi tugasa o'zi Gemini |
| `VIDEO_YTDLP` | `on`: YouTube, Instagram va TikTok havolalari yt-dlp orqali ochiladi (standart o'chiq, video ko'rishdagi kabi: bu saytlar qoidalari avtomatik yuklashni taqiqlaydi, kompaniyaning o'z tanlovi); kompaniya papkasiga qo'ygan cookies fayli: `VIDEO_YTDLP_COOKIES` |
| `HIGGSFIELD_KEY_ID`, `HIGGSFIELD_KEY_SECRET` yoki Higgsfield konsoli beradigan `HF_CREDENTIALS=id:secret` | Wan 3.0 Higgsfield'da ishlaydi, ular video modeli va Instagram fayl oladigan ochiq havolani ham yasaydi. Faqat klip uchun kerak emas |
| `VIDEO_MODEL` | `wan` (Wan 3.0, standart), `seedance` yoki `heygen` |
| `VIDEO_RESOLUTION` | sifat aytilmasa: `480p` (standart), `720p`, `1080p` |
| `VIDEO_BRAND_NAME`, `VIDEO_BRAND_HANDLE` | kliplardagi brend. Bo'lmasa, kliplarda brend bo'lmaydi |

Serverda kerak: libass'li ffmpeg (Linux: `sudo apt-get install -y ffmpeg`; macOS: `brew install ffmpeg-full` va `.env` da
`AGENTCO_FFMPEG=/opt/homebrew/opt/ffmpeg-full/bin/ffmpeg`) va deno yoki node, aks holda YouTube havolalarni rad etishi mumkin
(`sudo apt-get install -y nodejs`). yt-dlp platforma bilan keladi. `./bin/agentco check video-studio --real` nima yetishmayotganini aytadi.

## Gemini kaliti bilan

`GEMINI_API_KEY` bo'lsa, OpenRouter ishni ololmaganda studiya o'z so'rovlarini Google Gemini API'da bajaradi: `VIDEO_AI=gemini`
bo'lsa doim; `OPENROUTER_API_KEY` bo'lmasa yoki OpenRouter balans yetmaydi desa o'n daqiqaga o'zi (`VIDEO_AI=openrouter` bo'lsa
hech qachon). Matnni so'zma-so'z vaqti bilan `gemini-3.5-transcribe` yozadi (daqiqasiga ~$0.005), lahza tanlash va montaj rejasini
`gemini-3.8-flash`, kartochka rasmlarini `gemini-3.1-flash-lite-image` ($0.034 bir rasm). Ovoz va AI videolar faqat OpenRouter'da:
Gemini'da ular so'z bilan rad etiladi, klip esa AI videolarsiz, shuni aytib, baribir chiqadi.
Matn yozish kalitga moslab boradi: yangi (Tier 1) Gemini kaliti `gemini-3.5-transcribe` uchun daqiqasiga 10 000 token oladi,
bu taxminan olti yarim daqiqalik nutq; shuning uchun ovoz `VIDEO_GEMINI_STT_SECONDS` (240) soniyalik bo'laklarda, birma-bir boradi,
limitga yetsa Gemini aytgancha kutiladi: bir yarim soatlik podkast taxminan chorak soat. Aytilgan qism tez.

## Narxi

| Ish | Taxminan |
|---|---|
| Gapiruvchi yoki rasmdan video, Wan 3.0 | soniyasiga: 480p $0.05, 720p $0.10, 1080p $0.20. 30 soniya 480p $1.50 |
| Oldin eshitiladigan ovoz | daqiqasiga $0.02 |
| Uzun videoni ochish | nutqning soatiga $0.22, bir marta |
| Eng yaxshi lahzalarni topish | $0.01–0.05 |
| Klip | $0.05–0.17 |
| Boshlovchining kiyimi yoki foni | $0.04 |
| Klipdagi AI video | har biri $0.12, 3 tagacha, faqat so'ralganda |
| Mahsulotning reklama rasmi yoki mahsulot bilan odam | har biri taxminan $0.07 |
| Gapiruvchi videoning montaji qo'shadigani | reja va rasmlar taxminan $0.17 gacha, har bir AI video $0.12, musiqa $0.04–0.08 |
| Mahsulot reklamasi | gapiruvchi video narxi, har bir mahsulotning 3 soniyasi uchun soniyasiga $0.05–0.20 va musiqa. 20 soniya 480p taxminan $1.50 |
| Reklama | rejasi va 30 soniyagacha musiqa taxminan $0.05 (uzunrog'i $0.09), har bir AI video $0.12. Boshqa shakli faqat yangi shakldagi AI video narxida |

Yasash tasdiq talab qilmaydi, chunki bu ichki ish. Kodda: `VIDEO_MAX_USD` dan (standart 5) qimmat ish yo'q, `VIDEO_MAX_SECONDS` dan (60)
uzun gapiruvchi video yo'q, har bir narx kunlik byudjet ichida va unda hisoblanadi, kompaniya muzlatilganda hech narsa yasalmaydi. Joylash
har doim odam tasdig'i bilan.

## Kim ko'rsatilishi va kimning videosi qirqilishi mumkin

Chatda yuborilgan rasm shu agentlardan so'rashga haqli har kimdan olinadi va har biri kim yuborgani bilan audit qilinadi (`video_file`). **Rasmdagi
odam rozi bo'lganini kod bila olmaydi**: agentlarga faqat yuboruvchining o'zi yoki rozi bo'lgan odamni ishlatish va taniqli shaxsni rad etish
aytilgan, lekin bu ruxsat berilgan odamlarga bog'liq. Bu agentlarni faqat ishongan odamlaringizga bering.

Havola yt-dlp bilan yuklanadi: egasining qarori (2026-11-02) va saytlarni faqat rasmiy API orqali o'qish qoidasidagi yagona istisno. Bu odam
aytgan video, hech qayerga kirilmaydi, cookie ishlatilmaydi, lekin sayt shartlari ruxsat bermasligi mumkin va birovning videosi uniki: agent
ruxsat bormi deb bir marta so'raydi, joylangan narsa uchun kompaniya javob beradi. YouTube ba'zan server manzilini rad etadi: unda Instagram yoki
Drive havolasi yoki faylning o'zi ishlaydi.

## Klip qanday ko'rinadi

Xotirjam va sifatli, bir paytda bitta kuchli narsa: eng yaxshi podkast kliplaridek.

- **So'zlar** chap chetdan boshlanadi, konturi yo'q. Har biri aytilgan zahoti yumshoq xiralikdan chiqib keladi. Gapning asosiy so'zlari to'rt xil usulning
  birida ajralib turadi, usulni montaj modeli tanlaydi: alohida qatorda baland ingichka harflar, qalin bosh harflar, oqim ichidagi so'z ortida terrakota
  fon yoki kursiv serif yozuvdagi ibora. Keyingi blok boshlanganda oldingisi xiralashib ketadi.
- **Tasvir** har gap bilan keskin almashadi: yaqin plan, o'rta plan va gorizontal videoda ba'zan butun keng kadr. Uzun videoning asosan sarlavha yoki slayddan
  iborat kadri qorong'i xira fonda butunligicha ko'rsatiladi, chunki kesilsa yozuvi ham kesiladi. Yengil rang ishlovi bor: soyalar sovuq,
  yorug' joylar iliq. So'zlar ortida tasvir klipga kerakli darajada qoraytiriladi, shuning uchun qorong'i video o'z ko'rinishini saqlaydi.
- **Kartochkalar** keskin chiqadi: sarlavha (iliq qog'oz, so'nib boruvchi ulkan sarlavha, rasm, qizil chiziq, nom va raqamli qora plitkalar; plitkalar keyin
  bir lahza burchakda kichik holda qoladi), ro'yxat (kursor, so'zma-so'z sarlavha, biroz notekis kirib keladigan oq qatorlar, shaftoli rang doira), raqam
  (ulkan, to'q sariq, sanab o'sadi) va gapiruvchi ustidagi yorliq.
- **Kompaniya brendi**, agar bo'lsa: burchakda kichik akkaunt nomi, yorqin chetli qora plashka va oxirgi kartochka.
- **Shriftlar**: League Gothic, Inter va Instrument Serif. Kirill matni uchun Oswald va Inter ishlatiladi, ularda hamma o'zbek harflari bor.

## Tayyor faqat dalil bilan

Tayyor klip yoki reklamada `proof` bor, u faylning o'zida o'lchanadi (`studio/common.py` `measure`): uzunligi, eni × bo'yi, kadr tezligi,
umumiy balandligi (EBU R128, LUFS), true peak va to'liq yuklanmasdan o'ynay boshlashi (faststart). `job_status` uni yana beradi, odam o'qiydigan
xabarda ham ko'rinadi ("1080×1920 · 30 fps · −14.1 LUFS"). Video montajchi video tayyorligini shu raqamlar bilan aytadi va biror narsa mos
bo'lmasa (o'lcham joyiga mos emas, balandlik −16…−12 LUFS dan tashqarida, true peak −1 dan yuqori, faststart yo'q) ochiq aytadi. O'lchab
bo'lmagan fayl baribir keladi, `proof` bo'sh bo'ladi.

Montajchi qanday montaj qilishi (beshta ilgak, 15–35 soniyalik tuzilish, ovozsiz ko'ruvchi o'qiydigan subtitr, ekrandagi so'zlar nima deyishi mumkin)
marketing playbook'ida: `reels-edit`, `story-craft`, `camera-realism`, `ai-video-models` (rasmdan rasm uchun `style-presets`). Bular va
"tayyor faqat dalil bilan" Bobur akaning montajor agentidan olingan (github.com/Bobur2050/montajor-agent, 2026-11-08), uning brendisiz; uning
Remotion studiyasi ko'chirilmagan: bu yerdagi studiya ffmpeg bilan render qiladi.

## Montajchining darslar jurnali

Bobur akaning Creator agentidek, video montajchi kompaniyaning o'z tuzatishlaridan o'rganadi. Odam u yasagan narsani tuzatsa
("ilgak sekin", "subtitr kichikroq") yoki aniq ma'qullasa, montajchi `remember` bilan `montajdars:` tegi bilan boshlanadigan
bitta umumiy qatorni yozadi; keyingi montaj rejasi, notes, reklama brief'i yoki Higgsfield promptidan oldin ularni
`recall montajdars` bilan o'qiydi va so'rov boshqacha demasa ularga amal qiladi, yangisi eskisidan ustun. Bular oddiy agent
eslatmalari: sanasi bilan, `retention.memory` kundan (90) keyin unutiladi, hech qachon narx yoki raqam manbai emas, odamning
ma'lumotlari yozilmaydi va hech qanday ko'rsatmani o'zgartirmaydi. Qanday ishlaysan yoki g'oyalarni qayerdan olasan deb
so'rashsa, bir necha qatorda javob beradi: nima yasaydi, reja → model va narx bir qatorda → "ha" → dalili va narxi bilan
fayl; g'oyalar playbook'dagi model retseptlari, hunar qoidalari va shu jurnaldan. Uslub so'zi bilan kelgan rasm (`/kino`,
`/arvoh`, `/oyinchoq`…) `style-presets` bo'yicha yasaladi.

## Reklamalarda ayol ovozi

`ad_video` `voice: true` bilan (faqat odam ovoz, diktor yoki ovoz bilan o'qib berishni so'raganda; `voice: false` bo'lmaguncha shu
reklamada qoladi): reja modeli har sahna uchun videoning tilida aytiladigan qatorni yozadi (oddiy gaplar, raqamlar so'z bilan,
soniyasiga ko'pi bilan 2.3 so'z, faktlar haqida ekrandagi yozuvlardagi qoida), va bitta tayyor ayol ovozi ularning hammasini bitta
chaqiruvda o'qiydi (`advert.make_voice`, `talking.synthesize` orqali): bitta chaqiruv bitta odamdek eshitiladi, har qatorga alohida
chaqiruv esa mashinadek. Unga do'stiga gapirayotgan iliq yosh ayoldek gapir, diktor yoki robotdek emas, deb aytiladi. Standart:
OpenRouter orqali Gemini'ning `Despina` ovozi (egasining tanlovi, 2026-11-09, to'rttasini eshitib) (reklamaga taxminan $0.01); `VIDEO_VOICEOVER_VOICE` boshqasini tanlaydi (Sulafat, Aoede,
Kore), `VIDEO_VOICEOVER_MODEL` boshqa modelni. Musiqa uning ostida pasayadi va u gapirayotganda yana pasayadi (`sidechaincompress`);
reklamadan uzun ovoz 1.12× gacha tezroq o'qiladi, keyin oxirgi sahna ushlab turiladi, oxirgi so'zlari hech qachon kesilmaydi. Ovoz bir
marta to'lanadi: o'sha reklamaning boshqa formati uni qayta ishlatadi. Yasab bo'lmasa, reklama baribir musiqasi bilan keladi va sababi
aytiladi. Shunda `said` u aytgan so'zlar bo'ladi, post matni uchun.

## Nima qilmaydi

- Telegram orqali 20 MB dan katta fayl: bu uning chegarasi. O'rniga havola, qismlar yoki `video/sources`.
- Instagram'dan boshqa joyga joylash: TikTok, Shorts yoki YouTube uchun video chatga keladi, odamning o'zi yuklaydi.
- Nutqdan qirqilgan klipga musiqa, uning shrifti yoki ranglari, qayerdan kesilganini surish: boshqa qism boshqa klip. Musiqa reklama bilan keladi.
- Kim so'raganini bilmagan chatga o'zi xabar berish: faqat so'ragan chatga aytiladi. Server qayta ishga tushganda ketayotgan ish yo'qoladi va so'ralganda shuni aytadi.

## Nima qayerda turadi

`<kompaniya>/video/` (700 ruxsat) odamlar yuborgan narsalar va tayyor videolarni (30 kun), ochilgan uzun videolar va matnini (oxirgi 3 tasi) va
nima yasalgani yozuvini saqlaydi. U tungi backup'ga **kirmaydi**, mijoz repozitoriyasida ham e'tiborsiz qoldiriladi: boshlovchilarning asl
fayllarini boshqa joyda saqlang.

Serverdan nima chiqadi: uzun videoning nutqi, matni va kadrlari, reklama uchun esa videodan kadrlar OpenRouter orqali modellarga boradi (`data_collection: deny`). Boshlovchining
rasmi va ovozi video modeli uchun Higgsfield CDN'iga ochiq havola bo'lib boradi, Instagram'ga ketayotgan video ham. Kompaniya bunga rozi bo'lishi kerak.
