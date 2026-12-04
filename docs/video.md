# The video studio

Two agents in the Marketing department make finished videos. The CMO hands the work to them, or a person writes to them directly in
the company's bot.

| Agent | Does |
|---|---|
| Ammor · video editor and maker (the montajor) | from an idea or a photo to a finished video: the photo speaks a script to the camera, in a voice, with subtitles (Wan 3.0); or a photo simply comes alive (the video maker Tolha was folded in, 2026-11-10); and cuts clips from a long video: framed on the speaker's face, word-by-word subtitles, big key words, cards with pictures, the brand; watches reels and plans an edit for footage still to be filmed |

Both work on the capability `video`, answered by the connector `video-studio`. Until it is connected for real they answer demo data
and say so; nothing is made or paid, and photos and videos sent in a chat are not kept. The same capability watches videos
(`watch_video`, `study_video`: docs/marketing.md → Watching videos): a company has one connector for it, and the studio brings those
two tools with it, so the agents that watch reels keep watching them.

## Where it goes decides its format

Before every new video the agent asks where it will go, and never assumes it. Nothing is made until it knows: the tools (`place`) refuse.

| The answer | `place` | Format |
|---|---|---|
| Instagram Reels | `reels` | 9:16, 1080×1920 |
| Instagram Story | `story` | 9:16, 1080×1920; at most 59 seconds, so only a longer clip's start is published |
| An Instagram post | `post` | 4:5, 1080×1350; published as a Reel, the only way Instagram takes a video |
| TikTok | `tiktok` | 9:16, 1080×1920 |
| YouTube Shorts | `shorts` | 9:16, 1080×1920; never past 3 minutes |
| YouTube | `youtube` | 16:9, 1920×1080; the words beside the speaker, on the side the speaker is not |

Anywhere else, the agent takes the nearest and says which. A change to a clip stays where it was going, keeps what was not asked to change and buys
no picture twice; for another place, the same clip is made again in that format with the same edit and pictures, nothing new to pay. A video made in one format cannot be published to Instagram in a shape that is not its own: the agent is told to cut it again.

## In the chat

Write to the bot, no command needed. **A video's link, a video file or a photo goes to the right agent by itself**, and the chat stays
with that agent. The agent's words are its own; these are what people send.

Who gets it first (`telegram._studio_agent`, `_hand_to`): where only one colleague could take it (the editor, or
the targetologist when there is no studio), that one. Where more than one could (the editor and the targetologist,
both under the CMO), the CMO, who reads what the person wants and hands the work out with the file's name: the editor
for a video made, cut, edited or joined; the targetologist for an ad (its `create_campaign` takes the file from
`video/inbox/` too). The owner, 2026-11-16: «birinchi suhbat mahsunga borsin, keyin qolganlarga bo'lib bersin»: a
target's video and brief had gone to the editor by themselves, who cannot make an ad. A chat switched with a bare
`/name` to the editor or the targetologist still sends it straight there.

**Several videos made into one:** send 2 or 3 videos (one by one or as an album, each up to 20 MB through Telegram's cloud, 2000 MB with a Bot API server of our own: docs/fronts.md → Big files), and say to join them. They are joined in the order
sent, a part of another shape shown whole on itself blurred, and the joined video is edited as one, up to 3 minutes. Someone must be speaking in them: the edit is built on the words.

**How a talking video comes out:** edited like the best clips (see "How a clip looks"): the words on screen, a hook, cards, AI videos of what is being said cut in over the voice, and quiet music. About one AI video for every 8 seconds, at about $0.12 each, unless you ask for another number or for none. If the edit fails, the person speaking is already paid for, so the video still comes, with plain subtitles and a note.

**A product advert with a person speaking:** send a person's photo and 1 to 3 product photos, and say what to advertise. Ammor makes each product a clean advertising picture (the product,
its label and its words stay as they are), then the person with the product in hand, face untouched; you see both. The script's voice comes next, for you to hear, and only after your word is anything
paid for: the person speaks with Wan 3.0, the product's pictures come alive between, with subtitles and quiet music, in the format of the place it goes. Usually 5 to 15 minutes.
The person in the photo must be whoever sent it, or someone who agreed. It needs the Higgsfield keys. On a real test (2026-11-04) Wan 3.0's lips did not follow the voice, as the eat-fit notes said of it: HeyGen (`VIDEO_MODEL=heygen`) is the way to try next, once the OpenRouter balance allows it.

