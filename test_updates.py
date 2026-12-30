import csv
import json
import os
import tempfile
import threading
import time
import unittest
from unittest import mock

import updates
from state import ExpState


def release(tag="v1.0.2", **over):
    r = {"tag_name": tag, "draft": False, "prerelease": False,
         "html_url": f"https://github.com/nhoon2002/maple-exp-tracker/releases/tag/{tag}",
         "body": "Intro\n\n## What's new\n\n- **Faster** reads\n- Fixes\n\n## Install\n\n1. Download",
         "assets": [{"name": "EXP-Tracker-Mac.zip"}]}
    r.update(over)
    return r


class TestUpdates(unittest.TestCase):
    def test_versions_compare_as_numbers(self):
        self.assertGreater(updates.parse_version("v1.0.10"), updates.parse_version("1.0.9"))
        self.assertEqual(updates.parse_version("v1.1"), updates.parse_version("1.1.0"))
        for bad in ("", None, "windows-1.0", "v1.0.2-beta"):
            self.assertIsNone(updates.parse_version(bad), bad)

    def test_newer_release_is_offered(self):
        u = updates.find_update(release(), "1.0.1")
        self.assertEqual(u.version, "1.0.2")
        self.assertEqual(u.notes, "• Faster reads\n• Fixes")  # only What's new, as plain text

    def test_nothing_to_offer(self):
        self.assertIsNone(updates.find_update(release("v1.0.1"), "1.0.1"))
        self.assertIsNone(updates.find_update(release("v1.0.0"), "1.0.1"))
        self.assertIsNone(updates.find_update(release(assets=[]), "1.0.1"))  # not a Mac release
        self.assertIsNone(updates.find_update(release(prerelease=True), "1.0.1"))
        self.assertIsNone(updates.find_update(release(html_url="https://example.com/x"), "1.0.1"))

    def test_no_whats_new_section(self):
        self.assertEqual(updates.find_update(release(body=None), "1.0.1").notes, "")

    def test_check_reports_failure_instead_of_raising(self):
        def offline():
            raise OSError("offline")
        self.assertEqual(updates.check("1.0.1", fetch=offline), (False, None))
        self.assertEqual(updates.check("1.0.1", fetch=lambda: b"<html>"), (False, None))
        self.assertEqual(updates.check("1.0.1", fetch=lambda: b"[]"), (False, None))
        ok, u = updates.check("1.0.1", fetch=lambda: json.dumps(release()).encode())
        self.assertTrue(ok)
        self.assertEqual(u.version, "1.0.2")

    def test_needs_moving_to_applications(self):
        home = "/Users/x"
        for path, want in (("/Applications/EXP Tracker.app", False),
                           ("/Users/x/Applications/EXP Tracker.app", False),
                           ("/Users/x/Downloads/EXP Tracker.app", True),
                           ("/private/var/folders/a/T/AppTranslocation/1/d/EXP Tracker.app", True)):
            self.assertEqual(updates.outside_applications(path, home), want, path)


