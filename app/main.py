"""Live Coach v0.5 - beautiful panel + AUTO-GUIDANCE (hands-free).

Run GUI:      python main.py
Selftest:     python main.py --selftest

v0.5 (26 Dec 2026): Sharjeel asked for a more beautiful/professional
panel and true hands-free guidance: "it should track the live
movement on the screen, like it is guiding me through the whole
process, as i click on one button, it could see and tell me next
step, without needing me to enter prompt". So: type ONE goal, press
Start guiding, then just click. The app watches locally (mouse-click
watcher + screen-change detection); when the screen settles after a
click/change it sends ONE frame + goal + step history to the brain
and speaks/shows the next step with a highlight. wait=true stays
silent, done=true finishes. Cooldown + max-steps quota guard +
repeat suppression live in coach/autoguide.py. Manual Ask still
works anytime. Panel rebuilt pretty within tkinter: canvas gradient
header with coach avatar, rounded hover buttons, guide card with
step dots, coach card, big preview hero.

v0.4: panel excluded from Windows capture (no recursive mirror),
big preview + pop-out, thick gold highlight, status pill, shortcuts.
v0.3: REAL brain = Gemini vision via Sharjeel's own free AI Studio
key (a desktop app cannot literally call Mica as an API), Mica
coaching prompt, highlight overlay, SAPI voice out, MockBrain
fallback. v0.2.1 LIGHT: tkinter + mss + Pillow only (~7 MB).

Threading rule: capture/brain/speech threads NEVER touch tkinter.
They write thread-safe holders/queues; the UI polls with after().
Privacy: capture only on Start, indicator always visible, Pause
freezes, Stop clears frames and kills auto-guidance instantly. A
frame leaves the PC only on Ask, or in Guide mode on a settled
click/screen-change (that one frame, to Google, only with a key).
"""
import io
import queue
import sys
import threading
import time

if "--selftest" in sys.argv:
    # Headless: no tkinter import, no display needed.
    from coach.selftest import run
    sys.exit(run())

import tkinter as tk
from tkinter import ttk

from PIL import Image, ImageDraw, ImageFont, ImageTk

from coach.capture import (ScreenGrabber, process_image, ChangeDetector,
                           list_monitors, thumb_diff)
from coach.brain import MockBrain
from coach.gemini import (GeminiBrain, DEFAULT_MODEL, load_config,
                          save_config, highlight_pixels)
from coach.voice import Speaker
from coach.preview import PreviewModel, PLACEHOLDER
from coach.live import TARGET_FPS, FpsAdapter, FpsMeter, LatestFrameHolder
from coach.autoguide import AutoGuideEngine, ClickWatcher
from coach.windowfx import (COLORS, MIN_W, MIN_H, SHORTCUTS, SHORTCUT_HELP,
                            default_geometry, exclude_tk_window,
                            next_log_visible)

BG = COLORS["bg"]
PANEL = COLORS["surface_raised"]
SURFACE = COLORS["surface"]
CARD = COLORS["card"]
CARD_RAISED = COLORS["card_raised"]
BORDER = COLORS["card_border"]
FG = COLORS["text"]
MUTED = COLORS["muted"]
ACCENT = COLORS["accent"]
GOLD = COLORS["gold"]
GUIDE = COLORS["guide"]
HIGHLIGHT_SECONDS = 15
CHANGE_DIFF = 2.0  # frame-to-frame thumb diff = "screen moved"
FONT = "Segoe UI" if sys.platform.startswith("win") else "DejaVu Sans"


def _lerp_color(c1, c2, t):
    a = tuple(int(c1[i:i + 2], 16) for i in (1, 3, 5))
    b = tuple(int(c2[i:i + 2], 16) for i in (1, 3, 5))
    return "#%02x%02x%02x" % tuple(round(a[i] + (b[i] - a[i]) * t)
                                   for i in range(3))


def _rounded_rect(canvas, x0, y0, x1, y1, r, **kw):
    r = min(r, (x1 - x0) / 2, (y1 - y0) / 2)
    pts = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r,
           x1, y1, x1 - r, y1, x0 + r, y1, x0, y1, x0, y1 - r,
           x0, y0 + r, x0, y0]
    return canvas.create_polygon(pts, smooth=True, **kw)


class ToolTip:
    """Tiny hover tooltip (tkinter has none built in)."""

    def __init__(self, widget, text):
        self.widget, self.text, self.tip = widget, text, None
        widget.bind("<Enter>", self._show, add="+")
        widget.bind("<Leave>", self._hide, add="+")

    def _show(self, _event=None):
        if self.tip or not self.text:
            return
        x = self.widget.winfo_rootx() + 8
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 4
        self.tip = tk.Toplevel(self.widget)
        self.tip.overrideredirect(True)
        self.tip.attributes("-topmost", True)
        self.tip.geometry(f"+{x}+{y}")
        tk.Label(self.tip, text=self.text, bg="#000000", fg=FG,
                 font=(FONT, 9), padx=8, pady=4).pack()
        exclude_tk_window(self.tip)

    def _hide(self, _event=None):
        if self.tip:
            self.tip.destroy()
            self.tip = None


class RoundedButton(tk.Canvas):
    """Canvas-drawn rounded button with hover/press/disabled states -
    the anti-default-tkinter look, zero extra deps."""

    def __init__(self, parent, text, command, bg=ACCENT, fg="white",
                 hover=None, font_size=12, height=44, bold=True):
        super().__init__(parent, width=10, height=height, bg=BG,
                         highlightthickness=0, cursor="hand2")
        self._text, self._command = text, command
        self._bg, self._fg = bg, fg
        self._hover = hover or _lerp_color(bg, "#ffffff", 0.14)
        self._font = (FONT, font_size, "bold" if bold else "normal")
        self._enabled, self._hovering, self._pressed = True, False, False
        self.bind("<Configure>", lambda _e: self._draw())
        self.bind("<Enter>", lambda _e: self._set_hover(True))
        self.bind("<Leave>", lambda _e: self._set_hover(False))
        self.bind("<ButtonPress-1>", lambda _e: self._set_pressed(True))
        self.bind("<ButtonRelease-1>", self._release)

    def _set_hover(self, on):
        self._hovering = on
        if not on:
            self._pressed = False
        self._draw()

    def _set_pressed(self, on):
        if self._enabled:
            self._pressed = on
            self._draw()

    def _release(self, event):
        was = self._pressed
        self._pressed = False
        self._draw()
        if (was and self._enabled and self._command
                and 0 <= event.x <= self.winfo_width()
                and 0 <= event.y <= self.winfo_height()):
            self._command()

    def configure_button(self, text=None, bg=None, fg=None, enabled=None):
        if text is not None:
            self._text = text
        if bg is not None:
            self._bg = bg
            self._hover = _lerp_color(bg, "#ffffff", 0.14)
        if fg is not None:
            self._fg = fg
        if enabled is not None:
            self._enabled = bool(enabled)
            super().configure(cursor="hand2" if enabled else "arrow")
        self._draw()

    def _draw(self):
        w, h = self.winfo_width(), self.winfo_height()
        if w < 10 or h < 10:
            return
        self.delete("all")
        if not self._enabled:
            fill, fg = COLORS["surface"], MUTED
        elif self._pressed:
            fill, fg = _lerp_color(self._bg, "#000000", 0.18), self._fg
        elif self._hovering:
            fill, fg = self._hover, self._fg
        else:
            fill, fg = self._bg, self._fg
        dy = 1 if self._pressed and self._enabled else 0
        _rounded_rect(self, 1, 2 + dy, w - 1, h - 2 + dy, 12,
                      fill=fill, outline="")
        self.create_text(w / 2, h / 2 + dy, text=self._text, fill=fg,
                         font=self._font)


