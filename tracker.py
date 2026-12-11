"""MapleStory EXP tracker: reads the HUD EXP and draws an overlay docked on the game window.

Usage:
  ./run.sh                 # start the overlay (menu-bar icon "EXP" has the controls)
  ./run.sh --calibrate     # capture once, save debug crops, print what was read
  ./run.sh --interval 1.5  # seconds between reads (default 2)
"""
import argparse
import atexit
import csv
import json
import os
import signal
import sys
import threading
import time
from datetime import datetime

import objc
import Quartz
from AppKit import (
    NSAlert,
    NSAppearance,
    NSButton,
    NSBezelStyleRounded,
    NSApp,
    NSApplication,
    NSApplicationActivationPolicyAccessory,
    NSBackingStoreBuffered,
    NSBezierPath,
    NSColor,
    NSFont,
    NSFontAttributeName,
    NSForegroundColorAttributeName,
    NSMakeRect,
    NSMenu,
    NSMenuItem,
    NSPanel,
    NSScreen,
    NSStatusBar,
    NSTextField,
    NSVariableStatusItemLength,
    NSView,
    NSWindowCollectionBehaviorCanJoinAllSpaces,
    NSWindowCollectionBehaviorFullScreenAuxiliary,
    NSWindowCollectionBehaviorStationary,
    NSWindowStyleMaskBorderless,
    NSWindowStyleMaskNonactivatingPanel,
    NSWorkspace,
    NSFloatingWindowLevel,
)
from Foundation import NSObject, NSString, NSTimer
from PyObjCTools import AppHelper

import capture
import ocr
from state import ExpState

HERE = os.path.dirname(os.path.abspath(__file__))
SETTINGS_PATH = os.path.join(HERE, "settings.json")
SESSIONS_DIR = os.path.join(HERE, "sessions")

PANEL_W, PANEL_H = 268, 238
BAR_H, BAR_GAP = 32, 3
BAR_MIN_OPACITY = 85  # the button bar never fades below this, so it stays readable on light maps
OPACITIES = (100, 80, 60, 40, 25)  # overlay opacity choices (%)  # clickable button bar under the (click-through) stats panel
TITLEBAR = 28  # macOS title bar height (points) included in the window bounds
ANCHORS = {
    "Top right": lambda gx, gy, gw, gh: (gx + gw - PANEL_W - 12, gy + TITLEBAR + 48),
    "Top left (under minimap)": lambda gx, gy, gw, gh: (gx + 8, gy + TITLEBAR + 285),
    "Top center": lambda gx, gy, gw, gh: (gx + (gw - PANEL_W) / 2, gy + TITLEBAR + 8),
    "Bottom right": lambda gx, gy, gw, gh: (gx + gw - PANEL_W - 12, gy + gh - PANEL_H - 150),
}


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
        return f"{h}h+"
    if h:
        return f"{h}h {m:02d}m"
    if m:
        return f"{m}m {s:02d}s"
    return f"{s}s"


