"""Tests for the Windows side. Those that need real Windows are skipped elsewhere."""
import importlib.util
import os
import sys
import tempfile
import time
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

    def test_only_the_exact_title_counts(self):
        # the game's title is exactly "MapleStory"; other programs add something to it
        self.assertIsNone(pick_game([w("MapleStory notes.txt - Notepad", "notepad.exe"),
                                     w("MapleStory Classic World", "whale.exe")]))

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


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "needs PySide6")
class TestOverlay(unittest.TestCase):
    """The overlay itself, with the game window faked."""

    def setUp(self):
        if not ON_WINDOWS:
            os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        import session
        import tracker_win
        self.app = QApplication.instance() or QApplication([])
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.area = {"X": 100, "Y": 50, "Width": 1366, "Height": 768}
        self.front = 42
        self.moves = {}
        for target, name, new in (
                (session, "SESSIONS_DIR", d.name),
                (session, "SETTINGS_PATH", os.path.join(d.name, "settings.json")),
                (capture_win, "client_bounds", lambda wid: self.area),
                (capture_win, "window_scale", lambda wid: 1.5),
                (capture_win, "foreground_pid", lambda: self.front),
                (capture_win, "focus_window", lambda wid: None),
                (capture_win, "move_on_top", lambda hwnd, x, y: self.moves.update({hwnd: (x, y)}))):
            p = mock.patch.object(target, name, new)
            p.start()
            self.addCleanup(p.stop)
        self.tracker = session.Tracker(2)
        self.addCleanup(self.tracker._close_csv)
        self.tracker.wid, self.tracker.pid = 7, 42
        self.ctl = tracker_win.Controller(self.tracker)
        self.ctl.show_summary = lambda summary: None  # a dialog would block the test
        self.addCleanup(self.ctl.close)

    def _visible(self):
        return self.ctl.stats.isVisible(), self.ctl.bar.isVisible()

    def test_window_flags(self):
        from PySide6.QtCore import Qt
        for win in (self.ctl.stats, self.ctl.bar):
            for flag in (Qt.WindowDoesNotAcceptFocus, Qt.WindowStaysOnTopHint, Qt.FramelessWindowHint):
                self.assertTrue(win.windowFlags() & flag, (win, flag))
        self.assertTrue(self.ctl.stats.windowFlags() & Qt.WindowTransparentForInput)
        self.assertFalse(self.ctl.bar.windowFlags() & Qt.WindowTransparentForInput)

    def test_shows_only_while_the_game_is_in_front(self):
        self.tracker.start_session()
        self.ctl.tick()
        self.assertEqual(self._visible(), (True, True))
        self.front = 99                       # another program
        self.ctl.tick()
        self.assertEqual(self._visible(), (False, False))
        self.front = 42
        self.ctl.tick()
        self.assertEqual(self._visible(), (True, True))
        area, self.area = self.area, None     # minimised or closed
        self.ctl.tick()
        self.assertEqual(self._visible(), (False, False))
        self.area = area
        self.ctl.tick()
        self.assertEqual(self._visible(), (True, True))
        self.assertTrue(self.tracker.running)  # the session survives all of it

    def test_position_follows_the_game(self):
        self.ctl.tick()
        stats, bar = int(self.ctl.stats.winId()), int(self.ctl.bar.winId())
        # top right at 150%: 100 + 1366 - (268 + 12) * 1.5, 50 + 48 * 1.5
        self.assertEqual(self.moves[stats], (1046, 122))
        self.assertEqual(self.moves[bar], (1046, 122 + (238 + 3) * 1.5))
        self.area = {**self.area, "X": -1900}
        self.ctl.tick()
        self.assertEqual(self.moves[stats], (-954, 122))

    def test_does_not_cover_its_own_menu_or_dialogs(self):
        self.ctl.tick()
        self.moves.clear()
        self.front = os.getpid()  # our menu or a dialog is open
        self.ctl.tick()
        self.assertEqual(self._visible(), (True, True))
        self.assertEqual(self.moves, {})  # moving also raises, which would put the bar over the menu
        self.front = 42
        self.ctl.tick()
        self.assertEqual(len(self.moves), 2)

    def test_hide_stats_keeps_the_buttons(self):
        self.ctl.tick()
        self.ctl.toggle_stats()
        self.ctl.tick()
        self.assertEqual(self._visible(), (False, True))

    def test_start_and_end_button(self):
        button = self.ctl.bar.main_button
        self.assertEqual(button.text(), "Start session")
        button.click()
        self.assertEqual(button.text(), "End session")
        self.assertTrue(self.tracker.running)
        button.click()
        self.assertEqual(button.text(), "Start session")
        self.assertFalse(self.tracker.running)

    def test_language_switch(self):
        import i18n
        import session
        from PySide6.QtWidgets import QApplication
        self.addCleanup(i18n.use, "en")
        self.ctl.set_language("ko")
        QApplication.processEvents()
        self.assertEqual(self.ctl.bar.main_button.text(), "측정 시작")
        texts = [a.text() for a in self.ctl.menu.actions()]
        self.assertIn("기록 폴더 열기", texts)
        self.assertIn("Language / 언어", texts)
        self.assertEqual(session.load_settings()["language"], "ko")
        self.ctl.bar.main_button.click()
        self.assertEqual(self.ctl.main_action.text(), "측정 종료")
        self.ctl.set_language("en")
        QApplication.processEvents()
        self.assertEqual(self.ctl.bar.main_button.text(), "End session")  # the session keeps running
        self.assertEqual([a.text() for a in self.ctl.menu.actions()].count("End session"), 1)

    def test_position_and_opacity_are_remembered(self):
        import session
        self.ctl.set_anchor("Top center")
        self.ctl.set_opacity(40)
        self.assertEqual(session.load_settings(), {"anchor": "Top center", "opacity": 40})
        self.assertAlmostEqual(self.ctl.stats.windowOpacity(), 0.40, places=1)
        self.assertAlmostEqual(self.ctl.bar.windowOpacity(), 0.85, places=1)  # buttons stay readable

    def test_bad_saved_opacity(self):
        import session
        import tracker_win
        session.save_settings({"opacity": "lots", "anchor": 5, "spot": None})
        ctl = tracker_win.Controller(session.Tracker(2))
        self.addCleanup(ctl.close)
        self.assertEqual((ctl.opacity, ctl.anchor, ctl.tracker.spot), (100, "Top right", ""))

    def test_draws_every_state(self):
        shots = {}
        tr, t0 = self.tracker, time.time() - 900
        tr.status, tr.preview = "ok", (156_988, 48.42)
        shots["not_started"] = self.ctl.stats.grab()
        tr.start_session()
        tr.spot = "Ant Tunnel I"
        shots["waiting"] = self.ctl.stats.grab()
        for i in range(0, 900, 2):
            exp = 156_988 + i * (5 if i < 400 else 8)
            tr.record(t0 + i, exp, int(exp / 324_221 * 10_000) / 100)
        shots["running"] = self.ctl.stats.grab()
        tr.end_session()
        shots["ended"] = self.ctl.stats.grab()
        shots["bar"] = self.ctl.bar.grab()
        out = os.environ.get("SHOTS_DIR")
        seen = set()
        for name, pix in shots.items():
            img = pix.toImage()
            colours = {img.pixel(x, y) for x in range(0, img.width(), 2) for y in range(0, img.height(), 2)}
            self.assertGreater(len(colours), 3, name)  # not blank
            seen.add(bytes(img.constBits()))
            if out:
                pix.save(os.path.join(out, name + ".png"))
        self.assertEqual(len(seen), 5)


@unittest.skipUnless(ON_WINDOWS, "needs Windows")
class TestSingleInstance(unittest.TestCase):
    def test_second_launch_is_refused(self):
        from tracker_win import acquire_single_instance
        self.assertTrue(acquire_single_instance())
        self.assertFalse(acquire_single_instance())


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
