"""Read "EXP 58,130[17.93%]" from the HUD strip via exact template matching of the bitmap font.

Pipeline:
  1. classify pixels: white (digits/separators) and green (the [ ] brackets)
  2. find the brackets -> the number lives left of '[', the percent between '[' and ']'
  3. detect pixel scale (2 on Retina), downsample to 1x, split glyphs on empty columns
  4. look each glyph up in templates.json; unknown glyphs -> Vision fallback that also learns them
"""
import json
import os
import re
import sys
import threading

from PIL import Image

from paths import data_dir

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATES_PATH = os.path.join(HERE, "templates.json")  # the samples that come with the tracker
# Newly learned samples go here. From source it's the same file; in the app it's outside the app.
LEARNED_PATH = os.path.join(data_dir(), "templates.json")
DIGIT_ROWS = 7  # glyph height in game pixels
HAS_VISION = sys.platform == "darwin"  # Apple's text recognition, used for unknown digits and map names

_lock = threading.Lock()


def _load_templates():
    samples = {}
    for path in (LEARNED_PATH, TEMPLATES_PATH):  # the samples that came with the tracker win
        try:
            with open(path) as f:
                samples.update(json.load(f))
        except (OSError, ValueError):  # missing or damaged
            pass
    return samples


TEMPLATES = _load_templates()


def _save_templates():
    with open(LEARNED_PATH, "w") as f:
        json.dump(TEMPLATES, f, indent=1, sort_keys=True)


def _is_white(p):
    r, g, b = p[:3]
    return r > 200 and g > 200 and b > 200


def _is_green(p):
    r, g, b = p[:3]
    return g > 150 and g > b + 60 and r > 90


class Glyph:
    def __init__(self, x0, x1, bitmap):
        self.x0, self.x1, self.bitmap = x0, x1, bitmap  # x in source pixels; bitmap 1x string key

    @property
    def key(self):
        return self.bitmap


class ReadResult:
    def __init__(self, exp=None, pct=None, text="", unknown=0, error=None):
        self.exp, self.pct, self.text, self.unknown, self.error = exp, pct, text, unknown, error

    @property
    def ok(self):
        return self.exp is not None and self.pct is not None

    def __repr__(self):
        return f"ReadResult(exp={self.exp}, pct={self.pct}, text={self.text!r}, unknown={self.unknown}, error={self.error})"


def _col_has(px, x, y0, y1, fn):
    return any(fn(px[x, y]) for y in range(y0, y1))


def segment(img):
    """Return (scale, glyphs_left_of_bracket, glyphs_inside_brackets) or raise ValueError."""
    img = img.convert("RGB")
    W, H = img.size
    px = img.load()

    # Bracket columns: green pixels forming a tall vertical run (the EXP bar fill is short and wide).
    def green_run(x):
        best = cur = 0
        for y in range(H):
            cur = cur + 1 if _is_green(px[x, y]) else 0
            best = max(best, cur)
        return best

    tall = [x for x in range(W) if green_run(x) >= DIGIT_ROWS]
    if not tall:
        raise ValueError("no brackets found")
    runs = []
    for x in tall:
        if runs and x - runs[-1][1] <= 1:
            runs[-1][1] = x
        else:
            runs.append([x, x])
    if len(runs) < 2:
        raise ValueError("only one bracket found")
    lb, rb = runs[0], runs[1]

    # text rows from the bracket: digits are vertically aligned with brackets
    # vertical extent of the left bracket = longest contiguous green run in its columns
    flags = [any(_is_green(px[x, y]) for x in range(lb[0], lb[1] + 1)) for y in range(H)]
    y0 = y1 = best = 0
    y = 0
    while y < H:
        if flags[y]:
            s = y
            while y < H and flags[y]:
                y += 1
            if y - s > best:
                best, y0, y1 = y - s, s, y
        else:
            y += 1
    scale = max(1, round((y1 - y0) / DIGIT_ROWS))

    def glyphs_in(xa, xb, stop_at_label=False):
        """Split white pixels in [xa, xb) into glyphs. If stop_at_label, walk right-to-left and stop
        at a big gap or a glyph that extends above the digit row (the 'EXP.' label)."""
        cols = [_col_has(px, x, y0, y1, _is_white) for x in range(xa, xb)]
        spans = []
        x = 0
        while x < len(cols):
            if cols[x]:
                s = x
                while x < len(cols) and cols[x]:
                    x += 1
                spans.append((xa + s, xa + x))
            else:
                x += 1
        if stop_at_label:
            kept = []
            for s, e in reversed(spans):
                # the "EXP." label is taller than the digits: stop there
                if any(_col_has(px, xx, max(0, y0 - 3 * scale), y0, _is_white) for xx in range(s, e)):
                    break
                kept.append((s, e))
                if len(kept) > 16:
                    raise ValueError("too many glyphs")
            spans = list(reversed(kept))
        out = []
        for s, e in spans:
            rows_bits = []
            for yy in range(y0, y1, scale):
                rows_bits.append("".join("#" if _is_white(px[xx, yy]) else "." for xx in range(s, e, scale)))
            out.append(Glyph(s, e, "/".join(rows_bits)))
        return out

    left = glyphs_in(max(0, lb[0] - 60 * scale), lb[0], stop_at_label=True)
    inside = glyphs_in(lb[1] + 1, rb[0])
    if not left or not inside:
        raise ValueError("no glyphs")
    return scale, left, inside


