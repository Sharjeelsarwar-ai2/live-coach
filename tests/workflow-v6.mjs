/* Live Coach web v6 — headless full-workflow test.
   Loads web/app.js in a vm with a fake DOM, fake screen pattern,
   fake Gemini fetch queue and a manual clock, then drives:
   voice goal -> step 1 -> simulated screen change -> auto step 2 ->
   I'm stuck -> error reader -> off-track -> done -> recap export,
   plus 25s nudge + Next, brain-error Retry, wait + auto-recheck,
   and region-diff unit checks (small toggle, clock corner, mask).
   Run: node tests/workflow-v6.mjs   (from ~/workspace/live-coach) */
import fs from "node:fs";
import vm from "node:vm";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const appSrc = fs.readFileSync(path.join(here, "..", "web", "app.js"), "utf8");

let pass = 0, fail = 0;
function check(name, cond, extra = "") {
  if (cond) { pass++; console.log("  ok  " + name); }
  else { fail++; console.log("FAIL  " + name + (extra ? " — " + extra : "")); }
}

/* ---------- manual clock ---------- */
let now = 1_700_000_000_000;
let timerSeq = 0;
const timers = new Map();
function fakeSetTimeout(fn, ms = 0) {
  const id = ++timerSeq;
  timers.set(id, { fn, at: now + ms, every: 0 });
  return id;
}
function fakeSetInterval(fn, ms = 0) {
  const id = ++timerSeq;
  timers.set(id, { fn, at: now + ms, every: Math.max(1, ms) });
  return id;
}
async function flush() {
  for (let i = 0; i < 30; i++) await Promise.resolve();
}
async function advance(ms) {
  const target = now + ms;
  while (now < target) {
    now = Math.min(target, now + 50);
    for (const [id, t] of [...timers]) {
      if (t.at <= now) {
        if (t.every) t.at = now + t.every; else timers.delete(id);
        t.fn();
      }
    }
    await flush();
  }
  await flush();
}

/* ---------- fake screen pattern ---------- */
let patternMode = 1;
function pixel(x, y, w, h) {
  let v = 40 + Math.round(30 * x / w);
  const inRect = (x0, y0, x1, y1) =>
    x > x0 * w && x < x1 * w && y > y0 * h && y < y1 * h;
  if (patternMode >= 2 && inRect(0.1, 0.2, 0.45, 0.6)) v = 225;
  if (patternMode >= 3 && inRect(0.55, 0.15, 0.9, 0.5)) v = 15;
  if (patternMode >= 4 && inRect(0.2, 0.65, 0.7, 0.92)) v = 200;
  if (patternMode >= 5 && inRect(0.6, 0.6, 0.95, 0.9)) v = 90;
  if (patternMode >= 6 && inRect(0.05, 0.05, 0.35, 0.3)) v = 240;
  if (patternMode >= 7 && inRect(0.4, 0.35, 0.75, 0.7)) v = 30;
  return v;
}

/* ---------- fake DOM ---------- */
class FakeCtx {
  fillRect() {} drawImage() {} save() {} restore() {}
  strokeRect() {} fillText() {} setLineDash() {}
  getImageData(x, y, w, h) {
    const data = new Uint8ClampedArray(w * h * 4);
    for (let j = 0; j < h; j++) for (let i = 0; i < w; i++) {
      const v = pixel(i, j, w, h), k = (j * w + i) * 4;
      data[k] = data[k + 1] = data[k + 2] = v; data[k + 3] = 255;
    }
    return { data };
  }
}
class FakeEl {
  constructor(tag = "div") {
    this.tagName = tag.toUpperCase();
    this.children = []; this.style = {}; this.dataset = {};
    this.textContent = ""; this.value = ""; this.checked = true;
    this.disabled = false; this.hidden = false; this.className = "";
    this.lastChild = { textContent: "" };
    this._listeners = {};
    const classes = new Set();
    this.classList = {
      add: (c) => classes.add(c), remove: (c) => classes.delete(c),
      toggle: (c, force) => { force ? classes.add(c) : classes.delete(c); },
      contains: (c) => classes.has(c),
    };
    if (tag === "canvas") {
      this.width = 300; this.height = 150;
      this.getContext = () => new FakeCtx();
      this.toDataURL = () => "data:image/jpeg;base64,FAKE";
    }
    if (tag === "video") {
      this.videoWidth = 1280; this.videoHeight = 720;
      this.srcObject = null; this.paused = false;
      this.play = () => Promise.resolve(); this.pause = () => {};
    }
  }
  appendChild(c) { this.children.push(c); return c; }
  append(...cs) { cs.forEach((c) => this.children.push(c)); }
  addEventListener(name, fn) { (this._listeners[name] ||= []).push(fn); }
  removeEventListener() {}
  setAttribute() {} getAttribute() { return null; }
  querySelectorAll() { return []; }
  getBoundingClientRect() { return { left: 0, top: 0, width: 640, height: 360 }; }
  focus() {} click() { (this._listeners.click || []).forEach((f) => f()); }
  remove() {} scrollIntoView() {}
  set innerHTML(v) { this._html = v; if (!v) this.children = []; }
  get innerHTML() { return this._html || ""; }
}
const elsById = new Map();
const tagFor = (id) =>
  id === "preview" ? "video" : id === "previewCanvas" ? "canvas" : "div";
