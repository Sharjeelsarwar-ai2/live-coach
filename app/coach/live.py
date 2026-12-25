"""Continuous live-preview plumbing (pure logic, headless-testable).

Design split (Sharjeel, 22 Dec 2026: "everything moving screen like video,
so that as i move it sees and tells next on asking"):

- LOCAL preview runs like video: capture loop at ~TARGET_FPS, latest frame
  always wins, frames are never queued. This stream never leaves the PC.
- The COACH (MockBrain now, Mica bridge later) does NOT get 10 fps. On Ask
  it receives the single most recent frame at that moment
  (LatestFrameHolder.latest). For the future bridge, a separate
  "significant change" frame is tracked (LatestFrameHolder.bridge) so the
  network only ever carries latest-on-ask + on-change frames.

Performance guard: FpsAdapter measures capture+downscale cost and steps
the rate down (10 -> 5 -> 2) if the machine cannot keep up, stepping back
up only after sustained headroom. On an 8GB EliteBook, 10 fps of
grab+downscale+JPEG is real CPU work; adapting beats freezing the UI.
"""
import threading, time
from collections import deque

TARGET_FPS = 10          # preview capture rate while sharing
FPS_STEPS = (10, 5, 2)   # adaptation ladder, fastest first
SLOW_STREAK_TO_DROP = 5  # consecutive over-budget frames before stepping down
FAST_STREAK_TO_RISE = 50  # consecutive cheap frames before stepping back up


class FpsAdapter:
    """Pick a capture rate the machine can actually sustain.

    record(cost) is called after each capture+downscale with its seconds.
    A frame is "over budget" if it alone eats >=90% of the frame interval
    (leaving no room for UI/render). Sustained over-budget -> step down.
    Sustained cheap (<1/3 interval) -> step back up, slowly (hysteresis,
    so the rate does not flap).
    """

    def __init__(self, target_fps=TARGET_FPS):
        steps = [f for f in FPS_STEPS if f <= target_fps] or [target_fps]
        if steps[0] != target_fps:
            steps.insert(0, target_fps)
        self._steps = steps
        self._idx = 0
        self._slow = 0
        self._fast = 0

    @property
    def fps(self):
        return self._steps[self._idx]

    @property
    def interval(self):
        return 1.0 / self.fps

    @property
    def adapted_down(self):
        return self._idx > 0

    def record(self, cost_seconds):
        """Feed one frame's capture cost; returns current fps."""
        if cost_seconds >= 0.9 * self.interval:
            self._slow += 1
            self._fast = 0
            if self._slow >= SLOW_STREAK_TO_DROP and self._idx < len(self._steps) - 1:
                self._idx += 1
                self._slow = 0
        elif cost_seconds <= self.interval / 3:
            self._fast += 1
            self._slow = 0
            if self._fast >= FAST_STREAK_TO_RISE and self._idx > 0:
                self._idx -= 1
                self._fast = 0
        else:
            self._slow = 0
            self._fast = 0
        return self.fps

    def reset(self):
        self._idx = 0
        self._slow = 0
        self._fast = 0


class FpsMeter:
    """Measured fps over a rolling window (what the status line shows)."""

    def __init__(self, window=2.0):
        self.window = window
        self._times = deque()
        self._lock = threading.Lock()

    def record(self, now=None):
        now = time.time() if now is None else now
        with self._lock:
            self._times.append(now)
            self._trim(now)

    def fps(self, now=None):
        now = time.time() if now is None else now
        with self._lock:
            self._trim(now)
            n = len(self._times)
            if n < 2:
                return 0.0
            span = self._times[-1] - self._times[0]
            return (n - 1) / span if span > 0 else 0.0

    def _trim(self, now):
        while self._times and now - self._times[0] > self.window:
            self._times.popleft()

    def reset(self):
        with self._lock:
            self._times.clear()


class LatestFrameHolder:
    """Thread-safe latest-frame slots. Latest always wins, nothing queues.

    latest : most recent captured frame (preview + coach-on-ask)
    bridge : most recent *significant-change* frame (future network send)
    seq    : monotonically increasing capture counter, so the UI can tell
             whether the frame it is about to render is already stale.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._latest = None
        self._bridge = None
        self._seq = 0

    def set_latest(self, frame):
        with self._lock:
            self._latest = frame
            self._seq += 1
            return self._seq

    def set_bridge(self, frame):
        with self._lock:
            self._bridge = frame

    @property
    def latest(self):
        with self._lock:
            return self._latest

    @property
    def bridge(self):
        with self._lock:
            return self._bridge

    @property
    def seq(self):
        with self._lock:
            return self._seq

    def clear(self):
        """Stop: drop every frame (privacy rule)."""
        with self._lock:
            self._latest = None
            self._bridge = None
