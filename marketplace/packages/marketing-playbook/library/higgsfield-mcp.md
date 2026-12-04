---
title: Higgsfield through the company's account
for: [montage]
about: "What the Higgsfield account gives you, the models worth knowing, where photos and recordings live, and the traps that cost a session."
source: "Read from the connector's own source and the live MCP tool list, 2026-11-29/30; every price from estimate_video_cost on a real account."
---
# Higgsfield through the company's account

The company reaches Higgsfield over MCP on the account's **plan credits**, not an API key in dollars. The system is
`higgsfield-mcp`, serving the `creative` capability; the company signs in on the web pages (Connections → Higgsfield).

## The tools an agent has

| Tool | What it does |
|------|--------------|
| `creative:balance` | the plan and the credits left; free |
| `creative:get_cost` | the price of one generation, before making it; free |
| `creative:generate_image` | prompt + `reference_urls` → an image, at once, within the limits |
| `creative:person_video` | photos + recording + scene → the talking clip; a person approves it first |
| `creative:generations` | the talking videos started here, with their request_id |
| `creative:generation_status` | has a job finished, and its link |
| `creative:check_talking_video` | the finished clip measured (`quality-check`) |
| `creative:lipsync_video` | the lips of a finished clip on the original recording; approved first |
| `talking-film:film_estimate`, `talking-film:make_film` | one shot or a whole film, checked, fixed, cut and delivered by itself (`film`) |

`reference_urls` takes **public https links**; passing the same link twice costs nothing extra.

## The models worth knowing

| Model | For |
|-------|-----|
| `magi_2` | **talking video from a face + a voice**, 1080p only; talking_video uses it by itself |
| `seedance_2_5` | general video, 480p/720p/1080p, no audio reference |
| `sync_so` | lip-sync onto an existing video; lipsync_video uses it by itself |
| `gpt_image_2_6` | image that keeps a face, up to 16 reference pictures |
| `soul_2` | **banned here** — invents a new person, see `character-sheet` |

What each costs: `cost-control`. The company's limit for one generation is in credits and set on the Connections page; a
call above it is refused before it is sent.

## Where photos and recordings live

On the company's server: photos in `data/kreator/characters/<name>/`, recordings in `data/kreator/voice/`. The platform
puts them on Higgsfield's own storage by itself (a presigned upload, then confirmed), once per file, and only after a
person approved the video. You name files; you never ask anyone to publish a photo or a voice to get a link.

## Traps that cost a session

**The sign-in.** If a tool says the account is not signed in, say exactly that and where to fix it: Connections →
Higgsfield → Sign in. Nobody can fix it in this chat.

**One login, one company.** Two companies signed into the same Higgsfield login draw from one balance: in one case 540
credits disappeared in four days with no record on that company's side. If a balance moves and you did not move it, say so
immediately rather than absorbing it.

**Six at a time.** The account runs six generations at once and refuses the seventh. A film keeps to five and lets the rest
wait, so a film being made is why another generation says the account is busy.

**The free plan.** `gpt_image_2_6` and `magi_2` need a paid plan. "Requires basic plan or higher" with a paid plan means
the wrong login is connected.

**The link of a finished clip** is Higgsfield's. It goes to the chat as a video by itself; do not paste it.
