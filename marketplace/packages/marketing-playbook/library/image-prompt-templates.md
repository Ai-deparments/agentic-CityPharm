---
title: Image prompt templates
for: [smm, montage]
about: "Ready prompt templates (15 photo techniques, 12 static-ad layouts), the camera, light and grade vocabulary, contradicting pairs, examples."
source: "marketolog skills/designer/image-prompt references (templates, glossary, examples), adapted; AI Master (Nano Banana Pro techniques); Tao Prompts (cinematic terms); Mike Futia (static ad templates)"
---
# Image prompt templates

Use with `image-prompt` (the method). Put the brand DNA modifier first in every template. Placeholders: `{PRODUCT}`,
`{PERSON}`, `{HEX_BG}`, `{HEX_ACCENT}`, `{RATIO}` (sent as `aspect_ratio`, not only written). `[REF]` = the opener for an
attached reference: `Use the attached images as brand reference. Match the exact product colors and brand tone
precisely.` A template that needs a reference is not run without one. Every template ends with `no text, no letters, no
logo, no watermark`; the words go into the text-layer spec. Draft first, then refine the chosen one.

## 15 techniques
1–6 create from scratch; 7–15 edit an existing image (its link in `reference_urls` is required).
1. **Portrait (founder, expert)** — only from the real person's photo. `A confident {PERSON}, direct eye contact, in
   {modern office with floor-to-ceiling windows}, 85mm portrait lens, window light from the left creating a rim light,
   shallow depth of field, empty {left} third.`
2. **Product hero** — 1–3 product photos. `[REF] {PRODUCT} on {dark reflective / matte stone / linen}, studio product
   photography, softbox from the upper left, macro sharpness on the product, subtle shadows, clean {HEX_BG} background. Do
   not change the product's shape or label.`
3. **Architecture / interior** — `{modern shop interior / glass storefront} with {materials}, golden hour light on the
   glass, wide-angle architectural photography, straight verticals, no people, an empty wall area.`
4. **Landscape background** — `{alpine lake / dunes / skyline} at sunrise, warm golden light, clear reflections,
   foreground {rocks / grass} as an anchor, calm empty {top} area. No people.`
5. **Street / lifestyle** — `{PERSON} holding {PRODUCT} at {a sidewalk café}, candid moment, genuine expression, not
   posed, soft afternoon light through trees, 35mm, slightly imperfect framing, natural skin texture.`
6. **Abstract background** — `Flowing {liquid metal / silk} forms with {crystal structures} in {HEX_ACCENT} and
   {HEX_BG}, dramatic light giving depth, no recognisable objects, 40% calm empty space.`
7. **Portrait enhancement** — `Enhance skin texture to look naturally smooth while keeping realistic pores and character
   lines, subtle rim light on the hair, brighten the eyes slightly, keep the expression and skin tones. Do not change
   the face shape or the background.`
8. **Background replacement** — `Replace the background with {a bright showroom in HEX_BG tones}, maintain natural light
   on the subject, preserve its shadows and reflections, clean edges around hair and product, same perspective.`
9. **Colour grading** — `Apply cinematic grading, warm highlights and cool shadows tinted toward {HEX_ACCENT}, keep skin
   tones natural, slightly more contrast, preserve product colors exactly, keep the composition.`
10. **Clothing swap** (+ a clothing reference) — `Replace the {old item} with the {new item} from the attached reference,
    natural drape and fit, preserve body proportions and posture, follow the original light and shadows. Keep face, hair
    and background unchanged.`
11. **Style transfer** — `Transform into {a flat vector illustration in HEX_ACCENT and HEX_BG / an impressionist oil
    painting}, keep the subject recognisable and the composition, light and colour over detail.`
12. **Relighting** — `Add {dramatic side light from camera left} to model {the face / the product's edges}, consistent
    with the existing shadows; do not change the face, pose or background.`