const documentStub = {
  hidden: false,
  body: new FakeEl("body"),
  getElementById(id) {
    if (!elsById.has(id)) elsById.set(id, new FakeEl(tagFor(id)));
    return elsById.get(id);
  },
  createElement(tag) { return new FakeEl(tag); },
  querySelectorAll() { return []; },
  addEventListener() {},
  hasFocus() { return true; },
};
const storage = new Map([["livecoach.geminiKey", "TEST-KEY-NOT-REAL"]]);
const spoken = [];
const fetchQueue = [];
let fetchCalls = 0;
const streamStub = {
  getVideoTracks: () => [{
    label: "Fake Window",
    getSettings: () => ({ displaySurface: "window" }),
    addEventListener() {},
  }],
  getTracks: () => [{ stop() {} }],
};
class FakeUtterance { constructor(text) { this.text = text; } }

const sandbox = {
  console, Promise, JSON, Math, Date: class extends Date {
    static now() { return now; }
  },
  setTimeout: fakeSetTimeout, setInterval: fakeSetInterval,
  clearTimeout: (id) => timers.delete(id),
  clearInterval: (id) => timers.delete(id),
  requestAnimationFrame: (fn) => fakeSetTimeout(() => fn(now), 16),
  cancelAnimationFrame: (id) => timers.delete(id),
  document: documentStub,
  localStorage: {
    getItem: (k) => storage.get(k) ?? null,
    setItem: (k, v) => storage.set(k, String(v)),
    removeItem: (k) => storage.delete(k),
  },
  navigator: {
    language: "en-US",
    mediaDevices: { getDisplayMedia: async () => streamStub },
  },
  speechSynthesis: {
    cancel() {}, speak(u) { spoken.push(u.text); },
  },
  SpeechSynthesisUtterance: FakeUtterance,
  AbortController,
  fetch: async () => {
    fetchCalls++;
    const item = fetchQueue.shift();
    if (!item) throw new Error("fetch queue empty at call " + fetchCalls);
    if (item.__status)
      return { ok: false, status: item.__status, text: async () => "err" };
    return {
      ok: true, status: 200,
      json: async () => ({ candidates: [{ content: { parts: [
        { text: JSON.stringify(item) }] } }] }),
    };
  },
  location: { origin: "http://localhost" },
  screen: { width: 1920, height: 1080 },
  devicePixelRatio: 1,
  innerWidth: 1280, innerHeight: 800, outerWidth: 1280, outerHeight: 860,
  screenX: 0, screenY: 0,
  addEventListener() {}, focus() {},
};
sandbox.window = sandbox;
sandbox.globalThis = sandbox;
vm.createContext(sandbox);

const driver = `
;globalThis.__lc = { state, els, routeVoiceTranscript, startGuiding,
  stopGuiding, forceNextStep, imStuck, tickWatcher, regionDiff,
  maskCellsFor, watcherDecision, nudgeDue, recapHtml, recapText,
  parseVoiceCommand };`;
vm.runInContext(appSrc + driver, sandbox);
const lc = sandbox.__lc;
const S = lc.state;
const reply = (text, extra = {}) => ({
  reply: text, highlight: { x: 100, y: 200, w: 150, h: 60, label: "Next button" },
  done: false, wait: false, expect: "next screen",
  error: { detected: false, summary: "", fix: "" },
  off_track: { detected: false, opened: "", go_back: "" }, ...extra,
});

console.log("Live Coach web v6 workflow test");

/* ---- unit: region diff ---- */
{
  const w = 96, h = 54, base = new Float32Array(w * h).fill(50);
  const toggle = Float32Array.from(base);
  for (let y = 20; y < 27; y++) for (let x = 40; x < 52; x++) toggle[y * w + x] = 230;
  check("small toggle-sized change is significant",
    lc.regionDiff(toggle, base, w, h, 12, 8, []).significant);
  const clock = Float32Array.from(base);
  for (let y = 48; y < 54; y++) for (let x = 86; x < 96; x++) clock[y * w + x] = 230;
  check("clock-corner-only change is not significant",
    !lc.regionDiff(clock, base, w, h, 12, 8, []).significant);
  const masked = lc.maskCellsFor(
    [{ x: 0, y: 0, w: 640, h: 720 }], 1280, 720, 12, 8);
  const underMask = Float32Array.from(base);
  for (let y = 0; y < h; y++) for (let x = 0; x < 40; x++) underMask[y * w + x] = 240;
  check("change only under coach mask is ignored",
    !lc.regionDiff(underMask, base, w, h, 12, 8, masked).significant);
  check("identical frames: no change",
    !lc.regionDiff(base, base, w, h, 12, 8, []).significant);
  check("watcherDecision settles then fires",
    !lc.watcherDecision({ pending: true, now: 1000, lastMoveAt: 900,
      settleMs: 800, lastCallDoneAt: 0, cooldownMs: 2500 }).fire &&
    lc.watcherDecision({ pending: true, now: 2000, lastMoveAt: 900,
      settleMs: 800, lastCallDoneAt: 0, cooldownMs: 2500 }).fire);
  check("nudgeDue at 25s once per step",
    lc.nudgeDue({ guiding: true, busy: false, step: 1, lastStepAt: 0,
      now: 26000, nudgeMs: 25000, nudgedForStep: 0 }) &&
    !lc.nudgeDue({ guiding: true, busy: false, step: 1, lastStepAt: 0,
      now: 26000, nudgeMs: 25000, nudgedForStep: 1 }));
}

