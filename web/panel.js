"use strict";
/* Live Coach floating panel — popup fallback page.
   Stateless remote control: sends actions to the main page (the single
   source of truth) via postMessage and renders the snapshots it sends
   back. Holds no API key and makes no network calls of its own. */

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
}

window.addEventListener("message", (e) => {
  if (e.origin !== window.location.origin) return;
  const d = e.data || {};
  if (d.type === "livecoach-state") render(d.snapshot);
});

if (!window.opener || window.opener.closed) {
  fp.note.textContent = "Open this panel from the Live Coach page (press “Open floating coach”) so it can control your session.";
} else {
  send("hello");
}
window.addEventListener("beforeunload", () => send("panel-closed"));
