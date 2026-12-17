function flash(text, title, clear = true) {
  chrome.action.setBadgeText({ text });
  chrome.action.setTitle({ title });
  if (clear) setTimeout(() => chrome.action.setBadgeText({ text: "" }), 5000);
}

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.create({ id: "send-video", title: "Send video to Vanta", contexts: ["video"] });
});

chrome.contextMenus.onClicked.addListener(async (info) => {
  if (info.menuItemId !== "send-video") return;
  const src = info.srcUrl || "";
  if (!/^https?:/i.test(src)) {
    flash("!", "Use Record tab for this video");
    return;
  }
  const q = new URLSearchParams({ src, page: info.pageUrl || "" });
  chrome.windows.create({ url: `ask.html?${q}`, type: "popup", width: 420, height: 220 });
});

async function closeDoc() {
  if (await chrome.offscreen.hasDocument()) await chrome.offscreen.closeDocument();
}

async function setRec(rec) {
  await chrome.storage.session.set({ rec });
}

// Popup -> background -> offscreen. Offscreen reports back with rec-result; state lives in
// storage.session so neither the popup nor a long-lived promise has to stay alive.
chrome.runtime.onMessage.addListener((msg, _sender, reply) => {
  if (msg.target !== "background") return;
  (async () => {
    if (msg.type === "rec-start") {
      if (!(await chrome.offscreen.hasDocument())) {
        await chrome.offscreen.createDocument({
          url: "offscreen.html",
          reasons: ["USER_MEDIA"],
          justification: "Record the tab with MediaRecorder",
        });
      }
      let r;
      try {
        r = await chrome.runtime.sendMessage({ target: "offscreen", type: "start", streamId: msg.streamId });
      } catch (e) {
        r = { error: String(e.message) };
      }
      if (r?.error) {
        await closeDoc();
        await setRec({ state: "idle" });
        flash("ERR", r.error);
        return { error: r.error };
      }
      await setRec({ state: "recording" });
      flash("REC", "Recording tab", false);
      return {};
    }
    if (msg.type === "rec-stop") {
      try {
        if (!(await chrome.offscreen.hasDocument())) throw new Error("recording lost");
        await setRec({ state: "uploading" });
        flash("...", "Uploading recording", false);
        const r = await chrome.runtime.sendMessage({ ...msg, target: "offscreen" });
        if (r?.error) throw new Error(r.error);
        return r;
      } catch (e) {
        await setRec({ state: "error", error: String(e.message) });
        flash("ERR", String(e.message));
        return { error: String(e.message) };
      }
    }
    if (msg.type === "rec-discard") {
      await closeDoc();
      await setRec({ state: "idle" });
      return {};
    }
    if (msg.type === "rec-result") {
      const r = msg.result;
      if (r.error) {
        await setRec({ state: "error", error: r.error });
        flash("ERR", r.error);
      } else {
        await closeDoc();
        await setRec({ state: "done", media: r.media, job: r.job });
        flash("OK", "Recording uploaded");
      }
    }
  })().then(reply, (e) => reply({ error: String(e.message) }));
  return true;
});