class CaptureWorker(threading.Thread):
    """Continuous capture loop off the UI thread. Also polls the
    mouse-click watcher in sliced waits (so clicks are not missed
    even when preview fps adapts down to 2)."""

    def __init__(self, holder, meter, adapter, detector, monitor_getter,
                 errors, click_queue=None, click_watcher=None):
        super().__init__(daemon=True, name="live-coach-capture")
        self._holder = holder
        self._meter = meter
        self._adapter = adapter
        self._detector = detector
        self._monitor_getter = monitor_getter
        self._errors = errors
        self._click_queue = click_queue
        self._click_watcher = click_watcher
        self._stop_event = threading.Event()

    def stop(self):
        self._stop_event.set()

    def _poll_click(self):
        if self._click_watcher is None or self._click_queue is None:
            return
        try:
            pos = self._click_watcher.poll()
        except Exception:
            pos = None
        if pos is not None:
            self._click_queue.put((time.time(), pos[0], pos[1]))

    def _wait(self, seconds):
        end = time.perf_counter() + seconds
        while not self._stop_event.is_set():
            self._poll_click()
            left = end - time.perf_counter()
            if left <= 0:
                return
            self._stop_event.wait(min(0.03, left))

    def run(self):
        grabber = None
        last_error_at = 0.0
        try:
            grabber = ScreenGrabber()
            while not self._stop_event.is_set():
                t0 = time.perf_counter()
                self._poll_click()
                try:
                    monitor = self._monitor_getter()
                    img = grabber.grab(monitor)
                    frame = process_image(img, monitor)
                except Exception as e:
                    now = time.time()
                    if now - last_error_at > 5:
                        last_error_at = now
                        self._errors.put(f"capture failed: {e}")
                    self._wait(0.5)
                    continue
                self._holder.set_latest(frame)
                self._meter.record(frame.ts)
                if self._detector.changed_frame(frame):
                    self._holder.set_bridge(frame)
                cost = time.perf_counter() - t0
                self._adapter.record(cost)
                remaining = self._adapter.interval - cost
                if remaining > 0:
                    self._wait(remaining)
        except Exception as e:
            self._errors.put(f"capture failed: {e}")
        finally:
            if grabber is not None:
                grabber.close()


