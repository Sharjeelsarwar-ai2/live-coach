"use strict";
/* Live Coach — web version.
   Brain: Gemini vision through the visitor's OWN free AI Studio key
   (localStorage only, sent only to Google). No Live Coach server.
   Auto-guidance: significant-change detection on a downscaled thumbnail
   + ~1s settle debounce + 4s cooldown + max-steps quota guard.
   A browser cannot see clicks outside this page or draw on the real
   desktop — change detection + preview highlight is the honest web route.
   Floating panel: Document Picture-in-Picture always-on-top mini coach
   (Chrome/Edge) so the user can prompt/read steps over any app, with a
   panel.html popup + postMessage fallback. The floating panel is THE one
   prompt panel (goal + Ask live there; the main page only grows a backup
   prompt box if the panel cannot open) and it shows the live shared
   screen with the gold highlight: PiP shares the MediaStream directly,
   the popup gets throttled ~2fps frame snapshots. This page stays the
   single source of truth; the panel is a stateless remote control.
   Anti-mirror (v4): previews are canvas-rendered, not raw <video>. In an
   entire-screen share the capture contains the coach's own previews,
   which would recurse forever (preview inside preview). So the coach
   paints an opaque labelled mask over its own UI regions — in both
   previews, in change-detection thumbnails, and in frames sent to
   Gemini. Sharing a single Window avoids the loop entirely and is
   preferred in the picker hints. */

const $ = (id) => document.getElementById(id);
const els = {
  video: $("preview"), canvas: $("previewCanvas"), previewWrap: $("previewWrap"),
  empty: $("previewEmpty"), highlight: $("highlight"),
  highlightLabel: $("highlightLabel"), thinking: $("thinking"),
  statusPill: $("statusPill"), statusText: $("statusText"),
  brainLabel: $("brainLabel"), demoBanner: $("demoBanner"),
  shareBtn: $("shareBtn"), pauseBtn: $("pauseBtn"), stopBtn: $("stopBtn"),
  speakToggle: $("speakToggle"), goal: null, guideBtn: null, // backup prompt only, built on panel-open failure
  guideStatus: $("guideStatus"), stepBadge: $("stepBadge"), stepDots: $("stepDots"),
  coachReply: $("coachReply"), askForm: null, askInput: null,
  keyInput: $("keyInput"), modelInput: $("modelInput"), maxStepsInput: $("maxStepsInput"),
  settingsStatus: $("settingsStatus"), activityLog: $("activityLog"),
  previewCaption: $("previewCaption"), floatBtn: $("floatBtn"),
  fallbackPrompt: null, fallbackSlot: $("fallbackSlot"), fallbackTemplate: $("fallbackTemplate"),
  panelTemplate: $("panelTemplate"),
};

const LS = { key: "livecoach.geminiKey", model: "livecoach.model",
             speak: "livecoach.speak", maxSteps: "livecoach.maxSteps" };
const DEFAULT_MODEL = "gemini-3.5-flash-lite";
const API_BASE = "https://generativelanguage.googleapis.com/v1beta/models";
const COOLDOWN_MS = 4000, SETTLE_MS = 1000, POLL_MS = 400;
const CHANGE_THRESHOLD = 6;      // mean abs diff (0-255) vs last sent frame
const MOVING_THRESHOLD = 2.5;    // frame-to-frame diff = screen still moving

const state = {
  stream: null, sharing: false, paused: false, guiding: false, busy: false,
  step: 0, history: [], lastReply: "", goal: "",
  lastCallAt: 0, lastSentThumb: null, prevThumb: null,
  lastMoveAt: 0, pendingChange: false, pollTimer: null,
  demoAskCount: 0, manualSuspendUntil: 0,
  statusMode: "idle", statusText: "Not sharing", targetLabel: "", highlight: null,
  displaySurface: "", // 'monitor' | 'window' | 'browser' | 'unknown' once sharing
};

const settings = {
  get key() { return (localStorage.getItem(LS.key) || "").trim(); },
  get model() { return (localStorage.getItem(LS.model) || DEFAULT_MODEL).trim() || DEFAULT_MODEL; },
  get maxSteps() {
    const n = parseInt(localStorage.getItem(LS.maxSteps) || "30", 10);
    return Number.isFinite(n) ? Math.min(200, Math.max(1, n)) : 30;
  },
};

/* ---------------- UI helpers ---------------- */
function log(msg) { els.activityLog.textContent = msg; }
function setStatus(mode, text) {
  state.statusMode = mode; state.statusText = text;
  els.statusPill.className = "status-pill " + mode;
  els.statusText.textContent = text;
}
function refreshChrome() {
  const hasKey = !!settings.key;
  els.brainLabel.textContent = hasKey ? "Real brain: Gemini (" + settings.model + ")" : "Demo mode";
  els.brainLabel.classList.toggle("real", hasKey);
  els.demoBanner.hidden = hasKey;
  els.shareBtn.disabled = state.sharing;
  els.pauseBtn.disabled = !state.sharing;
  els.pauseBtn.textContent = state.paused ? "Resume" : "Pause";
  els.stopBtn.disabled = !state.sharing;
  if (els.guideBtn) els.guideBtn.textContent = state.guiding ? "Stop guiding" : "Start guiding";
  els.stepBadge.hidden = state.step === 0 && !state.guiding;
  els.stepBadge.textContent = "Step " + state.step;
  renderDots();
  if (state.guiding) setStatus("guiding", state.busy ? "Guiding — looking…" : "Guiding you");
  else if (state.paused) setStatus("paused", "Paused");
  else if (state.sharing) setStatus("sharing", "Sharing");
  else setStatus("idle", "Not sharing");
  syncPanel();
}
function renderDots() {
  const total = Math.min(settings.maxSteps, Math.max(state.step, state.guiding ? 5 : 0));
  els.stepDots.innerHTML = "";
  for (let i = 1; i <= total; i++) {
    const d = document.createElement("i");
    if (i < state.step) d.className = "done";
    else if (i === state.step) d.className = "now";
    els.stepDots.appendChild(d);
  }
}
function say(text, { speak = true } = {}) {
  els.coachReply.textContent = text;
  syncPanel();
  if (speak && els.speakToggle.checked && "speechSynthesis" in window) {
    speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text.replace(/^\[Demo\]\s*/, ""));
    u.rate = 1.0;
    speechSynthesis.speak(u);
  }
}
function showHighlight(h) {
  // Oversized boxes (>70% of the frame) are model nonsense — the giant
  // box in Sharjeel's mirror screenshot. No box; the target chip still
  // names the button.
  if (h && h.oversized) {
    state.highlight = null;
    state.targetLabel = h.label || "";
    els.highlight.hidden = true;
    syncPanel(); sendFrameToPopup();
    return;
  }
  state.highlight = h || null;
  state.targetLabel = h && h.label ? h.label : "";
  if (!h) { els.highlight.hidden = true; syncPanel(); sendFrameToPopup(); return; }
  const pct = highlightPercent(h);
  els.highlight.hidden = false;
  els.highlight.style.left = pct.left;
  els.highlight.style.top = pct.top;
  els.highlight.style.width = pct.width;
  els.highlight.style.height = pct.height;
  els.highlight.classList.toggle("flip", h.y < 90);
  els.highlightLabel.textContent = h.label || "Click here";
  els.highlightLabel.style.display = h.label ? "" : "none";
  syncPanel();
  sendFrameToPopup(); // popup overlay moves with the highlight immediately
}
function setBusy(b) { state.busy = b; els.thinking.hidden = !b; refreshChrome(); }

