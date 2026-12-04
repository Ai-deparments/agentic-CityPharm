---
title: Colour
for: [smm, montage]
about: "Choosing a palette: 4 answers first, 60-30-10, brand colour as accent, one hue + black + white, contrast, tone matching, HEX."
source: "marketolog skills/designer/color, adapted; Josef Albers, Interaction of Color; Flux Academy, How To Select Colors: Step By Step"
---
# Colour

The image model reads colours only approximately: in the prompt give the mood, the zone and approximate HEX; the exact
HEX goes into the text-layer spec (text, panels, call to action, price, labels). The brand's colours come from the brand
kit in the company's documents (`knowledge:search`); missing ones are asked once and `remember`ed.

## Rules
1. **Four answers before any colour:** the constraint (brand kit, format) · existing material (product photo,
   reference) · what the viewer should do · what they should feel. No palette before these are written.
2. **60-30-10:** 60% dominant = background · 30% secondary = panels, text · ≤ 10% accent = only the hook word and the
   call to action or price (`typography` 3). One accent colour, in those 2 places at most, never in body text.
3. **The brand colour is the accent or the 30%, not the 60%.** A whole background in the brand colour is a billboard;
   even a brand with 5 colours puts one of them in a post.
4. **Start from 1 hue + black + white.** Every extra hue is a chance of error; 3+ hues in a phone-sized frame = noise.
5. **Hue** = the colour a two-year-old would name + local associations (football clubs, politics, holidays) + the goal:
   sale or urgency → warm (H 0–40°); trust or technology → cool (H 200–260°); premium → black or cream + gold.
6. **Saturation and brightness choose the audience, not the hue:** young, energetic → S 80–100, B 85–100; mature, calm →
   background S 5–12, B 80–85.
7. **A contrast pair:** background and text differ by ≥ 50 points of B (dark background + light text, or the reverse).
   Medium on medium is unreadable on a phone. The real check is the contrast ratio computed from the HEX (`text-layer`).
8. **Text is black, white or off-black.** Off-black = the background's H, S 10–20, B 15–25. Coloured text with S over
   60 is forbidden; colour only on one headline word or a label.
9. **Tone matching:** all palette colours in one zone: S spread ≤ 25, B spread ≤ 20 points. The accent is the most
   saturated colour but inside the zone (S +20–30, B +10 over the dominant); pure RGB (#FF0000) never enters a muted
   palette.
10. **Harmony angles:** monochrome = one H (S and B change); analogous = H ±30°; complementary = +180°; split = +150° /
    +210°. Square and tetrad schemes are not used.
11. **A colourful product (3+ hues) → background and panels only white, black or grey + one accent.** The product's and
    the skin's colours must not shift: prompt `accurate product color #HEX`, then compare the result with the real
    product photo.
12. **Feed context:** the client's last 6 posts. Nobody here can look at the feed for you: `recall` the design log (SMM
    notes the dominant colour of each design it publishes) or ask the person. If the dominant H is within ±15° of the
    neighbouring post, change S/B or the scheme.

## The palette algorithm
1. The 4 answers (rule 1): mood and audience are clear.
2. Three HEX from the reference — dominant, secondary, accent — from what you were shown or told (or the brand kit's
   own palette); write each one's S/B zone.
3. Replace **one** colour with the brand's, usually the accent (the brand accent); the alternative is the brand primary
   as the 30%. Replace all three and the reference's mood is gone.
4. If the brand colour falls outside the zone, keep the brand's H and copy S/B from the reference zone (the HEX changes,
   the hue stays). The exact brand HEX goes only on the logo and the panels.
5. Text: the dominant H at B 15–25 (off-black) or #FFFFFF; check the B difference ≥ 50 and the computed ratio.
6. Accent: from the dominant H by the scheme (rule 10), S/B inside the zone, ≤ 10% of the area.
7. Check: readable · the call to action visible in one second · accent in ≤ 2 places (hook word + call) · S spread ≤ 25,
   B ≤ 20 · matches the brand kit · matches the 4 answers.

## Reading a reference
hue and scheme: dominant H°, mono / analogous / complementary / split, the second colour's H° · S/B zone: S min–max, B
min–max, spread ≤ 25 / ≤ 20? · neutral share: white/black/grey %, 1 hue + B/W? · accent: H°, area %, place (call, price,
label), used in text? · text: black / white / off-black HEX, coloured text? · product vs background: a colourful
product on a calm background? · feed: clash with the last 6 posts?

## Into the prompt
- Palette: `color palette: deep navy background (#0B1D3A), warm cream subject (#F3EDE4), single coral accent (#FF6B4A);
  no neon, no rainbow`
- Zone: `very low saturation sage background, calm mood` / `all colors equally muted, matching saturation and
  brightness, no pure RGB primaries`
- Scheme: `analogous palette within 30 degrees, yellow-green to green` / `split-complementary: blue (#2066D9) with warm
  yellow (#E8B22A)`
- Strict: `strict palette: single red accent with black and white only, no other hues`
- Product: `colorful product on a neutral white studio background, no competing background colors, accurate product
  color #HEX`
- Accent: `accent color under 10% of the frame`. Text: `no text` — text never goes to the model.

## In the text-layer spec (exact HEX)
- Text: #111111 or #FFFFFF; off-black = hsb(H of the background, 15, 20), e.g. H 120 → #2B332B.
- Panel: the brand kit's secondary HEX, or the background's H with S +10, B −10.
- Call to action / accent: the brand kit's accent HEX. Zone check: background hsb(120, 5, 83) = #C9D4C9 → button
  hsb(120, 35, 90) = #95E695.
- A product colour is never "fixed" in the layout: regenerate.

## Quick error list
- Brand blue + yellow + orange in one post in equal shares (3, 4).
- A saturated coloured headline (8).
- #FF0000 next to muted beige (9).
- A colourful product + a coloured panel + a coloured background (11).
- Background and text with the same brightness: no contrast (7).
- The accent in 3 places: call, headline, border (2).
- "Green = eco" at S 100 for a mature audience (6).
- The whole background in the brand colour (3).
- All three reference HEX replaced by brand colours (algorithm 3).
