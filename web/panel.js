"use strict";
/* Live Coach floating panel — popup fallback page.
   The one prompt panel: goal + Ask live here. Stateless remote control:
   sends actions to the main page (the single source of truth) via
   postMessage and renders the snapshots it sends back, including the
   live shared screen as throttled frame snapshots (~2fps from the main
   page, same device) with the gold highlight overlay. Snapshots arrive
   already masked by the main page (coach UI painted over) so an
   entire-screen share can't mirror-loop. Holds no API key
   and makes no network calls of its own.
   v7: Talk delegates to the MAIN page (recognition + mic permission
   live there, never in this popup/PiP); interim/final transcript,
   listening state and exact errors stream back in snapshots.
   I'm-stuck + Recap buttons, error/off-track chips from the snapshot.
   The browser's speech service may process audio; only transcript
   text crosses windows. */

const root = document.getElementById("floatPanel");
const fp = {};
root.querySelectorAll("[data-fp]").forEach((el) => { fp[el.dataset.fp] = el; });

function send(action, payload) {
  if (window.opener && !window.opener.closed) {
    window.opener.postMessage(
      Object.assign({ type: "livecoach-action", action }, payload || {}),
      window.location.origin
    );
  } else {
    fp.note.textContent = "This panel lost its main page. Open Live Coach again and press “Open floating coach” there.";
  }
}

const on = (el, ev, fn) => { if (el) el.addEventListener(ev, fn); };
on(fp.goalForm, "submit", (e) => {
  e.preventDefault();
  send("guide", { goal: fp.goal.value });
});
on(fp.askForm, "submit", (e) => {
  e.preventDefault();
  const q = fp.ask.value.trim();
  fp.ask.value = "";
  send("ask", { question: q });
});
on(fp.share, "click", () => {
  if (fp.note && fp.share.textContent !== "Stop share")
    fp.note.textContent = "Opening the share picker from the main Live Coach tab… if nothing appears, click Share screen there.";
  send("share");
});
on(fp.pause, "click", () => send("pause"));
on(fp.next, "click", () => send("next"));
on(fp.stopGuide, "click", () => send("stop-guide"));
/* Watcher ticks from this (visible) popup keep guidance alive while
   the main tab is hidden behind the user's app. */
setInterval(() => send("tick"), 500);
on(fp.speak, "change", () => send("speak", { speak: fp.speak.checked }));
on(fp.stuck, "click", () => send("stuck"));
on(fp.recap, "click", () => send("recap"));

/* Voice-in (popup): Talk is delegated to the main page — recognition
   and the mic permission prompt belong to the opener, which streams
   listening state, interim/final transcript and exact errors back in
   snapshots (render() below). Running recognition in this popup was
   unreliable and could fail silently. */
on(fp.mic, "click", () => {
  // Immediate feedback; the next snapshot confirms starting/listening
  // or carries the exact error. Never a silent dead button.
  if (fp.voiceTranscript && !fp.mic.classList.contains("listening"))
    fp.voiceTranscript.textContent = "Starting microphone on the Live Coach tab…";
  send("talk");
});

/*PURE-BEGIN*/
function highlightPercent(h) {
  if (!h) return null;
  return { left: (h.x / 10) + "%", top: (h.y / 10) + "%",
           width: (h.w / 10) + "%", height: (h.h / 10) + "%",
           flip: h.y < 90, label: h.label || "Click here" };
}
function previewState(s, hasFrame) {
  // Empty state until sharing; frame image once snapshots arrive.
  if (!s || s.previewEmpty || !s.sharing) return { empty: true, frame: false };
  return { empty: false, frame: !!hasFrame };
}
/*PURE-END*/
let hasFrame = false;
function applyHighlight(h) {
  if (!fp.highlight) return;
  // Oversized (>70% of frame) or missing: no box, chip carries the label.
  if (!h || h.oversized || h.w > 700 || h.h > 700) { fp.highlight.hidden = true; return; }
  const pct = highlightPercent(h);
  fp.highlight.hidden = false;
  fp.highlight.style.left = pct.left; fp.highlight.style.top = pct.top;
  fp.highlight.style.width = pct.width; fp.highlight.style.height = pct.height;
  fp.highlight.classList.toggle("flip", pct.flip);
  if (fp.highlightLabel) {
    fp.highlightLabel.textContent = pct.label;
    fp.highlightLabel.style.display = h.label ? "" : "none";
  }
}
function renderPreview(s) {
  const st = previewState(s, hasFrame);
  if (fp.previewEmpty) fp.previewEmpty.hidden = !st.empty;
  if (fp.frame) fp.frame.hidden = !st.frame;
  if (fp.video) fp.video.hidden = true; // popup gets snapshots, not a stream
  if (fp.canvas) fp.canvas.hidden = true; // canvas preview is PiP-only
  if (st.empty) {
    hasFrame = false;
    if (fp.frame) fp.frame.removeAttribute("src");
    applyHighlight(null);
  } else if (s) {
    applyHighlight(s.highlight || null);
  }
}
function renderFrame(d) {
  if (!d || typeof d.frame !== "string" || !d.frame.startsWith("data:image/")) return;
  hasFrame = true;
  if (fp.frame) {
    fp.frame.src = d.frame;
    fp.frame.hidden = false;
  }
  if (fp.previewEmpty) fp.previewEmpty.hidden = true;
  if (fp.previewWrap && d.width > 0 && d.height > 0)
    fp.previewWrap.style.aspectRatio = d.width + " / " + d.height;
  applyHighlight(d.highlight || null);
}

