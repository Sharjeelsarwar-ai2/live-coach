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
   v5: mic button runs Web Speech recognition in THIS popup (interim
   transcript shown here; final transcript sent to the main page, which
   routes it to the same goal/Ask state), I'm-stuck + Recap buttons,
   error/off-track chips from the snapshot. The browser's speech
   service may process audio; only transcript text crosses windows. */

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

fp.goalForm.addEventListener("submit", (e) => {
  e.preventDefault();
  send("guide", { goal: fp.goal.value });
});
fp.askForm.addEventListener("submit", (e) => {
  e.preventDefault();
  const q = fp.ask.value.trim();
  fp.ask.value = "";
  send("ask", { question: q });
});
fp.share.addEventListener("click", () => send("share"));
fp.pause.addEventListener("click", () => send("pause"));
if (fp.next) fp.next.addEventListener("click", () => send("next"));
if (fp.stopGuide) fp.stopGuide.addEventListener("click", () => send("stop-guide"));
/* Watcher ticks from this (visible) popup keep guidance alive while
   the main tab is hidden behind the user's app. */
setInterval(() => send("tick"), 500);
fp.speak.addEventListener("change", () => send("speak", { speak: fp.speak.checked }));
if (fp.stuck) fp.stuck.addEventListener("click", () => send("stuck"));
if (fp.recap) fp.recap.addEventListener("click", () => send("recap"));

/* Voice-in (popup): recognition runs here so the mic prompt belongs to
   the window the user tapped; the final transcript goes to the main
   page. Graceful message where SpeechRecognition is unavailable. */
let panelRecognition = null, panelListening = false;
function setPanelMic(listening) {
  panelListening = listening;
  if (!fp.mic) return;
  fp.mic.classList.toggle("listening", listening);
  fp.mic.setAttribute("aria-pressed", listening ? "true" : "false");
  fp.mic.textContent = listening ? "● Listening… tap to stop" : "🎙 Talk";
}
function panelVoiceUnsupported() {
  const msg = "Voice input isn't supported in this browser — Chrome/Edge support it. Typing still works.";
  if (fp.voiceTranscript) fp.voiceTranscript.textContent = msg;
}
if (fp.mic) fp.mic.addEventListener("click", () => {
  if (panelListening && panelRecognition) { try { panelRecognition.stop(); } catch (_) {} return; }
  const Ctor = window.SpeechRecognition || window.webkitSpeechRecognition || null;
  if (!Ctor) { panelVoiceUnsupported(); return; }
  panelRecognition = new Ctor();
  panelRecognition.lang = navigator.language || "en-US";
  panelRecognition.interimResults = true;
  panelRecognition.continuous = false;
  panelRecognition.maxAlternatives = 1;
  let finalText = "";
  panelRecognition.onresult = (e) => {
    let interim = "";
    for (let i = e.resultIndex; i < e.results.length; i++) {
      const t = e.results[i][0].transcript;
      if (e.results[i].isFinal) finalText += t; else interim += t;
    }
    if (fp.voiceTranscript)
      fp.voiceTranscript.textContent = "Listening: “" + (finalText + interim).trim() + "”";
  };
  panelRecognition.onerror = (e) => {
    if (fp.voiceTranscript) fp.voiceTranscript.textContent =
      e.error === "not-allowed" || e.error === "service-not-allowed"
        ? "Microphone blocked — allow mic access for this site, then tap Talk again."
        : e.error === "no-speech"
          ? "I didn't hear anything — tap Talk and say your goal."
          : "Voice recognition hiccup (" + (e.error || "unknown") + ") — tap Talk to try again, or type instead.";
  };
  panelRecognition.onend = () => {
    setPanelMic(false);
    const text = finalText.trim();
    if (text) {
      if (fp.voiceTranscript) fp.voiceTranscript.textContent = "Heard: “" + text + "”";
      send("voice", { transcript: text });
    }
  };
  try {
    panelRecognition.start();
    setPanelMic(true);
    if (fp.voiceTranscript) fp.voiceTranscript.textContent = "Listening… say “walk me through …” or ask a question.";
  } catch (_) { setPanelMic(false); panelVoiceUnsupported(); }
});
if (!(window.SpeechRecognition || window.webkitSpeechRecognition) && fp.voiceNote)
  fp.voiceNote.textContent = "Voice input isn't supported in this browser — Chrome/Edge support it. Typing still works, and the browser's speech service may process audio when voice is used; audio is never sent to Gemini.";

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
