import { call, fillPresets, getCfg, outOrNull, presetOrNull } from "./api.js";

const $ = (id) => document.getElementById(id);
const src = new URLSearchParams(location.search).get("src");
$("src").textContent = src;
$("out").value = (await chrome.storage.local.get("lastOutputDir")).lastOutputDir || "";
const cfg = await getCfg();
try {
  await fillPresets(cfg, $("preset"));
} catch (e) {
  $("msg").textContent = String(e.message);
}

$("cancel").onclick = () => window.close();
$("send").onclick = async () => {
  $("send").disabled = true;
  try {
    await chrome.storage.local.set({ lastOutputDir: $("out").value.trim() });
    await call(cfg, "/api/v1/media/fetch", {
      json: { url: src, output_dir: outOrNull($("out").value), preset_id: presetOrNull($("preset").value) },
    });
    $("msg").textContent = "Sent";
    setTimeout(() => window.close(), 1000);
  } catch (e) {
    $("msg").textContent = String(e.message);
    $("send").disabled = false;
  }
};
