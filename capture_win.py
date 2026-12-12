"""Find and capture the MapleStory window on Windows, using only what Windows ships with.

Imports cleanly on any system (the Windows libraries load on first use), so the plain logic can be tested anywhere.
All sizes and positions are in physical pixels.
"""
import ctypes
import functools
import os

from PIL import Image, ImageChops, ImageGrab

TITLE = "MapleStory"
# Programs that may have "MapleStory" in their title without being the game.
NOT_THE_GAME = {"chrome", "msedge", "firefox", "brave", "opera", "vivaldi", "explorer", "discord"}

# The strip containing "EXP 156,988[48.42%]", in pixels: left and right from the middle of the game area,
# top and bottom from its bottom edge. The game draws its bottom bar at a fixed size in the middle.
# Measured at 1366x768.
STRIP = (54, 35, 273, 17)

PW_CLIENTONLY, PW_RENDERFULLCONTENT = 1, 2


# ---------------------------------------------------------------- plain logic
def pick_game(windows):
    """Return the game's entry from list_windows(), or None."""
    ok = [w for w in windows if w["visible"] and w["title"].startswith(TITLE)
          and os.path.splitext(w["exe"])[0].lower() not in NOT_THE_GAME]
    return next((w for w in ok if w["title"] == TITLE), ok[0] if ok else None)


def black_fraction(img):
    """How much of the image is pure black, 0 to 1. A failed capture is usually all black."""
    img = img.convert("RGB")
    r, g, b = img.split()
    brightest = ImageChops.lighter(ImageChops.lighter(r, g), b)
    return brightest.histogram()[0] / (img.width * img.height)


# ---------------------------------------------------------------- Windows calls
@functools.lru_cache(maxsize=None)
def _api():
    """Load user32, gdi32 and kernel32 with their argument types (handles are 64-bit)."""
    from ctypes import wintypes as t
    u, g, k = (ctypes.WinDLL(n, use_last_error=True) for n in ("user32", "gdi32", "kernel32"))

    def sig(fn, res, *args):
        fn.restype, fn.argtypes = res, args

    rect = ctypes.POINTER(t.RECT)
    u.EnumProc = ctypes.WINFUNCTYPE(t.BOOL, t.HWND, t.LPARAM)
    sig(u.EnumWindows, t.BOOL, u.EnumProc, t.LPARAM)
    sig(u.GetWindowTextW, ctypes.c_int, t.HWND, t.LPWSTR, ctypes.c_int)
    sig(u.GetClassNameW, ctypes.c_int, t.HWND, t.LPWSTR, ctypes.c_int)
    sig(u.IsWindow, t.BOOL, t.HWND)
    sig(u.IsWindowVisible, t.BOOL, t.HWND)
    sig(u.IsIconic, t.BOOL, t.HWND)
    sig(u.GetWindowThreadProcessId, t.DWORD, t.HWND, ctypes.POINTER(t.DWORD))
    sig(u.GetForegroundWindow, t.HWND)
    sig(u.GetWindowRect, t.BOOL, t.HWND, rect)
    sig(u.GetClientRect, t.BOOL, t.HWND, rect)
    sig(u.ClientToScreen, t.BOOL, t.HWND, ctypes.POINTER(t.POINT))
    sig(u.GetDpiForWindow, t.UINT, t.HWND)
    sig(u.SetProcessDpiAwarenessContext, t.BOOL, t.HANDLE)
    sig(u.WindowFromPoint, t.HWND, t.POINT)
    sig(u.GetAncestor, t.HWND, t.HWND, t.UINT)
    sig(u.SetForegroundWindow, t.BOOL, t.HWND)
    sig(u.SetWindowPos, t.BOOL, t.HWND, t.HWND, *[ctypes.c_int] * 4, t.UINT)
    sig(u.GetDC, t.HDC, t.HWND)
    sig(u.ReleaseDC, ctypes.c_int, t.HWND, t.HDC)
    sig(u.PrintWindow, t.BOOL, t.HWND, t.HDC, t.UINT)
    sig(g.CreateCompatibleDC, t.HDC, t.HDC)
    sig(g.CreateCompatibleBitmap, t.HBITMAP, t.HDC, ctypes.c_int, ctypes.c_int)
    sig(g.SelectObject, t.HGDIOBJ, t.HDC, t.HGDIOBJ)
    sig(g.DeleteObject, t.BOOL, t.HGDIOBJ)
    sig(g.DeleteDC, t.BOOL, t.HDC)
    sig(g.GetDIBits, ctypes.c_int, t.HDC, t.HBITMAP, t.UINT, t.UINT, ctypes.c_void_p, ctypes.c_void_p, t.UINT)
    sig(k.OpenProcess, t.HANDLE, t.DWORD, t.BOOL, t.DWORD)
    sig(k.QueryFullProcessImageNameW, t.BOOL, t.HANDLE, t.DWORD, t.LPWSTR, ctypes.POINTER(t.DWORD))
    sig(k.CloseHandle, t.BOOL, t.HANDLE)
    return u, g, k


