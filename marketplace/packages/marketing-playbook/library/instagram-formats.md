---
title: Instagram formats
for: [smm, montage]
about: "Instagram sizes and safe zones (feed 4:5, square, story 9:16, ads), the grid crop, 12 carousel rules and how a carousel is made here."
source: "marketolog skills/designer/instagram-formats, adapted; The Futur, Chris Do — Carousel Clinic"
---
# Instagram formats

## Sizes
| Format | Size | Ratio | Note |
|---|---|---|---|
| Feed post (main) | 1080×1350 | 4:5 | takes the most screen; the profile grid crops it to the centre (3:4 in the new grid, 1:1 in the old): keep the focus in the central 60% |
| Square | 1080×1080 | 1:1 | no crop risk, less space |
| Carousel | 1080×1350 × 2–10 | 4:5 | slide 1 = the hook; one template on every slide; 9 = summary, 10 = call to action; use all 10 when there is enough content |
| Story / Reels cover | 1080×1920 | 9:16 | the top 250 px and bottom 340 px are covered by the app; text only in y 250–1580 |
| Reels cover in the feed | 1080×1920 → 4:5 centre | — | the feed shows the 4:5 centre of a Reels cover: the title goes there |
| Meta ad | 1080×1080 / 1080×1350 / 1080×1920 | 1:1 / 4:5 / 9:16 | text on ≤ 20% of the area is recommended (not required, but delivery tends to be cheaper) |

## Safe zones
- Feed 4:5: text at least 72 px from the sides (margins 72 / 72 / 96 / 72); for the grid crop, the focus and headline
  stay in the centre.
- Story: top 250 px and bottom 340 px empty; the right 15% holds the reply and like buttons. A "swipe up" call not in the
  bottom 20%.
- Carousel: hero text on ≤ 50% of the area, 20–30% empty; on slide 1 the picture is cut at the right edge (a "more →"
  cue).
- Whoever lays it out checks the grid crop and the story zones before delivery (`design-review`).

## Carousel rules
1. **Hook = a result, an objection or a time + a number.** A promise ("7 ways…"), ≤ 8 words, one size. Write 10
   variants, pick one. A question hook gets rewritten into a promise (a question works only in a static ad that names the
   audience's pain).
2. **One slide = one idea.** ≤ 25 words a slide (hero ≤ 8, call ≤ 15); two paragraphs = error. Heavy slides only after
   slide 5. The hook and slide 2 never repeat the same sentence.
3. **2 sizes per inner slide + one fixed small label; ≤ 4 sizes across the carousel; 1–2 families.** Hero ≥ 2× body.
   Weights at least 2 steps apart (Regular → Bold). Build the template from the slide with the LONGEST text.
4. **One alignment, one position.** Everything left-aligned. Icon, number, signature, arrow: the same coordinates on
   every slide (±0 px). A speech-bubble tail always on the same side.
5. **Breathing room.** Leading ≥ 1.2; the hero word or object never touches the edge. Don't enlarge "because it reads
   big on a phone".
6. **One visual language.** One palette (≤ 3 colours), one picture style (all photo OR all flat). No new texture or
   colour on slides 8–9. A stock look is rejected.
7. **Seams match to the HEX.** When the background runs across slides, the colour at the border is exactly the same:
   one wide background cut into slides, or flat colours in the spec. A line or wave running across slides is a strong
   connector.
8. **One "more" cue, in one place.** A thin chevron bottom-right; on the last slide it points to the comments.
9. **Bookend.** Slide 9 = a summary list (3–5 points answering the hook). If it doesn't answer the hook, rewrite slide 9.
10. **One call to action.** Slide 10 = one action (comment OR share). A sales or download call only after 5+ useful
    posts. The call slide uses the same template and is the most beautiful one.
11. **Template words never reach the text** ("home stretch", "summary slide"…). Portraits only of the company's own
    people (from their real photos, with consent), all faces in one quality.
12. **Clean text.** ’ (not a prime), “ ” quotes, spelling checked, contrast ≥ 4.5:1 (no white text on light yellow): typed
    right in the spec, checked in the final file.

## Making a carousel here
1. **Text:** the slide texts come from the copywriter or the content plan; if you write the hook, 10 variants → 1. Count
   the words on each slide (over 25 → shorten); 9 answers the hook, 10 has one call.
2. **Template:** from the longest slide decide the levels, positions and the arrow's coordinates; the same spec for every
   slide (2 sizes, 1 family, left-aligned, the same arrow x/y). Write it once and list each slide's words under it.
3. **Background**, one of:
   - flat colours set in the spec (no generation; seams exact) — the safest;
   - one wide picture for 2 slides (ratio 16:9, trimmed at the sides to 2160×1350, or 3:2 trimmed top and bottom) or 3
     slides (21:9 → 3240×1350): a calm horizontal background (gradient, horizon, texture), nothing important at the
     seams, cut into 1080×1350 pieces by whoever lays it out;
   - one picture per slide with the same style string, word for word, in every prompt (series chain, `image-prompt`).
4. **Text layer:** whoever lays it out applies the template to every slide.
5. **Check:** every slide — word count, number of sizes, the arrow's position, apostrophes, contrast, safe zone, one
   visual language; the full `design-review` on the cover and one inner slide.

## Into the prompt (carousel background)
Only the background and the hero object go to the model; text, sizes, arrows, numbers, signatures go into the spec.
- Hook slide: `single bold object related to {topic}, cut off at the right edge, flat background, no text`
- Text slide: `subject on the right 40%, left 60% clean solid background`
- Breathing room: `generous negative space, subject at most 50% of the frame, calm uncluttered composition`
- Series: `same palette: #hex, #hex, #hex; same lighting; {flat vector / cinematic photo} style` — identical in all
- Wide background: `seamless extra-wide background, continuous horizontal gradient from #hex to #hex, no objects in the
  middle`
- Portrait (call slide): `bust portrait, 50mm lens look, no wide-angle distortion, soft studio light`, from the real
  person's photo as reference, never a generated face for a real person.

## The generation ratio
Pass `aspect_ratio` to `creative:generate_image`: feed post `4:5` (a model without 4:5 gets `3:4`, cropped to 4:5 in the
layout: keep the subject and its head inside the central 90% of the height); story and Reels cover `9:16`; square
`1:1`; wide carousel background `16:9`, `3:2` or `21:9` + cutting. Which models take which ratio: `image-models`. On a
connection that ignores the ratio, check the result's shape before laying it out.

## Quick error list
- The hook is a question or a description, not a promise (1).
- Two paragraphs, or over 25 words on a slide (2).
- 3 sizes or 2 families on an inner slide; sizes change from slide to slide (3).
- Alignment jumps left ↔ right; the arrow moves (4, 8).
- The hero touches the edge, no breathing room (5).
- A new texture on slides 8–9; the call slide from another world (6, 10).
- A visible line at a background seam (7).
- Three calls; "home stretch" left in the text (10, 11).
- A prime ', typos, white text on light yellow (12).

## How a mentor fixes it
- A line at the background seam → one wide background, the seam colour identical.
- Hook "Why you find writing painful" → "Writing doesn't have to be painful"; write 10 variants.
- Every slide designed separately, sizes and alignment changing → a template from the longest text, left only, one font.
- A crowded frame (phone + texture + giant letters + 2 paragraphs) → shrink, one idea a slide.
- A new texture on slides 8–9, a call slide in another style → one palette, the call in the same template.
- Slide 9 doesn't answer the hook, 3 calls + an ad for a download → bookend, one call, value first.