function render(s) {
  if (!s || typeof s !== "object") return;
  fp.pill.className = "status-pill fp-pill " + (s.statusMode || "idle");
  fp.status.textContent = s.statusText || "";
  fp.brain.textContent = s.brainLabel || "";
  fp.step.hidden = !s.showStep;
  fp.step.textContent = "Step " + (s.step || 0);
  fp.target.hidden = !s.targetLabel;
  fp.target.textContent = s.targetLabel ? "🎯 Click: " + s.targetLabel : "";
  fp.thinking.hidden = !s.busy;
  if (s.reply) fp.reply.textContent = s.reply;
  fp.guideStatus.textContent = s.guideStatus || "";
  if (document.activeElement !== fp.goal && typeof s.goal === "string") fp.goal.value = s.goal;
  fp.guide.textContent = s.guiding ? "Stop guiding" : "Start guiding";
  fp.share.disabled = false;
  fp.share.textContent = s.sharing ? "Stop share" : "Share screen";
  fp.pause.disabled = !s.sharing;
  fp.pause.textContent = s.paused ? "Resume" : "Pause";
  if (fp.next) { fp.next.disabled = !!s.nextDisabled; fp.next.textContent = s.nextLabel || "I did it — Next →"; }
  if (fp.stopGuide) fp.stopGuide.disabled = !!s.stopGuideDisabled;
  if (fp.watchDot) fp.watchDot.className = "watch-dot " + (s.watcherState || "idle") + (s.watchPulse ? " pulse" : "");
  if (fp.watchText) fp.watchText.textContent = s.watcherText || "";
  if (document.activeElement !== fp.speak) fp.speak.checked = !!s.speak;
  if (fp.errorChip) { fp.errorChip.hidden = !s.errorChip; fp.errorChip.textContent = s.errorChip || ""; }
  if (fp.offTrackChip) { fp.offTrackChip.hidden = !s.offTrackChip; fp.offTrackChip.textContent = s.offTrackChip || ""; }
  if (fp.alertChips) fp.alertChips.hidden = !(s.errorChip || s.offTrackChip);
  if (fp.stuck) fp.stuck.disabled = !!s.busy;
  if (fp.recap) fp.recap.textContent = "Recap" + (s.recapCount ? " (" + s.recapCount + ")" : "");
  if (fp.mic) {
    fp.mic.classList.toggle("listening", !!s.voiceListening);
    fp.mic.setAttribute("aria-pressed", s.voiceListening ? "true" : "false");
    fp.mic.textContent = s.voiceLabel ||
      (s.voiceListening ? "● Listening… tap to stop" : "🎙 Talk");
  }
  if (fp.voiceTranscript && typeof s.voiceText === "string")
    fp.voiceTranscript.textContent = s.voiceText;
  if (fp.goal && s.voiceListening && s.voiceTranscript)
    fp.goal.value = s.voiceTranscript; // live transcript in the goal box
  if (fp.note && s.shareText) fp.note.textContent = s.shareText;
  if (fp.voiceNote && s.voiceSupported === false)
    fp.voiceNote.textContent = "Voice input isn't supported in this browser — Chrome/Edge support it. Typing still works, and the browser's speech service may process audio when voice is used; audio is never sent to Gemini.";
  renderPreview(s);
}

window.addEventListener("message", (e) => {
  if (e.origin !== window.location.origin) return;
  const d = e.data || {};
  if (d.type === "livecoach-state") render(d.snapshot);
  else if (d.type === "livecoach-frame") renderFrame(d);
});

if (!window.opener || window.opener.closed) {
  fp.note.textContent = "Open this panel from the Live Coach page (press “Open floating coach”) so it can control your session.";
} else {
  send("hello");
}
window.addEventListener("beforeunload", () => send("panel-closed"));
