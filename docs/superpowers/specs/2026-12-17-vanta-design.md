# Vanta — Design

Date: 2026-12-17. Status: draft, pending approval.

## 1. Intent

A local-first video workbench, the "video flagship" sibling of Prompt-Studio. It wraps ffmpeg/ffprobe for the jobs the user currently does by hand in one-off shell sessions:

- shrink videos under a size cap (e.g. "everything over 20 MB → under 20 MB"),
- tune quality/bitrate,
- reframe aspect ratio without cutting the subject (e.g. 9:16 eyewear ads → 1:1, face kept in frame per shot),
- analyse videos (shots, bitrate, loudness, black/freeze frames, keyframes, contact sheets),
- capture web pages to video with headless Chrome, and
- push videos from the user's own Chrome into the pipeline through a Chrome extension.

Primary user: one operator (the owner) on their own machine, working on AI-generated ad videos (Higgsfield outputs, eyewear catalogue videos). Success = the two jobs already done by hand in this session (20 MB compression, face-aware 9:16→1:1) become one click in the UI, one command in the CLI, or one click in the extension, for a single file or a folder.

## 2. Goals

1. **Compress**: target size (two-pass, verified, auto-retry lower if over), target quality (CRF), or target bitrate. Codecs H.264 and H.265. Audio copy or re-encode.
2. **Reframe**: any input → 1:1, 4:5, 9:16, 16:9. Modes: `smart` (face-aware, one crop position per shot), `center` crop, `pad` (blurred-background letterbox, never cuts anything).
3. **Analyse**: ffprobe metadata; shot cuts; per-second bitrate; keyframe interval; black, freeze and silence segments; EBU R128 loudness; contact sheet and thumbnails. Optional quality comparison of output vs source (VMAF if ffmpeg has libvmaf, else SSIM/PSNR).
4. **Capture (headless Chrome)**: record a URL to MP4 with given viewport, duration, fps, optional wait-for-selector and scroll. Output feeds straight into the other operations.
5. **Chrome extension (MV3)**:
   - "Capture this page" sends the active tab's URL to the server-side headless capture.
   - "Record this tab" records the visible tab with audio via `chrome.tabCapture` and uploads it.
   - Right-click a `<video>` → "Send to Vanta" sends the video's `src` URL to the backend for download (http/https only; `blob:` sources fall back to tab recording).
   - Each send can carry a preset (e.g. "compress <20 MB", "reframe 1:1 smart", "analyse").
6. **Batch**: run any operation over a folder, recursively, with a filter (e.g. size > 20 MB). Inputs are never modified. Files that don't match the filter are skipped, not copied. A failed item doesn't stop the batch; it is listed in the batch summary.
7. **Presets**: named, reusable operation chains (e.g. `ig-square` = reframe 1:1 smart → compress < 20 MB).
8. **Three front doors over one service layer**: web UI, CLI, and HTTP API (the extension uses the API).

## 3. Non-goals

