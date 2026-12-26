"""Auto-guidance engine (v0.5): hands-free step-by-step coaching.

Sharjeel, 26 Dec 2026: "it should track the live movement on the
screen, like it is guiding me through the whole process, as i click on
one button, it could see and tell me next step, without needing me to
enter prompt".

How it works, without burning quota or nagging:
- He types ONE goal and presses "Start guiding". First step fires as
  soon as a frame is available.
- After that, NO prompts. The app watches locally: a mouse click
  (Windows GetAsyncKeyState, polled in the capture thread) or a
  significant screen change ARMS a check. When the screen then
  SETTLES (~1s with no further change), exactly one frame + goal +
  step history goes to the brain, which answers with the next step,
  wait=true (screen unchanged/loading/irrelevant - stay silent), or
  done=true.
- Guards: minimum cooldown between auto calls, a max-steps cap per
  session (quota guard), repeat suppression (the same instruction is
  never spoken twice in a row; a near-repeat is allowed once, then
  the engine backs off and waits longer), manual Ask suspends auto
  briefly, Pause/Stop kills it instantly.
- Frames are sent only on settled change - never continuous video.

This module is pure logic (injectable clock/events) so the whole
state machine is headless-selftested. ClickWatcher is the only
platform bit and degrades to screen-change-only off Windows.
"""
import re
import sys
import time

SETTLE_S = 1.0          # screen must be still this long before firing
INITIAL_SETTLE_S = 0.4  # first step: just wait for a frame to exist
COOLDOWN_S = 4.0        # minimum gap between auto calls (quota guard)
WAIT_BACKOFF_S = 8.0    # after wait/suppressed repeat, wait this long
NUDGE_S = 25.0          # no activity after a step -> gentle nudge
ERROR_BACKOFF_S = 10.0  # brain error: keep watching, auto-retry pause
DEFAULT_MAX_STEPS = 30  # auto calls per guiding session (configurable)
CLICK_DEBOUNCE_S = 0.25
VK_LBUTTON = 0x01


def _normalize(text):
    return re.sub(r"[^a-z0-9 ]+", " ", (text or "").lower()).split()


def similarity(a, b):
    """Token Jaccard similarity 0..1 (repeat detection)."""
    sa, sb = set(_normalize(a)), set(_normalize(b))
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