class TestPercent(unittest.TestCase):
    def rows(self, s, now):
        return {lab: (g, pm) for lab, g, pm in s.window_stats(now, percent=True)}

    def test_percent_rate(self):
        s = ExpState()
        for i in range(61):  # req 100,000: +50 EXP = +0.05% every 2s
            s.update(i * 2, 20_000 + i * 50, round(20 + i * 0.05, 2))
        gained, per_min = self.rows(s, 120)["1m"]
        self.assertAlmostEqual(gained, 1.5)
        self.assertAlmostEqual(per_min, 1.5)
        self.assertAlmostEqual(self.rows(s, 120)["Session"][0], 3.0)
        self.assertAlmostEqual(s.graph(120, percent=True)[-1], 1.5)
        self.assertEqual({l: g for l, g, _ in s.window_stats(120)}["1m"], 1500)  # EXP view unchanged

    def test_percent_across_level_up_and_death(self):
        s = ExpState()
        for i in range(5):
            s.update(i * 2, 98_000 + i * 100, round(98 + i * 0.1, 2))
        self.assertEqual(s.update(10, 1_200, 1.0).kind, "levelup")  # 98.40 -> 1.00 of the next level
        self.assertAlmostEqual(s.pct_total, 0.4 + 1.6 + 1.0)
        self.assertEqual(s.update(12, 600, 0.5).kind, "loss")
        self.assertAlmostEqual(s.pct_total, 2.5)

    def test_misread_does_not_change_percent(self):
        s = ExpState()
        for i in range(5):
            s.update(i * 2, 50_000 + i * 100, round(50 + i * 0.1, 2))
        self.assertEqual(s.update(10, 90_400, 50.4).kind, "rejected")
        self.assertAlmostEqual(s.pct_total, 0.4)

    def test_format(self):
        import session
        self.assertEqual(session.fmt_pct(60.03), "60.03%")
        self.assertEqual(session.fmt_pct(1234.5), "1234.5%")
        self.assertEqual(session.fmt_pct(-0.001), "0.00%")

    def test_summary_csv_from_1_0_0_stays_aligned(self):
        import session
        old = ["spot", "exp_gained", "log"]
        with tempfile.TemporaryDirectory() as d, mock.patch.object(session, "SESSIONS_DIR", d):
            index = os.path.join(d, "summary.csv")
            with open(index, "w", newline="", encoding="utf-8") as f:
                csv.writer(f).writerows([old, ["Ant Tunnel", 5, "a.csv"]])
            tr = session.Tracker(2)
            tr.spot = "Henesys"
            tr.start_session()
            tr.state.update(0, 50_000, 50.0)
            tr.state.update(2, 50_100, 50.1)
            s = tr.end_session()
            self.assertAlmostEqual(s["pct_gained"], 0.1)
            with open(index, newline="", encoding="utf-8") as f:
                rows = list(csv.reader(f))
            self.assertEqual(rows[0], old)
            self.assertEqual(rows[2][:2], ["Henesys", "100"])
            self.assertEqual(len(rows[2]), 3)

class TestMapNameDoesNotHoldUpReadings(unittest.TestCase):
    def setUp(self):
        import ocr
        import session
        self.session = session
        self.release_name = threading.Event()
        self.addCleanup(self.release_name.set)
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)

        def slow_name(img):
            self.release_name.wait(5)
            return "Ant Tunnel IV"

        for target, name, kw in ((session, "SESSIONS_DIR", {"new": d.name}),
                                 (session.capture, "find_window", {"return_value": (1, {}, True, 9)}),
                                 (session.capture, "capture_map_title", {"return_value": object(), "create": True}),
                                 (session.capture, "capture_hud", {"return_value": mock.Mock(tobytes=lambda: b"x")}),
                                 (ocr, "read_map_name", {"side_effect": slow_name}),
                                 (ocr, "read", {"return_value": ocr.ReadResult(203550, 57.03, "")})):
            p = mock.patch.object(target, name, **kw)
            p.start()
            self.addCleanup(p.stop)
        self.tr = session.Tracker(2)
        self.tr.spot = "Old map"
        self.addCleanup(self.tr.end_session)

    def tick(self):
        t = threading.Thread(target=self.tr.tick, daemon=True)
        t.start()
        t.join(1)

    def test_first_reading_comes_before_a_slow_map_name(self):
        self.tr.start_session()
        self.tick()
        self.assertEqual(self.tr.state.exp, 203550)
        self.release_name.set()
        for _ in range(100):
            if self.tr.spot == "Ant Tunnel IV":
                break
            time.sleep(0.02)
        self.assertEqual(self.tr.spot, "Ant Tunnel IV")

    def test_late_name_is_not_put_on_another_session(self):
        self.tr.start_session()
        started = self.tr.started_at
        self.tr.end_session()
        self.release_name.set()
        self.tr.wid = 1
        self.tr.detect_spot(started)
        self.assertEqual(self.tr.spot, "Old map")


if __name__ == "__main__":
    unittest.main()