def load_settings():
    try:
        with open(SETTINGS_PATH) as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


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
        # Sessions only start when the user presses "Start session". Until then (and after
        # "End session") the HUD is still read so the overlay can show current EXP, but nothing
        # is counted or logged.
        self.running = False
        self.started_at = None       # when Start session was pressed (session timer)
        self._detect_map = False     # read the map name from the minimap on the next tick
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
        self._csv = open(path, "w", newline="")
        self._csv_writer = csv.writer(self._csv)
        self._csv_writer.writerow(["time", "exp", "pct", "kind", "gained", "session_total", "spot"])
        self._csv.flush()

    def start_session(self):
        """Start a fresh session: counting and logging begin now."""
        with self.lock:
            self.state.reset()
            self._last_bytes = None  # take the first reading right away
            self.started_at = time.time()
            self.ended_at = None
            self.last_summary = None
            self._detect_map = True  # label the session with the current map
            self._new_csv()
            self.running = True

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
            self.ended_at = time.time()
            st = self.state
            if st.start_t is None:  # never got a reading: nothing worth saving
                self.last_summary = None
                self._close_csv()
                return None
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
        new = not os.path.exists(index)
        with open(index, "a", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(summary.keys()))
            if new:
                w.writeheader()
            w.writerow(summary)
        self._close_csv()
        self.last_summary = summary
        return summary

    def _close_csv(self):
        if self._csv:
            self._csv.close()
        self._csv = self._csv_writer = None

    def detect_spot(self):
        """Set the spot label from the minimap title. Keeps the old label if it can't be read."""
        if not self.wid:
            return None
        img = capture.capture_map_title(self.wid)
        name = ocr.read_map_name(img) if img is not None else None
        if name:
            self.spot = name
            if self.on_spot_change:
                self.on_spot_change(name)
        return name

    def elapsed(self):
        """Seconds since Start session (frozen at End session), or None if no session."""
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
            self.detect_spot()
        hud = capture.capture_hud(self.wid)
        if hud is None:
            self.status, self.status_detail = "nowindow", "capture failed (Screen Recording permission?)"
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
            st = self.state.update(now, r.exp, r.pct)
            total = self.state.total
        if st.kind == "rejected":
            self.status, self.status_detail = "rejected", f"ignored {r.text}: {st.reason}"
            self._last_bytes = None  # re-read next tick even if unchanged
        else:
            self.status, self.status_detail = "ok", r.text
        self._csv_writer.writerow([datetime.fromtimestamp(now).isoformat(timespec="seconds"), r.exp, r.pct,
                                   st.kind, st.gained, total, self.spot])
        self._csv.flush()


# ---------------------------------------------------------------- overlay view
def _attrs(size, color, weight=0.0, mono=True):
    font = (NSFont.monospacedDigitSystemFontOfSize_weight_(size, weight) if mono
            else NSFont.systemFontOfSize_weight_(size, weight))
    return {NSFontAttributeName: font, NSForegroundColorAttributeName: color}


def _rgb(r, g, b, a=1.0):
    return NSColor.colorWithCalibratedRed_green_blue_alpha_(r / 255, g / 255, b / 255, a)


C_TEXT = _rgb(240, 240, 240)
C_DIM = _rgb(160, 160, 170)
C_ACCENT = _rgb(255, 204, 64)       # Maple-ish gold
C_EXP = _rgb(170, 225, 60)          # EXP bar green
C_BG = _rgb(12, 12, 18, 0.66)
C_GRID = _rgb(255, 255, 255, 0.10)
STATUS_COLORS = {"ok": _rgb(90, 220, 100), "rejected": _rgb(250, 200, 60),
                 "noread": _rgb(250, 140, 60), "nowindow": _rgb(240, 70, 70), "starting": _rgb(150, 150, 150)}


def draw_text(s, x, y, attrs, right=False):
    ns = NSString.stringWithString_(s)
    if right:
        w = ns.sizeWithAttributes_(attrs).width
        x -= w
    ns.drawAtPoint_withAttributes_((x, y), attrs)