def set_dpi_aware():
    """Ask Windows for real pixel sizes. Call once at startup, before anything touches a window."""
    _api()[0].SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # per-monitor v2


def _pid(hwnd):
    pid = ctypes.c_ulong()
    _api()[0].GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def _exe_name(pid):
    k = _api()[2]
    h = k.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION: name only
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        n = ctypes.c_ulong(len(buf))
        return os.path.basename(buf.value) if k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)) else ""
    finally:
        k.CloseHandle(h)


def list_windows():
    """Every titled top-level window."""
    u = _api()[0]
    out = []

    def visit(hwnd, _):
        buf = ctypes.create_unicode_buffer(512)
        if u.GetWindowTextW(hwnd, buf, len(buf)):
            title = buf.value
            u.GetClassNameW(hwnd, buf, len(buf))
            pid = _pid(hwnd)
            out.append({"hwnd": hwnd, "title": title, "cls": buf.value, "exe": _exe_name(pid), "pid": pid,
                        "visible": bool(u.IsWindowVisible(hwnd)), "minimised": bool(u.IsIconic(hwnd))})
        return True

    u.EnumWindows(u.EnumProc(visit), 0)
    return out


def _rect(fn, hwnd):
    from ctypes import wintypes
    r = wintypes.RECT()
    return r if fn(hwnd, ctypes.byref(r)) else None


def window_bounds(hwnd):
    """The whole window including its frame, or None."""
    r = _rect(_api()[0].GetWindowRect, hwnd)
    return r and {"X": r.left, "Y": r.top, "Width": r.right - r.left, "Height": r.bottom - r.top}


def client_bounds(hwnd):
    """The game area without title bar or borders, or None if the window is gone or minimised."""
    from ctypes import wintypes
    u = _api()[0]
    if not u.IsWindow(hwnd) or u.IsIconic(hwnd):
        return None
    r, p = _rect(u.GetClientRect, hwnd), wintypes.POINT(0, 0)
    if r is None or r.right <= 0 or r.bottom <= 0 or not u.ClientToScreen(hwnd, ctypes.byref(p)):
        return None
    return {"X": p.x, "Y": p.y, "Width": r.right, "Height": r.bottom}


def window_scale(hwnd):
    """Display scale of the window's monitor: 1.0 at 100%, 1.5 at 150%."""
    return (_api()[0].GetDpiForWindow(hwnd) or 96) / 96


def move_on_top(hwnd, x, y):
    """Move one of our windows to physical pixel (x, y), above everything, without giving it focus."""
    _api()[0].SetWindowPos(hwnd, ctypes.c_void_p(-1), int(x), int(y), 0, 0, 0x0001 | 0x0010)  # NOSIZE | NOACTIVATE


