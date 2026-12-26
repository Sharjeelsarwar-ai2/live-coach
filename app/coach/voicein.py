"""Voice IN for Live Coach v0.6 - zero downloads.

Recording uses only what Windows already ships: the winmm MCI
"waveaudio" device via ctypes (16 kHz mono 16-bit WAV, saved to a
temp file, read into memory, deleted). No PyAudio, no whisper model,
no wheel that can cut at ~32 MB - requirements stay mss+Pillow only.

Transcription is done by Gemini audio (inlineData) with Sharjeel's
own existing key (coach/gemini.py: GeminiBrain.transcribe), so the
audio goes only to Google, only while he holds the talk button /
F8, and only if a key is set. Without a key the UI says so plainly
and nothing is recorded.

parse_voice_command is pure and selftested: "walk me through X" /
"guide me to X" -> goal X + start guiding; a plain phrase just
fills the goal box (he presses Start guiding himself).
"""
import os
import re
import sys
import tempfile

SAMPLE_RATE = 16000
CHANNELS = 1
BITS = 16
MAX_RECORD_S = 30  # UI auto-stops a held button after this
ALIAS = "livecoach_mic"


class VoiceInError(Exception):
    """Plain-language voice problem (no mic, not Windows, MCI failed)."""


# -- pure command parser --------------------------------------------------
_GUIDE_PATTERNS = [
    r"^(?:please\s+)?walk me through\s+(.+)$",
    r"^(?:please\s+)?guide me\s+(?:through|to|with|on)\s+(.+)$",
    r"^(?:please\s+)?guide me\s+(.+)$",
    r"^(?:please\s+)?help me\s+(?:to|with)\s+(.+)$",
    r"^(?:please\s+)?show me how to\s+(.+)$",
    r"^(?:please\s+)?teach me how to\s+(.+)$",
    r"^(?:please\s+)?start guiding\s+(?:me\s+)?(?:through|to|with)?\s*(.+)$",
]


def _clean(text):
    text = re.sub(r"\s+", " ", (text or "")).strip()
    return text.strip(" .!?\"'")


def parse_voice_command(transcript):
    """Transcript -> {action: 'guide'|'fill'|'none', goal, transcript}.

    'guide' = fill the goal AND start guiding hands-free.
    'fill'  = plain phrase: fill the goal box only, do not start.
    'none'  = nothing usable was heard.
    """
    raw = _clean(transcript)
    if not raw:
        return {"action": "none", "goal": "", "transcript": ""}
    low = raw.lower()
    for pat in _GUIDE_PATTERNS:
        m = re.match(pat, low)
        if m:
            goal = _clean(raw[m.start(1):])
            # "guide me through these settings" reads better as a goal
            # with its verb kept when the remainder is a noun phrase.
            if goal:
                return {"action": "guide", "goal": goal,
                        "transcript": raw}
    return {"action": "fill", "goal": raw, "transcript": raw}


# -- MCI command building (pure, selftested) ------------------------------
def mci_commands(path=None):
    """The exact MCI strings used, in order. Path travels quoted."""
    cmds = {
        "open": f"open new type waveaudio alias {ALIAS}",
        "set": (f"set {ALIAS} time format ms samplespersec {SAMPLE_RATE} "
                f"channels {CHANNELS} bitspersample {BITS}"),
        "record": f"record {ALIAS}",
        "stop": f"stop {ALIAS}",
        "close": f"close {ALIAS}",
    }
    if path:
        cmds["save"] = f'save {ALIAS} "{path}"'
    return cmds


def wav_looks_valid(data):
    """Cheap sanity check before sending audio anywhere."""
    return bool(data) and len(data) > 44 and data[:4] == b"RIFF" \
        and data[8:12] == b"WAVE"


# -- the recorder (Windows only, graceful elsewhere) ----------------------
class MicRecorder:
    """Hold-to-talk recorder. start() begins, stop() -> WAV bytes.

    `mci` is injectable for tests: callable(command_str) -> (code, msg).
    Off Windows (and without an injected fake) available=False and
    start() raises VoiceInError with a plain message - never a crash.
    """

    def __init__(self, platform=None, mci=None):
        platform = sys.platform if platform is None else platform
        self.is_windows = str(platform).startswith("win")
        self._mci = mci
        self.available = bool(mci) or self.is_windows
        self.recording = False
        self._path = None

    def _send(self, command):
        if self._mci is not None:
            return self._mci(command)
        import ctypes
        buf = ctypes.create_unicode_buffer(256)
        code = ctypes.windll.winmm.mciSendStringW(
            command, buf, 256, None)
        return code, buf.value

    def _checked(self, command, what):
        code, msg = self._send(command)
        if code:
            raise VoiceInError(
                f"Microphone {what} failed (Windows error {code}"
                + (f": {msg}" if msg else "")
                + "). Check the mic is plugged in and allowed in "
                  "Windows Settings > Privacy > Microphone.")
        return msg

    def start(self):
        if self.recording:
            return
        if not self.available:
            raise VoiceInError(
                "Voice input needs Windows (it uses the built-in "
                "Windows microphone recorder - zero downloads). "
                "Type your goal instead.")
        cmds = mci_commands()
        try:
            self._checked(cmds["open"], "open")
            self._checked(cmds["set"], "setup")
            self._checked(cmds["record"], "record")
        except VoiceInError:
            self._close_quietly()
            raise
        except Exception as e:
            self._close_quietly()
            raise VoiceInError(
                f"Could not start the microphone ({e}). Check it is "
                "plugged in and allowed in Windows Settings > "
                "Privacy > Microphone.")
        self.recording = True

    def _close_quietly(self):
        try:
            self._send(mci_commands()["close"])
        except Exception:
            pass
        self.recording = False

    def stop(self):
        """Stop and return WAV bytes. Raises VoiceInError if the
        recording is empty/invalid (e.g. released instantly, no mic)."""
        if not self.recording:
            raise VoiceInError("Nothing was recorded - hold the talk "
                               "button while you speak.")
        fd, path = tempfile.mkstemp(prefix="live-coach-voice-",
                                     suffix=".wav")
        os.close(fd)
        self._path = path
        try:
            cmds = mci_commands(path)
            self._checked(cmds["stop"], "stop")
            self._checked(cmds["save"], "save")
            with open(path, "rb") as f:
                data = f.read()
        finally:
            self._close_quietly()
            try:
                os.unlink(path)
            except OSError:
                pass
            self._path = None
        if not wav_looks_valid(data):
            raise VoiceInError(
                "That recording came back empty. Hold the button, "
                "speak for a second or two, then release - and check "
                "the microphone in Windows Settings > Sound.")
        return data

    def cancel(self):
        if self.recording:
            try:
                self._send(mci_commands()["stop"])
            except Exception:
                pass
            self._close_quietly()
