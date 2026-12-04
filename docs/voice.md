# Voice messages and voice answers

People can send an agent a Telegram voice message instead of typing. The front turns the speech into text with the
company's **speech recognition** (the `speech` connector), then asks exactly as if the text had been typed: the same
permissions, the same budget, the same audit. Every agent takes voice unless the company lists fewer; for an agent
left out the bot asks people to type.

The answer comes back as a **voice message** too (`voice.answer: voice`, the default), made by the company's **text to
speech** (the `tts` connector): the written answer is sent first, as soon as it is ready, and the voice message follows
it ("recording voice…" shows while it is made).

```
voice message ─► Telegram front ─► CompanyAPI.voice_ready   may this person send voice to this agent? too long? budget?
                                   CompanyAPI.hear           speech: Gemini via OpenRouter · ElevenLabs · Groq · Whisper here
                                   CompanyAPI.ask(voice=True) the agent gets the text, told it came from speech
                                   CompanyAPI.speak          tts: Gemini text to speech (voice.answer: voice)
answer ◄── the text ("🎤 «what was heard»" first, with show_transcript), then 🔊 the same answer as a voice message
```

## On in every company

Every company hears voice messages and answers them aloud (the owner's decision, 2026-11-02): company.yaml needs no
`voice:` and no `speech`/`tts` connectors for it. A company that names none uses Gemini through OpenRouter both ways
(`resolver.VOICE_DEFAULTS`: `openrouter` and `openrouter-tts`), always for real, never demo: a demo transcription would
put made-up words in a person's mouth. It needs one key, `OPENROUTER_API_KEY` (openrouter.ai → Settings → API Keys),
typed on the Connections page (`./bin/agentco ui` → Connections), where both systems are listed waiting for it like
any system company.yaml names. Until the key is there a voice message gets "please type", and `./bin/agentco doctor`
says what is missing.

What a company may change, all optional:

```yaml
voice:
  agents: "*"                    # who takes voice: departments, agents or personas ("*" = everyone, the default); [] = off
  language: null                 # uz | ru | en as a hint; empty = detect (people often mix Uzbek and Russian)
  terms: [QQS, Custom ERP, Demo Burger]  # names and words the company says a lot: they help the transcription and the agent
  max_seconds: 300               # longer messages are refused before anything is downloaded or paid for
  show_transcript: true          # the answer starts with what was heard, so a mishearing is visible
  answer: voice                  # voice (default): a voice message is answered with a voice message too | text
  answer_max_chars: 1200         # a longer answer is spoken up to here (about 90 seconds); the text has all of it
  speaker: null                  # the voice: Gemini's names (Kore, Puck, Charon, …); empty = the connector's default

connectors:
  speech: {use: openrouter, mode: real}    # the default; or elevenlabs | groq | whisper-local
  tts: {use: openrouter-tts, mode: real}   # the default; or gemini-tts (its own key, GEMINI_API_KEY from Google AI Studio)
```

Another system for either is chosen on the Connections page ("another system") or in company.yaml; switching one
off there (`mode: off`) leaves the voice messages unheard ("please type") or the answers in text, and names it in
company.yaml from then on. `./bin/agentco doctor` shows whether it really works: a missing key, ffmpeg missing.

## Which speech recognition

| Connector | Where the audio goes | Price (checked) | Notes |
|---|---|---|---|
| `openrouter` | OpenRouter, then Google (cloud) | about $0.003 per minute (06.10.2026) | Gemini 3.8 Flash; writes Uzbek in Latin letters, Russian in Cyrillic, mixed as spoken; key `OPENROUTER_API_KEY`; `OPENROUTER_STT_MODEL` picks another model that takes audio |
| `elevenlabs` | ElevenLabs (cloud) | about $0.22 per hour of audio, +$0.05 with `terms` (30.09.2026) | Scribe v2, strong with Uzbek and mixed Uzbek/Russian; key `ELEVENLABS_API_KEY` |
| `groq` | Groq (cloud) | $0.111 per hour (whisper-large-v3), $0.04 with `GROQ_STT_MODEL=whisper-large-v3-turbo`; at least 10 s per message (30.09.2026) | cheapest cloud; weaker Uzbek; key `GROQ_API_KEY` |
| `whisper-local` | nowhere: the server does it | free | `pip install faster-whisper`; `WHISPER_MODEL=small` (default, weak Uzbek) · `medium` · `large-v3` (good Uzbek, ~4 GB free memory, slow without a GPU) |

A one-minute voice message costs well under a cent in the cloud. Accuracy on Uzbek differs more than price: a
company unhappy with Gemini's tries another on a few real voice messages from its people. With a cloud connector,
every voice message leaves the server for that service, which the client is told when the platform is installed
(docs/data-and-security.md); `whisper-local` keeps them on the server. With `openrouter`, the company's OpenRouter
privacy settings decide which providers may take it.

`openrouter` asks the model for the words only, in a fixed JSON shape (`text`, `language`), with as little thinking as
the model allows, and is told never to translate, summarize or answer. A Gemini model gets the recording as it is when it
reads its format — OGG (Telegram, WhatsApp), M4A/AAC (Instagram's voice messages through amoCRM), MP3, WAV, FLAC, AIFF —
found by the file's first bytes, not its name; anything else (AMR, a video), or another model, goes as an MP3 made by
ffmpeg. Not always MP3: on 2026-11-12 Gemini refused 27 of the 37 Instagram voice messages the seller got that week
once ffmpeg had made them 16 kHz 32 kbps MP3s («Request contains an invalid argument»), and read every one as recorded.
When OpenRouter cannot hear a message (an error, its key missing, its balance spent) and the company has
`GEMINI_API_KEY`, `openrouter` gives it to Gemini on its own key — the `gemini-speech` connector's own call — and the
answer says `"via": "gemini"` (the owner, 2026-11-13: whichever works answers). `gemini-speech` sends MP3 and WAV as
recorded (Google's OpenAI-compatible endpoint takes only those) and anything else as a 64 kbps MP3 it makes with
ffmpeg, never the 32 kbps one.

Every connector for `speech` offers the same tool, `transcribe(path, language, terms)` → `{text, language, seconds,
cost_usd}` (or `{error}`), so switching is one line in company.yaml. A new one: `agentco make connector`, with
`capabilities: [speech]` and that tool.

## Voice answers

| Connector | Where the text goes | Price (checked 06.10.2026) | Notes |
|---|---|---|---|
| `openrouter-tts` | through OpenRouter to Google (cloud); the company's OpenRouter privacy settings decide which providers may take it | about $0.014 per minute of speech (checked 09.10.2026) | the same Gemini 3.8 Flash TTS through OpenRouter's speech endpoint, on the **same key as voice messages**; raw PCM (the only format OpenRouter gives for it), made into Telegram's Opus by ffmpeg |
| `gemini-tts` | Google (cloud), sent with `store: false`, so the interaction is not kept for later retrieval | about $0.014 per minute of speech until 31.12.2026, $0.027 from 2027 | Gemini 3.8 Flash TTS: 30 voices, 130+ languages, Uzbek among them; key `GEMINI_API_KEY` from aistudio.google.com |

Both speak with Gemini 3.8 Flash TTS (30 voices, 130+ languages, Uzbek among them): `openrouter-tts` needs no key of
its own when voice messages already go through OpenRouter; `gemini-tts` goes to Google's API directly.

What is spoken is the answer made for listening: links, markup, code, table rules, emoji and the sources list stay in
the text only, and a long answer is spoken up to `answer_max_chars`, ending "the rest is in the text"
(`agentco/audio.py: speech_text`). The full written answer is always the message before it.

Only an answer to a voice message is spoken; typed questions get text. When a voice answer cannot be made (the day's
budget is spent, a key is missing, the service fails, ffmpeg is missing, or the person's Telegram does not accept voice
messages), the text answer goes alone, and the audit says why (`voice_answer_skipped`, `voice_answer_failed`,
`voice_answer_unsent`).

Gemini sends raw 24 kHz audio; **ffmpeg** on the server makes it a voice message Telegram plays (Opus in OGG, or MP3
when ffmpeg has no Opus). `install.sh` installs ffmpeg (`--yes`, or it asks); by hand: `sudo apt-get install -y ffmpeg`
(macOS: `brew install ffmpeg`). `AGENTCO_FFMPEG` points to another ffmpeg.

Every connector for `tts` offers the same tool, `speak(text, folder, language, voice)` → `{file, seconds, cost_usd}`
(or `{error}`), the file written inside `folder`. Another engine (Azure's Uzbek voices, ElevenLabs) is a new connector
with `capabilities: [tts]` and that tool.

## How people use it

- **Private chat**: just send a voice message. It goes to the bot's usual entry if that agent takes voice; otherwise to
  the first agent in `voice.agents` this person may ask. Nobody named and nobody they may ask by voice → "please type".
- **Pick the agent first**: tap `/ceo` in the "/" menu (a command alone). The chat then talks to that agent, typed
  or spoken, until another is picked, `/help` is sent, or it has been quiet for 30 minutes.
- **A caption** such as `/ceo` on a forwarded audio file addresses it like text.
- **Groups**: a voice message counts only as a reply to the bot (or with a caption mentioning it), like text. A voice
  answer replies to that voice message.
- `/help` lists who takes voice ("🎤 Voice messages: /ceo").

The agent is told the text is an automatic transcript: work out the meaning from context, check one or two unclear
words in a line at the end, ask to repeat when the whole message is unclear, and confirm before anything that cannot be
undone. `voice.terms` are passed to it too.

## What is kept

The audio is downloaded into a temporary file only the runtime's user can read, sent to the connector, and deleted
right after. A voice answer is made in a private temporary folder and deleted once it is sent. The database keeps what
any question keeps (the question, now the transcript, and the answer); `usage` rows with the costs
(`model = speech:<connector>`, `tts:<connector>`), counted in the daily budget; and `voice` / `voice_answer` audit rows
with the length, language and cost — never the audio or the words.

## Not yet

- Voice through the HTTP API front (an audio upload to `/v1/ask`): `CompanyAPI.voice_ready`, `hear` and `speak` are
  ready for it.
- Voice answers to typed questions, for people who ask for them.
- Round video messages (video notes).
