# Slidesong

Self-hosted app that turns your [Immich](https://immich.app) photos and a song into a video whose photos follow
the lyrics: a line about the beach gets a beach photo, a line that names July gets a photo from July, the chorus
gets livelier cuts. Made for family songs (for example ones made with Suno) and the photos that go with them.

- **Suggests a photo for every shot** from the people, dates and album you choose: in order through time, the best
  of each burst, matching each line (people, places, months and seasons it names, what it describes), avoiding
  near-duplicates and, if you want, sensitive photos (swimwear, shirtless…).
- **You review everything**: change a photo (search, paste an Immich link, same burst), pin, swap shots, frame and
  move the camera, transitions, captions under album-style prints, subtitles. Every edit can be undone.
- **Or brings your own images**: for a song to share, with the lyrics as subtitles, upload a couple of images or
  paste their links; no Immich photos involved.
- **Makes the video**: a quick 360p preview or the final 1080p, 2K or 4K at 60 fps, or an editable project for
  DaVinci Resolve, Premiere or Kdenlive.
- **Learns from your corrections** which signals matter to you (smiles, sharpness, the lyrics…), and lets you tune
  them by hand.
- Interface in **English and Spanish**; songs in English or Spanish (other languages in the Latin
  alphabet work with the lyrics model).
- Your photos never leave your network: Slidesong reads them from Immich and renders on your own machines.

![The storyboard: a photo for every shot, and the editor of the selected one](docs/images/storyboard.webp)

<p align="center"><img src="docs/images/photos.webp" width="66%" alt="Choosing people, dates and theme">
<img src="docs/images/phone.webp" width="23%" alt="The storyboard on a phone"></p>

*Screenshots with made-up people and drawings in place of photos.*

How to use it, step by step: the [user guide](docs/user-guide.md) ([en español](docs/user-guide.es.md)).

## Requirements
- [Immich](https://immich.app), reachable from the machine that runs Slidesong, and an API key of your user (see
  below). Developed against Immich 3.4; albums are also read the way Immich 2 lists them.
- A Linux machine with Docker (the compose file uses host networking), or Python 3.12, [uv](https://docs.astral.sh/uv/),
  Node 26 and FFmpeg to [run it from source](#development).
- Optional: an NVIDIA GPU machine for the [worker](#gpu-worker-optional) (photo quality scores and tags, faster
  transcription and rendering); an [Anthropic API key](#lyrics-model-optional) for a better reading of the lyrics.

## Quick start
```sh
git clone https://github.com/rafa17campos/slidesong.git && cd slidesong
cp secrets.env.example secrets.env && chmod 600 secrets.env   # then set IMMICH_URL and IMMICH_API_KEY
mkdir -p data                                                  # yours: if Docker creates it, it is root's
docker compose up -d                                           # http://localhost:8096
```
The container runs as user 1000:1000. If yours is another (`id -u`, `id -g`), put `PUID=…` and `PGID=…` in a `.env`
file next to `docker-compose.yml`. That file also takes `TZ` and `SLIDESONG_DATA`, to keep the data (projects, songs,
videos, what was learned) somewhere else than `./data`, for example next to your other Docker volumes.

If the page cannot use Immich it says so at the top. `docker compose logs slidesong` has the details. The first song
you analyze downloads the speech model (about 1.5 GB) into the data folder.

**Without the GPU worker** everything works except the quality scores and tags of the photos, so **no photo is
recognised as sensitive** (swimwear, shirtless…); transcribing and rendering are much slower.

### Immich access
**API key** (Immich → Account settings → API keys) with read permissions only: `asset.read`, `asset.view`,
`asset.download`, `album.read`, `person.read`, `face.read`. Set `IMMICH_URL` and `IMMICH_API_KEY`.

### Better matching with Immich's CLIP vectors (optional)
Without it the app works, with simpler suggestions: photos are matched with the lyrics through people, places and dates
(and tags, with photo analysis), not by what they show. With it, Slidesong compares the vectors Immich already computed with each line.
It takes three things:

1. A Postgres role that can only read the vectors. Vectors are only read for photos the API already returned, so
   Immich's permissions still hold. Then set `IMMICH_VEC_DSN`.
   ```sql
   CREATE ROLE slidesong_ro LOGIN PASSWORD 'change-me' CONNECTION LIMIT 5;
   ALTER ROLE slidesong_ro SET default_transaction_read_only = on;
   GRANT CONNECT ON DATABASE immich TO slidesong_ro;
   GRANT USAGE ON SCHEMA public TO slidesong_ro;
   GRANT SELECT ("assetId", embedding) ON smart_search TO slidesong_ro;
   ```
2. Immich's machine-learning service, for the text side: `IMMICH_ML_URLS`. While it does not answer, photos are
   chosen without it and the job says so.
3. **The same CLIP model as Immich**: `IMMICH_CLIP_MODEL`, the one in Immich → Administration → Settings → Machine
   Learning → Smart Search. Slidesong asks for `nllb-clip-large-siglip__mrl` (multilingual) unless told otherwise;
   Immich's own default is `ViT-B-32__openai`. With vectors of a model of another size, Slidesong leaves them aside
   and says so in its log; two models of the same size cannot be told apart and would give meaningless matches.

Immich's compose file publishes neither Postgres (5432) nor machine learning (3003). Publish them where only
Slidesong reaches them, for example `ports: ["127.0.0.1:5432:5432"]` on `database` and
`ports: ["127.0.0.1:3003:3003"]` on `immich-machine-learning`.

### Security
**Slidesong has no login.** Anyone who can reach it can see any photo of the Immich user whose key it uses, and
change or delete projects. Keep it on your home network or VPN, or behind an authenticating proxy (for example
Cloudflare Access, Authelia or oauth2-proxy).

Two things keep other web sites from using it through your browser:
- **It only answers to names they cannot fake**: IP addresses, `localhost`, names without dots and names ending in
  `.local`, `.lan`, `.home`, `.home.arpa`, `.internal` or `.ts.net`. **If you open it by a domain name, set
  `SLIDESONG_ALLOWED_HOSTS`**. Then only the listed ones work, so list every name and address in use: `localhost`,
  LAN addresses and the one in the worker's `SLIDESONG_IMAGES_URL` too. `*` answers to any name, without this
  protection against DNS rebinding.
- **Changes are only accepted from its own page**, and so are backups and the reads that cost a lot. Scripts such as
  `curl` are not affected. A reverse proxy on plain http must pass on the `Host` header with its port (in nginx,
  `proxy_set_header Host $http_host;`).

It listens on every interface: behind a proxy on the same machine, firewall the port or make it listen on the machine
only, with a `docker-compose.override.yml`:
```yaml
services:
  slidesong:
    command: ["uvicorn", "slidesong.app:app", "--host", "127.0.0.1", "--port", "8096"]
```
Keep port 8096 inside the container: Docker's health check asks `http://127.0.0.1:8096`.

## Updating
If you open Slidesong by a domain name, or the GPU worker reaches it by one, and you have never set
`SLIDESONG_ALLOWED_HOSTS`, set it first: it no longer answers to any name (see [Security](#security)).

Make a [backup](#backups) first. Then:
```sh
git pull && docker compose pull && docker compose up -d
```
Every change to `main` that passes the CI is published as `ghcr.io/rafa17campos/slidesong:main` and as `:sha-<commit>`
(the last five are kept; amd64). To go back to one: `SLIDESONG_IMAGE=ghcr.io/rafa17campos/slidesong:sha-<commit> docker
compose up -d`.

With a [GPU worker](#gpu-worker-optional), copy its files again too and restart it, so both run the same code. An
older worker that cannot prove that it has the token is left aside, and the work is done on the Slidesong machine.

## GPU worker (optional)
`slidesong/worker.py` runs the heavy jobs on a machine with an NVIDIA GPU: Whisper large-v3 on CUDA, rendering
with NVENC, the photo quality scores (`scorer/`: aesthetics, faces, sharpness) and the RAM++ tags (`tagger/`), which
the sensitive-photo warnings and part of the matching come from. Without it everything except the photo scores
and tags runs on the Slidesong machine, more slowly.

What the GPU machine needs: an NVIDIA driver, [uv](https://docs.astral.sh/uv/) (it installs the Python each part
asks for), FFmpeg and ffprobe on the PATH (built with NVENC), and Git (the tagger installs RAM++ from GitHub). The
first jobs download several gigabytes of models.

1. Copy `slidesong/`, `pyproject.toml`, `uv.lock` and `worker/start-worker.bat` (Windows) or
   `worker/start-worker.sh` (Linux) to a folder on the GPU machine; run `uv sync --extra gpu` there. For the
   scores and tags, copy `scorer/` and `tagger/` next to it and run `uv sync` inside each. (Tested on Windows with
   an RTX 2070; on Linux you also need CUDA 12 and cuDNN 9 for faster-whisper.)
2. `worker.env` next to the start script (see `worker/worker.env.example`): a token (`openssl rand -hex 32` makes a
   good one; `change-me` is not accepted), and a read-only Immich key of
   its own (`asset.read`, `asset.view`, `asset.download`, `face.read`) so it fetches photos and faces itself
   (`asset.download` is for the originals the scorer measures small faces on). Without that key it
   gets them through Slidesong (`SLIDESONG_IMAGES_URL`).
3. In Slidesong's `secrets.env`: `SLIDESONG_WORKER_URL` and the same `WORKER_TOKEN`. If the worker reaches
   Slidesong (`SLIDESONG_IMAGES_URL`) by a domain name, or you set `SLIDESONG_ALLOWED_HOSTS`, include that name in it.
4. Start it by hand when you make videos. Before each job Slidesong checks `GET /health`, where the worker
   proves that it has the same token (Slidesong sends it nothing otherwise); if the worker is off,
   jobs run locally; if it is busy, they wait for it (up to 15 minutes; a suggestion, 10). The photo analysis waits for it. One job at
   a time. Firewall its port (8097) so only its clients reach it: it is plain http, so
   whoever can read the network between them can read the token.

Every job has a generous time limit (30 minutes plus a share per photo or per second of song, never over 24 hours):
past it the worker stops the job, which ends in an error; a job stuck past it has its processes (ffmpeg, the
analysers) killed 2 minutes later, and Slidesong gives up on it 10 minutes later (it then does the work itself, as
when the worker is off; it also does after a run of errors from the worker, cancelling the job there first). A job
is only seen by the client that started it, its files are deleted once its result is downloaded, and those left
behind when the worker stops are deleted when it starts again.

The scorer and the tagger are replaceable: any program that keeps the contract in
[docs/analysers.md](docs/analysers.md) works (`SCORER_DIR`, `TAGGER_DIR`); it gets the Immich key or the token in
its environment (`ANALYSER_IMMICH_KEY`, `ANALYSER_TOKEN`), never in its input file when its `analyser.json` says
`"credentials": "env"` (an older one still finds them there, for one release). The worker can serve other apps too,
each with its own token (`WORKER_TOKENS`): with its own Immich key, a client
only sends asset ids to `/score` and `/tag` and polls `/jobs/{id}`. A client that can wait may ask for
`video_mode=deep`: videos are then analysed on frames of their own, not only on Immich's preview (see
[docs/analysers.md](docs/analysers.md#videos)); Slidesong itself uses the quick default.

## Lyrics model (optional)
With `ANTHROPIC_API_KEY`, Claude reads the lyrics once per song: for every line an English translation, what a
photo illustrating it would show, a few tags, and the month or season it names. Only the lyrics, the song title
and the names of the people you chose are sent; never photos. It costs a few cents per song.

Without it, a local translator is used if you install one: convert
[NLLB-200 distilled 600M](https://huggingface.co/facebook/nllb-200-distilled-600M) (non-commercial licence) or,
for Spanish only, [opus-mt-es-en](https://huggingface.co/Helsinki-NLP/opus-mt-es-en) with CTranslate2 into
`data/models/nllb-600m-ct2` or `data/models/opus-mt-es-en-ct2`:
```sh
ct2-transformers-converter --model facebook/nllb-200-distilled-600M --output_dir data/models/nllb-600m-ct2 \
  --quantization int8 --copy_files sentencepiece.bpe.model
```
(for opus-mt, `--copy_files source.spm target.spm`). The converter needs `transformers` and `torch`, which
Slidesong does not install: run it where you have them. With both models, `SLIDESONG_TRANSLATOR` (`nllb`, the
default, or `opus`) chooses the one for Spanish.
Without either, lines are matched in their own language only.

## Photo analysis kept by another service (optional)
With `SLIDESONG_INSIGHTS_URL` and `SLIDESONG_INSIGHTS_TOKEN` (`slidesong/insights.py` has the contract), Slidesong
takes the quality scores and tags from a service that keeps them for your whole library (and drives the same
worker) before each suggestion, keeps a copy, and analyses what that service lacks the usual way. Every lookup
also has that service queue the photos it lacks. Any failure, or a
reply slower than 2 s, just means the usual way.

## Languages
English and Spanish, for the interface and for the songs. The song's language is detected from the lyrics or
chosen in the Song step; Whisper, the lyrics model, the local translator and the CLIP text encoder are told it.
With the lyrics model, songs in other languages work too, without the word lists, if they are written in the Latin
alphabet: the fonts of titles, captions and subtitles are only meant for it, and lack the letters of Vietnamese and
some of Romanian.

### Adding a language
- **Songs:** copy `slidesong/languages/en.py` to `slidesong/languages/<code>.py` (ISO 639-1) and fill it in: common
  words (to detect it), months, seasons, the words for each thing a line can name, countries, place stop words and
  Suno section words. It is found on its own (`tests/test_lexicon.py` checks it defines everything).
- **Interface:** copy `frontend/src/i18n/locales/en/` to `frontend/src/i18n/locales/<code>/` and translate it
  (`common.json` also holds the language's own name and its locale for dates); the folder is found on its own and
  the language appears in the switch (`i18n.test.ts` checks every key is there). For the server's messages, add
  `TEXTS` (and `WORDS`, the words that fill their placeholders) to the language's module, as in
  `slidesong/languages/es.py`.

## Backups
«Backup» (home page, or a project's ⋯ menu) downloads a zip laid out like the data folder: each project's
`project.json`, undo history and song (and, if asked, the videos made), plus what was learned, the levels set by
hand and the photo analysis for a whole backup (one backup at a time). Photos stay in Immich. `backup-manifest.json` lists every file with its SHA-256
(`python -c "from pathlib import Path; from slidesong import backup; print(backup.verify(Path('backup.zip')))"`).
From a script it is a POST: `curl -X POST -o backup.zip 'http://slidesong:8096/api/backup?videos=true'` (`?project=<id>`
for one project).
Only restore backups you made. To restore: stop Slidesong, unzip over the data folder (`unzip -o backup.zip -d data`), start it again. Projects
from an older Slidesong are brought up to date when it starts; one saved by a newer Slidesong only opens there.

## Development
- Server: `uv sync`, then `set -a; . ./secrets.env; set +a; uv run uvicorn slidesong.app:app --port 8096 --reload`.
- Interface: `cd frontend && npm install && npm run dev` (port 5196, proxies `/api` to 8096). To have the server
  serve it instead, `npm run build` and start the server with `SLIDESONG_WEB=frontend/dist`.
- The image: `docker build -t slidesong:local . && SLIDESONG_IMAGE=slidesong:local docker compose up -d`; back to the
  published one with `docker compose up -d`.
- Checks, the ones CI runs: `uv run pytest` (no Immich needed), `uvx ruff@0.17 check .` and `uv lock --check` (also
  with `--project scorer` and `--project tagger`); in `frontend/`, `npm run typecheck`, `npm run lint`,
  `npm run format:check`, `npm test` and `npm run build`.
- Code, comments and commits in English; every text people see goes through the translations (`frontend/src/i18n`,
  `slidesong/i18n.py` with `slidesong/languages/`).

### How it works
- **Server layout**: `app.py` puts the request path together and includes the API modules (`api_projects.py`,
  `api_shots.py`, `api_learning.py`, `api_system.py`, `api_images.py`, `api_media.py`); they work through
  `store.py` (projects on disk, one edit at a time), `jobs.py` (background work), `planning.py` (the edit plan and
  what derives from it) and `views.py` (a project as the page gets it); `web.py` serves the interface.
- **Song** (`analyze.py`): beats and audio features with librosa, lyrics aligned with faster-whisper, shots planned
  from the pace and the song's sections (Suno tags like `[Chorus – Energetic…]`).
- **Photos** (`suggest.py`, `lexicon.py`): candidates from Immich, the best of each burst, scored per shot (quality
  and faces from the worker, CLIP affinity with the line and its English reading, people, places, months, seasons,
  things the line names, the theme, what to avoid) and placed in time order with dynamic programming.
- **Edit plan** (`plan.py`): each shot's layout (zoom, pan, tilt, whole photo, album prints, diptychs) and each
  transition (cut, fade, push, dips, flash, zoom…), from the sections, the beat, the continuity between photos
  (same moment, or a new chapter) and the camera moves, with a reason shown in the editor. The worker renders
  exactly this plan (`render.py`).
- **Learning** (`learn.py`): every correction becomes pairwise preferences; the scoring weights are refitted with a
  pairwise logistic loss pulled towards the defaults, and only used when they agree better with held-out
  corrections. The «Learning» page shows them, lets you remove corrections and set each signal's level.
- **State**: `data/projects/<id>/project.json` (+ song, videos, undo history); photo scores in `data/scores.sqlite`.

## License
Copyright (C) 2026 Rafa Campos

Slidesong is free software: you can redistribute it and/or modify it under the terms of the
[GNU Affero General Public License](LICENSE) as published by the Free Software Foundation, version 3.
It is distributed in the hope that it will be useful, but WITHOUT ANY WARRANTY; without even the implied warranty
of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the license for details.

If you run a modified Slidesong for other people over a network, the AGPL asks you to offer them its source:
point `SLIDESONG_SOURCE_URL` to it (the «Source code» link at the bottom of the home page).

## Third-party software, models and data
Nothing third-party is included in this repository except the two fonts burnt into videos (`slidesong/fonts/`,
with their licences). The published image also holds, unmodified, Debian's packages (FFmpeg among them:
**GPL-2.0-or-later**) and the Python and JavaScript dependencies, with their licences inside. Everything else is
installed or downloaded by whoever runs Slidesong, under its own licence:
- [aesthetic-predictor-v2-5](https://github.com/discus0434/aesthetic-predictor-v2-5) in the worker's `scorer/`:
  **AGPL-3.0**.
- [Recognize Anything (RAM++)](https://github.com/xinyu1205/recognize-anything) in `tagger/`, code and weights:
  Apache-2.0. [MediaPipe](https://github.com/google-ai-edge/mediapipe) face landmarks: Apache-2.0.
- [faster-whisper](https://github.com/SYSTRAN/faster-whisper) and the Whisper models: MIT.
  [librosa](https://librosa.org): ISC. [OpenTimelineIO](https://opentimeline.io): Apache-2.0.
- Optional translators: NLLB-200 (CC-BY-NC-4.0, non-commercial), opus-mt-es-en (Apache-2.0).
- Place names: [GeoNames](https://www.geonames.org) (CC BY 4.0), downloaded on first use and credited where they
  are shown.
- Fonts: Caveat, Fredoka (burnt into videos, `slidesong/fonts/`), Instrument Sans and Instrument Serif: SIL Open
  Font License 1.1.
- On the GPU worker, PyTorch and faster-whisper use NVIDIA's CUDA libraries, installed from NVIDIA under its own
  (proprietary) licence.
- Python and JavaScript dependencies: permissive or weak-copyleft licences (MIT, BSD, ISC, Apache-2.0, MPL-2.0,
  LGPL), all compatible with the AGPL.
