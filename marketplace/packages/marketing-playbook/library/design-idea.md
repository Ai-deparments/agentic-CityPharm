---
title: Design idea
for: [smm, montage]
about: "Start of every design job: the 10-field brief, one element from a reference, 15 idea techniques, the message check, safe/medium/bold."
source: "marketolog skills/designer/design-idea and the designer's method, adapted; Oren John (brief, techniques); Luke Sullivan, Hey Whipple, Squeeze This; Pete Barry, The Advertising Concept Book; Chip & Dan Heath, Made to Stick"
---
# Design idea — brief and concept

Static visuals: feed posts, carousel slides, story and Reels covers, ad creatives, banners. SMM (Zubayr)
finds the idea, writes the image prompt and the text-layer spec, generates the picture with Higgsfield and
publishes it. A reference is raw material; an idea is one technique applied to it. A copy is not an idea.

## The workflow, every design job
1. **Brief** (below): 10 fields from the order, the upstream text and the brand kit.
2. **References:** what the person sent, a post they liked, the niche (`social:competitor_posts`); one card each, exactly
   one element taken.
3. **Idea:** raw concepts first, then 3 passed ideas with 3 different techniques (safe / medium / bold). Asked only for
   ideas: stop here and deliver them.
4. **Format and layout:** `static-ad-formats` (ads, sales posts), `instagram-formats` (sizes, carousels), `composition`,
   `typography`, `color`.
5. **Picture:** `image-prompt` + `image-models`; SMM makes one draft, then refines only the chosen one, one change at a
   time. A text-only design (a letter, a phone-screen imitation, a manifesto) needs no generation: a flat background
   colour in the spec.
6. **Text layer** (`text-layer`): the exact words, fonts, sizes, HEX colours and positions written as a spec; the picture
   itself never carries text.
7. **Check** (`design-review`): score out of 15; 12+ deliver, 9–11 fix the lowest item, 8 or less change the approach;
   at most 2 rounds.
8. **Log:** `remember` the prompt, model, ratio, references, score and the lesson (the design log).

## Before the brief
- Company facts only from its documents: `knowledge:search` for the brand kit (colours with HEX, fonts, logo files,
  photo style, what never to show), the audience, products, prices, red lines. A fact the visual needs and nobody gave
  (price, date, address, the offer, a review) is asked once and `remember`ed, never invented.
- `recall` the design log: past concepts (never repeat one), prompts that worked, the person's corrections. Lasting
  corrections ("always…", "never…") override this library.
