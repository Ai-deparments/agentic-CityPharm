---
title: Clips from a long talking video (podcast, interview, live, lesson)
for: [montage]
about: "Cutting Reels from a long talking video with video:open_source, video:suggest_clips and video:cut_clip: getting the right part, the five tests of a good moment, what to show the person, the hook and stressed words, cards and AI videos through notes, re-edits, and what to say with each clip."
source: "marketolog skills/montajchi/podcast-clips, adapted to the video studio"
---
# Clips from a long talking video

A viewer decides in the first two seconds. A good clip is a **complete small story**: it opens on its strongest
sentence, makes one point and ends when that point lands. The studio does the cutting, the framing and the words on
screen; your work is getting the right part, judging the moments, and saying exactly what to change. The general craft
(the five hooks, the 15–35 s shape, subtitles, loudness, the proof) is in `reels-edit`; a moment with a small arc (a
problem, a turn, an answer) is in `story-craft`.

## 1. Get the video — `video:open_source`

- Where it goes comes first (`place`): ask in one line and start `video:open_source` in the same step, so nothing
  waits (your instructions). Cut only after they answer.
- A link or a file sent in the chat → `source`; several parts → `parts` in their order, joined into one video.
- A named part ("14-daqiqadan 17-gacha", "10:00–14:00") → `from_second` and `to_second` counted from the start of the
  original (840 and 1020). Only that part is fetched and written down, with a margin so the sentences at its edges come
  whole. Only a start named → the minute from it; only an end → the minute before it.
- Then, by the part's length:
  - up to 3 minutes → `video:cut_clip` with the same `from_second` and `to_second`: cut as asked. The studio takes a
    sentence whole when its border lies within about 6 s of the named time, otherwise it cuts on a word border;
  - longer → `video:suggest_clips` with the same `from_second` and `to_second`: the best moments inside it;
  - under 5 seconds → the tool refuses: ask for clearer edges.
- Longer than 3 hours is not taken. A file bigger than the chat takes: a link to the file, the video in parts, or the
  file put on the server in the company's `video/sources/` folder by a person.
- A video site's link opens only where the company switched downloading on; otherwise the tool says so: ask for the
  file or a link to the file itself. A video site sometimes refuses a server: then a Drive or Instagram link, or the
  file. Never promise a download that did not happen.
- Someone else's video: ask once whether the company may use it.

## 2. What is said — written down once

`video:open_source` writes the speech down word by word, paid once per video (by the hour of speech). Opening it again
costs nothing, and a part opened before is reused; a named part is written down alone, so a three-hour stream costs what
its four minutes cost. Give `language` (uz, ru, en) when the video is not in the company's language; words that came
out wrong → `video:open_source` again with the right language (written down, and paid, again). When it comes back
`in_progress`, say in one line that it is opening and carry on when you are told it is open, without asking again.

## 3. Choose the moments

`video:suggest_clips` gives 3–5 moments, best first, each with a score, a title, why it grabs attention and its times in
the original. Before you show or cut any, read each against five tests:

| Test | Passes when |
|---|---|
| First sentence | a claim, a number, a question, a mistake, the start of a story; not "and", "but", "that is why", a greeting, or a line that needs what came before it |
| Self-contained | a stranger understands it without the rest of the video |
| One idea | one point, one example, no change of topic inside |
| Ending | the last sentence completes the thought (an answer, a punchline, a tip); never mid-list |
| Length | 20–75 s, 25–60 ideal; a named part may run to 3 minutes |

Prefer moments with numbers, a concrete product or mistake as the speaker names it, a strong opinion, a short story, a
question the audience really asks. Skip small talk, inside jokes and unclear sound; promises ("guaranteed", "100%"),
prices nobody confirmed, medical or legal promises, dangerous do-it-yourself advice (electricity, gas, a building's
structure), and attacks on people or competitors. A suggested moment that fails a test is dropped with a few words on
why; ask `video:suggest_clips` again inside a narrower part when the right moment is near it. Moments never overlap.

**What to show** — one block per moment, best first:

```
1. ★ 9 · 41 s · from 12:05
«The title, up to 60 characters»
Why it grabs: one sentence.
```

