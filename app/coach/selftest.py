"""Headless checks: python main.py --selftest (no display, no network)."""
import base64, json, pathlib, re
from PIL import Image, ImageDraw
from .capture import process_image, ChangeDetector, MAX_WIDTH, thumb_diff
from .brain import MockBrain, BridgeBrain
from .autoguide import AutoGuideEngine, ClickWatcher, similarity
from . import gemini
from .gemini import (GeminiBrain, parse_reply, parse_reply_full, highlight_pixels,
                     error_message, load_config, save_config, DEFAULT_MODEL)
from .voice import Speaker, sapi_command
from . import protocol
from .preview import PreviewModel, PLACEHOLDER
from .live import FpsAdapter, FpsMeter, LatestFrameHolder, TARGET_FPS
from . import windowfx
from .voicein import (MicRecorder, VoiceInError, parse_voice_command,
                      mci_commands, wav_looks_valid)
from .recap import RecapSession, make_thumbnail
from .crop import crop_box_norm, make_crop, remap_highlight
from .windowfx import (exclude_from_capture, exclude_tk_window,
                       default_geometry, next_log_visible, SHORTCUTS,
                       SHORTCUT_HELP, COLORS, SPACING, TYPE_SCALE,
                       WDA_EXCLUDEFROMCAPTURE, MIN_W, MIN_H)

def synthetic(w=1920, h=1080, box=(100, 100, 500, 300), color=(30, 120, 220)):
    img = Image.new("RGB", (w, h), (18, 20, 28))
    d = ImageDraw.Draw(img)
    d.rectangle(box, fill=color)
    d.text((120, 120), "Settings", fill=(255, 255, 255))
    return img

