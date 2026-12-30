"""The tracking session, shared by the Mac and Windows overlays: the background read loop,
saving sessions, settings, number formatting and where the overlay sits on the game window."""
import csv
import json
import os
import sys
import threading
import time
from datetime import datetime

import capture
import ocr
from i18n import T
from paths import data_dir
from state import ExpState, Status

DATA_DIR = data_dir()
SETTINGS_PATH = os.path.join(DATA_DIR, "settings.json")
SESSIONS_DIR = os.path.join(DATA_DIR, "sessions")
CAPTURE_FAILED = ("capture failed (Screen Recording permission?)" if sys.platform == "darwin"
                  else "can't see the game's EXP bar")

PANEL_W, PANEL_H = 268, 238
BAR_H, BAR_GAP = 32, 3  # clickable button bar under the (click-through) stats panel
BAR_MIN_OPACITY = 85  # the button bar never fades below this, so it stays readable on light maps
OPACITIES = (100, 80, 60, 40, 25)  # overlay opacity choices (%)
TITLEBAR = 28  # macOS title bar height (points) included in the window bounds
ANCHOR_NAMES = ("Top right", "Top left (under minimap)", "Top center", "Bottom right")


def anchor_pos(name, gx, gy, gw, gh, titlebar=TITLEBAR, scale=1.0):
    """Top-left corner of the stats panel for a game window at (gx, gy) sized (gw, gh).
    scale is the display scale when the window is measured in physical pixels."""
    w, h, bar = PANEL_W * scale, PANEL_H * scale, titlebar * scale
    if name == "Top left (under minimap)":
        return gx + 8 * scale, gy + bar + 285 * scale
    if name == "Top center":
        return gx + (gw - w) / 2, gy + bar + 8 * scale
    if name == "Bottom right":
        return gx + gw - w - 12 * scale, gy + gh - h - 150 * scale
    return gx + gw - w - 12 * scale, gy + bar + 48 * scale


# ---------------------------------------------------------------- helpers
def fmt_int(n):
    return f"{int(round(n)):,}"


def fmt_short(n):
    n = float(n)
    a = abs(n)
    if a >= 1e9:
        return f"{n / 1e9:.2f}B"
    if a >= 1e6:
        return f"{n / 1e6:.2f}M"
    if a >= 1e4:
        return f"{n / 1e3:.1f}k"
    return f"{n:,.0f}"


def fmt_pct(n):
    """Percent of a level. Same 2 decimals as the game, until it gets too wide for the table."""
    n = round(float(n), 2) + 0.0  # + 0.0 turns -0.0 into 0.0
    return f"{n:.1f}%" if abs(n) >= 1000 else f"{n:.2f}%"


def fmt_clock(sec):
    """Stopwatch style: 4:07, 12:34, 1:02:03."""
    sec = int(sec)
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def fmt_dur(sec):
    if sec is None:
        return "—"
    sec = int(sec)
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    if h >= 100:
        return T("{h}h+", h=h)
    if h:
        return T("{h}h {m}m", h=h, m=f"{m:02d}")
    if m:
        return T("{m}m {s}s", m=m, s=f"{s:02d}")
    return T("{s}s", s=s)


def load_settings():
    try:
        with open(SETTINGS_PATH) as f:
            s = json.load(f)
    except (OSError, ValueError):  # missing or damaged: start from defaults
        return {}
    return s if isinstance(s, dict) else {}


def save_settings(s):
    with open(SETTINGS_PATH, "w") as f:
        json.dump(s, f, indent=1)


