---
title: Typography
for: [smm, copywriter, montage]
about: "Text on images: 3 levels, one size scale, hook vs message, one accent, font pairing, amount, leading, tracking, oʻ gʻ, numbers."
source: "marketolog skills/designer/typography, adapted; Ellen Lupton, Thinking with Type; Robert Bringhurst; Robin Williams, The Non-Designer's Design Book; Matthew Butterick, Practical Typography; Google Fonts Knowledge; Satori Graphics"
---
# Typography and visual hierarchy

Hierarchy is 80% in the text layer, 20% in the prompt (the background and the hero). The image model never sets type:
every size, font and character below goes into the text-layer spec (`text-layer`) for whoever lays it out.

## Rules
1. **3 levels (on a 1080 px wide canvas):** H1 hook 72–134 px, H2 explanation 36–48 px, H3 / call to action (price,
   date, @handle) 30–36 px; **H1 ≥ 2× H2** (1.3× = no hierarchy); a pre-head is H3-sized and is not a 4th level. **Floor
   30 px** (1080 px ≈ 390 pt on a phone, 1 pt ≈ 2.77 px; the phone's minimum 11 pt ≈ 30 px): no label, @handle or source
   smaller. Body 42–70 px (a phone's body text, 17 pt ≈ 47 px).
1a. **One size scale:** base × 1.25 (calm) or × 1.333 (loud ad), ≤ 5 steps: 44 → 55 · 69 · 86 · 107 · 134, or 44 → 59
   · 78 · 104 · 139. **H1** = the first step ≥ 2× base (107 / 104); **display** = the next (134 / 139); **H2 and body** =
   base (44); **H3 and pre-head** = base ÷ ratio (35 / 33, never below 30). A post uses 3 sizes; a carousel ≤ 4 across all
   slides and ≤ 2 per inner slide plus one fixed small label. Sizes 40 / 44 / 48 / 52 = no scale.
2. **Hook ≠ message:** the hook (the picture, or ≤ 3 words) takes the top 40%+ of the canvas; the actual message (price,
   date, address, call) sits in the bottom 25% at 30–36 px. When the discount is the hook it is H1, but the date and the
   address still stay at the bottom.
3. **One accent colour, in exactly 2 places:** the hook word and the call to action; the accent ≤ 10% of the area,
   background and picture calm; red or orange on one element only.
4. **3 stops (the eye path):** write `eye path: hook → secondary → finisher` before designing; each stop in a different
   vertical third; two stops in one third = no path.
5. **Start top-left, finish bottom-right:** call to action or @handle in the bottom-right zone (about 270×340 px of
   1080×1350); a top-right call is an error. In stories and Reels (1080×1920) the right 15% holds the app's buttons: the
   finisher goes bottom-left. Exception: a left text column with the product on the right half (`static-ad-formats` 6)
   ends with the call at the bottom of that column.
6. **H1 and H3 differ in ≥ 3 of 6 channels, neighbouring levels in ≥ 2:** size, weight, structure (serif ↔ sans), form
   (CAPS ↔ lower case, roman ↔ italic), direction (90° or slanted: one element only), colour. A single channel is timid.
   Neighbouring sizes ≥ 1.25× apart (40 vs 46 = error, 46 vs 17 = intent) or a different weight or colour role.
7. **≤ 2 font families:** one display + one working; H1 ExtraBold/Black, H2 Regular/Medium, H3 Bold + CAPS.
7a. **Pairing: concord, conflict, contrast.** Concord = one family or superfamily (safe). Conflict = similar but
   different (two sans, two oldstyle, two slabs): always wrong. Contrast = two different categories: the goal. Free Google
   Fonts families most layout tools have:
   - sans: Inter, Manrope, Rubik, Nunito (rounded); Inter + Manrope = conflict
   - condensed sans: Oswald, Bebas Neue (display only; Bebas Neue has no Cyrillic and no ʻ)
   - modern serif: Playfair Display (display, premium) · slab serif: Roboto Slab (display, tech)
   - oldstyle serif: EB Garamond (editorial, calm) · script: Lobster (≤ 3 words, display only)
   H1 and body from different categories. The brand's own font (from the brand kit in the company's documents) replaces
   the display or the working family. Arial / Helvetica / Times are an unconsidered default. A pairing "looks wrong": find
   the similarity and change one category. Check in the layout tool that the chosen font has the needed letters
   (Cyrillic, ʻ).
8. **White space ≥ 30% of the canvas:** around every text block at least its own height (H1 → ≥ 1× H1 around it);
   margins 72 / 72 / 96 / 72, text width ≤ 936; text never touches the hero object.
9. **Text amount:** a post ≤ 40 words, H1 ≤ 3 lines (ideally 1–2), body ≤ 3 lines of **30–45 characters** (aim 42; if
   it overflows, narrow the box, never shrink the size); an H1 line ≤ 18 characters. Over 40 words = a carousel (cover:
   levels 1+2; inner slides 2+3; last 3 + call).
10. **Leading follows line length:** H1 1.0–1.2 (0.95 only for ≤ 2-line CAPS, so ascenders and descenders don't
    collide); body of ≤ 30 characters 1.20–1.25, 40+ characters 1.35–1.45 (a long line at 1.2 or a short one at 1.5 =
    error); H3 / call 1.3; Uzbek with apostrophes +0.05; a large x-height or bold sans needs more.
10a. **Tracking in %:** CAPS +5…+12% (32 px → +2…+4 px, 44 → +2…+5, 96 → +5…+11); lower-case body 0; negative only at
    80 px and above: −2…−4%. If another letter fits in between, it is too wide. Kerning on; still look at TA / AV / Yo.
11. **Contrast ≥ 4.5:1, ≥ 3:1 from 48 px:** over a picture, a gradient 0.45–0.60 from the text side (phones are read in
    daylight) or a panel at 0.85–0.95 opacity. Compute it from the two HEX values (`text-layer`): text over an unknown
    photo cannot be measured, so it always sits on a panel, a gradient or a flat zone of a known colour.
12. **Numbers, punctuation, apostrophes:** prices and columns in tabular lining figures; body proportional; next to CAPS
    lining only; a currency sign 0.6× the number's size. Nothing fixes characters for you: type them right in the spec —
    **oʻ gʻ** with U+02BB (where the font lacks it — reported for Manrope, Rubik, Roboto Slab, Bebas Neue — use ‘ U+2018);
    ’ inside words (ma’no, Instagram’da); “ ” quotes (« » in Cyrillic); an en dash in ranges (10–12, 2025–2026; phone
    numbers keep hyphens); " - " becomes an em dash —; ... becomes …; thousands kept together with a non-breaking space
    (1 200 000). After a word ending in o or g, a suffix takes ’ (blog’da), never ʻ. A cropped letter scores zero;
    nothing leaves the safe zone.

## Reading a reference
For a reference you have seen or that was described: chain (where the hook, the intrigue and the message are) · colour
path (accent position, %) · eye path (3 stops in different thirds, ends bottom-right?) · pointing (where the hero looks)
· groups (odd or even) · channels (H1 vs H3 differences, neighbours ≥ 1.25×?) · type (families, pairing kind, H1 : H2) ·
measures (body px, anything under 30 px, scale ratio, characters per line, leading, tracking, ’ “ ” ʻ, tabular figures?).

## Into the prompt
Only the background and the hero, never text:
- Hook: `hero subject in upper 60%, empty lower third` · colour path: `muted background, one object in vivid {accent}` ·
  pointing: `gaze toward the {text side}`, at 30–60°.
- Odd group: `three products, the middle one 1.5x larger` · white space: `generous negative space, nothing touching the
  edges` · zones: `image top, flat solid bottom third` (≤ 3 zones) · centre: `subject centered, empty lower-right corner`.

## In the text-layer spec
Blocks in reading order; the order is the hierarchy.
- Scale: base 44, ratio 1.25 (or 1.333 for a loud ad).
- H1: 107 (or display 134), ExtraBold/Black, the hook word in the accent HEX; lower case: leading 1.05, tracking −3%;
  CAPS: leading 1.0, tracking +6…+10%; width ≤ 936.
- Pre-head (optional, above H1): 35, Regular, white at 70%.
- H2 / body: 44, Regular/Medium, leading 1.25 (≤ 30 characters) or 1.4 (40+), tracking 0, ≤ 42 characters a line, gap 24.
- H3 / call / @handle: 35, Bold, accent HEX, CAPS, tracking +3, bottom-right (stories: bottom-left), gap 48.
- Overlay: a gradient from the bottom at 0.5, or a panel behind one block; logo height 48 (≤ 4% of the canvas height),
  top-left.
- Pairings: tech — Roboto Slab Bold + Inter; premium — Playfair Display Black + Inter; friendly — Lobster (≤ 3 words) +
  Nunito; loud ad — Oswald or Bebas Neue CAPS + Inter (two sans only with CAPS, ≥ 2.5× size and a colour difference);
  editorial — EB Garamond + Inter. An Uzbek headline with oʻ gʻ in a loud ad: Oswald (Bebas Neue lacks ʻ).
- Final look: the 3 block centres in different thirds, the accent on 2 elements, ≥ 30% white space, body ≥ 42 and
  nothing under 30 px, lines ≤ 42 characters, ʻ visible, en dashes in ranges, no cropped letters.

## Quick error list
- Hook and message in one element (price + date inside the headline) (2) · the accent in 3+ places or nowhere (3) · a
  top-right call (5).
- H1 and H3 differ only in size (6) · a third font, or H1 = 1.3× H2 (1, 7).
- Under 30% white space, text touching the picture (8) · 5+ body lines or 40+ words (9) · a gradient of 0.3 (11).
- Straight quotes, a hyphen in 2025-2026, a proportional price column (12).
- Labels at 24–28 px; sizes 40/44/48/52 without a scale; 44 px body with 50+ characters a line (1, 1a, 9).
- CAPS with tracking 0, or lower-case body with +3 (10a).
- Two sans or two serifs (conflict); a decorative font on more than 3 words; body text in CAPS (7a).
- Neighbouring 40 vs 46 px; bold + italic + colour + underline at once (6).
