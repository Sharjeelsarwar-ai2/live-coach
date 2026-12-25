# Live Coach — Full Plan & Architecture

**Date:** 22 Dec 2026 · **For:** Muhammad Sharjeel Sarwar · **Status:** Web version + GitHub deployment in progress (26 Dec 2026, Sharjeel approved) — desktop v0.5 below is the current release; a browser version (`web/`) is being built in parallel and will be added by the coordinator. v0.5 beautiful panel + AUTO-GUIDANCE built 26 Dec 2026 (Sharjeel: track live movement, click -> next step, no prompts; type one goal, Start guiding, app watches clicks/screen changes, settled frame + goal + step history to Gemini, wait stays silent, done finishes, 4s cooldown + max-steps quota guard + repeat suppression, canvas gradient header/avatar/rounded buttons/step dots; selftest 38/38 + Xvfb screenshots idle/guiding-step/done; real click detection + auto-step quality/latency/quota = his PC test). v0.4 UI/UX polish built 26 Dec 2026 after Sharjeel tested v0.3 REAL on his PC ("working perfectly" — coach correctly read his GitHub repos page) and asked for professional UI, a bigger shared-screen preview to see the highlighter clearly, and no coach panel inside the shared screen. v0.4: panel/settings/pop-out/overlay excluded from Windows capture (SetWindowDisplayAffinity WDA_EXCLUDEFROMCAPTURE, graceful fallback), preview is the hero (760x940 adaptive window, Ctrl+F/double-click pop-out, thicker highlight + readable label chip), status pill (grey/red-pulse/amber), tidy toolbar, big controls, log hidden by default, shortcuts in footer. Selftest 29/29 + Xvfb GUI smoke with screenshots. Capture exclusion + real highlight visibility are his PC test. Voice-IN is next (v0.6); Octo integration only after the real version proves itself. History: v0.3 real brain = Gemini vision via his own free AI Studio key (a desktop app cannot literally call Mica as an API), Mica coaching prompt, highlight + overlay, SAPI voice out, MockBrain fallback; v0.2.1 local test passed on his PC. History: v0.2.1 LIGHT replaced PyQt6 with stdlib tkinter after the 77.9 MB wheel kept cutting at ~32 MB; downloads mss+Pillow only (~7 MB).

## Key decisions (summary)