class AutoGuideEngine:
    """States: idle -> watching -> looking -> watching ... -> done /
    exhausted / idle (stopped). poll() returns a fire action or None;
    the caller runs the brain call and reports back via complete()."""

    def __init__(self, settle_s=SETTLE_S, cooldown_s=COOLDOWN_S,
                 max_steps=DEFAULT_MAX_STEPS, wait_backoff_s=WAIT_BACKOFF_S):
        self.settle_s = settle_s
        self.cooldown_s = cooldown_s
        self.max_steps = max(1, int(max_steps))
        self.wait_backoff_s = wait_backoff_s
        self.state = "idle"
        self.goal = ""
        self.step = 0            # instructions given so far
        self.calls = 0           # auto brain calls made (quota count)
        self.history = []        # [{say, expect}] in order (v0.6)
        self.last_instruction = ""
        self.last_reason = ""
        self._pending_reason = None
        self._last_activity = 0.0   # last click/change timestamp
        self._armed_at = 0.0
        self._last_call_at = None
        self._next_allowed = 0.0    # cooldown / backoff gate
        self._suspended_until = 0.0  # manual Ask pause
        self._near_repeat_used = False
        self._changed_while_looking = False
        self.waits = 0
        self.suppressed = 0
        self.last_instruction_at = None
        self.nudged_step = 0
        self.retry_available = False

    # -- lifecycle ------------------------------------------------------
    def start(self, goal, now=None):
        now = time.time() if now is None else now
        self.goal = (goal or "").strip()
        self.state = "watching"
        self.step = 0
        self.calls = 0
        self.history = []
        self.last_instruction = ""
        self.waits = 0
        self.suppressed = 0
        self._near_repeat_used = False
        self._changed_while_looking = False
        self.last_instruction_at = None
        self.nudged_step = 0
        self.retry_available = False
        self._last_call_at = None
        self._next_allowed = 0.0
        self._suspended_until = 0.0
        # Arm the first step immediately; it fires after a short settle
        # so the first frame exists.
        self._pending_reason = "start"
        self._armed_at = now
        self._last_activity = now - (self.settle_s - INITIAL_SETTLE_S)
        return self.state

    def stop(self):
        self.state = "idle"
        self._pending_reason = None
        return self.state

    @property
    def last_expect(self):
        """What the last step said the next screen should look like."""
        return self.history[-1].get("expect", "") if self.history else ""

    def note_external_instruction(self, say, expect=""):
        """Record an instruction given outside auto mode (I'M STUCK /
        manual Ask) so the next auto look has its expect to compare
        against and never repeats it verbatim."""
        say = (say or "").strip()
        if say:
            self.history.append({"say": say, "expect": expect or ""})
            self.last_instruction = say

    @property
    def active(self):
        return self.state in ("watching", "looking")

    def suspend(self, seconds, now=None):
        """Manual Ask pauses auto briefly so they never talk over."""
        now = time.time() if now is None else now
        self._suspended_until = max(self._suspended_until, now + seconds)

    def force_next(self, now=None):
        """Manual Next/Retry: arm an immediate look, bypassing settle,
        cooldown, wait-backoff and suspension. False if not guiding."""
        now = time.time() if now is None else now
        if self.state != "watching":
            return False
        self._pending_reason = ("retry after error" if self.retry_available
                                else "you tapped Next")
        self.retry_available = False
        self._armed_at = now
        self._last_activity = now - self.settle_s
        self._next_allowed = 0.0
        self._suspended_until = 0.0
        return True

    def nudge_due(self, now=None):
        """True once per step when 25s pass with no new instruction,
        so the user is never left in silence (web v6 parity)."""
        now = time.time() if now is None else now
        return (self.state == "watching" and self.step > 0
                and self.last_instruction_at is not None
                and now - self.last_instruction_at >= NUDGE_S
                and self.nudged_step != self.step)

    def mark_nudged(self):
        self.nudged_step = self.step

    # -- observations -----------------------------------------------------
    def observe(self, now=None, changed=False, clicked=False):
        """Feed local signals. Click or significant change arms a check;
        further activity pushes the settle deadline out."""
        now = time.time() if now is None else now
        if self.state == "looking":
            if changed or clicked:
                # He already acted while we were thinking: check again
                # after this call completes (subject to cooldown).
                self._changed_while_looking = True
                self._last_activity = now
            return
        if self.state != "watching":
            return
        if clicked:
            self._pending_reason = "click"
            self._armed_at = now
            self._last_activity = now
        elif changed:
            if self._pending_reason is None:
                self._pending_reason = "screen change"
                self._armed_at = now
            elif self._pending_reason == "start":
                # Movement before the first step: keep the short settle.
                pass
            self._last_activity = now

    # -- firing -----------------------------------------------------------
    def poll(self, now=None):
        """Return {'reason': ...} when an auto call should fire, else
        None. Firing moves the engine to 'looking'."""
        now = time.time() if now is None else now
        if self.state != "watching" or self._pending_reason is None:
            return None
        if now < self._suspended_until:
            return None
        if self.calls >= self.max_steps:
            self.state = "exhausted"
            self._pending_reason = None
            return None
        if now - self._last_activity < self.settle_s:
            return None  # screen still moving; wait for it to settle
        if now < self._next_allowed:
            return None  # cooldown / wait-backoff
        reason = self._pending_reason
        self._pending_reason = None
        self.state = "looking"
        self.calls += 1
        self._last_call_at = now
        self.last_reason = reason
        self._changed_while_looking = False
        return {"reason": reason, "call": self.calls}

    def complete(self, result, now=None):
        """Report a brain result. Returns an action dict:
        {kind: instruction|wait|done|suppressed|error|exhausted, ...}
        The UI speaks/shows only 'instruction' and 'done'."""
        now = time.time() if now is None else now
        if self.state != "looking":
            return {"kind": "wait"}
        say = (result.get("say") or "").strip()
        # Cooldown always applies from the moment the call finished.
        self._next_allowed = max(self._next_allowed, now + self.cooldown_s)

        if result.get("error"):
            # Never silent death (shared web flaw, fixed v0.7): stay
            # watching, back off auto-retry, Next becomes Retry.
            self.state = "watching"
            self._pending_reason = None
            self.retry_available = True
            self._next_allowed = max(self._next_allowed,
                                     now + ERROR_BACKOFF_S)
            self._rearm_if_changed_while_looking(now)
            return {"kind": "error", "say": say}
        # v0.6: a clear on-screen error or a wrong-page (off_track)
        # is new information - it overrides wait/done and is never
        # repeat-suppressed, the fix/go-back must be spoken.
        alert = bool(result.get("screen_error") or result.get("off_track"))
        if result.get("done") and not alert:
            self.state = "done"
            self._pending_reason = None
            if say:
                self.step += 1
                self.history.append({"say": say,
                                     "expect": result.get("expect", "")})
                self.last_instruction = say
                self.last_instruction_at = now
            return {"kind": "done", "say": say, "step": self.step}
        if (result.get("wait") and not alert) or not say:
            self.waits += 1
            self.state = "watching"
            # Don't nag: back off, and only re-check on NEW activity.
            self._next_allowed = max(self._next_allowed,
                                     now + self.wait_backoff_s)
            self._rearm_if_changed_while_looking(now)
            return {"kind": "wait", "waits": self.waits}

        # Repeat suppression: exact same instruction is never spoken
        # twice; a near-repeat (gentle rephrase) is allowed once.
        sim = similarity(say, self.last_instruction) if self.last_instruction else 0.0
        exact = _normalize(say) == _normalize(self.last_instruction) and bool(say)
        if not alert and (exact or (sim >= 0.85 and self._near_repeat_used)):
            self.suppressed += 1
            self.state = "watching"
            self._next_allowed = max(self._next_allowed,
                                     now + self.wait_backoff_s)
            self._rearm_if_changed_while_looking(now)
            return {"kind": "suppressed", "say": say, "similarity": sim}
        if sim >= 0.85:
            self._near_repeat_used = True
        else:
            self._near_repeat_used = False

        self.step += 1
        self.history.append({"say": say,
                             "expect": result.get("expect", "")})
        self.last_instruction = say
        self.last_instruction_at = now
        self.retry_available = False
        self.state = "watching"
        self._rearm_if_changed_while_looking(now)
        if self.calls >= self.max_steps:
            return {"kind": "instruction", "say": say, "step": self.step,
                    "exhausted_after": True}
        return {"kind": "instruction", "say": say, "step": self.step}

    def _rearm_if_changed_while_looking(self, now):
        if self._changed_while_looking:
            self._changed_while_looking = False
            if self._pending_reason is None:
                self._pending_reason = "screen change"
                self._armed_at = now
            # _last_activity already holds the change time, so the
            # settle+cooldown gates decide when it actually fires.

    def status_text(self):
        if self.state == "watching":
            if self.step == 0:
                return "Guiding — looking at your screen for step 1…"
            return (f"Step {self.step} given. Watching your screen… "
                    "click when ready.")
        if self.state == "looking":
            return "Guiding — looking at your screen…"
        if self.state == "done":
            return f"Guiding finished in {self.step} steps. Goal complete."
        if self.state == "exhausted":
            return (f"Guiding paused after {self.calls} auto steps "
                    "(quota guard). Press Start guiding to continue.")
        return ""


