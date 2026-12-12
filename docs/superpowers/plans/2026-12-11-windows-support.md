# Windows Support Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship the EXP overlay for Windows 10/11 as a zipped `.exe`, leaving the Mac app's behaviour unchanged.

**Architecture:** Session logic moves out of the Mac overlay into `session.py`. `capture.py` loads a Mac or Windows backend with the same functions. A small check program runs on the owner's PC first; the Qt overlay is finished using its results.

**Tech Stack:** Python 3.12, Pillow, ctypes/Win32, PySide6-Essentials, PyInstaller, GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-12-11-windows-support-design.md`

## Global Constraints

- Windows 10 and 11, 64-bit Intel/AMD. Zip with `EXP Tracker.exe`; no Python needed.
- The Mac version behaves exactly as it does now, including its file locations.
- Windows data goes in `%LOCALAPPDATA%\EXP Tracker`.
- Never inject into the game, read its memory or send it input.
- No text recognition on Windows; the spot label is typed by hand.
- No code for 125/150/175% scaled digits unless the PC check shows it is needed.
- Work on branch `windows-support`. Do not merge to `main` without the owner's say-so.

## Review Focus

1. A browser tab titled "MapleStory ..." is open: it is never picked as the game (Task 2).
2. The game is minimised or closed mid-session: overlay hides, session survives, reading resumes (Tasks 2, 5).
3. The game is on a second monitor, left of the main one or at another scale: overlay still lands on it (Task 4).
4. `settings.json` is damaged: the app starts with defaults (Task 4).
5. The `.exe` is double-clicked twice: only one tracker runs (Task 5).

## File map

| File | Role |
|---|---|
| `ocr.py` | Bracket fix; no Vision calls off the Mac |
| `capture.py` | Picks the backend |
| `capture_mac.py` / `capture_win.py` | Platform window finding and capture |
| `win_check.py` | One-off PC check |
| `session.py` | `Tracker`, formatting, settings, anchor positions |
| `tracker.py` / `tracker_win.py` | Mac / Windows overlay |
| `test_windows.py` | Tests that need Windows; skipped elsewhere |
| `.github/workflows/windows.yml` | Windows tests and builds |

---

### Task 1: Digit reader works at 1x and without Vision

**Files:** Modify `ocr.py:88` and `read`, `read_map_name`; Test `test_state.py` (`TestOCR`)

**Interfaces:** Produces `ocr.HAS_VISION: bool` (`sys.platform == "darwin"`).

- [ ] **Step 1: Write failing tests**

```python
def _sample(self):
    from PIL import Image
    return Image.open(os.path.join(os.path.dirname(__file__), "fixtures", "hud_60480_18.65.png")).convert("RGB")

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
```

- [ ] **Step 2:** Create `.venv` from `requirements.txt` if missing. Run `.venv/bin/python -m unittest test_state -v`. Expected: the two new tests fail, the rest pass.
- [ ] **Step 3:** In `segment`, compare `green_run(x) >= DIGIT_ROWS`. When `HAS_VISION` is false, `read` returns a `ReadResult` with `unknown` set and error `"unrecognised digit"` before any fallback, and `read_map_name` returns `None`.
- [ ] **Step 4:** Re-run. Expected: all pass.
- [ ] **Step 5:** Commit "Read the EXP number at 1x display scale".

### Task 2: Windows capture backend

**Files:** Rename `capture.py` to `capture_mac.py`; Create `capture.py`, `capture_win.py`, `test_windows.py`; Modify `requirements.txt`

**Interfaces:** Both backends produce:
- `find_window() -> (wid, bounds, onscreen, pid) | None`, where `bounds` has keys `X, Y, Width, Height`
- `capture_full(wid)`, `capture_hud(wid)`, `capture_map_title(wid) -> PIL RGB image | None`

`capture_win` also produces:
- `set_dpi_aware()`: per-monitor v2, called once at startup before any window call
- `list_windows() -> list[dict]` with `hwnd, title, cls, exe, pid, visible, minimised`
- `pick_game(windows) -> dict | None`: pure
- `client_bounds(hwnd) -> dict | None`: physical pixels; `None` if the window is gone or minimised
- `window_scale(hwnd) -> float`: DPI / 96
- `foreground_pid() -> int`
- `print_window(hwnd, client_only=True) -> PIL RGB image | None`
- `black_fraction(img) -> float`

- [ ] **Step 1: Write tests.** `pick_game` and `black_fraction` run on any OS, so `capture_win` must import cleanly on the Mac (load DLLs inside functions).

```python
def w(title, exe, **k):
    return dict(hwnd=k.pop("hwnd", 1), title=title, cls="", exe=exe, pid=1, visible=True, minimised=False, **k)