/* ---------------- frame capture + change detection ----------------
   Every frame the coach looks at or shows goes through drawMaskedFrame:
   the raw stream frame with the coach's own UI regions painted over.
   That one path feeds the main preview canvas, the PiP preview canvas,
   change-detection thumbnails, popup snapshots and Gemini frames, so
   the mirror loop is broken everywhere at once. */
function windowEnv(win) {
  return { screenX: win.screenX || 0, screenY: win.screenY || 0,
           outerW: win.outerWidth || 0, outerH: win.outerHeight || 0,
           innerW: win.innerWidth || 0, innerH: win.innerHeight || 0,
           screenW: (win.screen && win.screen.width) || 0,
           screenH: (win.screen && win.screen.height) || 0 };
}
function maskingActive() {
  if (!state.sharing || !els.video.videoWidth) return false;
  if (state.displaySurface === "monitor") return true;
  if (state.displaySurface === "window" || state.displaySurface === "browser") return false;
  // Browser didn't report the surface: guess from stream vs screen size.
  return isLikelyEntireScreen(els.video.videoWidth, els.video.videoHeight,
                              window.screen.width, window.screen.height,
                              window.devicePixelRatio || 1);
}
function currentMaskRects(streamW, streamH) {
  if (!maskingActive()) return [];
  const items = [];
  // Main preview: mask only while this page is focused (user looking at
  // it). When they've switched to their app, this window is covered and
  // masking its old position would hide real app content.
  if (document.hasFocus() && els.previewWrap) {
    const r = els.previewWrap.getBoundingClientRect();
    items.push({ kind: "viewport", label: "Live Coach panel hidden here",
                 rect: { x: r.left, y: r.top, w: r.width, h: r.height },
                 win: windowEnv(window), pad: 14 });
  }
  // Floating PiP panel: always-on-top, so always visible in the capture.
  // Mask the whole panel window when its position is plausible.
  if (pipWin && !pipWin.closed) {
    const env = windowEnv(pipWin);
    if (env.outerW > 0 && (env.screenX !== 0 || env.screenY !== 0)) {
      items.push({ kind: "screen", label: "Live Coach panel hidden here",
                   rect: { x: env.screenX, y: env.screenY, w: env.outerW, h: env.outerH },
                   win: env, pad: 10 });
    } else if (pipRefs && pipRefs.previewWrap) {
      const r = pipRefs.previewWrap.getBoundingClientRect();
      items.push({ kind: "viewport", label: "Live Coach panel hidden here",
                   rect: { x: r.left, y: r.top, w: r.width, h: r.height },
                   win: env, pad: 24 });
    }
  }
  // Popup fallback: not always-on-top; mask its whole window while focused.
  if (popupWin && !popupWin.closed) {
    let focused = false;
    try { focused = popupWin.document.hasFocus(); } catch (_) { focused = false; }
    if (focused) {
      const env = windowEnv(popupWin);
      items.push({ kind: "screen", label: "Live Coach panel hidden here",
                   rect: { x: env.screenX, y: env.screenY, w: env.outerW, h: env.outerH },
                   win: env, pad: 10 });
    }
  }
  return computeMaskRects(items, streamW, streamH,
                          window.screen.width, window.screen.height);
}
function drawMaskedFrame(ctx, destW, destH, sourceVideo) {
  const v = sourceVideo || els.video;
  ctx.fillStyle = "#020b07";
  ctx.fillRect(0, 0, destW, destH);
  if (!v || !v.videoWidth || !v.videoHeight) return false;
  const box = containRect(v.videoWidth, v.videoHeight, destW, destH);
  ctx.drawImage(v, box.x, box.y, box.w, box.h);
  const masks = currentMaskRects(v.videoWidth, v.videoHeight);
  if (masks.length) {
    const sx = box.w / v.videoWidth, sy = box.h / v.videoHeight;
    paintMasks(ctx, masks.map((m) => ({
      x: box.x + m.x * sx, y: box.y + m.y * sy,
      w: m.w * sx, h: m.h * sy, label: m.label,
    })));
  }
  return true;
}
const thumbCanvas = document.createElement("canvas");
thumbCanvas.width = 48; thumbCanvas.height = 27;
function grabThumb() {
  if (!els.video.videoWidth) return null;
  const ctx = thumbCanvas.getContext("2d", { willReadFrequently: true });
  drawMaskedFrame(ctx, 48, 27);
  const data = ctx.getImageData(0, 0, 48, 27).data;
  const gray = new Float32Array(48 * 27);
  for (let i = 0; i < gray.length; i++) {
    gray[i] = 0.299 * data[i * 4] + 0.587 * data[i * 4 + 1] + 0.114 * data[i * 4 + 2];
  }
  return gray;
}
function meanDiff(a, b) {
  if (!a || !b || a.length !== b.length) return Infinity;
  let sum = 0;
  for (let i = 0; i < a.length; i++) sum += Math.abs(a[i] - b[i]);
  return sum / a.length;
}
function captureFrameBase64() {
  const v = els.video;
  if (!v.videoWidth) return null;
  const scale = Math.min(1, 1280 / v.videoWidth);
  const c = document.createElement("canvas");
  c.width = Math.round(v.videoWidth * scale);
  c.height = Math.round(v.videoHeight * scale);
  drawMaskedFrame(c.getContext("2d"), c.width, c.height);
  const url = c.toDataURL("image/jpeg", 0.72);
  return url.slice(url.indexOf(",") + 1);
}

/* Canvas preview loops (~15fps). Main loop uses this page's rAF (pauses
   naturally when the tab is hidden); PiP loop uses the PiP window's own
   rAF so the floating preview stays live over other apps. */
let mainRafId = null, pipRafId = null, lastMainDraw = 0, lastPipDraw = 0;
function fitCanvas(canvas, wrap) {
  const w = Math.max(2, Math.min(1280, Math.round(wrap.clientWidth * (window.devicePixelRatio || 1))));
  const h = Math.max(2, Math.round(w * wrap.clientHeight / Math.max(1, wrap.clientWidth)));
  if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
}
function drawMainPreview(ts) {
  mainRafId = requestAnimationFrame(drawMainPreview);
  if (!state.sharing || state.paused || !els.canvas || !els.previewWrap) return;
  if (ts - lastMainDraw < 66) return;
  lastMainDraw = ts;
  fitCanvas(els.canvas, els.previewWrap);
  drawMaskedFrame(els.canvas.getContext("2d"), els.canvas.width, els.canvas.height);
}
function startMainPreviewLoop() {
  if (mainRafId === null) mainRafId = requestAnimationFrame(drawMainPreview);
}
function stopMainPreviewLoop() {
  if (mainRafId !== null) cancelAnimationFrame(mainRafId);
  mainRafId = null;
  if (els.canvas) {
    const ctx = els.canvas.getContext("2d");
    ctx.fillStyle = "#020b07";
    ctx.fillRect(0, 0, els.canvas.width, els.canvas.height);
  }
}
function drawPipPreview(ts) {
  if (!pipWin || pipWin.closed || !pipRefs || !pipRefs.canvas) { pipRafId = null; return; }
  pipRafId = pipWin.requestAnimationFrame(drawPipPreview);
  if (!state.sharing || state.paused) return;
  if (ts - lastPipDraw < 66) return;
  lastPipDraw = ts;
  fitCanvas(pipRefs.canvas, pipRefs.previewWrap);
  drawMaskedFrame(pipRefs.canvas.getContext("2d"),
                  pipRefs.canvas.width, pipRefs.canvas.height,
                  pipRefs.video && pipRefs.video.videoWidth ? pipRefs.video : els.video);
}
function startPipPreviewLoop() {
  if (pipWin && !pipWin.closed && pipRafId === null)
    pipRafId = pipWin.requestAnimationFrame(drawPipPreview);
}

