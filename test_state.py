import math
import os
import unittest

from state import ExpState

REQ = 324_250


def pct_of(exp, req=REQ):
    return math.floor(exp * 10000 / req) / 100  # HUD truncates to 2 decimals


class TestExpState(unittest.TestCase):
    def feed(self, s, t, exp, req=REQ):
        return s.update(t, exp, pct_of(exp, req))

    def test_normal_gains_and_rates(self):
        s = ExpState()
        exp = 57_630
        for i in range(0, 61):  # 2 min at 2s, +50 EXP every 2s
            self.feed(s, i * 2, exp)
            exp += 50
        self.assertEqual(s.total, 60 * 50)
        stats = dict((lab, (g, pm)) for lab, g, pm in s.window_stats(120))
        self.assertEqual(stats["1m"][0], 1500)
        self.assertAlmostEqual(stats["1m"][1], 1500.0)
        self.assertAlmostEqual(stats["5m"][1], 1500.0)  # session shorter than window -> elapsed
        self.assertIsNotNone(s.req)
        self.assertLess(abs(s.req - REQ) / REQ, 0.001)
        ttl = s.time_to_level(120)
        self.assertAlmostEqual(ttl, (REQ - (exp - 50)) / 1500 * 60, delta=60)

    def test_misread_rejected_then_ignored(self):
        s = ExpState()
        exp = 58_130
        for i in range(10):
            self.feed(s, i * 2, exp)
            exp += 50
        before = s.total
        # OCR flips 58,630 -> 98,630 with the real percent: inconsistent
        st = s.update(20, 98_630, pct_of(58_630))
        self.assertEqual(st.kind, "rejected")
        st = self.feed(s, 22, 58_680)
        self.assertEqual(st.kind, "ok")
        self.assertEqual(s.total, before + (58_680 - (exp - 50)))

    def test_levelup(self):
        s = ExpState()
        exp = REQ - 500
        for i in range(10):
            self.feed(s, i * 2, exp)
            exp += 40
        last = exp - 40
        # level up: needs REQ - last, overflow 120 into next level (req 360,000)
        st = s.update(20, 120, pct_of(120, 360_000))
        self.assertEqual(st.kind, "levelup")
        self.assertAlmostEqual(st.gained, (REQ - last) + 120, delta=REQ * 0.001)
        st = s.update(22, 170, pct_of(170, 360_000))
        self.assertEqual(st.kind, "ok")
        self.assertEqual(st.gained, 50)

    def test_death_loss(self):
        s = ExpState()
        exp = 100_000
        for i in range(10):
            self.feed(s, i * 2, exp)
            exp += 100
        st = self.feed(s, 20, exp - 100 - int(REQ * 0.10))
        self.assertEqual(st.kind, "loss")
        self.assertLess(s.total, 0 + 900)

    def test_big_legit_jump_resyncs(self):
        s = ExpState()
        self.feed(s, 0, 50_000)
        self.feed(s, 2, 50_050)
        # quest turn-in: +60,000 at once (beyond cap) -> rejected, then confirmed
        self.assertEqual(self.feed(s, 4, 110_050).kind, "rejected")
        st = self.feed(s, 6, 110_100)
        self.assertIn(st.kind, ("resync", "ok"))
        self.assertEqual(s.total, 110_100 - 50_000)

    def test_idle_excluded_from_session_rate(self):
        s = ExpState()
        exp = 10_000
        t = 0
        for _ in range(31):  # 60s farming, +100 per 2s
            self.feed(s, t, exp)
            exp += 100
            t += 2
        exp -= 100
        for _ in range(150):  # 300s idle in town
            t += 2
            self.feed(s, t, exp)
        stats = dict((lab, pm) for lab, g, pm in s.window_stats(t))
        # session rate ~ 3000/min (only active ~ 60s + 60s grace counted)
        self.assertGreater(stats["Session"], 1400)
        self.assertTrue(s.idle)

    def test_low_pct_does_not_lock_garbage(self):
        s = ExpState()
        self.feed(s, 0, 100)  # 0.03%
        self.assertIsNone(s.req)
        self.assertIsNone(s.time_to_level(0))

    def test_graph(self):
        s = ExpState()
        exp = 1000
        for i in range(0, 91):  # 3 min, +30 per 2s = 900/min
            self.feed(s, i * 2, exp)
            exp += 30
        g = s.graph(180)
        self.assertTrue(all(abs(v - 900) < 1 for v in g[1:]), g)

    def test_summary(self):
        s = ExpState()
        exp = 50_000
        for i in range(181):  # 6 min, +100 per 2s = 3000/min
            self.feed(s, i * 2, exp)
            exp += 100
        sm = s.summary(360)
        self.assertEqual(sm["exp_gained"], 18_000)
        self.assertAlmostEqual(sm["exp_per_min"], 3000, delta=1)
        self.assertAlmostEqual(sm["best_5min_exp_per_min"], 3000, delta=1)
        self.assertEqual(sm["start_exp"], 50_000)
        self.assertEqual(sm["end_exp"], 68_000)


