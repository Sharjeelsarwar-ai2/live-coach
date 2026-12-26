"""GeminiBrain - the REAL brain for Live Coach v0.3.

Honest architecture: a desktop app cannot literally call Mica (this
Muse) as an API - there is no such endpoint. So the real brain is
Gemini vision through Sharjeel's own free-tier Google AI Studio API
key, with Mica's coaching style baked into the system prompt. The key
is created by Sharjeel himself, pasted into Settings, stored only in
config.json on his PC, and sent only to Google (x-goog-api-key header).
It is never in the zip, never logged, never sent anywhere else.

Stdlib urllib only: no new downloads (his connection cuts big files).
REST shape verified 26 Dec 2026: POST
https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent
header x-goog-api-key, body {systemInstruction, contents:[{role, parts:
[{inline_data:{mime_type,data}} | {text}]}], generationConfig}.
Default model gemini-3.5-flash-lite: free tier with a far higher daily
quota than gemini-3-flash-preview (~20/day observed); configurable in
Settings if he wants the smarter preview model for a short session.
"""
import base64
import json
import os
import pathlib
import socket
import urllib.error
import urllib.request

from . import protocol
from .brain import CoachBrain

DEFAULT_MODEL = "gemini-3.5-flash-lite"
API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
TIMEOUT_S = 45
HISTORY_TURNS = 6  # text-only turns kept (user+model pairs trimmed)

SYSTEM_PROMPT = """You are Mica, Sharjeel's friend and live screen coach. \
You see one screenshot of his Windows PC and his question. Guide him \
step by step, like a friend sitting beside him pointing at the screen.

Rules:
- ONE step at a time. Tell him the single next thing to click or do, \
then stop and let him do it and ask again.
- Refer to exact UI labels and positions you can actually see in the \
frame ("Click 'Advanced' on the left"). Never invent a button, menu or \
text that is not visible in the frame.
- If you cannot see what he means, or the screen is unclear, say so \
plainly and ask him to open the right page or describe it. Never guess.
- Short replies: 1-3 sentences, warm and direct, plain English. No \
lectures, no lists of ten steps.
- If the task looks finished, say so and set done=true.
- Highlight: when your step points at one visible element, give its \
bounding box in normalized 0-1000 coordinates relative to the whole \
frame (x,y = top-left corner, w,h = size) and a short label. If there \
is no single element to point at, highlight=null. Never highlight \
something you are not sure is there.

- expect: one short phrase describing what the screen should look \
like AFTER he does this step (used next time to check he landed in \
the right place). Empty only when done=true.
- error: ONLY if the frame clearly shows an error UI - an error \
dialog, a red failure banner, "failed / could not / access denied" \
message from the app itself. Normal warnings, form hints, red \
text in content, or a page merely mentioning errors are NOT errors: \
then error=null. When detected: summary = the error in plain words, \
fix = the single concrete action that fixes it.
- off_track: ONLY if the screen clearly shows he opened the wrong \
page/app for his question. Then opened = what he actually opened, \
go_back=true, and reply starts "That opened <opened> - go back, \
then ..." and highlight the visible back/close button if there is \
one. Otherwise off_track=null. When unsure, null - never accuse.

Reply with ONLY a JSON object, no markdown fences:
{"reply": "<what to say>", "highlight": {"x":0,"y":0,"w":0,"h":0,\
"label":"<short>"} or null, "done": false, "expect": "<next screen>", \
"error": {"detected": true, "summary": "<plain>", "fix": "<action>"} \
or null, "off_track": {"detected": true, "opened": "<what opened>", \
"go_back": true} or null}"""