def _match(bitmap):
    ch = TEMPLATES.get(bitmap)
    if ch is not None:
        return ch
    # tolerant match: same size, <=1 pixel different
    rows = bitmap.split("/")
    for k, v in TEMPLATES.items():
        kr = k.split("/")
        if len(kr) != len(rows) or any(len(a) != len(b) for a, b in zip(kr, rows)):
            continue
        diff = sum(c1 != c2 for a, b in zip(kr, rows) for c1, c2 in zip(a, b))
        if diff <= 1:
            return v
    return None


def parse(num_text, pct_text):
    digits = re.sub(r"[^0-9]", "", num_text)
    m = re.fullmatch(r"(\d{1,3})\.(\d{1,2})%?", pct_text)
    if not digits or not m:
        return None, None
    pct = float(f"{m.group(1)}.{m.group(2)}")
    if pct > 100:
        return None, None
    return int(digits), pct


def read(img, learn=True):
    """Read EXP and percent from the HUD strip image."""
    try:
        scale, left, inside = segment(img)
    except ValueError as e:
        return ReadResult(error=str(e))

    with _lock:
        num_chars = [_match(g.bitmap) for g in left]
        pct_chars = [_match(g.bitmap) for g in inside]
    unknown = sum(c is None for c in num_chars + pct_chars)

    if unknown == 0:
        num_text, pct_text = "".join(num_chars), "".join(pct_chars)
        exp, pct = parse(num_text, pct_text)
        return ReadResult(exp, pct, f"{num_text}[{pct_text}]", 0, None if exp is not None else "parse failed")

    if not HAS_VISION:
        return ReadResult(unknown=unknown, error="unrecognised digit")

    # Fallback: Vision OCR on each part separately; learn glyphs when counts line up.
    num_v = vision_text(_crop_span(img, left, scale))
    pct_v = vision_text(_crop_span(img, inside, scale))
    num_v_digits = _normalize_num(num_v, left, num_chars)
    pct_v_chars = _normalize_pct(pct_v, inside, pct_chars)
    if learn:
        with _lock:
            changed = _learn(left, num_chars, num_v_digits) | _learn(inside, pct_chars, pct_v_chars)
            if changed:
                _save_templates()
    num_text = num_v_digits or ""
    pct_text = pct_v_chars or ""
    exp, pct = parse(num_text, pct_text)
    return ReadResult(exp, pct, f"{num_text}[{pct_text}] (vision)", unknown,
                      None if exp is not None else f"vision parse failed: {num_v!r} {pct_v!r}")


def _crop_span(img, glyphs, scale):
    pad = 6 * scale
    x0, x1 = glyphs[0].x0 - pad, glyphs[-1].x1 + pad
    c = img.crop((max(0, x0), 0, min(img.width, x1), img.height)).convert("L")
    c = c.point(lambda p: 0 if p > 200 else 255)  # black text on white
    return c.resize((c.width * 3, c.height * 3), Image.NEAREST)


