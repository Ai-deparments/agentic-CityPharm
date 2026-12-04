---
title: AI shots that look filmed, not generated
for: [montage, smm]
about: "Before an AI shot from a real photo or from nothing (video:photo_video, creative:generate_video): whether the part needs AI at all, which tool, what the prompt says when a photo already fixes the subject, short prompts for fast models, what moves and what stays still, people and faces, product and place moves, the words never to put in a prompt, several shots in one plan, and the check before a clip is used."
source: "marketolog skills/montajchi/ai-shots (and one rule of skills/montajchi/motion-graphics), adapted to Higgsfield (creative:generate_video) and the video studio"
---
# AI shots that look filmed, not generated

The general layers are elsewhere: the eight realism layers and the AI tells in `ai-video-realism`, each model's prompt
order in `ai-video-models`, the camera's natural flaws in `camera-realism`, shot blocks and chained clips in
`ai-video-prompt`. This topic is what changes when a shot starts from **the company's real photo**, and what the
video editor learned on real clips: what breaks, what never to write, when to stop paying.

## 1. Does this part need an AI shot at all

- **AI only where a camera would have been needed**: a person, hands at work, a body moving, real physical motion
  (water running, paint going on, smoke, a car driving), a product doing its job. Text, numbers, prices, a list, a logo,
  the labels of a diagram are never an AI shot: they are the studio's cards and subtitles (`podcast-clips` §6,
  `talking-reels` §3), sharp and nearly free, while a video model breaks letters.
- The company's real footage first (`reels-assembly`); an AI shot fills only what nobody filmed.
- Which tool:

