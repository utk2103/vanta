# Vanta

Local-first video workbench: compress, reframe, analyze and capture videos with native ffmpeg, from a Next.js UI, a Chrome extension or the `vanta` CLI. Inputs are never modified.

![license](https://img.shields.io/badge/License-Apache_2.0-blue.svg)
![version](https://img.shields.io/badge/Version-0.1.0-brightgreen.svg)

## Overview

- **Compress**: target size (`--max-mb`), CRF or bitrate; h264 or h265.
- **Reframe**: change aspect ratio (e.g. 1:1, 9:16) with `smart` (face-aware), `center` or `pad` modes.
- **Analyze**: bitrate chart, shot/scene timeline, contact sheet.
- **Quality**: compare a distorted file against a reference.
- **Capture**: headless Chromium (Playwright) records a web page to video.
- **Presets and batch**: save an operation, chain it, or run it over a whole folder with size/aspect filters.
- **Output folder is asked on every run.** The default is a sibling folder next to the input, named after the operation (`compressed/`, `square/`), mirroring subfolders.

Native macOS is the supported way to run it. Docker is packaging and CI only.

## Quickstart

Requires ffmpeg on `PATH` (`brew install ffmpeg`) and [uv](https://docs.astral.sh/uv/).

```bash
uv python install 3.12 && uv venv --python 3.12
uv pip install -e ".[capture]" --group test --group lint
uv run playwright install chromium      # only needed for capture
cp .env.example .env                    # optional
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000   # or: vanta serve
```

DB migrations run automatically at startup. On first start a token is generated into `.env` and logged once; `vanta token` prints it.

Frontend:

```bash
cd frontend && npm install && npm run dev    # http://localhost:3000
```

It reads `VANTA_API_TOKEN` from the environment or `../.env`; `VANTA_API_URL` defaults to `http://127.0.0.1:8000`.

The UI's `/api` proxy adds the token server-side, so it is loopback-only: `npm run dev` / `npm start` bind `127.0.0.1`, and the proxy answers 403 unless the `Host` (and `Origin`, if sent) is `localhost`, `127.0.0.1` or `[::1]`, the request is same-origin (`Sec-Fetch-Site`), and POST/DELETE bodies are JSON or multipart. Do not expose port 3000 on a network; open the UI as `http://localhost:3000`.

## Chrome extension

1. `chrome://extensions` -> enable Developer mode -> Load unpacked -> select `extension/`.
2. Open the extension's Options and set the server URL and API token.
3. Optional: set `VANTA_EXTENSION_ID` in `.env` to the extension's id and restart the server. The extension does not need it with the default server URL: its `host_permissions` for `localhost:8000` / `127.0.0.1:8000` bypass CORS. Set it only if you point the extension at another URL. It only adds `chrome-extension://<id>` to the API's CORS origins.

Popup: capture page, record tab (start/stop), open UI. Right-click a `<video>` -> "Send video to Vanta".

## Configuration

All settings use the `VANTA_` prefix (see `.env.example`). List values are JSON; empty values use the default. Settings are read from `<checkout>/.env` (the repo root) whatever the working directory, and data/DB default to `<checkout>/data`, so the server, the CLI and `vanta token` share state from any cwd.

| Variable | Default | Purpose |
|---|---|---|
| `VANTA_API_TOKEN` | generated | Bearer token for the API |
| `VANTA_DATA_DIR` | `<checkout>/data` | DB, uploads, default outputs, models |
| `VANTA_DATABASE_URL` | `sqlite:///<checkout>/data/vanta.db` | SQLite default |
| `VANTA_ALLOWED_ROOTS` | `["/Users/comify/Work/3-Resources/"]` | Folders the API may read/write, e.g. `'["/a","/b"]'` |
| `VANTA_ALLOW_ORIGINS` | `["http://localhost:3000"]` | CORS origins |
| `VANTA_EXTENSION_ID` | | Optional: adds the extension's origin to CORS (not needed; `host_permissions` bypass CORS) |
| `VANTA_MAX_CONCURRENT_JOBS` | | Worker concurrency |
| `VANTA_FETCH_MAX_MB` / `VANTA_FETCH_TIMEOUT_S` | `2048` / `300` | URL fetch limits |
| `VANTA_FFMPEG_BIN` / `VANTA_FFPROBE_BIN` | `ffmpeg` / `ffprobe` | Binary paths |

## API

All `/api/v1` routes need `Authorization: Bearer <token>`.

| Method | Route | Purpose |
|---|---|---|
| GET | `/health` | Status, ffmpeg version, capabilities |
| POST, GET | `/api/v1/media` | Upload (multipart `file`) / list |
| POST | `/api/v1/media/path` | Register a local file under allowed roots |
| POST | `/api/v1/media/fetch` | Download from URL (job); optional `preset_id` runs that preset on the download |
| GET | `/api/v1/media/{id}` · `/file` (range) · `/thumb` | Metadata, stream, thumbnail |
| POST | `/api/v1/ops/compress` · `/reframe` · `/analyze` · `/quality` | Create a job on a media id |
| POST | `/api/v1/capture` | Headless page capture (job); optional `preset_id` runs that preset on the capture |
| POST | `/api/v1/batch` | Folder + filter + operation -> parent job with children |
| GET, POST | `/api/v1/presets` | List / create |
| DELETE | `/api/v1/presets/{id}` | Delete |
| POST | `/api/v1/presets/{id}/run` | Run on `{media_id, output_dir?}` (blank = `processed/` next to the input, or `DATA_DIR/outputs`) |
| GET | `/api/v1/jobs` | List (`status`, `parent_id`, `input_media_id`, `limit`) |
| GET | `/api/v1/jobs/{id}` · `/events` (SSE) · `/contact-sheet` | Track |
| POST | `/api/v1/jobs/{id}/cancel` | Cancel |
| GET | `/api/v1/fs/list?path=` | Folder picker, limited to allowed roots |
| GET | `/api/v1/fs/default-output` | Suggested output folder |

## CLI

`vanta` calls the services directly; no server is needed. It shares the server's DB. `PATH` may be a file or a folder. A folder runs as a batch over its videos, recursively.

- **Allowed roots apply to the CLI too.** Inputs must be under `VANTA_ALLOWED_ROOTS`. Outputs must be under the allowed roots or `DATA_DIR/outputs`. Inputs are never modified.
- **Output folder.** Without `--out`, the CLI asks on a TTY (a path outside the roots is asked again, up to 3 times). Otherwise it uses the default:
  - a file input: a folder next to the file, named after the op (e.g. `gen-vids/clip.mp4` -> `gen-vids/square/`);
  - a folder input: that op's folder inside the folder, mirroring subfolders (e.g. `gen-vids/` -> `gen-vids/square/sub/...`). Default output folders directly under a batch root (`compressed`, `square`, `analysis`, ...) are never used as inputs;
  - capture, fetch and uploads: `DATA_DIR/outputs`.
- **Progress and summary.** Progress is one line on stderr. A folder run always prints `N/M succeeded, F failed, S skipped`. An empty folder prints `no matching files`.
- **Exit codes.** `0` means every job succeeded. `1` means any failure. `130` means Ctrl-C, which cancels the job and removes its partial output.

| Command | Purpose |
|---|---|
| `vanta compress PATH [--max-mb MB (default 20) \| --crf N \| --kbps N] [--codec h264\|h265 (default h264)] [--out DIR]` | Compress to a size, quality or bitrate |
| `vanta reframe PATH --aspect 1:1\|4:5\|9:16\|16:9 [--mode smart\|center\|pad (default smart)] [--out DIR]` | Reframe (smart follows faces) |
| `vanta analyze PATH [--json] [--out DIR]` | Scenes, black/freeze/silence, loudness, contact sheet (written to `--out`) |
| `vanta quality REF DIST` | VMAF (or SSIM/PSNR) of DIST against REF; prints JSON |
| `vanta capture URL [--size WxH (default 1280x720)] [--duration S (default 10)] [--fps N (default 30)] [--out DIR]` | Record a page (needs the `capture` extra) |
| `vanta preset list` · `vanta preset run NAME PATH [--out DIR]` | List or run presets (the defaults are seeded on first use) |
| `vanta serve [--port 8000]` | Start the server on 127.0.0.1 |
| `vanta token` | Print the API token, generating one into `.env` if missing |

## Docker

Packaging only; `docker-compose.yml` runs the API (ffmpeg + Chromium), the frontend and an optional Postgres (`--profile postgres`; the image installs the `postgres` extra, i.e. `psycopg`).

```bash
mkdir -p media && VANTA_API_TOKEN=$(openssl rand -hex 24) VANTA_MEDIA_DIR=~/Videos docker compose up --build
```

For Postgres, also set `VANTA_DATABASE_URL=postgresql+psycopg://vanta:vanta@postgres:5432/vanta` and pass `--profile postgres`. Natively, install the driver with `uv pip install -e ".[postgres]"`.

Your media folder is mounted at `/media`, the only allowed root in the container.

## Development

```bash
uv run ruff check . && uv run mypy && uv run pytest
cd frontend && npm test && npm run build && npm run lint
```

See [CONTRIBUTING.md](CONTRIBUTING.md). Licensed under Apache-2.0.