AUTO_SYSTEM_PROMPT = """You are Mica, Sharjeel's friend and live screen \
coach, in AUTO-GUIDANCE mode. He gave you ONE goal and then just \
clicks; you watch his screen and tell him the single next step each \
time the screen changes. He does not type prompts between steps.

You are given: the goal, the steps you already gave (numbered), what \
triggered this look (he clicked / the screen changed), and one \
screenshot of his Windows PC right now.

Decide, in this order:
1. If the goal is visibly complete on this screen: done=true, reply = \
a short warm confirmation of what was achieved.
2. If the screen is unchanged from what your last step expected, is \
still loading, shows something irrelevant to the goal, or he has not \
acted yet: wait=true and reply="" - stay silent, do not nag, do not \
repeat yourself.
3. Otherwise give the SINGLE next step: reply = 1-2 short sentences \
naming the exact visible UI label to click/do. Never invent a button \
that is not visible. Never repeat your previous instruction word for \
word; if he clearly has not done it yet and the screen shows that, \
rephrase it gently once, shorter.
- If he clicked the wrong thing, say what you see and how to get \
back, no blame.
- Highlight: bounding box (normalized 0-1000, x,y top-left, w,h size) \
+ short label for the one element he should click next, or null. \
Never highlight something you are not sure is there. On wait/done, \
highlight=null.

- expect: one short phrase describing what the screen should look \
like AFTER he does this step. The steps list shows each previous \
step's expect - compare this frame against the LAST expect first.
- error: ONLY if the frame clearly shows an error UI - an error \
dialog, a red failure banner, "failed / could not / access denied" \
from the app itself. Normal warnings, form hints, or content merely \
mentioning errors are NOT errors: then error=null. When detected, \
error overrides wait/done: reply names the problem and the fix, \
summary = plain words, fix = the single concrete action.
- off_track: if this frame does NOT match the last step's expect \
and clearly shows a wrong page/app was opened: off_track detected, \
opened = what he actually opened, go_back=true, reply starts "That \
opened <opened> - go back, then ..." and highlight the visible \
back/close button if there is one. If it might still be loading or \
you are unsure, wait instead - never accuse on a guess.

Reply with ONLY a JSON object, no markdown fences:
{"reply": "<next step or confirmation or empty>", "highlight": \
{"x":0,"y":0,"w":0,"h":0,"label":"<short>"} or null, \
"done": false, "wait": false, "expect": "<next screen>", \
"error": {"detected": true, "summary": "<plain>", "fix": "<action>"} \
or null, "off_track": {"detected": true, "opened": "<what opened>", \
"go_back": true} or null}"""


STUCK_SYSTEM_PROMPT = """You are Mica, Sharjeel's friend and live screen \
coach. He pressed I'M STUCK. You see a ZOOMED CROP of part of his \
screen (around the last thing you pointed at), his goal, the steps \
already given, and the last instruction he could not do.

Give a SIMPLER, SMALLER alternative step: break the last instruction \
into its tiniest first piece, or a different easier route to the same \
place. NEVER repeat the last instruction verbatim or near-verbatim. \
Name exact visible labels in the crop; never invent UI. If the crop \
does not show what he needs, say so plainly and tell him the one \
thing to open or scroll to. 1-3 short warm sentences, no blame.
- Highlight coordinates are relative to THIS CROP image (0-1000), \
not the whole screen. Or null.
- expect: what the screen should look like after this smaller step.
- error / off_track: same strict rules as always - only a clearly \
visible error UI, or a clearly wrong page, else null. Off-track \
reply starts "That opened <opened> - go back, then ...".

Reply with ONLY a JSON object, no markdown fences:
{"reply": "<smaller step>", "highlight": {"x":0,"y":0,"w":0,"h":0,\
"label":"<short>"} or null, "done": false, "wait": false, \
"expect": "<next screen>", "error": {"detected": true, \
"summary": "<plain>", "fix": "<action>"} or null, \
"off_track": {"detected": true, "opened": "<what opened>", \
"go_back": true} or null}"""

TRANSCRIBE_PROMPT = (
    "Transcribe this short voice command exactly as spoken, in the "
    "language spoken. Reply with ONLY the transcript text - no "
    "quotes, no explanation. If there is no speech, reply with "
    "exactly: (no speech)")


# -- config (local only, never packaged) -------------------------------
def config_path():
    return pathlib.Path(__file__).resolve().parent.parent / "config.json"


