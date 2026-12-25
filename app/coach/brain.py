"""CoachBrain abstraction: the app is eyes/ears/mouth, the brain decides.

MockBrain   - local testing, no network. Echoes what it received.
GeminiBrain - the REAL brain since v0.3 (coach/gemini.py): Gemini vision
              via Sharjeel's own free AI Studio key. A desktop app cannot
              literally call Mica as an API, so this is the honest route.
BridgeBrain - STUB for a future live Mica relay. Defines the WebSocket
              contract but does NOT connect anywhere. Not a live link.
"""
import os, time, uuid
from abc import ABC, abstractmethod
from . import protocol

class CoachBrain(ABC):
    def __init__(self):
        self.session_id = uuid.uuid4().hex[:12]
    @abstractmethod
    def ask(self, question, frame):
        """question: str, frame: capture.Frame|None -> instruction payload dict"""
    def guide(self, goal, history, frame, reason=""):
        """Auto-guidance look (v0.5). Default: fall back to ask()."""
        return self.ask(goal, frame)
    def event(self, name):
        pass

class MockBrain(CoachBrain):
    STEPS = [
        "Step 1: Tell me what app or settings page you have open, then press Ask again after opening it.",
        "Step 2: Look for a Settings or gear icon, usually top-right or in a side menu. Click it, then ask me again.",
        "Step 3: Read me the option names you see, and I will tell you which one to change.",
    ]
    def __init__(self):
        super().__init__()
        self._step = 0
    def ask(self, question, frame):
        if frame is None:
            seen = "no frame yet (press Start sharing first)"
        else:
            # v0.2: this is the most recent live frame at Ask time.
            stamp = time.strftime("%H:%M:%S", time.localtime(frame.ts)) if frame.ts else "?"
            age = max(0.0, time.time() - frame.ts) if frame.ts else 0.0
            seen = (f"the latest live frame from {stamp} ({age:.1f}s old, "
                    f"{frame.width}x{frame.height}, {frame.size_kb:.0f} KB JPEG, "
                    f"monitor {frame.monitor})")
        step = self.STEPS[min(self._step, len(self.STEPS) - 1)]
        self._step += 1
        say = (f"[MockBrain - local test, not live Mica] "
               f"I received your question: \"{question}\" and {seen}. {step}")
        return protocol.instruction_payload(say, highlight=None,
                                            expect="next screen", done=False)
    def guide(self, goal, history, frame, reason=""):
        return mock_guide(history, frame)

class MockGuideSteps:
    """Deterministic auto steps so hands-free mode can be tested
    locally without a key: 3 steps, then done."""
    STEPS = [
        "[MockBrain] Step 1: open the app or settings page for your goal.",
        "[MockBrain] Step 2: click the main option you see on the left.",
        "[MockBrain] Step 3: check the toggle at the top and turn it on.",
    ]


def mock_guide(history, frame):
    if frame is None:
        return protocol.instruction_payload("", wait=True)
    n = len(history)
    if n >= len(MockGuideSteps.STEPS):
        return protocol.instruction_payload(
            "[MockBrain] That was the last step - goal complete. "
            "Add a Gemini key in Settings for real guidance.",
            done=True)
    return protocol.instruction_payload(
        MockGuideSteps.STEPS[n], expect="next screen")


class BridgeBrain(CoachBrain):
    """Live Mica relay interface - NOT IMPLEMENTED (next spike).

    Contract (see protocol.py): open TLS WebSocket to LIVE_COACH_RELAY_URL
    with LIVE_COACH_TOKEN auth; send frame/question/event messages up;
    receive instruction/command messages down. Until the relay-to-Mica
    mechanism is verified, ask() raises instead of faking a reply.
    """
    def __init__(self, url=None, token=None):
        super().__init__()
        self.url = url or os.environ.get("LIVE_COACH_RELAY_URL", "")
        self.token = token or os.environ.get("LIVE_COACH_TOKEN", "")
    def ask(self, question, frame):
        raise NotImplementedError(
            "BridgeBrain is a stub: the live Mica relay is the next spike. "
            "Use GeminiBrain (v0.3) or MockBrain instead.")
