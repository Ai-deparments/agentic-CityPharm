# The seller and the company's seller guide

The Marketing department's **Seller** (`marketing.seller`, "Sotuvchi (yo'riqnoma bo'yicha)") answers the way the company's
seller would: products, prices, offers, delivery, payment, objections. Everything it knows and every rule it follows is
the company's **seller guide**: ordinary files the company writes and changes. Its prompt says only how to use the
guide, so the company never edits code or the prompt to change what the seller says.

## Switching it on

The seller is off by default. In company.yaml:

```yaml
packages:
  seller-guide: true            # optional settings: {config: {path: seller-guide, max_chars: 30000}}
departments:
  marketing:
    enabled: true
    agents:
      seller: true
```

## The guide

- **Where:** the company folder's `seller-guide/` (the package's `path` setting; an absolute path works too). On the
  Docker install it is a folder of this computer, `SELLER_GUIDE_DIR` in services/company/.env (services/company/README.md).
- **What:** `.md`, `.txt`, `.docx`, `.pdf` (its text layer, not scans), `.xlsx`, `.csv`. Hidden files, README.md and
  links that lead outside the folder are not read.
- **Sections:** every file is a section, and so is every heading inside it (`#`, `##`, `###`; in Word, the heading
  styles). Files are read in name order, so number them: `01-umumiy-qoidalar.md`, `02-mahsulotlar-va-narxlar.docx` …
  The **first file is the general rules** (tone, greetings, what to do when the guide has no answer): it is always
  given in full.
- **Changing it:** save the file. Adding a section is a new heading or a new file; removing one is deleting it. The
  guide is read again at the next question whenever a file's name, size or time changed: no restart.
- **A Word file with no heading styles** (the usual product file) is cut into passages of about 6 000 characters
  (`SPLIT_CHARS`), titled "<file> (2/4)", so the passages closest to the question are given, not the whole file.
- **Brands** (the owner, 2026-11-11: the seller answers by the brand the customer wrote to, from that brand's files
  alone): a top folder named as a brand — its META_BRANDS name, letters and digits compared (`aurora/` for Aurora,
  `vegalab/` for Vega Lab) — holds that brand's own files. A customer who wrote to that brand (its Instagram Direct, or an
  amoCRM chat known by its source: docs/seller-desk.md) gets the files outside the folders and that brand's folder
  only, and the seller is told to answer as that brand's seller and offer only its products; `read`, `search` and
  `sections` see the same. A brand whose folder is there but still empty: the general rules only, and a question about
  a product goes to a manager, never another brand's product. A customer of no known brand (Telegram's one bot), or of
  a brand with no folder, gets every folder. The monitor's `guide` line names the brand folder given.
- **Product cards** (how a company with several brands keeps them: the seller reads Markdown, never
  the brands' Word or PowerPoint files): one `.md` per product in its brand's folder, with a single `#` title (so a card
  is one section) and the lines `**Brend:**`, `**Turi:**`, `**Nima uchun:**` (the problem or need it is for),
  `**Kimga mos:**`, `**Foydasi:**`, `**Asosiy tarkibi:**`, `**Qo'llash:**`, `**Ehtiyot bo'ling:**`,
  `**Kalit so'zlar:**` (the problems as customers write them, in Uzbek and Russian: the guide's word search finds the
  card by them) and `Manba:` (the file it was written from); a `00-<brand>-mahsulotlar.md` lists the brand's cards.
  Every fact on a card comes from the brand's own material; what it does not say is left out.
- **A fictional example** to start from: `marketplace/packages/seller-guide/example/` (a made-up distributor, its
  products and prices). A real company's guide never goes into this repository: it is the company's data.

## How the seller uses it

- The whole guide goes with every question to the seller (and to no other agent), as long as it is at most
  `max_chars` characters (30 000 by default). A longer guide comes as its list of sections, the general rules and the
  sections closest to the question; the seller reads the others with `seller-guide:read` and finds passages with
  `seller-guide:search` (`seller-guide:sections` lists them).
- The copywriter, the targetologist, SMM and the CMO read the company's facts in it (its courses or products, who
  teaches or makes them, prices, offers, objections) with `search` and `read` when they need them; it never goes with
  their every question (config `context_agents`, default the seller). Since 2026-11-25: without it the copywriter wrote
  empty ads, no document of theirs said what the course was.
- `context: rag` (`{config: {context: rag}}`; to spend as few tokens as an exact answer
  needs): every question gets only the files outside the brand folders, each brand's list file (its files named 00…,
  else its first) and the `rag_top` (2) sections closest to the question within `rag_chars` (4 500), only a real match
  (a rare word of the question; none when nothing fits); the seller reads any other card with `seller-guide:read` (its
  number, or the file name the list gives) before it tells the customer what it says. Measured on a real company's guide: a
  question's guide 15–34 thousand characters before, 10–14 thousand with it (and its general files cut from 10 to 7
thousand: what the seller-desk's rules already say is no longer repeated there).
- In both modes a line there only to be found — `**Kalit so'zlar:** …`, `Keywords: …`, `Manba: …`, `Source: …` — is
  searched but never shown (a fifth of a product card). Search reads across alphabets and endings: Uzbek in Cyrillic is
  also read in Latin («қуруқ тери» finds «quruq teri»), a word is also looked for without its usual ending («terim»,
  «кожи»), common words («bormi», «есть») count for nothing, and a word few sections hold counts more than one most of
  them hold.
- Its instructions: the guide is its only source; never invent, round or combine a price, discount, date or promise;
  follow every rule of the guide in every answer; a question the guide does not cover gets one polite line and what
  the guide says to do then (else: a manager will answer). With no guide, it says only that.
- `answers_from: company`: the answer check (decisions/014) holds every number in its answer against what it was given,
  the guide included: a price that is not in the guide is corrected once, then flagged (`answer_unverified`).
- The monitor shows, for each question, that the guide was given (`package:seller-guide` `guide`: full, partial or
  empty, and any file that could not be read) and each section it read.

## Asking it

On the web pages' **/board** (choose "Sotuvchi"), in Telegram through whoever may ask the Marketing department, or
`agentco ask --agent marketing.seller "…"`. People outside `people:` (customers) cannot reach any agent today: a bot answers
only the company's own people (docs/permissions.md).

---

**O'zbekcha qisqacha.** Sotuvchi (`marketing.seller`) faqat kompaniyaning sotuvchi yo'riqnomasidan javob beradi:
`seller-guide/` papkasidagi oddiy fayllar (Word, PDF, Excel, Markdown, matn). Har bir fayl va undagi har bir sarlavha —
bitta bo'lim; fayllar nomi tartibida o'qiladi (01-…, 02-…), birinchi fayl — umumiy qoidalar. Qoida o'zgarsa yoki yangi
bo'lim qo'shilsa, faylni saqlash kifoya: keyingi savoldan ishlaydi, kod ham, prompt ham o'zgarmaydi. Yo'riqnomada yo'q
narsaga sotuvchi javob bermaydi va narxni o'ylab topmaydi (javob tekshiruvi buni kodda ushlaydi).
