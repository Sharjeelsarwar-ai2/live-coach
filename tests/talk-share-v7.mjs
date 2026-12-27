/* Live Coach web v7 — Talk + Share floating-panel regression test.
   Root causes covered:
   - PiP wirePanelRefs referenced refs.stop (absent in v6 markup) and
     threw before Talk/Stuck/Next/etc. were wired.
   - Popup ran SpeechRecognition locally; now Talk delegates to main.
   - Panel Share delegates to main; gesture/denied/options errors
     surface in panel+main, never silent.
   Run: node tests/talk-share-v7.mjs  (from ~/workspace/live-coach) */
import fs from "node:fs";
import vm from "node:vm";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const web = path.join(here, "..", "web");
const appSrc = fs.readFileSync(path.join(web, "app.js"), "utf8");
const panelSrc = fs.readFileSync(path.join(web, "panel.js"), "utf8");
const indexHtml = fs.readFileSync(path.join(web, "index.html"), "utf8");

let pass = 0, fail = 0;
const check = (n, c, x = "") => c ? (pass++, console.log("  ok  " + n))
  : (fail++, console.log("FAIL  " + n + (x ? " — " + x : "")));
const flush = async () => { for (let i = 0; i < 20; i++) await Promise.resolve(); };

class FakeCtx {
  fillRect() {} drawImage() {} save() {} restore() {} strokeRect() {}
  fillText() {} setLineDash() {}
  getImageData(x, y, w, h) { return { data: new Uint8ClampedArray(w * h * 4) }; }
}
class FakeEl {
  constructor(tag = "div") {
    this.tagName = tag.toUpperCase(); this.children = []; this.style = {};
    this.dataset = {}; this.textContent = ""; this.value = "";
    this.checked = true; this.disabled = false; this.hidden = false;
    this.className = ""; this.lastChild = { textContent: "" };
    this._listeners = {}; this.ownerDocument = null;
    const classes = new Set();
    this.classList = { add: c => classes.add(c), remove: c => classes.delete(c),
      toggle: (c, f) => f ? classes.add(c) : classes.delete(c),
      contains: c => classes.has(c) };
    if (tag === "canvas") { this.width = 300; this.height = 150;
      this.getContext = () => new FakeCtx();
      this.toDataURL = () => "data:image/jpeg;base64,FAKE"; }
    if (tag === "video") { this.videoWidth = 1280; this.videoHeight = 720;
      this.srcObject = null; this.paused = false;
      this.play = () => Promise.resolve(); this.pause = () => {}; }
  }
  appendChild(c) { this.children.push(c); return c; }
  append(...cs) { cs.forEach(c => this.children.push(c)); }
  addEventListener(n, f) { (this._listeners[n] ||= []).push(f); }
  removeEventListener() {} setAttribute() {} removeAttribute() {} getAttribute() { return null; }
  querySelectorAll() { return []; }
  getBoundingClientRect() { return { left: 0, top: 0, width: 640, height: 360 }; }
  focus() {} scrollIntoView() {} remove() {}
  click() { (this._listeners.click || []).forEach(f => f({ preventDefault() {} })); }
  set innerHTML(v) { this._html = v; if (!v) this.children = []; }
  get innerHTML() { return this._html || ""; }
}

/* ---------- main page sandbox ---------- */
const elsById = new Map();
const tagFor = id => id === "preview" ? "video" : id === "previewCanvas" ? "canvas" : "div";
const documentStub = { hidden: false, body: new FakeEl("body"), activeElement: null,
  getElementById(id) { if (!elsById.has(id)) elsById.set(id, new FakeEl(tagFor(id)));
    return elsById.get(id); },
  createElement: t => new FakeEl(t), querySelectorAll: () => [],
  addEventListener() {}, hasFocus: () => true };