class OverlayView(NSView):
    def initWithFrame_(self, frame):
        self = objc.super(OverlayView, self).initWithFrame_(frame)
        if self is None:
            return None
        self.tracker = None
        return self

    def isFlipped(self):
        return True

    def drawRect_(self, rect):
        tr = self.tracker
        if tr is None:
            return
        W, H = self.bounds().size.width, self.bounds().size.height
        bg = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(NSMakeRect(0, 0, W, H), 10, 10)
        C_BG.set()
        bg.fill()

        running = tr.running
        ended = not running and tr.ended_at is not None
        not_started = not running and not ended
        now = time.time() if running else (tr.ended_at or time.time())  # frozen once ended
        with tr.lock:
            st = tr.state
            exp, pct, req = st.exp, st.pct, st.req
            rows = st.window_stats(now)
            ttl = st.time_to_level(now) if running else None
            graph = st.graph(now)
            idle, levelups, losses = st.idle, st.levelups, st.losses
            if not running and tr.preview:  # live EXP even when no session is counting
                exp, pct = tr.preview
                if req is None and pct >= 5:
                    req = exp * 100.0 / pct

        pad = 10
        y = 8
        # status dot + title
        (STATUS_COLORS.get(tr.status, C_DIM) if running else C_DIM).set()
        NSBezierPath.bezierPathWithOvalInRect_(NSMakeRect(pad, y + 5, 8, 8)).fill()
        title = tr.spot or "EXP TRACKER"
        if len(title) > 22:
            title = title[:21] + "…"
        draw_text(title, pad + 14, y, _attrs(11, C_ACCENT, 0.6, mono=False))
        elapsed = tr.elapsed()
        if not_started:
            draw_text("NOT STARTED", W - pad, y + 1, _attrs(10, C_DIM, 0.6, mono=False), right=True)
        else:
            # session timer: counts up while running, frozen once ended
            clock = fmt_clock(elapsed or 0)
            if ended:
                draw_text(clock, W - pad, y, _attrs(12, _rgb(255, 120, 100), 0.6), right=True)
                cw = NSString.stringWithString_(clock).sizeWithAttributes_(_attrs(12, C_TEXT, 0.6)).width
                draw_text("ENDED", W - pad - cw - 6, y + 2, _attrs(9, _rgb(255, 120, 100), 0.6, mono=False), right=True)
            else:
                draw_text(clock, W - pad, y, _attrs(12, C_TEXT, 0.6), right=True)
                if idle:
                    cw = NSString.stringWithString_(clock).sizeWithAttributes_(_attrs(12, C_TEXT, 0.6)).width
                    draw_text("idle", W - pad - cw - 6, y + 2, _attrs(9, C_DIM, mono=False), right=True)
        y += 18

        # level progress
        if exp is not None:
            line = f"{fmt_int(exp)} / {fmt_int(req) if req else '?'}  ({pct:.2f}%)"
        else:
            line = tr.status_detail or "reading EXP…"
        draw_text(line, pad, y, _attrs(11, C_TEXT))
        y += 15
        # progress bar
        bw = W - 2 * pad
        _rgb(255, 255, 255, 0.12).set()
        NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(NSMakeRect(pad, y, bw, 5), 2, 2).fill()
        if pct is not None:
            C_EXP.set()
            NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
                NSMakeRect(pad, y, max(2, bw * min(pct, 100) / 100), 5), 2, 2).fill()
        y += 9
        draw_text("Next level in", pad, y, _attrs(11, C_DIM, mono=False))
        draw_text(fmt_dur(ttl), W - pad, y, _attrs(12, C_ACCENT, 0.5), right=True)
        y += 20

        # table
        cols = [pad, 118, 186, W - pad]
        hdr = _attrs(10, C_DIM, 0.4, mono=False)
        draw_text("Window", cols[0], y, hdr)
        draw_text("Gained", cols[1], y, hdr, right=True)
        draw_text("/min", cols[2], y, hdr, right=True)
        draw_text("/hr", cols[3], y, hdr, right=True)
        y += 14
        for label, gained, per_min in rows:
            is_sess = label == "Session"
            if is_sess:
                C_GRID.set()
                NSBezierPath.fillRect_(NSMakeRect(pad, y + 1, W - 2 * pad, 1))
                y += 3
            a = _attrs(11, C_ACCENT if is_sess else C_TEXT, 0.5 if is_sess else 0.0)
            draw_text(label, cols[0], y, a)
            draw_text(fmt_short(gained), cols[1], y, a, right=True)
            draw_text(fmt_short(per_min), cols[2], y, a, right=True)
            draw_text(fmt_short(per_min * 60), cols[3], y, a, right=True)
            y += 14
        y += 4

        # sparkline
        gh = H - y - 22
        gx0, gw = pad, W - 2 * pad
        _rgb(255, 255, 255, 0.05).set()
        NSBezierPath.fillRect_(NSMakeRect(gx0, y, gw, gh))
        if len(graph) >= 2:
            mx = max(max(graph), 1)
            n = len(graph)
            step = gw / max(n - 1, 1)
            path = NSBezierPath.bezierPath()
            fill = NSBezierPath.bezierPath()
            fill.moveToPoint_((gx0, y + gh))
            for i, v in enumerate(graph):
                px, py = gx0 + i * step, y + gh - (v / mx) * (gh - 4)
                (path.moveToPoint_ if i == 0 else path.lineToPoint_)((px, py))
                fill.lineToPoint_((px, py))
            fill.lineToPoint_((gx0 + (n - 1) * step, y + gh))
            fill.closePath()
            _rgb(170, 225, 60, 0.18).set()
            fill.fill()
            C_EXP.set()
            path.setLineWidth_(1.5)
            path.stroke()
            draw_text(f"peak {fmt_short(mx)}/min", gx0 + 3, y + 1, _attrs(9, C_DIM))
        else:
            hint = "press Start session to begin" if not_started else "rate graph fills in every 30s"
            draw_text(hint, gx0 + 4, y + gh / 2 - 6, _attrs(9, C_DIM, mono=False))
        y += gh + 4
        foot = f"EXP/min · last {min(60, max(1, len(graph) // 2))} min   ▲{levelups}  ☠{losses}"
        draw_text(foot, pad, y, _attrs(9, C_DIM))


