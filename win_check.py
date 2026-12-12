"""One-off check on the Windows PC: can we find and capture the game, read the EXP, and draw on top of it?
Saves everything to one zip on the Desktop."""
import ctypes
import os
import platform
import sys
import tempfile
import time
import traceback
import zipfile

from PIL import ImageGrab

import capture_win as cw
import ocr

ZIP_NAME = "EXP Tracker RESULTS.zip"
INTRO = ("Open MapleStory, then click into the game. Screenshots of the game will be saved, "
         "including any chat and character names on screen.")


class Report:
    def __init__(self):
        self.lines = []

    def add(self, line):
        self.lines.append(str(line))

    def section(self, name, fn):
        """Run one part of the check. If it fails, note why and carry on."""
        self.add(f"\n== {name}")
        try:
            return fn()
        except Exception:
            self.add(traceback.format_exc())

    def text(self):
        return "\n".join(self.lines) + "\n"


def is_elevated(pid):
    """True/False, or a note if Windows won't say (usual when the game is elevated and we aren't)."""
    from ctypes import wintypes as t
    k, a = ctypes.WinDLL("kernel32", use_last_error=True), ctypes.WinDLL("advapi32", use_last_error=True)
    k.OpenProcess.restype, k.OpenProcess.argtypes = t.HANDLE, (t.DWORD, t.BOOL, t.DWORD)
    k.CloseHandle.argtypes = (t.HANDLE,)
    a.OpenProcessToken.argtypes = (t.HANDLE, t.DWORD, ctypes.POINTER(t.HANDLE))
    a.GetTokenInformation.argtypes = (t.HANDLE, ctypes.c_int, ctypes.c_void_p, t.DWORD, ctypes.POINTER(t.DWORD))
    proc = k.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not proc:
        return f"unknown (error {ctypes.get_last_error()})"
    token = t.HANDLE()
    try:
        if not a.OpenProcessToken(proc, 8, ctypes.byref(token)):  # TOKEN_QUERY
            return f"unknown (error {ctypes.get_last_error()})"
        value, size = t.DWORD(), t.DWORD()
        if not a.GetTokenInformation(token, 20, ctypes.byref(value), 4, ctypes.byref(size)):  # TokenElevation
            return f"unknown (error {ctypes.get_last_error()})"
        return bool(value.value)
    finally:
        if token:
            k.CloseHandle(token)
        k.CloseHandle(proc)


def desktop_dir():
    """The real Desktop folder (OneDrive may have moved it)."""
    import uuid
    path = ctypes.c_wchar_p()
    guid = (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID("B4BFCC3A-DB2C-424C-B029-7FE99A87C641").bytes_le)
    if ctypes.windll.shell32.SHGetKnownFolderPath(guid, 0, None, ctypes.byref(path)) == 0 and path.value:
        return path.value
    return os.path.expanduser("~")


def grab_screen(b):
    return ImageGrab.grab((b["X"], b["Y"], b["X"] + b["Width"], b["Y"] + b["Height"]), all_screens=True)