/* ---------------- Gemini brain ---------------- */
const SYSTEM_PROMPT =
`You are Mica, a friendly live screen coach. You see one screenshot of the user's shared screen and their question. Guide them step by step, like a friend sitting beside them pointing at the screen.

Rules:
- ONE step at a time. Tell them the single next thing to click or do, then stop.
- Refer to exact UI labels and positions you can actually see in the frame. Never invent a button, menu or text that is not visible.
- If you cannot see what they mean, or the screen is unclear, say so plainly and ask them to open the right page. Never guess.
- Short replies: 1-3 sentences, warm and direct, plain English.
- If the task looks finished, say so and set done=true.
- The frame may contain a small "Live Coach" floating panel window (the coach's own panel), or a dark masked box labelled "Live Coach panel hidden here" where the coach's own panel was painted over to stop mirror loops in an entire-screen share. Ignore both completely: never describe them, never tell the user to click anything inside them, and never highlight inside the masked box. If what they need is probably under the mask, say so and suggest sharing a single Window instead. Guide only the app underneath.
- Highlight: when your step points at one visible element, give its bounding box in normalized 0-1000 coordinates relative to the whole frame (x,y = top-left, w,h = size) and a short label. Otherwise highlight=null. Never highlight something you are not sure is there. A highlight is ONE button/control — never a box covering most of the screen.

Reply with ONLY a JSON object, no markdown fences:
{"reply": "<what to say>", "highlight": {"x":0,"y":0,"w":0,"h":0,"label":"<short>"} or null, "done": false}`;

const AUTO_SYSTEM_PROMPT =
`You are Mica, a friendly live screen coach, in AUTO-GUIDANCE mode. The user gave you ONE goal and then just clicks; you watch their shared screen and tell them the single next step each time the screen changes. They do not type prompts between steps.

You are given: the goal, the steps you already gave (numbered), what triggered this look, and one screenshot of their screen right now.

Decide, in this order:
1. If the goal is visibly complete on this screen: done=true, reply = a short warm confirmation.
2. If the screen is unchanged from what your last step expected, is still loading, shows something irrelevant to the goal, or they have not acted yet: wait=true and reply="" — stay silent, do not nag, do not repeat yourself.
3. Otherwise give the SINGLE next step: reply = 1-2 short sentences naming the exact visible UI label to click/do. Never invent a button that is not visible. Never repeat your previous instruction word for word.
- If they clicked the wrong thing, say what you see and how to get back, no blame.
- The frame may contain a small "Live Coach" floating panel window (your own panel), or a dark masked box labelled "Live Coach panel hidden here" where your own panel was painted over to stop mirror loops in an entire-screen share. Ignore both completely: never describe them, never instruct clicks inside them, never highlight inside the masked box. Their presence or text changing is NOT a screen change by the user — if only the panel/mask changed, wait=true. If the next step is probably under the mask, say so and suggest sharing a single Window instead.
- Highlight: bounding box (normalized 0-1000, x,y top-left, w,h size) + short label for the one element to click next, or null. On wait/done, highlight=null.

Reply with ONLY a JSON object, no markdown fences:
{"reply": "<next step or confirmation or empty>", "highlight": {"x":0,"y":0,"w":0,"h":0,"label":"<short>"} or null, "done": false, "wait": false}`;

function clampHighlight(h) { return sanitizeHighlight(h); }
function parseReply(text) {
  const raw = String(text || "").trim();
  let cand = raw.replace(/^```(?:json)?/i, "").replace(/```$/, "").trim();
  const s = cand.indexOf("{"), e = cand.lastIndexOf("}");
  if (s >= 0 && e > s) {
    try {
      const o = JSON.parse(cand.slice(s, e + 1));
      if (o && typeof o === "object") {
        const wait = !!o.wait, reply = String(o.reply || "").trim();
        if (reply || wait) return { reply, highlight: clampHighlight(o.highlight),
                                    done: !!o.done, wait };
      }
    } catch (_) { /* fall through to plain text */ }
  }
  return { reply: raw || "I could not read that screen. Ask me again.",
           highlight: null, done: false, wait: false };
}
function errorMessage(status, bodyText) {
  const body = String(bodyText || "").toLowerCase();
  if (status === 429 || body.includes("resource_exhausted") || body.includes("quota"))
    return "Gemini free quota is used up for now (rate limit). Wait a minute and try again; if it keeps happening, today's free limit for this model may be finished — try the flash-lite model in Settings.";
  if (status === 400 || status === 401 || status === 403)
    return "Gemini rejected the API key. Open Settings, check the key was pasted fully (no spaces), or create a new free key at aistudio.google.com/apikey and paste that.";
  if (status === 404)
    return "That Gemini model name was not found for your key. Open Settings and use gemini-3.5-flash-lite (free tier), then press Test key.";
  if (status >= 500)
    return "Google's Gemini service had a hiccup (server error). Try again in a few seconds.";
  if (status) return "Gemini returned an error (HTTP " + status + "). Try again; if it repeats, check Settings → Test key.";
  return "Could not reach Gemini — the internet connection may have cut. Check your connection and try again.";
}
async function geminiCall(systemPrompt, userText, frameB64) {
  const parts = [];
  if (frameB64) parts.push({ inline_data: { mime_type: "image/jpeg", data: frameB64 } });
  parts.push({ text: userText });
  let resp;
  try {
    resp = await fetch(API_BASE + "/" + encodeURIComponent(settings.model) + ":generateContent", {
      method: "POST",
      headers: { "Content-Type": "application/json", "x-goog-api-key": settings.key },
      body: JSON.stringify({
        systemInstruction: { parts: [{ text: systemPrompt }] },
        contents: [{ role: "user", parts }],
        generationConfig: { temperature: 0.2, maxOutputTokens: 500, responseMimeType: "application/json" },
      }),
    });
  } catch (_) {
    throw new Error(errorMessage(0));
  }
  if (!resp.ok) {
    let body = "";
    try { body = await resp.text(); } catch (_) {}
    throw new Error(errorMessage(resp.status, body));
  }
  const data = await resp.json().catch(() => ({}));
  const text = (((data.candidates || [])[0] || {}).content || {}).parts || [];
  return parseReply(text.map((p) => p.text || "").join(""));
}

