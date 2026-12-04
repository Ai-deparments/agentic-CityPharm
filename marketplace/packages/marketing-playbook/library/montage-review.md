---
title: Montage review (a scored check before a video is called ready)
for: [montage, smm]
about: "Before saying a video is ready, handing it on or publishing it: who can check what, the 0/1 checklist (measured from the tool's answer, then seen), the items a video is never called ready with at 0, the thresholds, one fix per round with the studio's tools, and the three-line report."
source: "marketolog skills/montajchi/montage-review (with the QA list of skills/montajchi/motion-graphics/references/video-system and one rule of motion-graphics), adapted to the video studio's proof, notes and video:job_status"
---
# Montage review: score it before you say "ready"

`reels-edit` → Ready only with proof gives the numbers a finished file carries. This topic scores the whole video,
decides what to fix first and how, and how to report it. Every item is **0 or 1**, measured as its test says, never
guessed. An item that does not apply (no speech, no AI shots) is left out of the count, not scored 1.

## Who can check what

- **From the tool's answer, no eyes needed**: `proof` (`seconds`, `width`×`height`, `fps`, `lufs`, `true_peak`,
  `faststart`) on a finished `video:cut_clip` or `video:ad_video`, and from `video:job_status` for any finished job
  (`video:talking_video`, `video:product_ad` and `video:photo_video` too); `notes` (what could not be done);
  `video:job_status`'s `said` (what is said in the video); `video:ad_video`'s `product` and `caption`; and what you sent
  yourself (the script, the brief, the notes, the number of AI videos, the place).
- **By eye**: `video:watch_video` when it can open the file (the company's Instagram reels and posts, a file in its
  `videos/` folder, YouTube and TikTok where the company switched them on). A finished studio video is not among them
  until it is published; the person who asked sees it anyway, because it comes to the chat by itself. Then put two or
  three yes/no questions with your answer, only for the by-eye items that matter most for this kind of video: a talking
  video, the lips and the face; a clip, the framing and the hook; an advert, the product as it really is.
- **An item nobody checked is not a 1.** Report it as unchecked ("17 of 18 checked, the lips not yet"); never a full
  score over items nobody saw.

## The checklist

