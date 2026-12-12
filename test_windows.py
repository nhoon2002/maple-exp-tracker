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


class TestReport(unittest.TestCase):
    def test_a_failing_section_keeps_the_rest(self):
        from win_check import Report
        r = Report()
        r.section("first", lambda: r.add("answer: 1"))
        r.section("broken", lambda: 1 / 0)
        r.section("last", lambda: r.add("answer: 2"))
        self.assertIn("answer: 1", r.text())
        self.assertIn("ZeroDivisionError", r.text())
        self.assertIn("answer: 2", r.text())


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

    def _check(self):
        import tempfile
        import zipfile
        import win_check
        with tempfile.TemporaryDirectory() as d:
            with zipfile.ZipFile(win_check.run_check(d, countdown=0, overlay_seconds=1)) as z:
                report = z.read("report.txt").decode("utf-8")
                print(report)  # shows up in the GitHub log
                return z.namelist(), report

    def test_pc_check(self):
        names, report = self._check()
        self.assertIn("printwindow_client.png", names)
        for line in ("game window:", "display scale:", "game elevated:", "overlay visible: True"):
            self.assertIn(line, report)
        self.assertNotIn("open windows:", report)  # private, so only listed when the game isn't found

    def test_pc_check_without_the_game(self):
        self.root.destroy()
        self.open = False
        names, report = self._check()
        self.assertIn("open windows:", report)
        self.assertEqual(names, ["report.txt"])


if __name__ == "__main__":
    unittest.main()
