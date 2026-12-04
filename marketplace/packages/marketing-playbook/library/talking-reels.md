---
title: A talking video from a script (no filming)
for: [montage, smm]
about: "An advice or expert Reels spoken by a person from one photo (N mistakes, myth or fact, how to choose, how much to buy): the script gate, the voice first, writing the script so the studio's cards land on the spoken words, the price before the yes, video:talking_video, and the checks."
source: "marketolog skills/montajchi/talking-reels, adapted to the video studio"
---
# A talking video from a script (no filming)

A person "tells" an advice script to the camera from one photo: `video:voice_sample` first, then
`video:talking_video`. The studio edits it like the best clips: the person speaks with lips matched to the voice, the
words come on screen, cards and AI videos of what is said cut in over the voice, quiet music sits under it. So the face
is not on screen all the time: the middle **shows** what the voice talks about.

Not this topic: a product in the person's hand → `product-reels`; the person's own recording → `podcast-clips` (it is
cut with `video:cut_clip`); footage the company filmed → `reels-assembly`.

## 0. Check, and ask only for what is missing

- **The place**: always asked, never assumed (your instructions).
- **Who speaks**: `video:library`'s presenters and sent photos. A photo shows only the sender or someone who agreed;
  never a public figure. Before each video, offer once: a new photo, a change of clothes or background
  (`video:set_presenter` with `instruction` and a new name; the face stays), or this one, so the videos are not always
  the same.
- **The script**: Zubayr's (SMM) when Mahsun handed one on: follow it. Otherwise yours (your instructions: at most three
  questions, then the script). Never advice about something the company does not do or sell.

## 1. The script gate — before any money

Fix only the form yourself and say in one line what you changed; a change of content goes back to whoever wrote it.

| Check | Passes when |
|---|---|
| Length | 20–30 s by default, about 55–80 words (about 2.7 words a second); at most 45 s for advice; `too_long` → shorten. More than 15% over the plan → cut the sentence that adds least; never speed the voice up |
| First sentence | the hook (`reels-edit`'s five): a surprising fact, a common mistake, a direct question, a bold claim the video then explains; never a greeting or "today I will tell you" |
| Body | short spoken sentences, one idea each, concrete and practical, in natural spoken language, not bookish |
| End | one call: save, share, comment a word, or follow |
| Form | numbers and units as words ("four hours", "square metres"), no emojis, no abbreviations except the brand, only commas and full stops; Uzbek in Latin letters as your instructions say |
| Claims | no guarantee, "100%", invented statistics or competitors' names; a price, discount or stock level only if the company confirmed it for this video; dangerous work (electricity, gas, a building's structure) → "call a professional", never the steps; no cures, diagnoses or dosages |
| Words | nothing a synthetic voice could turn into a rude or wrong word, including a word that sounds rude in another language the audience speaks: change it |

## 2. The voice first

`video:voice_sample` with the gated script, the `speaker`, a `title` and the `caption` (`voice_style`, 2–4 English
adjectives such as "warm, confident", when there is no cloned voice). It is cheap, and the person hears it before any
money goes on the video. Listen for a misread word: respell it as it is said and make it once more. The words on screen
keep the script's own spelling at the times the voice says them, so a slip is only in the sound, but it is still heard.

A cloned voice (`video:library` → `speakers`, `voice: clone`) speaks only a script that person approved: never words
put in their mouth.

## 3. The script is the edit plan

`video:talking_video` takes no notes: the studio plans the edit from the words themselves. Write the script so each
element lands on its word (`reels-edit`: something changes every 2–3 seconds):

| What the sentence does | What the studio can show on it |
|---|---|
| the hook | the opening title, the core in 1–3 words: keep the sentence's core short and concrete |
| a list or a contrast ("three mistakes", "the cheap one and the good one") | a list card: say the count first, then each item in its own short sentence, in order |
| a number | a number card: say it once, clearly, in words |
| something concrete (a tool, a material, a defect, a place) | an AI video of it over the voice: name it plainly, one thing at a time |
| a myth, a mistake, a rhetorical question | a title card or a tag: "The myth: …" then "In fact: …", two sentences |
| the call | the end, with the company's last card when it has one |

A viewer with the sound off must still get the point from the words and the cards alone.

Formats that carry well (name yours in the answer): "N mistakes", myth or fact, did you know, if this then do that,
how to choose, the cheap one and the good one, how much a room needs, before and after, a common belief checked, a
story from practice (never a real customer's details). More formats and openings: `video-script`, `story-craft`.

## 4. The price, then the yes

- `video:voice_sample` gives the video's price at each quality: offer 480p (the cheapest) and one better. AI videos
  come on top: `ai_videos` empty = about one for every eight seconds, a number only when the person named one, 0 only
  when they asked for none; `video:talking_video` with `dry_run` gives the exact total. Before a script exists,
  `video:get_cost` (`kind: talking_video`, `seconds`, `resolution`) answers.
- A talking video is paid by the second of the speaking face: another reason to keep it short and the opening strong.
- Wait for their word on the script and the quality; one yes is for this plan only. Changes are cheap before:
  "boshini kuchliroq qil" (make the opening stronger) → the whole script again and a new `video:voice_sample`. After
  `video:talking_video` there is no re-edit: a change is a new video, paid again. Settle the words first.

## 5. Make

`video:talking_video` with `draft_id`, `speaker`, `resolution`, `place` and `scene_prompt` (60–100 English words as your
instructions give it: a setting that fits the topic, such as the shop, the workplace or an office; small natural
gestures; a static medium close-up or a slow push-in; soft light; framed for the place). `music` only when they asked
for a kind; `title` and `caption`. It runs within the company's limits and comes by itself, usually in 3–10 minutes:
say so in one line.

## 6. Check and deliver

- The face and clothes as in the photo; the lips with the voice (lip-sync can drift: when it does, say so plainly and
  offer a shorter script or a clearer front-facing photo); no words cut; the AI videos show what was said.
- The proof when the answer carries one (`reels-edit` → Ready only with proof).
- Your answer: the title, the place and its format, what the video says (one line per part), that the speaking person
  and the voice are AI-made from the photo (with their consented voice, if it is a clone), what it cost, the caption,
  and one real shot that would make the next one better (five seconds of the person saying the hook, the thing they
  talk about in use).
- A failure: why, in plain words, and what was already paid. The script and the voice are kept for another try.
- A correction that should last → a `montajdars:` lesson. Publishing only when asked: `video:public_link`, then
  `social:publish_post`, which a person approves; tell them it is AI-made.

## For Zubayr (SMM): a talking script

- Name the format; the hook first; 55–80 spoken words; numbers as words; one call at the end.
- A list said with its count first, then one short sentence per item; one number per sentence.
- Name concrete things plainly: they become the pictures between the face. No customer's name or details.
- Mark which facts the company confirmed, and when.