**Measured** (the tool's answer):

| # | Item | 1 when |
|---|---|---|
| 1 | Size | `width`×`height` is the place's: reels, story, tiktok, shorts 1080×1920; post 1080×1350; youtube 1920×1080 |
| 2 | Length | as planned and as asked; a Story over 59 s says that only its start is published |
| 3 | Loudness | `lufs` within −16…−12 (−14 is the aim), `true_peak` at most −1; silent only when the task wanted no sound |
| 4 | Plays at once | `faststart` true |
| 5 | Nothing dropped | `notes` empty, or each note told to the person (AI videos missing because a balance ran out, a part not found) |
| 6 | Claims | `said` and the caption carry no price, discount, size, stock level, guarantee, "100%", "number one", invented statistic or competitor's name that nobody confirmed for this video; dangerous work only as "call a professional"; no cures, diagnoses or dosages |
| 7 | Brief | it is what was asked: the moment or the part, the shots, the length, the language, the place |

**Seen** (by eye):

| # | Item | 1 when |
|---|---|---|
| 8 | Framing | in every frame the speaker's face or the product is whole inside the picture, nothing cut by the edge, no black bars; a slide or a title shown whole |
| 9 | First frame | a clear subject (a face, the product in use, the result) and the hook's words from the first frame; the frame at about one second, the preview and often the cover, shows them too, and the cover's words survive the feed's 4:5 crop |
| 10 | Subtitles | readable, inside the safe zone (`instagram-formats`), never over the face or the product; Uzbek with ʻ and ʼ |
| 11 | One text at a time | no sentence shown twice: the hook repeated by a subtitle, a subtitle under a card that says the same |
| 12 | Words on screen | spelled right, in the video's language, short (the card limits in `podcast-clips` §6), nothing invented; each card or stressed word appears **on** the word it shows, not after it, and stays still long enough to read |
| 13 | Lips | in every talking part the mouth moves with what is heard (two moments checked); an AI shot's mouth stays closed |
| 14 | Voice | no misread word or swallowed piece (the person heard `video:voice_sample` first, slips were respelled); the subtitles say what the voice says |
| 15 | Alive | something changes every 2–3 s (`reels-edit`); no still picture longer than about 2.5 s; no shot twice; a talking part over 30 s shows something other than the face at least every 12 s |
| 16 | Shows, not tells | when the voice names a thing (the product, the place, the result), the thing is on screen: the real one, an AI video of it, or a card |
| 17 | Not a slideshow | at least half the time is moving footage (real or AI); the product shown doing its job in at least two shots; at most two cards on a plain ground (the opening, the brand's last card), the others over moving pictures; shot lengths vary, never 3, 3, 3, 3 s |
| 18 | Sound throughout | a voice or music from the first second to the last, never only effects over silence |
| 19 | Facts on screen | no fake-looking figure (a phone of repeated digits, "test", "123"); one phone at most; every number on a card is one the company or the person gave |
| 20 | AI shots | none of the tells (`ai-shots` §8) |

## Never called ready with a 0

A 0 on **6, 11, 13, 14, 17, 18 or 19** is the first thing fixed. Until it is fixed the video is not called ready, not
handed on for publishing and not published: say plainly what is wrong and what the fix costs. When it cannot be fixed
here (lips that did not follow the voice after a try), say so and let the person decide.

## Thresholds

Count the zeros among the items that apply:

- **0–2 zeros**, none of the items above: ready. Name what is weak.
- **3–4 zeros**: fix the one the viewer notices most (the first frame, then the words, then the rhythm), then deliver.
- **5 or more**: rethink, do not patch: another moment, other shots, another format (`reels-assembly` §3).
- **At most two fix rounds of your own.** Then deliver the best version and say what is still weak.

## One fix per round, with the studio's tools

One change per round, so you know what worked. A paid fix waits for the person's yes, with its price said first.

| The 0 | The fix |
|---|---|
| size | the same call again with the right `place`: the same edit and pictures, nothing new to pay. A video is never published in another place's shape |
| loudness, true peak, faststart | the studio levels the sound; say the numbers plainly. A source whose own sound is broken needs a better source |
| framing | `video:cut_clip` again with `notes` and the time ("0:12–0:18 wide: both people are talking") |
| weak first frame or hook | `notes` with the hook's exact words, or another part (a new cut). A talking video or a product advert: a new script and `video:voice_sample` (cheap) before a new video (paid again) |
| cut mid-thought | another cut with `from_second` and `to_second` on sentence borders (`video:library` gives the clip's times) |
| subtitles over the face | `notes`: a medium or wide shot at that time |
| a sentence twice, wrong or long words | `notes` with the exact words, or "no title card at 0:05: the subtitle already says it" |
| a card late or gone too soon | `notes` tying it to an earlier word ("the list card when he says 'three'") |
| lips | say so plainly; a shorter script or a clearer front-facing photo for another try, paid again: the person decides |
| a voice slip | respell the word as it is said, `video:voice_sample` again; the video takes the new voice only as a new video |
| static or a slideshow | `notes` for more cards by what is said (`podcast-clips` §6); AI videos only with the person's yes (`ai_video` true, `ai_videos` a number, price first); footage: `video:ad_video` with cards over moving shots |
| no sound under it | `video:ad_video` and `video:talking_video` make music; a `video:cut_clip` has none, its sound is the speaker's own: say so |
| a fact | ask the person for that one fact, or take it out (`notes`, or a new script) |
| an AI tell | `ai-shots` §8 |

A change of a clip or an advert costs little: it buys no picture twice. A `video:talking_video` or `video:product_ad`
cannot be re-edited: a change is a new video, paid again, so the words are settled before (`talking-reels` §4).

## The report: three lines

In the person's language, after the file:

1. Ready or not, with the proof and the score: "Ready: 28 s, 1080×1920, 30 fps, −14.1 LUFS · 17/18 checked (the lips
   not yet: do they follow the voice?)".
2. What was fixed, in one line ("the hook shortened, the list card moved to 'three'").
3. What still needs the person: a better shot, a fact to confirm, the by-eye question.

When the work came from Mahsun (head), the same three lines go back to him, the score in the first. A video meant for a
paid advert is checked the same way; Zayn (ads) runs it from the published post through Mahsun, his campaign created
paused and switched on only with its own approval. Publishing is `video:public_link`, then `social:publish_post`, which
a person approves. A correction that should last → a `montajdars:` lesson.