/* ---------------- demo brain (no key) ---------------- */
const DEMO_STEPS = [
  { reply: "[Demo] Step 1: open the app or settings page for your goal, then click the main option you see. In real mode I'd be reading your actual screen here.",
    highlight: { x: 60, y: 300, w: 220, h: 90, label: "Start here" } },
  { reply: "[Demo] Step 2: now look for the highlighted control and click it. With a free Gemini key, this box lands on the real button on your screen.",
    highlight: { x: 620, y: 420, w: 240, h: 100, label: "Click this" } },
  { reply: "[Demo] Step 3: check the toggle at the top and turn it on. That's the demo flow — add your free key in Settings for real guidance on your screen.",
    highlight: { x: 700, y: 140, w: 200, h: 80, label: "Toggle" } },
];
function demoGuide() {
  const n = state.history.length;
  if (n >= DEMO_STEPS.length)
    return { reply: "[Demo] That was the last demo step — goal complete. Add a free Gemini key in Settings and I'll guide you on your real screen.",
             highlight: null, done: true, wait: false };
  const s = DEMO_STEPS[n];
  return { reply: s.reply, highlight: s.highlight, done: false, wait: false };
}
function demoAsk(question) {
  const s = DEMO_STEPS[Math.min(state.demoAskCount, DEMO_STEPS.length - 1)];
  state.demoAskCount++;
  return { reply: "[Demo] You asked: \"" + question + "\" — without a key I can't see your screen, so here's the demo flow. " + s.reply.replace(/^\[Demo\]\s*/, ""),
           highlight: s.highlight, done: false, wait: false };
}

/* ---------------- sharing ---------------- */
async function startSharing() {
  if (state.sharing) return true;
  if (!navigator.mediaDevices || !navigator.mediaDevices.getDisplayMedia) {
    say("This browser doesn't support screen sharing. Try Chrome, Edge or Firefox on a desktop.", { speak: false });
    return false;
  }
  try {
    // Prefer a single Window (no mirror loop possible), exclude this tab
    // from the picker, allow switching surface mid-share. Browsers that
    // reject unknown options fall back to the plain call.
    let stream;
    try {
      stream = await navigator.mediaDevices.getDisplayMedia({
        video: { displaySurface: "window", frameRate: { ideal: 15, max: 30 } },
        audio: false,
        selfBrowserSurface: "exclude",
        surfaceSwitching: "include",
        monitorTypeSurfaces: "include",
      });
    } catch (optErr) {
      if (optErr && (optErr.name === "NotAllowedError" || optErr.name === "AbortError")) throw optErr;
      stream = await navigator.mediaDevices.getDisplayMedia({
        video: { frameRate: { ideal: 15, max: 30 } }, audio: false,
      });
    }
    state.stream = stream;
    state.sharing = true;
    state.paused = false;
    els.video.srcObject = stream;
    els.empty.hidden = true;
    if (els.canvas) els.canvas.hidden = false;
    startMainPreviewLoop();
    const track = stream.getVideoTracks()[0];
    const settings0 = track && track.getSettings ? track.getSettings() : {};
    state.displaySurface = shareSurfaceKind(settings0.displaySurface);
    if (track) {
      track.addEventListener("ended", () => stopSharing("Sharing ended from the browser's own stop button."));
      const label = track.label || "your screen";
      els.previewCaption.textContent = "Mica can see: " + label + ". " + shareSurfaceNote(state.displaySurface);
    }
    log(state.displaySurface === "monitor"
      ? "Entire screen shared — coach panel is masked to stop mirror loops; sharing a Window is cleaner. Nothing is sent until you Ask or a change settles while guiding."
      : "Sharing started. Nothing is sent until you Ask or a change settles while guiding.");
    refreshChrome();
    maybeAutoOpenPanel();
    return true;
  } catch (err) {
    const denied = err && (err.name === "NotAllowedError" || err.name === "AbortError");
    say(denied
      ? "Sharing was cancelled or denied — that's fine, nothing was captured. Press Share screen when you're ready and pick a window."
      : "Could not start sharing (" + (err && err.name ? err.name : "unknown error") + "). Try again, or use Chrome/Edge on desktop.",
      { speak: false });
    log("Share not started.");
    refreshChrome();
    return false;
  }
}
function stopSharing(reason) {
  stopGuiding(false);
  if (state.stream) state.stream.getTracks().forEach((t) => t.stop());
  state.stream = null; state.sharing = false; state.paused = false;
  state.displaySurface = "";
  els.video.srcObject = null;
  stopMainPreviewLoop();
  els.empty.hidden = false;
  showHighlight(null);
  if ("speechSynthesis" in window) speechSynthesis.cancel();
  els.previewCaption.textContent = "Preview stays on this device. Only single settled frames are ever sent — never a video stream.";
  if (reason) log(reason);
  refreshChrome();
}
function togglePause() {
  if (!state.sharing) return;
  state.paused = !state.paused;
  if (state.paused) {
    els.video.pause();
    if ("speechSynthesis" in window) speechSynthesis.cancel();
    els.guideStatus.textContent = "Paused — Mica can't see your screen and guidance is frozen. Press Resume to continue.";
    log("Paused. No frames are captured or sent while paused.");
  } else {
    els.video.play().catch(() => {});
    state.prevThumb = null; state.pendingChange = false;
    els.guideStatus.textContent = state.guiding ? "Resumed — watching for screen changes…" : "Resumed.";
    log("Resumed.");
  }
  refreshChrome();
}

/* ---------------- guidance engine ---------------- */
async function runGuideLook(reason) {
  if (state.busy || !state.guiding || state.paused || !state.sharing) return;
  if (state.step >= settings.maxSteps) {
    stopGuiding(false);
    say("That's " + settings.maxSteps + " auto steps — the session cap that protects your free quota. Press Start guiding again if you want to keep going.");
    els.guideStatus.textContent = "Stopped at the max auto steps cap (" + settings.maxSteps + "). Change it in Settings if you like.";
    return;
  }
  setBusy(true);
  state.lastCallAt = Date.now();
  const thumb = grabThumb();
  let result;
  try {
    if (!settings.key) {
      await new Promise((r) => setTimeout(r, 700)); // let the demo feel like a look
      result = demoGuide();
    } else {
      const steps = state.history.map((t, i) => (i + 1) + ". " + t).join("\n");
      const text = "GOAL: " + state.goal +
        "\nSTEPS YOU ALREADY GAVE:\n" + (steps || "(none yet — this is step 1)") +
        "\nTRIGGER: " + reason +
        "\nHere is their screen now. Decide: done, wait, or the single next step.";
      result = await geminiCall(AUTO_SYSTEM_PROMPT, text, captureFrameBase64());
    }
  } catch (err) {
    setBusy(false);
    stopGuiding(false);
    say(err.message, { speak: false });
    els.guideStatus.textContent = "Auto-guidance stopped so it doesn't burn quota retrying. Fix the issue, then Start guiding again.";
    log("Auto-guidance stopped after an error.");
    refreshChrome();
    return;
  }
  state.lastSentThumb = thumb;
  state.pendingChange = false;
  setBusy(false);
  if (!state.guiding) return; // stopped while looking

  if (result.wait) {
    els.guideStatus.textContent = "Watching… (screen unchanged or loading — staying silent)";
    log("Looked (" + reason + ") — coach chose to wait silently.");
    refreshChrome();
    return;
  }
  if (result.reply && result.reply === state.lastReply) {
    els.guideStatus.textContent = "Watching… (same step as before — not repeating it)";
    log("Suppressed an exact repeat of the last step.");
    refreshChrome();
    return;
  }
  state.step++;
  state.history.push(result.reply);
  state.lastReply = result.reply;
  showHighlight(result.highlight);
  say(result.reply);
  if (result.done) {
    els.guideStatus.textContent = "Goal complete in " + state.step + " step" + (state.step === 1 ? "" : "s") + ". Sharing stays on until you press Stop.";
    log("Goal complete. Guidance stopped; sharing continues until Stop.");
    stopGuiding(false);
  } else {
    els.guideStatus.textContent = "Step " + state.step + " given. Do it, and I'll watch for the screen to change…";
    log("Auto step " + state.step + " (" + reason + ").");
  }
  refreshChrome();
}