def run():
    results = []
    def check(name, fn):
        try:
            ok, detail = fn()
        except Exception as e:
            ok, detail = False, f"{type(e).__name__}: {e}"
        results.append(ok)
        print(f"{'PASS' if ok else 'FAIL'}  {name}  {detail}")

    def t_downscale():
        f = process_image(synthetic())
        return (f.width == MAX_WIDTH and f.jpeg[:2] == b"\xff\xd8",
                f"{f.width}x{f.height}, {f.size_kb:.0f} KB JPEG")
    check("capture pipeline downscale+JPEG", t_downscale)

    def t_small_untouched():
        f = process_image(synthetic(800, 600))
        return f.width == 800, f"width kept at {f.width}"
    check("small frame not upscaled", t_small_untouched)

    def t_change():
        det = ChangeDetector()
        a, b = synthetic(), synthetic(box=(900, 500, 1500, 900), color=(220, 60, 60))
        seq = [det.changed(a), det.changed(a), det.changed(b)]
        return seq == [True, False, True], f"first/same/changed = {seq}"
    check("change detection", t_change)

    def t_mock():
        brain = MockBrain()
        f = process_image(synthetic())
        r = brain.ask("guide me through settings", f)
        ok = ("MockBrain" in r["say"] and "latest live frame" in r["say"]
              and "1280x720" in r["say"] and not r["done"])
        return ok, r["say"][:110] + "..."
    check("mock brain round-trip (latest live frame)", t_mock)

    def t_mock_noframe():
        r = MockBrain().ask("hello", None)
        return "no frame" in r["say"], "asks to start sharing"
    check("mock brain without frame", t_mock_noframe)

    def t_protocol():
        f = process_image(synthetic())
        raw = protocol.frame_message("s1", f.jpeg, f.width, f.height, 1)
        msg = protocol.decode(raw)
        back = base64.b64decode(msg["payload"]["jpeg_b64"])
        q = protocol.decode(protocol.question_message("s1", "hi"))
        ok = back == f.jpeg and q["payload"]["text"] == "hi"
        return ok, "frame+question encode/decode round-trip"
    check("protocol encode/decode", t_protocol)

    def t_protocol_bad():
        try:
            protocol.decode(json.dumps({"type": "bogus", "payload": {}}))
            return False, "accepted bogus type"
        except ValueError:
            return True, "bogus type rejected"
    check("protocol rejects unknown type", t_protocol_bad)

    def t_bridge_stub():
        try:
            BridgeBrain().ask("hi", None)
            return False, "stub pretended to work"
        except NotImplementedError:
            return True, "raises honestly, no fake live connection"
    check("bridge brain is an honest stub", t_bridge_stub)

    def t_preview_states():
        m = PreviewModel()
        seq = [m.mode]
        m.start(); seq.append(m.mode)  # sharing, no frame yet
        f = process_image(synthetic())
        m.set_frame(f); seq.append(m.mode)
        m.pause(); seq.append(m.mode)
        kept = m.frame is f
        m.stop(); seq.append(m.mode)
        ok = seq == ["placeholder", "placeholder", "live", "paused", "placeholder"] and kept and m.frame is None
        return ok, f"idle/no-frame/live/paused/stop = {seq}, frame dropped on stop"
    check("preview privacy states", t_preview_states)

    def t_preview_status():
        m = PreviewModel()
        idle = m.status_text()
        m.start()
        f = process_image(synthetic())
        m.set_frame(f)
        live = m.status_text(now=f.ts + 2)
        live_fps = m.status_text(now=f.ts, fps=9.8, target_fps=TARGET_FPS)
        slowed = m.status_text(now=f.ts, fps=4.9, target_fps=TARGET_FPS)
        m.pause()
        paused = m.status_text(now=f.ts + 5)
        ok = (idle == PLACEHOLDER
              and live == "1280x720 \u2022 updated 2s ago"
              and "9.8 fps" in live_fps and "slowed" not in live_fps
              and "4.9 fps (target 10, slowed" in slowed
              and paused.startswith("Paused \u2022 1280x720"))
        return ok, f"idle/live/fps/slowed/paused ok: {live_fps!r}"
    check("preview status text (incl. fps)", t_preview_status)

    def t_fps_adapter():
        a = FpsAdapter(TARGET_FPS)
        seq = [a.fps]
        for _ in range(5):
            a.record(0.095)   # over budget at 10 fps (interval 0.1)
        seq.append(a.fps)     # -> 5
        for _ in range(5):
            a.record(0.19)    # over budget at 5 fps (interval 0.2)
        seq.append(a.fps)     # -> 2
        for _ in range(5):
            a.record(0.49)    # already at floor, stays 2
        seq.append(a.fps)
        for _ in range(50):
            a.record(0.01)    # sustained headroom -> back up one step
        seq.append(a.fps)     # -> 5
        a.reset()
        seq.append(a.fps)     # -> 10
        ok = seq == [10, 5, 2, 2, 5, 10]
        return ok, f"adapt down/up/reset = {seq}"
    check("fps adaptation 10->5->2->5", t_fps_adapter)

    def t_fps_meter():
        meter = FpsMeter(window=2.0)
        for i in range(11):
            meter.record(now=100.0 + i * 0.1)  # exactly 10 fps
        got = meter.fps(now=101.0)
        stale = meter.fps(now=110.0)           # window empties out
        return abs(got - 10.0) < 0.01 and stale == 0.0, f"measured {got:.1f} fps, stale {stale}"
    check("fps meter measured rate", t_fps_meter)

    def t_latest_holder():
        holder = LatestFrameHolder()
        f1 = process_image(synthetic())
        f2 = process_image(synthetic(box=(900, 500, 1500, 900), color=(220, 60, 60)))
        s1 = holder.set_latest(f1)
        holder.set_bridge(f1)
        s2 = holder.set_latest(f2)   # newer frame wins for coach-on-ask
        ok = (holder.latest is f2 and holder.bridge is f1 and s2 > s1)
        holder.clear()
        ok = ok and holder.latest is None and holder.bridge is None
        return ok, "latest wins, bridge kept separate, clear drops both"
    check("latest-frame holder", t_latest_holder)

    def t_bridge_change_gate():
        det = ChangeDetector()
        a = process_image(synthetic())
        b = process_image(synthetic(box=(900, 500, 1500, 900), color=(220, 60, 60)))
        seq = [det.changed_frame(a), det.changed_frame(a), det.changed_frame(b)]
        return seq == [True, False, True], f"bridge gate first/same/changed = {seq}"
    check("significant-change gate (bridge frames)", t_bridge_change_gate)

    def t_light_build():
        # v0.2.1 LIGHT: tkinter is stdlib; only mss + Pillow download.
        app_dir = pathlib.Path(__file__).resolve().parent.parent
        req = (app_dir / "requirements.txt").read_text().lower()
        main_src = (app_dir / "main.py").read_text()
        heavy = "py" + "qt"  # avoid the literal so greps stay clean
        ok = (heavy not in req and "mss" in req and "pillow" in req
              and not re.search(r"^\s*(from|import)\s+" + heavy, main_src,
                                re.IGNORECASE | re.MULTILINE)
              and "import tkinter" in main_src)
        return ok, "requirements = mss+Pillow only, UI = stdlib tkinter"
    check("light build (no heavy GUI toolkit)", t_light_build)


    # ---- v0.3 real brain (no network, no real key) ----
    def t_parse_json():
        r, h, done = parse_reply('{"reply":"Click Advanced","highlight":'
            '{"x":100,"y":200,"w":150,"h":50,"label":"Advanced"},"done":false}')
        ok = r == "Click Advanced" and h["label"] == "Advanced" and not done
        r2, h2, d2 = parse_reply('```json\n{"reply":"Done!","highlight":null,"done":true}\n```')
        ok = ok and r2 == "Done!" and h2 is None and d2
        return ok, "clean + fenced JSON parsed"
    check("gemini reply JSON parse", t_parse_json)

    def t_parse_malformed():
        r, h, done = parse_reply("Just click the blue button on the left.")
        r2, h2, _ = parse_reply('{"reply": broken json')
        r3, h3, _ = parse_reply("")
        ok = (r.startswith("Just click") and h is None and not done
              and h2 is None and bool(r3))
        return ok, "malformed/empty falls back to plain text, never crashes"
    check("gemini malformed reply fallback", t_parse_malformed)

    def t_highlight_clamp_map():
        _, h, _ = parse_reply('{"reply":"x","highlight":'
            '{"x":-50,"y":950,"w":5000,"h":500,"label":"L"}}')
        px = highlight_pixels(h, 1920, 1080)
        ok = (h["x"] == 0 and h["y"] == 950 and h["x"] + h["w"] <= 1000
              and px == (0, 1026, 1920, 1080))
        _, bad, _ = parse_reply('{"reply":"x","highlight":{"x":"a"}}')
        return ok and bad is None, f"clamped to frame, pixels {px}, bad box dropped"
    check("highlight clamp + coord mapping", t_highlight_clamp_map)

    def t_request_shape_history():
        brain = GeminiBrain("TESTKEY-not-real", DEFAULT_MODEL)
        brain.history = [{"role": "user" if i % 2 == 0 else "model",
                          "text": f"turn {i}"} for i in range(20)]
        f = process_image(synthetic())
        body = brain.build_body("guide me", f)
        contents = body["contents"]
        last_parts = contents[-1]["parts"]
        ok = (len(contents) == gemini.HISTORY_TURNS + 1
              and "inline_data" in last_parts[0]
              and last_parts[0]["inline_data"]["mime_type"] == "image/jpeg"
              and base64.b64decode(last_parts[0]["inline_data"]["data"]) == f.jpeg
              and last_parts[-1]["text"] == "guide me"
              and "ONE step at a time" in body["systemInstruction"]["parts"][0]["text"]
              and "TESTKEY" not in json.dumps(body))
        return ok, "history trimmed to 6, frame inline, key not in body"
    check("gemini request shape + history trim", t_request_shape_history)

    def t_gemini_fake_roundtrip():
        class FakeResp:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self):
                return json.dumps({"candidates": [{"content": {"parts": [
                    {"text": '{"reply":"Click Settings, top right.",'
                             '"highlight":{"x":900,"y":20,"w":80,"h":40,'
                             '"label":"Settings"},"done":false}'}]}}]}).encode()
        seen = {}
        def fake_open(req, timeout=None):
            seen["url"] = req.full_url
            seen["key_header"] = req.headers.get("X-goog-api-key")
            return FakeResp()
        brain = GeminiBrain("TESTKEY-not-real", DEFAULT_MODEL, opener=fake_open)
        r = brain.ask("guide me", process_image(synthetic()))
        ok = (r["say"].startswith("Click Settings")
              and r["highlight"]["label"] == "Settings"
              and seen["url"].endswith(f"{DEFAULT_MODEL}:generateContent")
              and seen["key_header"] == "TESTKEY-not-real"
              and len(brain.history) == 2)
        return ok, "fake transport round-trip, key only in header"
    check("gemini brain fake-transport round-trip", t_gemini_fake_roundtrip)

    def t_error_mapping():
        cases = [(429, "RESOURCE_EXHAUSTED quota"), (403, "API key not valid"),
                 (404, "model not found"), (503, ""), (None, "")]
        msgs = [error_message(c, b) for c, b in cases]
        ok = ("quota" in msgs[0] and "rejected the API key" in msgs[1]
              and "model name" in msgs[2] and "hiccup" in msgs[3]
              and "connection" in msgs[4]
              and all("Ask again" in m or "Settings" in m for m in msgs))
        # Network failure inside ask() -> plain message, no exception.
        def boom(req, timeout=None):
            raise OSError("connection cut")
        r = GeminiBrain("TESTKEY-not-real", opener=boom).ask("hi", None)
        ok = ok and r.get("error") and "connection" in r["say"]
        # No key -> settings guidance, no network attempted.
        r2 = GeminiBrain("").ask("hi", None)
        ok = ok and "Settings" in r2["say"]
        return ok, "429/403/404/5xx/network/no-key all plain-language"
    check("gemini error mapping", t_error_mapping)

    def t_config_roundtrip():
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            path = pathlib.Path(td) / "config.json"
            save_config({"api_key": "  TESTKEY-not-real ",
                         "model": "", "speak": False}, path=path)
            cfg = load_config(path=path)
            missing = load_config(path=pathlib.Path(td) / "nope.json")
            ok = (cfg["api_key"] == "TESTKEY-not-real"
                  and cfg["model"] == DEFAULT_MODEL and cfg["speak"] is False
                  and missing["api_key"] == "" and missing["speak"] is True)
        return ok, "save/load trims key, defaults model, missing file safe"
    check("config save/load (temp dir)", t_config_roundtrip)

    def t_no_key_in_package():
        app_dir = pathlib.Path(__file__).resolve().parent.parent
        bad = []
        for f in app_dir.rglob("*"):
            if f.is_file() and f.suffix in (".py", ".md", ".txt", ".bat"):
                text = f.read_text(errors="ignore")
                if re.search(r"AIza[0-9A-Za-z_-]{20,}", text):
                    bad.append(f.name)
        ok = not bad and not (app_dir / "config.json").exists()
        return ok, f"no key-like strings, no config.json in app dir {bad}"
    check("no API key / config in package", t_no_key_in_package)

    def t_voice_command():
        cmd = sapi_command()
        joined = " ".join(cmd)
        spk = Speaker()
        spk.speak("")   # no-op, must not raise
        spk.stop()      # safe with nothing playing
        ok = ("powershell" in cmd[0] and "System.Speech" in joined
              and "LIVE_COACH_SAY" in joined)
        return ok, "SAPI via PowerShell, text via env (no injection), zero deps"
    check("voice-out command (Windows SAPI)", t_voice_command)

    def t_real_build_deps():
        app_dir = pathlib.Path(__file__).resolve().parent.parent
        req = (app_dir / "requirements.txt").read_text().lower()
        ok = ("mss" in req and "pillow" in req
              and "google" not in req and "requests" not in req)
        return ok, "still mss+Pillow only; Gemini via stdlib urllib"
    check("v0.3 deps stay light", t_real_build_deps)

    # ---- v0.4 UI/UX polish (headless) ----
    def t_capture_exclusion():
        calls = []
        class FakeUser32:
            def SetWindowDisplayAffinity(self, hwnd, affinity):
                calls.append((hwnd, affinity))
                return 1
        ok, _ = exclude_from_capture(12345, platform="win32",
                                     user32=FakeUser32())
        ok2, msg2 = exclude_from_capture(12345, platform="linux",
                                         user32=FakeUser32())
        class RefusingUser32:
            def SetWindowDisplayAffinity(self, hwnd, affinity):
                return 0
        ok3, msg3 = exclude_from_capture(999, platform="win32",
                                         user32=RefusingUser32())
        class BoomUser32:
            def SetWindowDisplayAffinity(self, hwnd, affinity):
                raise OSError("no such API")
        ok4, _ = exclude_from_capture(999, platform="win32",
                                      user32=BoomUser32())
        ok5, _ = exclude_from_capture(0, platform="win32",
                                      user32=FakeUser32())
        good = (ok and calls == [(12345, WDA_EXCLUDEFROMCAPTURE)]
                and WDA_EXCLUDEFROMCAPTURE == 0x11
                and not ok2 and "Windows-only" in msg2
                and not ok3 and "2004" in msg3
                and not ok4 and not ok5)
        return good, "affinity 0x11 on win32; graceful fallback elsewhere/refused"
    check("panel excluded from capture (affinity helper)", t_capture_exclusion)

    def t_exclude_tk_window():
        calls = []
        class FakeUser32:
            def SetWindowDisplayAffinity(self, hwnd, affinity):
                calls.append(hwnd)
                return 1
        class FakeWin:
            def winfo_id(self):
                return 4242
            def update_idletasks(self):
                pass
        ok, _ = exclude_tk_window(FakeWin(), platform="win32",
                                  user32=FakeUser32())
        ok2, _ = exclude_tk_window(FakeWin(), platform="darwin",
                                   user32=FakeUser32())
        return ok and calls == [4242] and not ok2, \
            "tk window handle passed through; no-op off Windows"
    check("exclude_tk_window wiring", t_exclude_tk_window)

    def t_layout_constants():
        big = default_geometry(1920, 1080)
        small = default_geometry(800, 700)
        huge = default_geometry(5120, 2880)
        ok = (big == (760, 1015) and huge == (760, 1040)
              and small[0] <= 800 and small[1] <= 700
              and small[0] >= MIN_W and small[1] >= MIN_H
              and SPACING == (4, 8, 16, 24, 32)
              and TYPE_SCALE == (9, 10, 11, 13, 16, 20)
              and COLORS["accent"] == "#16a34a"
              and COLORS["danger"] == "#dc2626"
              and COLORS["amber"] == "#d97706")
        return ok, f"default {big}, small screen {small}, scales constrained"
    check("layout constants (big adaptive window, design tokens)",
          t_layout_constants)

    def t_shortcuts_and_log():
        ok = (SHORTCUTS["<Control-p>"] == "pause_resume"
              and SHORTCUTS["<Control-s>"] == "start_stop"
              and SHORTCUTS["<Control-f>"] == "popout_preview"
              and SHORTCUTS["<Control-l>"] == "toggle_log"
              and SHORTCUTS["<Return>"] == "ask"
              and SHORTCUTS["<Control-g>"] == "toggle_guide"
              and "Ctrl+P" in SHORTCUT_HELP and "Ctrl+F" in SHORTCUT_HELP
              and "Ctrl+G" in SHORTCUT_HELP
              and next_log_visible(False) is True
              and next_log_visible(True) is False)
        # main.py actually binds them and hides the log by default.
        app_dir = pathlib.Path(__file__).resolve().parent.parent
        main_src = (app_dir / "main.py").read_text()
        ok = ok and ("bind_all" in main_src
                     and "self._log_visible = False" in main_src
                     and "exclude_tk_window(self.root)" in main_src
                     and "Double-Button-1" in main_src
                     and "AutoGuideEngine" in main_src
                     and "Start guiding" in main_src)
        return ok, "Ctrl+P/S/F/L + Enter mapped, log hidden by default"
    check("shortcut mapping + log toggle state", t_shortcuts_and_log)


    # ---- v0.5 auto-guidance (headless state machine) ----
    def _engine(**kw):
        e = AutoGuideEngine(settle_s=1.0, cooldown_s=4.0, **kw)
        e.start("guide me through settings", now=100.0)
        return e

    def t_auto_initial_and_settle():
        e = _engine()
        early = e.poll(now=100.2)          # initial settle not elapsed
        fire = e.poll(now=100.5)           # first step fires
        again = e.poll(now=101.0)          # looking: no double fire
        a = e.complete({"say": "Click Advanced on the left."}, now=102.0)
        # Click arms; screen keeps moving -> settle keeps pushing out.
        e.observe(now=107.0, clicked=True)
        e.observe(now=107.6, changed=True)
        e.observe(now=108.2, changed=True)
        moving = e.poll(now=108.8)         # only 0.6s still
        settled = e.poll(now=109.3)        # 1.1s still -> fire once
        ok = (early is None and fire == {"reason": "start", "call": 1}
              and again is None and a["kind"] == "instruction"
              and a["step"] == 1 and moving is None
              and settled == {"reason": "click", "call": 2})
        return ok, "initial fire, click->settle->fire once, no double"
    check("auto-guide initial + click/settle trigger", t_auto_initial_and_settle)

    def t_auto_change_only_and_cooldown():
        e = _engine()
        e.poll(now=100.5)
        e.complete({"say": "Step one."}, now=101.0)  # cooldown till 105
        e.observe(now=102.0, changed=True)           # change, no click
        during = e.poll(now=103.5)                   # settled but cooldown
        after = e.poll(now=105.1)
        ok = during is None and after == {"reason": "screen change", "call": 2}
        return ok, "screen-change trigger respects 4s cooldown"
    check("auto-guide change trigger + cooldown", t_auto_change_only_and_cooldown)

    def t_auto_wait_done():
        e = _engine()
        e.poll(now=100.5)
        w = e.complete({"say": "", "wait": True}, now=101.0)
        step_after_wait = e.step
        e.observe(now=103.0, clicked=True)
        early = e.poll(now=104.5)   # wait backoff (8s) still running
        fire = e.poll(now=109.2)
        d = e.complete({"say": "All done, settings saved.", "done": True},
                       now=110.0)
        ok = (w["kind"] == "wait" and step_after_wait == 0 and early is None
              and fire is not None and d["kind"] == "done"
              and e.state == "done" and e.step == 1
              and e.poll(now=120.0) is None)
        return ok, "wait stays silent + backs off; done finishes"
    check("auto-guide wait/done handling", t_auto_wait_done)

    def t_auto_repeat_suppression():
        e = _engine()
        e.poll(now=100.5)
        e.complete({"say": "Click the Advanced tab on the left."}, now=101.0)
        e.observe(now=106.0, clicked=True)
        e.poll(now=107.2)
        exact = e.complete({"say": "Click the Advanced tab on the left."},
                           now=108.0)
        step_after_exact = e.step
        e.observe(now=117.0, clicked=True)
        e.poll(now=118.2)
        near = e.complete({"say": "Click Advanced tab on the left please."},
                          now=119.0)
        step_after_near = e.step
        e.observe(now=124.0, clicked=True)
        e.poll(now=125.2)
        near2 = e.complete({"say": "Please click the Advanced tab on the left."},
                           now=126.0)
        fresh = similarity("Click Save at the bottom.",
                           "Click the Advanced tab on the left.")
        ok = (exact["kind"] == "suppressed" and step_after_exact == 1
              and near["kind"] == "instruction" and step_after_near == 2
              and near2["kind"] == "suppressed" and fresh < 0.5)
        return ok, "exact repeat suppressed, rephrase once, then suppressed"
    check("auto-guide repeat suppression", t_auto_repeat_suppression)

    def t_auto_max_steps_and_suspend():
        e = _engine(max_steps=2)
        e.poll(now=100.5)
        e.complete({"say": "One."}, now=101.0)
        e.observe(now=106.0, clicked=True)
        e.poll(now=107.2)
        last = e.complete({"say": "Two."}, now=108.0)
        e.observe(now=113.0, clicked=True)
        over = e.poll(now=114.2)
        e2 = _engine()
        e2.poll(now=100.5)
        e2.complete({"say": "One."}, now=101.0)
        e2.suspend(12, now=105.0)          # manual Ask pause
        e2.observe(now=106.0, clicked=True)
        suspended = e2.poll(now=110.0)
        resumed = e2.poll(now=117.2)
        ok = (last["kind"] == "instruction" and last.get("exhausted_after")
              and over is None and e.state == "exhausted"
              and "quota guard" in e.status_text()
              and suspended is None and resumed is not None)
        return ok, "max-steps quota guard + manual-ask suspension"
    check("auto-guide max steps + suspend", t_auto_max_steps_and_suspend)

    def t_auto_changed_while_looking():
        e = _engine()
        e.poll(now=100.5)
        e.observe(now=101.0, clicked=True)   # acted while brain thinking
        e.complete({"say": "Step one."}, now=102.0)
        early = e.poll(now=104.0)            # cooldown till 106
        fire = e.poll(now=106.2)
        e.stop()
        ok = (early is None and fire == {"reason": "screen change", "call": 2}
              and e.state == "idle" and e.poll(now=120.0) is None)
        return ok, "change during looking re-arms; stop kills instantly"
    check("auto-guide change-while-looking + stop", t_auto_changed_while_looking)

    def t_click_watcher():
        state = {"down": False}
        w = ClickWatcher(get_state=lambda: state["down"],
                         get_pos=lambda: (500, 300))
        seq = [w.poll(now=10.0)]
        state["down"] = True
        seq.append(w.poll(now=10.1))   # press edge -> click
        seq.append(w.poll(now=10.2))   # held -> nothing
        state["down"] = False
        seq.append(w.poll(now=10.25))
        state["down"] = True
        seq.append(w.poll(now=10.3))   # debounce (<0.25s since last)
        seq.append(w.poll(now=10.6))   # still held, no new edge
        off = ClickWatcher(platform="linux")
        ok = (seq[0] is None and seq[1] == (500, 300) and seq[2] is None
              and seq[3] is None and seq[4] is None and seq[5] is None
              and not off.available and off.poll(now=11.0) is None)
        return ok, "press-edge + debounce; off-Windows degrades cleanly"
    check("click watcher (fake state)", t_click_watcher)

    def t_guide_brain_parse_and_mock():
        r = parse_reply_full('{"reply":"","highlight":null,"done":false,"wait":true}')
        r2 = parse_reply_full('{"reply":"Click Save","done":true,"wait":false}')
        brain = GeminiBrain("TESTKEY-not-real", DEFAULT_MODEL)
        body = brain.build_guide_body("create a repo", ["Click New."],
                                      process_image(synthetic()), "click")
        text = body["contents"][0]["parts"][-1]["text"]
        mock = MockBrain()
        f = process_image(synthetic())
        hist = []
        steps = []
        for _ in range(5):
            r_ = mock.guide("g", hist, f)
            steps.append(r_)
            hist.append({"say": r_["say"], "expect": r_["expect"]})
        steps.append(mock.guide("g", [], None))
        ok = (r["wait"] and not r["done"] and r2["done"] and not r2["wait"]
              and "GOAL: create a repo" in text and "1. Click New." in text
              and "wait=true" in body["systemInstruction"]["parts"][0]["text"]
              and "Step 1" in steps[0]["say"]
              and steps[1]["off_track"]["go_back"]
              and steps[2]["screen_error"]["detected"]
              and steps[4]["done"] and steps[5]["wait"]
              and all(st["expect"] for st in steps[:4]))
        return ok, "wait/done JSON, guide prompt carries goal+history, mock steps"
    check("guide brain parse/prompt/mock", t_guide_brain_parse_and_mock)

    def t_thumb_diff_and_config_steps():
        a = process_image(synthetic())
        b = process_image(synthetic(box=(900, 500, 1500, 900),
                                    color=(220, 60, 60)))
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            path = pathlib.Path(td) / "config.json"
            save_config({"api_key": "k", "max_auto_steps": 999}, path=path)
            cfg = load_config(path=path)
            save_config({"api_key": "k", "max_auto_steps": "bogus"}, path=path)
            cfg2 = load_config(path=path)
        ok = (thumb_diff(a.thumb, a.thumb) == 0.0
              and thumb_diff(a.thumb, b.thumb) > 2.0
              and cfg["max_auto_steps"] == 200
              and cfg2["max_auto_steps"] == 30)
        return ok, "thumb activity diff + max_auto_steps clamped/defaulted"
    check("thumb diff + auto-step config", t_thumb_diff_and_config_steps)

    # ---- v0.6 top-5 features (headless) ----
    def t_voice_parser():
        cases = [
            ("Walk me through installing Docker.", "guide", "installing Docker"),
            ("guide me to create a new repo", "guide", "create a new repo"),
            ("Guide me through these settings", "guide", "these settings"),
            ("help me with the wifi settings", "guide", "the wifi settings"),
            ("show me how to change my password", "guide", "change my password"),
            ("installing Docker", "fill", "installing Docker"),
            ("  ", "none", ""),
        ]
        got = [(parse_voice_command(t)["action"],
                parse_voice_command(t)["goal"]) for t, _, _ in cases]
        ok = got == [(a, g) for _, a, g in cases]
        return ok, f"guide/fill/none parsing = {got[:3]}..."
    check("voice command parser (guide vs fill)", t_voice_parser)

    def t_voice_recorder():
        # Off Windows: graceful plain error, never a crash.
        rec = MicRecorder(platform="linux")
        try:
            rec.start(); off_ok = False
        except VoiceInError as e:
            off_ok = "Windows" in str(e) and not rec.available
        # Fake MCI: exact command sequence, WAV bytes round-trip.
        import tempfile, os as _os, struct
        sent = []
        wav = b"RIFF" + struct.pack("<I", 36) + b"WAVEfmt " + b"\x00" * 32
        def fake_mci(cmd):
            sent.append(cmd)
            if cmd.startswith("save "):
                path = cmd.split('"')[1]
                with open(path, "wb") as fh:
                    fh.write(wav)
            return 0, ""
        rec2 = MicRecorder(platform="win32", mci=fake_mci)
        rec2.start()
        data = rec2.stop()
        cmds = mci_commands("C:/tmp/x.wav")
        ok = (off_ok and data == wav and wav_looks_valid(data)
              and not wav_looks_valid(b"nope")
              and sent[0].startswith("open new type waveaudio")
              and "samplespersec 16000" in sent[1]
              and sent[2].startswith("record ")
              and sent[3].startswith("stop ")
              and sent[4].startswith("save ")
              and sent[5].startswith("close ")
              and cmds["set"].endswith("bitspersample 16"))
        # MCI failure (no mic) -> plain VoiceInError mentioning mic.
        rec3 = MicRecorder(platform="win32", mci=lambda c: (263, "no device"))
        try:
            rec3.start(); fail_ok = False
        except VoiceInError as e:
            fail_ok = "Microphone" in str(e)
        return ok and fail_ok, "MCI sequence + fake WAV + graceful no-mic/non-Windows"
    check("voice recorder (MCI fake, graceful errors)", t_voice_recorder)

    def t_transcribe():
        brain = GeminiBrain("TESTKEY-not-real", DEFAULT_MODEL)
        body = brain.build_transcribe_body(b"RIFFfakewavbytes")
        part = body["contents"][0]["parts"][0]["inline_data"]
        ok = (part["mime_type"] == "audio/wav"
              and base64.b64decode(part["data"]) == b"RIFFfakewavbytes"
              and "Transcribe" in body["contents"][0]["parts"][1]["text"]
              and "TESTKEY" not in json.dumps(body))
        class FakeResp:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self):
                return json.dumps({"candidates": [{"content": {"parts": [
                    {"text": "guide me to install Docker"}]}}]}).encode()
        ok2, text = GeminiBrain("TESTKEY-not-real",
                                opener=lambda req, timeout=None: FakeResp()
                                ).transcribe(b"RIFFx")
        ok3, msg3 = GeminiBrain("").transcribe(b"RIFFx")
        ok4, msg4 = brain.transcribe(b"")
        ok = (ok and ok2 and text == "guide me to install Docker"
              and not ok3 and "key" in msg3 and not ok4)
        return ok, "audio/wav inline, fake transcript, no-key/empty plain"
    check("gemini transcribe (voice-in brain)", t_transcribe)

    def t_recap():
        f = process_image(synthetic())
        thumb = make_thumbnail(f.jpeg, {"x": 100, "y": 100, "w": 200,
                                        "h": 100, "label": "Settings"})
        timg = Image.open(__import__("io").BytesIO(thumb))
        r = RecapSession()
        r.set_goal("install <Docker> & go")
        r.add("Click <b>Settings</b> & wait", label="Settings",
              thumb=thumb, ts=1700000000)
        r.add("That opened Photos - go back", kind="off-track",
              ts=1700000060)
        r.add("   ")  # empty ignored
        text, page = r.to_text(), r.to_html()
        ok = (len(r) == 2 and timg.width == 320 and thumb[:2] == b"\xff\xd8"
              and len(thumb) < len(f.jpeg)
              and "[ ] 1." in text and "target: Settings" in text
              and "off-track" in text
              and "&lt;b&gt;Settings&lt;/b&gt;" in page
              and "<b>Settings</b>" not in page
              and "install &lt;Docker&gt;" in page
              and "data:image/jpeg;base64," in page
              and "http://" not in page and "https://" not in page
              and "checkbox" in page and "masked" in page)
        r.clear()
        ok = ok and len(r) == 0 and "no steps" in r.to_text()
        return ok, "masked 320px thumb, escaped standalone HTML, text, clear"
    check("recap session + HTML/text export", t_recap)

    def t_crop_geometry():
        centre = crop_box_norm(None)
        hl = {"x": 900, "y": 900, "w": 80, "h": 60, "label": "Save"}
        corner = crop_box_norm(hl)
        inside = all(0 <= v <= 1000 for v in corner) and corner[2] <= 1000
        f = process_image(synthetic())
        crop_jpeg, cw, ch, box = make_crop(f.jpeg, hl)
        remapped = remap_highlight(
            {"x": 500, "y": 500, "w": 100, "h": 100, "label": "Save"}, box)
        cx = remapped["x"] + remapped["w"] / 2
        cy = remapped["y"] + remapped["h"] / 2
        ok = (centre == (330.0, 330.0, 670.0, 670.0) and inside
              and corner[2] - corner[0] >= 340  # min context kept
              and crop_jpeg[:2] == b"\xff\xd8" and cw > 0 and ch > 0
              and box[0] <= cx <= box[2] and box[1] <= cy <= box[3]
              and remap_highlight(None, box) is None
              and make_crop(b"not a jpeg") is None)
        return ok, f"centre {centre}, corner clamped {corner}, remap in-box"
    check("stuck crop geometry + highlight remap", t_crop_geometry)

    def t_stuck_brain():
        brain = GeminiBrain("TESTKEY-not-real", DEFAULT_MODEL)
        body = brain.build_stuck_body(
            "install Docker",
            [{"say": "Click Settings.", "expect": "settings page open"}],
            process_image(synthetic()), "Click Settings, top right.")
        text = body["contents"][0]["parts"][-1]["text"]
        prompt = body["systemInstruction"]["parts"][0]["text"]
        mock = MockBrain().stuck("g", [], process_image(synthetic()),
                                 "Click Settings, top right.")
        ok = ("STUCK ON: Click Settings, top right." in text
              and "expected next: settings page open" in text
              and "ZOOMED CROP" in prompt
              and "NEVER repeat the last instruction" in prompt
              and "smaller step" in mock["say"]
              and mock["highlight"]["label"] == "look here"
              and bool(mock["expect"]))
        return ok, "stuck prompt/body carries goal+expect+last step; mock smaller step"
    check("I'm stuck brain (prompt + mock)", t_stuck_brain)

    def t_schema_error_offtrack():
        r = parse_reply_full(json.dumps({
            "reply": "", "wait": True, "done": True, "expect": "saved",
            "error": {"detected": True, "summary": "Install failed",
                      "fix": "Click Retry."}}))
        r2 = parse_reply_full(json.dumps({
            "reply": "", "off_track": {"detected": True,
                                       "opened": "Photos",
                                       "go_back": True}}))
        r3 = parse_reply_full(json.dumps({
            "reply": "Click Save", "expect": "saved banner",
            "error": {"detected": False, "summary": "x"},
            "off_track": {"detected": True, "opened": ""}}))
        r4 = parse_reply_full('{"reply":"x","error":{"detected":true}}')
        ok = (r["screen_error"]["summary"] == "Install failed"
              and not r["wait"] and not r["done"]  # error overrides
              and "I see an error" in r["reply"] and "Retry" in r["reply"]
              and r2["reply"].startswith("That opened Photos - go back")
              and r2["off_track"]["go_back"]
              and r3["screen_error"] is None and r3["off_track"] is None
              and r3["expect"] == "saved banner"
              and r4["screen_error"] is None)  # no summary = no false alarm
        return ok, "error/off_track/expect parsed, strict, overrides wait/done"
    check("schema error/off_track/expect parse", t_schema_error_offtrack)

    def t_prompts_carry_schema():
        brain = GeminiBrain("TESTKEY-not-real", DEFAULT_MODEL)
        ask_p = brain.build_body("hi", None)["systemInstruction"]["parts"][0]["text"]
        auto_p = brain.build_guide_body("g", [], None)["systemInstruction"]["parts"][0]["text"]
        ok = all(k in ask_p and k in auto_p for k in
                 ('"error"', '"off_track"', '"expect"', "That opened"))
        ok = ok and "compare this frame against the LAST expect" in auto_p
        ok = ok and "NOT errors" in ask_p and "NOT errors" in auto_p
        return ok, "ask+auto prompts: error/off_track/expect, anti-false-positive"
    check("prompts carry v0.6 schema", t_prompts_carry_schema)

    def t_engine_expect_and_alerts():
        e = _engine()
        e.poll(now=100.5)
        e.complete({"say": "Click Settings.", "expect": "settings open"},
                   now=101.0)
        hist_ok = (e.history == [{"say": "Click Settings.",
                                  "expect": "settings open"}]
                   and e.last_expect == "settings open")
        # Error overrides wait + exact-repeat suppression.
        e.observe(now=106.0, clicked=True)
        e.poll(now=107.2)
        a = e.complete({"say": "Click Settings.", "wait": True,
                        "screen_error": {"detected": True,
                                         "summary": "Failed",
                                         "fix": "Retry"}},
                       now=108.0)
        # External (stuck) instruction joins history with its expect.
        e.note_external_instruction("Smaller: click the gear.",
                                    "settings open")
        ok = (hist_ok and a["kind"] == "instruction" and e.step == 2
              and e.last_instruction == "Smaller: click the gear."
              and len(e.history) == 3)
        return ok, "history carries expect; error beats wait/suppression"
    check("engine expect history + alert bypass", t_engine_expect_and_alerts)

    def t_main_wiring_v06():
        app_dir = pathlib.Path(__file__).resolve().parent.parent
        main_src = (app_dir / "main.py").read_text()
        req = (app_dir / "requirements.txt").read_text().lower()
        ok = all(k in main_src for k in (
            "Hold to talk (F8)", "I'm stuck", "open_recap",
            "KeyPress-F8", "Control-KeyPress-space",
            "parse_voice_command", "make_crop", "remap_highlight",
            "screen_error", "off_track", "asksaveasfilename",
            "clipboard_append", "exclude_tk_window(win)",
            "Live Coach v0.7", "I did it - Next",
            "force_next", "nudge_due"))
        ok = ok and SHORTCUTS["<F8>"] == "voice_talk" \
            and SHORTCUTS["<Control-space>"] == "voice_talk" \
            and "mss" in req and "pillow" in req \
            and len([l for l in req.splitlines() if l.strip()]) == 2
        return ok, "voice/stuck/recap wired; requirements still 2 lines"
    check("v0.7 main wiring + light deps", t_main_wiring_v06)

    def t_engine_next_nudge_error():
        e = _engine()
        e.poll(now=100.5)
        e.complete({"say": "Click Settings.", "expect": "settings"}, now=101.0)
        nudge = (not e.nudge_due(now=120.0) and e.nudge_due(now=127.0))
        e.mark_nudged()
        nudge = nudge and not e.nudge_due(now=200.0)
        # Next forces a look despite cooldown/backoff.
        forced = e.force_next(now=130.0)
        act = e.poll(now=130.1)
        # Brain error keeps watching with Retry armed, Next recovers.
        a = e.complete({"say": "Coach error.", "error": True}, now=131.0)
        alive = (a["kind"] == "error" and e.state == "watching"
                 and e.retry_available)
        e.force_next(now=132.0)
        act2 = e.poll(now=132.1)
        b = e.complete({"say": "Click Display.", "expect": "display"},
                       now=133.0)
        ok = (nudge and forced and act and act["reason"] == "you tapped Next"
              and alive and act2 and act2["reason"] == "retry after error"
              and b["kind"] == "instruction" and e.step == 2
              and not e.retry_available)
        return ok, "Next forces look, 25s nudge once, error->Retry recovers"
    check("engine Next + nudge + error retry", t_engine_next_nudge_error)


    print(f"\n{sum(results)}/{len(results)} checks passed")
    return 0 if all(results) else 1