13. **Object removal** — `Remove the {object} from the {area}, seamlessly fill it with {plain HEX_BG wall / sky /
    matching scenery}, keep light, texture and perspective; everything else identical.`
14. **Atmosphere** — `Add subtle {morning mist / falling snow / warm haze} for depth, low intensity, keep elements,
    colours and composition intact.`
15. **Final retouch** — `Refine the skin while keeping character lines and texture, balance the exposure across the
    face, remove temporary blemishes only, natural studio photography, authenticity over perfection.`

## Static-ad layouts (the picture part)
The layout name = the ad format; say it in the proposal. Each asks only for the picture and its empty zones; the
headline, prices, stars, buttons, callouts and logo are placed from the spec.
- **L1 Headline** · 4:5 — `[REF] Static ad background in {HEX_BG}. Empty top third. Bottom half: {PRODUCT} on {surface}
  with a soft shadow and a few props, 50mm f/2.8 from slightly above. Empty bottom-right corner.`
- **L2 Offer** · 1:1 or 4:5 — `[REF] Solid {HEX_BG}. Empty top band. Centre: {PRODUCT} large, studio-lit, slight 3/4
  angle, 85mm f/4, crisp shadow. Empty bottom band for a button. Breathing room, no clutter.`
- **L3 Stat surround** · 1:1 — `[REF] White to {light HEX_BG} gradient, top to bottom. Empty top band. Centre:
  {PRODUCT}, soft studio light, four empty areas around it (left top, left bottom, right top, right bottom). Bottom
  foreground: {props}.` The four numbers, arrows and badge are drawn in the layout.
- **L4 Manifesto** · 1:1 — no picture, or `{PRODUCT} small at the bottom centre, soft shadow, clean white, top 80% empty.`
- **L5 Product + comment** · 1:1 — `[REF] Top 55%: {PRODUCT} centred on clean white, 85mm f/2.8, soft shadow. Bottom 45%
  empty white.` The comment card is real and laid out.
- **L6 Pull quote** · 4:5 — `[REF] {HEX_BG}. Top 60% empty. Bottom 40%: {PRODUCT} on {surface}, soft daylight from the
  right, 50mm f/2.8. Empty bottom-left corner. Warm, editorial.`
- **L7 Us vs them** · 4:5 — `[REF] Two-column layout on white, thin divider. Left: {PRODUCT}. Right: a plain, unbranded
  generic grey item. Same flat studio light, empty rows under each.` Never a competitor's product or name.
- **L8 Before / after** · 1:1 or 9:16 — two generations of the same framing: `{before scene}, flat phone-camera look,
  slightly dull` → with the first as reference: `the same framing and subject, {after scene with PRODUCT}, warmer light,
  crisp detail`. A real result only, never body, skin or health.
- **L9 Features** · 4:5 — `[REF] {HEX_BG}. Left 50%: {PRODUCT} large, 3/4 angle, softbox from the upper left, 85mm. Right
  50% empty. Empty top-left corner.`
- **L10 Bundle** · 1:1 — `[REF] Match each product's exact colours. Flat lay on {pale linen} from directly above, 50mm:
  {P1}, {P2}, {P3} in a loose triangle with {props}. Empty top-left area. Soft even daylight.`
- **L11 Myth-bust** · 4:5 — `[REF] {HEX_BG}. Empty top third. Centre: {PRODUCT}, single dramatic light from the left,
  dark soft background, 85mm f/2. Bold, confident.`
- **L12 Story / Reels cover** · 9:16 — `[REF] Vertical frame. Top 15% and bottom 20% empty plain {HEX_BG}. Middle:
  {PRODUCT or PERSON} centred, soft window light from the right, 35mm, shallow depth, an empty band above the subject.`