class TestEndSession(unittest.TestCase):
    def test_end_saves_and_stops_counting(self):
        import json, tempfile
        import session
        with tempfile.TemporaryDirectory() as d:
            session.SESSIONS_DIR = d
            tr = session.Tracker(2)
            tr.spot = "Evil Eye IV"
            tr.start_session()
            for i, e in enumerate(range(10_000, 11_000, 100)):
                tr.record(i * 2, e, pct_of(e))
            s = tr.end_session()
            self.assertFalse(tr.active)
            self.assertEqual(s["exp_gained"], 900)
            self.assertEqual(s["spot"], "Evil Eye IV")
            with open(os.path.join(d, os.path.splitext(s["log"])[0] + ".json")) as f:
                self.assertEqual(json.load(f)["exp_gained"], 900)
            with open(os.path.join(d, "summary.csv")) as f:
                self.assertEqual(len(f.read().strip().splitlines()), 2)
            self.assertIs(tr.end_session(), s)  # ending twice doesn't save twice
            tr.start_session()
            self.assertTrue(tr.active)
            self.assertEqual(tr.state.total, 0)
            tr.end_session()  # closes the log: Windows can't delete open files

    def test_no_session_until_started(self):
        import tempfile
        from unittest import mock
        import session, ocr
        reads = iter([(10_000, pct_of(10_000)), (10_100, pct_of(10_100)), (10_200, pct_of(10_200)),
                      (10_300, pct_of(10_300))])

        def fake_read(img, learn=True):
            e, p = next(reads)
            return ocr.ReadResult(e, p, f"{e}[{p}%]")

        class FakeImg:
            n = 0
            def tobytes(self):  # differ each call so the "unchanged HUD" skip doesn't kick in
                FakeImg.n += 1
                return bytes([FakeImg.n])

        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(session.capture, "find_window", return_value=(1, {}, True, 123)), \
                mock.patch.object(session.capture, "capture_hud", return_value=FakeImg()), \
                mock.patch.object(session.ocr, "read", side_effect=fake_read):
            session.SESSIONS_DIR = d
            tr = session.Tracker(2)
            self.assertFalse(tr.running)
            tr.tick()
            tr.tick()
            self.assertEqual(tr.preview, (10_100, pct_of(10_100)))  # overlay still shows live EXP
            self.assertIsNone(tr.state.exp)                        # ...but nothing is counted
            self.assertEqual(os.listdir(d), [])                    # ...or logged
            tr.end_if_active()                                     # quitting saves nothing
            self.assertEqual(os.listdir(d), [])
            tr.start_session()
            tr.tick()
            tr.tick()
            self.assertEqual(tr.state.total, 100)  # counting starts from the first read after Start
            self.assertEqual(len([f for f in os.listdir(d) if f.endswith(".csv")]), 1)
            tr.end_session()

    def test_session_timer(self):
        import tempfile, time
        from unittest import mock
        import session
        with tempfile.TemporaryDirectory() as d:
            session.SESSIONS_DIR = d
            tr = session.Tracker(2)
            self.assertIsNone(tr.elapsed())                      # no timer before Start
            with mock.patch.object(session.time, "time", return_value=1000.0):
                tr.start_session()
            self.assertIsNone(tr.elapsed())                      # nor before the first EXP
            tr.record(1000, 10_000, pct_of(10_000))
            tr.record(1002, 10_100, pct_of(10_100))              # clock starts one reading back
            with mock.patch.object(session.time, "time", return_value=1754.0):
                self.assertEqual(tr.elapsed(), 754.0)             # counting up
                tr.end_session()
            with mock.patch.object(session.time, "time", return_value=9999.0):
                self.assertEqual(tr.elapsed(), 754.0)             # frozen after End
            self.assertEqual(session.fmt_clock(754), "12:34")
            self.assertEqual(session.fmt_clock(3723), "1:02:03")

    def test_korean_spot_label_is_saved(self):
        import tempfile
        from unittest import mock
        import session
        opened = []
        real = open

        def spy(path, *a, **k):
            opened.append((os.path.basename(str(path)), k.get("encoding")))
            return real(path, *a, **k)

        with tempfile.TemporaryDirectory() as d, mock.patch("builtins.open", spy):
            session.SESSIONS_DIR = d
            tr = session.Tracker(2)
            tr.spot = "개미굴"
            tr.start_session()
            tr.record(0, 10_000, pct_of(10_000))
            tr.record(2, 10_100, pct_of(10_100))
            tr.end_session()
            with real(os.path.join(d, "summary.csv"), encoding="utf-8") as f:
                self.assertIn("개미굴", f.read())
        # Windows' default encoding can't write Korean, so every CSV must ask for UTF-8
        self.assertEqual({e for n, e in opened if n.endswith(".csv")}, {"utf-8"})

    def test_anchor_pos(self):
        from session import anchor_pos
        self.assertEqual(anchor_pos("Top right", 0, 0, 1000, 800), (720, 76))
        self.assertEqual(anchor_pos("Top right", -1920, 0, 1000, 800, titlebar=0), (-1200, 48))
        self.assertEqual(anchor_pos("Top right", 0, 0, 1000, 800, titlebar=0, scale=2.0), (440, 96))
        self.assertEqual(anchor_pos("nonsense", 0, 0, 1000, 800), (720, 76))
        # the other Mac positions, as they were before the move
        self.assertEqual(anchor_pos("Top left (under minimap)", 10, 20, 1000, 800), (18, 333))
        self.assertEqual(anchor_pos("Top center", 10, 20, 1000, 800), (376, 56))
        self.assertEqual(anchor_pos("Bottom right", 10, 20, 1000, 800), (730, 432))

    def test_damaged_settings(self):
        import session, tempfile
        from unittest import mock
        for body in (b"{oops", b"\xff\xfe\x00", b"[]"):
            with tempfile.TemporaryDirectory() as d:
                p = os.path.join(d, "settings.json")
                with open(p, "wb") as f:
                    f.write(body)
                with mock.patch.object(session, "SETTINGS_PATH", p):
                    self.assertEqual(session.load_settings(), {}, body)

    def test_data_dir(self):
        import session, tempfile
        from unittest import mock
        here = os.path.dirname(os.path.abspath(session.__file__))
        with mock.patch.object(session.sys, "platform", "darwin"):
            self.assertEqual(session.data_dir(), here)
        with tempfile.TemporaryDirectory() as d, mock.patch.object(session.sys, "platform", "win32"), \
                mock.patch.dict(os.environ, {"LOCALAPPDATA": d}):
            self.assertEqual(session.data_dir(), os.path.join(d, "EXP Tracker"))
            self.assertTrue(os.path.isdir(os.path.join(d, "EXP Tracker")))
        with tempfile.TemporaryDirectory() as d, mock.patch.object(session.sys, "platform", "darwin"), \
                mock.patch.object(session.sys, "frozen", True, create=True), \
                mock.patch.dict(os.environ, {"HOME": d, "USERPROFILE": d}):
            want = os.path.join(d, "Library", "Application Support", "EXP Tracker")
            self.assertEqual(os.path.normpath(session.data_dir()), want)
            self.assertTrue(os.path.isdir(want))

    def test_learned_digits_are_kept_outside_the_app(self):
        import json, ocr, tempfile
        from unittest import mock
        with tempfile.TemporaryDirectory() as d:
            shipped, learned = os.path.join(d, "shipped.json"), os.path.join(d, "learned.json")
            with open(shipped, "w") as f:
                json.dump({"#": "1"}, f)
            with mock.patch.object(ocr, "TEMPLATES_PATH", shipped), mock.patch.object(ocr, "LEARNED_PATH", learned):
                self.assertEqual(ocr._load_templates(), {"#": "1"})
                with mock.patch.object(ocr, "TEMPLATES", {"#": "2", "##": "3"}):
                    ocr._save_templates()
                self.assertEqual(ocr._load_templates(), {"#": "1", "##": "3"})
            with open(shipped) as f:
                self.assertEqual(json.load(f), {"#": "1"})


