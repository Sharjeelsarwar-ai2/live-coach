# Changelog

All notable changes to Live Coach, newest first. Full design history
lives in [`PLAN.md`](PLAN.md).

## Web v7 — Talk + Share floating-panel fix (27 Dec 2026)

- **Talk dead in floating window — root cause:** PiP wiring referenced
  `refs.stop`, absent from the v6 panel markup, and threw before
  Speak/Talk/Stuck/Next/Stop-guiding/Recap got listeners; panel
  rendering threw at the same ref. All refs guarded now.
- **Talk delegates to the main page** (PiP + popup): recognition and
  a first-click mic permission pre-flight (`getUserMedia`, tracks
  stopped immediately) run in the main-page context; starting /
  listening state, interim+final transcript into the goal box, and
  exact errors (mic blocked with address-bar guidance, no speech,
  no mic, network) stream back to the panel. Tap Talk to start,
  tap again to stop; barge-in stops TTS; voice commands unchanged.
- **Screen sharing audit:** panel Share delegates to the main page;
  options-object rejections fall back to plain `{video:true}` (user
  cancel/deny never retried); preview explicitly played and attached
  to PiP; track-ended reason surfaced; concurrent picker guard. If
  Chrome needs the gesture in the main tab, the panel says "click
  Share screen in the main Live Coach tab", the tab is focused and
  the Share button flashes. Share status/errors show in panel+main,
  never silent.
- Cache-bust `v=20261227c`. Tests: `tests/talk-share-v7.mjs` 47/47
  (simulated PiP/popup/main message flow, mic + share success /
  denied / options-rejection / track-ended), workflow-v6 25/25,
  panel listening screenshots at 440/360.

## v0.7 / Web v6 — Workflow fix + panel redesign (27 Dec 2026)

- **No more stall after step 1** (Sharjeel: "it tells me step 1, then
  it do not responds after i do step one"). Web root causes: change
  threshold too high for small clicks, watcher timer throttled in the
  hidden main tab, changes during a brain call dropped, and
  wait/repeat/error stalling silently.
- **Web watcher rebuilt:** 96x54 multi-region diff (mask + clock
  corner excluded), ticks from a Web Worker + PiP window + popup,
  change-while-looking re-arm, visible watcher status with pulsing
  dot, 25s nudge, **I did it — Next / Retry** button, one auto-recheck
  after `wait`, errors keep guidance alive, 30s fetch timeout, busy
  watchdog. Honest copy: "I watch your screen change" (a browser
  can't see clicks outside the page).
- **Floating panel redesigned:** clean sections (screen preview /
  step card / goal+Ask / controls grid / footer), no overlap at
  360-480px, long steps scroll inside their card.
- **Desktop v0.7:** Next/Retry button, 25s nudge, brain errors keep
  guidance alive. Selftest 49/49.
- **Tests:** `tests/workflow-v6.mjs` — full simulated session
  (voice -> step 1 -> change -> step 2 -> stuck -> error ->
  off-track -> done -> recap, plus nudge/Next/retry/wait-recheck),
  25/25. Panel screenshots at 360/420/480, main at 1280/800/420.

## v0.6 / Web v5 — Top 5 features (27 Dec 2026)

- **Voice-in:** hold-to-talk on both platforms. Desktop records via
  Windows winmm (zero downloads; requirements still mss + Pillow)
  and transcribes with Gemini audio using your key; web uses the
  browser SpeechRecognition API (Chrome/Edge). "Walk me through X"
  fills the goal and starts guiding.
- **Step recap:** local checklist timeline with masked thumbnails,
  standalone HTML export, copy-as-text, clear session.
- **I'm stuck:** zoomed crop around the last highlight, simpler
  alternative step, never a verbatim repeat.
- **Error reader:** schema `error{detected,summary,fix}`; clear
  error UI only, red chip, fix spoken proactively.
- **Go-back awareness:** schema `off_track{detected,opened,go_back}`
  plus per-step `expect` in history; "That opened X — go back,
  then…" with back/close highlighted.
- Desktop selftest 48/48; web headless checks 98/98.

## v0.5 — Beautiful panel + auto-guidance (26 Dec 2026)

- **Guide-me mode:** type one goal, press Start guiding, then just
  click. A local click watcher + screen-change detector arm a check;
  when the screen settles, one frame + goal + step history go to
  Gemini, which returns the single next step — spoken, shown, and
  highlighted. `wait` stays silent, `done` finishes the session.
- Quota guards: 4s cooldown, repeat suppression, max auto steps per
  session (default 30), manual Ask suspends auto briefly, every auto
  call logged with its reason.
- Beautiful panel within tkinter: emerald-to-teal gradient header,
  coach avatar, pulsing status pill, gold GUIDE ME card with step
  counter and progress dots, rounded hover buttons.
- Selftest grows to 38/38 checks.

## v0.4 — UI/UX polish (26 Dec 2026)

- Panel, Settings, pop-out, and overlay excluded from Windows screen
  capture (`WDA_EXCLUDEFROMCAPTURE`) — no mirror-in-mirror.
- Bigger adaptive window with the preview as the hero, near-full-screen
  pop-out (Ctrl+F / double-click), thicker gold highlight with a
  readable label chip.
- Professional dark theme, status pill, tidy toolbar, big controls,
  session log hidden by default, keyboard shortcuts.
- Selftest 29/29. (v0.3 had just been verified working on Sharjeel's PC.)

## v0.3 — Real brain (26 Dec 2026)

- Real guidance via Gemini vision with your own free AI Studio key
  (Settings only, stored in local `config.json`), Mica's coaching
  prompt, one step at a time, never invent UI. MockBrain fallback
  without a key.
- Gold highlight on the preview plus a best-effort transparent
  click-through overlay on the real screen.
- Voice out via Windows System.Speech; Settings dialog with masked key
  field and Test key button; plain-language errors.
- Downloads unchanged: mss + Pillow only (~7 MB).

## v0.2.1 — Light build (26 Dec 2026)

- Replaced PyQt6 with stdlib tkinter after the 77.9 MB wheel kept
  failing to download; the app now needs mss + Pillow only (~7 MB).
- Continuous ~10 fps video-like **local** preview (auto-adapts
  10/5/2 fps), Start/Pause/Stop, monitor picker, always-on-top,
  session log. Local test passed on Sharjeel's PC.

## v0.2 — Continuous preview (22 Dec 2026)

- Capture worker thread with a moving, video-like preview; the coach
  receives the most recent frame on Ask, while significant-change
  frames are tracked separately. The preview stream never leaves the PC.

## v0.1 — First loop (Dec 2026)

- Screenshot + typed-question guidance MVP: capture a frame, get one
  step back in the panel, prove the loop end to end.
