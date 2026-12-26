"""Step recap / replay for Live Coach v0.6 (pure, selftested).

Every guidance step is recorded locally in memory: timestamp, text,
target label, kind, and a small MASKED thumbnail (downscaled +
blurred so on-screen text is not readable, with the gold highlight
box drawn so he can see where he was pointed). Nothing leaves the
PC: the recap only becomes a file if he presses Export HTML and
picks a location himself, or text if he presses Copy.
"""
import base64
import html
import io
import time

from PIL import Image, ImageDraw, ImageFilter

MAX_ENTRIES = 100
THUMB_W = 320
THUMB_QUALITY = 55


def make_thumbnail(jpeg_bytes, highlight=None, width=THUMB_W):
    """Frame JPEG -> small masked thumbnail JPEG bytes (or None).

    Masking = downscale to `width` + blur, so text/secrets on the
    screen are not legible in the recap; the highlight box is drawn
    after masking so the target location stays visible.
    """
    if not jpeg_bytes:
        return None
    try:
        img = Image.open(io.BytesIO(jpeg_bytes)).convert("RGB")
    except Exception:
        return None
    if img.width > width:
        img = img.resize((width, max(1, round(img.height * width / img.width))),
                         Image.BILINEAR)
    img = img.filter(ImageFilter.GaussianBlur(radius=2))
    if highlight and all(k in highlight for k in ("x", "y", "w", "h")):
        d = ImageDraw.Draw(img)
        x0 = highlight["x"] / 1000.0 * img.width
        y0 = highlight["y"] / 1000.0 * img.height
        x1 = (highlight["x"] + highlight["w"]) / 1000.0 * img.width
        y1 = (highlight["y"] + highlight["h"]) / 1000.0 * img.height
        d.rectangle([x0, y0, x1, y1], outline=(255, 196, 0), width=3)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=THUMB_QUALITY)
    return buf.getvalue()


class RecapSession:
    """In-memory checklist timeline of one coaching session."""

    def __init__(self, max_entries=MAX_ENTRIES):
        self.entries = []  # {ts, text, label, kind, thumb(bytes|None)}
        self.goal = ""
        self.max_entries = max(1, int(max_entries))

    def __len__(self):
        return len(self.entries)

    def set_goal(self, goal):
        if (goal or "").strip():
            self.goal = goal.strip()

    def add(self, text, label="", thumb=None, kind="step", ts=None):
        text = (text or "").strip()
        if not text:
            return None
        entry = {"ts": time.time() if ts is None else ts,
                 "text": text, "label": (label or "").strip(),
                 "kind": kind or "step", "thumb": thumb}
        self.entries.append(entry)
        if len(self.entries) > self.max_entries:
            self.entries = self.entries[-self.max_entries:]
        return entry

    def clear(self):
        self.entries = []
        self.goal = ""

    # -- exports (pure string builders) --------------------------------
    def to_text(self):
        lines = ["Live Coach recap"]
        if self.goal:
            lines.append(f"Goal: {self.goal}")
        lines.append("")
        if not self.entries:
            lines.append("(no steps recorded yet)")
        for i, e in enumerate(self.entries, 1):
            stamp = time.strftime("%H:%M:%S", time.localtime(e["ts"]))
            label = f"  [target: {e['label']}]" if e["label"] else ""
            kind = "" if e["kind"] == "step" else f" ({e['kind']})"
            lines.append(f"[ ] {i}. {stamp}{kind} {e['text']}{label}")
        lines.append("")
        lines.append("Recorded locally by Live Coach. Thumbnails are "
                     "masked (blurred) and only in the HTML export.")
        return "\n".join(lines) + "\n"

    def to_html(self):
        """Standalone HTML file: inline CSS + data-URI thumbnails,
        zero external references, everything escaped."""
        goal = (f"<p class='goal'>Goal: {html.escape(self.goal)}</p>"
                if self.goal else "")
        rows = []
        for i, e in enumerate(self.entries, 1):
            stamp = time.strftime("%H:%M:%S", time.localtime(e["ts"]))
            label = (f"<span class='label'>{html.escape(e['label'])}</span>"
                     if e["label"] else "")
            kind = ("" if e["kind"] == "step"
                    else f"<span class='kind'>{html.escape(e['kind'])}</span>")
            img = ""
            if e["thumb"]:
                b64 = base64.b64encode(e["thumb"]).decode("ascii")
                img = (f"<img alt='masked screen thumbnail for step {i}' "
                       f"src='data:image/jpeg;base64,{b64}'>")
            rows.append(
                f"<li><label><input type='checkbox'> "
                f"<span class='n'>{i}.</span> "
                f"<span class='time'>{stamp}</span> {kind} "
                f"<span class='text'>{html.escape(e['text'])}</span> "
                f"{label}</label>{img}</li>")
        body = "\n".join(rows) or "<li>No steps recorded yet.</li>"
        return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>Live Coach recap</title>
<style>
body{{font-family:'Segoe UI',Arial,sans-serif;background:#0f1115;color:#eef1f6;
margin:0;padding:32px}}
h1{{color:#ffc400;margin:0 0 4px}} .goal{{color:#14b8a6;font-size:18px}}
ol{{list-style:none;padding:0}} li{{background:#131a26;border:1px solid #27344a;
border-radius:12px;padding:14px 16px;margin:10px 0}}
.time{{color:#9aa4b5}} .n{{color:#ffc400;font-weight:bold}}
.label{{background:#ffc400;color:#1a1400;border-radius:6px;padding:1px 8px;
font-weight:bold}} .kind{{color:#f87171;font-weight:bold;text-transform:uppercase;
font-size:12px}} img{{display:block;margin-top:10px;border-radius:8px;max-width:320px}}
.privacy{{color:#9aa4b5;font-size:13px;margin-top:24px}}
</style></head><body>
<h1>Live Coach recap</h1>
{goal}
<ol>
{body}
</ol>
<p class="privacy">Recorded locally on your PC by Live Coach and exported
by you. Thumbnails are masked (downscaled + blurred) so screen text is not
readable; the gold box shows where the coach pointed.</p>
</body></html>
"""