## Vocabulary
Rule: 1 angle + 1 lens/film + 1–2 light + 1 grade + 1 genre/mood + at most 1 booster = ≤ 7 terms; the angle first, the
grade and camera last; one expression word for any person.
- **Angle:** close-up (texture, emotion) · low angle (a "hero" product, banners) · high angle from above (small,
  everyday) · wide-angle (lifestyle, interior) · extreme wide (banner backgrounds) · overhead / bird's-eye (flat lay,
  food) · from behind (the customer's eyes) · full-body (clothing) · dutch angle (unease, a dramatic announcement) ·
  fisheye (youth only, **never** a product catalogue).
- **Lens / film:** 35mm (reportage, removes the AI look) · shot on an iPhone (a real person, reviews, stories) ·
  Polaroid / disposable (retro, intimate) · Canon EOS (neutral catalogue) · Kodak Portra 160 / 800 (warm skin; day /
  evening) · CineStill 50 / 800 (cinematic, neon halo) · Lomochrome (unexpected colour, fashion) · cinematic still
  (wide, muted, atmospheric).
- **Light** (2–3 terms: source + direction + effect): golden hour · morning / noon / sunset / night · sunny (hard shadow)
  / overcast (flat, the catalogue default) / misty (dramatic) · natural light · back light (rim) · silhouette (a teaser)
  · side light (texture, premium) · through a window (intimate patches) · shadows on face (perfume, fashion) · neon
  (gadgets, night) · black light (club) · volumetric rays (an opening) · fairy lights (holidays) · sunstars (outdoor) ·
  sparks / smoke (sport, power).
- **Grade:** cool-toned (tech, medicine) · warm tones (food, home) · black and white (timeless) · vintage / muted
  (premium, minimal) · desaturated (only a dramatic social message) · pastel (kids, cosmetics, spring) · "{colour} color
  tones" (a brand-colour banner) · dark tones (premium, night) · purple and blue muted (gadgets) · dark blue and mahogany
  (men's brands, leather, wood).
- **Mood / genre:** one booster only (cinematic · dramatic · highly detailed) · rainy / snowing / icy (seasonal) · a film
  genre (palette + props) · -core / -punk styles (youth) · Wes Anderson style (pastel, symmetric) · happy / sombre /
  tired / scared (an expression, required for people) · candid, everyday life (reviews).

**Never together:** golden hour + neon · golden hour + CineStill · silhouette + close-up · desaturated + pastel ·
fisheye + a product catalogue · high angle + a "hero" product (needs a low angle) · overcast + sunstars or rays ·
cinematic + dramatic + highly detailed + epic (keep one).

**Defaults:** product — `overcast soft natural light, side lighting, 85mm, Kodak Portra 160, muted tones`; person —
`golden hour, light from behind, 35mm, Kodak Portra 800` + an expression; dramatic — `silhouette lighting, volumetric
light rays, CineStill 800, dark color tones`.

**Ready combinations** (after the modifier, before the subject): product — `product-centered close-up, overcast soft
natural light, side lighting revealing texture, 85mm macro, muted tones, Kodak Portra 160, clean background`; candid —
`candid photo, happy expression, 35mm, shot on an iPhone, golden hour, light from behind, slightly imperfect framing`;
lifestyle — `wide-angle, person using the product in a sunlit kitchen, light through the window, warm tones, Kodak Portra
800, cinematic still`; premium — `close-up, light through a window, shadows on face, dark muted tones, cinematic still,
85mm`; announcement — `low angle, silhouette with side light, volumetric rays, misty, dark blue tones, CineStill 800`.

## A lesson from a reference remake
Every part concrete works best (age and hair, clothes from the big item down, what the hands hold, the place, the
light's side, the lens). In one remake the draft copied the reference's carousel dots and arrow. The final attached the
approved draft (image 1) and the target layout (image 2), said what to keep from each (man, pose, setting and light from
1; the empty top 35% from 2) and ended: `the empty area must be completely empty; no text, logos, icons, navigation
arrows, pagination dots or UI chrome; nothing in the hand; keep all other elements identical to image 1`. A phone
interface (profile row, story circles) is added in the layout.
