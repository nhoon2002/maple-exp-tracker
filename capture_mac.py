"""Find and capture the MapleStory game window in-process (no subprocess, no PNG encode)."""
import Quartz
from PIL import Image

OWNER = "MapleStory Classic World"
TITLE = "MapleStory"

# Generous HUD strip containing "EXP 58,130[17.93%]" as fractions of the window image.
CROP = (0.54, 0.955, 0.70, 0.978)
# Minimap title ("Dungeon" / "The Cave of Evil Eye IV") in the top-left corner.
MAP_TITLE_CROP = (0.030, 0.065, 0.140, 0.110)


def find_window():
    """Return (window_id, bounds dict in points, is_onscreen) or None."""
    ws = Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionAll, Quartz.kCGNullWindowID) or []
    best = None
    for w in ws:
        if w.get("kCGWindowOwnerName") != OWNER or w.get("kCGWindowName") != TITLE:
            continue
        b = dict(w["kCGWindowBounds"])
        if best is None or b["Width"] * b["Height"] > best[1]["Width"] * best[1]["Height"]:
            best = (w["kCGWindowNumber"], b, bool(w.get("kCGWindowIsOnscreen")), w.get("kCGWindowOwnerPID"))
    return best


def _cg_to_pil(img):
    w, h = Quartz.CGImageGetWidth(img), Quartz.CGImageGetHeight(img)
    bpr = Quartz.CGImageGetBytesPerRow(img)
    data = Quartz.CGDataProviderCopyData(Quartz.CGImageGetDataProvider(img))
    # BGRA little-endian premultiplied-first
    return Image.frombuffer("RGBA", (w, h), bytes(data), "raw", "BGRA", bpr, 1).convert("RGB")


def capture_window(wid):
    img = Quartz.CGWindowListCreateImage(
        Quartz.CGRectNull,
        Quartz.kCGWindowListOptionIncludingWindow,
        wid,
        Quartz.kCGWindowImageBoundsIgnoreFraming,
    )
    if img is None or Quartz.CGImageGetWidth(img) == 0:
        return None
    return img


def capture_hud(wid):
    """Return a PIL RGB image of the HUD strip, or None."""
    img = capture_window(wid)
    if img is None:
        return None
    W, H = Quartz.CGImageGetWidth(img), Quartz.CGImageGetHeight(img)
    x0, y0, x1, y1 = CROP
    rect = Quartz.CGRectMake(int(W * x0), int(H * y0), int(W * (x1 - x0)), int(H * (y1 - y0)))
    sub = Quartz.CGImageCreateWithImageInRect(img, rect)
    return _cg_to_pil(sub)


def capture_full(wid):
    img = capture_window(wid)
    return _cg_to_pil(img) if img is not None else None


def capture_map_title(wid):
    """Return a PIL RGB image of the minimap title (region + map name), or None."""
    full = capture_full(wid)
    if full is None:
        return None
    W, H = full.size
    x0, y0, x1, y1 = MAP_TITLE_CROP
    return full.crop((int(W * x0), int(H * y0), int(W * x1), int(H * y1)))