function pollChanges() {
  if (!state.guiding || state.paused || !state.sharing || state.busy) return;
  if (Date.now() < state.manualSuspendUntil) return;
  const thumb = grabThumb();
  if (!thumb) return;
  const now = Date.now();
  if (state.prevThumb && meanDiff(thumb, state.prevThumb) > MOVING_THRESHOLD) {
    state.lastMoveAt = now;
    if (meanDiff(thumb, state.lastSentThumb) > CHANGE_THRESHOLD) state.pendingChange = true;
  }
  state.prevThumb = thumb;
  const settled = now - state.lastMoveAt >= SETTLE_MS;
  const cooled = now - state.lastCallAt >= COOLDOWN_MS;
  if (state.pendingChange && settled && cooled) {
    state.pendingChange = false;
    runGuideLook("screen changed and settled");
  }
}

async function startGuiding(goalOverride) {
  const goal = (goalOverride != null ? goalOverride
    : (els.goal ? els.goal.value : state.goal || "")).trim();
  if (!goal) {
    els.guideStatus.textContent = "Type your goal in the floating coach first — one line is enough, e.g. \"Guide me through these settings\".";
    if (els.goal) els.goal.focus();
    return;
  }
  if (!state.sharing) {
    const ok = await startSharing();
    if (!ok) { els.guideStatus.textContent = "Guiding needs sharing first — pick a window or screen to continue."; return; }
  }
  if (state.paused) togglePause();
  state.goal = goal;
  state.guiding = true;
  state.step = 0; state.history = []; state.lastReply = "";
  state.lastSentThumb = null; state.prevThumb = null; state.pendingChange = false;
  state.lastMoveAt = Date.now(); state.lastCallAt = 0;
  showHighlight(null);
  els.guideStatus.textContent = settings.key
    ? "Guiding: \"" + goal + "\" — looking at your screen now, then watching for changes after each click."
    : "Demo guiding: \"" + goal + "\" — walking the fixed 3-step demo. Add a free key for real guidance.";
  log("Auto-guidance started" + (settings.key ? "" : " (demo)") + ".");
  if (state.pollTimer) clearInterval(state.pollTimer);
  state.pollTimer = setInterval(pollChanges, POLL_MS);
  refreshChrome();
  // First look: give the preview a moment to have a frame.
  setTimeout(() => { if (state.guiding) runGuideLook("guidance just started"); }, 600);
}
function stopGuiding(announce = true) {
  if (!state.guiding) return;
  state.guiding = false;
  state.pendingChange = false;
  if (state.pollTimer) { clearInterval(state.pollTimer); state.pollTimer = null; }
  if (announce) {
    els.guideStatus.textContent = "Guiding stopped. Sharing stays on until you press Stop — or Ask manually anytime.";
    log("Auto-guidance stopped by you.");
  }
  refreshChrome();
}

/* ---------------- manual ask ---------------- */
async function manualAsk(question) {
  if (state.busy) return;
  if (!state.sharing) {
    const ok = await startSharing();
    if (!ok) return;
  }
  if (state.paused) { say("We're paused, so I can't see your screen. Press Resume, then ask again.", { speak: false }); return; }
  state.manualSuspendUntil = Date.now() + 12000; // don't talk over a manual answer
  setBusy(true);
  let result;
  try {
    if (!settings.key) {
      await new Promise((r) => setTimeout(r, 600));
      result = demoAsk(question);
    } else {
      const hist = state.history.slice(-4).map((t, i) => "Earlier step: " + t).join("\n");
      result = await geminiCall(SYSTEM_PROMPT,
        (state.goal ? "GOAL: " + state.goal + "\n" : "") + (hist ? hist + "\n" : "") + "QUESTION: " + question,
        captureFrameBase64());
    }
  } catch (err) {
    setBusy(false);
    say(err.message, { speak: false });
    log("Ask failed — see Mica's message.");
    refreshChrome();
    return;
  }
  setBusy(false);
  state.lastSentThumb = grabThumb();
  if (result.reply) {
    if (state.guiding) { state.step++; state.history.push(result.reply); state.lastReply = result.reply; }
    showHighlight(result.highlight);
    say(result.reply);
    log("Answered your Ask" + (settings.key ? " from the latest frame." : " (demo)."));
  }
  refreshChrome();
}

/* ---------------- floating coach panel ----------------
   Document Picture-in-Picture (Chrome/Edge) gives an always-on-top mini
   window over any app. Fallback: panel.html popup synced by postMessage.
   Either way this page owns all state; the panel only sends actions and
   renders snapshots. The panel will be visible in a whole-screen share —
   the system prompts tell the brain to ignore it. */
let pipWin = null, pipRefs = null, popupWin = null, panelSyncTimer = null;

/*PURE-BEGIN*/
function makeSnapshot(s, ui) {
  return {
    sharing: !!s.sharing, paused: !!s.paused, guiding: !!s.guiding,
    busy: !!s.busy, step: s.step || 0,
    showStep: (s.step || 0) > 0 || !!s.guiding,
    statusMode: ui.statusMode || "idle", statusText: ui.statusText || "",
    brainLabel: ui.brainLabel || "", reply: ui.reply || "",
    guideStatus: ui.guideStatus || "", goal: ui.goal || "",
    speak: !!ui.speak, targetLabel: ui.targetLabel || "",
    highlight: ui.highlight || null,
    previewEmpty: !s.sharing,
  };
}
function highlightPercent(h) {
  if (!h) return null;
  return { left: (h.x / 10) + "%", top: (h.y / 10) + "%",
           width: (h.w / 10) + "%", height: (h.h / 10) + "%",
           flip: h.y < 90, label: h.label || "Click here" };
}
function makeFrameMessage(frame, highlight, width, height) {
  return { type: "livecoach-frame", frame: frame || null,
           highlight: highlight || null,
           width: width || 0, height: height || 0 };
}
function shouldSendPanelFrame(s, popupOpen) {
  return !!(popupOpen && s.sharing && !s.paused);
}
function normalizePanelAction(action, payload) {
  const p = payload || {};
  switch (action) {
    case "guide": return { action, goal: String(p.goal || "").trim().slice(0, 300) };
    case "ask": return { action, question: String(p.question || "").trim().slice(0, 500) };
    case "speak": return { action, speak: !!p.speak };
    case "share": case "pause": case "stop": case "hello": case "panel-closed":
      return { action };
    default: return null;
  }
}