class CoachPanel:
    def __init__(self, root):
        self.root = root
        root.title("Live Coach v0.5")
        w, h = default_geometry(root.winfo_screenwidth(),
                                root.winfo_screenheight())
        root.geometry(f"{w}x{h}")
        root.minsize(MIN_W, MIN_H)
        root.configure(bg=BG)
        root.attributes("-topmost", True)
        root.protocol("WM_DELETE_WINDOW", self._on_close)

        self.config = load_config()
        self.mock_brain = MockBrain()
        self.gemini_brain = None
        self._rebuild_brain()
        self.speaker = Speaker(log=lambda m: self.errors.put(m))
        self.detector = ChangeDetector()
        self.holder = LatestFrameHolder()
        self.meter = FpsMeter()
        self.adapter = FpsAdapter(TARGET_FPS)
        self.errors = queue.Queue()
        self.results = queue.Queue()
        self.clicks = queue.Queue()
        self.click_watcher = ClickWatcher()
        self.engine = AutoGuideEngine(
            max_steps=self.config.get("max_auto_steps", 30))
        self.guiding = False
        self.worker = None
        self.state = "idle"  # idle | sharing | paused
        self.preview_model = PreviewModel()
        self._rendered_seq = -1
        self._decoded_seq = -1
        self._decoded_img = None
        self._photo = None
        self._popout = None
        self._popout_photo = None
        self._popout_label = None
        self._last_bridge_ts = 0.0
        self._last_bridge_log = 0.0
        self._last_status_at = 0.0
        self._pulse_on = True
        self._pulse_tick = 0
        self._monitor = 1
        self._monitor_labels = {}
        self._monitor_rects = {}
        self._asking = False
        self._highlight = None
        self._highlight_until = 0.0
        self._overlay = None
        self._log_visible = False
        self._capture_excluded = None
        self._prev_thumb = None
        self._last_click_log = 0.0

        self._build_header(root)
        self._build_toolbar(root)
        self._build_controls(root)
        self._build_guide_card(root)
        self._build_preview(root)
        self._build_coach_card(root)
        self._build_ask(root)
        self._build_log_and_footer(root)

        self._bind_shortcuts()
        self._refresh_brain_label()
        self._set_reply(self._welcome_text())
        self._refresh_buttons()
        self._refresh_guide_ui()
        self._log("Ready. Nothing is captured until you press Start sharing.")
        if not self.click_watcher.available:
            self._log("Click watcher unavailable on this platform; "
                      "auto-guidance will use screen changes only.")
        self.root.after(150, self._exclude_panel_from_capture)
        self.root.after(50, self._poll)
        self.goal_entry.focus_set()

    # ============================ UI building ============================
    def _build_header(self, root):
        self.header = tk.Canvas(root, height=86, bg=BG,
                                highlightthickness=0)
        self.header.pack(fill="x")
        self.header.bind("<Configure>", lambda _e: self._draw_header())

    def _draw_header(self):
        c = self.header
        w, h = c.winfo_width(), c.winfo_height()
        if w < 50:
            return
        c.delete("all")
        # Emerald -> teal gradient band (strong saturated, no purple).
        steps = 48
        for i in range(steps):
            x0 = w * i / steps
            x1 = w * (i + 1) / steps + 1
            c.create_rectangle(x0, 0, x1, h, outline="",
                               fill=_lerp_color(COLORS["header_from"],
                                                COLORS["header_to"],
                                                i / (steps - 1)))
        # Soft gold glow circles, top-right (signature detail).
        for r, col in ((120, "#0a5c4a"), (84, "#0d6e5c"), (52, "#12836d")):
            c.create_oval(w - r, -r * 0.72, w + r * 0.4, r * 0.68,
                          fill=col, outline="")
        # Coach avatar: gold ring, deep centre, M initial.
        cx, cy, r = 48, h / 2, 27
        c.create_oval(cx - r - 3, cy - r - 3, cx + r + 3, cy + r + 3,
                      fill=GOLD, outline=GOLD, width=3)
        c.create_oval(cx - r, cy - r, cx + r, cy + r,
                      fill="#07332a", outline="")
        c.create_text(cx, cy + 1, text="M", fill=GOLD,
                      font=(FONT, 24, "bold"))
        if self.state == "sharing" or self.guiding:
            dot = "#ff5252" if self._pulse_on else "#b71c1c"
            c.create_oval(cx + r - 4, cy + r - 12, cx + r + 8, cy + r,
                          fill=dot, outline="white", width=2)
        c.create_text(92, 30, text="Live Coach", anchor="w", fill="white",
                      font=(FONT, 21, "bold"))
        c.create_text(93, 58, text="Mica guides you, step by step",
                      anchor="w", fill="#c8f2e4", font=(FONT, 10))
        # Status pill, top right.
        if self.guiding:
            label = "●  Guiding you"
            fill = "#7c2d12" if self._pulse_on else "#9a3412"
        elif self.state == "sharing":
            label = "●  Sharing — coach sees you"
            fill = COLORS["danger"] if self._pulse_on else COLORS["danger_dark"]
        elif self.state == "paused":
            label, fill = "❚❚  Paused — coach can't see you", COLORS["amber"]
        else:
            label, fill = "●  Not sharing", "#0b3d31"
        tw = 34 + len(label) * 8.4
        x1, y0, y1 = w - 16, h / 2 - 17, h / 2 + 17
        _rounded_rect(c, x1 - tw, y0, x1, y1, 17, fill=fill, outline="")
        c.create_text(x1 - tw / 2, h / 2, text=label, fill="white",
                      font=(FONT, 10, "bold"))

    def _card(self, root, pady=(0, 8)):
        outer = tk.Frame(root, bg=COLORS["shadow"])
        outer.pack(fill="x", padx=16, pady=pady)
        card = tk.Frame(outer, bg=CARD, highlightbackground=BORDER,
                        highlightthickness=1)
        card.pack(fill="x", padx=(0, 0), pady=(0, 2))
        return card

    def _build_toolbar(self, root):
        bar = self._card(root, pady=(12, 8))
        inner = tk.Frame(bar, bg=CARD)
        inner.pack(fill="x", padx=12, pady=8)
        tk.Label(inner, text="MONITOR", bg=CARD, fg=MUTED,
                 font=(FONT, 9, "bold")).pack(side="left", padx=(0, 8))
        self.monitor_box = ttk.Combobox(inner, state="readonly", width=22,
                                        font=(FONT, 10))
        self.monitor_box.pack(side="left")
        self._fill_monitors()
        self.monitor_box.bind("<<ComboboxSelected>>", self._on_monitor)
        self.btn_settings = RoundedButton(
            inner, "⚙  Settings", self.open_settings, bg=CARD_RAISED,
            fg=FG, font_size=10, height=34)
        self.btn_settings.configure(width=104)
        self.btn_settings.pack(side="right", padx=(8, 0))
        self.btn_log = RoundedButton(
            inner, "Log", self.toggle_log, bg=CARD_RAISED, fg=FG,
            font_size=10, height=34)
        self.btn_log.configure(width=56)
        self.btn_log.pack(side="right", padx=(8, 0))
        ToolTip(self.btn_settings, "Gemini key, model, auto-step limit")
        ToolTip(self.btn_log, "Show/hide session log (Ctrl+L)")
        self.speak_var = tk.BooleanVar(value=bool(self.config.get("speak", True)))
        tk.Checkbutton(
            inner, text="Speak", variable=self.speak_var,
            command=self._on_speak_toggle, bg=CARD, fg=FG,
            selectcolor=CARD_RAISED, activebackground=CARD,
            activeforeground=FG, font=(FONT, 10)).pack(side="right", padx=(8, 0))
        self.topmost_var = tk.BooleanVar(value=True)
        tk.Checkbutton(
            inner, text="Always on top", variable=self.topmost_var,
            command=self._on_topmost, bg=CARD, fg=FG,
            selectcolor=CARD_RAISED, activebackground=CARD,
            activeforeground=FG, font=(FONT, 10)).pack(side="right", padx=(8, 0))
        self.brain_label = tk.Label(root, text="", bg=BG, fg=GOLD,
                                    font=(FONT, 10, "bold"), anchor="w")
        self.brain_label.pack(fill="x", padx=18, pady=(0, 8))

    def _build_controls(self, root):
        btns = tk.Frame(root, bg=BG)
        btns.pack(fill="x", padx=16, pady=(0, 8))
        self.btn_start = RoundedButton(btns, "▶   Start sharing",
                                       self.start, bg=ACCENT, height=46)
        self.btn_pause = RoundedButton(btns, "❚❚   Pause", self.pause,
                                       bg=CARD_RAISED, fg=FG, height=46)
        self.btn_stop = RoundedButton(btns, "■   Stop", self.stop,
                                      bg=CARD_RAISED, fg=FG, height=46)
        for b, tip in ((self.btn_start, "Start sharing your screen (Ctrl+S)"),
                       (self.btn_pause, "Pause/resume sharing (Ctrl+P)"),
                       (self.btn_stop, "Stop sharing, clear frames (Ctrl+S)")):
            b.pack(side="left", expand=True, fill="x", padx=(0, 8))
            ToolTip(b, tip)
        self.btn_stop.pack_configure(padx=0)

    def _build_guide_card(self, root):
        card = self._card(root)
        # Gold left accent stripe via a thin frame.
        stripe = tk.Frame(card, bg=GUIDE, width=5)
        stripe.pack(side="left", fill="y")
        body = tk.Frame(card, bg=CARD)
        body.pack(fill="x", padx=14, pady=10)
        top = tk.Frame(body, bg=CARD)
        top.pack(fill="x")
        tk.Label(top, text="✦  GUIDE ME", bg=CARD, fg=GUIDE,
                 font=(FONT, 11, "bold")).pack(side="left")
        tk.Label(top, text="hands-free — type one goal, then just click",
                 bg=CARD, fg=MUTED, font=(FONT, 9)).pack(side="left",
                                                          padx=(10, 0))
        self.step_badge = tk.Label(top, text="", bg=CARD, fg=COLORS["teal"],
                                   font=(FONT, 11, "bold"))
        self.step_badge.pack(side="right")
        row = tk.Frame(body, bg=CARD)
        row.pack(fill="x", pady=(8, 0))
        self.goal_entry = tk.Entry(
            row, bg=CARD_RAISED, fg=FG, font=(FONT, 12),
            insertbackground=FG, relief="flat",
            highlightbackground=BORDER, highlightthickness=1,
            highlightcolor=GUIDE)
        self.goal_entry.pack(side="left", expand=True, fill="x",
                             ipady=11, ipadx=10)
        self.goal_entry.insert(0, "Guide me through these settings")
        self.goal_entry.bind("<Return>", lambda _e: self.toggle_guide())
        self.btn_guide = RoundedButton(
            row, "✦  Start guiding", self.toggle_guide, bg=GUIDE,
            fg=COLORS["guide_text"], height=44)
        self.btn_guide.configure(width=168)
        self.btn_guide.pack(side="left", padx=(8, 0))
        ToolTip(self.btn_guide, "Start/stop hands-free guidance (Ctrl+G). "
                                "After this, no prompts - just click.")
        bottom = tk.Frame(body, bg=CARD)
        bottom.pack(fill="x", pady=(8, 0))
        self.guide_status = tk.Label(
            bottom, text="Tell me your goal and press Start guiding. "
                         "I will watch your clicks and give each next step.",
            bg=CARD, fg=MUTED, font=(FONT, 10), anchor="w",
            wraplength=470, justify="left")
        self.guide_status.pack(side="left", expand=True, fill="x")
        self.dots = tk.Canvas(bottom, width=190, height=16, bg=CARD,
                              highlightthickness=0)
        self.dots.pack(side="right")

    def _draw_dots(self):
        c = self.dots
        c.delete("all")
        total = min(self.engine.max_steps, 30)
        step = self.engine.step
        for i in range(total):
            x = 6 + i * 6.2
            if i < step:
                fill = GUIDE
            elif i == step and self.guiding:
                fill = COLORS["teal"] if self._pulse_on else BORDER
            else:
                fill = BORDER
            c.create_oval(x, 4, x + 6, 10, fill=fill, outline="")

    def _build_preview(self, root):
        outer = tk.Frame(root, bg=COLORS["shadow"])
        outer.pack(fill="both", expand=True, padx=16, pady=(0, 8))
        frame = tk.Frame(outer, bg="#000000", highlightbackground=BORDER,
                         highlightthickness=1)
        frame.pack(fill="both", expand=True, pady=(0, 2))
        strip = tk.Frame(frame, bg=CARD)
        strip.pack(fill="x")
        self.live_dot = tk.Label(strip, text="●", bg=CARD, fg=MUTED,
                                 font=(FONT, 11))
        self.live_dot.pack(side="left", padx=(12, 4), pady=4)
        tk.Label(strip, text="LIVE PREVIEW", bg=CARD, fg=MUTED,
                 font=(FONT, 9, "bold")).pack(side="left", pady=4)
        self.preview_status = tk.Label(strip, text=PLACEHOLDER, bg=CARD,
                                       fg=MUTED, font=(FONT, 9))
        self.preview_status.pack(side="left", padx=(12, 0), pady=4)
        pop = tk.Button(strip, text="⛶  Big preview", bg=CARD, fg=MUTED,
                        font=(FONT, 10, "bold"), relief="flat",
                        activebackground=CARD, activeforeground=FG,
                        command=self.toggle_popout)
        pop.pack(side="right", padx=(0, 8))
        ToolTip(pop, "Pop the preview out big (Ctrl+F, or double-click "
                     "the preview)")
        self.preview_frame = tk.Frame(frame, bg="#000000")
        self.preview_frame.pack(fill="both", expand=True)
        self.preview_frame.pack_propagate(False)
        self.preview = tk.Label(
            self.preview_frame,
            text="Your screen will appear here, big and clear.\n"
                 "Press ▶ Start sharing, or ✦ Start guiding.",
            bg="#000000", fg=MUTED, font=(FONT, 13), wraplength=520,
            justify="center")
        self.preview.place(relx=0.5, rely=0.5, anchor="center")
        self.paused_label = tk.Label(
            self.preview_frame, text="❚❚  Paused", bg="#000000",
            fg=COLORS["amber"], font=(FONT, 20, "bold"), padx=16, pady=8)
        self.preview_frame.bind("<Configure>", self._on_preview_resize)
        for widget in (self.preview_frame, self.preview):
            widget.bind("<Double-Button-1>", lambda _e: self.toggle_popout())

    def _build_coach_card(self, root):
        card = self._card(root)
        body = tk.Frame(card, bg=CARD)
        body.pack(fill="x", padx=14, pady=10)
        head = tk.Frame(body, bg=CARD)
        head.pack(fill="x")
        avatar = tk.Canvas(head, width=30, height=30, bg=CARD,
                           highlightthickness=0)
        avatar.pack(side="left")
        avatar.create_oval(1, 1, 29, 29, fill=GOLD, outline=GOLD, width=2)
        avatar.create_oval(4, 4, 26, 26, fill="#07332a", outline="")
        avatar.create_text(15, 16, text="M", fill=GOLD,
                           font=(FONT, 13, "bold"))
        tk.Label(head, text="Mica", bg=CARD, fg=FG,
                 font=(FONT, 12, "bold")).pack(side="left", padx=(10, 0))
        self.coach_state = tk.Label(head, text="", bg=CARD,
                                    fg=COLORS["teal"], font=(FONT, 10))
        self.coach_state.pack(side="left", padx=(10, 0))
        self.reply = tk.Text(body, height=2, wrap="word", bg=CARD, fg=FG,
                             font=(FONT, 12), insertbackground=FG,
                             relief="flat", padx=2, pady=6,
                             borderwidth=0, highlightthickness=0)
        self.reply.pack(fill="x")

    def _build_ask(self, root):
        ask_row = tk.Frame(root, bg=BG)
        ask_row.pack(fill="x", padx=16, pady=(0, 4))
        self.question = tk.Entry(
            ask_row, bg=CARD, fg=FG, font=(FONT, 12),
            insertbackground=FG, relief="flat",
            highlightbackground=BORDER, highlightthickness=1,
            highlightcolor=ACCENT)
        self.question.pack(side="left", expand=True, fill="x", ipady=12,
                           ipadx=10)
        self.question.bind("<Return>", lambda _e: self.ask())
        self.btn_ask = RoundedButton(ask_row, "Ask  ➤", self.ask,
                                     bg=ACCENT, height=46)
        self.btn_ask.configure(width=110)
        self.btn_ask.pack(side="left", padx=(8, 0))
        ToolTip(self.btn_ask, "Ask manually anytime (Enter). "
                              "Auto-guidance pauses briefly.")
        self.progress = ttk.Progressbar(root, mode="indeterminate")
        tk.Label(root, text="Manual ask still works during guidance — "
                            "or just click and I will keep guiding you.",
                 bg=BG, fg=MUTED, font=(FONT, 9), anchor="w").pack(
                     fill="x", padx=18)

    def _build_log_and_footer(self, root):
        self.log_frame = tk.Frame(root, bg=BG)
        tk.Label(self.log_frame, text="SESSION LOG", bg=BG, fg=MUTED,
                 font=(FONT, 9, "bold"), anchor="w").pack(
                     fill="x", pady=(8, 4))
        self.log = tk.Text(self.log_frame, height=6, wrap="word",
                           bg=CARD, fg=MUTED, font=(FONT, 9),
                           insertbackground=FG, relief="flat",
                           padx=8, pady=6, highlightbackground=BORDER,
                           highlightthickness=1)
        self.log.configure(state="disabled")
        self.log.pack(fill="x")
        self.footer = tk.Label(root, text=SHORTCUT_HELP, bg=BG, fg=MUTED,
                               font=(FONT, 9), anchor="center")
        self.footer.pack(fill="x", padx=16, pady=(8, 12))

    # -- shortcuts / log / pop-out --------------------------------------
    def _bind_shortcuts(self):
        actions = {
            "pause_resume": self._shortcut_pause,
            "start_stop": self._shortcut_start_stop,
            "toggle_log": self.toggle_log,
            "toggle_guide": self.toggle_guide,
            "popout_preview": self.toggle_popout,
            "escape": self._shortcut_escape,
        }
        for seq, name in SHORTCUTS.items():
            if name in actions:  # <Return> stays on the entries
                self.root.bind_all(seq, lambda _e, a=actions[name]: a())

    def _shortcut_pause(self):
        if self.state == "sharing":
            self.pause()
        elif self.state == "paused":
            self.start()

    def _shortcut_start_stop(self):
        if self.state == "idle":
            self.start()
        else:
            self.stop()

    def _shortcut_escape(self):
        if self._popout is not None:
            self._close_popout()
        elif self._highlight:
            self._clear_highlight()

    def toggle_log(self):
        self._log_visible = next_log_visible(self._log_visible)
        if self._log_visible:
            self.log_frame.pack(fill="x", padx=16, pady=(0, 4),
                                before=self.footer)
            self.btn_log.configure_button(fg=COLORS["ok"])
        else:
            self.log_frame.pack_forget()
            self.btn_log.configure_button(fg=FG)

    def toggle_popout(self):
        if self._popout is not None:
            self._close_popout()
            return
        win = tk.Toplevel(self.root)
        win.title("Live Coach - big preview (double-click or Esc to close)")
        sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
        win.geometry(f"{int(sw * 0.92)}x{int(sh * 0.88)}+"
                     f"{int(sw * 0.04)}+{int(sh * 0.04)}")
        win.configure(bg="#000000")
        win.attributes("-topmost", bool(self.topmost_var.get()))
        self._popout_label = tk.Label(
            win, text="Start sharing to see your screen here, big.",
            bg="#000000", fg=MUTED, font=(FONT, 16), wraplength=700,
            justify="center")
        self._popout_label.pack(fill="both", expand=True)
        win.bind("<Double-Button-1>", lambda _e: self._close_popout())
        win.bind("<Escape>", lambda _e: self._close_popout())
        win.bind("<Configure>", lambda _e: self._show_preview_frame())
        win.protocol("WM_DELETE_WINDOW", self._close_popout)
        self._popout = win
        exclude_tk_window(win)
        self._show_preview_frame()
        self._log("Big preview opened (Ctrl+F or double-click to close).")

    def _close_popout(self):
        if self._popout is not None:
            try:
                self._popout.destroy()
            except Exception:
                pass
        self._popout = None
        self._popout_label = None
        self._popout_photo = None

    def _exclude_panel_from_capture(self):
        ok, msg = exclude_tk_window(self.root)
        self._capture_excluded = ok
        if ok:
            self._log("Panel hidden from screen capture: the preview and "
                      "the coach see only your screen, not this panel.")
        else:
            self._log(f"Panel may appear in the preview ({msg}). "
                      "Everything else works as before.")

    # -- brain / config -------------------------------------------------
    def _rebuild_brain(self):
        key = (self.config.get("api_key") or "").strip()
        self.gemini_brain = (GeminiBrain(key, self.config.get("model"))
                             if key else None)

    @property
    def brain(self):
        return self.gemini_brain or self.mock_brain

    def _welcome_text(self):
        if self.gemini_brain:
            return (f"Real brain ready ({self.gemini_brain.model}). "
                    "Type your goal above and press Start guiding - "
                    "then just click, I will give each next step.")
        return ("Add your free Gemini key in Settings to switch on the "
                "real brain. Until then MockBrain guides locally.")

    def _refresh_brain_label(self):
        if self.gemini_brain:
            self.brain_label.configure(
                text=f"Real brain: Gemini ({self.gemini_brain.model})",
                fg="#7ee2a8")
        else:
            self.brain_label.configure(
                text="Add your free Gemini key in Settings (MockBrain for now)")

    def _on_speak_toggle(self):
        self.config["speak"] = bool(self.speak_var.get())
        if not self.speak_var.get():
            self.speaker.stop()
        try:
            self.config = save_config(self.config)
        except Exception:
            pass

    # -- settings dialog --------------------------------------------------
    def open_settings(self):
        win = tk.Toplevel(self.root)
        win.title("Live Coach Settings")
        win.configure(bg=BG)
        win.geometry("560x470")
        win.attributes("-topmost", True)
        win.transient(self.root)
        win.after(100, lambda: exclude_tk_window(win))

        tk.Label(win, text="Gemini API key (free, from aistudio.google.com/apikey)",
                 bg=BG, fg=FG, anchor="w").pack(fill="x", padx=12, pady=(12, 2))
        key_var = tk.StringVar(value=self.config.get("api_key", ""))
        tk.Entry(win, textvariable=key_var, show="*", bg=PANEL, fg=FG,
                 insertbackground=FG, relief="flat").pack(fill="x", padx=12, ipady=6)
        tk.Label(win, text="Stored only in config.json on this PC. Never "
                           "share this key in chat or anywhere else.",
                 bg=BG, fg=MUTED, font=(FONT, 9), anchor="w",
                 wraplength=490, justify="left").pack(fill="x", padx=12, pady=4)

        tk.Label(win, text="Model", bg=BG, fg=FG, anchor="w").pack(
            fill="x", padx=12, pady=(8, 2))
        model_var = tk.StringVar(value=self.config.get("model", DEFAULT_MODEL))
        tk.Entry(win, textvariable=model_var, bg=PANEL, fg=FG,
                 insertbackground=FG, relief="flat").pack(fill="x", padx=12, ipady=6)
        tk.Label(win, text=f"Default {DEFAULT_MODEL} (free tier, high daily "
                           "quota - best for auto-guidance). "
                           "gemini-3-flash-preview is smarter but only "
                           "~20 free asks/day.",
                 bg=BG, fg=MUTED, font=(FONT, 9), anchor="w",
                 wraplength=490, justify="left").pack(fill="x", padx=12, pady=4)

        tk.Label(win, text="Max auto steps per guiding session (quota guard)",
                 bg=BG, fg=FG, anchor="w").pack(fill="x", padx=12, pady=(8, 2))
        steps_var = tk.StringVar(
            value=str(self.config.get("max_auto_steps", 30)))
        tk.Entry(win, textvariable=steps_var, bg=PANEL, fg=FG,
                 insertbackground=FG, relief="flat").pack(fill="x", padx=12, ipady=6)
        tk.Label(win, text="Each auto step is one Gemini call. 30 is a "
                           "good balance; the cooldown also protects "
                           "your free daily quota.",
                 bg=BG, fg=MUTED, font=(FONT, 9), anchor="w",
                 wraplength=490, justify="left").pack(fill="x", padx=12, pady=4)

        status = tk.Label(win, text="", bg=BG, fg=GOLD, anchor="w",
                          wraplength=490, justify="left")
        status.pack(fill="x", padx=12, pady=6)

        def do_test():
            status.configure(text="Testing key with Gemini...")
            brain = GeminiBrain(key_var.get().strip(),
                                model_var.get().strip() or DEFAULT_MODEL)

            def work():
                ok, msg = brain.test_key()
                self.results.put(("settings_test", (ok, msg, status)))
            threading.Thread(target=work, daemon=True).start()

        def do_save():
            self.config = save_config({
                "api_key": key_var.get(),
                "model": model_var.get(),
                "speak": bool(self.speak_var.get()),
                "max_auto_steps": steps_var.get()})
            self.engine.max_steps = self.config["max_auto_steps"]
            self._rebuild_brain()
            self._refresh_brain_label()
            self._set_reply(self._welcome_text())
            self._draw_dots()
            self._log("Settings saved. " +
                      ("Real brain on." if self.gemini_brain
                       else "No key - MockBrain."))
            win.destroy()

        btns = tk.Frame(win, bg=BG)
        btns.pack(fill="x", padx=12, pady=10)
        tk.Button(btns, text="Test key", command=do_test, bg=PANEL,
                  fg=FG, padx=14).pack(side="left")
        tk.Button(btns, text="Save", command=do_save, bg=ACCENT, fg="white",
                  font=(FONT, 10, "bold"), padx=18).pack(side="right")

    # -- setup helpers -------------------------------------------------
    def _fill_monitors(self):
        try:
            mons = list_monitors()
            labels = ["All monitors combined"]
            self._monitor_labels[labels[0]] = 0
            self._monitor_rects[0] = mons[0]
            for i in range(1, len(mons)):
                label = f"Monitor {i} ({mons[i]['width']}x{mons[i]['height']})"
                labels.append(label)
                self._monitor_labels[label] = i
                self._monitor_rects[i] = mons[i]
            self.monitor_box["values"] = labels
            self.monitor_box.current(1 if len(mons) > 1 else 0)
        except Exception as e:
            self._monitor_labels = {"Monitor 1": 1}
            self.monitor_box["values"] = ["Monitor 1"]
            self.monitor_box.current(0)
            self._pending_log = f"monitor list failed: {e}"
        self._monitor = self._monitor_labels.get(self.monitor_box.get(), 1)

    def _on_monitor(self, _event=None):
        self._monitor = self._monitor_labels.get(self.monitor_box.get(), 1)
        self._clear_highlight()
        self._log(f"Monitor set to {self.monitor_box.get()}.")

    def _on_topmost(self):
        self.root.attributes("-topmost", bool(self.topmost_var.get()))

    # -- logging / reply / buttons --------------------------------------
    def _log(self, msg):
        self.log.configure(state="normal")
        self.log.insert("end", msg + "\n")
        lines = int(self.log.index("end-1c").split(".")[0])
        if lines > 200:
            self.log.delete("1.0", f"{lines - 200}.0")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _set_reply(self, text):
        self.reply.configure(state="normal")
        self.reply.delete("1.0", "end")
        self.reply.insert("1.0", text)
        self.reply.configure(state="disabled")

    def _refresh_buttons(self):
        sharing = self.state == "sharing"
        self.btn_start.configure_button(
            enabled=not sharing,
            bg=ACCENT,
            text="▶   Resume" if self.state == "paused" else "▶   Start sharing")
        self.btn_pause.configure_button(enabled=sharing, bg=CARD_RAISED)
        active = self.state in ("sharing", "paused")
        self.btn_stop.configure_button(enabled=active, bg=CARD_RAISED)
        self.live_dot.configure(
            fg="#ff5252" if sharing else
            COLORS["amber"] if self.state == "paused" else MUTED)
        self._draw_header()

    def _refresh_guide_ui(self):
        if self.guiding:
            self.btn_guide.configure_button(text="■  Stop guiding",
                                            bg=COLORS["danger"], fg="white")
            self.step_badge.configure(
                text=f"Step {max(1, self.engine.step)}"
                     if self.engine.step else "Starting…")
        else:
            self.btn_guide.configure_button(text="✦  Start guiding",
                                            bg=GUIDE,
                                            fg=COLORS["guide_text"])
            self.step_badge.configure(
                text=f"Step {self.engine.step}" if self.engine.step else "")
        status = self.engine.status_text()
        if status:
            self.guide_status.configure(text=status, fg=COLORS["teal"]
                                        if self.guiding else MUTED)
        self._draw_dots()
        self._draw_header()

    # -- preview rendering (UI thread only) -----------------------------
    def _refresh_preview_status(self):
        # Compact strip text so it never collides with Big preview.
        f = self.preview_model.frame
        if f is None:
            text = PLACEHOLDER
        elif self.preview_model.mode == "paused":
            text = f"Paused • {f.width}x{f.height}"
        else:
            text = f"{f.width}x{f.height} • {self.meter.fps():.1f} fps"
        self.preview_status.configure(text=text)

    def _decoded(self, frame):
        if self._decoded_seq != self._rendered_seq or self._decoded_img is None:
            self._decoded_img = Image.open(io.BytesIO(frame.jpeg)).convert("RGB")
            self._decoded_seq = self._rendered_seq
        return self._decoded_img

    @staticmethod
    def _chip_font(size):
        for path in ("C:/Windows/Fonts/segoeuib.ttf",
                     "C:/Windows/Fonts/arialbd.ttf",
                     "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"):
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                continue
        return ImageFont.load_default()

    def _draw_highlight_on(self, img):
        if not self._highlight or time.time() > self._highlight_until:
            return img
        img = img.copy()
        d = ImageDraw.Draw(img)
        x0, y0, x1, y1 = highlight_pixels(self._highlight, img.width, img.height)
        thick = max(4, img.width // 200)
        gold = (255, 196, 0)
        d.rectangle([x0 - thick, y0 - thick, x1 + thick, y1 + thick],
                    outline=(0, 0, 0), width=thick)
        d.rectangle([x0, y0, x1, y1], outline=gold, width=thick)
        label = self._highlight.get("label", "")
        if label:
            font = self._chip_font(max(18, img.width // 48))
            pad = max(6, img.width // 160)
            tb = d.textbbox((0, 0), label, font=font)
            tw, th = tb[2] - tb[0], tb[3] - tb[1]
            chip_h = th + pad * 2
            cy = y0 - chip_h - thick - 2
            if cy < 0:
                cy = min(img.height - chip_h, y1 + thick + 2)
            cx = max(0, min(x0, img.width - tw - pad * 2))
            d.rectangle([cx, cy, cx + tw + pad * 2, cy + chip_h], fill=gold)
            d.text((cx + pad - tb[0], cy + pad - tb[1]), label,
                   fill=(0, 0, 0), font=font)
        return img

    def _fit_photo(self, img, box_w, box_h):
        w, h = max(50, box_w - 4), max(50, box_h - 4)
        scale = min(w / img.width, h / img.height)
        size = (max(1, round(img.width * scale)),
                max(1, round(img.height * scale)))
        resample = (Image.LANCZOS if self.preview_model.mode == "paused"
                    else Image.BILINEAR)
        return ImageTk.PhotoImage(img.resize(size, resample))

    def _show_preview_frame(self):
        frame = self.preview_model.frame
        if frame is None:
            self._photo = None
            self.preview.configure(
                image="",
                text="Your screen will appear here, big and clear.\n"
                     "Press ▶ Start sharing, or ✦ Start guiding.")
            self.paused_label.place_forget()
            if self._popout_label is not None:
                self._popout_photo = None
                self._popout_label.configure(
                    image="", text="Start sharing to see your screen "
                                   "here, big.")
            self._refresh_preview_status()
            return
        img = self._decoded(frame)
        if self.preview_model.mode == "paused":
            img = img.convert("L").convert("RGB")
        img = self._draw_highlight_on(img)
        self._photo = self._fit_photo(img, self.preview_frame.winfo_width(),
                                      self.preview_frame.winfo_height())
        self.preview.configure(image=self._photo, text="")
        if self._popout is not None and self._popout_label is not None:
            try:
                self._popout_photo = self._fit_photo(
                    img, self._popout.winfo_width(),
                    self._popout.winfo_height())
                self._popout_label.configure(image=self._popout_photo,
                                             text="")
            except tk.TclError:
                self._close_popout()
        if self.preview_model.mode == "paused":
            self.paused_label.place(relx=0.5, rely=0.5, anchor="center")
            self.paused_label.lift()
        else:
            self.paused_label.place_forget()
        self._refresh_preview_status()

    def _on_preview_resize(self, _event=None):
        if self.preview_model.frame is not None:
            self._show_preview_frame()

    # -- highlight overlay on the real screen (best effort) -------------
    def _show_overlay(self):
        self._hide_overlay()
        rect = self._monitor_rects.get(self._monitor)
        if not self._highlight or not rect:
            return
        try:
            x0, y0, x1, y1 = highlight_pixels(
                self._highlight, rect["width"], rect["height"])
            x0 += rect.get("left", 0)
            x1 += rect.get("left", 0)
            y0 += rect.get("top", 0)
            y1 += rect.get("top", 0)
            win = tk.Toplevel(self.root)
            win.overrideredirect(True)
            win.attributes("-topmost", True)
            win.geometry(f"{max(10, x1 - x0)}x{max(10, y1 - y0)}+{x0}+{y0}")
            try:
                win.attributes("-transparentcolor", "magenta")
                bg = "magenta"
            except tk.TclError:
                win.attributes("-alpha", 0.25)
                bg = GOLD
            canvas = tk.Canvas(win, bg=bg, highlightthickness=0)
            canvas.pack(fill="both", expand=True)
            canvas.create_rectangle(3, 3, max(8, x1 - x0 - 3),
                                    max(8, y1 - y0 - 3),
                                    outline="#000000", width=9)
            canvas.create_rectangle(3, 3, max(8, x1 - x0 - 3),
                                    max(8, y1 - y0 - 3),
                                    outline=GOLD, width=5)
            label = self._highlight.get("label", "")
            if label:
                canvas.create_rectangle(6, 6, 18 + 10 * len(label), 36,
                                        fill=GOLD, outline=GOLD)
                canvas.create_text(12, 21, text=label, anchor="w",
                                   fill="#000000",
                                   font=(FONT, 13, "bold"))
            self._make_click_through(win)
            exclude_tk_window(win)
            self._overlay = win
        except Exception as e:
            self._log(f"overlay unavailable ({e}); highlight is on the preview.")

    def _make_click_through(self, win):
        if not sys.platform.startswith("win"):
            return
        try:
            import ctypes
            hwnd = win.winfo_id()
            style = ctypes.windll.user32.GetWindowLongW(hwnd, -20)
            ctypes.windll.user32.SetWindowLongW(
                hwnd, -20, style | 0x80000 | 0x20)
        except Exception:
            pass

    def _hide_overlay(self):
        if self._overlay is not None:
            try:
                self._overlay.destroy()
            except Exception:
                pass
            self._overlay = None

    def _clear_highlight(self):
        self._highlight = None
        self._highlight_until = 0.0
        self._hide_overlay()
        if self.preview_model.frame is not None:
            self._show_preview_frame()

    def _apply_highlight(self, result):
        if result.get("highlight") and not result.get("error"):
            self._highlight = result["highlight"]
            # While guiding, the box stays until the next step replaces
            # it; manual Ask highlights auto-clear after 15s.
            self._highlight_until = (time.time() + 3600 if self.guiding
                                     else time.time() + HIGHLIGHT_SECONDS)
            self._show_overlay()
            if self.preview_model.frame is not None:
                self._show_preview_frame()
            self._log(f"highlight: {self._highlight.get('label', '')}")
        else:
            self._clear_highlight()

    # -- auto-guidance ----------------------------------------------------
    def toggle_guide(self):
        if self.guiding:
            self.stop_guiding("stopped by you")
        else:
            self.start_guiding()

    def start_guiding(self):
        goal = self.goal_entry.get().strip()
        if not goal:
            self._set_reply("Type your goal first - for example "
                            "“help me create a new repo” - then press "
                            "Start guiding.")
            self.goal_entry.focus_set()
            return
        if self.state != "sharing":
            self.start()
        self.engine.max_steps = self.config.get("max_auto_steps", 30)
        self.engine.start(goal)
        self.guiding = True
        self._prev_thumb = None
        self.coach_state.configure(text="watching your screen…")
        self._log(f"Auto-guidance started. Goal: {goal} "
                  f"(max {self.engine.max_steps} auto steps, "
                  f"click watcher {'on' if self.click_watcher.available else 'off - screen changes only'})")
        self._refresh_guide_ui()

    def stop_guiding(self, why=""):
        if not self.guiding and self.engine.state == "idle":
            return
        self.guiding = False
        if self.engine.state not in ("done", "exhausted"):
            self.engine.stop()
        self.coach_state.configure(text="")
        self.progress.stop()
        self.progress.pack_forget()
        if why:
            self._log(f"Auto-guidance {why}. "
                      f"({self.engine.calls} auto calls, "
                      f"{self.engine.step} steps given)")
            if self.engine.state == "idle":
                self.guide_status.configure(
                    text="Guidance stopped. Press Start guiding "
                         "whenever you want me to continue.",
                    fg=MUTED)
        self._refresh_guide_ui()

    def _point_in_panel(self, x, y):
        if x is None or y is None:
            return False
        for win in (self.root, self._popout):
            if win is None:
                continue
            try:
                rx, ry = win.winfo_rootx(), win.winfo_rooty()
                if (rx <= x <= rx + win.winfo_width()
                        and ry <= y <= ry + win.winfo_height()):
                    return True
            except tk.TclError:
                pass
        return False

    def _drain_clicks(self):
        try:
            while True:
                ts, x, y = self.clicks.get_nowait()
                if not self.guiding or self.state != "sharing":
                    continue
                if self._point_in_panel(x, y):
                    continue  # clicks on the coach panel itself
                self.engine.observe(now=ts, clicked=True)
                if ts - self._last_click_log > 2.0:
                    self._last_click_log = ts
                    self._log("click detected - watching for the screen "
                              "to settle…")
        except queue.Empty:
            pass

    def _maybe_fire_guide(self):
        if not self.guiding or self.state != "sharing" or self._asking:
            return
        frame = self.holder.latest
        if frame is None:
            return
        action = self.engine.poll()
        if action is None:
            if self.engine.state == "exhausted":
                self._set_reply(self.engine.status_text())
                self.stop_guiding("paused by quota guard")
            return
        reason = action["reason"]
        self.coach_state.configure(text="looking at your screen…")
        self.guide_status.configure(
            text=f"Looking… ({reason})", fg=COLORS["teal"])
        self.progress.pack(fill="x", padx=16, pady=(4, 0))
        self.progress.start(12)
        self._log(f"auto-call #{action['call']} ({reason}): sending "
                  f"settled frame {frame.width}x{frame.height}")
        brain, goal = self.brain, self.engine.goal
        history = list(self.engine.history)

        def work():
            try:
                result = brain.guide(goal, history, frame, reason)
            except Exception as e:
                result = {"say": f"Coach error: {e}. Auto-guidance stopped.",
                          "highlight": None, "done": False,
                          "wait": False, "error": True}
            self.results.put(("guide", result))

        threading.Thread(target=work, daemon=True,
                         name="live-coach-guide").start()
        self._refresh_guide_ui()

    def _on_guide_result(self, result):
        self.progress.stop()
        self.progress.pack_forget()
        action = self.engine.complete(result)
        kind = action["kind"]
        if kind == "instruction":
            say = action["say"]
            self._set_reply(say)
            self._apply_highlight(result)
            self.coach_state.configure(
                text=f"step {action['step']} - your turn, click when ready")
            self._log(f"auto step {action['step']}: {say[:100]}")
            if self.speak_var.get() and say:
                self.speaker.speak(say)
            if action.get("exhausted_after"):
                self._log("Quota guard: max auto steps reached.")
                self.stop_guiding("paused by quota guard")
                self.guide_status.configure(
                    text=self.engine.status_text() if
                    self.engine.state == "exhausted" else
                    f"Guiding paused after {self.engine.calls} auto steps "
                    "(quota guard). Press Start guiding to continue.",
                    fg=GOLD)
                return
        elif kind == "done":
            say = action.get("say") or "Goal complete. Well done!"
            self._set_reply(say)
            self._clear_highlight()
            self.coach_state.configure(text="goal complete ✓")
            self._log(f"auto-guidance done in {self.engine.step} steps "
                      f"({self.engine.calls} calls).")
            if self.speak_var.get():
                self.speaker.speak(say)
            self.guiding = False
            self._refresh_guide_ui()
            return
        elif kind == "wait":
            self.coach_state.configure(text="watching your screen…")
            self._log("auto: screen unchanged/loading - waiting silently.")
        elif kind == "suppressed":
            self.coach_state.configure(text="watching your screen…")
            self._log("auto: same instruction as last step - not "
                      "repeating it, waiting longer.")
        elif kind == "error":
            say = action.get("say") or "Auto-guidance stopped."
            self._set_reply(say)
            self.coach_state.configure(text="")
            self._log(f"auto-guidance stopped on error: {say[:120]}")
            self.guiding = False
            self.guide_status.configure(
                text="Guidance stopped (see message above). Fix it, "
                     "then press Start guiding again.", fg=GOLD)
            self._refresh_guide_ui()
            return
        self._refresh_guide_ui()

    # -- UI poll ---------------------------------------------------------
    def _poll(self):
        try:
            while True:
                self._log(self.errors.get_nowait())
        except queue.Empty:
            pass
        try:
            while True:
                kind, payload = self.results.get_nowait()
                if kind == "ask":
                    self._on_ask_result(payload)
                elif kind == "guide":
                    self._on_guide_result(payload)
                elif kind == "settings_test":
                    ok, msg, status = payload
                    try:
                        status.configure(text=("✓ " if ok else "✗ ") + msg,
                                         fg="#7ee2a8" if ok else "#ff9d9d")
                    except tk.TclError:
                        self._log(msg)
        except queue.Empty:
            pass

        self._drain_clicks()

        if self.state == "sharing":
            seq = self.holder.seq
            if seq != self._rendered_seq:
                self._rendered_seq = seq
                frame = self.holder.latest
                if frame is not None:
                    self.preview_model.set_frame(frame)
                    self._show_preview_frame()
                    if self.guiding and frame.thumb:
                        if (self._prev_thumb is not None
                                and thumb_diff(frame.thumb,
                                               self._prev_thumb)
                                >= CHANGE_DIFF):
                            self.engine.observe(changed=True)
                        self._prev_thumb = frame.thumb
            bridge = self.holder.bridge
            if bridge is not None and bridge.ts != self._last_bridge_ts:
                self._last_bridge_ts = bridge.ts
                now = time.time()
                if now - self._last_bridge_log >= 2.0:
                    self._last_bridge_log = now
                    self._log(f"significant change: bridge frame updated "
                              f"{bridge.width}x{bridge.height}, {bridge.size_kb:.0f} KB "
                              f"(preview {self.meter.fps():.1f} fps, "
                              f"capture rate {self.adapter.fps} fps)")

        self._maybe_fire_guide()

        if self._highlight and time.time() > self._highlight_until:
            self._clear_highlight()

        now = time.time()
        if now - self._last_status_at >= 0.5:
            self._last_status_at = now
            self._refresh_preview_status()
            self._pulse_on = not self._pulse_on
            self._pulse_tick += 1
            if self.state == "sharing" or self.guiding:
                self._draw_header()
                self._draw_dots()
                if self.guiding and self.engine.state == "looking":
                    dots = "." * (1 + self._pulse_tick % 3)
                    self.coach_state.configure(
                        text=f"looking at your screen{dots}")
        self.root.after(50, self._poll)

    # -- capture worker lifecycle --------------------------------------
    def _start_worker(self):
        self._stop_worker()
        self.adapter.reset()
        self.meter.reset()
        self._rendered_seq = -1
        self._decoded_seq = -1
        self._decoded_img = None
        self._prev_thumb = None
        self.worker = CaptureWorker(self.holder, self.meter, self.adapter,
                                    self.detector, lambda: self._monitor,
                                    self.errors, click_queue=self.clicks,
                                    click_watcher=self.click_watcher)
        self.worker.start()

    def _stop_worker(self):
        if self.worker is not None:
            self.worker.stop()
            self.worker.join(timeout=2.0)
            self.worker = None

    # -- session controls ----------------------------------------------
    def start(self):
        self.state = "sharing"
        self.preview_model.start()
        self._show_preview_frame()
        self.detector.reset()
        self._last_bridge_ts = 0.0
        self._start_worker()
        self.brain.event("started")
        self._log(f"Sharing started. Live preview at up to {TARGET_FPS} fps "
                  f"(local only; coach gets latest frame on Ask, or on "
                  f"settled clicks while guiding).")
        self._refresh_buttons()

    def pause(self):
        self.stop_guiding("stopped - sharing paused")
        self.state = "paused"
        self._stop_worker()
        self.speaker.stop()
        self._clear_highlight()
        self.preview_model.pause()
        self._show_preview_frame()
        self.brain.event("paused")
        self._log("Paused. Capture stopped, preview frozen.")
        self._refresh_buttons()

    def stop(self):
        self.stop_guiding("stopped - sharing stopped")
        self.state = "idle"
        self._stop_worker()
        self.speaker.stop()
        self._clear_highlight()
        self.holder.clear()
        self.meter.reset()
        self.preview_model.stop()
        self._decoded_img = None
        self._show_preview_frame()
        self.detector.reset()
        self.brain.event("stopped")
        self._log("Stopped. Frames cleared from memory.")
        self._refresh_buttons()

    # -- manual ask (async; pauses auto briefly) -------------------------
    def ask(self):
        q = self.question.get().strip()
        if not q or self._asking:
            return
        self.speaker.stop()
        self._clear_highlight()
        frame = self.holder.latest if self.state == "sharing" else None
        if self.gemini_brain and frame is None:
            self._set_reply("Press Start sharing first, then ask - I need "
                            "to see your screen to guide you.")
            return
        if self.guiding:
            self.engine.suspend(12)  # auto pauses while you ask manually
            self._log("Manual ask - auto-guidance paused briefly.")
        self._asking = True
        self.btn_ask.configure_button(enabled=False, text="Thinking…")
        self.progress.pack(fill="x", padx=16, pady=(4, 0))
        self.progress.start(12)
        self._set_reply("Thinking… looking at your screen." if frame
                        else "Thinking…")
        self._log(f"asked: {q}")
        self.question.delete(0, "end")
        brain = self.brain

        def work():
            try:
                result = brain.ask(q, frame)
            except Exception as e:
                result = {"say": f"Coach error: {e}. Press Ask again.",
                          "highlight": None, "done": False, "error": True}
            self.results.put(("ask", result))

        threading.Thread(target=work, daemon=True,
                         name="live-coach-ask").start()

    def _on_ask_result(self, result):
        self._asking = False
        self.btn_ask.configure_button(enabled=True, text="Ask  ➤")
        self.progress.stop()
        self.progress.pack_forget()
        say = result.get("say", "")
        self._set_reply(say)
        self._apply_highlight(result)
        if self.speak_var.get() and say:
            self.speaker.speak(say)
        if self.guiding:
            self.coach_state.configure(text="watching your screen…")
            self._refresh_guide_ui()

    def _on_close(self):
        self.stop()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    panel = CoachPanel(root)
    if getattr(panel, "_pending_log", None):
        panel._log(panel._pending_log)
    root.mainloop()
