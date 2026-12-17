export const DEFAULTS = { serverUrl: "http://127.0.0.1:8000", token: "", defaultPreset: "" };

export async function getCfg() {
  return { ...DEFAULTS, ...(await chrome.storage.local.get(Object.keys(DEFAULTS))) };
}

export async function call(cfg, path, { json, form, method, signal } = {}) {
  const headers = { Authorization: `Bearer ${cfg.token}` };
  let body;
  if (json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(json);
  } else if (form) {
    body = form;
  }
  const res = await fetch(cfg.serverUrl.replace(/\/+$/, "") + path, {
    method: method || (body ? "POST" : "GET"),
    headers,
    body,
    signal,
  });
  if (!res.ok) throw new Error(`${path}: HTTP ${res.status} ${await res.text()}`);
  return res.json();
}

// Empty output folder -> null -> server default.
export const outOrNull = (v) => (v && v.trim() ? v.trim() : null);
// "" (no preset) -> null; otherwise the numeric preset id.
export const presetOrNull = (v) => (v ? Number(v) : null);

// Fills a <select> with the user's presets and preselects the stored default.
export async function fillPresets(cfg, select) {
  for (const p of await call(cfg, "/api/v1/presets")) select.add(new Option(p.name, p.id));
  select.value = cfg.defaultPreset;
}

// `done` survives retries: once the upload succeeded, a retry only repeats the preset call.
export async function uploadRecording(cfg, blob, outputDir, presetId, signal, done = {}) {
  if (!done.media) {
    const form = new FormData();
    form.append("file", blob, `recording-${Date.now()}.webm`);
    form.append("source", "tab-record");
    done.media = await call(cfg, "/api/v1/media", { form, signal });
  }
  const media = done.media;
  if (!presetId) return { media };
  const job = await call(cfg, `/api/v1/presets/${presetId}/run`, {
    json: { media_id: media.id, output_dir: outOrNull(outputDir) },
    signal,
  });
  return { media, job };
}