| The shot | The way |
|---|---|
| a photo sent in the chat comes alive as it is, nobody speaking | `video:photo_video` (`photo`, an English `prompt`, `place`, `seconds` 2–30, `resolution`); `video:get_cost` with `kind: photo_video` first |
| a product photo, first made clean | `video:product_shot`, then `video:photo_video` with the name it gave |
| a shot from a public https link (a product's real photo, an approved still, the previous clip's last frame) or from nothing | `creative:get_cost`, then `creative:generate_video` (`prompt`, `seconds`, `model`, `start_image_url`); `in_progress` → `creative:generation_status` a little later |
| the same person or product in another place or angle | `creative:generate_image` with `reference_urls` (face crop, full-body crop, the place, the product's real photo) and the place's `aspect_ratio` → a start frame, looked at → `creative:generate_video` from it |
| a person speaking a script | not an AI shot: `video:talking_video` or `video:product_ad`, lips matched to the voice (`talking-reels`, `product-reels`) |
| AI videos inside a clip or an advert | the studio writes them (`video:cut_clip` `ai_video`, `video:ad_video` and `video:talking_video` `ai_videos`), only when the person asked; a look goes in `notes` (`camera-realism`) |

Paid work waits for the person's yes: the plan, the model and the price in one line, in the unit the tool gave
(credits or $). One yes is for that plan only.

## 2. From a real photo: say how it was filmed and what moves

The photo already fixes the subject, the place, the light, the texture and the colour. The prompt says **how the camera
filmed it and what moves**, in English, 2–4 sentences, and never describes what the photo shows in other words (a
different description changes the picture). Fill the layers of `ai-video-realism` with that in mind:

1. **Capture and camera**: "static tripod shot in the shop", "handheld phone video by a colleague", "slow gimbal walk
   past the facade"; the lens (24–28 mm context, 35 mm person and place, 50 mm talking, 85 mm portrait); **one move per
   shot**: static, slow push-in, slow orbit of 10–20°, a lateral slide with parallax, or a tilt up.
2. **Light, as in the photo**: name its source and side so the new shadows agree with the old ones ("soft daylight from
   the shop door on the left, gentle shadow on the right cheek"). Never "cinematic" or "beautiful lighting".
3. **What moves, physically, and what stays rigid**: "the camera slides right 20 cm, the boards stay fixed", "the man
   breathes, blinks twice, turns his head a little toward the camera". Products and buildings: "the facade and the
   panels keep their exact shape and lines".
4. **Two or three imperfections**: a slight handheld sway, a 1° tilt, a little motion blur on a moving hand, a person
   passing far behind. None reads as "too perfect".
5. **Colour**: "natural, slightly muted, true-to-life skin tones, no heavy grade"; a brand colour lives on an object
   (a vest, a sign), never as a tint.
6. **Constraints said positively, then a short negative**: "hands with five fingers in a natural pose", "the same face
   as the photo"; then `Negative: text, letters, numbers, captions, user interface, phone screen, app icons, logos,
   watermarks, warped hands, morphing faces, extra people`.

**Fast ("turbo") image-to-video models take a short prompt.** On one such Higgsfield model a prompt longer than about
140 characters failed. Compress it to one line, `[camera + lens]; [what moves, physically]; [light].`:
"Static 50 mm shot; the man breathes, blinks, nods, small hand gesture, mouth closed; soft window light from the left."
The photo carries the rest. Kling 3.0 and Seedance 2.5 take the full structure (`ai-video-models`).

A full example from a photo of the founder sitting in the shop:

```
Static tripod shot, 50 mm at eye level, inside the shop. The same man as the photo, in the navy suit, sits and
listens: he breathes, blinks, nods slightly and makes a small open-hand gesture; mouth closed. Warm light from the
shelves behind him, soft daylight on his face from the left, natural skin texture with visible pores. Locked-off
camera with a very subtle push-in. Natural phone-camera colours.
Negative: text, warped hands, morphing face, extra people.
```

## 3. Words never to put in a prompt

- **Never the network, the ratio or a device**: "Instagram", "Reels", "TikTok", "Story", "9:16", "vertical video",
  "phone screen". Given those words, a model drew an Instagram logo, the text "9:16" and a phone's interface into the
  frame. The shape comes from `place` (`video:photo_video`) or from a start frame made in that shape
  (`creative:generate_image` with `aspect_ratio`); `creative:generate_video` has no shape of its own to ask for. Framing
  words are fine ("fills the whole frame, no borders"); the place's name is not. "Phone-camera colours" is a look, not
  a device in the frame, and is fine.
- Never words, numbers, prices or a logo to be drawn (`reels-edit`): they go on as cards.
- Never a real brand, a shop sign or a famous face.

## 4. People

- **The mouth stays closed** in an AI shot ("mouth closed", or "No speech, natural idle mouth"): a mouth that moves over
  a voice it does not match is the worst tell. Lips with a voice belong to `video:talking_video` and
  `video:product_ad`, speaking a script the person approved.
- **Small natural life only**: breathing, a blink, a slight nod, a small hand gesture, a glance at the product. No big
  actions: walking toward the camera, turning around, standing up. That is where faces break.
- **The same person in a new shot**: the face (front, sharp) and the full body (the clothes) as two references, plus the
  place (`ai-video-realism` → Keeping a character); the clothes written out again in every prompt. For a talking video,
  `video:set_presenter` with `instruction` changes the clothes or the place and keeps the face.
- **The face picture**: the main speaker alone, sharp, facing the camera, mouth closed or neutral; no collage, no other
  shot over it, no burnt-in title, subtitle or logo: a video model copies such text into the clip. The sharpest frame of
  a video is not always the face frame (picking by sharpness once gave a collage). `video:set_presenter` takes the best
  frame of a sent video and removes its captions; look at the picture it returns before anything is paid.
- **Vary the clothes and the place** across videos. When the last two or three used the same, offer a new photo or a
  change before the next one.
- Only the person who sent the photo or someone who agreed. Never a customer, a competitor, a stranger in the
  background of the company's photos, or a public figure.

## 5. Products and places: the moves that work

- A building or a facade: a slow tilt up, or a lateral slide past it with something in front (a tree, a pole) for
  parallax.
- A material or a surface (panels, fabric, tiles, wood): a very slow push-in to the texture, light sliding across it.
- A shop or a warehouse: a slow dolly along the shelves; a worker far behind may move.
- A diagram or a cross-section (arrows, layers): only the camera moves and the drawn arrows flow; the drawing stays
  exact, and its labels go on as cards.
- A product stays rigid and exact: its shape, colour and label as in its real photo ("keeps its exact shape and
  label"). Start from `video:product_shot`'s clean picture or the real photo, never from a description alone.

## 6. No photo at all

Only when the task or the person asks for it. One concrete sentence: who or what, the action, the place, the camera:
"a worker mixing cement in a bucket, handheld close-up", "a wall painted with a roller", "water running from a new
tap", "a crack spreading in old plaster". People look like the company's own customers where it works (in Uzbekistan,
ordinary Central Asian people), never famous. A real product is never invented: it needs its real photo.

## 7. Several shots in one plan

- Plan all the shots of one video together and give one price for the whole plan (one yes).
- The opening shot first; the others once it works (`ai-video-prompt`). Shots that start from the previous shot's last
  frame wait for it; independent cutaways do not depend on each other.
- A failed shot is made again alone, never the whole set.
- The shots go into the edit through `video:open_source` with `parts`, then `video:ad_video` (`reels-assembly`), or come
  as links when the person only wanted the clips.

## 8. Before a clip is used: the tells

Check every clip for the tells as they show in moving shots: waxy skin or glossy eyes; the face or the clothes changing
during the shot; wrong fingers; letters or logos melting; light and shadow that disagree; rigid things bending (a window
frame, a panel, a shelf); motion too smooth to be filmed.

- **Who looks.** `video:watch_video` opens the company's Instagram reels and posts, YouTube and TikTok links where the
  company switched them on, and files in its `videos/` folder, not a Higgsfield link. When it cannot open the clip, send
  the link to the person with two or three yes/no questions about what tends to break in this shot ("Is the face the
  same as the photo?", "Are the hands natural?", "Is the label as on the real product?"). Never call a clip clean that
  nobody looked at.
- **One tell → one retry** with that layer written more precisely: one change per try (`story-craft` → rewrite in
  layers), its price said first.
- **Two failed retries → stop paying**: use the photo itself with a slow camera move (`video:photo_video`), or show the
  thing as a card. Say plainly what did not work.
- A correction that should last ("no walking toward the camera, the face breaks") → a `montajdars:` lesson.