const storage = new Map();
let micMode = "ok", micStops = 0, displayMode = "ok", displayCalls = [];
const trackListeners = {};
const fakeTrack = { label: "Fake Window", stopped: false,
  getSettings: () => ({ displaySurface: "window" }),
  addEventListener: (n, f) => { trackListeners[n] = f; },
  stop() { this.stopped = true; } };
const fakeStream = { getVideoTracks: () => [fakeTrack], getTracks: () => [fakeTrack] };
const err = name => Object.assign(new Error(name), { name });
const recognitions = [];
class FakeRecognition {
  constructor() { recognitions.push(this); }
  start() { if (this.onstart) this.onstart(); }
  stop() { if (this.onend) this.onend(); }
}
const popupMessages = [];
const popupFake = { closed: false,
  postMessage: m => popupMessages.push(m) };
let focused = 0;
const sandbox = { console, Promise, JSON, Math, Date,
  setTimeout, setInterval: () => 0, clearTimeout, clearInterval() {},
  requestAnimationFrame: () => 0, cancelAnimationFrame() {},
  document: documentStub,
  localStorage: { getItem: k => storage.get(k) ?? null,
    setItem: (k, v) => storage.set(k, String(v)), removeItem: k => storage.delete(k) },
  navigator: { language: "en-US", mediaDevices: {
    getUserMedia: async () => { if (micMode === "deny") throw err("NotAllowedError");
      return { getTracks: () => [{ stop: () => micStops++ }] }; },
    getDisplayMedia: async opts => { displayCalls.push(opts);
      if (displayMode === "deny") throw err("NotAllowedError");
      if (displayMode === "options" && opts.selfBrowserSurface) throw err("TypeError");
      return fakeStream; } } },
  speechSynthesis: { cancel() {}, speak() {} },
  SpeechSynthesisUtterance: class { constructor(t) { this.text = t; } },
  SpeechRecognition: FakeRecognition, AbortController,
  fetch: async () => { throw new Error("no fetch in test"); },
  location: { origin: "http://localhost" }, screen: { width: 1920, height: 1080 },
  devicePixelRatio: 1, innerWidth: 1280, innerHeight: 800,
  outerWidth: 1280, outerHeight: 860, screenX: 0, screenY: 0,
  addEventListener() {}, focus: () => focused++ };
sandbox.window = sandbox; sandbox.globalThis = sandbox;
vm.createContext(sandbox);
vm.runInContext(appSrc + `
;globalThis.__lc = { state, els, wirePanelRefs, renderPanelRefs, panelSnapshot,
  handlePanelAction, onPanelMessage, toggleVoice, startSharing, stopSharing,
  normalizePanelAction, voiceErrorMessage, shareErrorMessage,
  setPopup: w => { popupWin = w; }, setPipRefs: r => { pipRefs = r; } };`, sandbox);
const lc = sandbox.__lc, S = lc.state;
lc.setPopup(popupFake);

console.log("Live Coach web v7 talk+share test");

/* ---- PiP wiring regression: refs from real template markup ---- */
const template = indexHtml.slice(indexHtml.indexOf('id="panelTemplate"'));
const fpNames = [...template.matchAll(/data-fp="([^"]+)"/g)].map(m => m[1]);
check("v6 panel markup has no data-fp=stop (the original throw)", !fpNames.includes("stop"));
const refs = {};
for (const n of fpNames) { refs[n] = new FakeEl(n === "video" ? "video" : n === "canvas" ? "canvas" : "div");
  refs[n].ownerDocument = documentStub; }
let wireThrew = false;
try { lc.wirePanelRefs(refs); } catch (e) { wireThrew = true; }
check("wirePanelRefs does not throw without refs.stop", !wireThrew);
for (const b of ["mic", "stuck", "next", "stopGuide", "recap", "share", "pause"])
  check("PiP " + b + " button wired", (refs[b]._listeners.click || []).length === 1);
