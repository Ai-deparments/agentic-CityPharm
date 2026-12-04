# Videos of a real person in their own cloned voice (Ammor)

`marketing.montage` (Ammor) makes short vertical videos in which a real person says a line, with their own face (a
character sheet of six photos) and their own cloned voice: Reels, hooks, the founder talking to the camera. The method is
eleven topics of the marketing playbook (start: `00-kreator-video`), measured on Higgsfield and ElevenLabs on 2026-11-29 to 12-01.

It is one more kind of work of the studio's agent (docs/video.md); what Ammor did before is unchanged. `creative:talking_video`
(Higgsfield Intone, a presenter) and `video:talking_video` stay; this is `creative:person_video`. The voice is demo data until
the company connects ElevenLabs.

## Set it up

| Step | Where | What |
|------|-------|------|
| 1 | Connections → Higgsfield account | Open the sign-in page, sign in with the login that has the credits, paste the address back, Connect. The answer shows the plan and the credits. Fields: most credits for one generation (50), models, the character sheet's links |
| 2 | Connections → ElevenLabs (cloned voice) | The API key (`sk_…`; the long code in ElevenLabs' list is the key's ID and is refused) and the clone's voice ID |
| 3 | Connections → OpenRouter | The same key as voice messages. Gemini is used only through OpenRouter: hearing voice messages (`speech: openrouter`, the default) and looking at a finished clip's face. No `GEMINI_API_KEY` |
| 4 | The server | Six photos per person in `<company>/data/kreator/characters/<name>/` (or six links in step 1's field). The person agreed to it |

Higgsfield's card is on the Connections page before it is used when the company's agents make pictures or videos (`OFFERED` in
`apps/pages/services/data.py`); connecting it takes over "image and video generation", and the card says which system it
replaces. ElevenLabs' card is there as soon as Ammor is on. Needed on the server: ffmpeg (install.sh installs it).

## Films

A screenplay of one to ten shots (at most 60 seconds) made into a finished video by the package `talking-film`
(marketplace/packages/talking-film, on with the templates that bring the marketing playbook): different camera angles,
somebody answering from the audience, silent moments, applause. One shot is a single talking video made the same way.
Taken from a live bot's own package (a client's, 2026-12-01), without its person, voice and links, rewritten for this
platform's contracts, approvals and database.

| What happens | Where |
|---|---|
| A screenplay is checked, timed and priced from the account's own prices; the direction rules go into every shot's prompt (one stage, one microphone, where they look, never from behind the audience) | `plan.py`, `talking-film:film_estimate` |
| One approval with every word and the most credits the film may cost (lip fixes and retries included) | `talking-film:make_film` |
| Every line is said (`voiceover:make_recording`), the shots are made at the same time (`creative:film_shot`, five at once: the account refuses the seventh), a failed one is tried again up to three times, a busy account is waited for without using a try | `films.py`, a minute job and one worker thread |
| Each talking shot is measured (`creative:check_talking_video`); below 0.70 its lips are matched to the recording (`creative:lipsync_video`), inside the approved credits | `films.py` |
| The cut: our recordings are the only voices (the model's own sound is never used), word-by-word captions with names as they are written, the hall's murmur, applause on its shot, −14 LUFS, H.264 High at most 8 Mbit/s and under 50 MB | `montage.py` (ffmpeg here) |
| The film goes to the chat it was asked in, as a file, with what it cost and which shots to look at; `video/out/film-<id>.mp4`, so it can be published like the studio's other videos | `App.send_video` |
| A film that failed or was stopped goes on from its finished shots; one shot is made again; a new cut with or without captions is free | `talking-film:film_again`, `stop_film` |

- **Pronunciation.** The line reaches ElevenLabs in its Uzbek pronunciation: the company's list (`ELEVENLABS_VOICE_PRONOUNCE`:
  `Demo Academy = Demo Akademiya; …`), then the usual abbreviations letter by letter. The approval shows it and keeps exactly
  it. Captions show the written form.
- **Times.** Each recording keeps the second of every word; `timeline` is where gestures are written
  (playbook: `body-language`). The silence after the last word is cut.
- **Sounds.** The company's own `data/kreator/sounds/room.mp3` and `applause.mp3`; without them they are made once with
  ElevenLabs (`voiceover:make_sound`) under the film's approval.
- **Money.** Nothing above the approved number, not even a retry; `max_credits` for one film (300), `daily_credits` (0 = no
  daily limit) and `max_seconds` (60) are the package's settings (`agentco add talking-film --set max_credits=200`). The
  account's limit for one generation (Higgsfield's card) applies to every shot and lip fix: at 50 the lip fix of a shot
  longer than 15 seconds is refused and the report says so. With "what one credit costs" set, every generation is counted in
  the company's spending. While the company is frozen nothing new is started.
- **Restarts.** The film's row (`talking_films`) is written before and after every paid call. A start that was cut off is
  looked up in the account's own list by its label and never paid for twice.
- **Without the button.** A person whose requests to Ammor are approved by themselves (Bot users → Auto-approve,
  docs/permissions.md) orders a film with one "ha".

## What is enforced in code

- The recording goes to the chat as a voice message (a tool's `document`, only a file media.keep_file made).
- `voiceover:make_recording`, `creative:person_video`, `creative:lipsync_video`, `talking-film:make_film` and `film_again`
  are write tools with a preview: a person approves the exact words, then the exact video with its price in credits (and
  the balance). Nothing is uploaded or spent before that. `creative:film_shot` and `voiceover:make_sound` belong to no agent:
  only an approved film calls them.
- The recording decides the length: never sped up or cut, 4–30 seconds. Uzbek only in Latin letters.
- A film's line shorter than the models take (2 s) is followed by silence for them alone; the model is told the exact words
  of the recording; an upload that drops is tried again.
- A film that may cost more than is left of the day's `HIGGSFIELD_MCP_DAY_CREDITS` (150) is refused before anyone is asked:
  raise it on Higgsfield's card for films.
- No generation above `HIGGSFIELD_MCP_MAX_CREDITS` or the day's `HIGGSFIELD_MCP_DAY_CREDITS`; no talking model but `HIGGSFIELD_MCP_TALK_MODEL` (magi_2).
- Files are read only inside `data/kreator` and the company's `video` folder; the photos of a person who was not named are never used.
- `creative:check_talking_video` measures every clip: the voice here (rhythm against the recording, above 0.70 ours, below
  0.45 another voice), the face by Gemini through OpenRouter. Without the key it says that nobody looked.
- A Higgsfield refresh token works once, so the runtime, the web pages and the terminal renew it one at a time and read it
  from the company's `.env`: a check while the company runs no longer ends the sign-in.
- The sign-in on the page (`agentco/apps/pages/services/signin.py`): `settings.manage`, the try lives 15 minutes in memory,
  the pasted address and the tokens are never logged, audited or sent back.

## Not yet run for real

A talking video, a recording and the card's sign-in have not been made with a real account from this code: prices, models
and the account's answers were read live (2026-11-30), everything else runs against fakes (tests/test_talking_video.py).
First on a server: sign in, `Check`, one recording, one 4–5 second video, its check.
