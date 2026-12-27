# Live Coach — Web

The web version of Live Coach: share your screen in the browser, type one
goal, then just click. When the shared screen changes and settles, the coach
sends **one frame** to Gemini vision (through the visitor's own free AI
Studio key, stored only in their browser's `localStorage`) and replies with
the single next step — spoken aloud, shown in the Mica card, with a gold
highlight box over the preview.

**Floating coach panel:** sharing the whole screen and switching to the
app you're working in used to bury the coach tab — no way to type a goal
or read the next step. So the coach now pops out: **Open floating coach**
opens an always-on-top mini panel via Document Picture-in-Picture
(Chrome/Edge) that stays over any app. **The floating panel is the one
prompt panel** — goal input ("Walk me through this…") and the Ask box
live there, not duplicated on the main page (which keeps the big
preview, status, step display and Settings; a backup prompt box only
appears on the main page if the panel cannot open, e.g. popups blocked).
The panel shows the **live shared screen at the top with the gold
highlight drawn on it**, then Start/Stop guiding, big current step,
step badge, "🎯 Click: <button>" target chip, status pill, Speak
toggle, and Share/Pause/Stop. In PiP the preview is the same
`MediaStream` as the main page; the popup fallback cannot share a
stream across windows, so the main page sends it throttled frame
snapshots (~2fps, 480px JPEG) via `postMessage` — same device, same
origin, nothing stored. When nothing is shared the panel preview shows
a "Nothing shared yet" empty state, not a black void. It also tries to open automatically when sharing starts
(the share picker can consume the user gesture PiP needs; if refused, the
button pulses and one click opens it). Browsers without Document PiP get
the same panel as a `panel.html` popup synced by `postMessage`, with a
plain note if the popup is blocked. Either way the main page is the
single source of truth — the panel is a stateless remote control holding
no key. The gold highlight draws over both the main-page preview and
the panel's live preview, synced from one `showHighlight`. The floating panel
itself may be visible in a whole-screen share, so both system prompts
instruct the brain to ignore it (and not treat its text changing as a
user screen change). The desktop app excludes its panel from capture
entirely.

**Anti-mirror masking (entire-screen shares):** sharing the whole
screen captures the coach's own previews, which would recurse forever —
preview inside preview (the "multiple screens" bug). So previews are
canvas-rendered and the coach paints an opaque, labelled
"Live Coach panel hidden here" mask over its own UI regions (main
preview while the page is focused, the whole floating panel window).
The same masking is applied to change-detection thumbnails, popup
snapshots, and frames sent to Gemini, and the prompts tell the brain
to ignore the masked box. The picker prefers a single **Window**
(`displaySurface: "window"`, own tab excluded) — window sharing has
no loop and needs no mask; entire-screen shares show a clear note.
Oversized model highlights (>70% of the frame) are rejected — no giant
box, the target chip still names the button.

Honest web limits (also stated in the UI): a browser cannot detect clicks
outside the page or draw on the real desktop, so auto-guidance is driven by
**screen-change detection** (multi-region pixel diff + ~0.8s settle debounce +
2.5s cooldown + max-steps cap) and the highlight appears over the preview.
The Windows desktop app (`../app/`) adds real click detection and an
on-screen overlay.

**v7 Talk + Share fix (27 Dec 2026):** Sharjeel reported Talk dead in
the floating window and screen sharing not working. Root cause: the
PiP wiring referenced a `stop` button that no longer exists in the
panel markup and threw before Talk/Stuck/Next were wired (rendering
threw the same way). All panel refs are now guarded. Talk and Share
in the PiP/popup delegate to the main page — recognition, the mic
permission pre-flight (`getUserMedia`, released immediately) and
`getDisplayMedia` all run in the main-page context; listening state,
interim/final transcript (streamed into the goal box), share status
and exact errors (mic blocked / no speech / share denied) stream
back to the panel, never silent. If Chrome refuses a panel-triggered
share for lack of a main-tab gesture, the main tab is focused, the
Share button flashes, and the panel says to click Share there.
Options-object rejections fall back to a plain `{video:true}` call;
user cancels are not retried. Tests:
`node ../tests/talk-share-v7.mjs` (47 checks).

**v6 workflow fix (27 Dec 2026):** guidance no longer stalls after
step 1. Multi-region change detection (96x54 thumb, hot-cell diff,
coach-mask cells and clock corner excluded) catches small clicks like
toggles/dropdowns; watcher ticks come from a Web Worker + the PiP
window + the popup so Chrome tab-throttling can't freeze it while you
work in another app; changes during a brain call re-arm the next
look; a visible watcher status ("Watching your screen change…") with
a pulsing dot, a 25s "Still on step N?" nudge, an always-visible
**I did it — Next** button (becomes **Retry** after an error — errors
keep guidance alive), one auto-recheck after a `wait`, a 30s fetch
timeout and a busy watchdog. The floating panel is redesigned into
clean sections (screen / step card / goal / controls / footer) with
no text overlap at 360-480px. Full simulated workflow test:
`node ../tests/workflow-v6.mjs` (25 checks).

**v5 top-5 (27 Dec 2026):**

1. **Voice-in** — Talk buttons on the main page and in the floating
   panel (PiP + popup) use the Web Speech API
   (`SpeechRecognition`/`webkitSpeechRecognition`, Chrome/Edge) with a
   live interim transcript. "Walk me through X" sets goal X and starts
   guiding; "stop / pause / resume / I'm stuck" are commands; anything
   else is a manual Ask. The mic is a control, not a second prompt
   panel — the transcript routes into the same goal/Ask state, so the
   one-prompt-panel rule holds. Unsupported browsers get a plain
   message and typing still works. Honest note in the UI: the browser's
   speech service may process the audio to transcribe it; only the
   transcript text reaches the page and audio is never sent to Gemini.
2. **Step replay / recap** — every step (auto, Ask, I'm-stuck) is
   recorded with timestamp, text, target and a small **masked**
   thumbnail (320px JPEG from the same anti-mirror canvas path), shown
   as a checklist in the Session recap section on the main page (the
   panel's Recap button focuses it). Download a standalone HTML file,
   copy as text, or Clear session. Kept only in page memory until you
   export; closing the tab discards it. Capped at 40 steps.
3. **I'm stuck** — button on main + panel. Sends a zoomed crop
   (~2.2x) of the masked frame around the last highlight (or centre)
   plus goal and step history, with a dedicated prompt: smaller,
   simpler step or alternative route, never the previous instruction
   word for word. Highlight coords come back crop-relative and are
   mapped back to the full frame for the overlay.
4. **Error reader** — schema field `error {detected, summary, fix}` in
   the ask, auto and stuck prompts. Only clear error UI (dialog, red
   banner/text, "failed...") counts; unsure means `detected:false`. A
   red chip shows in panel + main and the fix is always spoken. An
   error breaks auto-guidance silence (never `wait` through an error).
5. **Undo / go-back** — schema field `off_track {detected, opened,
   go_back}` plus `expect` per step (history stores what the screen
   should look like after each step). If the next frame clearly shows
   something different was opened, the reply is enforced to the format
   "That opened X — go back (...), then ...", the back/close control
   is highlighted, and an amber chip shows in panel + main.

Demo mode returns the new fields too: Ask about an "error" or say you
clicked the "wrong" thing to see the chips without a key; I'm stuck
gives a demo smaller step. Schema stays backward compatible — old
replies without the new fields parse with safe defaults.

Without a key, **demo mode** walks a deterministic 3-step flow with
highlights so visitors see how it feels. Free key:
<https://aistudio.google.com/apikey> — paste it in Settings on the page.
The key stays in the browser, is sent only to Google, and there is no
Live Coach server. Default model: `gemini-3.5-flash-lite`.

## Stack

Plain static HTML/CSS/JS — zero dependencies, no build step, nothing to
install. Chosen over Vite/React/Tailwind because this is one page with no
routing or component reuse to justify a toolchain: static deploys instantly,
can't break on a dependency, and loads fast on slow connections.

Files: `index.html` (hero + app + privacy + floating-panel template),
`styles.css` (emerald/gold identity + panel styling), `app.js` (share,
change detection, Gemini calls, demo brain, voice, floating-panel
PiP/popup sync), `panel.html` + `panel.js` (popup fallback panel),
`favicon.svg`.

## Run locally

Screen sharing (`getDisplayMedia`) requires a secure context — `localhost`
counts, `file://` may not in every browser. Serve the folder:

```sh
cd web
python3 -m http.server 8000
# open http://localhost:8000
```

Any static server works (`npx serve .`, etc.). No env vars, no API keys in
code — each visitor brings their own key via Settings.

## Deploy (Vercel)

The repo root contains the desktop app too, so point Vercel at this folder:

| Setting | Value |
| --- | --- |
| Framework preset | **Other** (static) |
| Root Directory | `web` |
| Build Command | *(none / leave empty)* |
| Output Directory | `.` (the root directory itself) |
| Install Command | *(none)* |
| Environment variables | **None** — visitors use their own key, stored in their browser |

HTTPS on Vercel satisfies the secure-context requirement for screen
sharing. No serverless functions, no rewrites needed (single page).

## Privacy behaviour

- Capture only after explicit Share / Start guiding + the browser picker.
- Frames sent only on Ask, or while guiding when a change has settled —
  never continuous video; the preview never leaves the device.
- Nothing stored server-side (there is no server); frames live in memory
  for one request. The session recap (step text + small masked
  thumbnails) lives only in page memory until you download/copy it or
  clear the session.
- Voice-in uses the browser's speech recognition; the browser vendor's
  speech service may process the audio. Only transcript text reaches
  the page, and audio is never sent to Gemini. The mic only listens
  after you tap Talk, and stops on tap-again, Stop sharing, or when
  you finish speaking.
- Key in `localStorage` only, sent only to Google
  (`generativelanguage.googleapis.com`, `x-goog-api-key` header).
- Pause freezes guidance; Stop ends the share and clears stream tracks.
- Free-tier note: Google may use free-tier content to improve its
  products. Don't share passwords/banking while asking.

## Known limits

- Highlight coordinates are the model's estimate over the preview; the
  reply text is the source of truth.
- Change detection can miss very subtle changes (a small toggle) or fire
  on busy screens (video/animation) — settle debounce, cooldown, the
  model's `wait` reply, repeat suppression and the max-steps cap bound it.
  Manual Ask always works.
- Voice out uses the browser's `speechSynthesis`; available voices
  vary. Voice in needs Chrome/Edge (`SpeechRecognition`); Firefox and
  Safari get the graceful unsupported message. Recognition accuracy
  with app names/accents is a real-browser test.
- Error/off-track detection is the model's judgement over one frame,
  gated to clear evidence by prompt + schema sanitising — it can miss
  subtle errors or (rarely) flag a screen wrongly; the reply text and
  your own eyes stay the source of truth. I'm-stuck sends one zoomed
  crop frame to Gemini like any other guidance frame.
- Document Picture-in-Picture needs Chrome/Edge and a user gesture;
  other browsers get the popup panel (not always-on-top; its preview is
  ~2fps snapshots rather than live video), and popup blockers must allow
  this site — if the panel can't open at all, a backup prompt box
  appears on the main page so prompting still works. The panel is visible in whole-screen
  shares — it is masked out of previews and guidance frames (geometry
  estimated from window position/size, so exact mask alignment varies
  by browser/OS), and sharing a single window avoids it entirely.
- Screen sharing needs a desktop browser (Chrome/Edge/Firefox); mobile
  browsers generally can't share a screen this way.