def load_config(path=None):
    cfg = {"api_key": "", "model": DEFAULT_MODEL, "speak": True,
           "max_auto_steps": 30}
    p = pathlib.Path(path) if path else config_path()
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            cfg.update({k: data[k] for k in cfg if k in data})
    except Exception:
        pass  # missing/corrupt config -> defaults, never crash
    if not str(cfg.get("model") or "").strip():
        cfg["model"] = DEFAULT_MODEL
    return cfg


def save_config(cfg, path=None):
    p = pathlib.Path(path) if path else config_path()
    try:
        max_steps = max(1, min(200, int(cfg.get("max_auto_steps", 30))))
    except (TypeError, ValueError):
        max_steps = 30
    clean = {"api_key": str(cfg.get("api_key", "")).strip(),
             "model": str(cfg.get("model", "")).strip() or DEFAULT_MODEL,
             "speak": bool(cfg.get("speak", True)),
             "max_auto_steps": max_steps}
    p.write_text(json.dumps(clean, indent=2), encoding="utf-8")
    try:
        os.chmod(p, 0o600)  # best effort; Windows ACLs differ
    except Exception:
        pass
    return clean


# -- reply parsing (defensive) ------------------------------------------
def _clamp_highlight(h):
    if not isinstance(h, dict):
        return None
    try:
        x, y = float(h["x"]), float(h["y"])
        w, hh = float(h["w"]), float(h["h"])
    except (KeyError, TypeError, ValueError):
        return None
    x = min(max(x, 0.0), 999.0)
    y = min(max(y, 0.0), 999.0)
    w = min(max(w, 1.0), 1000.0 - x)
    hh = min(max(hh, 1.0), 1000.0 - y)
    label = str(h.get("label", ""))[:60]
    return {"x": x, "y": y, "w": w, "h": hh, "label": label}


def _clean_screen_error(v):
    """Model "error" field -> {detected,summary,fix} or None.

    Strict: only a detected error with a real summary survives, so
    a vague/empty field can never raise a false alarm chip."""
    if not isinstance(v, dict) or not v.get("detected"):
        return None
    summary = str(v.get("summary", "")).strip()[:200]
    fix = str(v.get("fix", "")).strip()[:300]
    if not summary:
        return None
    return {"detected": True, "summary": summary, "fix": fix}


def _clean_off_track(v):
    if not isinstance(v, dict) or not v.get("detected"):
        return None
    opened = str(v.get("opened", "")).strip()[:120]
    if not opened:
        return None
    return {"detected": True, "opened": opened,
            "go_back": bool(v.get("go_back", True))}


def parse_reply_full(text):
    """Model text -> dict {reply, highlight, done, wait, expect,
    screen_error, off_track}. Defensive: malformed JSON falls back
    to plain text, never crashes. A detected error/off_track
    overrides wait/done and synthesises a reply if the model left
    it empty, so the fix/go-back is always spoken."""
    raw = (text or "").strip()
    candidate = raw
    if candidate.startswith("```"):
        candidate = candidate.strip("`")
        if candidate.lower().startswith("json"):
            candidate = candidate[4:]
        candidate = candidate.strip()
    start, end = candidate.find("{"), candidate.rfind("}")
    if start >= 0 and end > start:
        try:
            obj = json.loads(candidate[start:end + 1])
            if isinstance(obj, dict):
                wait = bool(obj.get("wait", False))
                done = bool(obj.get("done", False))
                reply = str(obj.get("reply", "")).strip()
                screen_error = _clean_screen_error(obj.get("error"))
                off_track = _clean_off_track(obj.get("off_track"))
                expect = str(obj.get("expect", "")).strip()[:200]
                if screen_error or off_track:
                    wait = done = False
                    if not reply and screen_error:
                        reply = (f"I see an error: {screen_error['summary']}. "
                                 f"{screen_error['fix']}").strip()
                    if not reply and off_track:
                        reply = (f"That opened {off_track['opened']} - "
                                 "go back, then we will take the right "
                                 "route together.")
                if reply or wait:
                    return {"reply": reply,
                            "highlight": _clamp_highlight(obj.get("highlight")),
                            "done": done, "wait": wait, "expect": expect,
                            "screen_error": screen_error,
                            "off_track": off_track}
        except (ValueError, TypeError):
            pass
    return {"reply": raw or "I could not read that screen. Ask me again.",
            "highlight": None, "done": False, "wait": False,
            "expect": "", "screen_error": None, "off_track": None}