class TestOCR(unittest.TestCase):
    SCRATCH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "hud_60480_18.65.png")

    def _sample(self):
        from PIL import Image
        return Image.open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                       "fixtures", "hud_60480_18.65.png")).convert("RGB")

    def test_read_sample_at_other_scales(self):
        from PIL import Image
        import ocr
        im = self._sample()
        one = im.resize((im.width // 2, im.height // 2), Image.NEAREST)
        for k in (1, 2, 3, 4):
            r = ocr.read(one.resize((one.width * k, one.height * k), Image.NEAREST), learn=False)
            self.assertEqual((r.exp, r.pct, r.unknown), (60480, 18.65, 0), k)

    def test_unknown_glyph_without_vision(self):
        from unittest import mock
        import ocr
        with mock.patch.object(ocr, "HAS_VISION", False), mock.patch.dict(ocr.TEMPLATES, clear=True):
            r = ocr.read(self._sample())
            self.assertFalse(r.ok)
            self.assertIn("unrecognised", r.error)
            self.assertEqual(ocr.TEMPLATES, {})
            self.assertIsNone(ocr.read_map_name(self._sample()))

    def test_clean_map_name(self):
        import ocr
        cases = {
            "The Burnt Land IIl": "The Burnt Land III",   # real Vision misread
            "The Cave of Evil Eye lV": "The Cave of Evil Eye IV",
            "Ant Tunnel |": "Ant Tunnel I",
            "Sleepywood Dungeon 1": "Sleepywood Dungeon 1",  # plain digits stay digits
            "Ellinia": "Ellinia",
            "  Henesys  Hunting Ground ": "Henesys Hunting Ground",
        }
        for raw, want in cases.items():
            self.assertEqual(ocr.clean_map_name(raw), want, raw)

    @unittest.skipUnless(os.path.exists(SCRATCH), "no sample HUD capture")
    def test_read_sample(self):
        from PIL import Image
        import ocr
        r = ocr.read(Image.open(self.SCRATCH), learn=False)
        self.assertEqual((r.exp, r.pct), (60480, 18.65))


if __name__ == "__main__":
    unittest.main()
