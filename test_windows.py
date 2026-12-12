"""Tests for the Windows side. Those that need real Windows are skipped elsewhere."""
import sys
import unittest

from PIL import Image

from capture_win import black_fraction, pick_game

ON_WINDOWS = sys.platform == "win32"


def w(title, exe, **k):
    return {"hwnd": 1, "title": title, "cls": "", "exe": exe, "pid": 1, "visible": True, "minimised": False, **k}


class TestPickGame(unittest.TestCase):
    def test_ignores_browsers(self):
        game = w("MapleStory", "MapleStory.exe", hwnd=2)
        self.assertEqual(pick_game([w("MapleStory Classic World - Chrome", "chrome.exe"), game]), game)
        self.assertIsNone(pick_game([w("MapleStory", "chrome.exe"), w("MapleStory guide", "msedge.exe")]))

    def test_ignores_the_launcher_and_us(self):
        self.assertIsNone(pick_game([w("Nexon Launcher", "nexon_launcher.exe"), w("EXP Tracker", "EXP Tracker.exe")]))

    def test_prefers_the_exact_title(self):
        game = w("MapleStory", "game.exe", hwnd=2)
        self.assertEqual(pick_game([w("MapleStory Classic World", "game.exe"), game]), game)

    def test_accepts_a_longer_title(self):
        game = w("MapleStory Classic World", "game.exe")
        self.assertEqual(pick_game([game]), game)

    def test_ignores_hidden_windows(self):
        self.assertIsNone(pick_game([w("MapleStory", "game.exe", visible=False)]))


class TestBlackFraction(unittest.TestCase):
    def test_black_fraction(self):
        self.assertEqual(black_fraction(Image.new("RGB", (4, 4))), 1.0)
        self.assertEqual(black_fraction(Image.new("RGB", (4, 4), (9, 99, 9))), 0.0)


@unittest.skipUnless(ON_WINDOWS, "needs Windows")
class TestRealWindow(unittest.TestCase):
    """Uses a plain window titled "MapleStory" in place of the game."""

    def setUp(self):
        import tkinter
        import capture_win
        self.cw = capture_win
        capture_win.set_dpi_aware()
        self.root = tkinter.Tk()
        self.root.title("MapleStory")
        self.root.geometry("400x300+60+60")
        self.root.configure(bg="#20c040")
        self.root.update()
        self.open = True

    def tearDown(self):
        if self.open:
            self.root.destroy()

    def test_captures_the_client_area(self):
        wid, bounds, onscreen, _pid = self.cw.find_window()
        self.assertTrue(onscreen)
        img = self.cw.print_window(wid)
        self.assertEqual(img.size, (bounds["Width"], bounds["Height"]))
        for got, want in zip(img.getpixel((img.width // 2, img.height // 2)), (0x20, 0xC0, 0x40)):
            self.assertAlmostEqual(got, want, delta=8)
        hud = self.cw.capture_hud(wid)
        self.assertLess(hud.width, img.width)

    def test_minimised(self):
        wid = self.cw.find_window()[0]
        self.root.iconify()
        self.root.update()
        self.assertIsNone(self.cw.client_bounds(wid))
        self.assertIsNone(self.cw.capture_hud(wid))
        self.assertFalse(self.cw.find_window()[2])

    def test_closed(self):
        wid = self.cw.find_window()[0]
        self.root.destroy()
        self.open = False
        self.assertIsNone(self.cw.client_bounds(wid))
        self.assertIsNone(self.cw.capture_hud(wid))
        self.assertIsNone(self.cw.find_window())


if __name__ == "__main__":
    unittest.main()
