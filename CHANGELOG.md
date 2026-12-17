# Changelog

## 0.1.0

Initial release.

- Local FastAPI backend: ffmpeg compress (target size, CRF or bitrate; h264/h265), reframe (smart, center, pad), analyze (bitrate, scenes, contact sheet), quality compare (PSNR/SSIM).
- Headless page capture via Playwright (Chromium).
- Jobs with SSE progress, cancel, presets and chains, folder batch.
- Next.js UI: library, job progress, compare, presets, batch, capture, settings.
- Chrome MV3 extension: capture page, record tab, send video.
- `vanta` CLI.
- Docker packaging and CI.