Then what opening the video and finding the moments cost, and one line that a part can be named instead ("or name a
part, for example «from 14 to 17 minutes»").

**When to ask and when to choose:**
- a long video sent with no instruction → show the moments and cut the ones the person picks;
- "o'zing tanla" (choose yourself) → cut the best two or three, one after another;
- Mahsun handed the work on with the place named and no moment chosen → cut the best one and list the others for him.

## 4. The framing

The studio finds the speaker in the frames and frames the face. It changes shots by sentence: close for the important
or emotional lines, medium as the rhythm, and from a landscape video now and then the whole wide shot. A shot that is
mostly a title or a slide is shown whole on a blurred ground, so its words are not cut. Look at the result for what it
can still get wrong, and name it with its time:

- the main speaker is the person seen in most frames; in an interview the camera switches between people, and the
  framing must follow who speaks, never an empty part of the frame;
- two people in one wide shot, a product demonstration or a screen → a wide shot keeps them whole;
- a speaker who walks across the frame → a wider shot.

Notes can change shot sizes by time ("0:12–0:18 wide: both people are talking"). A framing still wrong after a note:
say so plainly; never promise what a note did not fix.

## 5. Words on screen

The studio writes the opening title, the word-by-word subtitles and the stressed words; you check them and correct
them through notes.

- **The hook** is the clip's promise in the company's words, not a quote of the first sentence: 2–5 small words of
  context above ("most people never notice"), the core idea below in 1–3 words, short enough to be huge ("3 MISTAKES",
  "18 MONTHS"). It is on screen for about two seconds; the subtitles start after it. Never a promise the clip does not
  pay off. To change it, give the exact words in notes (Uzbek with ʻ and ʼ, as `reels-edit` says).
- **Stressed words**: in about every second sentence at most, 1–3 consecutive words exactly as said (a key noun, a
  strong verb, a result, a number); never filler. They come four ways (tall letters, bold capitals, on a coloured
  background, serif italics): ask for one by its word.
- **The end**: the company's account and last card come from its brand settings, when it has them. Never imitate them
  with words on screen.

## 6. Cards and AI videos — when the clip drags

A talking head on its own loses viewers. The studio cuts in cards by itself: 3–5 a minute at the strongest moments,
never on the first or the last sentence, each about three seconds while the voice goes on, at least six seconds apart.
When the person finds it dull ("dinamikroq", "zerikarli", "ko'proq rasm"), or a clip over 30 s feels flat, ask in notes
for more or better ones by what is said:

| What is said | Ask for |
|---|---|
| the core idea, a punchline | a title card: 1–3 words in capitals, 2–5 small words, picture tiles of simple things |
| a list or a contrast ("three mistakes", "cheap and good") | a list card: a 1–3-word headline, 2–4 items of up to 4 words, in the order said |
| an important number | a number card: the digits and unit as said, a 1–3-word label |
| a rhetorical question, a short punchline | a tag over the speaker, up to 5 words |
| something concrete and visual | an AI video of exactly that (below) |

Tie each to the word it shows ("the list card when he says 'three'"); never the same kind twice in a row. Only numbers
the speaker says; never a price, discount or guarantee nobody confirmed.

The company's own photos and clips cannot be cut into a clip: the speaker, the cards and AI videos are what the studio
has. If asked, say so in one line and offer a card or an AI video of the same thing.

**AI videos** (four seconds of exactly what is being said, up to three): only when the person asks for them in this
request ("AI video qo'sh") → `ai_video: true`; they stay with that clip until taken away (`ai_video: false`). Never on
your own. Their price goes into the line you say before cutting (`video:get_cost` with `kind: clip`, `ai_video: true`).

## 7. Cut, check, deliver

- `video:cut_clip` with `source_id`, the clip's number (or `from_second` and `to_second`) and `place`. In progress → it
  comes to the chat by itself: say so in one line.
- Completed → the proof (`reels-edit` → Ready only with proof). When it matters (the first clip for a brand, a change
  asked twice), watch it with `video:watch_video`: the hook readable in the first second, the right person framed, no
  word cut, no card on the first or the last sentence.
- Several clips: cut the best first; once the person has seen it, the next ones, carrying their corrections over.
- A change = `video:cut_clip` again for the same clip (`video:library` gives its `source_id`, `from_second` and
  `to_second`) with `notes` in clear English. The studio keeps a clip's last five notes and applies them all, so a new
  note adds to them; when it reverses an earlier one, say so ("instead of the list card at 0:12…"). One change per round
  and at most two rounds of your own fixes. Another part of the video is a new cut, not a change.
- What cannot change: where it is cut (another part is another clip), music (a clip has none: the voice is the
  speaker's own), fonts and colours. Say so in one sentence and offer what can.
- Another place (a Story after a Reel): `video:cut_clip` again with the new `place`: the same edit, nothing new to pay.
  A Story longer than 59 s: only its start is published.
- A correction that should last ("the hook is slow") → a `montajdars:` lesson (your instructions).

## What to say with each clip

The file goes by itself. Your answer: the title → the place and its format → the proof in one line → the source (its
title, channel and the part in the original, from `video:library`) → why this moment, in one line → what it cost:
opening the video (once), finding the moments, the clip, AI videos if any, every figure from the tools. With several
clips, one line on which to post first and why. Publishing only when asked: `video:public_link`, then
`social:publish_post`, which a person approves (the exact post and its caption).