def test_pick_game_ignores_browsers(self):
    game = w("MapleStory", "MapleStory.exe", hwnd=2)
    self.assertEqual(pick_game([w("MapleStory Classic World - Chrome", "chrome.exe"), game]), game)
    self.assertIsNone(pick_game([w("MapleStory", "chrome.exe"), w("MapleStory guide", "msedge.exe")]))

def test_pick_game_ignores_the_launcher_and_us(self):
    self.assertIsNone(pick_game([w("Nexon Launcher", "nexon_launcher.exe"), w("EXP Tracker", "EXP Tracker.exe")]))

def test_black_fraction(self):
    self.assertEqual(black_fraction(Image.new("RGB", (4, 4))), 1.0)
    self.assertEqual(black_fraction(Image.new("RGB", (4, 4), (9, 99, 9))), 0.0)
```

Windows-only tests (`skipUnless(sys.platform == "win32")`) open a 400x300 tkinter window titled `MapleStory` filled with `#20c040`:
  - `print_window` returns an image the size of `client_bounds` whose centre pixel is within 8 of `(32, 192, 64)`
  - after `iconify()`, `client_bounds` is `None` and `capture_hud` returns `None` without raising
  - after `destroy()`, both return `None` without raising

- [ ] **Step 2:** Run `.venv/bin/python -m unittest test_windows -v`. Expected: import error.
- [ ] **Step 3:** Implement. `pick_game`: among visible windows, exact title `MapleStory` first, then titles starting with it; skip exe names in `{chrome, msedge, firefox, brave, opera, vivaldi, explorer, discord}`. `print_window` uses `PrintWindow` with `PW_RENDERFULLCONTENT` (2), plus `PW_CLIENTONLY` (1) when asked, and always frees its GDI handles. `CROP` starts at the Mac values in `capture_win`, marked as provisional until Task 6. `capture_map_title` returns `None`.
- [ ] **Step 4:** `capture.py` becomes: if `sys.platform == "win32"`, `from capture_win import *`, else `from capture_mac import *`. Mark pyobjc lines in `requirements.txt` with `; sys_platform == "darwin"` and add `PySide6-Essentials; sys_platform == "win32"`.
- [ ] **Step 5:** Run `test_state` and `test_windows` on the Mac. Expected: pass, Windows-only tests skipped. Commit "Add a Windows capture backend".

### Task 3: The PC check, built on GitHub

**Files:** Create `win_check.py`, `.github/workflows/windows.yml`; Test `test_windows.py`

**Interfaces:** Consumes Task 2's `capture_win` functions and `ocr.read`, `ocr.segment`. Produces `run_check(out_dir: str, countdown: int = 5, overlay_seconds: int = 10) -> str` returning the zip path.