**An advert from videos where nobody speaks:** send the videos and say what the advert is for ("advertise this, with good AI videos and music"). The agent asks where it will go.
The model looks at frames of the footage and writes the script from what it shows and what you asked, so a word that means several things is read by the picture. It then puts
together moments of the footage, AI videos that start from a real frame (so the product stays what it is), words on screen, cards and music made for it. Its answer says what it took the product to be, so you can
correct it, and gives the post's text. It claims only what you said or what can be seen: no prices, guarantees or numbers of its own. 5 to 60 seconds, usually 3 to 10 minutes to make.

**A clip from a long video:**

- a link: `https://youtu.be/… 10:00 dan 14:00 gacha` (a link to a file; YouTube, Instagram, TikTok, Google Drive only where the company
  set `VIDEO_YTDLP=on`; up to 3 hours). When a part is named, only that part is fetched;
- a video file, up to 20 MB through Telegram's cloud or 2000 MB with a Bot API server of our own (docs/fronts.md → Big files); for a bigger one, a link or parts;
- several parts, one by one or as an album: then "birlashtirib montaj qil". They become one video, whatever their sizes;
- nothing named: the 3 to 5 best moments come as a list. A part up to 3 minutes is cut as it is; longer, the best moments inside it;
- "ko'proq rasm qo'sh", "ro'yxat ham bo'lsin": the same clip again, changed. AI videos only when asked for: "AI video qo'sh".

**A talking video:**

1. A photo in the chat, once: the face clear, from the front, in good light. A video works too: its best frame is taken, captions removed.
2. The idea, written or spoken. At most 3 questions, then the script, its voice to hear, and the exact price at each quality. Nothing
   is paid for the video yet: "boshini kuchliroq qil" gives the script and the voice again.
3. "Oq futbolkada" or "ofisda, qora kostyumda": the clothes or background change and the face stays, with the picture to check.
4. "Ha, 720p": the video. It comes to the chat by itself when it is ready, usually in 3 to 10 minutes, with its price and the post's text.

**A photo that comes alive**, nobody speaking: a photo and what should happen in it. 2 to 30 seconds.

