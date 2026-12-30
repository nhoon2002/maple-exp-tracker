import ast
import os
import re
import string
import unittest

import i18n
from i18n import T

HERE = os.path.dirname(os.path.abspath(__file__))


def used_texts():
    """Every literal passed to T(), including both sides of `a if x else b`."""
    found = set()

    def literals(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            found.add(node.value)
        elif isinstance(node, ast.IfExp):
            literals(node.body)
            literals(node.orelse)

    for name in ("tracker.py", "tracker_win.py", "session.py"):
        with open(os.path.join(HERE, name), encoding="utf-8") as f:
            for node in ast.walk(ast.parse(f.read())):
                if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "T" and node.args:
                    literals(node.args[0])
    return found


def fields(s):
    return sorted(f for _, f, _, _ in string.Formatter().parse(s) if f)


class TestI18n(unittest.TestCase):
    def setUp(self):
        self.addCleanup(i18n.use, "en")

    def test_every_text_is_translated(self):
        used = used_texts()
        self.assertGreater(len(used), 40)
        self.assertEqual(sorted(used - set(i18n.KO)), [])

    def test_translations_keep_their_placeholders(self):
        for en, ko in i18n.KO.items():
            self.assertEqual(fields(en), fields(ko), en)

    def test_shared_labels_and_messages_are_translated(self):
        import session
        from state import WINDOWS
        shown = [*session.ANCHOR_NAMES, *(w for w, _ in WINDOWS), "Session", session.CAPTURE_FAILED,
                 "MapleStory window not found"]
        with open(os.path.join(HERE, "ocr.py"), encoding="utf-8") as f:
            shown += re.findall(r'ValueError\("([^"]+)"\)', f.read())
        self.assertEqual([s for s in shown if s not in i18n.KO], [])

    def test_system_language(self):
        for preferred, want in ((["ko-KR", "en-US"], "ko"), (["en-US", "ko-US"], "en"), (["ko"], "ko"),
                                (["ja-JP", "ko-KR", "en-US"], "ko"), (["fr-FR"], "en"), ([], "en"),
                                (["kok-IN"], "en")):
            self.assertEqual(i18n.pick(preferred), want, preferred)

    def test_setting_wins_over_system(self):
        i18n.use("ko", system=["en-US"])
        self.assertEqual(T("Start session"), "측정 시작")
        i18n.use("en", system=["ko-KR"])
        self.assertEqual(T("Start session"), "Start session")
        for auto in (None, "auto", "klingon", 5):  # not set, or a damaged settings file
            i18n.use(auto, system=["ko-KR"])
            self.assertEqual(i18n.language, "ko", auto)

    def test_unknown_text_and_values(self):
        i18n.use("ko")
        self.assertEqual(T("error: something odd {x}"), "error: something odd {x}")
        self.assertEqual(T("Update available: {version}", version="1.0.2"), "업데이트 있음: 1.0.2")

    def test_durations(self):
        import session
        i18n.use("ko")
        self.assertEqual([session.fmt_dur(s) for s in (None, 12, 303, 4800, 400_000)],
                         ["—", "12초", "5분 03초", "1시간 20분", "111시간+"])
        i18n.use("en")
        self.assertEqual([session.fmt_dur(s) for s in (12, 303, 4800, 400_000)], ["12s", "5m 03s", "1h 20m", "111h+"])

    def test_release_notes_in_korean(self):
        import updates
        r = {"tag_name": "v1.0.2", "html_url": updates.REPO_URL + "releases/tag/v1.0.2",
             "assets": [{"name": updates.MAC_ASSET}],
             "body": "## What's new\n\n- Faster\n\n## 새로운 기능\n\n- 더 빨라졌어요\n\n## Install\n\nx"}
        u = updates.find_update(r, "1.0.1")
        self.assertEqual((u.notes, u.notes_ko), ("• Faster", "• 더 빨라졌어요"))
        r["body"] = "## What's new\n\n- Faster"
        self.assertEqual(updates.find_update(r, "1.0.1").notes_ko, "• Faster")  # better than nothing


if __name__ == "__main__":
    unittest.main()