class ClickWatcher:
    """Windows left-click watcher via GetAsyncKeyState (ctypes, stdlib).

    poll() returns (x, y) on a click press edge, else None. Off
    Windows, or if the API is unavailable, available=False and poll()
    always returns None - auto-guidance then runs on screen-change
    detection alone. get_state/get_pos are injectable for selftests.
    """

    def __init__(self, platform=None, get_state=None, get_pos=None):
        platform = sys.platform if platform is None else platform
        self._user32 = None
        if get_state is not None:
            self._get_state = get_state
            self._get_pos = get_pos or (lambda: (None, None))
            self.available = True
        elif str(platform).startswith("win"):
            try:
                import ctypes
                self._user32 = ctypes.windll.user32
                self._get_state = lambda: bool(
                    self._user32.GetAsyncKeyState(VK_LBUTTON) & 0x8000)
                self._get_pos = self._cursor_pos
                self.available = True
            except Exception:
                self.available = False
                self._get_state = lambda: False
                self._get_pos = lambda: (None, None)
        else:
            self.available = False
            self._get_state = lambda: False
            self._get_pos = lambda: (None, None)
        self._was_down = False
        self._last_click_at = 0.0

    def _cursor_pos(self):
        try:
            import ctypes

            class POINT(ctypes.Structure):
                _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

            pt = POINT()
            if self._user32.GetCursorPos(ctypes.byref(pt)):
                return pt.x, pt.y
        except Exception:
            pass
        return None, None

    def poll(self, now=None):
        """(x, y) on a fresh click press (debounced), else None."""
        now = time.time() if now is None else now
        try:
            down = bool(self._get_state())
        except Exception:
            down = False
        edge = down and not self._was_down
        self._was_down = down
        if not edge or now - self._last_click_at < CLICK_DEBOUNCE_S:
            return None
        self._last_click_at = now
        try:
            return self._get_pos()
        except Exception:
            return (None, None)