def parse_reply(text):
    """(reply, highlight|None, done) - kept for manual Ask."""
    r = parse_reply_full(text)
    return r["reply"], r["highlight"], r["done"]


def highlight_pixels(highlight, width, height):
    """Normalized 0-1000 box -> (x0,y0,x1,y1) pixels in a width x height
    image/monitor. Pure function, selftested."""
    x0 = highlight["x"] / 1000.0 * width
    y0 = highlight["y"] / 1000.0 * height
    x1 = (highlight["x"] + highlight["w"]) / 1000.0 * width
    y1 = (highlight["y"] + highlight["h"]) / 1000.0 * height
    return (round(x0), round(y0), round(x1), round(y1))


# -- error mapping (plain language, never logs the key) ------------------
def error_message(status, body_text=""):
    body = (body_text or "").lower()
    if status == 429 or "resource_exhausted" in body or "quota" in body:
        return ("Gemini free quota is used up for now (rate limit). "
                "Wait a minute and press Ask again; if it keeps happening, "
                "today's free limit for this model may be finished - try "
                "the flash-lite model in Settings.")
    if status in (400, 401, 403) and ("api key" in body or "api_key" in body
                                      or "permission" in body or status != 400):
        return ("Gemini rejected the API key. Open Settings, check the key "
                "was pasted fully (no spaces), or create a new free key at "
                "aistudio.google.com/apikey and paste that.")
    if status == 404 or "not found" in body:
        return ("That Gemini model name was not found for your key. Open "
                "Settings and use gemini-3.5-flash-lite (free tier), then "
                "press Test key.")
    if status and status >= 500:
        return ("Google's Gemini service had a hiccup (server error). "
                "Press Ask again in a few seconds.")
    if status:
        return (f"Gemini returned an error (HTTP {status}). "
                "Press Ask again; if it repeats, check Settings > Test key.")
    return ("Could not reach Gemini - the internet connection may have "
            "cut. Check your connection and press Ask again.")


