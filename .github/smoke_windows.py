"""Run the packaged app over a stand-in game window, click its real buttons and check what happened.
Usage: python .github/smoke_windows.py "dist/EXP Tracker/EXP Tracker.exe"   (screenshots go to shots/)"""
import ctypes
import glob
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import capture_win as cw  # noqa: E402

GAME = """
import sys, tkinter as t
from PIL import Image, ImageTk
sys.path.insert(0, sys.argv[1])
import capture_win; capture_win.set_dpi_aware()
r = t.Tk(); r.title("MapleStory"); r.geometry("900x650+20+20"); r.configure(bg="#5a96c8")
img = ImageTk.PhotoImage(Image.open(sys.argv[1] + "/fixtures/win_hud_156988_48.42.png"))
t.Label(r, image=img, bd=0).place(x=450 + 54, y=650 - 35)
r.after(120000, r.destroy); r.after(200, r.focus_force); r.mainloop()
"""
user32 = ctypes.windll.user32
os.makedirs("shots", exist_ok=True)


def shot(name):
    from PIL import ImageGrab
    ImageGrab.grab().save(f"shots/{name}.png")


def click(x, y):
    user32.SetCursorPos(int(x), int(y))
    for event in (0x0002, 0x0004):  # left down, left up
        user32.mouse_event(event, 0, 0, 0, 0)
        time.sleep(0.1)
    time.sleep(1.5)


def key(code):
    user32.keybd_event(code, 0, 0, 0)
    user32.keybd_event(code, 0, 2, 0)
    time.sleep(0.5)


cw.set_dpi_aware()
data = os.path.join(os.environ["LOCALAPPDATA"], "EXP Tracker")
game = subprocess.Popen([sys.executable, "-c", GAME, ROOT])
time.sleep(4)
app = subprocess.Popen([sys.argv[1]])
try:
    time.sleep(10)
    wid, area, _, pid = cw.find_window()
    panel_x, bar_y = area["X"] + area["Width"] - 280, area["Y"] + 48 + 241
    shot("1_not_started")
    assert app.poll() is None, "the app closed by itself"
    assert subprocess.run([sys.argv[1]], timeout=30).returncode == 0  # a second launch just exits

    click(panel_x + 100, bar_y + 16)  # Start session
    time.sleep(3)
    shot("2_running")
    assert cw.foreground_pid() == pid, "clicking the button took focus from the game"
    logs = glob.glob(os.path.join(data, "sessions", "*.csv"))
    assert logs, "no session log"
    with open(logs[0], encoding="utf-8") as f:
        text = f.read()
    print(text)
    assert "156988,48.42,baseline" in text

    click(panel_x + 245, bar_y + 16)  # the "..." menu
    shot("3_menu")
    click(area["X"] + 60, area["Y"] + 500)  # clicking the game closes it
    shot("4_menu_closed")
    assert cw.foreground_pid() == pid, "the game did not get focus back"
    click(panel_x + 245, bar_y + 16)
    key(0x26)  # Up: last item, Quit
    key(0x0D)  # Enter
    assert app.wait(timeout=10) == 0
finally:
    shot("5_end")
    for proc in (app, game):
        if proc.poll() is None:
            proc.kill()
    log = os.path.join(data, "tracker.log")
    if os.path.exists(log):
        with open(log, encoding="utf-8") as f:
            print("tracker.log:", f.read())
print("smoke test passed")