**Afterwards:** "Instagram'ga qo'y" (a Reel or a Story; a long video's Story is its start, up to 59 seconds, cut at the end of a sentence):
a person approves the exact post first. "Qancha odam ko'rdi?" gives Instagram's numbers. "Bu videoni qayerdan olding?", "qancha turdi?"
are answered from the record, and what is not there is said to have no record.

## Connecting it

The web pages → **Connections** → **Video studio**, or the company's `.env`:

| Key | Needed for |
|---|---|
| `OPENROUTER_API_KEY` | everything but Wan 3.0: writing down, plans, voices, pictures, AI videos (the same key as voice messages) |
| `GEMINI_API_KEY` | instead of OpenRouter for all but voices and AI videos (see "On the Gemini key" below); also `study_video` |
| `VIDEO_AI` | `gemini` or `openrouter` to choose; empty: OpenRouter, and Gemini by itself when OpenRouter's key is missing or its balance ran out |
| `VIDEO_YTDLP` | `on`: links to YouTube, Instagram and TikTok open through yt-dlp (off by default, as for watching videos: those sites' terms forbid automated downloading, the company's own choice); a cookies file the company put in its folder: `VIDEO_YTDLP_COOKIES` |
| `HIGGSFIELD_KEY_ID`, `HIGGSFIELD_KEY_SECRET`, or `HF_CREDENTIALS=id:secret` as Higgsfield's console gives it | Wan 3.0 runs on Higgsfield, and they make the public link a video model or Instagram fetches a file from. Clips alone work without them |
| `VIDEO_MODEL` | `wan` (Wan 3.0, the default), `seedance`, or `heygen` (HeyGen Avatar IV through OpenRouter) |
| `VIDEO_RESOLUTION` | the quality when none is asked for: `480p` (the default), `720p`, `1080p` |
| `VIDEO_BRAND_NAME`, `VIDEO_BRAND_HANDLE` | the brand on clips: the account always on screen, a block in the middle, a last card. Without them clips carry no brand |
| `VIDEO_BRAND_CTA`, `VIDEO_BRAND_PITCH` | the call to action (by default "Follow us" in the company's language) and a line under it |

The server needs:

- ffmpeg with libass: Linux's has it (`sudo apt-get install -y ffmpeg`). On macOS: `brew install ffmpeg-full`, then
  `AGENTCO_FFMPEG=/opt/homebrew/opt/ffmpeg-full/bin/ffmpeg` in `.env`.
- deno or node, or YouTube may refuse links (`sudo apt-get install -y nodejs`). yt-dlp itself comes with the platform.

`./bin/agentco check video-studio --real` says what is missing. For voices and files to reach the agents: `voice:` in company.yaml lists
them, and a person's `can_ask` must reach them.

Material a person may also put on the server, in `<company>/video/`: `sources/*.mp4` (long videos too big for a chat), `speakers/Aziza.jpg`
(a presenter), `speakers/Aziza.wav` with `speakers/Aziza.txt` (about a minute of their clean voice and the words said in it, for a
clone), `logo.png`.

Other settings, by hand in `.env`: the models (`VIDEO_TTS_MODEL`, `VIDEO_VOICEOVER_MODEL`, `VIDEO_CLONE_MODEL`, `VIDEO_AVATAR_MODEL`, `VIDEO_STT_MODEL`,
`VIDEO_PLAN_MODEL`, `VIDEO_VISION_MODEL`, `VIDEO_EDIT_MODEL`, `VIDEO_IMAGE_MODEL`, `VIDEO_BROLL_MODEL`), pictures and AI videos in one clip
(`VIDEO_IMAGES` 4, `VIDEO_BROLLS` 3), `VIDEO_CLIP_SECONDS` 15, `VIDEO_WAIT_SECONDS` 30, `VIDEO_PARALLEL` 2, `VIDEO_KEEP_DAYS` 30,
`VIDEO_KEEP_SOURCES` 3, `VIDEO_MAX_SOURCE_MB` 4096, `VIDEO_TALKING_SECONDS` 60 (the longest talking video), `VIDEO_YTDLP_PROGRAM` (yt-dlp
somewhere else; the platform's own by default), and on Gemini `VIDEO_GEMINI_MODEL`, `VIDEO_GEMINI_IMAGE_MODEL`, `VIDEO_GEMINI_STT_MODEL`, `VIDEO_GEMINI_STT_SECONDS` (240).

## On the Gemini key

With `GEMINI_API_KEY` set, the studio makes its calls on Google's Gemini API when OpenRouter cannot take them (`studio/gemini.py`):
always with `VIDEO_AI=gemini`; by itself when `OPENROUTER_API_KEY` is not set, or for ten minutes after OpenRouter said its balance
is too low (`VIDEO_AI=openrouter` never). The calls are the same, answered in the same shape, so clips and adverts come out the same:

| Work | Gemini model | About |
|---|---|---|
| Writing a long video down, every word with its own start and end | `gemini-3.5-transcribe` (the language named: uz-UZ, ru-RU, en-US) | $0.005 a minute: an hour and a half is about $0.45 |
| Choosing the moments, the edit plan, finding the speaker in frames | `gemini-3.8-flash` | a cent or two a clip |
| The pictures on cards, a presenter's or a product's picture changed | `gemini-3.1-flash-lite-image` | $0.034 a picture |

Writing down is paced to the key: a new (Tier 1) Gemini key takes 10,000 tokens a minute for `gemini-3.5-transcribe`, about six
and a half minutes of speech, so the sound goes in pieces of `VIDEO_GEMINI_STT_SECONDS` (240), one at a time, and a rate limit is
waited out as Gemini says: an hour and a half of podcast takes about a quarter of an hour. A named part is quick.

Voices (a talking video's script, a product advert) and AI videos are OpenRouter's alone: on Gemini they are refused in words,
and a clip still comes, without its AI videos, saying so. Prices: ai.google.dev/gemini-api/docs/pricing (read 2026-11-07).

## What it costs

| Work | About |
|---|---|
| A talking video or a video from a photo, Wan 3.0 | a second: $0.05 at 480p, $0.10 at 720p, $0.20 at 1080p. 30 seconds at 480p is $1.50 |
| The voice to hear first | $0.02 a minute |
| Opening a long video | $0.22 an hour of speech, once |
| Finding the best moments | $0.01 to $0.05 |
| A clip | $0.05 to $0.17 (the plan and up to 4 pictures) |
| A presenter's clothes or background | $0.04 |
| An AI video in a clip | $0.12 each, up to 3, only when asked for |
| A product's advertising picture, or a person with the product | about $0.07 each |
| What a talking video adds for its edit | the plan and pictures up to about $0.17, $0.12 for each AI video, music $0.04 to $0.08 |
| A product advert | what a talking video costs, plus $0.05 to $0.20 a second for 3 seconds of each product, plus music. 20 seconds at 480p is about $1.50 |
| An advert | about $0.05 for its plan and music up to 30 seconds ($0.09 for a longer one), plus $0.12 for each AI video. Another shape of it costs only an AI video made in a new shape |

Making needs no approval, like the SMM agent's pictures: it is private. In code: no piece of work above `VIDEO_MAX_USD` (default 5)
and no talking video above `VIDEO_MAX_SECONDS` (60), every price within the day's budget and counted in it, nothing at all while the
company is frozen. Work that takes longer than `VIDEO_WAIT_SECONDS` is counted at its estimate. If it fails halfway, what was really paid
is counted and said.

## Who may be shown, and whose video may be cut

A photo sent in a chat is taken from anyone who may ask these agents, and every one is audited with who sent it (`video_file`). **Code
cannot know whether the person in a photo agreed**: the agents are told to use only the sender or someone who agreed, and to refuse a
public figure, but that rests on the people given access. Give these agents only to people you trust with it.

A link is fetched with yt-dlp: the owner's decision (2026-11-02), and the one exception to reading sites only through official APIs. It
is a video a person named, nothing is logged in to and no cookies are used, but a site's terms may not allow it and someone else's video
is theirs: the agent asks once whether there is permission, and the company answers for what it publishes. YouTube sometimes refuses a
server's address: then a link from Instagram or Drive, or the file itself, works.

## How a clip looks

Calm and premium, one strong thing at a time, like the best podcast clips.

- **The words** hang from the left edge with no outline. Each arrives out of a soft blur the moment it is said. A sentence's key words stand
  out in one of four ways, which the editing model chooses: tall condensed letters on their own line, bold capitals, a terracotta background
  behind a word in the flow, or a phrase in serif italics. A block leaves in a blur when the next begins.
- **The picture** cuts hard by sentence between close-up, medium and, from a landscape video, now and then the whole wide shot. A shot of the long
  video that is mainly a title or a slide is shown whole on a dark blurred ground, because a crop would cut its words. A gentle grade: cool shadows, warm highlights. It is darkened behind the words only as much as the clip needs, so dark footage keeps its own picture.
- **Cards** cut in hard: a title (warm paper, a huge fading headline, black tiles with a picture, a red line, a label and a number, staying small
  in a corner for a moment after), a list (a cursor, the headline word by word, white rows sliding in a little out of line, a peach circle), a
  number (huge and orange, counting up), and a tag over the speaker.
- **The company's brand**, when it has one: its account small in a corner, a dark chip with a glowing edge, and a last card.
- **The fonts** are League Gothic, Inter and Instrument Serif. Cyrillic text uses Oswald and Inter, which have every Uzbek letter.

## Ready only with proof

A finished clip or advert carries `proof`, measured on the file itself (`studio/common.py` `measure`): its length, width × height, frame rate,
integrated loudness (EBU R128, LUFS), true peak and whether it starts playing before it has all come (faststart). `job_status` gives it again and
the notice the person reads shows it ("1080×1920 · 30 fps · −14.1 LUFS"). The video editor says a video is ready with these numbers and says
plainly when one is off (a size not the place's, loudness outside −16…−12 LUFS, a true peak above −1, no faststart). A file that cannot be
measured still comes, with `proof` empty.

How the editor edits — the five hooks, the 15–35 second structure, subtitles a silent viewer reads, what words on screen may say — is in the
marketing playbook: `reels-edit`, `story-craft`, `camera-realism`, `ai-video-models` (and `style-presets` for pictures from a photo). These and
"ready only with proof" come from Bobur's montajor agent (github.com/Bobur2050/montajor-agent, 2026-11-08), without its brand; its Remotion
studio is not ported: the studio here renders with ffmpeg.

## The editor's lessons journal

Like Bobur's Creator agent, the video editor learns from the company's own corrections. When the person corrects something it
made ("the hook is slow", "smaller subtitles") or clearly likes it, the editor notes one general line with `remember`, starting
with the tag `montajdars:`; before the next edit plan, notes, advert brief or Higgsfield prompt it reads them back with
`recall montajdars` and follows them unless the request says otherwise, the newer over the older. These are ordinary agents'
notes: dated, forgotten after `retention.memory` days (90), never a source for a price or a number, never a person's details,
and they change no instructions. Asked how it works or where its ideas come from, it answers in a few lines: what it makes,
plan → model and price in one line → yes → the file with its proof and cost; the ideas from the playbook's model recipes,
the craft rules and this journal. A photo with a style word (`/kino`, `/arvoh`, `/oyinchoq`…) is built from `style-presets`.

## A woman's voice in adverts

`ad_video` with `voice: true` (only when the person asks for a voice, a voice-over or a narrator; it stays with the advert until
`voice: false`): the plan model writes a spoken line per scene in the footage's language (plain sentences, numbers as words, at most
2.3 words a second, the same rule about facts as the words on screen), and one ready-made woman's voice reads them all in one call
(`advert.make_voice` through `talking.synthesize`): one call sounds like one person, a call per line like a machine. It is told to talk
like a warm young woman telling a friend, never an announcer or a robot. Gemini's `Despina` through OpenRouter by default (the owner's choice, 2026-11-09, after hearing four) (about $0.01 an
advert); `VIDEO_VOICEOVER_VOICE` picks another (Sulafat, Aoede, Kore), `VIDEO_VOICEOVER_MODEL` another model. The music goes down under it
and ducks further while she speaks (`sidechaincompress`); a voice longer than the advert is read up to 1.12× faster, then the last scene
is held so her last words are never cut. The voice is paid for once: another shape of the same advert reuses it. If it cannot be made, the
advert still comes with its music and says why. `said` is then what she says, for the caption.

## What it does not do

- A file over 20 MB through Telegram's cloud (2000 MB through a server of our own): its limit. A link, parts, or `video/sources` instead.
- Publishing anywhere but Instagram: a video for TikTok, Shorts or YouTube comes to the chat and the person uploads it.
- Music in a clip cut from speech, its fonts or colours, or moving where it is cut: another part is another clip. Music comes with an advert.
- Telling anyone by itself about work whose chat it does not know: only the chat that asked is told. Work that was running when the
  server restarted is lost, and it says so when asked.

## What stays where

`<company>/video/` (mode 700) holds what people sent and finished videos (30 days), opened long videos and their words (the last 3), and the
record of what was made with its source and cost. It is **not** in the nightly backup, because of its size, and is ignored in a client's
repository: keep presenters' originals elsewhere.

What leaves the server: a long video's speech and transcript, a frame from each shot, and for an advert frames of the footage go to the models through OpenRouter, asked not to
keep them (`data_collection: deny`). A presenter's photo and voice go to Higgsfield's CDN as public links for the video model, and a video on
its way to Instagram too. The company must agree to this.

## For developers

`marketplace/capabilities/video.yaml` is the contract. `marketplace/connectors/video-studio/`: `tools.py` answers it (limits, the folder, work in
its own thread), `studio/` does the work (`formats` for each place's shape, `source`, `montage`, `advert`, `render`, `cards`, `talking`, `presented`, `product`, `presenter`, `publish`, `common`), `fonts/` are under
the OFL with their licences beside them. The front's side is in `agentco/runtime/telegram.py` (`_sent_file`, `_keep_sent`, `_with_sent`,
`_watch_job`) and `api.py` (`video_takers`, `keep_video_file`). Tests: `tests/test_video_studio.py`, against a fake OpenRouter, Higgsfield and
yt-dlp and a real ffmpeg (skipped where there is none with libass). A clip was run for real from a YouTube link through OpenRouter (2026-11-02);
Wan 3.0 has not yet run against a real Higgsfield account from this connector, though its calls follow a bot that runs live.
