import { call, fillPresets, getCfg, outOrNull, presetOrNull } from "./api.js";

const $ = (id) => document.getElementById(id);
const say = (t) => ($("msg").textContent = t);
const cfg = await getCfg();

try {
  const h = await call(cfg, "/health");
  $("status").textContent = h.status ? "online" : "offline";
  $("status").className = h.status ? "online" : "offline";
} catch {
  $("status").textContent = "offline";
  $("status").className = "offline";
}

try {
  await fillPresets(cfg, $("preset"));
} catch (e) {
  say(String(e.message));
}

const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
// Blank = server default; only the user's last folder is remembered.
$("out").value = (await chrome.storage.local.get("lastOutputDir")).lastOutputDir || "";
const saveOut = () => chrome.storage.local.set({ lastOutputDir: $("out").value.trim() });

$("capture").onclick = async () => {
  try {
    await saveOut();
    const job = await call(cfg, "/api/v1/capture", {
      json: {
        params: { url: tab.url, width: 1280, height: 720, duration_s: 5, fps: 30 },
        output_dir: outOrNull($("out").value),
        preset_id: presetOrNull($("preset").value),
      },
    });
    say(`Capture job ${job.id ?? "queued"}`);
  } catch (e) { say(String(e.message)); }
};

let rec = (await chrome.storage.session.get("rec")).rec || { state: "idle" };
function renderRec() {
  const b = $("record");
  b.disabled = rec.state === "uploading";
  b.textContent = { recording: "Stop recording", uploading: "Uploading...", error: "Retry upload" }[rec.state] || "Record tab";
  $("discard").hidden = rec.state !== "error";
  if (rec.state === "error") say(rec.error);
  else if (rec.state === "done") {
    say(rec.job ? `Job ${rec.job.id}` : `Uploaded ${rec.media.id}`);
    chrome.storage.session.set({ rec: { state: "idle" } }); // shown once
  }
}
chrome.storage.onChanged.addListener((ch, area) => {
  if (area === "session" && ch.rec) {
    rec = ch.rec.newValue || { state: "idle" };
    renderRec();
  }
});
renderRec();

$("discard").onclick = () => chrome.runtime.sendMessage({ target: "background", type: "rec-discard" });

$("record").onclick = async () => {
  $("record").disabled = true;
  try {
    let r;
    if (rec.state === "recording" || rec.state === "error") {
      await saveOut();
      r = await chrome.runtime.sendMessage({
        target: "background", type: "rec-stop", cfg,
        outputDir: $("out").value, presetId: $("preset").value,
      });
    } else {
      const streamId = await chrome.tabCapture.getMediaStreamId({ targetTabId: tab.id });
      r = await chrome.runtime.sendMessage({ target: "background", type: "rec-start", streamId });
    }
    if (r?.error) throw new Error(r.error);
  } catch (e) { say(String(e.message)); }
  renderRec();
};

$("ui").onclick = () => chrome.tabs.create({ url: "http://localhost:3000" });
