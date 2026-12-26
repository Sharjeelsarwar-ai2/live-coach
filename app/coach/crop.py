"""Zoomed crop geometry for the I'M STUCK button (v0.6, pure).

When Sharjeel is stuck, the coach gets a zoomed crop around the last
highlight (or the screen centre) instead of the whole frame, so
small text/buttons are readable. The brain answers with highlight
coordinates relative to the CROP; remap_highlight() converts them
back to full-frame 0-1000 coordinates for the preview/overlay.
"""
import io

from PIL import Image

PAD_FRAC = 0.35        # context kept around the highlight box
MIN_FRAC = 0.34        # crop is at least this fraction of the frame
MAX_FRAC = 0.85        # ...and never almost-the-whole-frame
CROP_QUALITY = 80


def crop_box_norm(highlight=None, pad_frac=PAD_FRAC,
                  min_frac=MIN_FRAC, max_frac=MAX_FRAC):
    """Crop rectangle in normalized 0-1000 coords: (x0, y0, x1, y1).

    Centred on the highlight (or frame centre), padded, grown to at
    least min_frac of the frame, clamped inside the frame.
    """
    if highlight and all(k in highlight for k in ("x", "y", "w", "h")):
        cx = highlight["x"] + highlight["w"] / 2.0
        cy = highlight["y"] + highlight["h"] / 2.0
        w = highlight["w"] * (1 + 2 * pad_frac)
        h = highlight["h"] * (1 + 2 * pad_frac)
    else:
        cx, cy, w, h = 500.0, 500.0, 0.0, 0.0
    w = min(max(w, min_frac * 1000), max_frac * 1000)
    h = min(max(h, min_frac * 1000), max_frac * 1000)
    x0 = min(max(cx - w / 2.0, 0.0), 1000.0 - w)
    y0 = min(max(cy - h / 2.0, 0.0), 1000.0 - h)
    return (round(x0, 1), round(y0, 1), round(x0 + w, 1), round(y0 + h, 1))


def crop_pixels(box_norm, width, height):
    x0, y0, x1, y1 = box_norm
    return (round(x0 / 1000 * width), round(y0 / 1000 * height),
            round(x1 / 1000 * width), round(y1 / 1000 * height))


def make_crop(jpeg_bytes, highlight=None):
    """Frame JPEG -> (crop_jpeg, crop_w, crop_h, box_norm) or None.

    The crop is upscaled back toward the original frame width (max
    1280) so the model sees it big; JPEG quality stays modest.
    """
    if not jpeg_bytes:
        return None
    try:
        img = Image.open(io.BytesIO(jpeg_bytes)).convert("RGB")
    except Exception:
        return None
    box = crop_box_norm(highlight)
    px = crop_pixels(box, img.width, img.height)
    crop = img.crop(px)
    if crop.width < img.width:
        scale = min(2.0, img.width / max(1, crop.width))
        if scale > 1.05:
            crop = crop.resize((round(crop.width * scale),
                                round(crop.height * scale)),
                               Image.LANCZOS)
    buf = io.BytesIO()
    crop.save(buf, "JPEG", quality=CROP_QUALITY)
    return buf.getvalue(), crop.width, crop.height, box


def remap_highlight(highlight, box_norm):
    """Crop-relative 0-1000 highlight -> full-frame 0-1000 highlight."""
    if not highlight or not box_norm:
        return None
    x0, y0, x1, y1 = box_norm
    cw, ch = (x1 - x0) / 1000.0, (y1 - y0) / 1000.0
    x = x0 + highlight["x"] * cw
    y = y0 + highlight["y"] * ch
    w = highlight["w"] * cw
    h = highlight["h"] * ch
    x = min(max(x, 0.0), 999.0)
    y = min(max(y, 0.0), 999.0)
    return {"x": round(x, 1), "y": round(y, 1),
            "w": round(min(w, 1000.0 - x), 1),
            "h": round(min(h, 1000.0 - y), 1),
            "label": str(highlight.get("label", ""))[:60]}
