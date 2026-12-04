---
title: Text-layer spec
for: [smm, copywriter, montage]
about: "Text, price and logo on a picture: the image stays clean; exact words, fonts, sizes, HEX, positions, contrast go in a spec."
source: "marketolog skills/designer/text-layer, rewritten as a written spec; Matthew Butterick, Practical Typography; Google Fonts Knowledge; WCAG 2 contrast ratio; AI Master (image models' text limits)"
---
# Text-layer spec — the two layers

Designers work in two layers: the picture, and the text over it. Image models break letters (Uzbek oʻ gʻ above all),
prices, phone numbers and logos, and nothing here draws text for you. So:

**A clean picture from Higgsfield (no text, an empty zone where the text goes) + a written text-layer spec → whoever
lays it out** (the company's designer or the owner in Canva, Figma, Photoshop or a phone app; a design tool later).

What never goes to the image model: letters, words, numbers, prices, phone numbers, @handles, dates, logos, labels,
stars, buttons, a phone's interface. The prompt asks for `no text, no letters, no logo, no watermark` and names the
empty zone. A picture that came back with stray letters is regenerated clean; laying our text over AI-made text makes
two styles clash.

## What the spec contains
Write it so the person laying it out never has to ask anything and can copy the words as they are:
1. **Canvas:** size in px and ratio (1080×1350 · 4:5, 1080×1080, 1080×1920; `instagram-formats`).
2. **Picture:** its link and how it is cropped (what must stay in frame: "the product's top edge and the face"), or a
   flat background HEX when there is no picture.
3. **Overlay:** a gradient (from which side, its colour HEX, strength 0.45–0.60) or a panel behind a block (HEX,
   opacity 0.85–0.95, corner radius, inner padding in multiples of 24).
4. **Blocks in reading order**, each with: role (pre-head / H1 / H2 / body / H3 / call / label) · **the exact words** in
   quotes, final characters · font family + weight · size px (from one scale, `typography` 1a) · line height · tracking %
   · case · colour HEX · alignment · position (anchor + margin, or column x + y; `composition` grid) · max width px or
   characters a line · gap to the block above (24 inside a group, ≥ 48 between groups).
5. **Logo:** which file from the company's brand documents (the light or the dark version), position, height in px
   (≤ 4% of the canvas height: 40–54 px on 1350), clear space around it (≥ 10% of its height).
6. **One rotated element** at most (a discount or date sticker, `composition` 12), with its angle.
7. **Safe zones** for the format, and the **checks** below for whoever lays it out.

## Example
```
Canvas: 1080×1350 (4:5). Picture: <link>, crop to keep the cup and the hand whole (they sit in the lower 60%).
Overlay: gradient from the top, #1A1410, strength 0.55, fading out by y 540.
1 H1 "Ertalabki qahva — 9 daqiqada" · Playfair Display Black · 107 px · line 1.05 · tracking −3% ·
  #FFFFFF, "9 daqiqada" in #F2A541 · left · x 72, y 168 · max width 936
2 H2 "Toshkent boʻylab yetkazib beramiz" · Inter Regular · 44 px · line 1.25 · tracking 0 · #FFFFFF ·
  left · gap 24 under 1 · max 42 characters a line
3 Call "BUYURTMA" · Inter Bold · 35 px · CAPS · tracking +3 · #F2A541 on a #1A1410 panel (opacity 0.9,
  padding 24, radius 24) · bottom-right, 72 from the right, 96 from the bottom
Logo: logo-light.png · top-left 72/72 · height 48 px (H1 starts 48 below it).
Checks: ʻ in "boʻylab" is U+02BB; contrast #FFFFFF on #1A1410 = 18.2:1, #F2A541 on #1A1410 = 8.9:1.
```

## Type the final characters
No tool corrects them, so the spec carries them right:
- **oʻ gʻ** with U+02BB; ‘ (U+2018) only where the chosen font lacks U+02BB.
- ’ inside words (ma’no, Instagram’da); after a word ending in o or g, a suffix takes ’ (blog’da), never ʻ.
- “ ” quotes (« » in Cyrillic); never a straight " or a prime '.
- An en dash in ranges (10–12, 2025–2026); phone numbers keep their hyphens; " - " between words is an em dash —.
- … not three dots; thousands kept together with a non-breaking space (1 200 000).
- Prices and number columns in tabular figures (Inter and Manrope have them; a decorative display font often doesn't:
  set the price in the working font).

## The contrast check (computed, not guessed)
For each text block, compute the ratio between its colour and what is directly behind it:
- For each channel: c = value / 255; c ≤ 0.03928 → c / 12.92, else ((c + 0.055) / 1.055)^2.4.
- Luminance L = 0.2126 R + 0.7152 G + 0.0722 B. Ratio = (L of the lighter + 0.05) / (L of the darker + 0.05).
- Needed: **≥ 4.5:1** for text, **≥ 3:1** for text from 48 px and for the logo. White on #111111 ≈ 18.9:1; white on
  #777777 ≈ 4.48:1 (fails for body text).
- Text over a photo cannot be measured: put it on a panel, a gradient or a flat zone you asked the model for, and
  measure against that colour. A gradient: measure against its colour at the text's position.

## Rules
- Fonts: the families in `typography` 7a or the brand's own font; nothing given: Inter.
- A panel under the text when the background behind it is busy (more than a flat zone or a soft blur).
- Text never covers the face or the product: the prompt must have asked for that place as empty space.
- Sizes from one scale: base 44, ratio 1.25 → body/H2 44, H3/pre-head 35, H1 107, display 134 (ratio 1.333: 33 / 104 /
  139); a post uses 3 sizes, a carousel ≤ 4; the smallest text ≥ 30 px, body 42–70 px. Body line height 1.25 (≤ 30
  characters) or 1.4 (40+), tracking 0, ≤ 42 characters a line (if it overflows, narrow the box, never shrink the size).
  H1 lower case: 1.05 and −3%; H1 CAPS: 1.0 and +6…+10%; H3/call CAPS at 35: +3%, 1.3. Details: `typography`.
- Every word in the spec is final and checked: the company's numbers, prices and offer as given; never an invented
  number, review or offer. A missing fact is asked, not left as a gap; if the person says to go on anyway, end with one
  line listing what still has to be filled in.
- The words keep the content's language (the person's, unless they ask otherwise); the copywriter (Hasan) owns long
  copy, the spec only places it.

## Checks for whoever lays it out
Every letter as typed (ʻ visible, no prime, no straight quotes) · no letter cut by a crop or an edge · everything inside
the safe zone · smallest text ≥ 30 px · text not over the face or the product · each contrast as computed · the
thumbnail look (headline readable, logo recognisable, one focus) · no AI-made letters left in the picture. Then the full
`design-review`.

## Publishing the finished file
A clean picture can go out as it is only when the post needs no words on it (they are in the caption). A design with a
text layer is finished by whoever lays it out: they publish the final file themselves, or give SMM its public link for
`social:publish_post` or `planner:schedule_post` (each sent to a person for approval). Never publish the clean draft in
its place.