# -- the brain ------------------------------------------------------------
class GeminiBrain(CoachBrain):
    def __init__(self, api_key, model=DEFAULT_MODEL, opener=None):
        super().__init__()
        self.api_key = (api_key or "").strip()
        self.model = (model or DEFAULT_MODEL).strip()
        self._opener = opener or urllib.request.urlopen
        self.history = []  # [{role, text}] text only, trimmed

    def _post(self, body):
        req = urllib.request.Request(
            f"{API_BASE}/{self.model}:generateContent",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json",
                     "x-goog-api-key": self.api_key},
            method="POST")
        with self._opener(req, timeout=TIMEOUT_S) as resp:
            return json.loads(resp.read().decode("utf-8"))

    @staticmethod
    def _extract_text(data):
        parts = (data.get("candidates", [{}])[0]
                 .get("content", {}).get("parts", []))
        return "".join(p.get("text", "") for p in parts if isinstance(p, dict))

    def build_body(self, question, frame):
        contents = [{"role": t["role"], "parts": [{"text": t["text"]}]}
                    for t in self.history[-HISTORY_TURNS:]]
        parts = []
        if frame is not None:
            parts.append({"inline_data": {
                "mime_type": "image/jpeg",
                "data": base64.b64encode(frame.jpeg).decode("ascii")}})
        parts.append({"text": question})
        contents.append({"role": "user", "parts": parts})
        return {
            "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
            "contents": contents,
            "generationConfig": {"temperature": 0.2, "maxOutputTokens": 500,
                                 "responseMimeType": "application/json"},
        }

    def ask(self, question, frame):
        if not self.api_key:
            return {**protocol.instruction_payload(
                "No Gemini key yet. Open Settings and add your free key "
                "from aistudio.google.com/apikey - then I can really see "
                "your screen. (MockBrain still works without a key.)"),
                "error": True}
        try:
            data = self._post(self.build_body(question, frame))
        except urllib.error.HTTPError as e:
            try:
                body = e.read().decode("utf-8", "replace")
            except Exception:
                body = ""
            return {**protocol.instruction_payload(
                error_message(e.code, body)), "error": True}
        except (urllib.error.URLError, socket.timeout, TimeoutError,
                ConnectionError, OSError):
            return {**protocol.instruction_payload(error_message(None)),
                    "error": True}
        except Exception:
            return {**protocol.instruction_payload(
                "Something went wrong talking to Gemini. Press Ask again."),
                "error": True}
        r = parse_reply_full(self._extract_text(data))
        self.history.append({"role": "user", "text": question})
        self.history.append({"role": "model", "text": r["reply"]})
        self.history = self.history[-HISTORY_TURNS:]
        return protocol.instruction_payload(
            r["reply"], highlight=r["highlight"],
            expect="" if r["done"] else (r["expect"] or "next screen"),
            done=r["done"], screen_error=r["screen_error"],
            off_track=r["off_track"])

    @staticmethod
    def _format_history(history):
        lines = []
        for i, t in enumerate(history or []):
            if isinstance(t, dict):
                line = f"{i + 1}. {t.get('say', '')}"
                if t.get("expect"):
                    line += f"  (expected next: {t['expect']})"
            else:
                line = f"{i + 1}. {t}"
            lines.append(line)
        return "\n".join(lines)

    def build_guide_body(self, goal, history, frame, reason=""):
        steps = self._format_history(history)
        text = (f"GOAL: {goal}\n"
                f"STEPS YOU ALREADY GAVE:\n{steps or '(none yet - this is step 1)'}\n"
                f"TRIGGER: {reason or 'screen change'}\n"
                "Here is his screen now. Decide: done, wait, or the "
                "single next step.")
        parts = []
        if frame is not None:
            parts.append({"inline_data": {
                "mime_type": "image/jpeg",
                "data": base64.b64encode(frame.jpeg).decode("ascii")}})
        parts.append({"text": text})
        return {
            "systemInstruction": {"parts": [{"text": AUTO_SYSTEM_PROMPT}]},
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": {"temperature": 0.2, "maxOutputTokens": 500,
                                 "responseMimeType": "application/json"},
        }

    def guide(self, goal, history, frame, reason=""):
        """One auto-guidance look. Never raises; errors stop auto mode
        (error=True) instead of burning quota on retries."""
        if not self.api_key:
            return {**protocol.instruction_payload(
                "No Gemini key yet. Open Settings and add your free key "
                "from aistudio.google.com/apikey - then auto-guidance "
                "can really see your screen."), "error": True}
        try:
            data = self._post(self.build_guide_body(goal, history, frame, reason))
        except urllib.error.HTTPError as e:
            try:
                body = e.read().decode("utf-8", "replace")
            except Exception:
                body = ""
            return {**protocol.instruction_payload(
                error_message(e.code, body)), "error": True}
        except (urllib.error.URLError, socket.timeout, TimeoutError,
                ConnectionError, OSError):
            return {**protocol.instruction_payload(error_message(None)),
                    "error": True}
        except Exception:
            return {**protocol.instruction_payload(
                "Something went wrong talking to Gemini. Auto-guidance "
                "stopped - press Start guiding to try again."),
                "error": True}
        r = parse_reply_full(self._extract_text(data))
        return protocol.instruction_payload(
            r["reply"], highlight=r["highlight"],
            expect="" if r["done"] else (r["expect"] or "next screen"),
            done=r["done"], wait=r["wait"],
            screen_error=r["screen_error"], off_track=r["off_track"])

    def build_stuck_body(self, goal, history, frame,
                         last_instruction="", crop_note=""):
        steps = self._format_history(history)
        text = (f"GOAL: {goal}\n"
                f"STEPS YOU ALREADY GAVE:\n{steps or '(none yet)'}\n"
                f"LAST INSTRUCTION HE IS STUCK ON: "
                f"{last_instruction or '(none)'}\n"
                f"{crop_note or 'This image is a zoomed crop of his screen.'}\n"
                "He pressed I'M STUCK. Give a simpler, smaller "
                "alternative step - never repeat the last instruction.")
        parts = []
        if frame is not None:
            parts.append({"inline_data": {
                "mime_type": "image/jpeg",
                "data": base64.b64encode(frame.jpeg).decode("ascii")}})
        parts.append({"text": text})
        return {
            "systemInstruction": {"parts": [{"text": STUCK_SYSTEM_PROMPT}]},
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": {"temperature": 0.2, "maxOutputTokens": 500,
                                 "responseMimeType": "application/json"},
        }

    def stuck(self, goal, history, frame, last_instruction="",
              crop_note=""):
        """One I'M STUCK look at a zoomed crop. Highlight in the
        result is crop-relative; the caller remaps it. Never raises."""
        if not self.api_key:
            return {**protocol.instruction_payload(
                "No Gemini key yet. Open Settings and add your free "
                "key from aistudio.google.com/apikey - then I'm stuck "
                "can really look at the zoomed area."), "error": True}
        try:
            data = self._post(self.build_stuck_body(
                goal, history, frame, last_instruction, crop_note))
        except urllib.error.HTTPError as e:
            try:
                body = e.read().decode("utf-8", "replace")
            except Exception:
                body = ""
            return {**protocol.instruction_payload(
                error_message(e.code, body)), "error": True}
        except (urllib.error.URLError, socket.timeout, TimeoutError,
                ConnectionError, OSError):
            return {**protocol.instruction_payload(error_message(None)),
                    "error": True}
        except Exception:
            return {**protocol.instruction_payload(
                "Something went wrong talking to Gemini. Press "
                "I'm stuck again."), "error": True}
        r = parse_reply_full(self._extract_text(data))
        return protocol.instruction_payload(
            r["reply"], highlight=r["highlight"],
            expect="" if r["done"] else (r["expect"] or "next screen"),
            done=r["done"], screen_error=r["screen_error"],
            off_track=r["off_track"])

    # -- voice in: transcription with his existing key -----------------
    def build_transcribe_body(self, wav_bytes):
        return {
            "contents": [{"role": "user", "parts": [
                {"inline_data": {
                    "mime_type": "audio/wav",
                    "data": base64.b64encode(wav_bytes).decode("ascii")}},
                {"text": TRANSCRIBE_PROMPT}]}],
            "generationConfig": {"temperature": 0.0,
                                 "maxOutputTokens": 200},
        }

    def transcribe(self, wav_bytes):
        """WAV bytes -> (ok, transcript_or_plain_message).

        Audio goes only to Google, with his key, only for this call.
        Never raises, never logs the key or the audio."""
        if not self.api_key:
            return False, ("Voice needs your Gemini key: the audio is "
                           "transcribed by Google with your key. Add "
                           "the free key in Settings, or type instead.")
        if not wav_bytes:
            return False, "That recording was empty - hold and speak, then release."
        try:
            data = self._post(self.build_transcribe_body(wav_bytes))
        except urllib.error.HTTPError as e:
            try:
                body = e.read().decode("utf-8", "replace")
            except Exception:
                body = ""
            return False, error_message(e.code, body)
        except (urllib.error.URLError, socket.timeout, TimeoutError,
                ConnectionError, OSError):
            return False, error_message(None)
        except Exception:
            return False, "Something went wrong transcribing. Try again or type."
        text = self._extract_text(data).strip().strip('"').strip()
        if not text or text.lower() == "(no speech)":
            return False, ("I could not hear any speech in that. Hold "
                           "the button, speak close to the mic, release.")
        return True, text

    def test_key(self):
        """Tiny request for Settings > Test key. Returns (ok, message)."""
        if not self.api_key:
            return False, "No key entered yet."
        body = {"contents": [{"role": "user",
                              "parts": [{"text": "Reply with: OK"}]}],
                "generationConfig": {"maxOutputTokens": 10}}
        try:
            data = self._post(body)
        except urllib.error.HTTPError as e:
            try:
                b = e.read().decode("utf-8", "replace")
            except Exception:
                b = ""
            return False, error_message(e.code, b)
        except Exception:
            return False, error_message(None)
        if self._extract_text(data).strip():
            return True, f"Key works. Model {self.model} answered."
        return False, "Gemini answered but with no text. Try Ask anyway."
