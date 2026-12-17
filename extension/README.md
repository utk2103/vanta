# Vanta extension

1. `chrome://extensions` -> Developer mode -> Load unpacked -> this folder.
2. Options: set server URL (default `http://127.0.0.1:8000`), API token (from the server `.env`), default preset id.
3. Set `VANTA_EXTENSION_ID` on the server to this extension's id (CORS).

Popup: Capture page, Record tab (start/stop), Open UI. Right-click a `<video>` -> "Send video to Vanta".
Output folder is asked on every send; blank uses the server default.
