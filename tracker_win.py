"""MapleStory EXP tracker overlay for Windows. The Mac overlay is tracker.py; both share session.py.

The overlay is two ordinary always-on-top windows: a stats panel that lets clicks through to the game,
and a button bar under it that takes clicks without taking focus.
"""
import argparse
import ctypes
import io
import os
import sys
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QActionGroup, QColor, QFont, QFontMetricsF, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication, QHBoxLayout, QInputDialog, QMenu, QMessageBox, QPushButton, QSystemTrayIcon, QWidget,
)

import capture_win as cw
import i18n
import session
from i18n import T
from session import (
    ANCHOR_NAMES, BAR_GAP, BAR_H, BAR_MIN_OPACITY, OPACITIES, PANEL_H, PANEL_W, Tracker,
    anchor_pos, fmt_clock, fmt_dur, fmt_int, fmt_short, load_settings, save_settings,
)

APP_NAME = "EXP Tracker"
OVERLAY_FLAGS = (Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus
                 | Qt.NoDropShadowWindowHint)


def _rgb(r, g, b, a=1.0):
    return QColor(r, g, b, round(a * 255))


C_TEXT = _rgb(240, 240, 240)
C_DIM = _rgb(160, 160, 170)
C_ACCENT = _rgb(255, 204, 64)
C_EXP = _rgb(170, 225, 60)
C_BG = _rgb(12, 12, 18, 0.66)
C_GRID = _rgb(255, 255, 255, 0.10)
C_ENDED = _rgb(255, 120, 100)
STATUS_COLORS = {"ok": _rgb(90, 220, 100), "rejected": _rgb(250, 200, 60),
                 "noread": _rgb(250, 140, 60), "nowindow": _rgb(240, 70, 70), "starting": _rgb(150, 150, 150)}


def _font(size, bold=False):
    f = QFont("Segoe UI")
    f.setPixelSize(size)
    f.setWeight(QFont.DemiBold if bold else QFont.Normal)
    return f