check("PiP speak wired", (refs.speak._listeners.change || []).length === 1);
let renderThrew = false;
try { lc.renderPanelRefs(refs, lc.panelSnapshot()); } catch (e) { renderThrew = true; }
check("renderPanelRefs does not throw without refs.stop", !renderThrew);
lc.setPipRefs(refs);
check("normalizePanelAction accepts talk", lc.normalizePanelAction("talk", {}).action === "talk");

/* ---- Talk delegation: PiP click -> main recognition ---- */
refs.mic.click(); await flush();
check("pre-flight getUserMedia ran and released mic", micStops === 1, "stops=" + micStops);
check("recognition created on main page", recognitions.length === 1);
check("listening state set", S.voiceListening && S.voicePhase === "listening");
check("PiP mic shows listening", refs.mic.textContent.includes("Listening"), refs.mic.textContent);
const rec = recognitions[0];
rec.onresult({ resultIndex: 0, results: [[{ transcript: "walk me through" }]] });
rec.results = null;
check("interim transcript in PiP goal box", refs.goal.value === "walk me through", refs.goal.value);
check("interim snapshot sent to popup", popupMessages.some(m =>
  m.type === "livecoach-state" && m.snapshot.voiceTranscript === "walk me through" &&
  m.snapshot.voiceListening));
const finalRes = [{ transcript: "walk me through these settings" }]; finalRes.isFinal = true;
rec.onresult({ resultIndex: 0, results: [finalRes] });
rec.onend(); await flush();
check("final transcript routes to guiding goal", S.goal === "these settings", S.goal);
check("voice idle after final", !S.voiceListening && S.voicePhase === "idle");