def focus_window(hwnd):
    """Hand the keyboard back to the game after one of our menus or dialogs."""
    _api()[0].SetForegroundWindow(hwnd)


def foreground_pid():
    """Process id of the program in front (0 if none)."""
    hwnd = _api()[0].GetForegroundWindow()
    return _pid(hwnd) if hwnd else 0


def find_window():
    """Return (hwnd, bounds, is_onscreen, pid) or None."""
    w = pick_game(list_windows())
    if w is None:
        return None
    bounds = client_bounds(w["hwnd"])
    return w["hwnd"], bounds or {}, bounds is not None, w["pid"]


def print_window(hwnd, client_only=True):
    """Ask Windows for the window's picture, even if other windows cover it. PIL RGB image or None."""
    u, g, _ = _api()
    b = client_bounds(hwnd)  # also rules out closed and minimised windows
    if b and not client_only:
        b = window_bounds(hwnd)
    if not b:
        return None
    w, h = b["Width"], b["Height"]
    screen = u.GetDC(None)
    dc = g.CreateCompatibleDC(screen)
    bmp = g.CreateCompatibleBitmap(screen, w, h)
    old = g.SelectObject(dc, bmp)
    try:
        if not u.PrintWindow(hwnd, dc, PW_RENDERFULLCONTENT | (PW_CLIENTONLY if client_only else 0)):
            return None
        g.SelectObject(dc, old)  # GetDIBits needs the bitmap deselected
        # BITMAPINFOHEADER: 32-bit, top-down (negative height), uncompressed
        header = (ctypes.c_int32 * 10)(40, w, -h, 1 | (32 << 16), 0, 0, 0, 0, 0, 0)
        buf = ctypes.create_string_buffer(w * h * 4)
        if g.GetDIBits(dc, bmp, 0, h, buf, header, 0) != h:
            return None
        return Image.frombuffer("RGB", (w, h), buf.raw, "raw", "BGRX", 0, 1)
    finally:
        g.SelectObject(dc, old)
        g.DeleteObject(bmp)
        g.DeleteDC(dc)
        u.ReleaseDC(None, screen)


def grab_screen(box):
    """Picture of the screen inside (left, top, right, bottom)."""
    return ImageGrab.grab(box, all_screens=True)


def strip_box(w, h):
    """The EXP strip as (left, top, right, bottom) inside a game area of w by h."""
    left, top, right, bottom = STRIP
    return w // 2 + left, h - top, w // 2 + right, h - bottom


def _strip_on_screen(hwnd):
    b = client_bounds(hwnd)
    if b is None:
        return None
    x0, y0, x1, y1 = strip_box(b["Width"], b["Height"])
    return b["X"] + x0, b["Y"] + y0, b["X"] + x1, b["Y"] + y1


def strip_visible(hwnd):
    """True if no other window covers the EXP strip."""
    from ctypes import wintypes
    u, box = _api()[0], _strip_on_screen(hwnd)
    if box is None:
        return False
    x0, y0, x1, y1 = box
    return all(u.GetAncestor(u.WindowFromPoint(wintypes.POINT(x, (y0 + y1) // 2)), 2) == hwnd  # 2: top-level window
               for x in (x0 + 2, (x0 + x1) // 2, x1 - 2))


# ---------------------------------------------------------------- same functions as capture_mac
def capture_full(wid):
    return print_window(wid)


def crop_hud(img):
    return img.crop(strip_box(*img.size))


def capture_hud(wid):
    """Return a PIL RGB image of the HUD strip, or None.

    MapleStory runs as administrator. If we do too, Windows lets us capture its window even when
    something covers it. Otherwise read the strip off the screen, as long as it is visible."""
    img = print_window(wid)
    if img is not None and black_fraction(img) < 1:
        return crop_hud(img)
    if not strip_visible(wid):
        return None
    return grab_screen(_strip_on_screen(wid)).convert("RGB")


def capture_map_title(wid):
    """Map names aren't read on Windows: the spot label is typed by hand."""
    return None
