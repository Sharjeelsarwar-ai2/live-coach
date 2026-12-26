"""Window effects + layout constants for Live Coach v0.4 (headless-safe).

Capture exclusion: on Windows 10 2004+, SetWindowDisplayAffinity with
WDA_EXCLUDEFROMCAPTURE removes a window from screen capture entirely -
the coach panel stops appearing in its own preview (no recursive
mirror) and the frame sent to Gemini contains only Sharjeel's screen.
Best effort: any failure returns (False, reason) and the app logs it
and carries on exactly like v0.3.

Design tokens follow a constrained scale (spacing 4/8/16/24, type
9/10/11/13/16/20) so the panel reads professional in tkinter limits.
"""
import sys

WDA_NONE = 0x00000000
WDA_MONITOR = 0x00000001
WDA_EXCLUDEFROMCAPTURE = 0x00000011

# --- design tokens ---------------------------------------------------
SPACING = (4, 8, 16, 24, 32)
TYPE_SCALE = (9, 10, 11, 13, 16, 20)
COLORS = {
    "bg": "#0f1115",
    "surface": "#171a21",
    "surface_raised": "#1e222c",
    "border": "#2b303d",
    "text": "#eef1f6",
    "muted": "#9aa4b5",
    "accent": "#16a34a",        # strong saturated green (Start / Ask)
    "accent_hover": "#15803d",
    "danger": "#dc2626",        # sharing
    "danger_dark": "#7f1d1d",
    "amber": "#d97706",         # paused
    "grey_pill": "#2b303d",     # not sharing
    "gold": "#ffc400",          # highlight
    "ok": "#4ade80",
    "error": "#f87171",
    # v0.5 beautiful panel: emerald->teal header (strong, saturated;
    # no purple/pastel/rainbow), gold guide signature, layered cards.
    "header_from": "#064e3b",
    "header_to": "#0e7490",
    "card": "#131a26",
    "card_raised": "#1a2334",
    "card_border": "#27344a",
    "guide": "#f5b301",
    "guide_hover": "#ffc61a",
    "guide_text": "#1a1400",
    "teal": "#14b8a6",
    "shadow": "#05070a",
    # v0.6 alert chips: error reader (red) / off-track go-back (amber)
    "error_chip_bg": "#7f1d1d",
    "error_chip_fg": "#fecaca",
    "offtrack_chip_bg": "#78350f",
    "offtrack_chip_fg": "#fde68a",
}
# Default window: big enough that the preview is the hero, adaptive to
# the actual screen so it never opens larger than the display.
DEFAULT_W, DEFAULT_H = 760, 1040  # v0.6 guide card taller
MIN_W, MIN_H = 560, 700


def default_geometry(screen_w, screen_h):
    """(width, height) for first open, clamped to 94% of the screen."""
    w = max(MIN_W, min(DEFAULT_W, int(screen_w * 0.94))) if screen_w else DEFAULT_W
    h = max(MIN_H, min(DEFAULT_H, int(screen_h * 0.94))) if screen_h else DEFAULT_H
    return w, h


# --- keyboard shortcuts (single source of truth, shown in footer) ----
SHORTCUTS = {
    "<Return>": "ask",
    "<Control-p>": "pause_resume",
    "<Control-s>": "start_stop",
    "<Control-l>": "toggle_log",
    "<Control-g>": "toggle_guide",
    "<Control-f>": "popout_preview",
    "<F11>": "popout_preview",
    "<Escape>": "escape",
    "<F8>": "voice_talk",          # hold to talk (press/release)
    "<Control-space>": "voice_talk",
}
SHORTCUT_HELP = ("Enter ask  •  Ctrl+G guide  •  hold F8 talk  •  "
                 "Ctrl+P pause  •  Ctrl+S start/stop  •  "
                 "Ctrl+F preview  •  Ctrl+L log")


def next_log_visible(current):
    """Session log is hidden by default; Ctrl+L / Log button flips it."""
    return not bool(current)


# --- capture exclusion ------------------------------------------------
def exclude_from_capture(hwnd, platform=None, user32=None):
    """Ask Windows to leave `hwnd` out of screen capture.

    Returns (ok, message). Never raises: non-Windows, a missing API
    (older Windows), or a refused call all degrade to v0.3 behaviour
    (panel visible in preview) with an honest log line.
    """
    platform = sys.platform if platform is None else platform
    if not str(platform).startswith("win"):
        return False, "capture exclusion is Windows-only"
    if not hwnd:
        return False, "no window handle"
    try:
        if user32 is None:
            import ctypes
            user32 = ctypes.windll.user32
        ok = user32.SetWindowDisplayAffinity(int(hwnd), WDA_EXCLUDEFROMCAPTURE)
    except Exception as e:
        return False, f"SetWindowDisplayAffinity unavailable ({e})"
    if ok:
        return True, "window excluded from capture"
    return False, "Windows refused capture exclusion (needs Windows 10 2004+)"


def tk_window_handles(win):
    """HWND candidates for a tkinter toplevel on Windows.

    winfo_id() is the Tk child window; the decorated top-level frame is
    its parent. Affinity must be set on the top-level, so return both
    (parent first) and let the caller apply to each.
    """
    handles = []
    try:
        wid = int(win.winfo_id())
    except Exception:
        return handles
    try:
        import ctypes
        parent = int(ctypes.windll.user32.GetParent(wid))
        if parent:
            handles.append(parent)
    except Exception:
        pass
    if wid not in handles:
        handles.append(wid)
    return handles


def exclude_tk_window(win, platform=None, user32=None):
    """Apply capture exclusion to a tkinter window. (ok, message)."""
    platform = sys.platform if platform is None else platform
    if not str(platform).startswith("win"):
        return False, "capture exclusion is Windows-only"
    try:
        win.update_idletasks()
    except Exception:
        pass
    handles = tk_window_handles(win) if user32 is None else [win.winfo_id()]
    if not handles:
        return False, "no window handle"
    last = (False, "no window handle")
    for hwnd in handles:
        ok, msg = exclude_from_capture(hwnd, platform=platform, user32=user32)
        if ok:
            return True, msg
        last = (ok, msg)
    return last
