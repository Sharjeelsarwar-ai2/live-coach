"""Wire protocol between Live Coach app and the (future) Mica relay.

Envelope (JSON): {"type": str, "session_id": str, "ts": float, "payload": dict}

Up (app -> Mica):
  frame     payload: {jpeg_b64, width, height, monitor}
  question  payload: {text}
  event     payload: {name: started|paused|resumed|stopped}
Down (Mica -> app):
  instruction payload: {say, highlight: {x,y,w,h,label}|null, expect, done,
              wait, screen_error: {detected,summary,fix}|null,
              off_track: {detected,opened,go_back}|null}
              highlight coords normalized 0-1000 relative to the frame.
              v0.6: the model JSON calls it "error"; internally it is
              screen_error so it can never be confused with a fatal
              brain/transport error (payload["error"] = True).
  command     payload: {name: pause|request_frame|end}
"""
import base64, json, time

UP_TYPES = {"frame", "question", "event"}
DOWN_TYPES = {"instruction", "command"}

def encode(msg_type, session_id, payload):
    return json.dumps({"type": msg_type, "session_id": session_id,
                       "ts": time.time(), "payload": payload})

def decode(raw):
    msg = json.loads(raw)
    if not isinstance(msg, dict) or "type" not in msg or "payload" not in msg:
        raise ValueError("bad envelope: needs type + payload")
    if msg["type"] not in UP_TYPES | DOWN_TYPES:
        raise ValueError(f"unknown message type: {msg['type']}")
    return msg

def frame_message(session_id, jpeg_bytes, width, height, monitor=0):
    return encode("frame", session_id, {
        "jpeg_b64": base64.b64encode(jpeg_bytes).decode("ascii"),
        "width": width, "height": height, "monitor": monitor})

def question_message(session_id, text):
    return encode("question", session_id, {"text": text})

def instruction_payload(say, highlight=None, expect="", done=False, wait=False,
                        screen_error=None, off_track=None):
    return {"say": say, "highlight": highlight, "expect": expect,
            "done": done, "wait": wait,
            "screen_error": screen_error, "off_track": off_track}