/* ---- anti-mirror masking + highlight sanity (pure, headless-tested) ---- */
function sanitizeHighlight(h) {
  if (!h || typeof h !== "object") return null;
  const x = +h.x, y = +h.y, w = +h.w, hh = +h.h;
  if (![x, y, w, hh].every(Number.isFinite)) return null;
  const label = String(h.label || "").slice(0, 60);
  // A box covering >70% of frame width or height is not a button — it's
  // the model highlighting "the screen" (the giant box over the mirror
  // screenshot). Reject the box, keep the label for the target chip.
  if (w > 700 || hh > 700) return { oversized: true, label };
  const cx = Math.min(Math.max(x, 0), 999), cy = Math.min(Math.max(y, 0), 999);
  return { x: cx, y: cy,
           w: Math.min(Math.max(w, 1), 1000 - cx),
           h: Math.min(Math.max(hh, 1), 1000 - cy),
           label };
}
function shareSurfaceKind(displaySurface) {
  if (displaySurface === "monitor" || displaySurface === "window" ||
      displaySurface === "browser") return displaySurface;
  return "unknown";
}
function shareSurfaceNote(kind) {
  if (kind === "monitor")
    return "Entire screen shared — coach panel is masked to stop mirror loops; sharing a Window is cleaner. Preview stays on this device; only single settled frames are sent.";
  if (kind === "window" || kind === "browser")
    return "Window shared — cleanest, no mirror loop. Preview stays on this device; only single settled frames are sent.";
  return "Preview stays on this device; only single settled frames are sent.";
}
function isLikelyEntireScreen(streamW, streamH, screenW, screenH, dpr) {
  if (!streamW || !streamH || !screenW || !screenH) return false;
  const ratio = dpr && dpr > 0 ? dpr : 1;
  const near = (a, b) => Math.abs(a - b) / Math.max(a, b) < 0.06;
  // Stream matches the physical screen (CSS size x DPR) or the CSS size.
  return (near(streamW, screenW * ratio) && near(streamH, screenH * ratio)) ||
         (near(streamW, screenW) && near(streamH, screenH));
}
function containRect(srcW, srcH, destW, destH) {
  const scale = Math.min(destW / srcW, destH / srcH);
  const w = Math.round(srcW * scale), h = Math.round(srcH * scale);
  return { x: Math.round((destW - w) / 2), y: Math.round((destH - h) / 2), w, h };
}
/* Convert a rect to capture-stream pixels.
   item.kind "viewport": rect is in a window's viewport CSS px; win gives
     that window's screen position + outer/inner sizes (chrome offsets
     estimated: side borders split evenly, rest is top chrome).
   item.kind "screen": rect already in screen CSS px (whole window).
   Screen CSS px -> stream px scale = streamW/screenW (this already
   absorbs devicePixelRatio: a retina 1512 CSS screen captures 3024px).
   Rects entirely off the captured monitor (coach on another display)
   are dropped; partial rects are clamped. pad = generous CSS-px margin. */
function computeMaskRects(items, streamW, streamH, screenW, screenH) {
  if (!items || !streamW || !streamH || !screenW || !screenH) return [];
  const sx = streamW / screenW, sy = streamH / screenH;
  const out = [];
  for (const item of items) {
    if (!item || !item.rect) continue;
    const pad = Math.max(0, +item.pad || 0);
    let rx = item.rect.x - pad, ry = item.rect.y - pad;
    let rw = item.rect.w + pad * 2, rh = item.rect.h + pad * 2;
    if (item.kind === "viewport") {
      const win = item.win || {};
      const borderX = Math.max(0, ((win.outerW || 0) - (win.innerW || 0)) / 2);
      const chromeTop = Math.max(0, (win.outerH || 0) - (win.innerH || 0) - borderX);
      rx += (win.screenX || 0) + borderX;
      ry += (win.screenY || 0) + chromeTop;
    }
    let x = rx * sx, y = ry * sy, w = rw * sx, h = rh * sy;
    if (x + w <= 0 || y + h <= 0 || x >= streamW || y >= streamH) continue;
    const cx = Math.max(0, x), cy = Math.max(0, y);
    w = Math.min(streamW, x + w) - cx;
    h = Math.min(streamH, y + h) - cy;
    if (w < 4 || h < 4) continue;
    out.push({ x: Math.round(cx), y: Math.round(cy),
               w: Math.round(w), h: Math.round(h),
               label: item.label || "Live Coach panel hidden here" });
  }
  return out;
}
function paintMasks(ctx, rects) {
  if (!ctx || !rects) return 0;
  let painted = 0;
  for (const r of rects) {
    if (!r || r.w < 2 || r.h < 2) continue;
    ctx.save();
    ctx.fillStyle = "#07231a";
    ctx.fillRect(r.x, r.y, r.w, r.h);
    ctx.strokeStyle = "#f5b921";
    ctx.lineWidth = Math.max(2, Math.min(5, r.w / 160));
    if (ctx.setLineDash) ctx.setLineDash([10, 7]);
    ctx.strokeRect(r.x + 2, r.y + 2, Math.max(0, r.w - 4), Math.max(0, r.h - 4));
    if (ctx.setLineDash) ctx.setLineDash([]);
    if (r.w >= 150 && r.h >= 46 && ctx.fillText) {
      const fs = Math.max(13, Math.min(26, r.w / 22));
      ctx.fillStyle = "#ffd34d";
      ctx.font = "700 " + fs + "px 'Space Grotesk', system-ui, sans-serif";
      ctx.textAlign = "center";
      ctx.fillText(r.label || "Live Coach panel hidden here",
                   r.x + r.w / 2, r.y + r.h / 2 - 2, r.w - 24);
      ctx.fillStyle = "#a9c8ba";
      ctx.font = "500 " + Math.max(11, fs * 0.62) + "px 'Space Grotesk', system-ui, sans-serif";
      ctx.fillText("masked to stop mirror loops — share a Window for a clean view",
                   r.x + r.w / 2, r.y + r.h / 2 + fs * 0.95, r.w - 24);
    }
    ctx.restore();
    painted++;
  }
  return painted;
}
/*PURE-END*/

