"""Tests for the Windows side. Those that need real Windows are skipped elsewhere."""
import os
import sys
import unittest
from unittest import mock

from PIL import Image

import capture_win
import ocr
from capture_win import black_fraction, pick_game

STRIP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "win_hud_156988_48.42.png")


def game_picture(w, h):
    """A blank game screen with the real EXP strip where the game draws it: fixed size, bottom centre."""
    img = Image.new("RGB", (w, h), (90, 140, 200))
    img.paste(Image.open(STRIP), (w // 2 + 54, h - 35))
    return img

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


class TestReadingTheGame(unittest.TestCase):
    def test_reads_the_strip_at_any_window_size(self):
        for size in ((1366, 768), (1024, 768), (1920, 1080)):
            res = ocr.read(capture_win.crop_hud(game_picture(*size)), learn=False)
            self.assertEqual((res.exp, res.pct, res.unknown), (156988, 48.42, 0), size)

    def _hud(self, printed, visible):
        screen = game_picture(1366, 768)
        area = {"X": 0, "Y": 0, "Width": 1366, "Height": 768}
        with mock.patch.object(capture_win, "print_window", return_value=printed), \
                mock.patch.object(capture_win, "client_bounds", return_value=area), \
                mock.patch.object(capture_win, "strip_visible", return_value=visible), \
                mock.patch.object(capture_win, "grab_screen", side_effect=screen.crop):
            return capture_win.capture_hud(1)

    def test_falls_back_to_the_screen(self):
        for printed in (None, Image.new("RGB", (1366, 768))):  # refused, or all black
            self.assertEqual(ocr.read(self._hud(printed, True), learn=False).exp, 156988)

    def test_does_not_read_another_window_covering_the_strip(self):
        self.assertIsNone(self._hud(None, False))

    def test_window_capture_works_while_covered(self):
        self.assertEqual(ocr.read(self._hud(game_picture(1366, 768), False), learn=False).exp, 156988)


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
        self.root.geometry("700x300+60+60")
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

    def test_strip_visible(self):
        import tkinter
        wid = self.cw.find_window()[0]
        self.root.attributes("-topmost", True)
        self.root.update()
        self.assertTrue(self.cw.strip_visible(wid))
        cover = tkinter.Toplevel(self.root)
        cover.geometry("800x400+40+40")
        cover.attributes("-topmost", True)
        cover.lift()
        self.root.update()
        self.assertFalse(self.cw.strip_visible(wid))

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