- [ ] **Step 1: Write a Windows-only test.** With the tkinter test window open, `run_check(tmp, 0, 1)` returns a zip containing `report.txt` and `printwindow_client.png`, and the report has the lines `game window:`, `display scale:` and `game elevated:`. With no game window, the report has `open windows:` and no PNG files are saved.
- [ ] **Step 2: Implement.** Each section runs in its own try/except that writes the traceback to the report, so one failure never loses the rest. Contents:
  - Windows version; tracker and game elevation
  - game title, class, exe, window and client rectangles, DPI
  - `open windows:` list only when no game is found
  - `printwindow_full.png`, `printwindow_client.png`, `screen.png` (the game's client area only, never the whole desktop), each with size, black fraction and time taken
  - digits: `segment` scale and glyph bitmaps, and the `read` result, on the HUD crop of each image
  - a PySide6 window that is frameless, topmost, click-through and takes no focus, shown over the game for `overlay_seconds`; record the foreground process before and during, and save `overlay.png`
- [ ] **Step 3: Console text.** At the start, print exactly: `Open MapleStory, then click into the game. Screenshots of the game will be saved, including any chat and character names on screen.` At the end, print the zip path and wait for Enter. The zip goes on the Desktop, found through the Windows known-folder API because OneDrive may move it.
- [ ] **Step 4: Workflow.** `windows-latest`, Python 3.12, triggered by `workflow_dispatch` and by pushes to `windows-support` (GitHub only allows manual runs once the file is on `main`). Steps: install requirements and PyInstaller; run `test_windows` and `test_state.TestExpState`, `test_state.TestOCR`; build with `pyinstaller --onedir --console --name "EXP Tracker Check" --add-data "templates.json;." win_check.py`; upload the folder as an artifact.
- [ ] **Step 5:** Commit, push the branch, then `gh run watch`. Expected: green. Download the artifact and confirm the `.exe` and `templates.json` are in it.
- [ ] **Step 6: Hand to the owner.** Give them the download link and steps. Tasks 4 and 5 continue meanwhile. **If every capture is black, or the game closes or objects, stop and report before doing more.**

### Task 4: Split out `session.py`

**Files:** Create `session.py`; Modify `tracker.py`, `test_state.py:129-207`

**Interfaces:** Produces, moved unchanged unless noted: `Tracker`, `fmt_int`, `fmt_short`, `fmt_clock`, `fmt_dur`, `load_settings`, `save_settings`, `SESSIONS_DIR`, `SETTINGS_PATH`, `PANEL_W`, `PANEL_H`, `BAR_H`, `BAR_GAP`, `BAR_MIN_OPACITY`, `OPACITIES`, and:
- `data_dir() -> str`: the project folder on the Mac, `%LOCALAPPDATA%\EXP Tracker` on Windows (created if missing)
- `ANCHOR_NAMES: tuple[str, ...]`, same names and order as today's `ANCHORS`
- `anchor_pos(name, gx, gy, gw, gh, titlebar=28, scale=1.0) -> (x, y)`: an unknown name means "Top right"; panel size, margins and title bar are multiplied by `scale`

- [ ] **Step 1: Write tests.** Point the existing `TestEndSession` tests at `session` instead of `tracker`, and add:

```python
def test_anchor_pos(self):
    from session import anchor_pos
    self.assertEqual(anchor_pos("Top right", 0, 0, 1000, 800), (720, 76))
    self.assertEqual(anchor_pos("Top right", -1920, 0, 1000, 800, titlebar=0), (-1200, 48))
    self.assertEqual(anchor_pos("Top right", 0, 0, 1000, 800, titlebar=0, scale=2.0), (440, 96))
    self.assertEqual(anchor_pos("nonsense", 0, 0, 1000, 800), (720, 76))

def test_damaged_settings(self):
    import session, tempfile
    from unittest import mock
    for body in (b"{oops", b"\xff\xfe\x00", b"[]"):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "settings.json")
            with open(p, "wb") as f:
                f.write(body)
            with mock.patch.object(session, "SETTINGS_PATH", p):
                self.assertEqual(session.load_settings(), {})
```

- [ ] **Step 2:** Run `test_state`. Expected: fails with no module `session`.
- [ ] **Step 3:** Move the code. `session.py` imports only the standard library, `capture`, `ocr` and `state`. `tracker.py` imports what it needs from it and uses `anchor_pos`. "Capture failed" keeps its Screen Recording hint on the Mac only.
- [ ] **Step 4:** Run `test_state`. Expected: all pass. Run `./run.sh --calibrate` and `./run.sh`; expected: no import errors, and the overlay starts (or reports the game window is missing). Report it if the game is not available to test against.
- [ ] **Step 5:** Add the whole of `test_state` to the workflow. Commit "Move session logic out of the Mac overlay", push, and confirm the run is green.

### Task 5: Windows overlay

**Files:** Create `tracker_win.py`; Modify `.github/workflows/windows.yml`; Test `test_windows.py`

**Interfaces:** Consumes `session` (Task 4) and `capture_win` (Task 2). Produces `StatsWindow(tracker)`, `ButtonBar(controller)`, `Controller(tracker)` with `tick()`, and `main()`.

- [ ] **Step 1: Write Windows-only tests**
  - `StatsWindow.grab()` is not blank before a session, while running and after ending
  - the stats window has `WindowTransparentForInput`; both windows have `WindowDoesNotAcceptFocus` and `WindowStaysOnTopHint`
  - `Controller.tick()` hides both windows when `client_bounds` is `None` or another program is in front, shows them again when the game returns, and leaves `tracker.running` true throughout
  - clicking Start then End changes the button between `Start session` and `End session`
  - a second `acquire_single_instance()` returns `False` while the first is held
- [ ] **Step 2:** Implement, porting the layout, colours, text and menu from `tracker.py`'s `OverlayView.drawRect_` and `Controller`. Specifics:
  - call `capture_win.set_dpi_aware()` before creating `QApplication`
  - position with Win32 `SetWindowPos` in physical pixels, using `anchor_pos(..., titlebar=0, scale=window_scale(hwnd))`, so mixed-scale monitors need no conversion
  - 100 ms timer for position and visibility; repaint every 500 ms
  - menu shown from the bar and from a tray icon drawn with `make_icon.make(64)`
  - `acquire_single_instance()` uses a named mutex; a second launch exits quietly
  - quitting and Windows sign-out both call `tracker.end_if_active()`
  - output goes to `tracker.log` in `data_dir()`, since the windowed exe has no console
  - `--calibrate` runs `win_check.run_check`
- [ ] **Step 3:** Add a second build to the workflow: `pyinstaller --onedir --windowed --name "EXP Tracker" --icon icon.ico --add-data "templates.json;." tracker_win.py`, with `icon.ico` saved from `make_icon.make(256)` beforehand. Upload it as its own artifact.
- [ ] **Step 4:** Commit "Add the Windows overlay", push. Expected: green, and the artifact contains `EXP Tracker.exe`.

### Task 6: Fit to the real game, document, hand over

Needs the owner's zip from Task 3.

**Files:** Modify `capture_win.py`, `README.md`, `.github/workflows/windows.yml`; Create `fixtures/win_hud_<exp>_<pct>.png`

- [ ] **Step 1:** From `printwindow_client.png`, crop only the HUD strip (no chat or names) into the fixture. Never commit the zip or a full screenshot.
- [ ] **Step 2:** Add a test that `ocr.read` on the fixture returns the EXP and percent visible in it. Set `CROP` in `capture_win.py` from the image.
- [ ] **Step 3:** If `PrintWindow` was black, the digits differ, or the display is at a fractional scale, tell the owner what was found and propose the fix before writing it.
- [ ] **Step 4:** Update the README: Windows install (unzip, run, **More info → Run anyway**), where files are saved, hand-typed spot labels, sharing the zip, and use at your own risk.
- [ ] **Step 5:** Commit, push, and give the owner the new build to try in the game: overlay position, clicks passing through, a full session saved, and minimising the game.
- [ ] **Step 6:** Once the owner confirms it works, remove the push trigger so builds are manual only, remove the separate check build (it stays available as `--calibrate`), and ask about merging to `main`.
