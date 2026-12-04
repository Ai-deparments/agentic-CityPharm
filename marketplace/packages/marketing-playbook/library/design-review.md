---
title: Design review
for: [smm, montage]
about: "Judging a design before it goes out: the 15-item checklist, thresholds, format checks, amateur signs, one fix per round, the short report."
source: "marketolog skills/designer/design-review and the designer's report format, adapted; The Futur, Chris Do (carousel critiques); Satori Graphics (micro/macro, amateur signs, pre-mortem)"
---
# Design review

Every design is checked before anyone else sees it: **macro first** (thumbnail size, crops), **then micro** (letters,
sizes). Each item is 0 or 1, measured as the "how" says, never guessed.

## Who can check what
- **From the prompt and the spec** (no eyes needed): the empty zone asked for, no text asked of the model, sizes from
  one scale, ≥ 30 px, ≤ 2 families, contrast computed from the HEX, words and characters final, the logo's size. SMM
  checks these before generating.
- **By eye:** the picture itself. A link is not seeing: look only when the image is actually shown to you. Otherwise
  send the picture to the person with 3–5 short yes/no questions for the items you could not see ("Are the hands and
  fingers natural?", "Does the product look exactly like yours?", "Any stray letters or symbols?") and score only what
  was checked.
- **An item nobody checked is a 0**, not a 1: never write 15/15 over items unseen. The person's answers count as the
  check.

## The checklist
1. **One focal point**, where the reference had it: at thumbnail size the eye lands on the main object first; a
   competing object = 0.
2. **Face and product undamaged:** five fingers, symmetric eyes, natural hands, the label's letters as on the real
   product.
3. **Product colour and shape exact:** side by side with the product photo, the colour looks the same and the outline is
   unchanged.
4. **Room for the text:** the empty zone ≥ 30% of the area before the text goes on, or the text reads at thumbnail size
   after.
5. **Palette: 3 colours + their tints, 1 accent:** a tone outside the brand list = 0; a background that came in with
   other colours is regenerated into the palette.
6. **Light in the reference's mood:** direction · hardness · warmth, all 3 match; 2 of 3 = 0.
7. **Background calm, no artefacts:** no strange or doubled objects, no broken hand; ≤ 3 background objects; no stray
   interface bits (dots, arrows, invented logos), no AI-made letters.
8. **Format and safe zone:** the ratio is the one asked for (1080×1350 / 1080×1080 / 1080×1920 after layout); in the
   grid crop and the story zones the focus and headline stay whole.
9. **Micro-typography:** ’ (no prime), oʻ gʻ right; no cut letters; contrast ≥ 4.5:1 (headline ≥ 3:1) as computed;
   smallest text ≥ 30 px.
10. **The hook kept:** the element that made the reference work (expression, contrast, unusual angle) is in ours too:
    name it.
11. **One slide = one idea, one call = one verb:** body ≤ 3 lines / ≤ 25 words; no filler slide; one command (comment
    OR save OR share).
12. **Type system:** ≤ 2 families; a post ≤ 3 sizes (an inner carousel slide ≤ 2 + one fixed label); ≤ 2 weights per
    family; ≤ 2 text colours + the accent; left-aligned; CAPS only in a headline of ≤ 6 words; body in sentence case.
13. **Template and system stable:** the footer at the same px on every slide; the logo ≤ 4% of the height (≈ 54 px of
    1350); post and story share one HEX set and one font.
14. **Feeling ↔ meaning:** the brief's one feeling word links to colour, type and picture (3 links); the picture shows
    the headline's noun; ≤ 1 trend element.
15. **Realism, our people:** clothes and setting from the brand, not copied from the reference; the gaze to the camera
    or meaningful; an object in a hand looks held (contact shadow, fingers); no empty avatar circles.

**Score = points out of 15.** Not a carousel: items 11 and 13 are judged on the whole post (call, footer, logo).
**12–15 (80%+) — deliver. 9–11 — fix one item, the lowest. 8 or less — the model or the approach is wrong:** back to
`image-models` (most often: no reference given, or the reference only described in words). At most 2 rounds; then give
2 variants and say what is still weak.

## Format checks (by eye, on the final file)
1. **Thumbnail** (the size a post has in the feed): one focus, the headline readable, the logo recognisable. Fails →
   items 1, 4, 13 = 0.
2. **Grid crop:** the profile grid shows the centre (3:4 of a 4:5 post): the focus and headline inside it. Fails → 8 = 0.
3. **Story 9:16:** the headline and call outside the top 250 px, bottom 340 px and right 15%. Fails → 8 = 0.
4. **Logo small** (about 32 px) on white, black and the picture: contrast ≥ 3:1 on all three, the shape recognisable in
   one colour. Fails → 13 = 0.
Name the files `brand-format-topic-vN`.

## Amateur signs (looks like → measure → fix)
- **Locked to one size:** great as a post, headline cut in a story → focus + whole headline in all 3 formats → the 9:16
  safe zone, the headline in the central block.
- **Micro polished, macro unseen:** perfect spacing, no hierarchy → the review didn't start at thumbnail size → macro
  first.
- **Pretty but feelingless:** a clean look that fits any brand → fewer than 3 links to the feeling word → swap the
  neutral element (calm → pastel, rounded; urgent → red, heavy type).
- **Style, not system:** post and story look like two brands → compare their HEX and font lists → no colour outside the
  palette, one family.
- **Palette without backgrounds:** the logo vanishes on black → logo contrast on 3 backgrounds → a light and a dark logo
  file, text on a panel.
- **"Just for today" logo:** small, over a busy photo → not recognisable in one colour at 32 px → a clean zone or a
  panel, height 40–54 px.
- **Trend pile:** glitch + gradient + 3D letters → more than one trend element → keep one.
- **The order taken literally:** "a nice post" with no goal or call → the order says nothing about what it solves → one
  question back to the person; no generation until answered.
**Pre-mortem, 3 questions:** could the message be misread? does the palette work on 3 backgrounds? is the text readable
on a phone (≥ 30 px)? One no: don't deliver.

## The fix — one change
Take the lowest item and change only that ("Same as before, but move the subject to the right third and leave the left
40% empty."). Rewriting everything breaks what worked; keep the same references.
- **Edit:** background, colour, empty space — `creative:generate_image` with the current image's link in
  `reference_urls` + one change + "keep everything else identical" (on a connection that ignores references: the same
  prompt with that one change).
- **Spec:** items 8, 9, 11, 12, 13 — crop, characters, sizes, footer, logo; no generation needed.
- **Regenerate:** only items 1, 2, 6, 7, 10, 15.
Still at 8 or less in round 2: stop, back to `image-models`.

## How a mentor fixes it
- 5 points and notes on one slide (~120 words) → 5 slides of ≤ 25 words; split the content instead of a filler slide.
- CAPS + brush script + 3 sizes + 2 fonts + centred → one font, 2 sizes, left, sentence case; the best slide becomes the
  standard for the rest.
- 3–4 commands in the call + decoration → a face + one verb ("comment below").
- The footer moves 5–10 px, the logo big → a master template: the footer constant, the logo ≤ 4%.
- A background with 4 foreign colours, an object outside the palette → regenerate into 3 colours + tints.
- A clip-art slide in a photo series → one visual language: all photo OR all flat.
- A like icon drawn next to the word "brands"; a prime apostrophe → the picture shows the headline's noun; ’.
- Slides 1–8 stock "stress", slide 9 a diagram + "write to us" → teach the method on 1–8 with examples; value far
  outweighs the pitch.

## The report
To the head, or to the person when they asked for the design itself: for each design — the file and format → the idea in
one line → the on-image words as placed → the score X/15 with the failed items → the prompt in an English code block →
the model that ran and the number of generations. Several variants: one block each and which one you recommend; in
doubt, give 2 and let the person choose. In plain words, in the person's language. When SMM is asked only to prepare a
post, the checks stay inside and the answer is the caption. When the person corrects a design, `remember` the lesson
(what was wrong, the fix) and `recall` it before the next job.
