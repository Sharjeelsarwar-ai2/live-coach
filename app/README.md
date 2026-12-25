# Live Coach v0.5 — beautiful panel + AUTO-GUIDANCE (hands-free)

Separate from Octo (Sharjeel's direction, 22 Dec 2026). v0.3 REAL
**worked perfectly on Sharjeel's PC 26 Dec 2026**. He then asked for a
more beautiful/professional panel and true hands-free guidance: *"it
should track the live movement on the screen, like it is guiding me
through the whole process, as i click on one button, it could see and
tell me next step, without needing me to enter prompt"*. v0.5 is
exactly that.

## What's new in v0.5 — Guide me (auto-guidance)

1. Type **one goal** in the gold GUIDE ME card (e.g. "Guide me through
   these settings" or "Help me create a new repo").
2. Press **✦ Start guiding** (Ctrl+G). Sharing starts automatically.
3. **Then just click.** No more prompts. The app watches locally: your
   mouse clicks (Windows click watcher) and screen changes arm a
   check; when the screen settles (~1 second still), ONE frame + your
   goal + the steps so far go to Gemini, which replies with the single
   next step — spoken aloud, shown in the Mica card, with the gold
   highlight on the exact button.
4. If the screen hasn't changed / is loading / is irrelevant, the
   coach stays silent (`wait`) instead of nagging or repeating itself.
   When the goal is visibly complete it says so and stops guiding.
5. **Stop guiding** button, Pause, or Stop ends it instantly. Manual
   **Ask** still works anytime (auto pauses briefly so they never
   talk over each other).

Quota guards, so hands-free never burns your free tier: minimum 4s
between auto calls, frames sent only on settled click/change (never
continuous video), the same instruction is never spoken twice in a
row, and a **max auto steps** cap per session (default 30, changeable
in Settings). Each auto step is one Gemini call; the default
flash-lite model has a high free daily quota, but a long guiding
session still counts — the session log (Ctrl+L) shows every auto call
and its reason (click / screen change).

**Beautiful panel:** emerald-to-teal gradient header with coach
avatar and pulsing status pill, gold GUIDE ME card with step counter
and progress dots, rounded hover buttons, Mica coach card, big live
preview with status strip. Same light download.

## Honest architecture (read this first)

A desktop app **cannot literally call Mica** (this Muse) as an API —
there is no such endpoint. So the real brain is **Gemini vision**
through **your own free-tier Google AI Studio API key**, with Mica's
coaching style baked into the system prompt: one step at a time, exact
UI labels from the frame, never invent a button, ask if unsure, short
replies. You create the key yourself, paste it into **Settings**, and it
is stored only in `config.json` on your PC — never in this zip, never
logged, sent only to Google when you press Ask, or on a settled click/screen-change while guiding. Without a key,
MockBrain still answers locally exactly like v0.2.1.

Default model: **`gemini-3.5-flash-lite`** (free tier, high daily quota
— hundreds of asks/day). `gemini-3-flash-preview` is smarter but only
~20 free asks/day; you can switch in Settings for a short session.
Free-tier note: Google may use free-tier content to improve its
products, and limits are per project and reset daily (Pacific). Don't
share screens with passwords/banking while asking.

## What's new in v0.4 (still here)

- **Panel hidden from capture:** on Windows the coach panel, Settings
  dialog, big-preview pop-out and highlight overlay are excluded from
  screen capture (`SetWindowDisplayAffinity` /
  `WDA_EXCLUDEFROMCAPTURE`). No more recursive mirror in the preview,
  and the frame sent to Gemini is only your screen. If Windows ever
  refuses (older than Windows 10 2004), the session log says so and
  everything else works as before.
- **Big preview:** window opens bigger (760x940, adapts to your
  screen), preview is the dominant area, and **⛶ Big preview**
  (or double-click the preview, or Ctrl+F) pops it out near
  full-screen so you can clearly see where the highlighter points.
  Esc / double-click closes the pop-out.
- **Clearer highlighter:** thicker gold box with a dark halo and a
  large readable label chip, on the preview, pop-out and real-screen
  overlay alike.
- **Professional UI:** clean dark theme, status pill (grey Not
  sharing / pulsing red Sharing / amber Paused), tidy toolbar
  (monitor, Always on top, Speak, Log, Settings), big
  ▶ Start / ❚❚ Pause / ■ Stop buttons, readable coach reply,
  prominent Ask box with a Thinking progress bar, session log hidden
  by default (Log button or Ctrl+L).
- **Shortcuts:** Enter ask • Ctrl+P pause/resume • Ctrl+S start/stop
  • Ctrl+F big preview • Ctrl+L log • Esc clear highlight.

## What's new in v0.3 (still here)

- **Real guidance:** Ask sends the single most recent frame + your
  question + last few turns (text only) to Gemini; reply is one step.
- **Highlight:** the coach can point — gold box + label drawn on the
  preview (reliable) and attempted as a transparent click-through
  overlay on your real screen (best effort on Windows; if it ever
  misbehaves it auto-clears in 15s, and Pause/Stop/new Ask clears it).
- **Voice out:** replies are spoken with Windows' built-in speech
  (System.Speech — zero downloads). **Speak** toggle on by default;
  Pause/Stop/new Ask stops speech. If voice is unavailable, text only.
- **Settings dialog:** masked key field, model field, **Test key**
  button (tiny request), Save → local `config.json` (gitignored).
- **Plain-language errors:** quota used up, key rejected, model not
  found, connection cut — shown in the coach area, never a crash.
  Just press Ask again.
- **Preview scales** to the panel width when you resize/maximise
  (v0.2.1 showed a small preview in a maximised window).
- Downloads unchanged: **mss + Pillow only, ~7 MB** (Gemini via stdlib
  `urllib`, UI is stdlib tkinter — the ~78 MB wheel problem stays gone).

Kept from v0.2.1: continuous ~10 fps video-like **local** preview
(auto-adapts 10/5/2, measured fps shown, latest frame wins, never
queued), Start/Pause/Stop, red indicator, monitor picker, always-on-top
toggle, session log. The 10 fps stream never leaves your PC; only the
one frame at Ask time goes to Google (and only with a key set).

## Get your free key (2 minutes, do this yourself)

1. Go to **aistudio.google.com/apikey** and sign in with your Google
   account, accept the terms. New accounts get a default project + key
   created automatically; or click **Create API key**.
2. Copy the key. **Never paste it in chat** (not to Mica, not anywhere)
   — it goes only into the app's Settings.
3. Run Live Coach → **Settings** → paste key → **Test key** (should say
   "Key works") → **Save**. The panel label turns green: "Real brain".

## Install on Windows (E drive, C drive stays untouched)

1. Unzip `live-coach-v0.5.zip` to e.g. `E:\LiveCoach` (fresh folder).
   Coming from v0.3/v0.4: copy your existing `app\config.json` (your key)
   into the new `app` folder, or just paste the key in Settings again.
2. Double-click `app\run.bat` — first run creates `app\.venv` and
   installs mss + Pillow only (~7 MB; needs Python 3.11+ from
   python.org, "py launcher" on, tkinter included).
3. Or manually:
   ```
   cd E:\LiveCoach\app
   py -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   python main.py --selftest
   python main.py
   ```

## Selftest (headless, run this first)

```
.venv\Scripts\python main.py --selftest
```
Expect `38/38 checks passed` (v0.4's 29 plus 9 v0.5 checks:
auto-guide state machine — initial/click/settle trigger, cooldown,
wait/done, repeat suppression, max-steps quota guard, manual-ask
suspension, change-while-looking, click watcher with fakes,
guide prompt/parse/mock, thumb diff + config; and the earlier
JSON parse incl. malformed, highlight clamping/coordinate mapping,
request shape + history trimming, fake-transport round-trip, error
mapping, config save/load, no-key-in-package, voice command, light
deps). No real API call and no key in the selftest. Verified in Mica's
sandbox 26 Dec 2026 including a GUI smoke test with screenshots
(idle panel, guiding step 1 + highlight + Step badge, done state,
manual Ask, Stop). Real click detection, Gemini auto-step
quality/latency, quota burn, overlay click-through and Windows
voice are your PC test.

## Verification checklist (v0.5 auto-guidance test script)

- [ ] `--selftest` prints 38/38; panel opens with gradient header,
      gold GUIDE ME card, rounded buttons, no clipped controls
- [ ] Copy `config.json` from v0.4 (or paste key in Settings), open an
      app's settings page, goal = "Guide me through these settings",
      press **✦ Start guiding** → sharing starts, pill turns
      "Guiding you", first step arrives spoken + highlighted, Step 1
- [ ] **Click the highlighted button and touch nothing else** → after
      the screen settles, the next step arrives by itself (no typing).
      Repeat click-through for 3-4 steps; each step should match the
      new screen and never repeat the previous instruction
- [ ] Click somewhere irrelevant / wait without clicking → coach stays
      silent (no nagging); log shows "waiting silently" if it looked
- [ ] Finish the goal → coach confirms completion and guiding stops;
      sharing stays on until you Stop
- [ ] During guidance, type a manual Ask → answer comes, auto resumes
      after a short pause; Pause/Stop kills guidance instantly
- [ ] Log (Ctrl+L) shows each auto-call with reason (click / screen
      change) and count; Settings max auto steps respected

## Verification checklist (v0.4)

- [ ] `--selftest` prints 29/29; panel opens big and clean, log hidden
- [ ] Start sharing → **preview does NOT show the coach panel** (no
      mirror-in-mirror); you see only your desktop/apps behind it.
      Session log (Ctrl+L) should say "Panel hidden from screen
      capture". If it says the panel may appear, tell Mica your
      Windows version.
- [ ] Ask something → gold highlight box + label chip are thick and
      clearly readable in the preview; ⛶ Big preview / double-click /
      Ctrl+F makes it near full-screen; Esc closes it
- [ ] Status pill: grey Not sharing → pulsing red Sharing → amber
      Paused; Start becomes Resume while paused
- [ ] Shortcuts work: Ctrl+P pause/resume, Ctrl+S start/stop,
      Ctrl+L log, Enter ask; Ask shows "Thinking…" + progress bar

## Verification checklist (v0.3, still applies)

- [ ] Install finishes quickly
- [ ] First run without key: label says "Add your free Gemini key in
      Settings", MockBrain still answers
- [ ] Settings → paste key → Test key says "Key works" → Save → label
      turns green "Real brain: Gemini (...)"
- [ ] `config.json` appears next to `main.py` (this file is yours only;
      never share or zip it)
- [ ] Start sharing → open an app's settings → Ask "guide me through
      these settings" → reply names a real button you can see, one step
- [ ] Gold highlight box appears on the preview, and on the real screen
      over that button; you can still click through it; it clears after
      ~15s or on next Ask/Pause/Stop
- [ ] Reply is spoken aloud; Speak toggle off = silent; Pause stops
      speech mid-sentence
- [ ] Do the step, Ask "done, next" → coach sees the new screen and
      continues (it remembers the last few turns)
- [ ] Maximise the panel → preview grows to fill the width
- [ ] Turn Wi-Fi off, Ask → plain "could not reach Gemini" message, app
      alive; Wi-Fi on, Ask again → works
- [ ] Pause greys/freezes, Stop clears, indicator honest throughout

## Privacy behaviour

Capture only after explicit Start (or Start guiding); pause/stop
instant and kills auto-guidance; frames in memory only, dropped on
Stop. A frame leaves the PC **only** when you press Ask, or while
guiding when a click/screen-change settles — that single latest frame
+ goal/question + step history go to Google's Gemini API, only with a
key set. The local preview stream, click watcher (position only, used
to ignore clicks on the panel itself, never logged/sent) and
MockBrain mode send nothing anywhere. Your key lives only in
`config.json` on your PC.

## Known limits

- Brain is Gemini with Mica's coaching prompt, not Mica herself (no API
  exists for that). Quality depends on the model; flash-lite can
  misread small text — it is instructed to say so instead of guessing.
- Highlight coordinates are the model's estimate; the box may be a bit
  off. The reply text is the source of truth.
- Overlay click-through is best effort (Windows transparent window);
  preview highlight always works.
- Voice is the default Windows voice; voice *in* (talk instead of type)
  is next, then Octo integration only after this proves itself.
- Auto-guidance quality depends on the model reading the settled
  screen; if it waits when it shouldn't, click again or Ask manually.
  Fast-changing screens (video, animations) may trigger extra looks —
  cooldown + wait + max-steps cap bound the cost.
- Full monitor capture via mss. Since v0.4 the panel excludes itself
  from capture on Windows 10 2004+ (best effort, logged either way).
  Preview ~10 fps adapted, not 30/60 — guidance, not gaming.
