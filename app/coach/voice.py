"""Voice out - smallest possible: zero downloads.

Decision (26 Dec 2026): instead of adding pyttsx3 (+pywin32/comtypes
wheels) to requirements, use the speech engine already in Windows:
System.Speech (SAPI) driven through PowerShell, which ships with
Windows. Text is passed via an environment variable, never interpolated
into the command, so quotes in a reply cannot break or inject anything.
stop() kills the speech process (Pause/Stop/new Ask). If PowerShell
SAPI is unavailable, falls back to pyttsx3 if it happens to be
installed, else text-only with a log note. Never raises.
"""
import os
import subprocess
import sys
import threading

_PS_SCRIPT = (
    "Add-Type -AssemblyName System.Speech; "
    "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
    "$s.Rate = 1; $s.Speak($env:LIVE_COACH_SAY)"
)


def sapi_command():
    """PowerShell argv for SAPI speech (text travels in env, not argv)."""
    return ["powershell", "-NoProfile", "-NonInteractive",
            "-Command", _PS_SCRIPT]


class Speaker:
    def __init__(self, log=None):
        self._log = log or (lambda msg: None)
        self._proc = None
        self._lock = threading.Lock()
        self._warned = False
        self.available = sys.platform.startswith("win")

    def speak(self, text):
        text = (text or "").strip()
        if not text:
            return
        self.stop()
        if self.available:
            try:
                env = dict(os.environ, LIVE_COACH_SAY=text)
                with self._lock:
                    self._proc = subprocess.Popen(
                        sapi_command(), env=env,
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                return
            except Exception:
                self.available = False
        # Fallback: pyttsx3 only if already installed (not a requirement).
        try:
            import pyttsx3
            threading.Thread(target=self._speak_pyttsx3,
                             args=(pyttsx3, text), daemon=True).start()
        except Exception:
            if not self._warned:
                self._warned = True
                self._log("Voice unavailable on this PC - text only.")

    def _speak_pyttsx3(self, pyttsx3, text):
        try:
            engine = pyttsx3.init()
            engine.say(text)
            engine.runAndWait()
        except Exception:
            pass

    def stop(self):
        with self._lock:
            proc, self._proc = self._proc, None
        if proc is not None:
            try:
                proc.terminate()
            except Exception:
                pass