function panelSnapshot() {
  return makeSnapshot(state, {
    statusMode: state.statusMode, statusText: state.statusText,
    brainLabel: els.brainLabel.textContent,
    reply: els.coachReply.textContent,
    guideStatus: els.guideStatus.textContent,
    goal: els.goal ? els.goal.value : (state.goal || ""), speak: els.speakToggle.checked,
    targetLabel: state.targetLabel, highlight: state.highlight,
  });
}
function renderPanelRefs(refs, snap) {
  if (!refs) return;
  const doc = refs.reply.ownerDocument;
  refs.pill.className = "status-pill fp-pill " + snap.statusMode;
  refs.status.textContent = snap.statusText;
  refs.brain.textContent = snap.brainLabel;
  refs.step.hidden = !snap.showStep;
  refs.step.textContent = "Step " + snap.step;
  refs.target.hidden = !snap.targetLabel;
  refs.target.textContent = snap.targetLabel ? "🎯 Click: " + snap.targetLabel : "";
  refs.thinking.hidden = !snap.busy;
  if (snap.reply) refs.reply.textContent = snap.reply;
  refs.guideStatus.textContent = snap.guideStatus;
  if (doc.activeElement !== refs.goal) refs.goal.value = snap.goal;
  refs.guide.textContent = snap.guiding ? "Stop guiding" : "Start guiding";
  refs.share.disabled = snap.sharing;
  refs.pause.disabled = !snap.sharing;
  refs.pause.textContent = snap.paused ? "Resume" : "Pause";
  refs.stop.disabled = !snap.sharing;
  if (doc.activeElement !== refs.speak) refs.speak.checked = snap.speak;
  renderPanelPreview(refs, snap);
}
function applyHighlightOverlay(box, label, h) {
  if (!box) return;
  if (!h) { box.hidden = true; return; }
  const pct = highlightPercent(h);
  box.hidden = false;
  box.style.left = pct.left; box.style.top = pct.top;
  box.style.width = pct.width; box.style.height = pct.height;
  box.classList.toggle("flip", pct.flip);
  if (label) {
    label.textContent = pct.label;
    label.style.display = h.label ? "" : "none";
  }
}
function renderPanelPreview(refs, snap) {
  // PiP panel: canvas rendering of the same MediaStream with the coach
  // UI masked out (anti-mirror); the <video> is only the invisible
  // source. Empty state instead of a black void when not sharing.
  if (refs.previewEmpty) refs.previewEmpty.hidden = !snap.previewEmpty;
  if (refs.canvas) refs.canvas.hidden = !!snap.previewEmpty;
  if (refs.video) refs.video.hidden = true;
  if (refs.frame) refs.frame.hidden = true; // popup-only element
  applyHighlightOverlay(refs.highlight, refs.highlightLabel, snap.highlight);
}
function panelIsOpen() {
  return !!((pipWin && !pipWin.closed) || (popupWin && !popupWin.closed));
}
function syncPanel() {
  if (pipWin && pipWin.closed) { pipWin = null; pipRefs = null; }
  if (popupWin && popupWin.closed) popupWin = null;
  if (!panelIsOpen()) { stopPanelSyncTimer(); updateFloatBtn(); return; }
  const snap = panelSnapshot();
  if (pipRefs) {
    renderPanelRefs(pipRefs, snap);
    attachPipStream();
  }
  if (popupWin && !popupWin.closed) {
    try { popupWin.postMessage({ type: "livecoach-state", snapshot: snap }, window.location.origin); }
    catch (_) { /* popup navigated away; closed-check cleans up */ }
  }
  updateFloatBtn();
}
function attachPipStream() {
  const v = pipRefs && pipRefs.video;
  if (!v) return;
  if (v.srcObject !== state.stream) v.srcObject = state.stream;
  if (!state.stream) return;
  if (state.paused) { if (!v.paused) v.pause(); }
  else if (v.paused) v.play().catch(() => {});
}
/* Popup fallback cannot share a MediaStream across windows, so the main
   page sends throttled frame snapshots (~2fps, 480px, JPEG 0.6) while
   the popup is open and sharing. Same device, same origin, nothing stored. */
let panelFrameTimer = null;
const panelFrameCanvas = document.createElement("canvas");
function capturePanelFrame() {
  const v = els.video;
  if (!v.videoWidth) return null;
  const w = Math.min(480, v.videoWidth);
  const h = Math.max(1, Math.round(w * v.videoHeight / v.videoWidth));
  panelFrameCanvas.width = w; panelFrameCanvas.height = h;
  drawMaskedFrame(panelFrameCanvas.getContext("2d"), w, h);
  return { frame: panelFrameCanvas.toDataURL("image/jpeg", 0.6), width: w, height: h };
}
function sendFrameToPopup() {
  if (!popupWin || popupWin.closed) return;
  if (!shouldSendPanelFrame(state, true)) return;
  const shot = capturePanelFrame();
  if (!shot) return;
  try {
    popupWin.postMessage(
      makeFrameMessage(shot.frame, state.highlight, shot.width, shot.height),
      window.location.origin);
  } catch (_) { /* popup navigated away; closed-check cleans up */ }
}
function startPanelFrameTimer() {
  if (!panelFrameTimer) panelFrameTimer = setInterval(sendFrameToPopup, 500);
}
function stopPanelFrameTimer() {
  if (panelFrameTimer) { clearInterval(panelFrameTimer); panelFrameTimer = null; }
}
function startPanelSyncTimer() {
  // Catches guide-status/log text changes that don't route through
  // refreshChrome, and notices the panel being closed.
  if (!panelSyncTimer) panelSyncTimer = setInterval(syncPanel, 600);
  startPanelFrameTimer();
}
function stopPanelSyncTimer() {
  if (panelSyncTimer) { clearInterval(panelSyncTimer); panelSyncTimer = null; }
  stopPanelFrameTimer();
}
function updateFloatBtn() {
  const open = panelIsOpen();
  els.floatBtn.setAttribute("aria-pressed", open ? "true" : "false");
  els.floatBtn.lastChild.textContent = open ? " Close floating coach" : " Open floating coach";
}
function handlePanelAction(rawAction, payload) {
  const a = normalizePanelAction(rawAction, payload);
  if (!a) return;
  if (a.action === "guide") {
    if (state.guiding) stopGuiding();
    else { startGuiding(a.goal || ""); }
  } else if (a.action === "ask") {
    manualAsk(a.question || "What should I click next?");
  } else if (a.action === "share") {
    startSharing();
  } else if (a.action === "pause") {
    togglePause();
  } else if (a.action === "stop") {
    stopSharing("Sharing stopped from the floating panel. Stream cleared, nothing stored.");
  } else if (a.action === "speak") {
    setSpeak(a.speak);
  } else if (a.action === "panel-closed") {
    popupWin = null;
  }
  syncPanel();
}
function onPanelMessage(e) {
  if (e.origin !== window.location.origin) return;
  if (!popupWin || e.source !== popupWin) return;
  const d = e.data || {};
  if (d.type === "livecoach-action") handlePanelAction(d.action, d);
}
function wirePanelRefs(refs) {
  refs.goalForm.addEventListener("submit", (e) => {
    e.preventDefault(); handlePanelAction("guide", { goal: refs.goal.value });
  });
  refs.askForm.addEventListener("submit", (e) => {
    e.preventDefault();
    const q = refs.ask.value.trim(); refs.ask.value = "";
    handlePanelAction("ask", { question: q });
  });
  refs.share.addEventListener("click", () => handlePanelAction("share"));
  refs.pause.addEventListener("click", () => handlePanelAction("pause"));
  refs.stop.addEventListener("click", () => handlePanelAction("stop"));
  refs.speak.addEventListener("change", () => handlePanelAction("speak", { speak: refs.speak.checked }));
}
async function openPipPanel() {
  const win = await window.documentPictureInPicture.requestWindow({ width: 420, height: 640 });
  pipWin = win;
  // Carry this page's styles + fonts into the PiP document.
  document.querySelectorAll('link[rel="stylesheet"]').forEach((link) => {
    const copy = win.document.createElement("link");
    copy.rel = "stylesheet"; copy.href = link.href;
    win.document.head.appendChild(copy);
  });
  win.document.title = "Live Coach — floating panel";
  win.document.body.className = "pip-body";
  win.document.body.appendChild(els.panelTemplate.content.cloneNode(true));
  pipRefs = {};
  win.document.querySelectorAll("[data-fp]").forEach((el) => { pipRefs[el.dataset.fp] = el; });
  wirePanelRefs(pipRefs);
  if (pipRefs.video && pipRefs.previewWrap) {
    // Match the preview box to the stream's real aspect so the % highlight
    // overlay lands exactly (no letterbox offset).
    pipRefs.video.addEventListener("loadedmetadata", () => {
      const v = pipRefs.video;
      if (v.videoWidth && v.videoHeight)
        pipRefs.previewWrap.style.aspectRatio = v.videoWidth + " / " + v.videoHeight;
    });
  }
  win.addEventListener("pagehide", () => {
    if (pipWin === win) { pipWin = null; pipRefs = null; pipRafId = null; }
    syncPanel();
  });
  startPanelSyncTimer();
  startPipPreviewLoop();
  syncPanel();
  log("Floating coach open — it stays on top over your other apps. Type your goal there.");
  return true;
}
function openPopupPanel() {
  popupWin = window.open("panel.html?v=20261226d", "liveCoachPanel", "popup,width=440,height=720");
  if (!popupWin) {
    popupWin = null;
    els.floatBtn.classList.add("attention");
    setTimeout(() => els.floatBtn.classList.remove("attention"), 3600);
    showFallbackPrompt();
    log("Your browser blocked the floating coach popup. Allow popups for this site, then press Open floating coach again — or use the backup prompt box that just appeared.");
    say("I couldn't open the floating coach — your browser blocked the popup. Allow popups for this site, then press Open floating coach. In Chrome or Edge it opens as an always-on-top panel instead.", { speak: false });
    return false;
  }
  popupWin.focus();
  startPanelSyncTimer();
  log("Floating coach popup open. Tip: Chrome/Edge gives an always-on-top panel instead.");
  return true;
}
async function openFloatingPanel() {
  if (panelIsOpen()) { syncPanel(); return true; }
  if ("documentPictureInPicture" in window) {
    try { return await openPipPanel(); }
    catch (_) { return openPopupPanel(); } // PiP refused — popup is the fallback
  }
  return openPopupPanel();
}
async function maybeAutoOpenPanel() {
  // Best effort: requestWindow needs a fresh user gesture, and the share
  // picker may have consumed it. If refused, point at the button instead
  // of silently failing — one click there always works.
  if (panelIsOpen()) return;
  if ("documentPictureInPicture" in window) {
    try { await openPipPanel(); return; } catch (_) { /* fall through to hint */ }
  }
  els.floatBtn.classList.add("attention");
  setTimeout(() => els.floatBtn.classList.remove("attention"), 3600);
  log("Sharing is on. Press Open floating coach to keep the coach over your other app.");
}
function closeFloatingPanel() {
  if (pipWin && !pipWin.closed) pipWin.close();
  if (popupWin && !popupWin.closed) popupWin.close();
  pipWin = null; pipRefs = null; popupWin = null;
  stopPanelSyncTimer(); updateFloatBtn();
}
function showFallbackPrompt() {
  // One prompt panel by default (the floating popup). The backup prompt is
  // NOT in the main page DOM at load — it lives in a <template> and is only
  // built here, after the floating panel actually failed to open.
  if (els.fallbackPrompt) return;
  if (!els.fallbackSlot || !els.fallbackTemplate) return;
  els.fallbackSlot.appendChild(els.fallbackTemplate.content.cloneNode(true));
  els.fallbackPrompt = $("fallbackPrompt");
  els.goal = $("goalInput"); els.guideBtn = $("guideBtn");
  els.askForm = $("askForm"); els.askInput = $("askInput");
  if (state.goal) els.goal.value = state.goal;
  els.guideBtn.addEventListener("click", () => (state.guiding ? stopGuiding() : startGuiding()));
  els.goal.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); if (!state.guiding) startGuiding(); } });
  els.askForm.addEventListener("submit", (e) => {
    e.preventDefault();
    const q = els.askInput.value.trim() || "What should I click next?";
    els.askInput.value = "";
    manualAsk(q);
  });
  refreshChrome();
}
async function toggleFloatingPanel() {
  if (panelIsOpen()) closeFloatingPanel();
  else await openFloatingPanel();
}