1. **Guide-first, never auto-control in v1.** The app watches and talks; Sharjeel clicks. Mouse/keyboard control is a later, optional phase with per-action approval (like Octo v2.6 already does).
2. **Build as a SEPARATE standalone app first; integrate into Octo only later.** (Sharjeel's explicit direction, 22 Dec 2026, superseding the original Octo Coach Mode recommendation.) He tests Live Coach locally and verifies every requirement standalone; only after that do we integrate it into Octo, reusing Octo's hearing/voice/tray then. Until integration, Live Coach is its own Python app (tkinter panel since v0.2.1 light, see decision 3) with its own venv on E drive, and no Octo code is touched.
3. **Python for the PC app; panel UI = stdlib tkinter since v0.2.1 light (26 Dec 2026).** Originally PyQt6 (transparent always-on-top click-through windows are native Qt), but its 77.9 MB wheel would not download on Sharjeel's connection (cut at ~32 MB repeatedly), so the panel moved to tkinter, which ships with Python — zero UI download, mss+Pillow only (~7 MB). Revisit the toolkit at the highlight-overlay phase, where transparent click-through is tkinter's weak spot. No Chromium (Electron) eating RAM/disk, no Rust toolchain (Tauri). Install lives on **E drive**; C drive is full.
4. **Local preview is video-like; the bridge is not.** (Sharjeel, 22 Dec 2026: "everything moving screen like video, so that as i move it sees and tells next on asking".) The panel preview captures continuously at ~10 fps locally (auto-dropping to 5/2 fps if the EliteBook cannot keep up) so he sees exactly what Mica would see, moving as he moves. That stream never leaves the PC. The coach/bridge still gets single frames only: the most recent frame at Ask time, plus significant-change frames. Never 10 fps over the network — bandwidth, cost, and latency stay low.
5. **The brain decides; the app is eyes/ears/mouth.** Originally Mica herself, but a desktop app cannot call Mica as an API (verified direction 26 Dec 2026), so v0.3's brain is Gemini vision with Mica's coaching prompt via Sharjeel's own free key. The app never decides guidance itself; it only captures, speaks, listens, and draws what the brain tells it to draw. A future Mica relay remains a stub, not a claim.
6. **Privacy by design:** sharing starts only on explicit press, a visible "Mica can see your screen" indicator is always on during a session, pause/stop is one click or one word, sensitive windows (password managers, banking, private browsing) are excluded or auto-paused, and frames are not stored after the session unless Sharjeel asks.
7. **Honest latency: ~2–4 seconds per step.** Fine for installing apps and settings guidance. Not for gaming or anything needing reflexes.

---

## 1. Vision

Sharjeel installs an app, opens settings he doesn't understand, and says: *"Mica, guide me."* A small Coach panel appears. Mica sees his actual screen, speaks the next step ("Click Settings, top right — the gear icon, I've highlighted it"), draws a glowing box around the exact button, waits while he clicks, sees the new screen, and continues. One step at a time, in his language, at his pace, until the job is done. He learns by doing; Mica never touches his mouse.

This is the difference between reading a tutorial and having a friend sitting beside you pointing at the screen.

**Non-goals (v1):** no autonomous clicking/typing, no background watching, no recording library, no multi-user/product launch. This is Sharjeel's personal coach first.

## 2. User flow (one session, step by step)

1. **Start.** Sharjeel presses the Coach button in Octo (or says "Hey Octo, coach mode" / a global hotkey, e.g. Ctrl+Alt+M). A picker asks: *full screen* or *one window*? Default: the currently focused window (least exposure).
2. **Consent + indicator.** Panel shows: "Mica can see: [window name]. [Pause] [Stop]" with a persistent colored border/dot while sharing. Nothing is captured before this press.
3. **Ask.** He talks (push-to-talk or wake word) or types: "I installed Docker, I don't know these settings, guide me."
4. **First look.** App captures a frame, sends frame + transcript to Mica. Mica replies with (a) spoken guidance text, (b) optionally a highlight box (x, y, w, h) + label, (c) what to watch for next.
5. **Guide.** App speaks the step, draws the highlight overlay (click-through, so it never blocks his click), shows the same text in the panel for re-reading.
6. **He acts.** He clicks/types. App detects screen change (frame diff) or he says "done" / presses "Next".
7. **Loop.** New frame → Mica checks: did the expected screen appear? If yes, next step. If no (wrong click, error dialog), Mica says what it sees and how to get back. No blame, just reroute.
8. **Pause anytime.** "Pause" button/word or switching to an excluded window auto-pauses capture; panel shows "Paused — Mica can't see your screen."
9. **End.** "Stop" / closing the panel ends capture immediately, clears session frames, and Mica gives a 2–3 line summary of what was set up (optionally saved as a note if he asks).

**Failure behaviour:** if the connection drops, the panel says so plainly, keeps the last instruction visible, and offers Retry. It never silently keeps capturing.

## 3. Architecture

```mermaid
flowchart LR
    subgraph PC["Sharjeel's PC (Windows 11, 8GB RAM) — Octo Coach Mode"]
        CAP["Capture module<br/>window/screen frames<br/>on change, downscale+JPEG"]
        MIC["Voice in<br/>Vosk / faster-whisper<br/>(reuse Octo)"]
        PANEL["Coach panel (PyQt6)<br/>indicator, pause/stop,<br/>step text"]
        OVER["Highlight overlay<br/>transparent, click-through<br/>box + arrow + label"]
        TTS["Voice out<br/>System.Speech / pyttsx3<br/>(reuse Octo)"]
        WS["Session client<br/>WebSocket, reconnect,<br/>frame diff + throttle"]
        CAP --> WS
        MIC --> WS
        WS --> PANEL
        WS --> OVER
        WS --> TTS
    end
    subgraph BACK["Small backend (relay + session state)"]
        RELAY["WebSocket server<br/>auth token, session state,<br/>frame/transcript queue"]
    end
    subgraph BRAIN["Mica (Muse)"]
        MICA["Vision + reasoning<br/>next step, highlight coords,<br/>safety judgement"]
    end
    WS <-->|"TLS WebSocket<br/>frames up, instructions down"| RELAY
    RELAY <--> MICA
```

**ASCII view of one guidance step:**

```
Sharjeel clicks ──► screen changes ──► capture frame (JPEG, ~1280px wide)
      ▲                                        │
      │                                        ▼
 highlight drawn ◄── overlay cmd ◄── Mica sees frame + hears question
      ▲                                        │
      └──── voice speaks step ◄── instruction text + box coords
```

### How frames, audio, and commands flow

- **Up (PC → Mica):** JPEG frames (only on meaningful change, on "done", or on Mica's request), voice transcripts (text, not raw audio, when local STT is used), session events (paused, window switched, stop).
- **Down (Mica → PC):** instruction text (spoken + shown), highlight command `{x, y, w, h, label}` in normalized 0–1000 coordinates, state commands (pause capture, request fresh frame, end session).
- **Transport:** one persistent WebSocket (TLS) to a small backend that relays to Mica and holds session state. WebSocket fits because both sides initiate messages (frames up whenever screen changes; instructions down whenever Mica replies). Plain HTTPS polling is the fallback if WebSocket hosting is awkward, at the cost of latency.

**Open integration question (must verify before building):** exactly how the backend hands frames/transcripts to Mica and receives instructions back inside Muse's runtime. The plan assumes a small relay service + a Mica-side session handler; the concrete mechanism (connector, scheduled watcher, or chat-bridged session) is decision #1 in §10. The PC app design does not change either way — only the relay's other end does.

## 4. Component breakdown

### 4.1 Capture module (new)
- **Options researched:**
  - **Windows Graphics Capture (WGC):** modern WinRT API (Win10 1803+), captures a specific window or monitor including GPU/DWM content, system picker + yellow capture border (border can be suppressed on Win11 21H2+). Python binding: `windows-capture` (Rust-backed). Best fit for "share this one window."
  - **DXGI Desktop Duplication:** fastest, GPU framebuffer, but whole monitor only, no per-window, more edge cases (rotation, mode changes). Overkill for 1 frame per step.
  - **mss / PIL ImageGrab (GDI BitBlt):** simplest, zero exotic deps, full-screen or region screenshots. Can't cleanly capture an occluded window; fine when capturing what's visible. Good MVP choice.
- **Recommendation:** MVP with **mss** (region = chosen window's rectangle, or full screen), upgrade path to **windows-capture/WGC** in v0.4+ for true per-window capture. **v0.2 capture model:** worker thread grabs continuously at ~10 fps for the local preview (reused mss instance, BILINEAR downscale, latest-frame-wins, no queueing; FpsAdapter steps 10→5→2 if capture cost stays over budget — the CPU tradeoff on his 8GB EliteBook). Coach gets the latest frame on Ask; bridge slot updates only on significant change (32x32 thumbnail diff). Downscale to max ~1280px wide, JPEG quality ~70 — text stays readable, frame stays small (tens of KB, not MBs).
- **Exclude the Coach panel/overlay itself** from frames where possible (capture region excludes panel; overlay is click-through and can be hidden for the capture instant) so Mica doesn't see its own highlight and get confused.

### 4.2 Highlight overlay (new)
- Full-screen transparent, always-on-top, **click-through** PyQt6 window (`Qt.FramelessWindowHint`, `WA_TranslucentBackground`, `WA_TransparentForMouseEvents`, plus Win32 `WS_EX_TRANSPARENT | WS_EX_LAYERED` via ctypes if Qt flags alone aren't enough).
- Draws: rounded rectangle glow around target, small label ("Click here"), optional arrow. Fades/pulses gently; disappears on next frame/step or after timeout.
- **Coordinate mapping (the fiddly part):** Mica returns box in normalized 0–1000 coords relative to the captured frame. App maps: `screen_x = capture_left + (x/1000) * capture_width`, same for y — in **physical pixels**. Pitfalls: Windows DPI scaling (125%/150% on laptops) makes Qt logical coords ≠ physical pixels; multi-monitor offsets (negative coordinates); window moved/resized between frame and highlight. Mitigations: make the app DPI-aware (`SetProcessDpiAwarenessContext` per-monitor v2), capture and overlay both in physical pixels, re-check window rect before drawing, expire highlights after a few seconds or on window move.
- **Grounding honesty:** Mica estimates box coords from the screenshot; small icons can be off by some pixels. Mitigation: generous box padding, label text naming the element ("the gear icon, top right") so voice+box agree, and a "not there?" voice correction loop. Never pretend pixel-perfect.

### 4.3 Voice in (reuse Octo)
- Octo already: Vosk small model offline + optional faster-whisper tiny, wake word, 16kHz mono pipeline. Reuse as-is for MVP.
- Upgrade option: faster-whisper `base`/`small` int8 on CPU for better accuracy with Sharjeel's accent and app names (research: small int8 transcribes short utterances in ~1s on modern desktop CPU; on the EliteBook expect slower — measure, don't assume). Model files on E drive.
- Push-to-talk button in panel as reliable fallback; typed input always available. Barge-in: speaking while Mica talks stops TTS (Octo already mutes mic during speech to avoid self-hearing; keep that, add interrupt button).

### 4.4 Voice out (reuse Octo)
- Octo chain: System.Speech (PowerShell) first, pyttsx3 fallback, hard timeouts. Known: pyttsx3 hangs on Sharjeel's PC, hence order. Reuse.
- Nicer voice later (optional): edge-tts (online, natural voices, needs internet — session already needs internet for Mica) or Gemini TTS (Octo v2.7 idea, on hold). Decide by ear in v0.3 (voice loop); keep System.Speech as offline fallback.

### 4.5 Transport / session client (new)
- WebSocket client (`websockets` lib) with: auth token (per-install secret, stored in Windows Credential Manager or `.env` on E drive — never in code/repo), heartbeat, auto-reconnect with backoff, outbound queue (latest frame wins; drop stale frames), inbound command dispatch (speak / highlight / pause / request-frame / end).
- Message envelope: `{type, session_id, ts, payload}`; frames as base64 JPEG in JSON for MVP simplicity (fine at our frame rate/size), binary frames later if needed.

### 4.6 Backend relay (new, small)
- Tiny WebSocket server (Python/FastAPI or Node) that: authenticates the PC app, holds session state (goal, step history, last frame metadata), forwards frames/transcripts to Mica, forwards instructions back. No frame storage by default (in-memory only, dropped at session end).
- Hosting: wherever Mica-side integration lands (§10 decision). Keep it boring and small; this is a relay, not a product backend.

### 4.7 Brain / Mica side
- Receives: session goal, transcript, latest frame (+ previous frame for change context), step history.
- Returns structured instruction: `{say: "...", highlight: {x,y,w,h,label} | null, expect: "settings page with toggles", done: false}`.
- Rules for Mica: one step at a time; name the element in words AND box it; verify expected screen before advancing; if unsure what it sees, say so and ask for a fresh frame or a description; never instruct destructive/irreversible actions (delete, format, pay, send) without explicit confirmation from Sharjeel; warn before admin/UAC prompts and anything touching credentials.

### 4.8 Session state
- States: `idle → picking → sharing ⇄ paused → ended` (+ `reconnecting`). Panel always reflects state truthfully; capture only in `sharing`.
- Step history kept in session (goal, steps given, frames seen count) so Mica doesn't repeat itself; discarded at end unless Sharjeel asks to save a summary note.

## 5. Tech stack recommendation

| Layer | Choice | Why | Alternatives considered |
|---|---|---|---|
| PC app | **Python 3.11+ + PyQt6** (extend Octo) | Already installed/tested; native transparent click-through overlay; tray/pop-up exist; fastest for Mica+Sharjeel to iterate | Tauri (small installer, WebView2 — but Rust learning curve, WebView2 processes still eat RAM); Electron (ships Chromium ~150MB+, RAM-heavy on 8GB, C drive full — rejected) |
| Capture | **mss** MVP → **windows-capture (WGC)** later | mss: simple region grabs today; WGC: true per-window + picker + consent border | DXGI duplication (monitor-only, overkill); PIL ImageGrab (slowest, fallback only) |
| Voice in | **Vosk / faster-whisper** (Octo reuse) | Offline, private, already working | Cloud STT APIs (accuracy up, privacy/cost down — only if local accuracy fails him) |
| Voice out | **System.Speech → pyttsx3** (Octo reuse); edge-tts optional | Works today on his PC, offline fallback | Gemini TTS (nicer, online, was Octo v2.7 hold) |
| Transport | **WebSocket (TLS)** via `websockets` | Both sides push; low latency; simple | HTTPS polling (simpler hosting, +latency); WebRTC (video-grade, unnecessary complexity: preview video is local, bridge sends single frames) |
| Backend | **Small Python relay** (FastAPI/websockets) | Same language as app; tiny surface | Node (fine too; Python keeps one stack) |
| Packaging | Run from **E drive** venv + `.bat` launcher (like Octo); PyInstaller later if wanted | C drive full; no installer needed for personal use | MSIX/installer (polish phase only) |

**Resource budget on his EliteBook (8GB):** Octo already runs there; Coach adds capture (bursty, small), overlay (negligible), WebSocket (negligible). Biggest cost is STT model if upgraded to whisper-small — measure RAM/latency on his machine before committing. No Electron/Chromium anywhere in the design, deliberately.

## 6. Privacy & safety model

- **Explicit start, every time.** No capture before he presses Coach and picks a window/screen. No background watching, ever, in any phase.
- **Visible indicator.** Persistent panel + colored border/dot: "Mica can see your screen" vs "Paused". If the indicator isn't showing, capture isn't happening — and vice versa.
- **Pause/stop instantly.** Button, hotkey, or voice ("pause", "stop coaching"). Stop ends capture immediately and drops session frames.
- **Sensitive-window protection.** Denylist (password managers, banking/finance sites, private/incognito windows, credential prompts): auto-pause + panel warning when such a window is focused. He can override per session, consciously, never silently.
- **Least exposure default.** Default share = one window, not full screen. Frames downscaled; the ~10 fps preview stream is local only and never transmitted; bridge sends latest-on-ask + on-change frames only; not stored server-side after session; no training use.
- **Secrets hygiene.** Auth token never in code/chat/repo. Mica never asks him to type passwords while sharing; if a password field appears, Mica tells him to pause first.
- **Action safety.** v1: Mica only advises. Any future control phase: per-action approval exactly like Octo v2.6 ("Shall I click X? Say yes or cancel"), destructive actions double-confirmed, full action log.
- **Honesty.** Mica says when it can't see clearly, when a highlight is approximate, and when a step is risky/irreversible. No fake confidence.

## 7. Latency budget (per step, target 2–4s)

| Stage | Budget | Notes |
|---|---|---|
| Screen change detect + capture + JPEG | ~0.2–0.5s | mss region grab + downscale; diff check cheap |
| Upload frame (tens of KB) | ~0.1–0.5s | Depends on his connection; latest-frame-wins queue |
| STT (if he spoke) | ~0.3–1.5s | Vosk streaming partials fast; whisper-small slower, measure |
| Mica vision + reasoning | ~1–2s | The dominant cost; one step, structured reply |
| Download + TTS start | ~0.3–0.8s | System.Speech starts fast; edge-tts adds network |
| **Total felt** | **~2–4s** | Acceptable for guidance; panel shows "Mica is looking…" so silence never feels broken |

Tricks: send frame while he's still finishing speaking; stream TTS sentence-by-sentence; show step text instantly, voice follows.

## 8. Phased roadmap

### v0.1 — Screenshot + chat guidance (MVP, prove the loop)
- Coach button in Octo, window/screen pick (mss region), indicator + pause/stop.
- Typed questions (voice later), frames on change + "done" button.
- Relay + Mica replies as panel text (no voice, no overlay yet).
- **Done when:** Sharjeel completes one real settings task guided only by panel text.

### v0.2 — Continuous video-like preview (built 22 Dec 2026, local test)
- Capture worker thread at ~10 fps, preview moves like video as he moves; measured-fps status; FpsAdapter auto-drops 10→5→2 to protect CPU/UI.
- Coach receives most recent frame on Ask (MockBrain reply shows its timestamp/age); significant-change bridge slot tracked separately; preview stream local only.
- **Done when:** on his PC, moving a window moves the preview smoothly, Ask replies carry a fresh-frame timestamp, and CPU stays acceptable at the fps shown.

### v0.3 — REAL brain (built 26 Dec 2026)
- Honest route: no Mica API exists for a desktop app, so Gemini vision via Sharjeel's own free AI Studio key (Settings, local config.json only, sent only to Google), Mica coaching system prompt, one step at a time, never invent UI. Default gemini-3.5-flash-lite (free, high daily quota); stdlib urllib, no new downloads. MockBrain fallback without a key.
- Highlight JSON coords: gold box on preview (reliable) + transparent click-through overlay attempt on the real screen (best effort, auto-clear 15s). Voice OUT via Windows System.Speech (zero deps), Speak toggle.
- **Done when:** Sharjeel completes one real settings task guided by real replies + highlights + voice on his PC.

### v0.4 — UI/UX polish (built 26 Dec 2026)
- Panel excluded from capture (WDA_EXCLUDEFROMCAPTURE on panel/settings/pop-out/overlay; fallback log line if Windows refuses) — no recursive mirror, Gemini frame is only his screen.
- Preview hero: bigger adaptive window, dominant preview area, pop-out big preview (Ctrl+F / double-click), thicker gold highlight with dark halo + large label chip, overlay box thickened.
- Professional dark theme on constrained spacing/type tokens (coach/windowfx.py), status pill, toolbar card, big Start/Pause/Stop, readable coach reply, prominent Ask + Thinking progress, session log hidden by default (Ctrl+L), shortcuts footer + tooltips.
- **Done when:** on his PC the preview shows no coach panel, highlight is clearly visible big, and the panel feels professional/usable.

### v0.5 — Beautiful panel + AUTO-GUIDANCE (built 26 Dec 2026)
- Guide me mode: one goal typed once, Start guiding, then hands-free. Click watcher (GetAsyncKeyState polled in capture thread, panel clicks ignored) + frame-to-frame screen-change detection arm a check; ~1s settle -> one frame + goal + step history to Gemini auto prompt ({reply, highlight, done, wait}); wait = silent + backoff, done = finish, exact repeat never spoken twice, near-repeat once. Guards: 4s cooldown, max auto steps/session (default 30, Settings), manual Ask suspends auto 12s, Pause/Stop kills instantly, every auto call logged with reason.
- Beautiful panel within tkinter: emerald->teal canvas gradient header, gold-ring coach avatar, pulsing status pill, gold GUIDE ME card (goal entry, Start/Stop guiding, Step badge, progress dots, watching/looking status), rounded hover/press buttons, Mica coach card, preview status strip, big preview + pop-out kept, panel capture-exclusion kept.
- Selftest 38/38 (auto state machine, click watcher fakes, guide parse/prompt/mock); Xvfb GUI smoke screenshots idle / guiding step+highlight / done viewed, clipping bugs fixed.
- **Done when:** on his PC he clicks through a real settings task hands-free, steps arrive correctly after each click, no nagging/repeats, quota use acceptable.

### v0.6 — Voice in (next)
- Push-to-talk mic + STT (small/offline preferred given his connection; evaluate Vosk vs whisper small), "done / pause / stop" voice commands, barge-in.
- Harden overlay/DPI if v0.3 PC test shows misses; per-window capture (WGC) if mss region proves fragile.
- **Done when:** a full session hands-free except his clicks.

### v1.0 — Polish
- Sensitive-window auto-pause, session summary note, reconnect robustness, settings (voice choice, frame quality, hotkey), E-drive packaging/launcher, diagnostics log like Octo's.
- **Done when:** he reaches for it unprompted for a real install.

### Later (optional, separate decision)
- **Assisted control:** Mica proposes a click/type, Sharjeel approves per action (Octo v2.6 pattern), action log, instant kill switch. Only after v1.0 trust is earned. Freefall/Jiwa lessons apply: unsigned screen-control tools are powerful and risky — ours stays approval-gated and open to his inspection.

## 9. Risks & open questions

1. **Mica-side integration mechanism** — how frames reach Mica and instructions return within Muse's runtime. Biggest unknown; verify first, it shapes the relay.
2. **Highlight grounding accuracy** — vision-estimated coords can miss small targets. Mitigations in §4.2; measure on real apps in v0.4.
3. **DPI/multi-monitor coords** — classic Windows trap; test at his exact scaling early (spike in v0.1 even before overlay: log capture rect vs window rect).
4. **STT accuracy** with app names/settings terms and his accent — Vosk small may struggle; whisper upgrade path ready, measure on his PC.
5. **Octo v2.6 own-PC test still pending** — Coach builds on Octo; confirm Octo base is healthy on his machine before stacking features.
6. **C drive full** — everything (venv, models, logs) on E drive; check E space before whisper model downloads.
7. **Connection quality** — frames are small, but a flaky link still stalls steps; reconnect + "last instruction stays visible" covers it.
8. **Scope creep toward control** — keep v1 guide-only; control is a separate, explicit decision.

## 10. Decisions Sharjeel needs to make

1. **Integration route:** approve Mica verifying/building the relay-to-Mica bridge first (spike), before PC app work.
2. **Octo extension vs separate app:** recommendation is Octo Coach Mode; confirm he's happy growing Octo.
3. **Default share:** one window (recommended) vs full screen.
4. **Voice:** keep Octo's current voice, or try edge-tts/Gemini TTS for a more natural coach voice in v0.3.
5. **Hotkey + wake phrase:** e.g. Ctrl+Alt+M and "coach mode" — his pick.
6. **First real test task:** which app/settings should v0.1 prove itself on? (Docker settings is a natural candidate.)
7. **Later control:** park it until v1.0, or plan approval-gated control from the start?

---

*Research notes (22 Dec 2026): WGC vs DXGI vs GDI capture layers and `windows-capture` Python binding; Electron vs Tauri overlay/memory tradeoffs (Electron ships Chromium, Tauri uses WebView2 but still spawns its processes; PySide6/PyQt overlay is a solved path with bundled-runtime size cost); faster-whisper small/base int8 CPU STT and Vosk as offline fallback. No prices or benchmarks are claimed for Sharjeel's machine — latency/RAM figures above are budgets to measure on his EliteBook, not promises.*
