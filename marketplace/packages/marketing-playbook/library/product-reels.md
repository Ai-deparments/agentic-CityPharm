---
title: A product advert with a person, no filming
for: [montage, smm]
about: "A product advert from a person's photo and 1–3 product photos: what is needed, the script gate, the order video:product_shot → video:set_presenter → video:voice_sample → video:product_ad, the price before the yes, how the script steers the cards, and what to say with the result."
source: "marketolog skills/montajchi/product-reels, adapted to the video studio"
---
# A product advert with a person, no filming

The owner cannot film every day. From one photo of a person, 1–3 photos of a product and a script, the studio makes a
finished advert: the person holds the product and speaks with lips matched to the voice, the product's pictures come
alive between, with words on screen, cards and quiet music, in the shape of the place it goes. A talking video with no
product in hand is `talking-reels`; footage the company filmed is `reels-assembly`.

## 0. What is needed (check; ask only for what is missing)

- **The place**: always asked, never assumed (your instructions).
- **The person**: a photo sent in this chat or a presenter already in `video:library`; face clear, from the front, in
  good light. It shows only the person who sent it or someone who agreed; never a public figure. Their own voice is
  used when the company put a sample of it on the server (`video:library` → `speakers`, `voice: clone`): the company
  answers for that consent. Otherwise a ready-made voice.
- **The product**: 1–3 clear photos of the real product, sent in the chat.
- **The facts**: only what the company confirmed, in this request or in a script Zubayr wrote from the company's own
  data. A price, discount, size, availability or guarantee nobody confirmed stays out (`reels-edit` → What the words on
  screen may say).
- **The script**: Zubayr's, when Mahsun handed one on: follow it. Otherwise write it yourself, selling with those facts
  alone.

## 1. The script gate — before anything is paid

Fix the form yourself and say in one line what you changed. A change of content (a claim, a fact, the offer) goes back
to whoever gave it: the person, or Zubayr through Mahsun.

| Check | Passes when |
|---|---|
| Length | 20–30 s by default, about 55–80 words at about 2.7 words a second; `video:voice_sample` says `too_long` past the limit. More than 15% over the plan → cut the sentence that adds least; never speed the voice up |
| First sentence | the hook: the problem the product solves, a mistake, a direct question, a number, a comparison (`reels-edit`); never the brand's name or a greeting |
| Body | 2–4 short spoken sentences, one fact each, in terms of what the buyer gets |
| The price | said once, in words, only if confirmed; the studio may put it on a number card, so it must be exact |
| End | one call: write to us, come to the shop, comment a word |
| Form | spoken words only: numbers and units as words, no emojis, no abbreviations except the brand, only commas and full stops |
| Claims | no "guaranteed", "100%", "number one" or "the best" without a dated independent source, no invented statistics, no competitors' names, no cures, diagnoses or dosages |

## 2. The order of the work

1. `video:product_shot` for each product photo (`instruction` in English, such as "a warm kitchen" or "a white
   background"; a short `name`): a clean advertising picture with the product, its label and its words exactly as they
   are. It goes to the person to see. If a picture is all they asked for, stop here.
2. `video:set_presenter` with the person's photo (`file`), `products` (the names `video:product_shot` gave) and a new
   `name`: the same person with the product in hand, the face untouched. It goes to them to check. A wrong hand, a
   changed label or a changed face → say it and make it again before any voice.
3. `video:voice_sample` with the gated script, the `speaker`, a short `title` and the `caption`: the person hears it,
   and it gives the speaking part's price at each quality. Listen for a misread word (a name, a number, a borrowed
   word): respell it as it is said and make the sample once more, before anything else, because the video uses this
   same voice. The words on screen keep the script's own spelling, timed to the voice.
4. Your card: the title, one line on what the video says, the spoken text, its length, and the price at 480p (the
   cheapest) and one better quality, with the product part and the music included (`video:product_ad` with `dry_run`
   gives the total). Wait for their word on the script and the quality: one yes is for this plan only.
5. `video:product_ad` with `draft_id`, `speaker`, `products`, `place`, `resolution`, `scene_prompt` (60–100 English
   words as for a talking video, saying that the person keeps holding the product exactly as in the reference photo),
   `music` only when they asked for a kind, `title` and `caption`. It usually takes 5–15 minutes and comes by itself:
   say so in one line.

## 3. How the script steers the edit

The person carries the advert; each product's picture comes alive for about three seconds, the products together never
more than about a third of it. There are no notes: the studio plans the words on screen and the cards from the script
itself, so write it for them.

- A number said ("ready in four hours") can become a number card: say each number once, clearly.
- Two or three benefits said as a short list ("light, strong and washable") can become a list card.
- The hook's core in 1–3 words becomes the opening title: keep it short and concrete.
- Words, prices and logos are never asked of an image or video model: they are the studio's cards (`reels-edit`).
- `ai_videos` (four seconds of what is said, besides the product's own pictures): empty = 1; more only when the person
  asks; 0 for none.

Since a finished advert cannot be re-edited, settle the words before you pay: a stronger hook is a new script and a new
`video:voice_sample`, which is cheap; a new `video:product_ad` is paid again.

## 4. Check and deliver

- The person's hand and the product as in the picture they approved, the label readable, the lips close to the voice.
  Lip-sync can drift: when it does, say so plainly.
- The proof when the answer carries one (`reels-edit` → Ready only with proof).
- Your answer: the title, the place and its format, what the video says, the price used and where it came from (this
  request, or the company's data in the script), that the speaking person and the voice are AI-made from the photo
  (with their consented voice, if it is a clone), what it cost, and the caption.
- A failure: say why in plain words and what was already paid. The script and the voice are kept, so another try does
  not pay for them again.
- A correction that should last → a `montajdars:` lesson. Publishing only when asked: `video:public_link`, then
  `social:publish_post`, which a person approves; tell them it is AI-made. For paid ads, Zayn (ads) runs it from the
  published post through Mahsun; his campaign is created paused, and switching it on is its own approval.

## For Zubayr (SMM): a product advert's script

- One product: the buyer's problem first, then its 2–4 confirmed facts; a price only as the company confirmed it, with
  the date it was confirmed.
- 55–80 spoken words, the hook sentence first, numbers as words, one call at the end.
- Two or three picture ideas for the product (how it is used, the result): they become `video:product_shot`'s
  instructions.
- The caption: 1–3 short lines, the call, 5–8 hashtags, only what the video says.
