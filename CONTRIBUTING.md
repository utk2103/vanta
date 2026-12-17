# Contributing to Vanta

Small focused PR > big rewrite. One concern per PR. New features or architecture changes: open an issue first. Refactor-only PRs are not accepted unless requested for a concrete fix.

## Setup

```bash
uv python install 3.12 && uv venv --python 3.12
uv pip install -e ".[capture]" --group test --group lint
uv run playwright install chromium
cd frontend && npm install
```

## Checks (same as CI)

```bash
uv run ruff check . && uv run mypy && uv run pytest
cd frontend && npm test && npm run build && npm run lint
```

Capture and extension tests skip when Chromium is not installed.

## Conventions

- `routes/` stay thin; logic lives in `app/services/`. Services are pure (paths and params in, result out, no DB); `services/jobs.py` adds persistence.
- Schemas in `app/schemas/`, ORM models in `app/db/models.py`; schema changes need an Alembic migration.
- Every user-supplied path goes through the allowed-roots check. Inputs are never modified.
- Output folder is asked on every run in every client (UI, CLI, extension).
- Every media/job/preset lookup is scoped by `user_id`.

## What to edit

| To change | Edit |
|---|---|
| Compress / reframe / analyze / quality behaviour | `app/services/compress.py`, `reframe.py`, `faces.py`, `analyze.py`, `scenes.py`, `quality.py`, `probe.py`, `ffmpeg.py` |
| Page capture | `app/services/capture.py`, `app/routes/capture.py` |
| URL fetch | `app/services/fetch.py`, `app/routes/media.py` |
| Job lifecycle, worker, presets | `app/services/jobs.py`, `worker.py`, `presets.py` |
| Batch | `app/services/batch.py`, `app/routes/batch.py` |
| Output folder defaults, path safety | `app/services/storage.py`, `app/routes/fs.py` |
| Auth token | `app/services/auth.py` |
| API route or request/response shape | `app/routes/*.py`, `app/schemas/*.py`, then `frontend/lib/types.ts` |
| Settings | `app/config.py`, `.env.example`, README config table |
| DB models and migrations | `app/db/models.py`, `alembic/versions/` |
| CLI | `vanta/cli.py` |
| UI pages and components | `frontend/app/`, `frontend/components/`, `frontend/lib/api.ts` |
| UI API proxy (token injection, loopback guard) | `frontend/app/api/[...path]/route.ts`, `frontend/lib/proxy.ts` |
| Chrome extension | `extension/` (`background.js`, `popup.js`, `options.js`, `manifest.json`) |
| Docker, CI | `dockerfile`, `docker-compose.yml`, `.github/workflows/ci.yml` |

## Packaging note

`app/db/migrate.py` finds `alembic/` relative to the source tree (`PROJECT_ROOT` in `app/config.py`, which also anchors the default `data/`, DB and `.env`), so the Docker image installs the project editable and copies `alembic/`. Don't switch to a wheel-only install without changing that.