/* ---- Talk toggle stop + error paths ---- */
await lc.toggleVoice(); await flush();
check("second Talk starts again (pre-flight skipped)", recognitions.length === 2 && micStops === 1);
await lc.toggleVoice(); await flush();
check("tap-again stops listening", !S.voiceListening);
check("stop message surfaced", /Stopped listening/.test(S.voiceText), S.voiceText);
await lc.toggleVoice(); await flush();
recognitions[2].onerror({ error: "not-allowed" });
recognitions[2].onend(); await flush();
check("not-allowed exact guidance in panel state",
  /mic icon in Chrome's address bar/.test(S.voiceText), S.voiceText);
check("error snapshot reaches popup", popupMessages.some(m =>
  m.snapshot && /mic icon/.test(m.snapshot.voiceText || "")));
await lc.toggleVoice(); await flush();
recognitions[3].onerror({ error: "no-speech" }); recognitions[3].onend(); await flush();
check("no-speech guidance surfaced", /No speech heard/.test(S.voiceText), S.voiceText);

/* ---- Share: panel delegation success / preview / ended ---- */
S.guiding = false; lc.stopSharing("reset"); await flush();
lc.handlePanelAction("share", {}); await flush();
check("panel Share starts sharing via main", S.sharing === true);
check("preview attached + empty hidden",
  lc.els.video.srcObject === fakeStream && lc.els.empty.hidden === true);
check("share status surfaced", /Sharing started/.test(S.shareStatus), S.shareStatus);
check("snapshot shareText reaches popup", popupMessages.some(m =>
  m.snapshot && /Sharing started/.test(m.snapshot.shareText || "")));
trackListeners.ended(); await flush();
check("track ended stops sharing", S.sharing === false && S.stream === null);
check("ended reason surfaced", /browser's own stop button/.test(S.shareStatus), S.shareStatus);

/* ---- Share: options rejection falls back to plain call ---- */
displayMode = "options"; displayCalls = [];
check("options-rejection fallback shares", await lc.startSharing("main") === true);
check("fallback used plain {video:true}", displayCalls.length === 2 &&
  displayCalls[1].video === true, JSON.stringify(displayCalls));
lc.stopSharing("test stop");

/* ---- Share: denied from panel -> focus main + exact guidance ---- */
displayMode = "deny"; const beforeFocus = focused;
check("panel share denied returns false", await lc.startSharing("panel") === false);
check("denied guidance names main tab Share button",
  /click Share screen in the main Live Coach tab/i.test(S.shareStatus), S.shareStatus);
check("main tab focused on panel-share denial", focused > beforeFocus);
check("share button attention flash", lc.els.shareBtn.classList.contains("attention"));
displayMode = "ok";
check("main share denied guidance differs",
  /cancelled or denied/.test(lc.shareErrorMessage(err("NotAllowedError"), "main")));

/* ---- Popup panel.js: Talk/Share delegate, snapshot renders ---- */
const panelEls = {};
const panelRoot = new FakeEl("div");
panelRoot.querySelectorAll = () => Object.entries(panelEls).map(([k, el]) => {
  el.dataset.fp = k; return el; });
for (const n of fpNames) panelEls[n] = new FakeEl("div");
const sent = [], panelListeners = {};
const panelSandbox = { console, Promise, JSON, Math,
  setInterval: () => 0, clearInterval() {},
  document: { getElementById: () => panelRoot, activeElement: null },
  navigator: { language: "en-US" },
  location: { origin: "http://localhost" },
  opener: { closed: false, postMessage: m => sent.push(m) },
  addEventListener: (n, f) => { panelListeners[n] = f; } };
panelSandbox.window = panelSandbox; panelSandbox.globalThis = panelSandbox;
vm.createContext(panelSandbox);
vm.runInContext(panelSrc, panelSandbox);
panelEls.mic.click();
check("popup Talk sends talk action to opener (no local recognition)",
  sent.some(m => m.type === "livecoach-action" && m.action === "talk"));
check("popup Talk gives immediate feedback",
  /Starting microphone/.test(panelEls.voiceTranscript.textContent));
panelEls.share.click();
check("popup Share delegates to opener",
  sent.some(m => m.action === "share"));
panelListeners.message({ origin: "http://localhost", data: {
  type: "livecoach-state", snapshot: { statusMode: "sharing", statusText: "Sharing",
    brainLabel: "Demo", showStep: true, step: 1, targetLabel: "", busy: false,
    reply: "Step 1", guideStatus: "", goal: "", guiding: true, sharing: true,
    paused: false, nextDisabled: false, nextLabel: "Next", stopGuideDisabled: false,
    watcherState: "watching", watcherText: "Watching", speak: true,
    voiceListening: true, voiceLabel: "● Listening… tap to stop",
    voiceText: "Listening: “walk me”", voiceTranscript: "walk me",
    shareText: "Sharing started.", recapCount: 0, previewEmpty: false,
    highlight: null } } });
check("popup mic listening from snapshot", panelEls.mic.textContent.includes("Listening"));
check("popup goal box shows live transcript", panelEls.goal.value === "walk me");
check("popup note shows share status", panelEls.note.textContent === "Sharing started.");
panelListeners.message({ origin: "http://localhost", data: {
  type: "livecoach-state", snapshot: { statusMode: "idle", statusText: "Not sharing",
    brainLabel: "Demo", showStep: false, step: 0, busy: false, reply: "Hi",
    guideStatus: "", goal: "", guiding: false, sharing: false, paused: false,
    nextDisabled: true, stopGuideDisabled: true, watcherState: "idle",
    watcherText: "", speak: true, voiceListening: false, voiceLabel: "🎙 Talk",
    voiceText: "Mic blocked — click the mic icon in Chrome's address bar and choose Allow, then tap Talk again.",
    voiceTranscript: "", shareText: "Click Share screen in the main Live Coach tab.",
    recapCount: 0, previewEmpty: true, highlight: null } } });
check("popup shows exact mic error", /Mic blocked/.test(panelEls.voiceTranscript.textContent));
check("popup mic back to Talk after error", panelEls.mic.textContent === "🎙 Talk");

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
