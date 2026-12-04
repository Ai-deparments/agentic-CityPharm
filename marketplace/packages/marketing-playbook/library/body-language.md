---
title: Body language — gestures, movement and intonation that look human
for: [montage]
about: "Making the person move like a real speaker: hands that rest and open on the right word, a step at the turn of the line, intonation tags that match, all timed from the recording's timeline."
source: "A live bot owner's brief of 2026-11-30 (hands together, opening at the right moment, walking, like a real person); times from ElevenLabs' own alignment; framing limits measured on that bot's clips."
---
# Body language — gestures, movement and intonation that look human

A real speaker is never still and never busy. The hands rest, then open on the word that matters, then come back. The
voice rises where the hands open. That agreement — voice and body doing the same thing at the same moment — is what
makes a clip read as a person rather than a render.

## Start from the timeline

`voiceover:make_recording` and `voiceover:recordings` give `timeline`: every phrase with its seconds, and the pauses
between them.

```
{"from": 0.08, "to": 1.52, "say": "Biznesingiz o'smayaptimi?"}
{"pause": [1.52, 2.16]}
{"from": 2.16, "to": 4.70, "say": "Demak, hamma ishni o'zingiz qilyapsiz."}
```

Every gesture is written against these numbers. Never guess the seconds from the text: when the gestures matter, make the
recording first, then the video of that recording (`recording` in `film`'s shot). Without a recording yet, name the
phrase instead of the second ("on the question he opens both palms").

## The rest position

Hands loosely clasped in front, at the waist or just above it. Every gesture starts here and ends here. Without it the
hands wander, and wandering hands are the most common sign of an AI clip.

## One gesture per phrase

| Moment in the line | Gesture |
|---|---|
| a question to the viewer | both palms open, turned up, slightly forward |
| a pause before the point | hands come together, a small nod |
| the main point | one hand forward, palm open, at chest height |
| a list ("uchta", "beshta") | counting on the fingers of one hand |
| "siz", "sizning" | an open palm towards whoever they look at |
| the closing line, the call to action | hands back at the waist, a slight smile |

At most one gesture in each phrase. Two in one phrase looks nervous.

## Intonation matches the body

The tag and the gesture go on the same phrase:

| Tag | Body |
|---|---|
| `[excited]` | palms open, eyebrows up, a small lean forward |
| `[pause]` | hands come together, the eyes stay where they are |
| `[curious]` | the head tilts slightly, one hand open |
| `[laughs]` | a short smile, shoulders relax |

A tag with no matching movement, or a big gesture on a flat line, is the mismatch viewers feel without naming it.

## Walking

Optional, and only one way: **two or three slow steps towards the camera during the first phrase, then they stop and
stay.** The camera moves back slowly at the same pace, so the size in the frame hardly changes. Talking while walking for
the whole clip blurs the face and breaks the lip-sync.

Never: walking away, turning the back, walking across the frame, fast steps.

## Framing with hands

Gestures need the hands in the frame, so the shot widens from chest-up to **waist-up** and the face fills about **20 %**
of the frame height. That is the lowest it may go: the lips can be matched again afterwards, but below 18 % the likeness
itself fades. Say it in the prompt as a number.

## Hands stay away from the face

No hand above the chin, nothing in front of the mouth, no touching the face or the tie near the collar. A hand near the
mouth ruins the lip-sync and no lip fix repairs it.

## Writing it into the prompt

After the scene, one sentence per phrase, with its seconds from the timeline:

```
Waist-up framing: his head and face fill about 20 percent of the frame height; both hands are visible.
0.0-1.5 s: he asks the question with both palms open, turned up, leaning slightly forward, eyebrows raised.
1.5-2.2 s: he brings his hands together at the waist and gives a small nod.
2.2-4.7 s: he makes his point with his right hand forward, palm open, at chest height.
4.7 s to the end: hands back together at the waist, a slight confident smile.
His hands never rise above his chin and never pass in front of his mouth.
```

The rest of the prompt — the scene, the light, the lip-sync sentence — is in `video-prompt`.