def run_check(out_dir, countdown=5, overlay_seconds=10):
    """Run every check and return the path of the zip it made."""
    cw.set_dpi_aware()
    for left in range(countdown, 0, -1):
        print(f"Starting in {left}... click into the game now")
        time.sleep(1)
    r, images = Report(), {}
    game = r.section("game window", lambda: cw.pick_game(cw.list_windows()))

    def system():
        r.add(f"windows: {platform.platform()} {platform.machine()}")
        r.add(f"tracker elevated: {is_elevated(os.getpid())}")
    r.section("system", system)

    if game is None:
        def others():
            r.add("game window: not found")
            r.add("open windows:")
            for w in cw.list_windows():
                if w["visible"]:
                    r.add(f"  {w['title']!r} class={w['cls']!r} exe={w['exe']!r} minimised={w['minimised']}")
        r.section("no game", others)
        return _save(out_dir, r, images)

    hwnd = game["hwnd"]

    def describe():
        r.add(f"game window: {game['title']!r} class={game['cls']!r} exe={game['exe']!r} minimised={game['minimised']}")
        r.add(f"whole window: {cw.window_bounds(hwnd)}")
        r.add(f"game area: {cw.client_bounds(hwnd)}")
        r.add(f"display scale: {cw.window_scale(hwnd)}")
        r.add(f"game elevated: {is_elevated(game['pid'])}")
        r.add(f"game in front: {cw.foreground_pid() == game['pid']}")
    r.section("game", describe)

    def grab(name, fn):
        def go():
            t = time.perf_counter()
            img = fn()
            ms = (time.perf_counter() - t) * 1000
            if img is None:
                r.add(f"{name}: nothing captured ({ms:.0f} ms)")
                return
            img = img.convert("RGB")
            images[name] = img
            r.add(f"{name}: {img.size} black={cw.black_fraction(img):.3f} ({ms:.0f} ms)")
            if name == "printwindow_full":
                return
            hud = cw.crop_hud(img)
            r.add(f"read: {ocr.read(hud, learn=False)}")
            try:
                scale, left, inside = ocr.segment(hud)
            except ValueError as e:
                r.add(f"digits: {e}")
                return
            r.add(f"digit scale: {scale}")
            for g in left + inside:
                r.add(f"  {g.bitmap}")
        r.section(name, go)

    grab("printwindow_client", lambda: cw.print_window(hwnd))
    grab("printwindow_full", lambda: cw.print_window(hwnd, client_only=False))
    # A screen grab shows whatever is on top, so only take one while that is the game.
    if cw.foreground_pid() == game["pid"]:
        grab("screen", lambda: grab_screen(cw.client_bounds(hwnd)))
    else:
        r.add("\nscreen: skipped, the game was not in front")

    r.section("overlay", lambda: check_overlay(r, images, game, overlay_seconds))
    return _save(out_dir, r, images)


def check_overlay(r, images, game, seconds):
    """Show a click-through box over the game and see whether it is on top and leaves the game in front."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QLabel
    app = QApplication.instance() or QApplication([])
    box = QLabel("EXP Tracker test")
    box.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
                       | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus)
    box.setAttribute(Qt.WA_ShowWithoutActivating)
    box.setStyleSheet("background: #ffcc40; color: black; font-size: 16px")
    box.setAlignment(Qt.AlignTop | Qt.AlignHCenter)
    box.resize(200, 80)
    before = cw.foreground_pid()
    area = cw.client_bounds(game["hwnd"])
    if area is None:
        r.add("overlay: skipped, the game is minimised")
        return
    x, y = area["X"] + 40, area["Y"] + 40
    box.show()
    cw.move_on_top(int(box.winId()), x, y)
    if seconds > 1:
        print(f"A yellow box should be over the game for {seconds} seconds. Click on it: the click should reach the game.")
    grabbed, end = False, time.time() + seconds
    while time.time() < end:
        app.processEvents()
        if not grabbed and time.time() > end - seconds + 0.5:
            grabbed = True
            shot = grab_screen({"X": x, "Y": y, "Width": 160, "Height": 60})
            images["overlay"] = shot
            px = shot.convert("RGB").getpixel((20, 50))
            r.add(f"overlay visible: {all(abs(a - b) < 12 for a, b in zip(px, (255, 204, 64)))} pixel={px}")
        time.sleep(0.02)
    after = cw.foreground_pid()
    r.add(f"front program before/after: game={before == game['pid']}/{after == game['pid']} unchanged={before == after}")
    box.close()


def _save(out_dir, report, images):
    path = os.path.join(out_dir, ZIP_NAME)
    with tempfile.TemporaryDirectory() as d, zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("report.txt", report.text())
        for name, img in images.items():
            p = os.path.join(d, name + ".png")
            img.save(p)
            z.write(p, name + ".png")
    return path


def main():
    print(INTRO)
    try:
        print("\nDone. Saved to:", run_check(desktop_dir()))
    except Exception:
        traceback.print_exc()
    input("Press Enter to close.")


if __name__ == "__main__":
    sys.exit(main())