# ---------------------------------------------------------------- stats panel
class StatsWindow(QWidget):
    def __init__(self, tracker):
        super().__init__(None, OVERLAY_FLAGS | Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setFixedSize(PANEL_W, PANEL_H)
        self.tracker = tracker

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        try:
            self._draw(p)
        finally:
            p.end()

    @staticmethod
    def _text(p, s, x, y, size, color, bold=False, right=False):
        """Draw s with its top at y. Returns its width."""
        font = _font(size, bold)
        m = QFontMetricsF(font)
        width = m.horizontalAdvance(s)
        p.setFont(font)
        p.setPen(color)
        p.drawText(QPointF(x - width if right else x, y + m.ascent()), s)
        return width

    @staticmethod
    def _box(p, x, y, w, h, color, radius=0):
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        p.drawRoundedRect(QRectF(x, y, w, h), radius, radius)

    def _draw(self, p):
        tr, W, H, pad = self.tracker, PANEL_W, PANEL_H, 10
        running = tr.running
        ended = not running and tr.ended_at is not None
        not_started = not running and not ended
        now = time.time() if running else (tr.ended_at or time.time())  # frozen once ended
        with tr.lock:
            st = tr.state
            exp, pct, req = st.exp, st.pct, st.req
            rows = st.window_stats(now)
            ttl = st.time_to_level(now) if running else None
            graph = [] if tr.waiting else st.graph(now)
            idle, levelups, losses = st.idle, st.levelups, st.losses
            if not running and tr.preview:  # live EXP even when no session is counting
                exp, pct = tr.preview
                if req is None and pct >= 5:
                    req = exp * 100.0 / pct

        self._box(p, 0, 0, W, H, C_BG, 10)

        # status dot, spot label and session timer
        y = 7
        self._box(p, pad, y + 5, 8, 8, STATUS_COLORS.get(tr.status, C_DIM) if running else C_DIM, 4)
        title = tr.spot or "EXP TRACKER"
        room = 17 if tr.waiting else 22  # "WAITING FOR EXP" needs more space than the timer
        self._text(p, title if len(title) <= room else title[:room - 1] + "…", pad + 14, y, 11, C_ACCENT, bold=True)
        if not_started or tr.waiting:
            self._text(p, T("WAITING FOR EXP" if tr.waiting else "NOT STARTED"), W - pad, y + 1, 10, C_DIM,
                       bold=True, right=True)
        else:
            width = self._text(p, fmt_clock(tr.elapsed() or 0), W - pad, y, 12, C_ENDED if ended else C_TEXT,
                               bold=True, right=True)
            if ended or idle:
                self._text(p, T("ENDED" if ended else "idle"), W - pad - width - 6, y + 2, 9,
                           C_ENDED if ended else C_DIM, bold=ended, right=True)
        y += 18

        # level progress
        if exp is not None:
            line = f"{fmt_int(exp)} / {fmt_int(req) if req else '?'}  ({pct:.2f}%)"
        else:
            line = T(tr.status_detail) if tr.status_detail else T("reading EXP…")
        self._text(p, line, pad, y, 11, C_TEXT)
        y += 16
        bar_w = W - 2 * pad
        self._box(p, pad, y, bar_w, 5, _rgb(255, 255, 255, 0.12), 2)
        if pct is not None:
            self._box(p, pad, y, max(2, bar_w * min(pct, 100) / 100), 5, C_EXP, 2)
        y += 8
        self._text(p, T("Next level in"), pad, y, 11, C_DIM)
        self._text(p, fmt_dur(ttl), W - pad, y, 12, C_ACCENT, bold=True, right=True)
        y += 20

        # rates table
        cols = (pad, 118, 186, W - pad)
        for i, head in enumerate((T("Window"), T("Gained"), T("/min"), T("/hr"))):
            self._text(p, head, cols[i], y, 10, C_DIM, right=i > 0)
        y += 14
        for label, gained, per_min in rows:
            is_session = label == "Session"
            if is_session:
                self._box(p, pad, y + 1, bar_w, 1, C_GRID)
                y += 3
            cells = (T(label), fmt_short(gained), fmt_short(per_min), fmt_short(per_min * 60))
            for i, cell in enumerate(cells):
                self._text(p, cell, cols[i], y, 11, C_ACCENT if is_session else C_TEXT, bold=is_session, right=i > 0)
            y += 14
        y += 4

        # rate graph
        gh = H - y - 18
        self._box(p, pad, y, bar_w, gh, _rgb(255, 255, 255, 0.05))
        if len(graph) >= 2:
            top = max(max(graph), 1)
            step = bar_w / (len(graph) - 1)
            points = [QPointF(pad + i * step, y + gh - v / top * (gh - 4)) for i, v in enumerate(graph)]
            line_path = QPainterPath(points[0])
            for pt in points[1:]:
                line_path.lineTo(pt)
            area = QPainterPath(line_path)
            area.lineTo(pad + bar_w, y + gh)
            area.lineTo(pad, y + gh)
            p.fillPath(area, _rgb(170, 225, 60, 0.18))
            p.strokePath(line_path, QPen(C_EXP, 1.5))
            self._text(p, T("peak {rate}/min", rate=fmt_short(top)), pad + 3, y, 9, C_DIM)
        else:
            hint = T("press Start session to begin" if not_started else
                     "starts with your first EXP" if tr.waiting else "rate graph fills in every 30s")
            self._text(p, hint, pad + 4, y + gh / 2 - 6, 9, C_DIM)
        minutes = min(60, max(1, len(graph) // 2))
        self._text(p, T("{unit}/min · last {n} min", unit="EXP", n=minutes) + f"   ▲{levelups}  ☠{losses}", pad, y + gh + 2, 9, C_DIM)


# ---------------------------------------------------------------- button bar
class ButtonBar(QWidget):
    def __init__(self, controller):
        super().__init__(None, OVERLAY_FLAGS)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setFixedSize(PANEL_W, BAR_H)
        row = QHBoxLayout(self)
        row.setContentsMargins(3, 3, 3, 3)
        row.setSpacing(3)
        self.main_button = QPushButton(T("Start session"))
        self.main_button.clicked.connect(controller.end_or_start)
        self.more_button = QPushButton("⋯")
        self.more_button.setFixedWidth(40)
        self.more_button.clicked.connect(controller.open_menu)
        for b in (self.main_button, self.more_button):
            b.setFixedHeight(BAR_H - 6)
            b.setFocusPolicy(Qt.NoFocus)
            row.addWidget(b)
        self._style(self.more_button, "#464652")
        self.set_running(False)

    @staticmethod
    def _style(button, color):
        button.setStyleSheet(f"QPushButton {{ background: {color}; color: white; border: none; border-radius: 6px;"
                             " font: 600 12px 'Segoe UI'; } QPushButton:pressed { color: #bbbbbb; }")

    def set_running(self, running):
        self.main_button.setText(T("End session" if running else "Start session"))
        self._style(self.main_button, "#be372d" if running else "#238c41")  # red to end, green to start

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        StatsWindow._box(p, 0, 0, self.width(), self.height(), _rgb(12, 12, 18, 0.92), 8)
        p.end()


# ---------------------------------------------------------------- controller
class Controller:
    def __init__(self, tracker):
        self.tracker = tracker
        self.settings = load_settings()
        saved = self.settings.get
        self.anchor = saved("anchor") if saved("anchor") in ANCHOR_NAMES else ANCHOR_NAMES[0]
        self.opacity = saved("opacity") if saved("opacity") in OPACITIES else 100
        tracker.spot = saved("spot") if isinstance(saved("spot"), str) else ""
        self.stats_hidden = False
        self._last_paint = 0
        self.stats = StatsWindow(tracker)
        self.bar = ButtonBar(self)
        self.menu = QMenu()
        self._build_menu()
        self._apply_opacity()

    def close(self):
        self.stats.close()
        self.bar.close()

    # --- menu
    def _build_menu(self):
        """Also called again to switch language. The tray icon keeps using the same menu."""
        m = self.menu
        m.clear()
        self.toggle_action = m.addAction(T("Hide stats"), self.toggle_stats)
        self._choices(m.addMenu(T("Overlay position")), ANCHOR_NAMES, self.anchor, T, self.set_anchor)
        self._choices(m.addMenu(T("Opacity")), OPACITIES, self.opacity, lambda v: f"{v}%", self.set_opacity)
        names = dict(i18n.CHOICES)
        saved = self.settings.get("language")
        self._choices(m.addMenu("Language / 언어"), list(names), saved if saved in ("en", "ko") else "auto",
                      lambda v: T(names[v]), self.set_language)
        m.addAction(T("Set spot label…"), self.ask_spot)
        m.addSeparator()
        self.main_action = m.addAction(T("Start session"), self.end_or_start)
        m.addAction(T("Restart session (don't save)"), self.restart_session)
        m.addAction(T("Open sessions folder"), self.open_sessions)
        m.addSeparator()
        m.addAction(T("Quit EXP Tracker"), QApplication.quit)

    @staticmethod
    def _choices(menu, values, current, label, on_pick):
        group = QActionGroup(menu)
        for v in values:
            a = menu.addAction(label(v))
            a.setCheckable(True)
            a.setChecked(v == current)
            a.triggered.connect(lambda _=False, v=v: on_pick(v))
            group.addAction(a)

    def open_menu(self):
        # Take focus while the menu is open, so that clicking anywhere else closes it.
        self.menu.popup(self.bar.more_button.mapToGlobal(self.bar.more_button.rect().bottomLeft()))
        self.menu.activateWindow()
        self.menu.aboutToHide.connect(self._refocus_game, Qt.SingleShotConnection)

    def _refocus_game(self):
        if self.tracker.wid:
            cw.focus_window(self.tracker.wid)

    # --- actions
    def toggle_stats(self):
        self.stats_hidden = not self.stats_hidden
        self._sync_buttons()

    def _remember(self, key, value):
        self.settings[key] = value
        save_settings(self.settings)

    def set_anchor(self, name):
        self.anchor = name
        self._remember("anchor", name)

    def set_language(self, code):
        self._remember("language", code)
        i18n.use(code)

        def redo():
            self._build_menu()
            self._sync_buttons()
        QTimer.singleShot(0, redo)  # not while the menu being replaced is still handling the click

    def set_opacity(self, pct):
        self.opacity = pct
        self._apply_opacity()
        self._remember("opacity", pct)

    def _apply_opacity(self):
        self.stats.setWindowOpacity(self.opacity / 100)
        self.bar.setWindowOpacity(max(self.opacity, BAR_MIN_OPACITY) / 100)

    def ask_spot(self):
        ask = QInputDialog(None, Qt.WindowStaysOnTopHint)
        ask.setWindowTitle(T("Farming spot label"))
        ask.setLabelText(T("Shown on the overlay and saved with the session."))
        ask.setTextValue(self.tracker.spot)
        ask.setOkButtonText(T("OK"))
        ask.setCancelButtonText(T("Cancel"))
        if ask.exec():
            self.tracker.set_spot(ask.textValue().strip())
            self._remember("spot", self.tracker.spot)
        self._refocus_game()

    def _sync_buttons(self):
        self.bar.set_running(self.tracker.running)
        self.main_action.setText(self.bar.main_button.text())
        self.toggle_action.setText(T("Show stats" if self.stats_hidden else "Hide stats"))
        self.stats.update()

    def restart_session(self):
        self.tracker.reset()
        self._sync_buttons()

    def end_or_start(self):
        if self.tracker.running:
            summary = self.tracker.end_session()
            self._sync_buttons()
            self.show_summary(summary)
        else:
            self.tracker.start_session()
            self._sync_buttons()

    def show_summary(self, s):
        if not s:
            title, body = T("Session ended"), T("No EXP was gained, so nothing was saved.")
        else:
            best = s["best_5min_exp_per_min"]
            title = T("Session saved") + (f" — {s['spot']}" if s["spot"] else "")
            body = (T("Duration: {total}  (active {active})", total=fmt_dur(s["duration_s"]), active=fmt_dur(s["active_s"])) + "\n"
                    + T("EXP gained: {exp}", exp=fmt_int(s["exp_gained"])) + "\n"
                    + T("Average: {per_min}/min · {per_hr}/hr", per_min=fmt_int(s["exp_per_min"]),
                        per_hr=fmt_int(s["exp_per_hr"])) + "\n"
                    + (T("Best 5 min: {rate}/min", rate=fmt_int(best)) + "\n" if best is not None else "")
                    + T("Level-ups: {ups}   Deaths: {deaths}", ups=s["levelups"], deaths=s["deaths"]))
        box = QMessageBox(QMessageBox.NoIcon, APP_NAME, title, QMessageBox.Ok)
        box.setWindowFlag(Qt.WindowStaysOnTopHint)
        box.setInformativeText(body)
        box.button(QMessageBox.Ok).setText(T("OK"))
        folder = box.addButton(T("Open sessions folder"), QMessageBox.ActionRole)
        box.exec()
        if box.clickedButton() is folder:
            self.open_sessions()
        else:
            self._refocus_game()

    def open_sessions(self):
        os.makedirs(session.SESSIONS_DIR, exist_ok=True)
        os.startfile(session.SESSIONS_DIR)

    # --- 10 times a second: follow the game window, show or hide, repaint
    def tick(self):
        wid = self.tracker.wid
        area = cw.client_bounds(wid) if wid else None
        front = cw.foreground_pid()
        ours = front == os.getpid()  # one of our menus or dialogs is open
        if area is None or not (ours or front == self.tracker.pid):
            self.stats.hide()
            self.bar.hide()
            return
        if ours and self.bar.isVisible():
            return  # moving would also raise the overlay above our own menu
        scale = cw.window_scale(wid)
        x, y = anchor_pos(self.anchor, area["X"], area["Y"], area["Width"], area["Height"], titlebar=0, scale=scale)
        cw.move_on_top(int(self.stats.winId()), x, y)
        cw.move_on_top(int(self.bar.winId()), x, y + (PANEL_H + BAR_GAP) * scale)
        self.stats.setVisible(not self.stats_hidden)
        self.bar.show()
        if time.time() - self._last_paint >= 0.5:
            self._last_paint = time.time()
            self.stats.update()


# ---------------------------------------------------------------- entry point
_instance = None  # keeps the lock for as long as we run


def acquire_single_instance():
    """True if no other EXP Tracker is running."""
    global _instance
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateMutexW.restype, k.CreateMutexW.argtypes = ctypes.c_void_p, (ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p)
    handle = k.CreateMutexW(None, False, "maple-exp-tracker")
    if not handle or ctypes.get_last_error() == 183:  # none: held by one run as administrator; 183: already exists
        return False
    _instance = handle
    return True


def app_icon():
    import make_icon
    buf = io.BytesIO()
    make_icon.make(64).save(buf, "PNG")
    pix = QPixmap()
    pix.loadFromData(buf.getvalue())
    return QIcon(pix)


def calibrate():
    import win_check
    ask = QMessageBox(QMessageBox.NoIcon, APP_NAME, "Check what the tracker sees",
                      QMessageBox.Ok | QMessageBox.Cancel)
    ask.setInformativeText(win_check.INTRO + "\n\nPress OK, then click into the game within 5 seconds.")
    if ask.exec() == QMessageBox.Ok:
        QMessageBox.information(None, APP_NAME, "Saved to " + win_check.run_check(win_check.desktop_dir()))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--interval", type=float, default=2.0, help="seconds between reads (default 2)")
    ap.add_argument("--calibrate", action="store_true", help="save what the tracker sees to a zip on the Desktop")
    args = ap.parse_args()
    if not args.calibrate and not acquire_single_instance():
        return
    if sys.stdout is None:  # the packaged app has no console
        sys.stdout = sys.stderr = open(os.path.join(session.DATA_DIR, "tracker.log"), "w", encoding="utf-8", buffering=1)
    i18n.use(load_settings().get("language"))
    cw.set_dpi_aware()
    app = QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    app.setWindowIcon(app_icon())
    if args.calibrate:
        calibrate()
        return
    app.setQuitOnLastWindowClosed(False)  # the overlay hides whenever the game isn't in front

    tracker = Tracker(args.interval)
    ctl = Controller(tracker)
    tray = QSystemTrayIcon(app.windowIcon())
    tray.setToolTip(APP_NAME)
    tray.setContextMenu(ctl.menu)
    tray.show()
    app.aboutToQuit.connect(tracker.end_if_active)                  # quitting saves the running session
    app.commitDataRequest.connect(lambda _: tracker.end_if_active())  # so does signing out of Windows
    timer = QTimer()
    timer.timeout.connect(ctl.tick)
    timer.start(100)
    tracker.start()
    print("EXP tracker running.")
    app.exec()
    tracker.stop()
    tray.hide()


if __name__ == "__main__":
    main()
