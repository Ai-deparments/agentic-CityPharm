---
title: A film of several shots — turning a screenplay into make_film
for: [montage]
about: "A screenplay with several shots, camera angles, someone from the audience or silent moments: how to turn it into make_film's shots, the one question to ask, the direction rules, and what happens after the yes."
source: "Built 2026-12-01 for a live bot's multi-camera stage scenes; the direction rules are its owner's notes on the first film, the limits are the account's own answers that day."
---
# A film of several shots — turning a screenplay into make_film

A single talking clip is one shot. A film is several: different camera angles, a silent look across the hall, somebody
from the audience answering, applause at the end. Each shot is made separately with the same character sheet and the
same setting, then they are cut together with the person's own recordings, the hall's murmur, the applause and
word-by-word captions.

## When it is a film

More than one shot in the text — "KADR 1, KADR 2", "Kamera A / B", someone else speaking, a silent pause. Then it is
`talking-film:film_estimate`, one question, `talking-film:make_film`. Never build it from `creative:person_video`
calls: nobody would cut them.

One shot is made the same way (`scene: room` unless it is a stage): the finished file then carries the original
recording, the lips are fixed inside the approved price and the clip comes by itself.

## The setting: written once, in English

One paragraph that every shot shares, so seven separately made shots look like one evening:

```
A large business conference hall at night. One wide stage at the front with a big dark-blue LED screen behind it,
showing no text. About 150 people seated in rows facing the stage. Warm stage lighting from above, the hall darker.
The man from the reference photos wears a dark navy suit, a white shirt, a blue tie and one small black lapel
microphone clipped to his tie; no headset, no other microphone.
```

Clothes, light and place go here and nowhere else. `person` is how the prompts call them ("the man from the reference
photos"), never their features.

## Each shot

| Field | What goes in |
|---|---|
| `camera` | English: the angle and distance, and what happens. "Medium shot from the left wing of the stage at 45 degrees, waist up. He walks to the centre of the stage, stops and looks at the audience." |
| `speaker` | `person` (the one of the sheet), `other` (somebody in the audience) or `none` (a silent shot) |
| `line` | the words, Uzbek in Latin letters, names as they are written, with tags. Empty for a silent shot |
| `recording` | instead of `line`: a file from `voiceover:recordings` the person already heard |
| `seconds` | only for a silent shot: 2–8 |
| `sfx` | `applause` on the shot where the applause begins |
| `shows_person` | leave it out: yes for their shots, no when somebody else speaks |
| `looks_at` | `audience` (on a stage by default), `person` (the one they talk to), `camera` (rare on a stage) |

`other_person` (English, once): how the other one looks — "a man in his early thirties in a grey blazer and an
open-collar shirt, short dark hair, standing up in the third row". Their voice is the ready-made one set on the
Connections page, or `other_voice`.

## Camera angles that read as a live event

Never from behind the audience's heads. Change the angle on every cut:

- **A** — from the left wing of the stage, 45°, waist up
- **B** — wide, low, from the side wall of the hall: the stage and the first rows side-on
- **C** — close-up from the right side of the stage: face and one hand, three-quarter profile, looking at the hall
- **D** — on the stage, looking out over the hall: the audience member, with only rows behind
- **E** — front of the first row, off to one side, slightly low, chest up, slow push-in; they look over the camera to
  the rows, not into it

Two shots in a row from the same camera look like a mistake; `film_estimate` says so in `notes`.

## Direction

Every one of these is written into each shot's prompt by the package, so it holds when a screenplay forgets it. Write the
screenplay with them anyway.

1. **On a stage they talk to the hall, never to the lens.** Cameras watch from the side.
2. **Picking someone out, they look at that person.** "Siz. Ha, siz." is said to the man in the third row: from the side
   of the stage, three-quarter profile, `looks_at: person`.
3. **The audience member is filmed from the stage**: behind them only more rows and the back wall.
4. **There is one stage.** Nothing in any shot may show another.
5. **One microphone, the same in every shot.** No photo of the character sheet may hold one either: a podium photo taught
   the model to add it.
6. **Talking shots are medium or closer.** A face too small to read cannot carry lip-sync; a wide shot is for silence, a
   reaction or the applause.
7. **Names are written as they are spelt.** The voice says them the Uzbek way by itself, the captions keep the spelling.

## Lines

Short per shot. The longer a shot runs, the more the face drifts: above about 13 seconds, two shots from two cameras. A
shot is at least 4 seconds, so a two-word line costs 4. At most 10 shots and 60 seconds together.

## The one question

`talking-film:film_estimate`, then one message in their language:

```
Film: 7 kadr, ~37 soniya. Kamera: A, B, C, D, A, E, B.
Narxi: 93 kredit, lab tuzatish va qayta urinish bilan ko'pi bilan 199. Balans: 720. Tayyor bo'lishi ~20 daqiqa.
Boshlaymi?
```

Say both numbers and the balance; when it is not enough, say that instead of asking. A `refused` in the answer is the
company's limit: say it as it is.

## After the yes

`talking-film:make_film` with exactly the same shots. Its approval shows every word and the most credits; tell them to
press it (someone whose requests are approved by themselves sees no button). Then everything happens by itself: the
voices, every shot at the same time, the check of each talking shot and the lip fix where the mouth drifted, up to three
tries of a failed shot, the cut, the captions, the hall and the applause, and the film in the chat it was asked in. Never
above the approved number.

Say one sentence — "Film yasalmoqda, ~20 daqiqada shu yerga keladi" — and stop: no follow-up, no checking. Asked how it
is going: `talking-film:film_status`.

## When something is not right

- **It stopped** (a shot failed three times, the network): `talking-film:film_again` makes only what is missing; what is
  finished is kept and not paid again.
- **One shot came out wrong** ("3-kadrda kameraga qarab qolgan"): `film_again` with that shot's number and a clearer
  `camera`, or a new `line`; its price is in the approval.
- **With or without captions**: `film_again` with `captions`: a new cut from the same shots, free.
- **They changed their mind**: `talking-film:stop_film`. What was already started is paid for; say so.
- The report names shots whose lips were not fixed or whose face should be looked at: say those first.

## What it costs

Every second of every shot at the shot price, at least 4 seconds each; the lip fix only on talking shots that need it
(`cost-control`). A seven-shot, 37-second film: about 93 credits, at most about 200.