def _normalize_num(text, glyphs, known):
    """Map Vision's reading of the EXP number to one char per glyph (digits and ',')."""
    if not text:
        return None
    t = text.replace(" ", "").replace("O", "0").replace("o", "0").replace("l", "1").replace("I", "1")
    t = re.sub(r"[^0-9.,]", "", t)
    # separators: glyphs narrower than a digit are commas
    chars = []
    digits = [c for c in t if c.isdigit()]
    di = 0
    for g, k in zip(glyphs, known):
        if k is not None and not k.isdigit():
            chars.append(k)
        elif _is_separator(g):
            chars.append(",")
        else:
            if di >= len(digits):
                return None
            chars.append(digits[di])
            di += 1
    if di != len(digits):
        return None
    return "".join(chars)


def _normalize_pct(text, glyphs, known):
    if not text:
        return None
    t = text.replace(" ", "").replace("O", "0").replace("o", "0").replace(",", ".")
    m = re.search(r"(\d{1,3})\.(\d{2})", t)
    if not m:
        return None
    seq = m.group(1) + "." + m.group(2) + "%"
    return seq if len(seq) == len(glyphs) else None


def _is_separator(g):
    rows = g.bitmap.split("/")
    filled_rows = [i for i, r in enumerate(rows) if "#" in r]
    return bool(filled_rows) and min(filled_rows) >= len(rows) - 3


def _learn(glyphs, known, chars):
    if not chars or len(chars) != len(glyphs):
        return False
    changed = False
    for g, k, c in zip(glyphs, known, chars):
        if k is None and g.bitmap not in TEMPLATES:
            TEMPLATES[g.bitmap] = c
            changed = True
    return changed


def read_map_name(img):
    """Read the minimap title. Returns the map name (e.g. "The Burnt Land III") or None.
    The title has two lines: the region ("Warning Street") and the map name."""
    if not HAS_VISION:
        return None
    lines = [l.strip() for l in vision_lines(img.resize((img.width * 2, img.height * 2))) if l.strip()]
    lines = [l for l in lines if re.search(r"[A-Za-z]{2}", l)]
    if not lines:
        return None
    name = clean_map_name(lines[-1] if len(lines) >= 2 else lines[0])
    return name if 2 <= len(name) <= 40 else None


def clean_map_name(name):
    """Fix the usual OCR slips in map names: Roman numerals read as l/1/| ("IIl" -> "III")."""
    name = re.sub(r"\s+", " ", name).strip(" .,:;-")
    words = name.split(" ")
    last = words[-1] if words else ""
    if len(words) > 1 and re.fullmatch(r"[IVXl1|]+", last) and not last.isdigit():
        words[-1] = re.sub(r"[l1|]", "I", words[-1])
    return " ".join(words)


def vision_lines(pil_img):
    """Vision OCR, one string per detected line, top to bottom."""
    import io
    import Quartz
    import Vision
    from Foundation import NSData

    buf = io.BytesIO()
    pil_img.convert("RGB").save(buf, format="PNG")
    data = NSData.dataWithBytes_length_(buf.getvalue(), len(buf.getvalue()))
    src = Quartz.CGImageSourceCreateWithData(data, None)
    cg = Quartz.CGImageSourceCreateImageAtIndex(src, 0, None)
    req = Vision.VNRecognizeTextRequest.alloc().init()
    req.setRecognitionLevel_(0)  # accurate
    req.setUsesLanguageCorrection_(False)
    handler = Vision.VNImageRequestHandler.alloc().initWithCGImage_options_(cg, None)
    handler.performRequests_error_([req], None)
    res = sorted(req.results() or [], key=lambda r: -r.boundingBox().origin.y)  # Vision y is bottom-up
    return [r.topCandidates_(1)[0].string() for r in res]


def vision_text(pil_img):
    import Quartz
    import Vision
    from Foundation import NSData

    import io
    buf = io.BytesIO()
    pil_img.convert("RGB").save(buf, format="PNG")
    data = NSData.dataWithBytes_length_(buf.getvalue(), len(buf.getvalue()))
    src = Quartz.CGImageSourceCreateWithData(data, None)
    cg = Quartz.CGImageSourceCreateImageAtIndex(src, 0, None)
    req = Vision.VNRecognizeTextRequest.alloc().init()
    req.setRecognitionLevel_(0)  # accurate
    req.setUsesLanguageCorrection_(False)
    handler = Vision.VNImageRequestHandler.alloc().initWithCGImage_options_(cg, None)
    ok = handler.performRequests_error_([req], None)
    res = req.results() or []
    return " ".join(r.topCandidates_(1)[0].string() for r in res)