class BarView(NSView):
    """Solid dark rounded background behind the buttons, so they're visible on any map."""

    def drawRect_(self, rect):
        _rgb(12, 12, 18, 0.92).set()
        NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(self.bounds(), 8, 8).fill()


# ---------------------------------------------------------------- app controller
class Controller(NSObject):
    def initWithTracker_(self, tracker):
        self = objc.super(Controller, self).init()
        if self is None:
            return None
        self.tracker = tracker
        self.settings = load_settings()
        self.anchor = self.settings.get("anchor", "Top right")
        self.user_hidden = False
        self.tracker.spot = self.settings.get("spot", "")
        self.tracker.on_spot_change = self._remember_spot
        self._win_cache = None
        self._last_redraw = 0
        return self

    # --- setup
    @objc.python_method
    def setup(self):
        style = NSWindowStyleMaskBorderless | NSWindowStyleMaskNonactivatingPanel
        panel = NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(0, 0, PANEL_W, PANEL_H), style, NSBackingStoreBuffered, False)
        panel.setOpaque_(False)
        panel.setBackgroundColor_(NSColor.clearColor())
        panel.setHasShadow_(False)
        panel.setLevel_(NSFloatingWindowLevel)
        panel.setIgnoresMouseEvents_(True)
        panel.setHidesOnDeactivate_(False)
        panel.setFloatingPanel_(True)
        panel.setCollectionBehavior_(NSWindowCollectionBehaviorCanJoinAllSpaces
                                     | NSWindowCollectionBehaviorFullScreenAuxiliary
                                     | NSWindowCollectionBehaviorStationary)
        view = OverlayView.alloc().initWithFrame_(NSMakeRect(0, 0, PANEL_W, PANEL_H))
        view.tracker = self.tracker
        panel.setContentView_(view)
        self.panel, self.view = panel, view

        # Button bar: a separate small panel that *does* take clicks (the stats panel is click-through).
        # Non-activating, so clicking it doesn't pull focus away from the game.
        bar = NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(0, 0, PANEL_W, BAR_H), style, NSBackingStoreBuffered, False)
        bar.setOpaque_(False)
        bar.setBackgroundColor_(NSColor.clearColor())
        bar.setHasShadow_(False)
        bar.setHidesOnDeactivate_(False)
        bar.setFloatingPanel_(True)
        bar.setBecomesKeyOnlyIfNeeded_(True)
        bar.setCollectionBehavior_(panel.collectionBehavior())
        bar.setAppearance_(NSAppearance.appearanceNamed_("NSAppearanceNameDarkAqua"))
        content = BarView.alloc().initWithFrame_(NSMakeRect(0, 0, PANEL_W, BAR_H))
        more_w, inset = 40, 3
        bh = BAR_H - 2 * inset
        self.end_btn = self._button(content, "Start session", "endOrStart:",
                                    NSMakeRect(inset, inset, PANEL_W - more_w - 3 * inset, bh))
        self.more_btn = self._button(content, "⋯", "showMenu:",
                                     NSMakeRect(PANEL_W - more_w - inset, inset, more_w, bh))
        bar.setContentView_(content)
        self.bar = bar

        self.build_menu()
        self._apply_opacity(int(self.settings.get("opacity", 100)))
        self._sync_titles()
        NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(0.1, self, "tick:", None, True)

    @objc.python_method
    def _button(self, parent, title, action, frame):
        # Flat, self-coloured buttons: system button tints only show in the active window,
        # and this overlay is never the active window.
        b = NSButton.alloc().initWithFrame_(frame)
        b.setBordered_(False)
        b.setWantsLayer_(True)
        b.layer().setCornerRadius_(6)
        self._style_button(b, title, _rgb(70, 70, 82))
        b.setTarget_(self)
        b.setAction_(action)
        parent.addSubview_(b)
        return b

    @objc.python_method
    def _style_button(self, b, title, color):
        b.layer().setBackgroundColor_(color.CGColor())
        attrs = {NSFontAttributeName: NSFont.systemFontOfSize_weight_(12, 0.4),
                 NSForegroundColorAttributeName: NSColor.whiteColor()}
        from AppKit import NSAttributedString
        b.setAttributedTitle_(NSAttributedString.alloc().initWithString_attributes_(title, attrs))

    def showMenu_(self, sender):
        self.menu.popUpMenuPositioningItem_atLocation_inView_(None, (0, sender.bounds().size.height + 4), sender)

    @objc.python_method
    def _sync_titles(self):
        title = "End session" if self.tracker.running else "Start session"
        self.end_item.setTitle_(title)
        # green to start, red to end
        self._style_button(self.end_btn, title, _rgb(190, 55, 45) if self.tracker.running else _rgb(35, 140, 65))
        self.toggle_item.setTitle_("Show stats" if self.user_hidden else "Hide stats")
        self.view.setNeedsDisplay_(True)

    @objc.python_method
    def build_menu(self):
        self.status_item = NSStatusBar.systemStatusBar().statusItemWithLength_(NSVariableStatusItemLength)
        self.status_item.button().setTitle_("EXP")
        menu = NSMenu.alloc().init()
        self.toggle_item = self._item(menu, "Hide stats", "toggle:")
        pos = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("Overlay position", None, "")
        sub = NSMenu.alloc().init()
        self.anchor_items = {}
        for name in ANCHORS:
            it = self._item(sub, name, "setAnchor:")
            it.setRepresentedObject_(name)
            it.setState_(1 if name == self.anchor else 0)
            self.anchor_items[name] = it
        pos.setSubmenu_(sub)
        menu.addItem_(pos)
        op = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("Opacity", None, "")
        osub = NSMenu.alloc().init()
        self.opacity_items = {}
        for pct in OPACITIES:
            it = self._item(osub, f"{pct}%", "chooseOpacity:")
            it.setRepresentedObject_(pct)
            self.opacity_items[pct] = it
        op.setSubmenu_(osub)
        menu.addItem_(op)
        self._item(menu, "Set spot label…", "setSpot:")
        menu.addItem_(NSMenuItem.separatorItem())
        self.end_item = self._item(menu, "Start session", "endOrStart:")
        self._item(menu, "Restart session (don't save)", "resetSession:")
        self._item(menu, "Open sessions folder", "openSessions:")
        menu.addItem_(NSMenuItem.separatorItem())
        self._item(menu, "Quit EXP Tracker", "quit:")
        self.status_item.setMenu_(menu)
        self.menu = menu

    @objc.python_method
    def _item(self, menu, title, action):
        it = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, action, "")
        it.setTarget_(self)
        menu.addItem_(it)
        return it

    # --- menu actions
    def toggle_(self, sender):
        self.user_hidden = not self.user_hidden
        self._sync_titles()

    def setAnchor_(self, sender):
        self.anchor = sender.representedObject()
        for name, it in self.anchor_items.items():
            it.setState_(1 if name == self.anchor else 0)
        self.settings["anchor"] = self.anchor
        save_settings(self.settings)

    def chooseOpacity_(self, sender):
        self._apply_opacity(int(sender.representedObject()))
        self.settings["opacity"] = self.opacity
        save_settings(self.settings)

    @objc.python_method
    def _apply_opacity(self, pct):
        self.opacity = pct
        self.panel.setAlphaValue_(pct / 100)
        self.bar.setAlphaValue_(max(pct, BAR_MIN_OPACITY) / 100)  # keep the buttons readable
        for p, it in self.opacity_items.items():
            it.setState_(1 if p == pct else 0)

    @objc.python_method
    def _remember_spot(self, name):
        # called from the worker thread: only touches plain Python state + the settings file
        self.settings["spot"] = name
        save_settings(self.settings)

    def setSpot_(self, sender):
        alert = NSAlert.alloc().init()
        alert.setMessageText_("Farming spot label")
        alert.setInformativeText_("Shown on the overlay and saved in the session CSV.")
        alert.addButtonWithTitle_("OK")
        alert.addButtonWithTitle_("Cancel")
        field = NSTextField.alloc().initWithFrame_(NSMakeRect(0, 0, 240, 24))
        field.setStringValue_(self.tracker.spot)
        alert.setAccessoryView_(field)
        NSApp.activateIgnoringOtherApps_(True)
        alert.window().setInitialFirstResponder_(field)
        if alert.runModal() == 1000:
            self.tracker.spot = str(field.stringValue()).strip()
            self.settings["spot"] = self.tracker.spot
            save_settings(self.settings)
        self._reactivate_game()

    def resetSession_(self, sender):
        self.tracker.reset()
        self._sync_titles()

    def endOrStart_(self, sender):
        if self.tracker.running:
            summary = self.tracker.end_session()
            self._sync_titles()
            self._show_summary(summary)
        else:
            self.tracker.start_session()
            self._sync_titles()

    @objc.python_method
    def _show_summary(self, s):
        alert = NSAlert.alloc().init()
        if not s:
            alert.setMessageText_("Session ended")
            alert.setInformativeText_("No EXP readings were recorded, so nothing was saved.")
        else:
            best = s["best_5min_exp_per_min"]
            alert.setMessageText_("Session saved" + (f" — {s['spot']}" if s["spot"] else ""))
            alert.setInformativeText_(
                f"Duration: {fmt_dur(s['duration_s'])}  (active {fmt_dur(s['active_s'])})\n"
                f"EXP gained: {fmt_int(s['exp_gained'])}\n"
                f"Average: {fmt_int(s['exp_per_min'])}/min · {fmt_int(s['exp_per_hr'])}/hr\n"
                + (f"Best 5 min: {fmt_int(best)}/min\n" if best is not None else "")
                + f"Level-ups: {s['levelups']}   Deaths: {s['deaths']}\n\n"
                f"Saved to sessions/{os.path.splitext(s['log'])[0]}.json and sessions/summary.csv")
        alert.addButtonWithTitle_("OK")
        alert.addButtonWithTitle_("Open sessions folder")
        NSApp.activateIgnoringOtherApps_(True)
        if alert.runModal() == 1001:
            self.openSessions_(None)
        self._reactivate_game()

    def openSessions_(self, sender):
        os.makedirs(SESSIONS_DIR, exist_ok=True)
        NSWorkspace.sharedWorkspace().openFile_(SESSIONS_DIR)

    def quit_(self, sender):
        self.tracker.end_if_active()  # quitting saves the session too
        self.tracker.stop()
        NSApp.terminate_(None)

    @objc.python_method
    def _reactivate_game(self):
        if self.tracker.pid:
            from AppKit import NSRunningApplication
            app = NSRunningApplication.runningApplicationWithProcessIdentifier_(self.tracker.pid)
            if app:
                app.activateWithOptions_(0)

    # --- 10 Hz: dock to the game window, visibility, redraw
    def tick_(self, timer):
        wid, pid = self.tracker.wid, self.tracker.pid
        bounds = None
        if wid:
            info = Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionIncludingWindow, wid) or []
            if info and info[0].get("kCGWindowIsOnscreen"):
                bounds = dict(info[0]["kCGWindowBounds"])
                # The game window sits at an elevated layer (26 here); stay one above it.
                want = max(NSFloatingWindowLevel, int(info[0].get("kCGWindowLayer", 0)) + 1)
                if self.panel.level() != want:
                    self.panel.setLevel_(want)
                    self.bar.setLevel_(want)
        front = NSWorkspace.sharedWorkspace().frontmostApplication()
        game_front = front is not None and pid is not None and front.processIdentifier() == pid

        # Our own menus/alerts are up: keep showing (we're frontmost briefly while the bar's menu is open).
        ours = front is not None and front.processIdentifier() == os.getpid()
        if bounds is None or not (game_front or ours):
            for p in (self.panel, self.bar):
                if p.isVisible():
                    p.orderOut_(None)
            return

        gx, gy, gw, gh = bounds["X"], bounds["Y"], bounds["Width"], bounds["Height"]
        x, y_top = ANCHORS.get(self.anchor, ANCHORS["Top right"])(gx, gy, gw, gh)
        screen_h = NSScreen.screens()[0].frame().size.height  # Quartz y is from the top of the main screen
        cy = screen_h - y_top - PANEL_H
        f = self.panel.frame()
        if abs(f.origin.x - x) > 0.5 or abs(f.origin.y - cy) > 0.5:
            self.panel.setFrameOrigin_((x, cy))
            self.bar.setFrameOrigin_((x, cy - BAR_H - BAR_GAP))
        if self.user_hidden:
            if self.panel.isVisible():
                self.panel.orderOut_(None)
        elif not self.panel.isVisible():
            self.panel.orderFrontRegardless()
        if not self.bar.isVisible():  # the button bar stays even when stats are hidden
            self.bar.orderFrontRegardless()

        now = time.time()
        if now - self._last_redraw >= 0.5:
            self._last_redraw = now
            self.view.setNeedsDisplay_(True)


