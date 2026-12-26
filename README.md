# Live Coach

### A friend beside you, pointing at the exact button — one step at a time.

**Live Coach** watches your screen (only when you say so), understands
where you are, and guides you through unfamiliar apps and settings:
it speaks the next step aloud, shows it in a panel, and draws a gold
highlight around the exact button to click. You click. It sees the new
screen and gives you the next step — hands-free, no prompts to type.

> Built by [Muhammad Sharjeel Sarwar](https://github.com/Sharjeelsarwar-ai2)
> · Desktop **v0.6** · Web **v5** · Python + tkinter · Windows-first · MIT

---

## Screenshot

<!-- TODO(Sharjeel): drop a real screenshot of the v0.6 panel here as
     docs/screenshot.png, then uncomment the image line below.
     A real capture from your PC is better than any mockup. -->

<!-- ![Live Coach panel guiding a settings page](docs/screenshot.png) -->

_Screenshot coming soon — the v0.6 panel will be shown here at
`docs/screenshot.png`._

## What it does

Installing an app or opening settings you don't understand usually means
pausing a tutorial video and hunting for a button that may not even match
your version. Live Coach closes that loop on **your actual screen**:

1. You type **one goal** — e.g. *"Guide me through these settings"* or
   *"Help me create a new repo"*.
2. You press **✦ Start guiding**.
3. The coach looks at your screen and gives you **one step**, spoken
   aloud and highlighted on screen: *"Click Settings, top right — the
   gear icon."*
4. **You click.** The app notices the click, waits for the screen to
   settle, looks again, and gives you the next step automatically.
5. When the goal is visibly complete, it says so and stops.

It never touches your mouse or keyboard. You learn by doing; the coach
just points.

## Auto-guidance, explained

The hands-free loop is the heart of v0.5:

- **Local watching, not streaming.** A click watcher and a lightweight
  screen-change detector run entirely on your PC. The live preview
  (~10 fps, auto-adapting to 5/2 fps on slower machines) never leaves
  your computer.
- **One frame per settled step.** Only after you click *and* the screen
  settles (~1 second still) does the app send **one frame** — plus your
  goal and the steps so far — to the vision model, which returns the
  single next step with highlight coordinates.
- **Silence when there's nothing to say.** If the screen is loading,
  unchanged, or irrelevant, the coach waits quietly instead of nagging.
  The same instruction is never spoken twice in a row.
- **Quota guards.** A minimum 4-second gap between automatic calls, a
  per-session cap on auto steps (default 30, adjustable in Settings),
  and every automatic call logged with its reason — so hands-free never
  burns through a free tier by accident.
- **Manual Ask still works.** Type a question any time; auto-guidance
  pauses briefly so the two never talk over each other. Pause/Stop ends
  everything instantly.

## Features

- **Voice-in** — hold 🎙 Talk (desktop: hold F8 / Ctrl+Space; web:
  Chrome/Edge speech recognition) and say *"walk me through…"* —
  the goal fills itself and guiding starts. Desktop audio is
  transcribed by Google with your own key, only while you hold;
  web audio is handled by your browser's speech service and only
  the transcript text is used
- **Step recap** — every step is recorded locally with a masked
  thumbnail; export a standalone HTML checklist or copy as text.
  Nothing leaves your machine until you export
- **I'm stuck** — one tap sends a zoomed crop around the last
  highlight and gets a smaller, simpler alternative step — never
  the same instruction repeated
- **Error reader** — clear error dialogs are spotted proactively,
  explained in a red chip, and the fix is spoken
- **Go-back awareness** — click the wrong thing and the coach says
  *"That opened X — go back, then…"* with the back/close control
  highlighted
- **Guide-me mode** — one goal, then click-through hands-free guidance
  with spoken steps, a step counter, and progress dots
- **Gold highlight** — thick, labelled box on the live preview, a
  near-full-screen pop-out preview (Ctrl+F / double-click), and a
  best-effort transparent click-through overlay on your real screen
- **Voice out** — steps spoken with Windows' built-in speech
  (System.Speech, zero downloads), with a Speak toggle
- **Panel hidden from capture** — on Windows the coach panel, Settings,
  pop-out, and overlay are excluded from screen capture
  (`WDA_EXCLUDEFROMCAPTURE`), so there's no mirror-in-mirror and the
  model only ever sees your screen
- **Honest status** — a clear Not sharing / Sharing / Paused indicator;
  capture starts only on your explicit press
- **Beautiful, light panel** — emerald-to-teal gradient header, coach
  avatar, rounded buttons, big preview — built with stdlib tkinter, so
  the whole download is **mss + Pillow only (~7 MB)**
- **Works without a key** — a local MockBrain answers offline so you can
  try the panel before adding any API key
- **Plain-language errors** — quota, key, model, or connection problems
  are explained in the panel, never a crash

## Install & run (Windows)

You need Python 3.11+ from [python.org](https://www.python.org)
(with the `py` launcher and tkinter, both included by default).

**Option A — release zip (easiest)**

1. Download `live-coach-v0.6.zip` from the
   [Releases](../../releases) page and unzip it into a **fresh folder**,
   e.g. `E:\LiveCoach`.
2. Double-click `app\run.bat`. First run creates a virtual environment
   and installs the only two dependencies, **mss + Pillow** (~7 MB).

**Option B — from source**

```bat
git clone https://github.com/Sharjeelsarwar-ai2/live-coach.git
cd live-coach\app
py -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.py --selftest
python main.py
```

`--selftest` runs 38 headless checks (auto-guidance state machine,
highlight mapping, config handling, error mapping, and more) with no
API call and no key. Expect `38/38 checks passed`.

### Add your free Gemini key

The real brain is Gemini vision through **your own free-tier Google AI
Studio key** — a desktop app can't call a personal AI assistant as an
API, so the coaching style is baked into the system prompt instead:
one step at a time, exact UI labels from the frame, never invent a
button, say so if unsure.

1. Go to [aistudio.google.com/apikey](https://aistudio.google.com/apikey),
   sign in, and create/copy your API key.
2. Run Live Coach → **Settings** → paste the key → **Test key** →
   **Save**. The panel turns green: *"Real brain"*.

Paste the key **only** into the app's Settings — never into chat, code,
or this repo. It is stored only in `app/config.json` on your PC
(gitignored) and sent only to Google when you Ask or while guiding.

Default model: `gemini-3.5-flash-lite` (free tier, high daily quota).
You can switch models in Settings.

## Web version

> **Live demo:** https://live-coach-blond.vercel.app

The browser version lives in `web/` (plain static HTML/CSS/JS, zero
dependencies, deployed on Vercel with root directory `web`). Share your
screen, type one goal, and it guides from screen changes with spoken
steps and a gold highlight over the preview, through your own free
Gemini key stored only in your browser.

- **Floating coach panel** — press **Open floating coach** and the coach
  pops into a small always-on-top window (Document Picture-in-Picture,
  Chrome/Edge) that stays over any app. It is the **one prompt panel**:
  type "Walk me through this…", start guiding, and ask there — the main
  page keeps the big preview, status and Settings (a backup prompt box
  only appears there if the panel cannot open). The panel shows your
  **live shared screen with the gold highlight on it** above each step,
  so you see exactly what to click without returning to the tab. It
  tries to open automatically when sharing starts; browsers without
  Document PiP get the same panel as a synced popup (preview via ~2fps
  frame snapshots from the main page). The panel is a stateless remote
  control — the main page holds all state and the key.
- **Anti-mirror masking** — entire-screen shares would capture the
  coach's own previews recursively (preview inside preview), so
  previews are canvas-rendered with the coach's own UI painted over by
  a labelled "Live Coach panel hidden here" mask — in both previews,
  change-detection thumbnails, popup snapshots and Gemini frames. The
  picker prefers sharing a single Window (no loop, no mask needed);
  oversized model highlights (>70% of the frame) are rejected, with
  the target chip still naming the button.
- **Honest web limits** — no click detection outside the page and no
  drawing on the real desktop: change detection drives auto-guidance and
  the highlight sits over the preview on the main page and in the
  floating panel. The desktop app in `app/` remains the full-featured
  version: real click watching, on-screen overlay highlight, and a panel
  excluded from capture.

## Architecture

```mermaid
flowchart LR
    subgraph PC["Your PC (Windows)"]
        CAP["Capture (mss)<br/>local ~10 fps preview"]
        WATCH["Click watcher +<br/>screen-change detector"]
        PANEL["Coach panel (tkinter)<br/>preview, steps, controls"]
        OVER["Highlight overlay<br/>click-through, best effort"]
        TTS["Voice out<br/>Windows System.Speech"]
    end
    BRAIN["Gemini vision<br/>(your own free key)<br/>one step + highlight"]
    CAP --> PANEL
    WATCH -->|"settled click/change:<br/>ONE frame + goal + history"| BRAIN
    BRAIN -->|"next step / wait / done"| PANEL
    BRAIN --> OVER
    BRAIN --> TTS
```

- `app/main.py` — panel UI and session wiring. Capture/brain/speech
  threads never touch tkinter; the UI polls thread-safe holders.
- `app/coach/autoguide.py` — the hands-free state machine: settle
  detection, cooldown, repeat suppression, max-steps quota guard.
- `app/coach/capture.py` / `live.py` — screen capture, change
  detection, fps adaptation (10 → 5 → 2).
- `app/coach/gemini.py` — Gemini vision client (stdlib `urllib`, no
  extra downloads), coaching prompt, highlight coordinate mapping.
- `app/coach/brain.py` — offline MockBrain fallback (no key needed).
- `app/coach/voice.py` — Windows speech output.
- `app/coach/windowfx.py` — theme tokens and capture-exclusion.
- `app/coach/selftest.py` — the 38-check headless selftest.
- [`PLAN.md`](PLAN.md) — full plan, decisions, and version history.

## Privacy

Privacy is designed in, not bolted on:

- **Explicit start, every time.** Nothing is captured before you press
  Start / Start guiding. No background watching, ever.
- **The panel excludes itself from capture** (Windows 10 2004+), so
  frames contain your screen only — never the coach looking at itself.
- **Frames leave your PC only on Ask, or on a settled click/change
  while guiding** — one frame at a time, to Google's Gemini API, only
  if you've added a key. The live preview stream, the click watcher
  (position only, to ignore clicks on the panel itself), and MockBrain
  mode send nothing anywhere.
- **Your key stays local** in `app/config.json`, gitignored, never
  logged, never in this repo or any release zip.
- **Pause/Stop is instant** and kills auto-guidance; frames live in
  memory only and are dropped on Stop.
- Free-tier note: Google may use free-tier content to improve its
  products. Don't share screens showing passwords or banking while
  asking — pause first.

## Roadmap

- **v0.6 — Voice in:** push-to-talk microphone + speech-to-text, so you
  can say *"done"*, *"pause"*, *"stop"* and ask questions out loud —
  a fully hands-free session except your clicks.
- **Web version:** browser build in `web/`, deployed and linked above.
- **Octo integration:** Live Coach was deliberately built as a separate
  standalone app first. Only after it proves itself in daily use will
  it be integrated into Octo (Sharjeel's desktop assistant), reusing
  Octo's hearing, voice, and tray.
- **Later, maybe:** sensitive-window auto-pause, session summaries,
  per-window capture, and — only with per-action approval — assisted
  control. Guide-first, never auto-control, is the standing rule.

See [`CHANGELOG.md`](CHANGELOG.md) for how v0.1 grew into v0.6, and
[`PLAN.md`](PLAN.md) for the full design.

## License

[MIT](LICENSE) © 2026 Muhammad Sharjeel Sarwar
