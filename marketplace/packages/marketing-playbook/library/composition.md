---
title: Composition
for: [smm, montage]
about: "Layout decisions: one focal point, the eye path, white space, the 24 px grid, margins, grouping, weight, breaking the grid once, minimalism."
source: "marketolog skills/designer/composition, adapted; Satori Graphics (layout, eye path, weight, minimal design); Flux Academy (24 px grids); Robin Williams, The Non-Designer's Design Book (CRAP); Josef Müller-Brockmann (grid systems)"
---
# Composition

Two layers. The picture (background, object, light) is the image prompt: focus, white space and the eye path are decided
there, by asking for them. Text, panels and the logo are the text-layer spec (`text-layer`): grid, margins, sizes and
alignment are decided there. The model is never told pixels or grids.

## Rules

**Focus and eye path**
1. **One focal point.** Its height ≥ 50% of the frame (50–80% in a minimal post), inside the central 60%, within 5% of a
   rule-of-thirds line. Contrast with the background at least 3:1; empty space of one element's height around it. In
   the profile grid (which shows the centre) a face stays readable.
2. **Eye path = 2 points + 1 bridge.** Headline in the top 25%, call to action in the bottom-right 25%; between them
   exactly one guide (gaze, hand, the product's axis, a diagonal) pointing at the call to action. Never draw arrows.
3. **White space ≥ 30%** (≥ 40% in a text-heavy post, on one side). Ask for the text zone in the prompt as negative space
   in advance.

**Grid and spacing**
4. **24 px module.** Margins, gutters, panels, line heights: multiples of 24. An element starts on a column edge, never
   in the middle of a gutter.
5. **Margins 72 / 72 / 96 / 72** (top / right / bottom / left) for text and panels; the heavier bottom keeps the layout
   from sinking; the picture may bleed to the edge. Story: text only between y 250 and 1580 (the app's buttons cover the
   rest). The same margins on every carousel slide.
6. **The picture takes ≥ 6 columns (it dominates), the headline is second, everything else 1–2 columns.** Sketch 3
   skeleton variants first; no layout before the picture is chosen.
7. **Alignment: 1 horizontal + at most 2 vertical lines.** A hard left or right edge; centre only as a deliberate choice
   (formal, calm message) and alone; centre + left mixed = error. Every element shares an edge with another; "almost
   aligned" by 2–5 px = error. Trapped white space (a closed white pool between two elements): push an element to the
   edge.
7a. **Proximity: the gap between groups ≥ 2× the gap inside a group.** Inside 24 → between ≥ 48 (72 in a dense post). A
   headline sits close to its own text and far from the block above. All gaps equal = no groups. Picture to text ≥ 24;
   ≥ 48 clear around text over a picture. Squint test: at thumbnail size 3–5 groups; more: merge; 1–2: separate.

**Weight and tempo**
8. **3 levels; headline ≥ 2× subtitle; neighbouring levels ≥ 1.25× apart.** Default post: H1 107 / H2 44 / H3 35 px
   (scale base 44, ratio 1.25, see `typography`); loud ad 104 / 44 / 33 (ratio 1.333); minimal: display 134 / 44 / 35
   with fewer words. At most 2 font families. **The same or clearly different:** 40 vs 46 px is an error, 46 vs 17 is
   intent, or use a different weight or colour role. Contrast has two jobs, attract and order: name the focus first; if
   contrast confuses, reduce it.
9. **Tempo: hit → slow → pause.** The hero takes ≥ 50% of the area; detail text in one zone; the logo apart, with at
   least 10% of its height clear around it.
10. **An answer on the opposite side.** A heavy element (picture, black block, bold headline) on one side gets a light
    answer (small text or empty space) on the other; if the weight stays on one edge, one small element on the opposite
    edge runs off the frame (a bleed). At most one bleed.
11. **Repeated blocks 3+2, not 3+3.** In a carousel the logo, font and colour roles sit in the same place on every slide;
    at least 3 repeated elements (a rule line, the headline font, the number position); a gallery rhythm is not even.
    **Every style is used at least twice, or it is the single deliberate surprise:** a one-off font, colour, line or
    corner radius is repeated or made the only one. Strengthen consistency (a 1 px line becomes 4 px). Repetition is not a
    copy: one motif, 3 variants (size, colour, angle); elements either "hang" from the top or "sit" on the bottom, one of
    the two.

**Breaking and minimalism**
12. **Break exactly one element**: rotated 45° or crossing the grid, at the message point (a discount, a date).
    Everything else exactly on the grid.
13. **Friction in one zone only:** tight leading 0.9, overlap ≤ 15%, a cropped letter, only where attention is highest;
    body text 1.25–1.4.
14. **≤ 5 elements, background + 1 accent colour.** Each element has a one-word job (focus / message / call / brand /
    answer); no job, delete it. Base white or black + one accent, contrast ≥ 7:1; the accent in at most 2 places — in the
    text the hook word and the call to action (`typography` 3), in the picture one object (black outfit + red shoes =
    focus; red everywhere = none). A background picture behind text at 20–40% opacity.

## The grid (for the text-layer spec)
Post 1080×1350 and story 1080×1920 share the horizontal grid: margins 72 left and right, content width 936, 12 columns
of 56 px with 24 px gutters (or 6 of 136). Formulas: `col_x(i) = 72 + 80·i`, `width(n) = 80·n − 24`; six columns:
`col_x(i) = 72 + 160·i`, `width(n) = 160·n − 24`. Line heights round to 24. Logo height ≤ 48, in the bottom margin band
(its baseline at y = H − 72) or top-left. Headline max width 936 (it may run 10–20% over the picture). Story text: y
250–1580.

From a reference take **the structure and the hook**; the person, gaze, clothes and setting come from the brand and are
real. An object held in a hand must look held (contact shadow, fingers around it).

## Reading a reference (one line)
You can analyse only a reference you have seen or that the person described. layout: central / left text + right
object / top text + bottom object / full frame · focus: what, % of frame · path: headline → bridge → call; bridge: gaze,
hand, diagonal, none · levels: headline : subtitle : detail px, number of families · grid: margins, 12 or 6 columns,
multiples of 24? · grouping: groups at thumbnail size, inside/between gap ratio, edge left/right/centre, number of
alignment lines, trapped space, repetition ≥ 3, one-off styles, neighbouring levels ≥ 1.25× · white space: % and side ·
break/bleed: count, where, at the message point? · elements: count, jobless ones, accent in ≤ 2 places?

## Into the prompt
Never pixels, grids or margins. Only:
- Focus: `single focal point, subject filling 60% of frame height, strong tonal contrast, no two elements of similar size`
- Text zone: `subject on the right two-thirds, clean empty left third`
- Eye path: `gaze and body angled toward the lower-right corner, diagonal leading line, empty lower-right area`
- Grouping: `props clustered tightly in one group, wide empty margin, objects share a single left edge, nothing centered`
- Bleed: `a small object cut off by the left edge`. Repetition: `the same geometric motif three times at different scales
  and angles`
- Minimal: `plain seamless background, monochrome palette with one bold red accent, soft even light, no props`; avoid:
  `busy, cluttered, ornaments, texture`

## In the text-layer spec
Positions by column (`col_x`, width) and margins · sizes from one scale by level · gaps 24 inside a group, ≥ 48 between
groups · one alignment · panels (a box, or one rotated sticker) · the logo · a gradient or panel opacity · tight leading
in one zone only · counts: ≤ 5 elements, accent ≤ 2 places. Then the thumbnail look (`design-review`): headline
readable? logo recognisable? one focus? 3–5 groups? no trapped white rectangle? Any no: redo.

## Quick error list
- Two focal points, or the focus under 40% of the height; headline under 1.5× the subtitle.
- Headline and call in the same corner: no path; the gaze points away from the call.
- All margins equal: the layout sinks; three different gaps; an element in a gutter or off the 24 px module.
- Two or more rotated or grid-breaking elements, or two or more bleeds.
- Friction everywhere; headline unreadable at thumbnail size; jobless decoration; 3+ colours; 3+ fonts.
- A background picture at full strength behind text; text covering the face or the product.
- A 3+3 gallery: static; the logo outside the bottom margin band.
- Centre out of habit; centre + left mixed; "almost aligned" (7). Equal gaps; 4 elements in 4 corners (7a).
- Timid contrast, 40 vs 46 px (8); each slide its own font; the accent in 5 places (11, 14).
