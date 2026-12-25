# Live Coach — Web

The web version of Live Coach: share your screen in the browser, type one
goal, then just click. When the shared screen changes and settles, the coach
sends **one frame** to Gemini vision (through the visitor's own free AI
Studio key, stored only in their browser's `localStorage`) and replies with
the single next step — spoken aloud, shown in the Mica card, with a gold
highlight box over the preview.

Honest web limits (also stated in the UI): a browser cannot detect clicks
outside the page or draw on the real desktop, so auto-guidance is driven by
**screen-change detection** (downscaled pixel diff + ~1s settle debounce +
4s cooldown + max-steps cap) and the highlight appears over the preview.
The Windows desktop app (`../app/`) adds real click detection and an
on-screen overlay.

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

Files: `index.html` (hero + app + privacy), `styles.css` (emerald/gold
identity), `app.js` (share, change detection, Gemini calls, demo brain,
voice), `favicon.svg`.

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
  for one request.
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
- Voice uses the browser's `speechSynthesis`; available voices vary.
- Screen sharing needs a desktop browser (Chrome/Edge/Firefox); mobile
  browsers generally can't share a screen this way.