/* ---- full workflow ---- */
fetchQueue.push(
  reply("Step one: click Personalization on the left."),
  reply("Step two: click Background."),
  reply("No worries — smaller step: click the search box and type background."),
  reply("I can see an error. Fix: press Retry.", {
    error: { detected: true, summary: "Something went wrong", fix: "Press Retry" } }),
  reply("That opened Themes — go back, then click Background.", {
    off_track: { detected: true, opened: "Themes", go_back: "the Back button" } }),
  reply("Done — your wallpaper is changed. Well done!", { done: true, highlight: null }),
);
lc.routeVoiceTranscript("walk me through changing the wallpaper");
await advance(2500);
check("voice goal starts guiding + step 1", S.guiding && S.step === 1,
  "step=" + S.step + " goal=" + S.goal);
check("watcher armed after step 1", S.watcherState === "watching", S.watcherState);
check("step 1 spoken", spoken.some((t) => t.includes("Step one")));

patternMode = 2; // user does step 1: screen changes
await advance(6000);
check("screen change auto-advances to step 2", S.step === 2, "step=" + S.step);

lc.imStuck();
await advance(3000);
check("I'm stuck gives smaller step 3", S.step === 3 &&
  S.lastReply.includes("smaller step"), S.lastReply);

patternMode = 3;
await advance(7000);
check("error reader step 4 + chip", S.step === 4 && !!S.lastError &&
  lc.els.errorChip.textContent.includes("Error spotted"),
  lc.els.errorChip.textContent);

patternMode = 4;
await advance(7000);
check("off-track step 5 + chip", S.step === 5 && !!S.lastOffTrack &&
  lc.els.offTrackChip.textContent.includes("Off track"));

patternMode = 5;
await advance(7000);
check("done ends guidance", !S.guiding && S.step === 6, "step=" + S.step);
check("recap recorded all steps", S.recap.length === 6,
  "recap=" + S.recap.length);
check("recap HTML export has steps + goal",
  lc.recapHtml(S.goal, S.recap, "now").includes("Step 6") &&
  lc.recapHtml(S.goal, S.recap, "now").includes("wallpaper"));
check("recap text export", lc.recapText(S.goal, S.recap).includes("☑ Step 1"));

/* ---- nudge + Next ---- */
fetchQueue.push(reply("Only step: click Apply."),
                reply("Next step after your tap: click Save."));
patternMode = 6;
await lc.startGuiding("apply the theme");
await advance(2500);
check("restart step 1", S.guiding && S.step === 1);
await advance(27000); // no screen change
check("25s nudge shown + spoken",
  lc.els.guideStatus.textContent.includes("Still on step 1") &&
  spoken.some((t) => t.includes("Still on step 1")),
  lc.els.guideStatus.textContent);
lc.forceNextStep();
await advance(3000);
check("Next button forces step 2", S.step === 2, "step=" + S.step);

/* ---- brain error -> Retry, guidance stays alive ---- */
fetchQueue.push({ __status: 500 });
patternMode = 7;
await advance(7000);
check("brain error keeps guidance alive + Retry armed",
  S.guiding && S.retryAvailable && S.watcherState === "error",
  "guiding=" + S.guiding + " watcher=" + S.watcherState);
fetchQueue.push(reply("Recovered step: click Finish."));
lc.forceNextStep();
await advance(3000);
check("Retry recovers to next step", S.step === 3 && !S.retryAvailable,
  "step=" + S.step);

/* ---- wait -> one auto-recheck -> step ---- */
fetchQueue.push(reply("First: open Settings."),
  { reply: "", highlight: null, done: false, wait: true, expect: "",
    error: { detected: false, summary: "", fix: "" },
    off_track: { detected: false, opened: "", go_back: "" } },
  reply("Loaded now: click Display."));
patternMode = 1;
await lc.startGuiding("open display settings");
await advance(2500);
check("wait-test step 1", S.step === 1);
patternMode = 2;
await advance(6000); // change -> look -> wait
check("wait does not advance or kill guidance", S.guiding && S.step === 1);
await advance(12000); // recheck fires without new change
check("auto-recheck after wait gives step 2", S.step === 2, "step=" + S.step);
lc.stopGuiding();

console.log(`\n${pass} passed, ${fail} failed, ${fetchCalls} brain calls`);
process.exit(fail ? 1 : 0);