- `marketing-playbook:search` with the parts the visual carries (headline, text on the image, call to action, colour).
- The words come from upstream (the copywriter's text, the content plan, the script's first line): keep their meaning,
  facts, numbers, offer and call to action; you may shorten them to fit (headline ≤ 8 words) and say what you shortened.
  A single visual with no upstream text: write only the short on-image words (headline, one line, call to action). Long
  copy (all slide texts, an ad's primary text, a caption) is the copywriter's (Hasan): finish your part and name in one
  line what the copywriter still has to write, so the head (Mahsun) can hand it on.

## Brief — 10 fields
Fill it yourself. An empty style field is not a question: write the most likely choice marked as a guess (in the
answer's language: "taxmin") and list the guesses in one line. Facts (field 5) are never guessed.
1. **Goal:** awareness / sale / repeat purchase / event.
2. **Audience:** who + the situation, one sentence ("people who throw their sneakers into a gym bag").
3. **Insight / pain:** a habit the customer won't admit, in their own words (`social:comments`, audience documents).
4. **One message:** what the picture says without words, ≤ 8 words.
5. **Proof:** 1–3 facts (a feature, the price, a real review, the material) as the company confirmed them.
6. **Tone / aesthetic:** one word: western, gothic, vintage, minimal…
7. **Technique:** one of the 15 below (2 at most), by name.
8. **Assets and ratio:** number of variants; 4:5 / 9:16 / 1:1.
9. **Must / must not:** logo, product colours; no stock people, not the niche's usual format, never a competitor's name
   or logo.
10. **Reference:** 1–2 card ids + "we take X, not Y".

## Reference cards
One card per reference: `ref-N` · source · **layout** (angle, grid, where the text sits) · **focus** (what, % of the
frame) · **palette** (3 HEX) · **light** (source, direction, hardness, warmth) · **hook** (what stops the scroll, one
word) · **why it works** (one line naming one of these fields).
You describe only what you have seen or been told. A link alone is not seeing the picture: when a reference reaches you
only as a link or a name, ask the person in one question what in it they like, and fill the card from their words.

Take **exactly 1 element** (one field) from each card:
1. The field named in "why it works".
2. If that field is the niche's usual look (everybody does it), take the next one.
3. Two references: two different fields (the angle from one, the setting from the other); the same field from both is
   forbidden.
Write it in field 10: `ref-3: layout (top 35% plain zone) — taken; palette, person — not`. The person, clothes and setting
always come from the brand, never from the reference.

## Idea techniques (15)
Applied to the reference element or to a plain product shot. Technique — the step (a known example) — when to use it.
1. **Scale** — the product 5–10× bigger, or tiny (a giant bag carried down a street) — one recognisable shape.
2. **Aesthetic lens** — a famous composition rebuilt in the brand's one-word world (gothic: black, its own type) — the
   tone (field 6) is clear.
3. **Beauty** — an ordinary object made as beautiful as possible with gloss, colour or print (all matte, one thing glossy
   red) — an old, crowded category.
4. **Relocation** — the product in an unexpected setting (a podium in the desert) — familiar product, surprising place.
5. **Collision** — two references: the angle from one, the setting from the other — many references, risk of copying.
6. **Emotional tension** — one feeling: embarrassment, worry, pride — the feeling fits the benefit; never fear about
   health, never shame about people's bodies.
7. **Feature hook** — one unique feature is the whole frame (the zipper opens, the shoe comes out) — a real difference.
8. **Archive** — a number, a timeline, a status ("Sample 2025-003, status, changes") — anticipation before a launch.
9. **World elements** — a sticker or label made once returns in every piece (one date sticker on the invitation, the
   carousel, the post) — always.
10. **Plain truth** — instead of the brief's solution, a truth the customer says themselves (Crocs: ugly but comfortable)
    — the pain (field 3) is clear.
11. **Enemy** — name the thing the product defeats (Allstate's "Mayhem") — the problem is abstract.
12. **The frame without it** — the situation without the product ("Got Milk?": cookies, no milk) — the solution is boring.
13. **Flaw / number 2** — when everyone boasts, admit the flaw or second place (VW "Lemon.", Avis) — the niche shouts
    "No. 1".
14. **What it is NOT** — no picture, a "this is not…" list of ≤ 3 — the product looks like the competitor's.
15. **Visual metaphor** — side by side → merged → replaced, solvable in 3 seconds (a missing puzzle piece) — the
    benefit is invisible.

Another brand's format becomes a brief: our product + our aesthetic + a technique. Techniques 1–9 push the frame, 10–15
find the message: message first, then the frame. To push an idea, write 3 versions, each one word shorter; the third goes.

## The message check (SUCCESs)
Field 4 against six points, 0/1 each; **5/6 or more passes**, otherwise rewrite the message (the technique stays). The
trap is the curse of knowledge: we know it, the customer doesn't.
- **Simple:** one sentence ≤ 10 words; remove it and the post is gone.
- **Unexpected:** a habit broken, or the answer saved for the end.
- **Concrete:** no abstract words; at least one time, number or object ("02:17 — 'Price?' — answered in 9 seconds").
- **Credible:** a number in proportion or one hard case the customer can check; a context-free "98.84%" scores 0.
- **Emotional:** "you" is in it; the benefit, not the feature.
- **Story:** one of three plots (challenge / connection / creativity), problem → path → result, found in a real case.

## Scoring an idea
Nine yes/no questions; **6+ yes passes**, with at least one yes on 8–9; otherwise change the technique (never past 3 ideas).
1. Stands out next to 5 competitors' ads (against the one-sentence niche look)?
2. Half a second: what stops the scroll, in one word (colour / scale / setting / feature / feeling)?
3. Picture without words: remove the text, is the technique still visible?
4. Fits one sentence (at most one "+")?
5. Would the company or a customer share or film it (there is an action: a zipper, a sticker)?
6. Cheap but intentional: one generation + a text layer?
7. Extends: works bigger and elsewhere (post → print → a photo spot)?
8. Concrete: no "effective/premium", at least one time, number or object?
9. Credible: one hard case or a ratio the customer can check?

## The 3-ideas rule
Three ideas, three different techniques (three variants of one technique are forbidden), in this order:
- **Safe** — technique 3, 7, 9 or 15; one step away from the niche look.
- **Medium** — technique 2, 4, 5, 10, 11 or 12; the setting, angle or message changes.
- **Bold** — technique 1, 6, 8, 13 or 14; proposed, but produced only when the person asks for it.
Your role asks for many raw concepts (10+): score them all, show only the three best that passed. Each in two lines:
`N. [technique] the idea in one sentence · stops with: {colour / scale / setting / feature / feeling}` and its score
(`✓✓✓✓✗✓✗✓✓ = 7`, SUCCESs `5/6`). To the person: the idea and what stops the scroll in plain words; scores and
technique names only when asked or for the head.

## Rules
- The brief is full before references or design. Two or more elements from one reference is a copy: redo it.
- An idea without a technique name goes back; one without a one-word half-second answer is not an idea yet.
- Write the niche look in one sentence first ("matte neutral, white background"); every idea goes against it.
- Brand elements (technique 9) are listed in the brief; every idea uses at least one.
- An idea below 6/9 or SUCCESs below 5/6 is never shown.
- One idea = one benefit; two benefits: two ideas. "The best / No. 1 / the future" scores 0; admit (13) instead.
