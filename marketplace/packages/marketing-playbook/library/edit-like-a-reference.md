---
title: Edit like a reference (copy a video's style, not its content)
for: [montage, smm]
about: "When someone sends a video and says 'edit like this', 'in this style', 'make ours look like that': measure the reference with watch_video, write its style card (pace, cuts on the beat, captions, look, transitions, sound), show it, turn it into the editor's notes, then watch our result and compare the numbers."
source: "HyperFrames' reverse-any-video skill and its matching notes (heygen-com/hyperframes, Apache-2.0), the measuring discipline rewritten for this platform's watch_video, cut_clip and ad_video; nothing of HyperFrames' own renderer is used"
---
# Edit like a reference

A reference teaches a **style**: how fast it cuts, where the cuts fall, how the words look and move, the colour, the
transitions and the sound. It never gives us its **content**: never its footage, logo, music track, a person's face or
voice, or its brand name. A competitor's reel is fine to learn a rhythm from; what goes on screen is ours.

The rule that makes it work: **measure, don't guess.** Eyes see "fast and energetic"; numbers say "a cut every 1.4 s,
71 % of them on the beat". The editor follows numbers.

## 1. Watch it properly

`watch_video(source, frames=20–24, bucket_seconds=1)` for a reel (the deep breakdown runs up to 5 minutes). For one
moment that matters (the hook, a title, a transition) look again closely: `start`/`end` around it with `fps` 3–5, so
one- to three-frame events are not missed: a flash at a cut, a word that pops in, a blur between shots.

## 2. Write its style card

Fill these from what watch_video measured; write "not seen" rather than inventing.

| Line | From | Example |
|---|---|---|
| Length and shape | duration, the place (9:16, 4:5, 16:9) | 24 s, 9:16 |
| Pace | `cuts_per_minute`, `median_sec`, `shortest_sec` / `longest_sec` | 42 cuts/min, median 1.3 s, never over 3 s |
| Cuts on the beat | `cuts_on_accent_pct` against `accent_chance_pct` (well above chance = cut to the music) | 71 % on accents (chance 30 %): cut on the beat |
| The hook | what changes in the first 1–3 s (the frames at the start) | a result first, then the problem |
| Words on screen | how each caption arrives (pop, scale, word by word, typed, fade), where it sits, how many words at once, weight, colour, outline or shadow, how it leaves | 1–3 words, pop in, lower third, heavy white with a black outline, hard switch |
| Look | `colors`, `warmth`, the light | warm, high contrast, creamy whites |
| Transitions | what happens at the cuts: hard cut, blur flash, zoom punch-in, whip, dissolve | hard cuts, a zoom punch-in on every 3rd |
| Silences | `silences`: a pause before a reveal is a choice | 0.4 s silence before the product |
| Sound | music energy and tempo, whether it ducks under the voice, the effects heard (whoosh, hit, pop, riser) | upbeat, ducks under voice, whoosh on each card |
| Ending | the last 2–3 s | product centred, a held frame, one call |

Show the card to the person in 5–7 short lines and ask one thing only if it matters ("keep their speed or calmer?").

## 3. Turn the card into the editor's notes

The studio edits from `notes` (English, clear instructions) in `cut_clip` and `ad_video`, and from `seconds`, `place`,
`voice` and `ai_videos`. Write the card into the notes as instructions with numbers, for example:

> Pace like the reference: a cut about every 1.3 s, never a shot over 3 s. Cut on the music's accents. Captions 1–3
> words at a time, popping in, lower third, heavy white with a thin black outline, hard switches. Warm high-contrast
> look. A short whoosh on each card. Hook: show the result in the first second. End on the product centred for 2 s.

What the studio does by itself (word-timed subtitles, a whoosh under cards, music under the voice, −14 LUFS) does not
need repeating; what differs from its default does.

## 4. Check ours against the reference

Watch our finished video with the same `watch_video` settings and compare the numbers line by line: cuts per minute,
median shot, cuts on accents, warmth, the hook's first second, the length. Close (within about 20 %) is a match; say
the lines that are off and fix the biggest with one more pass of notes. Then hand over with the studio's `proof` and
one line on how close it came ("pace 40/min vs 42, cuts on beat 64 % vs 71 %").

## Do not

- Do not copy their footage, logo, music, a person's face or voice, or their text word for word.
- Do not claim a match without the second watch: say what was measured.
- Do not stretch our footage to their length: when we have less material, keep their pace and end sooner.
