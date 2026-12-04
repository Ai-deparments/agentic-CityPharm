---
title: Sound design for reels and adverts
for: [montage, smm]
about: "Before choosing the music and the sound of an edit or an advert: what the studio already does by itself, the music brief, cutting on the beat, effects only where something happens, silence as a tool, the voice first, the loudness, and how to check it by listening (watching) again."
source: "the studio's own sound chain (render.py, advert.py), the reels-edit topic, and the editing practice of HyperFrames' reverse-any-video (heygen-com/hyperframes, Apache-2.0), in our own words"
---
# Sound design for reels and adverts

Most people watch the first second with the sound off and the rest with it on: the picture must work silent, and the
sound must make the moments land. Sound is not decoration: every sound marks something that happens on screen.

## 1. What the studio does by itself (do not ask for it again)

- Levels the whole video to Instagram's loudness: **−14 LUFS**, true peak about **−1.5 dB** (the `proof` shows it).
- A **soft whoosh** under each card that cuts in over a clip.
- In an advert with a voice, the **music steps back under the voice** and ducks further while she speaks.
- Makes the **music** itself (no track is downloaded from anywhere): its mood comes from the brief and the notes.

## 2. The music brief (in the notes, in English)

Say the mood, the energy and the tempo, and what it must not be:

> Music: warm, modern, upbeat, light percussion, about 110–120 BPM, builds slightly into the product reveal, no vocals,
> nothing dramatic or cinematic.

Match the brand and the product: skin care and hair care calm and clean (90–110 BPM), sport and energy faster
(120–140), luxury slow with space. A reference video's energy (edit-like-a-reference) wins over these defaults.

## 3. Cut on the beat

A cut on a musical accent feels intentional; a cut just off it feels like a mistake. Ask for it in the notes ("cut on
the music's accents"), then check: `watch_video` on our result gives `cuts_on_accent_pct` against `accent_chance_pct`.
Well above chance (for example 60 % against 30 %) means the cuts follow the music; near chance means they do not: ask
once more, with the reference's number if there is one.

## 4. Effects only where something happens

| Moment on screen | Sound | Note |
|---|---|---|
| A card or a title cuts in | a soft whoosh | the studio adds it |
| The hook's first frame | a short hit or a punch | ask in the notes: "a short low hit on the first frame" |
| A product reveal | a riser into it, a short silence, then the hit | the silence sells the reveal |
| A price, a number, a result on screen | a light pop or click | one, not on every word |
| A transition between scenes | a whoosh along the move | only when the picture moves |

Rules: one effect at a time; never under a spoken word that matters; quieter than the voice, always; no effect on
every cut (it becomes noise). The studio's own effects are the whoosh and the music; an effect asked for in the notes
may not be added: check by watching, and say so if it is missing rather than claiming it.

## 5. Silence is a tool

A short silence (0.3–0.6 s) before the reveal or the call makes the next moment louder. A reference's `silences` show
where it uses them. Never leave silence at the start: the first second needs either the voice or the music.

## 6. The voice comes first

When someone speaks, the words win: music low, no effect under a key word, no music change mid-sentence. Our models
do not speak Uzbek: an Uzbek advert is generated silent and the voice is added separately (the woman's voice of the
studio, or a recorded one), never asked of a video model.

## 7. Before handing over

Watch our result once more with sound in mind: the first second has sound, the cuts follow the music (section 3), every
effect sits on an event, the voice is clear over the music, and the `proof` shows about −14 LUFS. Say what you checked.
