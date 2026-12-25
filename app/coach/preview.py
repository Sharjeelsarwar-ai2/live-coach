"""Live preview state logic (pure, headless-testable).

The preview shows exactly the frame that would be sent to Mica: the
downscaled JPEG held in memory. No extra capture, no disk writes.
States: idle -> placeholder; sharing -> live frame; paused -> frozen
frame (greyed in UI); stop -> frame dropped, back to placeholder.
"""
import time

PLACEHOLDER = "Not sharing — press Start sharing"


class PreviewModel:
    def __init__(self):
        self.state = "idle"  # idle | sharing | paused
        self.frame = None

    def start(self):
        self.state = "sharing"

    def set_frame(self, frame):
        """Accept a captured frame (only meaningful while sharing)."""
        if self.state == "sharing":
            self.frame = frame

    def pause(self):
        if self.state == "sharing":
            self.state = "paused"  # frame kept frozen for display

    def stop(self):
        self.state = "idle"
        self.frame = None  # dropped, same privacy rule as capture

    @property
    def mode(self):
        """placeholder | live | paused"""
        if self.state == "idle" or self.frame is None:
            return "placeholder"
        return "paused" if self.state == "paused" else "live"

    def status_text(self, now=None, fps=None, target_fps=None):
        if self.mode == "placeholder":
            return PLACEHOLDER
        f = self.frame
        now = time.time() if now is None else now
        age = max(0, int(now - f.ts)) if f.ts else 0
        when = "just now" if age == 0 else f"{age}s ago"
        base = f"{f.width}x{f.height}"
        if fps is not None and self.mode == "live":
            # Measured preview rate; note adaptation when below target.
            base += f" • {fps:.1f} fps"
            if target_fps is not None and fps < target_fps - 1.5:
                base += f" (target {target_fps}, slowed to protect CPU)"
        base += f" • updated {when}"
        return f"Paused • {base}" if self.mode == "paused" else base