/* ---------------- settings ---------------- */
function loadSettingsIntoForm() {
  els.keyInput.value = settings.key;
  els.modelInput.value = settings.model;
  els.maxStepsInput.value = settings.maxSteps;
  const speak = localStorage.getItem(LS.speak);
  els.speakToggle.checked = speak === null ? true : speak === "1";
}
function saveSettings() {
  const key = els.keyInput.value.trim();
  const model = els.modelInput.value.trim() || DEFAULT_MODEL;
  const maxSteps = Math.min(200, Math.max(1, parseInt(els.maxStepsInput.value, 10) || 30));
  if (key) localStorage.setItem(LS.key, key); else localStorage.removeItem(LS.key);
  localStorage.setItem(LS.model, model);
  localStorage.setItem(LS.maxSteps, String(maxSteps));
  els.maxStepsInput.value = maxSteps;
  els.settingsStatus.className = "settings-status";
  els.settingsStatus.textContent = key
    ? "Saved in this browser only. Real brain: Gemini (" + model + ")."
    : "Saved. No key — demo mode stays on.";
  refreshChrome();
}
async function testKey() {
  saveSettings();
  if (!settings.key) {
    els.settingsStatus.className = "settings-status err";
    els.settingsStatus.textContent = "No key entered yet — paste your free key first.";
    return;
  }
  els.settingsStatus.className = "settings-status";
  els.settingsStatus.textContent = "Testing key…";
  try {
    const resp = await fetch(API_BASE + "/" + encodeURIComponent(settings.model) + ":generateContent", {
      method: "POST",
      headers: { "Content-Type": "application/json", "x-goog-api-key": settings.key },
      body: JSON.stringify({ contents: [{ role: "user", parts: [{ text: "Reply with: OK" }] }],
                             generationConfig: { maxOutputTokens: 10 } }),
    });
    if (!resp.ok) {
      let body = ""; try { body = await resp.text(); } catch (_) {}
      els.settingsStatus.className = "settings-status err";
      els.settingsStatus.textContent = errorMessage(resp.status, body);
      return;
    }
    els.settingsStatus.textContent = "Key works. Model " + settings.model + " answered — you're ready to guide for real.";
  } catch (_) {
    els.settingsStatus.className = "settings-status err";
    els.settingsStatus.textContent = errorMessage(0);
  }
}

/* ---------------- wiring ---------------- */
els.shareBtn.addEventListener("click", startSharing);
els.pauseBtn.addEventListener("click", togglePause);
els.stopBtn.addEventListener("click", () => stopSharing("Sharing stopped. Stream cleared, nothing stored."));
function setSpeak(on) {
  els.speakToggle.checked = !!on;
  localStorage.setItem(LS.speak, on ? "1" : "0");
  if (!on && "speechSynthesis" in window) speechSynthesis.cancel();
  syncPanel();
}
els.speakToggle.addEventListener("change", () => setSpeak(els.speakToggle.checked));
els.floatBtn.addEventListener("click", () => toggleFloatingPanel());
window.addEventListener("message", onPanelMessage);
$("saveSettingsBtn").addEventListener("click", saveSettings);
$("testKeyBtn").addEventListener("click", testKey);
$("clearKeyBtn").addEventListener("click", () => {
  localStorage.removeItem(LS.key);
  els.keyInput.value = "";
  els.settingsStatus.className = "settings-status";
  els.settingsStatus.textContent = "Key removed from this browser. Demo mode is on.";
  refreshChrome();
});
window.addEventListener("beforeunload", () => {
  if (state.stream) state.stream.getTracks().forEach((t) => t.stop());
  closeFloatingPanel();
});

els.video.addEventListener("loadedmetadata", () => {
  if (els.video.videoWidth && els.video.videoHeight && els.previewWrap)
    els.previewWrap.style.aspectRatio = els.video.videoWidth + " / " + els.video.videoHeight;
});
loadSettingsIntoForm();
refreshChrome();
if (!settings.key) log("Demo mode: no key yet. Add a free Gemini key in Settings for real guidance.");