- Multi-user SaaS, sign-up, billing, cloud storage. The `user_id` is carried through the code but is a single local operator.
- GPU or ML quality scoring (that is `video-eval-platform`'s job). No duplicating its OpenCV/VBench metrics.
- Video editing (timelines, titles, transitions).
- Audio capture in server-side headless capture (headless Chromium has no audio output). Tab recording in the extension does capture audio.
- ffmpeg.wasm / in-browser processing.

## 4. Anti-goals (a failure even if it "works")

- Overwriting or deleting input files. Every operation writes a new file. The manual run earlier in this session moved originals aside; the product never does that.
- Building ffmpeg commands as shell strings. Always use argument lists, never `shell=True`.
- Swallowing ffmpeg errors. A failed job keeps the ffmpeg stderr tail and the exact argv.
- Reporting a size or quality target as met without measuring the output file.
- Any web page being able to drive the local server (see §7 Security).

## 5. Approaches considered

| | Approach | Trade-off | Verdict |
|---|---|---|---|
| A | ffmpeg.wasm in the browser | Private and serverless, but 5–20× slower, ~2 GB ceiling, no headless capture | Rejected |
| B | **Local FastAPI + native ffmpeg + Playwright headless Chromium capture + MV3 extension as a client** | Full ffmpeg speed and features. Capture and extension share one job pipeline. Needs a local server running. | **Chosen by user** ("2nd with feature of 3rd") |
| C | Extension-only (tabCapture + MediaRecorder) | No server, but no compression, reframing or analysis worth having | Rejected |

## 6. Architecture

```
Chrome extension ─┐
Next.js UI ───────┼─HTTP──► FastAPI (/api/v1) ─► services/ ─► ffmpeg / ffprobe (subprocess, argv)
CLI (vanta) ────┘   SSE ◄─ job progress      │            └► Playwright Chromium (capture)
                                               └► SQLAlchemy (SQLite dev / Postgres prod)
                                               └► data/ media store
```

### 6.1 Repo layout (mirrors Prompt-Studio)

```
Vanta/
├── README.md  CONTRIBUTING.md  CHANGELOG.md  LICENSE  .env.example  .gitignore
├── pyproject.toml (pdm, ruff, mypy strict, pytest, bandit; same sections as Prompt-Studio)
├── alembic.ini  alembic/versions/
├── dockerfile  docker-compose.yml   (API image includes ffmpeg + playwright chromium)
├── app/
│   ├── main.py        create_app(), router registration, HTTPError handler, API_PREFIX="/api/v1"
│   ├── config.py      AppConfig(BaseSettings), get_config() lru_cache
│   ├── exceptions.py  VantaError → HTTPError → BadRequest/NotFound/Conflict/FfmpegError
│   ├── lifespan.py    same LifespanManager pattern; starts/stops the job worker
│   ├── logger.py
│   ├── db/            models.py, session.py
│   ├── schemas/       common.py, media.py, jobs.py, operations.py, capture.py
│   ├── routes/        health.py, media.py, jobs.py, operations.py, capture.py, presets.py, batch.py
│   ├── services/
│   │   ├── ffmpeg.py      run(argv, progress_cb) → result; ffprobe(); capability detection (encoders, libvmaf)
│   │   ├── probe.py       metadata
│   │   ├── compress.py    target-size two-pass with verify-and-retry; crf; bitrate
│   │   ├── reframe.py     scene cuts → per-shot crop offset; center; pad-blur
│   │   ├── faces.py       face boxes per sampled frame (OpenCV YuNet ONNX; center fallback if unavailable)
│   │   ├── analyze.py     scenes, bitrate series, keyframes, black/freeze/silence, loudness, contact sheet
│   │   ├── quality.py     VMAF/SSIM/PSNR compare (feature-gated)
│   │   ├── capture.py     Playwright + CDP screencast → ffmpeg
│   │   ├── fetch.py       download a video URL (extension "send video")
│   │   ├── jobs.py        queue, worker, state machine, progress fan-out
│   │   ├── presets.py
│   │   └── storage.py     media paths under data root; path-safety checks
├── vanta/cli.py  (`vanta` entry point; calls app.services directly, no server needed)
├── frontend/           Next.js 14 App Router + Tailwind + TS; lib/api.ts, lib/types.ts, components/, components/views/
├── extension/          MV3: manifest.json, background.js (service worker), popup.html/js, offscreen.html/js, options.html/js
├── tests/unit  tests/integration  tests/support (synthetic video fixtures via ffmpeg lavfi)
└── .github/workflows/ci.yml
```

### 6.2 Jobs

Every operation request carries `output_dir` (required; clients pre-fill the sibling default from `GET /api/v1/fs/default-output?media_id=&op=`). Every operation (compress, reframe, analyse, capture, fetch, preset, batch item) is a **job**:

- Table `jobs`: id, user_id, kind, status (`queued|running|succeeded|failed|cancelled`), origin (`server|cli`), pid, params JSON, input_media_id, output_media_id, progress 0–1, result JSON, error, ffmpeg_argv, stderr_tail, created/started/finished timestamps, parent_id (for preset chains and batches).
- Table `media`: id, user_id, path (absolute; files under `DATA_DIR` or referenced in place under `ALLOWED_ROOTS`), source (`upload|path|capture|fetch|tab-record|output`), probe JSON, size, duration, created_at.
- Table `presets`: id, user_id, name, steps JSON.
- Execution: an in-process asyncio worker with a concurrency semaphore (default `max(1, cpu_count // 2)`). State is committed on every transition. At startup, jobs left `running` are marked `failed` ("interrupted by restart") and are not resumed. This is the same single-process ceiling as `video-eval-platform`; mark it `lean:` in code.
- Progress: ffmpeg `-progress pipe:1` is parsed into a fraction using the known duration, and pushed to subscribers. `GET /api/v1/jobs/{id}/events` is SSE (streaming first). Cancel = terminate the subprocess.

### 6.3 Operation semantics (from the session's proven recipes)

- **Compress, target size**: video bitrate = `target_bytes*8/duration − audio_bitrate`. libx264/libx265 `-preset slow` two-pass, `-movflags +faststart`. Measure the output; if it is over the cap, retry at 90% of the target, up to 3 attempts, then fail with sizes. Default target = 95% of cap. Cap is in MB = 10⁶ bytes. The UI says so.
- **Reframe smart**: detect scene cuts (`select='gt(scene,T)'`, T default 0.3); sample frames at 2 fps; detect faces; desired offset per frame puts the eye line (~38% down the face box) at 40% of the output frame; one offset per shot = median of that shot's frames; shots with no face use the video median, else center. Build a piecewise `crop` x/y expression over `t`. Works for vertical or horizontal crop axis. Encode CRF 18, copy audio.
- **Reframe pad**: scale to fit, over a blurred scaled-to-fill copy of itself.
- **Analyse** returns JSON (and the UI charts it): metadata, scenes[], bitrate_per_sec[], keyframe_times[], black[], freeze[], silence[], loudness {I, LRA, TP}, contact_sheet media id.

### 6.4 Capture

Playwright Chromium, headless. Start a CDP `Page.startScreencast` (JPEG, everyNthFrame=1) and pipe frames with their timestamps into ffmpeg; normalise to constant fps with the `fps` filter; output H.264 MP4. Params: url, width, height, device_scale_factor, duration_s, fps (default 30), wait_for (selector or `networkidle`), scroll (none | smooth-to-bottom over the duration), full-page screenshot toggle. Only `http`/`https` URLs. If Playwright or its browser is not installed, capture endpoints return 503 with the install command. The rest of the app still works.

### 6.5 Chrome extension (MV3)

- `manifest.json`: permissions `activeTab`, `tabCapture`, `offscreen`, `contextMenus`, `storage`; host permission only for the configured server origin (default `http://localhost:8000/*`).
- Options page: server URL, API token, default preset.
- Popup: shows server status (`/health`), a preset dropdown, and three buttons (Capture page, Record tab start/stop, Open UI).
- Tab recording: `chrome.tabCapture.getMediaStreamId` → offscreen document → `MediaRecorder` (webm VP9/Opus) → upload `POST /api/v1/media` (multipart) → optional preset job.
- Context menu on `video` elements: send `srcUrl` + page URL to `POST /api/v1/media/fetch`.
- No build step: plain JS modules, so it loads via "Load unpacked".

## 7. Security

- Server binds to `127.0.0.1` by default.
- All `/api/v1` routes require `Authorization: Bearer <VANTA_API_TOKEN>`. A random token is generated into `.env` on first run if missing, and printed once. The UI reads it server-side; the extension stores it in `chrome.storage.local`. This stops random websites from driving the local server through the browser.
- CORS is restricted to the UI origin and `chrome-extension://<VANTA_EXTENSION_ID>`.
- Paths: uploads, captures and fetches live under `DATA_DIR`. Local files are referenced in place (absolute path, not copied). Local inputs and every output folder must be under `ALLOWED_ROOTS` (config list, default `/Users/comify/Work/3-Resources/`), resolved and checked against traversal and symlinks.
- Fetch and capture: `http`/`https` only; size cap on downloads (`FETCH_MAX_MB`); timeout.
- ffmpeg/ffprobe are invoked only via argv lists. User-supplied values go in as typed, validated numbers and enums, never raw filter strings.

## 8. API surface (v1)

| Method | Route | Purpose |
|---|---|---|
| GET | `/health` | status, ffmpeg version, capabilities (encoders, libvmaf, playwright) |
| POST | `/api/v1/media` | upload file (multipart) |
| POST | `/api/v1/media/path` | register a local file under ALLOWED_ROOTS |
| POST | `/api/v1/media/fetch` | download from URL → job |
| GET | `/api/v1/media` · `/api/v1/media/{id}` · `/api/v1/media/{id}/file` (range-enabled) · `/api/v1/media/{id}/thumb` | browse/stream |
| POST | `/api/v1/ops/compress` · `/reframe` · `/analyze` · `/quality` | create job on a media id |
| POST | `/api/v1/capture` | headless capture → job |
| POST | `/api/v1/batch` | folder + filter + operation or preset → parent job with children |
| GET/POST/DELETE | `/api/v1/presets` | CRUD |
| GET | `/api/v1/fs/list?path=` | list folders under ALLOWED_ROOTS (output-folder picker) |
| GET | `/api/v1/jobs` · `/api/v1/jobs/{id}` · `/api/v1/jobs/{id}/events` (SSE) · POST `/api/v1/jobs/{id}/cancel` | track |

## 9. Frontend

Next.js 14 App Router, Tailwind, TS, styled like Prompt-Studio (side nav + views). Pages:

- **Library**: media grid with thumbnails, size, duration and aspect ratio; drop zone for upload.
- **Media detail**: player; probe metadata; analysis panel with shot timeline, bitrate chart, loudness and black/freeze markers; action buttons (Compress, Reframe, Analyse, Compare quality, Run preset).
- **Compare**: source vs output side by side with synced playback, plus a size, bitrate and quality delta table.
- **Jobs**: live list via SSE with progress bars, cancel, and an error drawer (argv + stderr tail).
- **Capture**: URL form → job.
- **Batch**: folder path, filter, operation or preset → progress per item.
- **Presets** and **Settings** (token, data dir, capabilities readout).

All API calls go through `frontend/lib/api.ts`. Server components by default; client components only where the UI is interactive (player, SSE, forms).

## 10. CLI

`vanta compress <path|dir> --max-mb 20 [--codec h264] [--out DIR]`, `vanta reframe <path|dir> --aspect 1:1 --mode smart`, `vanta analyze <path> [--json]`, `vanta capture <url> --size 1080x1920 --duration 10`, `vanta preset run <name> <path|dir>`, `vanta serve`. The CLI calls the services directly and does not need the server.

## 11. Testing

- Fixtures are generated at test time with ffmpeg `lavfi` (`testsrc2`, `sine`, colour bars with hard cuts, and a black segment). No binary fixtures in git.
- Unit tests: bitrate math, crop-offset math (face boxes → per-shot offsets), the crop-expression builder, ffmpeg progress parsing, path safety, and the token guard.
- Integration tests: run real ffmpeg on fixtures; assert the compressed output is under the cap, the reframed output has the exact target dimensions, analysis finds the planted cuts and black segment, and the API job lifecycle including SSE.
- Capture tests are skipped when the Playwright browser is absent.
- Extension: one smoke test that loads the unpacked extension in Playwright Chromium and checks that the popup renders and that `/health` is called.
- CI mirrors Prompt-Studio: backend (ruff, mypy, pytest with ffmpeg installed via apt) and frontend (build + lint).

## 12. Decided by user

- **Output location is asked on every run** (UI dialog, CLI `--out` prompt when omitted, extension asks per send). The pre-filled default is a sibling folder next to the input, named after the operation (e.g. `gen-vids/square/`, `video samples/compressed/`), mirroring subfolders, created if missing. The folder picker is rooted at `/Users/comify/Work/3-Resources/`. Uploads, captures and fetches with no local parent default to `DATA_DIR/outputs/`.

- Approach B: server-side ffmpeg + Playwright headless Chrome capture, plus a Chrome extension as a client.
- Structure and coding conventions follow `/Users/comify/Personal/Projects/Prompt-Studio`.
- Plan first, then build via parallel subagents on independent parts.

## 13. Implementation decisions

- Name `Vanta` (package `vanta`, CLI `vanta`), at `/Users/comify/Personal/Projects/Vanta`.
- Face detection uses OpenCV YuNet (cross-platform, ~230 KB ONNX model, downloaded on first use and cached under `DATA_DIR/models`) instead of macOS Vision, so it also runs in Docker and Linux CI.
- In-process asyncio job worker instead of Celery/ARQ.
- SQLite by default, Postgres via `DATABASE_URL`, same as the user's stack.
- Inputs are never modified.
- Static bearer token auth for the local server, because the extension makes the server reachable from the browser. The token is used only by the extension and the CLI-to-server path. The web UI never sees it: every UI request, including SSE and media range streaming, goes through Next.js route handlers (`frontend/app/api/[...path]/route.ts`) that add the token server-side and stream the response through.
- CLI and server share one DB (SQLite in WAL mode). Services in `app/services/` are pure: file paths and params in, result out, no DB. `services/jobs.py` wraps them with persistence, and both the server and the CLI use it. Each job records `origin` (`server|cli`) and `pid`; at startup the server fails only `running` jobs whose pid is no longer alive.
- Docker is for packaging and CI only. Native macOS is the supported way to run it.

## 14. Left to the builder

Internal module boundaries beyond §6.1, UI visual details within the Prompt-Studio look, exact chart library (prefer none: SVG), default preset list, logging format.

## 15. Build plan shape (for writing-plans)

Contracts first, then parallel work:

0. **Contracts** (sequential, by the lead): repo skeleton, `pyproject.toml`, config, exceptions, `app/schemas/*`, db models + first migration, `services/ffmpeg.py` interface, API route table stubs, `frontend/lib/types.ts` mirrored from schemas.
1. Then in parallel:
   - **A** media services (probe, compress, reframe+faces, analyse, quality) + tests
   - **B** capture + fetch services + tests
   - **C** jobs worker, routes, SSE, auth, storage + integration tests
   - **D** frontend
   - **E** Chrome extension
   - **F** CLI, README/CONTRIBUTING, Docker, CI
2. Integration pass by the lead: end-to-end on the user's real folders (`video samples` compression, `gen-vids` reframe), then review.