# ---------------------------------------------------------------- entry points
def calibrate():
    out = os.path.join(HERE, "calibrate")
    os.makedirs(out, exist_ok=True)
    found = capture.find_window()
    if not found:
        print("MapleStory window not found.")
        return 1
    wid, bounds, onscreen, pid = found
    print(f"window id={wid} bounds={bounds} onscreen={onscreen}")
    full = capture.capture_full(wid)
    hud = capture.capture_hud(wid)
    if full is None or hud is None:
        print("Capture failed: grant Screen Recording permission to your terminal app.")
        return 1
    full.save(os.path.join(out, "window.png"))
    hud.save(os.path.join(out, "hud.png"))
    hud.resize((hud.width * 3, hud.height * 3)).save(os.path.join(out, "hud_x3.png"))
    try:
        scale, left, inside = ocr.segment(hud)
        print(f"scale={scale} glyphs: number={len(left)} percent={len(inside)}")
    except ValueError as e:
        print("segment failed:", e)
    t = time.time()
    r = ocr.read(hud)
    print(f"read: {r}  ({(time.time() - t) * 1000:.1f} ms)")
    print(f"debug images saved in {out}/")
    return 0 if r.ok else 2


def ensure_screen_permission():
    """Without Screen Recording permission macOS hides other apps' window titles and pixels."""
    if Quartz.CGPreflightScreenCaptureAccess():
        return True
    Quartz.CGRequestScreenCaptureAccess()  # adds us to the list in System Settings (and may prompt)
    alert = NSAlert.alloc().init()
    alert.setMessageText_("EXP Tracker needs Screen Recording permission")
    alert.setInformativeText_(
        "It reads the EXP number from the MapleStory window.\n\n"
        "In System Settings → Privacy & Security → Screen & System Audio Recording, turn on "
        "\"Python\" (or \"EXP Tracker\"), then open EXP Tracker again.")
    alert.addButtonWithTitle_("Open System Settings")
    alert.addButtonWithTitle_("Quit")
    NSApp.activateIgnoringOtherApps_(True)
    if alert.runModal() == 1000:
        from AppKit import NSURL
        NSWorkspace.sharedWorkspace().openURL_(NSURL.URLWithString_(
            "x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture"))
    return False


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--interval", type=float, default=2.0, help="seconds between reads (default 2)")
    ap.add_argument("--calibrate", action="store_true", help="capture once and save debug images")
    args = ap.parse_args()
    if args.calibrate:
        sys.exit(calibrate())

    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(NSApplicationActivationPolicyAccessory)
    if not ensure_screen_permission():
        return
    tracker = Tracker(args.interval)
    atexit.register(tracker.end_if_active)  # Ctrl-C / quit saves the running session
    ctl = Controller.alloc().initWithTracker_(tracker)
    ctl.setup()
    tracker.start()
    def _quit_signal(signum, frame):
        # Ctrl-C / kill: save the running session, then quit.
        tracker.end_if_active()
        tracker.stop()
        NSApp.terminate_(None)

    signal.signal(signal.SIGINT, _quit_signal)
    signal.signal(signal.SIGTERM, _quit_signal)
    print("EXP tracker running. Use the buttons under the overlay (or the 'EXP' menu-bar item). Ctrl-C to quit.")
    AppHelper.runEventLoop()


if __name__ == "__main__":
    main()
