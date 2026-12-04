---
title: Story craft for short video (Egri and Seger)
for: [montage, smm, copywriter]
about: "Before a story advert, a reel with a plot, AI clips or an edit plan: the premise in one sentence, the three sides of a character, rising conflict, transitions, the three-act timings for 30 s, 60 s and 3 min, setup and payoff, rewriting in layers, and the check before generating."
source: "Bobur's montajor agent (github.com/Bobur2050/montajor-agent): recipes/craft/story-craft-egri-seger.md — notes on Lajos Egri, The Art of Dramatic Writing, and Linda Seger, Making a Good Script Great, adapted to AI video and editing; the books themselves are not here"
---
# Story craft for short video

A model gives a beautiful picture; **the meaning comes only from you**. These rules make a 30-second advert feel like a
film and not like an "AI clip". Use them while building the scenes, before any prompt is written, and in an edit plan
for footage still to be filmed.

## Egri — the story starts with the character

1. **Premise.** Every video proves one sentence: [a trait of the character] → [action or conflict] → [the inevitable
   result]. Example: "overcoming fear gives freedom". The palette, camera language, pace of the cut and the music all
   come from this sentence. A scene that does not prove it is extra: cut it.
2. **The three sides of a character.**
   - Physical → one reference card or character ID: the same face, hair, age and clothes in every clip.
   - Social → shown through the place, costume and props, never explained in the voice-over.
   - Psychological → body language in the prompt. Not "happy" but "her jaw sets, she looks down, then her shoulders
     relax". This is the layer that makes an AI frame alive.
3. **Conflict only rises.** Static is boring, jumping is unbelievable. Across clips the shot narrows (wide → medium →
   close → extreme close), the camera speeds up, the light hardens.
4. **Unity of opposites.** The character cannot simply walk out of the situation, even in 30 seconds. The opposing force
   is equal.
5. **Orchestration.** Two characters never look alike: different silhouette, colour, pace and position in the frame.
6. **Transition** (the layer lost most often). An emotion never jumps; it moves step by step: love → indifference → doubt
   → displeasure → hatred. Spread a change over at least two shots; the last frame of one clip is the first of the next.

## Seger — writing is rewriting

The first generation is a draft, not the result. A professional fixes the draft in a system.

1. **Three acts, timed.**
   - 30 s advert: 0–6 s hook and trigger · 6–22 s two rising obstacles · 22–30 s the answer and the call to action.
   - 60 s reel or video sales letter: 0–8 s the problem · 8–45 s three obstacles and a midpoint · 45–60 s climax and offer.
   - 3 min mini-film: 0–45 s the world and the hero · 45–135 s pressure and a midpoint turn · 135–180 s climax and close.
2. **The trigger in the first 3 seconds.** The hook in the first frame; introductions come later.
3. **Setup and payoff.** A prop in the first clip comes back in the last. This one detail is what makes a video a film.
4. **Turning point.** A visual change (place, light or music) at the turn: attention lights up again there.
5. **Character arc.** The first and last frames share the composition, but the character's state is different. Cheap
   and strong.
6. **Subplot** only in formats longer than 60 s. In a short reel a second line lowers conversion.
7. **Theme** is shown in the last frame or line, never said.
8. **Rewrite in layers.** Each pass has one goal: 1) structure, 2) character, 3) dialogue and rhythm, 4) polish. The same
   when iterating a prompt: **never change five parameters at once**, or you will not know what worked.

## Applying it here

- **An AI clip or a chain of clips** (`creative:generate_video`): the premise and the character card first, then each
  clip's one action; the next clip starts from the previous clip's last frame (the ai-video-prompt topic). The model's
  prompt structure is in the ai-video-models topic, the camera layer in camera-realism.
- **An advert from footage** (`video:ad_video`): put the premise and the turn into `brief` in the person's own words
  plus every fact they gave; the footage decides the rest. A change goes as `notes` with one goal per pass.
- **An edit plan for footage still to be filmed**: number the cuts by the act timings above, mark the turning point and
  the prop that pays off, the first 1–3 seconds the hook.
- **A clip cut from a long video** (`video:cut_clip`): prefer moments that hold a small arc (a problem, a turn, an
  answer); in notes, a card or a stressed word at the turn.

## The check before generating

- Does the premise fit in one sentence, and does every clip prove it?
- Is the trigger or hook in the first 3 seconds?
- Does the conflict rise in every clip (not static)?
- Does the emotion move in steps (are the middle states there)?
- Is body language written in words (the psychological layer)?
- Is the character reference the same in every clip?
- Did the set-up detail pay off? Does the last frame answer the first?
- Watched without sound, is the structure still clear?
