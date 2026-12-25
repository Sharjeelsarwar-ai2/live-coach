"""Screen capture pipeline: grab -> downscale -> JPEG, plus change detection.

mss is imported lazily so headless selftests run without it or a display.
Frames live in memory only; nothing is written to disk by this module.

v0.2: capture runs continuously (~10 fps) on a worker thread for the
video-like preview, so this pipeline is built for speed:
- ScreenGrabber keeps one mss instance open (re-creating it per frame is
  wasteful at 10 fps).
- Downscale uses BILINEAR, not LANCZOS: much cheaper, text still readable
  at 1280px. This is the CPU tradeoff that makes 10 fps viable on an
  8GB EliteBook; FpsAdapter (coach/live.py) steps the rate down if even
  this is too much.
- Each Frame carries a tiny 32x32 grayscale thumbnail so significant-change
  detection (for the future bridge) costs almost nothing per frame.
"""
import io, time
from dataclasses import dataclass, field
from PIL import Image

MAX_WIDTH = 1280
JPEG_QUALITY = 70
THUMB_SIZE = (32, 32)

@dataclass
class Frame:
    jpeg: bytes
    width: int
    height: int
    monitor: int = 0
    ts: float = 0.0
    thumb: bytes = field(default=b"", repr=False)
    @property
    def size_kb(self):
        return len(self.jpeg) / 1024

def process_image(img, monitor=0):
    """PIL Image -> downscaled JPEG Frame (+ change-detection thumbnail)."""
    if img.mode != "RGB":
        img = img.convert("RGB")
    if img.width > MAX_WIDTH:
        h = round(img.height * MAX_WIDTH / img.width)
        img = img.resize((MAX_WIDTH, h), Image.BILINEAR)
    thumb = img.resize(THUMB_SIZE, Image.BILINEAR).convert("L").tobytes()
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=JPEG_QUALITY)
    return Frame(buf.getvalue(), img.width, img.height, monitor, time.time(), thumb)

class ChangeDetector:
    """Cheap perceptual check: tiny grayscale thumbnail, mean abs diff.

    Used ONLY for the bridge slot (significant-change frames). The local
    preview does not use it: preview shows every captured frame, moving
    like video.
    """
    def __init__(self, threshold=4.0):
        self.threshold = threshold
        self._prev = None
    def _differs(self, cur):
        if self._prev is None or len(cur) != len(self._prev):
            self._prev = cur
            return True
        diff = sum(abs(a - b) for a, b in zip(cur, self._prev)) / len(cur)
        if diff >= self.threshold:
            self._prev = cur
            return True
        return False
    def changed(self, img):
        """PIL Image input (kept for compatibility/selftest)."""
        cur = list(img.convert("L").resize(THUMB_SIZE).getdata())
        return self._differs(cur)
    def changed_frame(self, frame):
        """Frame input: compare precomputed thumbnails, near-zero cost."""
        if not frame.thumb:
            return True
        return self._differs(list(frame.thumb))
    def reset(self):
        self._prev = None

def list_monitors():
    import mss
    with mss.mss() as sct:
        return sct.monitors  # [0]=all combined, [1..]=each monitor

class ScreenGrabber:
    """Reusable mss grabber for the continuous capture loop.

    Create and use it on ONE thread (the capture worker); mss handles are
    not shared across threads. close() when the loop ends.
    """
    def __init__(self):
        import mss
        self._sct = mss.mss()
    @property
    def monitors(self):
        return self._sct.monitors
    def grab(self, monitor=1):
        """Capture one monitor (1-based; 0 = all) -> PIL Image."""
        shot = self._sct.grab(self._sct.monitors[monitor])
        return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
    def close(self):
        self._sct.close()

def grab(monitor=1):
    """One-shot capture (kept for compatibility; loop uses ScreenGrabber)."""
    g = ScreenGrabber()
    try:
        return g.grab(monitor)
    finally:
        g.close()


def thumb_diff(a, b):
    """Mean abs diff between two frame thumbnails (0 = identical).

    Frame-to-frame activity measure for auto-guidance settle detection:
    cheap (32x32 bytes) and computed on thumbnails already captured.
    """
    if not a or not b or len(a) != len(b):
        return 999.0
    return sum(abs(x - y) for x, y in zip(a, b)) / len(a)
