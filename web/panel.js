"use strict";
/* Live Coach floating panel — popup fallback page.
   The one prompt panel: goal + Ask live here. Stateless remote control:
   sends actions to the main page (the single source of truth) via
   postMessage and renders the snapshots it sends back, including the
   live shared screen as throttled frame snapshots (~2fps from the main
   page, same device) with the gold highlight overlay. Snapshots arrive
   already masked by the main page (coach UI painted over) so an
   entire-screen share can't mirror-loop. Holds no API key
   and makes no network calls of its own. */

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
fp.stop.addEventListener("click", () => send("stop"));
fp.speak.addEventListener("change", () => send("speak", { speak: fp.speak.checked }));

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
  fp.share.disabled = !!s.sharing;
  fp.pause.disabled = !s.sharing;
  fp.pause.textContent = s.paused ? "Resume" : "Pause";
  fp.stop.disabled = !s.sharing;
  if (document.activeElement !== fp.speak) fp.speak.checked = !!s.speak;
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