# ---------------------------------------------------------------- worker
class Tracker:
    """Background capture + OCR loop feeding an ExpState."""

    def __init__(self, interval):
        self.interval = interval
        self.state = ExpState()
        self.lock = threading.Lock()
        self.status = "starting"     # ok | rejected | nowindow | noread | starting
        self.status_detail = ""
        self.last_read = None
        self.wid = None
        self.pid = None
        self.spot = ""
        self._last_bytes = None
        self._csv = None
        self._csv_writer = None
        self._stop = threading.Event()
        # Sessions only start when the user presses "Start session" and then gains EXP. Until then
        # (and after "End session") the HUD is still read so the overlay can show current EXP, but
        # nothing is counted or logged.
        self.running = False         # Start session was pressed
        self.waiting = False         # ...but no EXP has been gained yet
        self.started_at = None       # when the first EXP was gained (session timer)
        self._detect_map = False     # read the map name from the minimap on the next tick
        self.spot_by_hand = False    # the label was typed during this session: don't replace it
        self.name_request = 0        # only the newest map name lookup may set the label
        self.on_spot_change = None   # callback(name) when the spot label is auto-detected
        self.ended_at = None         # when the last session ended (overlay shows its frozen stats)
        self.preview = None          # (exp, pct) latest reading while not running
        self.last_summary = None
        self.csv_path = None

    def _new_csv(self):
        os.makedirs(SESSIONS_DIR, exist_ok=True)
        if self._csv:
            self._csv.close()
        path = os.path.join(SESSIONS_DIR, datetime.now().strftime("%Y%m%d-%H%M%S") + ".csv")
        self.csv_path = path
        self._csv = open(path, "w", newline="", encoding="utf-8")
        self._csv_writer = csv.writer(self._csv)
        self._csv_writer.writerow(["time", "exp", "pct", "kind", "gained", "session_total", "spot"])
        self._csv.flush()

    def start_session(self):
        """Get ready for a fresh session: counting and logging begin with the first EXP gain."""
        with self.lock:
            self.state.reset()
            self._last_bytes = None  # take the first reading right away
            self._close_csv()
            self.csv_path = None
            self.started_at = self.ended_at = None
            self.last_summary = None
            self.spot_by_hand = False
            self._detect_map = True  # label the session with the current map
            self.running = self.waiting = True

    def reset(self):
        """Discard the running session (nothing saved) and keep counting from zero.
        When no session is running, this just clears the frozen stats from the last one."""
        if self.running:
            self.start_session()
        else:
            with self.lock:
                self.state.reset()
                self.started_at = self.ended_at = None

    @property
    def active(self):
        return self.running

    def end_session(self):
        """Stop counting, freeze the stats and save a summary. Returns the summary dict or None."""
        with self.lock:
            if not self.running:
                return self.last_summary
            self.running = False
            if self.waiting:  # never gained any EXP: nothing worth saving
                self.waiting = False
                self.state.reset()
                self.last_summary = None
                return None
            self.ended_at = time.time()
            st = self.state
            summary = st.summary(self.ended_at)
        summary = {
            "spot": self.spot,
            "start": datetime.fromtimestamp(summary["start"]).isoformat(timespec="seconds"),
            "end": datetime.fromtimestamp(summary["end"]).isoformat(timespec="seconds"),
            **{k: v for k, v in summary.items() if k not in ("start", "end")},
            "log": os.path.basename(self.csv_path),
        }
        base = os.path.splitext(self.csv_path)[0]
        with open(base + ".json", "w") as f:
            json.dump(summary, f, indent=1)
        index = os.path.join(SESSIONS_DIR, "summary.csv")
        columns = None
        if os.path.exists(index):  # keep the columns it was started with, so rows stay aligned
            with open(index, newline="", encoding="utf-8") as f:
                columns = next(csv.reader(f), None)
        with open(index, "a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=columns or list(summary.keys()), extrasaction="ignore")
            if not columns:
                w.writeheader()
            w.writerow(summary)
        self._close_csv()
        self.last_summary = summary
        return summary

    def _close_csv(self):
        if self._csv:
            self._csv.close()
        self._csv = self._csv_writer = None

    def detect_spot(self, request):
        """Set the spot label from the minimap title, unless a newer request was made meanwhile.
        Keeps the old label if it can't be read. Runs in its own thread: the first text recognition
        after installing can take a minute, and EXP readings mustn't wait for it."""
        if not self.wid:
            return None
        img = capture.capture_map_title(self.wid)
        name = ocr.read_map_name(img) if img is not None else None
        if name and self.running and self.name_request == request and not self.spot_by_hand:
            self.spot = name
            if self.on_spot_change:
                self.on_spot_change(name)
        return name

    def set_spot(self, name):
        """Label typed by the user. It wins over the map name until the next Start session."""
        self.spot = name
        self.spot_by_hand = True

    def _look_up_map(self):
        self.name_request += 1
        threading.Thread(target=self.detect_spot, args=(self.name_request,), daemon=True).start()

    def record(self, now, exp, pct):
        """Count one reading of the running session, and log it. Returns its Status."""
        with self.lock:
            if not self.running:  # ended while this was being read
                return Status("ok")
            before = (self.state.exp, self.state.pct)
            st = self.state.update(now, exp, pct)
            if self.waiting:
                if st.kind in ("loss", "resync"):  # died, or the first reading was wrong: start from here
                    self.state.reset()
                    self.state.update(now, exp, pct)
                if st.kind not in ("ok", "levelup") or st.gained <= 0:
                    return st
                # The first EXP. It was earned since the previous look at the screen.
                self.waiting = False
                self.started_at = now - self.interval
                self.state.begin_at(self.started_at)
                self._new_csv()
                self._log(self.started_at, *before, "baseline", 0, 0)
                if self.wid:
                    self._look_up_map()  # they may have pressed Start session on another map
            self._log(now, exp, pct, st.kind, st.gained, self.state.total)
        return st

    def _log(self, t, exp, pct, kind, gained, total):
        self._csv_writer.writerow([datetime.fromtimestamp(t).isoformat(timespec="seconds"), exp, pct,
                                   kind, gained, total, self.spot])
        self._csv.flush()

    def elapsed(self):
        """Seconds since the first EXP gain (frozen at End session), or None if there's been none."""
        if self.started_at is None:
            return None
        return (time.time() if self.running else (self.ended_at or time.time())) - self.started_at

    def end_if_active(self):
        if self.active and self.state.total != 0:
            self.end_session()

    def start(self):
        threading.Thread(target=self._loop, daemon=True).start()

    def stop(self):
        self._stop.set()

    def _loop(self):
        while not self._stop.is_set():
            t0 = time.time()
            try:
                self.tick()
            except Exception as e:  # keep the loop alive no matter what
                self.status, self.status_detail = "noread", f"error: {e}"
            self._stop.wait(max(0.2, self.interval - (time.time() - t0)))

    def tick(self):
        found = capture.find_window()
        if not found:
            self.wid = self.pid = None
            self.status, self.status_detail = "nowindow", "MapleStory window not found"
            return
        self.wid, _, onscreen, self.pid = found
        if self._detect_map:
            self._detect_map = False
            self._look_up_map()
        hud = capture.capture_hud(self.wid)
        if hud is None:
            self.status, self.status_detail = "nowindow", CAPTURE_FAILED
            return
        raw = hud.tobytes()
        if raw == self._last_bytes:
            return  # nothing changed on the HUD
        self._last_bytes = raw
        r = ocr.read(hud)
        self.last_read = r
        if not r.ok:
            self.status, self.status_detail = "noread", r.error or "unreadable"
            return
        now = time.time()
        with self.lock:
            if not self.running:
                # No session: just show the current EXP, don't count or log anything.
                self.preview = (r.exp, r.pct)
                self.status, self.status_detail = "ok", r.text
                return
        st = self.record(now, r.exp, r.pct)
        if st.kind == "rejected":
            self.status, self.status_detail = "rejected", f"ignored {r.text}: {st.reason}"
            self._last_bytes = None  # re-read next tick even if unchanged
        else:
            self.status, self.status_detail = "ok", r.text
