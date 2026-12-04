---
title: Image models
for: [smm, montage]
about: "Which Higgsfield image model for which job, price first with get_cost, ratios, references, the budget, what cannot be done."
source: "marketolog skills/designer/image-models, rewritten for Higgsfield; AI Master (Nano Banana Pro: character chains, brand pack, edits); Higgsfield's model catalog (October 2026)"
---
# Image models — Higgsfield

Images are made with Higgsfield through `creative:generate_image(prompt, model, aspect_ratio, reference_urls)`. Only SMM
(Zubayr) calls it, naming the model, the ratio and the references as `image-prompt` says. A generation runs at once within the company's limits: no approval, never `request_approval` for it.

## Price first
1. `creative:get_cost(kind: image, model: …)` before a generation. Its answer names **the model that will actually run**
   and the price (USD or credits). Never quote a price from memory.
2. If the model in the answer is not the one you asked for, this company's connection uses a fixed model: write the
   prompt for that one, and say so if the job needed another.
3. A refusal over the per-generation limit or the day's budget is final: choose a cheaper model, or tell the person
   what it would cost. Never split a job or retry to get around it.

## Two kinds of connection (get_cost shows which)
- **The company's Higgsfield account** (credits): `model` picks any image model below by its id; `aspect_ratio` and the
  `reference_urls` (public https links) are sent, as many as the model takes; the result says which model ran.
- **Higgsfield API keys** (dollars): the model is fixed in the company's settings (Soul 2 unless changed) and the `model`
  you pass is not used; the ratio and the reference reach the model only if the company's settings include them, and
  then only the first reference. Check the result's shape and whether it followed the reference.
Either way the tool sends only the prompt, model, ratio and references: each model runs at its own default quality and
resolution (often its lowest tier, about 1k px) — fine for feeds and ads, not for print.

## Which model for which job
Ids as Higgsfield lists them; if an id is refused, leave `model` empty (the company's default) and say so.
| Job | Model id | Why |
|---|---|---|
| All-round, long prompts, edits that keep everything else, several references | `gpt_image_2_5` (the account's default), `gpt_image_2` | follows full natural sentences; strong at "change only X, keep Y" |
| Brand series, product consistency, many references with roles, character chains | `nano_banana_pro`; faster/cheaper `nano_banana_2` | best at matching attached references and palettes |
| Realistic people, candid phone-photo looks, fashion editorial | `soul_2` | Higgsfield's own; at most 1 reference image |
| Cinematic stills, dramatic light, premium banners | `soul_cinematic`, `cinematic_studio_2_5` | film look; the second offers 4:5 |
| Edits by instruction ("make the bottle 20% larger, keep the label sharp") | `seedream_v4_5`, `seedream_v5_pro` | precise transformations |
| Style transfer, context edits ("the style of image 1 on the scene of image 2") | `flux_kontext` | short sentences work best |
| Strict prompt following; up to 10 references | `flux_2`; `flux_3_image` | — |
| Flat vector, icons, illustration, an exact palette written in the prompt | `recraft_v4_1` | takes no reference images |
| Cheap draft to choose a direction | `nano_banana`, `z_image` (stylised, no references) | then make the final with a better model |
`image_auto` picks a model itself: avoid it when the result must be predictable. Models that need extra settings this tool
cannot send (Marketing Studio / DTC ads, Cinematic Studio cameras, Soul Cast, upscalers, background removal, outpaint)
are not used from here; the person can use them in Higgsfield directly.

## Ratios
- 4:5 is taken by `gpt_image_2_5`, the `nano_banana` models, `cinematic_studio_2_5`, `recraft_v4_1`, `flux_3_image`.
- Not by `soul_2`, the `seedream` models, `flux_2`, `flux_kontext`, `z_image`: ask for `3:4` and crop to 4:5 in the
  layout (keep the subject inside the central 90% of the height).
- 9:16 and 1:1: all general models. Wide carousel backgrounds: `16:9`, `3:2`, `21:9` (`instagram-formats`).

## Job → how
- **Repeat a reference's style:** the reference as a link in `reference_urls` + "from the attached reference image" +
  what to keep and replace (`image-prompt`, remix). References go as images, never only as words.
- **Branded series:** up to 6 references with named roles (2 product angles, a palette card, a moodboard, a photo-style
  sample) on a model that takes several (`nano_banana_pro`, `gpt_image_2_5`). The logo is never generated: it goes on
  in the layout.
- **Character or mascot series:** the reference is **the last approved result**, not the first original; "the same
  character from the reference image".
- **Product shot in a new setting:** the company's real product photo as reference + "do not change the product's
  shape or label". Compare the result with the photo letter by letter; one wrong letter on the label = not used. A label
  or packaging the model has to write from scratch (a flat design turned into a 3D box) is not done here.
- **A real person** (the owner, staff): only from their own photo, given with their consent; never a real person's face
  from words. No photo: ask once, or a composition without a face.
- **Text in the image, a translation of a finished creative, a font swap:** never by the model; a clean picture + the
  text-layer spec (`text-layer`).
- **Sketch → photo:** a rough layout someone drew (a link) as reference + "keep the exact layout of the reference sketch".
- **A 3-shot storyboard for a Reels plan:** one `16:9` image, "three-panel storyboard: wide, medium, extreme close-up".
- **4:5 → 9:16:** generate again at `9:16` with the post as reference and the same prompt.
- **Upscale for print, background removal:** not available through this tool; say so.

## Where reference links come from
A reference must be a public https link: an earlier generation's result (results stay at Higgsfield at least 7 days on
the API connection), or a link the person gives (a product photo on the company's site or a shared drive). A photo sent
in the chat does not reach this tool as a link: ask the person for a link to it.

## Rules
1. **References as images, not words** — a description alone loses half of it.
2. **Draft → final:** one image per idea (or the safest idea) first; look at it, or have the person look; then refine
   only the chosen one, one change at a time. Never render all 3 ideas in full.
3. **Budget:** every call costs money. ≤ 3 generations per idea and ≤ 8 per job unless the person says more; after 2
   failed rounds stop and give 2 variants instead of trying again. Say how many generations you used when you report.
4. **Many references: ≤ 6, each role named in the prompt.** Six images without roles: the model chooses and the brand
   breaks.
5. **Series = a chain:** from image 2 on, the last approved result is the reference, one variable changes + "keep all
   other elements identical".
6. **Check every result before using it** (`design-review`): fingers, faces, product shape and colour, stray letters or
   interface bits (dots, arrows, invented logos).
7. **A refusal for content** (Higgsfield's safety filter, or "protected content": someone else's brand, character or a
   famous face) is not retried with other words: change the idea.
8. **Still running** (`in_progress`): ask `creative:generation_status(request_id)` a little later; never generate again.
9. **Say what really ran:** the model named in the result or in get_cost, written in the design log. Never imply an image
   came from a model or service that was not called; if the person wants another service, give the English prompt to
   paste there.
