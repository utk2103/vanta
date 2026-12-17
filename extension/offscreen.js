import { uploadRecording } from "./api.js";

let recorder;
let chunks = [];
let stream;
let audioCtx;
let uploaded = {}; // { media } once the upload succeeded, so a retry does not upload twice

const report = (result) => chrome.runtime.sendMessage({ target: "background", type: "rec-result", result });

async function finish(msg) {
  try {
    if (recorder?.state === "recording" || recorder?.state === "paused") {
      await new Promise((resolve) => {
        recorder.onstop = resolve;
        recorder.stop();
      });
    }
    stream?.getTracks().forEach((t) => t.stop());
    if (!chunks.length) throw new Error("No recording data");
    // Chunks are kept until success so a failed upload can be retried.
    const ctl = new AbortController();
    const timer = setTimeout(() => ctl.abort(), 10 * 60 * 1000);
    try {
      const blob = new Blob(chunks, { type: "video/webm" });
      report(await uploadRecording(msg.cfg, blob, msg.outputDir, msg.presetId, ctl.signal, uploaded));
    } finally {
      clearTimeout(timer);
    }
  } catch (e) {
    report({ error: e.name === "AbortError" ? "Upload timed out after 10 min" : String(e.message) });
  }
}

chrome.runtime.onMessage.addListener((msg, _sender, reply) => {
  if (msg.target !== "offscreen") return;
  if (msg.type === "start") {
    navigator.mediaDevices
      .getUserMedia({
        audio: { mandatory: { chromeMediaSource: "tab", chromeMediaSourceId: msg.streamId } },
        video: { mandatory: { chromeMediaSource: "tab", chromeMediaSourceId: msg.streamId } },
      })
      .then((s) => {
        stream = s;
        chunks = [];
        uploaded = {};
        // Tab capture mutes the tab; play it back so it stays audible.
        audioCtx = new AudioContext();
        audioCtx.createMediaStreamSource(s).connect(audioCtx.destination);
        recorder = new MediaRecorder(s, { mimeType: "video/webm;codecs=vp9,opus" });
        recorder.ondataavailable = (e) => chunks.push(e.data);
        recorder.onerror = (e) => report({ error: String(e.error?.message || "Recorder error") });
        recorder.start(1000);
        reply({});
      })
      .catch((e) => reply({ error: String(e.message) }));
  } else if (msg.type === "rec-stop") {
    reply({}); // ack now; result arrives via rec-result
    finish(msg);
  }
  return true;
});
