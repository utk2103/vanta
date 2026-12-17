import { DEFAULTS, getCfg } from "./api.js";

const keys = Object.keys(DEFAULTS);
const cfg = await getCfg();
for (const k of keys) document.getElementById(k).value = cfg[k];
document.getElementById("save").onclick = async () => {
  await chrome.storage.local.set(Object.fromEntries(keys.map((k) => [k, document.getElementById(k).value.trim()])));
  document.getElementById("saved").textContent = "Saved";
};
